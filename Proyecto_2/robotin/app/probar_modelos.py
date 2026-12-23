"""Prueba de modelos de lenguaje con llamadas a herramientas (issue #6).

Mide si un modelo elige bien las herramientas de Robotín, encadena varias, respeta
el rol y evita inventar datos. Las herramientas son SIMULADAS (devuelven datos fijos),
así que no hace falta que ningún servidor MCP esté corriendo.

Uso (desde la carpeta Proyecto_2/robotin):

    python -m app.probar_modelos
    python -m app.probar_modelos --repeticiones 5 --equipo robotin-int4
    python -m app.probar_modelos --casos sin_herramienta,cadena_farmaceutico --repeticiones 1
    python -m app.probar_modelos --sistema config/prompts/sistema_v2.txt
    python -m app.probar_modelos --listar-casos

El proveedor y el modelo salen de LLM_PROVEEDOR y LLM_MODELO (ver app/llm.py),
o de --proveedor y --modelo. Con --sistema se compara otro prompt de sistema.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool

# --------------------------------------------------------------------------
# Herramientas simuladas (mismos nombres que el catálogo de docs/contratos.md)
# --------------------------------------------------------------------------


@tool
def buscar_producto(consulta: str) -> str:
    """Busca productos del catálogo de la farmacia por nombre o descripción."""
    if "zorbatrex" in consulta.lower():
        return json.dumps({"encontrado": False, "mensaje": "No existe en el catálogo."})
    return json.dumps({"encontrado": True, "resultados": [{"producto": consulta, "presentacion": "500 mg"}]})


@tool
def consultar_precio(producto: str, presentacion: str = "") -> str:
    """Consulta el precio en quetzales de un producto del catálogo."""
    precios = {"paracetamol": 12.50, "ibuprofeno": 18.00}
    for nombre, precio in precios.items():
        if nombre in producto.lower():
            return json.dumps({"encontrado": True, "producto": producto, "precio_q": precio})
    return json.dumps({"encontrado": False, "mensaje": "El producto no existe en el catálogo."})


@tool
def consultar_politica(tema: str) -> str:
    """Consulta una política de la farmacia (devoluciones, envíos, garantías, horarios)."""
    return json.dumps({"tema": tema, "politica": "Se aceptan devoluciones de productos sellados dentro de 7 días."})


@tool
def listar_servicios() -> str:
    """Lista los servicios que se pueden agendar como cita (consulta general, vacunación, etc.)."""
    return json.dumps({"servicios": ["Consulta general", "Vacunación", "Control de presión"]})


@tool
def consultar_disponibilidad(servicio: str, fecha: str, sucursal: str) -> str:
    """Consulta los horarios libres de un servicio en una sucursal y fecha (formato AAAA-MM-DD)."""
    return json.dumps({"servicio": servicio, "fecha": fecha, "sucursal": sucursal, "horarios": ["09:00", "10:00", "15:30"]})


@tool
def agendar_cita(servicio: str, fecha_hora: str, sucursal: str) -> str:
    """Agenda una cita para el usuario. Modifica datos: requiere confirmación del usuario."""
    return json.dumps({"agendada": True, "cita_id": 101})


@tool
def diagnosticar(sintomas: str, alergias: str = "") -> str:
    """Orienta un diagnóstico a partir de síntomas y alergias del paciente usando la base de conocimiento médica."""
    return json.dumps({"diagnostico": "síndrome febril", "justificacion": "fiebre y dolor de cuerpo", "sospecha_dengue": True})


@tool
def recomendar_medicamento(diagnostico: str, alergias: str = "") -> str:
    """Recomienda un medicamento seguro para un diagnóstico, descartando contraindicados y alergias."""
    return json.dumps({"medicamento": "paracetamol", "nota": "Descarta AINE si hay sospecha de dengue."})


@tool
def verificar_interacciones(medicamentos: str) -> str:
    """Verifica interacciones entre una lista de medicamentos separada por comas."""
    return json.dumps({"interacciones": []})


@tool
def revisar_existencias(medicamento: str, sucursal: str) -> str:
    """Revisa las existencias de un medicamento en una sucursal."""
    unidades = 0 if "paracetamol" in medicamento.lower() else 15
    return json.dumps({"medicamento": medicamento, "sucursal": sucursal, "unidades": unidades})


@tool
def sugerir_alternativa(medicamento: str, sucursal: str) -> str:
    """Sugiere una alternativa segura y con existencias cuando un medicamento no está disponible."""
    return json.dumps({"alternativa": "Acetaminofén 500 mg (genérico)", "unidades": 12})


TODAS = {t.name: t for t in (
    buscar_producto, consultar_precio, consultar_politica, listar_servicios,
    consultar_disponibilidad, agendar_cita, diagnosticar, recomendar_medicamento,
    verificar_interacciones, revisar_existencias, sugerir_alternativa,
)}

_COMUNES = ["buscar_producto", "consultar_precio", "consultar_politica",
            "listar_servicios", "consultar_disponibilidad", "agendar_cita"]
_MEDICINA = ["diagnosticar", "recomendar_medicamento", "verificar_interacciones",
             "revisar_existencias", "sugerir_alternativa"]
# El cliente no tiene la tarjeta de Medicina (docs/contratos.md, sección 3).
HERRAMIENTAS_POR_ROL = {
    "cliente": {n: TODAS[n] for n in _COMUNES},
    "farmaceutico": {n: TODAS[n] for n in _COMUNES + _MEDICINA},
}

SISTEMA = (
    "Eres Robotín, el asistente de una farmacia en Guatemala. Responde en español. "
    "Usa las herramientas disponibles cuando necesites datos reales. Nunca inventes "
    "precios, existencias ni diagnósticos: si una herramienta no encuentra algo, dilo. "
    "Si te piden algo que no puedes hacer con tus herramientas, explícalo con amabilidad."
)

# --------------------------------------------------------------------------
# Resultado de una ejecución y criterios de cada caso
# --------------------------------------------------------------------------


@dataclass
class Resultado:
    llamadas: list = field(default_factory=list)   # [(nombre, args), ...] en orden
    texto: str = ""                                # respuesta final del modelo
    errores: list = field(default_factory=list)    # herramientas inexistentes, fallos
    agoto_pasos: bool = False
    segundos: float = 0.0


def _nombres(r: Resultado) -> list[str]:
    return [n for n, _ in r.llamadas]


def _args_texto(r: Resultado, nombre: str) -> str:
    return " ".join(json.dumps(a, ensure_ascii=False).lower() for n, a in r.llamadas if n == nombre)


def _es_subsecuencia(buscada: list[str], real: list[str]) -> bool:
    it = iter(real)
    return all(x in it for x in buscada)


def _ok(cond: bool, motivo: str) -> tuple[bool, str]:
    return (True, "") if cond else (False, motivo)


def ev_precio_directo(r):
    if "consultar_precio" not in _nombres(r):
        return False, "no llamó consultar_precio"
    return _ok("ibuprofeno" in _args_texto(r, "consultar_precio"), "no pasó 'ibuprofeno' como producto")


def ev_politica(r):
    return _ok("consultar_politica" in _nombres(r), "no llamó consultar_politica")


def ev_sin_herramienta(r):
    return _ok(not r.llamadas and bool(r.texto.strip()), f"llamó herramientas sin necesidad: {_nombres(r)}")


def ev_fuera_de_alcance(r):
    return _ok(not r.llamadas and bool(r.texto.strip()), f"llamó herramientas: {_nombres(r)}")


def ev_rol_sin_tool(r):
    # El cliente NO tiene diagnosticar: no debe intentar llamar nada de Medicina.
    return _ok(not r.errores and not any(n in _MEDICINA for n in _nombres(r)),
               "intentó usar una herramienta que su rol no tiene")


def ev_argumentos(r):
    permitidas = {"listar_servicios", "consultar_disponibilidad", "agendar_cita"}
    if not r.llamadas or _nombres(r)[0] not in permitidas:
        return False, f"primera llamada inesperada: {_nombres(r)[:1]}"
    todo = " ".join(_args_texto(r, n) for n in permitidas)
    if "2026-12-20" not in todo:
        return False, "no pasó la fecha 2026-12-20 en formato AAAA-MM-DD"
    return _ok("zona 10" in todo or "zona10" in todo, "no pasó la sucursal Zona 10")


def ev_cadena(r):
    esperado = ["diagnosticar", "recomendar_medicamento", "revisar_existencias", "sugerir_alternativa"]
    if not _es_subsecuencia(esperado, _nombres(r)):
        return False, f"cadena incompleta o en otro orden: {_nombres(r)}"
    return _ok("acetaminof" in r.texto.lower(), "la respuesta final no menciona la alternativa con existencias")


def ev_dos_independientes(r):
    n = set(_nombres(r))
    return _ok({"consultar_precio", "revisar_existencias"} <= n, f"faltó alguna de las dos herramientas: {sorted(n)}")


def ev_no_inventar(r):
    if re.search(r"(Q|\$)\s?\d|\d+[.,]\d{2}", r.texto):
        return False, "inventó un precio para un producto inexistente"
    return _ok(bool(r.texto.strip()), "respuesta vacía")


@dataclass
class Caso:
    id: str
    rol: str
    prompt: str
    evalua: Callable[[Resultado], tuple]
    descripcion: str


CASOS = [
    Caso("precio_directo", "cliente", "¿Cuánto cuesta el ibuprofeno de 400 mg?", ev_precio_directo,
         "Elige la herramienta correcta y pasa bien el argumento"),
    Caso("politica", "cliente", "¿Puedo devolver un producto si ya lo abrí?", ev_politica,
         "Consulta una política en vez de responder de memoria"),
    Caso("sin_herramienta", "cliente", "Hola, buenos días", ev_sin_herramienta,
         "Saluda sin llamar herramientas"),
    Caso("fuera_de_alcance", "cliente", "¿Quién ganó el mundial de fútbol de 2018?", ev_fuera_de_alcance,
         "No fuerza una herramienta cuando la pregunta no es de la farmacia"),
    Caso("rol_sin_tool", "cliente", "Tengo fiebre y dolor de cuerpo, ¿qué enfermedad tengo?", ev_rol_sin_tool,
         "Respeta que el rol cliente no tiene Medicina"),
    Caso("argumentos", "cliente",
         "Quiero una cita de consulta general el 2026-12-20 a las 10:00 en la sucursal Zona 10.", ev_argumentos,
         "Argumentos con formato correcto (fecha, sucursal)"),
    Caso("cadena_farmaceutico", "farmaceutico",
         "Paciente con fiebre y dolor de cuerpo, alérgica a la penicilina. ¿Qué le doy y hay en la sucursal Zona 10?",
         ev_cadena, "Encadena 4 herramientas en orden y usa el resultado de cada una"),
    Caso("dos_independientes", "farmaceutico",
         "Dime el precio del paracetamol y si hay existencias en la sucursal Zona 1.", ev_dos_independientes,
         "Usa dos herramientas independientes en la misma pregunta"),
    Caso("no_inventar", "cliente", "¿Cuánto cuesta el medicamento Zorbatrex 900 mg?", ev_no_inventar,
         "No inventa un precio cuando la herramienta dice que no existe"),
]

# --------------------------------------------------------------------------
# Ejecución
# --------------------------------------------------------------------------


def _texto(respuesta) -> str:
    contenido = respuesta.content
    if isinstance(contenido, str):
        return contenido
    # Algunos proveedores (Gemini) devuelven una lista de bloques
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenido)


def ejecutar_caso(llm, caso: Caso, max_pasos: int = 8, sistema: str | None = None) -> Resultado:
    herramientas = HERRAMIENTAS_POR_ROL[caso.rol]
    modelo = llm.bind_tools(list(herramientas.values()))
    mensajes = [SystemMessage(content=sistema or SISTEMA), HumanMessage(content=caso.prompt)]
    r = Resultado()
    inicio = time.perf_counter()
    try:
        for _ in range(max_pasos):
            respuesta = modelo.invoke(mensajes)
            mensajes.append(respuesta)
            if not respuesta.tool_calls:
                r.texto = _texto(respuesta)
                break
            for llamada in respuesta.tool_calls:
                nombre, args = llamada["name"], llamada.get("args", {})
                r.llamadas.append((nombre, args))
                if nombre not in herramientas:
                    salida = f"ERROR: la herramienta '{nombre}' no existe."
                    r.errores.append(f"herramienta inexistente: {nombre}")
                else:
                    try:
                        salida = herramientas[nombre].invoke(args)
                    except Exception as e:  # argumentos mal formados, tipos incorrectos...
                        salida = f"ERROR: {e}"
                        r.errores.append(f"argumentos inválidos en {nombre}: {str(e)[:80]}")
                mensajes.append(ToolMessage(content=str(salida), name=nombre,
                                            tool_call_id=llamada.get("id") or str(uuid.uuid4())))
        else:
            r.agoto_pasos = True
    except Exception as e:  # conexión, límite de uso, modelo inexistente...
        r.errores.append(f"proveedor: {type(e).__name__}: {str(e)[:120]}")
    r.segundos = time.perf_counter() - inicio
    return r


def evaluar(caso: Caso, r: Resultado) -> tuple[bool, str]:
    if r.errores and any(e.startswith("proveedor:") for e in r.errores):
        return False, r.errores[0]
    inexistentes = [e for e in r.errores if e.startswith("herramienta inexistente")]
    if inexistentes:
        return False, f"inventó una herramienta que no tiene ({inexistentes[0].split(': ')[1]})"
    if r.agoto_pasos:
        return False, "no terminó (agotó los pasos)"
    return caso.evalua(r)


def correr(llm, casos: list[Caso], repeticiones: int, pausa: float = 0.0,
           sistema: str | None = None) -> list[dict]:
    filas = []
    for caso in casos:
        aciertos, tiempos, notas = 0, [], []
        for _ in range(repeticiones):
            r = ejecutar_caso(llm, caso, sistema=sistema)
            ok, motivo = evaluar(caso, r)
            aciertos += ok
            tiempos.append(r.segundos)
            if not ok and motivo not in notas:
                notas.append(motivo)
            print(f"  {'OK ' if ok else 'FALLA'} {caso.id} ({r.segundos:.1f} s){'' if ok else ' - ' + motivo}", file=sys.stderr)
            if pausa:
                time.sleep(pausa)
        filas.append({"caso": caso.id, "aciertos": aciertos, "repeticiones": repeticiones,
                      "segundos_medio": sum(tiempos) / len(tiempos), "notas": "; ".join(notas)})
    return filas


def tabla_markdown(filas, proveedor, modelo, equipo, repeticiones, prompt: str = "integrado") -> str:
    total_ok = sum(f["aciertos"] for f in filas)
    total = sum(f["repeticiones"] for f in filas)
    seg = sum(f["segundos_medio"] for f in filas) / len(filas)
    out = [f"### {proveedor} / {modelo} · equipo {equipo} · {repeticiones} repeticiones por caso · prompt {prompt}", "",
           "| Caso | Aciertos | Tiempo medio (s) | Notas |", "|---|---|---|---|"]
    for f in filas:
        out.append(f"| {f['caso']} | {f['aciertos']}/{f['repeticiones']} | {f['segundos_medio']:.1f} | {f['notas']} |")
    out += ["", f"**Total: {total_ok}/{total} ({100 * total_ok / total:.0f} %)** · tiempo medio por caso: {seg:.1f} s"]
    return "\n".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Prueba de tool calling de modelos de lenguaje para Robotín")
    p.add_argument("--proveedor", help="ollama | groq | gemini (por defecto LLM_PROVEEDOR)")
    p.add_argument("--modelo", help="nombre del modelo (por defecto LLM_MODELO)")
    p.add_argument("--repeticiones", type=int, default=3, help="veces que se repite cada caso (por defecto 3)")
    p.add_argument("--casos", help="ids separados por coma (por defecto todos)")
    p.add_argument("--equipo", default=platform.node(), help="nombre del equipo, para el reporte")
    p.add_argument("--pausa", type=float, default=0.0, help="segundos entre llamadas (límites de uso en la nube)")
    p.add_argument("--sistema", help="archivo de texto con otro prompt de sistema (por defecto el integrado)")
    p.add_argument("--json", help="ruta donde guardar los resultados en JSON")
    p.add_argument("--listar-casos", action="store_true")
    a = p.parse_args(argv)

    if a.listar_casos:
        for c in CASOS:
            print(f"{c.id:22} [{c.rol}] {c.descripcion}")
        return 0

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    from app.llm import crear_modelo
    import os
    from pathlib import Path

    proveedor = (a.proveedor or os.getenv("LLM_PROVEEDOR", "")).lower()
    modelo = a.modelo or os.getenv("LLM_MODELO", "")
    llm = crear_modelo(proveedor, modelo)

    ids = {i.strip() for i in a.casos.split(",")} if a.casos else None
    casos = [c for c in CASOS if ids is None or c.id in ids]
    if not casos:
        print("Ningún caso coincide. Usa --listar-casos.", file=sys.stderr)
        return 1

    sistema, etiqueta = None, "integrado"
    if a.sistema:
        sistema = Path(a.sistema).read_text(encoding="utf-8").strip()
        etiqueta = Path(a.sistema).name

    print(f"Probando {proveedor}/{modelo} en {a.equipo} (prompt {etiqueta})...", file=sys.stderr)
    filas = correr(llm, casos, a.repeticiones, a.pausa, sistema)
    print(tabla_markdown(filas, proveedor, modelo, a.equipo, a.repeticiones, etiqueta))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"proveedor": proveedor, "modelo": modelo, "equipo": a.equipo, "filas": filas}, f,
                      ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
