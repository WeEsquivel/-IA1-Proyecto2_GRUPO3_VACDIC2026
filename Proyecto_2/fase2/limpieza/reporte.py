"""Reporte de calidad antes y después.

Formato fijo (el mismo en cada ejecución), para poder compararlo entre bases:

- `reporte_limpieza.json`: máquina. Un objeto por tabla con filas, nulos, duplicados, fechas,
  atípicos, nombres, integridad, decisiones justificadas y advertencias.
- `reporte_limpieza.md`: persona. Tabla resumen y detalle por tabla.
- `rechazados/<tabla>.csv`: cada fila quitada, con el motivo.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

ESQUEMA = "limpieza/1"


def _entero(valor):
    return int(valor)


class ReporteTabla:
    def __init__(self, nombre: str, filas_antes: int, nulos_antes: dict):
        self.nombre = nombre
        self.filas_antes = filas_antes
        self.filas_despues = filas_antes
        self.nulos_antes = nulos_antes
        self.nulos_despues: dict = {}
        self.pasos: dict = {}
        self.decisiones: list = []
        self.advertencias: list = []
        self.rechazadas: list = []                       # DataFrames con columna "motivo"

    def paso(self, nombre: str) -> dict:
        return self.pasos.setdefault(nombre, {})

    def sumar(self, paso: str, clave: str, n: int):
        datos = self.paso(paso)
        datos[clave] = datos.get(clave, 0) + int(n)

    def decidir(self, texto: str):
        if texto not in self.decisiones:
            self.decisiones.append(texto)

    def advertir(self, texto: str):
        self.advertencias.append(texto)

    def rechazar(self, filas: pd.DataFrame, motivo: str):
        if len(filas):
            self.rechazadas.append(filas.assign(motivo=motivo))

    def cerrar(self, df: pd.DataFrame):
        self.filas_despues = int(len(df))
        self.nulos_despues = contar_nulos(df)

    def a_dict(self) -> dict:
        return {
            "filas_antes": self.filas_antes,
            "filas_despues": self.filas_despues,
            "filas_quitadas": self.filas_antes - self.filas_despues,
            "nulos_antes": self.nulos_antes,
            "nulos_despues": self.nulos_despues,
            "pasos": self.pasos,
            "decisiones": self.decisiones,
            "advertencias": self.advertencias,
        }


def contar_nulos(df: pd.DataFrame) -> dict:
    return {c: _entero(n) for c, n in df.isna().sum().items() if n}


class Reporte:
    def __init__(self, version_reglas: str, origen: str = ""):
        self.version_reglas = version_reglas
        self.origen = origen
        self.ejecutado = datetime.now().isoformat(timespec="seconds")
        self.tablas: dict = {}
        self.advertencias: list = []

    def nueva_tabla(self, nombre: str, filas: int, nulos_antes: dict) -> ReporteTabla:
        self.tablas[nombre] = ReporteTabla(nombre, filas, nulos_antes)
        return self.tablas[nombre]

    def paso_tabla(self, nombre: str, paso: str) -> dict:
        return self.tablas[nombre].paso(paso)

    # ---- totales ----
    def hubo_cambios(self) -> bool:
        return any(t.filas_antes != t.filas_despues or _cambios(t.pasos) for t in self.tablas.values())

    def a_dict(self) -> dict:
        return {
            "esquema": ESQUEMA,
            "version_reglas": self.version_reglas,
            "ejecutado": self.ejecutado,
            "origen": self.origen,
            "advertencias": self.advertencias,
            "tablas": {n: t.a_dict() for n, t in self.tablas.items()},
        }

    # ---- salida ----
    def guardar(self, directorio) -> Path:
        carpeta = Path(directorio)
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "reporte_limpieza.json").write_text(
            json.dumps(self.a_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        (carpeta / "reporte_limpieza.md").write_text(self.a_markdown(), encoding="utf-8")
        rechazadas = {n: t.rechazadas for n, t in self.tablas.items() if t.rechazadas}
        if rechazadas:
            (carpeta / "rechazados").mkdir(exist_ok=True)
            for nombre, partes in rechazadas.items():
                pd.concat(partes, ignore_index=True).to_csv(
                    carpeta / "rechazados" / f"{nombre}.csv", index=False, encoding="utf-8")
        return carpeta

    def a_markdown(self) -> str:
        L = ["# Reporte de limpieza de datos", "",
             f"- Ejecutado: {self.ejecutado}",
             f"- Origen: {self.origen or 'sin indicar'}",
             f"- Versión de las reglas: {self.version_reglas}", ""]
        if self.advertencias:
            L += ["## Advertencias generales", ""] + [f"- {a}" for a in self.advertencias] + [""]
        L += ["## Resumen antes y después", "",
              "| Tabla | Filas antes | Filas después | Nulos antes → después | Duplicados exactos | "
              "Duplicados por clave o lógicos | Fechas corregidas | Fechas rechazadas | Atípicos tratados | "
              "Nombres unificados |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for n, t in self.tablas.items():
            p = t.pasos
            dup = p.get("duplicados", {})
            fec = p.get("fechas", {})
            atip = p.get("atipicos", {})
            nom = p.get("nombres", {})
            L.append("| {} | {} | {} | {} → {} | {} | {} | {} | {} | {} | {} |".format(
                n, t.filas_antes, t.filas_despues, sum(t.nulos_antes.values()), sum(t.nulos_despues.values()),
                dup.get("exactos", 0), dup.get("por_clave", 0) + dup.get("logicos", 0),
                fec.get("corregidas", 0), fec.get("rechazadas", 0),
                atip.get("excluidos", 0) + atip.get("corregidos", 0), nom.get("unificados", 0)))
        for n, t in self.tablas.items():
            L += ["", f"## {n}", "",
                  f"Filas: {t.filas_antes} → {t.filas_despues} ({t.filas_antes - t.filas_despues} quitadas).", ""]
            if t.nulos_antes or t.nulos_despues:
                L += ["Nulos por columna (antes → después):", ""]
                for c in sorted(set(t.nulos_antes) | set(t.nulos_despues)):
                    L.append(f"- `{c}`: {t.nulos_antes.get(c, 0)} → {t.nulos_despues.get(c, 0)}")
                L.append("")
            if any(t.pasos.values()):
                L += ["Qué se encontró y se hizo:", ""]
            for paso, datos in t.pasos.items():
                if datos:
                    L.append(f"- **{paso}:** " + _linea(datos))
            equivalencias = t.pasos.get("nombres", {}).get("equivalencias", {})
            for columna, mapa in equivalencias.items():
                if mapa:
                    L += ["", f"Equivalencias de `{columna}` (variante → nombre final):", ""]
                    L += [f"- `{v}` → `{c}`" for v, c in sorted(mapa.items())]
            if t.decisiones:
                L += ["", "Decisiones y justificación:", ""] + [f"- {d}" for d in t.decisiones]
            if t.advertencias:
                L += ["", "Advertencias:", ""] + [f"- {a}" for a in t.advertencias]
        return "\n".join(L) + "\n"


CAMBIAN = {"espacios", "tokens_a_nulo", "numericos_invalidos", "booleanos_invalidos", "imputados",
           "eliminadas", "recalculados", "exactos", "por_clave", "logicos", "corregidas", "rechazadas", "fuera_de_rango",
           "excluidos", "corregidos", "unificados", "reasignadas", "huerfanas_excluidas", "huerfanas_anuladas"}


def _cambios(pasos: dict) -> bool:
    for datos in pasos.values():
        for clave, valor in datos.items():
            if clave in CAMBIAN:
                total = sum(valor.values()) if isinstance(valor, dict) else valor
                if total:
                    return True
    return False


def _linea(datos: dict) -> str:
    partes = []
    for clave, valor in datos.items():
        if clave == "equivalencias":
            continue
        if isinstance(valor, dict):
            interno = ", ".join(f"{k}: {v}" for k, v in valor.items() if v)
            if interno:
                partes.append(f"{clave} ({interno})")
        elif isinstance(valor, list):
            for regla in valor:
                partes.append(", ".join(f"{k}={v}" for k, v in regla.items()))
        elif valor:
            partes.append(f"{clave}={valor}")
    return "; ".join(partes) if partes else "sin hallazgos"
