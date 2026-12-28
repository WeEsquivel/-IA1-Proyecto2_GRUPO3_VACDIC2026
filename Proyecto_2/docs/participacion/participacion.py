#!/usr/bin/env python3
"""Informe de participación del Proyecto 2 (Robotín), armado con los datos de GitHub.

Uso (desde el repositorio, con `gh` instalado y autenticado):

    python Proyecto_2/docs/participacion.py                     escribe informe_participacion.md junto al script
    python Proyecto_2/docs/participacion.py --guardar-datos     además guarda participacion_datos.json
    python Proyecto_2/docs/participacion.py --datos A.json      usa datos guardados, sin conectarse

Reparto del porcentaje (se cambia en CONFIGURACIÓN):
  - Cada issue cerrado vale su peso (etiqueta peso-1/2/3, o PESOS; si no, 1). Se acredita a quien abrió el
    PR integrado que lo cerró; si no hubo PR, a quien lo tenía asignado.
  - Cada PR ajeno revisado vale PESO_REVISION (una vez por PR).
  - Un PR integrado que no cerró ningún issue vale PESO_PR_SIN_ISSUE.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

# ============================================================ CONFIGURACIÓN
GRUPO = "Grupo 3"
TUTOR = "[COMPLETAR]"
PROYECTO_URL = ""  # opcional: enlace al tablero (GitHub Project)

# usuario de GitHub -> (nombre, número de integrante, rol). Revisen que los nombres estén completos.
PERSONAS = {
    "CessarFr": ("César [COMPLETAR APELLIDOS]", 1, "Conocimiento"),
    "alvarado-angel": ("Angel Alvarado", 2, "Datos y marketing"),
    "WeEsquivel": ("Wylson Esquivel", 3, "Citas"),
    "sebastian201602929": ("Sebastián Gómez Lavarreda", 4, "Capitán y cliente"),
}
RESPONSABILIDAD = {  # según el enunciado
    1: "Medicina (Python + Prolog), Soporte (Go + RAG) y reglas de asociación.",
    2: "Marketing (TypeScript), Base de datos (Go), roles.sql, pruebas de permisos y clasificador de abandono.",
    3: "Citas (Python + Google Calendar), citas.sql, limpieza de datos y pipeline.",
    4: "Robotín, red del grupo, Docker, CI, informe de participación, quiebres y pronóstico.",
}
# Etiqueta -> integrante previsto. Las de componente mandan sobre las generales.
COMPONENTES = {"medicina": 1, "soporte": 1, "marketing": 2, "base-de-datos": 2, "citas": 3,
               "limpieza": 3, "robotin": 4, "bi": 4}
GENERALES = {"red": 4, "devops": 4}

PR_DE_ISSUE = {}    # issue resuelto por un PR sin "Closes #N": {19: 53}
ENTREGADO_POR = {}  # issue entregado sin PR ni asignado: {40: "usuario"}
PESOS = {}          # {issue: peso}
PESO_REVISION = 0.25
PESO_PR_SIN_ISSUE = 1.0

AQUI = Path(__file__).resolve().parent
RE_CIERRA = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|cierra)\s*:?\s+#(\d+)", re.I)


# ============================================================ datos
def gh(*args):
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError:
        sys.exit("No encuentro gh. Instálalo desde https://cli.github.com y corre: gh auth login")
    if r.returncode != 0:
        sys.exit(f"gh falló: {r.stderr.strip()}")
    return r.stdout


def cargar_github():
    repo = json.loads(gh("repo", "view", "--json", "nameWithOwner,url"))
    issues = json.loads(gh("issue", "list", "--state", "all", "--limit", "1000", "--json",
                           "number,title,state,stateReason,labels,milestone,assignees,url"))
    prs = json.loads(gh("pr", "list", "--state", "all", "--limit", "500", "--json",
                        "number,title,author,mergedAt,url,body,reviews,closingIssuesReferences"))
    # Commits de la rama principal, sin contar los merges.
    salida = gh("api", f"repos/{repo['nameWithOwner']}/commits?per_page=100", "--paginate", "-q",
                '.[] | select((.parents|length) < 2) | (.author.login // ("sin cuenta: " + .commit.author.name))')
    return {"repo": repo, "issues": issues, "prs": prs, "commits": salida.split("\n")}


# ============================================================ análisis
def login(persona):
    """Devuelve el usuario solo si es integrante (ignora bots y cuentas ajenas)."""
    quien = (persona or {}).get("login", "")
    return next((p for p in PERSONAS if p.lower() == quien.lower()), None)


def redondear(puntos):
    """Porcentajes enteros que suman 100 (método del mayor residuo)."""
    total = sum(puntos.values())
    if not total:
        return {k: 0 for k in puntos}
    exactos = {k: v * 100 / total for k, v in puntos.items()}
    base = {k: int(v) for k, v in exactos.items()}
    for k in sorted(exactos, key=lambda k: exactos[k] - base[k], reverse=True)[:100 - sum(base.values())]:
        base[k] += 1
    return base


def etiquetas(issue):
    return {e["name"].lower() for e in issue.get("labels") or []}


def peso(issue):
    for e in etiquetas(issue):
        if re.fullmatch(r"peso-\d+", e):
            return int(e.split("-")[1])
    return PESOS.get(issue["number"], 1)


def previsto(issue):
    for mapa in (COMPONENTES, GENERALES):
        duenos = {mapa[e] for e in etiquetas(issue) if e in mapa}
        if duenos:
            return duenos.pop() if len(duenos) == 1 else None
    return None


def analizar(datos):
    issues = {i["number"]: i for i in datos["issues"]}
    prs = {p["number"]: p for p in datos["prs"]}
    integrados = sorted((p for p in prs.values() if p.get("mergedAt")), key=lambda p: p["mergedAt"])
    cierre, enlazados = {}, set()
    for pr in integrados:
        nums = {r["number"] for r in pr.get("closingIssuesReferences") or []}
        nums |= {int(n) for n in RE_CIERRA.findall(pr.get("body") or "")}
        for n in nums & set(issues):
            cierre.setdefault(n, pr)
            enlazados.add(pr["number"])
    for n, num in PR_DE_ISSUE.items():
        cierre[n] = prs[num]
        enlazados.add(num)

    entregas, pendientes, avisos = defaultdict(list), [], []
    for n, i in sorted(issues.items()):
        if i.get("stateReason") == "NOT_PLANNED":
            continue
        if i["state"] != "CLOSED":
            pendientes.append(i)
            continue
        pr = cierre.get(n)
        asignados = [login(a) for a in i.get("assignees") or [] if login(a)]
        if n in ENTREGADO_POR:
            quien, via = ENTREGADO_POR[n], None
        elif pr and login(pr.get("author")):
            quien, via = login(pr["author"]), pr
        else:
            quien, via = (asignados[0] if asignados else None), None
            avisos.append(f"#{n} se cerró sin un PR enlazado")
        if quien:
            entregas[quien].append((i, via))
        else:
            avisos.append(f"#{n} no se acredita a nadie (sin PR ni asignado)")

    propios, sin_issue, revisiones = defaultdict(list), defaultdict(list), defaultdict(dict)
    for pr in integrados:
        autor = login(pr.get("author"))
        if autor:
            propios[autor].append(pr)
            if pr["number"] not in enlazados:
                sin_issue[autor].append(pr)
        if not any(r["state"] == "APPROVED" and r.get("author", {}).get("login") != pr["author"]["login"]
                   for r in pr.get("reviews") or []):
            avisos.append(f"PR #{pr['number']} se integró sin aprobación de otra persona")
    for pr in prs.values():
        for r in pr.get("reviews") or []:
            quien = login(r.get("author"))
            if quien and quien != login(pr.get("author")) and r["state"] != "PENDING":
                revisiones[quien].setdefault(pr["number"], (pr, set()))[1].add(r["state"])

    puntos = {p: sum(peso(i) for i, _ in entregas[p]) + PESO_PR_SIN_ISSUE * len(sin_issue[p])
              + PESO_REVISION * len(revisiones[p]) for p in PERSONAS}
    cuentas = Counter(c for c in datos.get("commits", []) if c)
    commits = {p: sum(v for c, v in cuentas.items() if c.lower() == p.lower()) for p in PERSONAS}
    ajenas = {c: v for c, v in cuentas.items() if c.lower() not in {p.lower() for p in PERSONAS}}
    if ajenas:
        avisos.append(f"Commits que no se atribuyen a ningún integrante: {ajenas}")
    return dict(entregas=entregas, pendientes=pendientes, avisos=avisos, propios=propios,
                sin_issue=sin_issue, revisiones=revisiones, puntos=puntos,
                porcentajes=redondear(puntos), commits=commits)


def factor(r, p):
    """Factor de la sección 9.5, solo como alerta (lo decide el tutor)."""
    pct = r["porcentajes"][p]
    if pct < 8 or not r["commits"][p] or not r["propios"][p]:
        return 0.0
    if pct < 15:
        return 0.5
    return 1.0 if pct >= 21 and r["revisiones"][p] and r["entregas"][p] else 0.75


# ============================================================ informe
def enlace(x):
    return f"[#{x['number']}]({x['url']})"


def celda(texto):
    return texto.replace("|", "\\|")


def generar(datos, r):
    repo, url = datos["repo"]["nameWithOwner"], datos["repo"]["url"]
    L = []
    w = L.append
    w("# Informe de participación: Proyecto 2, Robotín\n")
    w("Inteligencia Artificial 1, Facultad de Ingeniería, USAC\n")
    w("| Dato | Valor |\n|---|---|")
    w(f"| Grupo | {GRUPO} |")
    w(f"| Capitán | {PERSONAS['sebastian201602929'][0]} |")
    w(f"| Tutor | {TUTOR} |")
    w(f"| Repositorio | [{repo}]({url}) |")
    if PROYECTO_URL:
        w(f"| Tablero | {PROYECTO_URL} |")
    w(f"| Fecha de corte | {date.today():%d/%m/%Y} |\n")

    w("## 1. Resumen\n")
    w("| Integrante | Issues | PRs integrados | Commits | PRs ajenos revisados | Puntos | Participación |")
    w("|---|---:|---:|---:|---:|---:|---:|")
    for p, (nom, num, rol) in PERSONAS.items():
        w(f"| {num}. {nom} (@{p}), {rol} | {len(r['entregas'][p])} | {len(r['propios'][p])} | {r['commits'][p]} | "
          f"{len(r['revisiones'][p])} | {r['puntos'][p]:g} | **{r['porcentajes'][p]} %** |")
    w(f"| **Total** | | | | | **{sum(r['puntos'].values()):g}** | **{sum(r['porcentajes'].values())} %** |\n")

    w("## 2. Método de cálculo\n")
    w("El porcentaje es la parte de los puntos totales que reunió cada integrante.\n")
    w("- Cada issue cerrado vale su peso (1 si no tiene otro asignado) y se acredita a quien abrió el PR que lo cerró; "
      "sin PR, a quien lo tenía asignado.")
    w(f"- Cada PR de otra persona revisado vale {PESO_REVISION:g} puntos, una sola vez por PR.")
    w(f"- Cada PR integrado sin issue enlazado vale {PESO_PR_SIN_ISSUE:g}.")
    w("- Los commits (sin merges) se muestran como evidencia, pero no suman puntos.\n")

    w("## 3. Actividades por integrante\n")
    for p, (nom, num, rol) in PERSONAS.items():
        w(f"### {num}. {nom}: {rol}, {r['porcentajes'][p]} %\n")
        w(f"**Responsabilidad asignada:** {RESPONSABILIDAD[num]}\n")
        w(f"Evidencia: [commits]({url}/commits?author={p}), [PRs]({url}/pulls?q=is%3Apr+author%3A{p}), "
          f"[revisiones]({url}/pulls?q=is%3Apr+reviewed-by%3A{p}+-author%3A{p}).\n")
        w("**Issues entregados**\n")
        if r["entregas"][p]:
            w("| Issue | Actividad | Peso | PR |\n|---|---|---:|---|")
            for i, pr in r["entregas"][p]:
                w(f"| {enlace(i)} | {celda(i['title'])} | {peso(i)} | {enlace(pr) if pr else 'sin PR'} |")
        else:
            w("Ninguno.")
        w("")
        if r["sin_issue"][p]:
            w("**PRs integrados sin issue**\n")
            L.extend(f"- {enlace(pr)} {pr['title']}" for pr in r["sin_issue"][p])
            w("")
        w("**Revisiones a compañeros**\n")
        for n, (pr, estados) in sorted(r["revisiones"][p].items()):
            w(f"- {enlace(pr)} {pr['title']} ({', '.join(sorted(e.lower() for e in estados))})")
        if not r["revisiones"][p]:
            w("Ninguna.")
        w("")

    w("## 4. Diferencias con el reparto del enunciado\n")
    nombres = {num: nom for nom, num, _ in PERSONAS.values()}
    cambios = [f"- {enlace(i)} {i['title']}: previsto para {nombres[previsto(i)]}, lo entregó {PERSONAS[p][0]}."
               for p in PERSONAS for i, _ in r["entregas"][p] if previsto(i) not in (None, PERSONAS[p][1])]
    w("\n".join(cambios) + "\n\n[COMPLETAR] Motivo de estos cambios." if cambios else
      "Según las etiquetas de los issues, no hubo entregas fuera del reparto previsto.")
    w("")
    if r["pendientes"]:
        w("## 5. Issues pendientes a la fecha de corte\n")
        L.extend(f"- {enlace(i)} {i['title']}" for i in r["pendientes"])
        w("")
    w("## Confirmación del equipo\n")
    w("| Integrante | Confirma | Fecha |\n|---|---|---|")
    L.extend(f"| {nom} | | |" for nom, _, _ in PERSONAS.values())
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Genera el informe de participación.")
    ap.add_argument("--datos", help="JSON guardado antes (no usa gh)")
    ap.add_argument("--guardar-datos", action="store_true")
    ap.add_argument("--salida", default=str(AQUI / "informe_participacion.md"))
    a = ap.parse_args()
    datos = json.loads(Path(a.datos).read_text(encoding="utf-8")) if a.datos else cargar_github()
    if a.guardar_datos:
        (AQUI / "participacion_datos.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    r = analizar(datos)
    Path(a.salida).write_text(generar(datos, r), encoding="utf-8")
    print(f"Informe escrito en {a.salida}\n")
    for p in PERSONAS:
        print(f"  {p:<20} {r['porcentajes'][p]:>3} %  commits={r['commits'][p]} PRs={len(r['propios'][p])} "
              f"revisiones={len(r['revisiones'][p])}  factor estimado={factor(r, p):.2f}")
    if r["avisos"]:
        print("\nPor revisar antes de entregar:")
        print("\n".join(f"  - {x}" for x in r["avisos"]))


if __name__ == "__main__":
    main()
