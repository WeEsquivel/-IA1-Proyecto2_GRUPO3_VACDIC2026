"""Entrada y salida de datos: carpeta de CSV o base PostgreSQL.

Los CSV se leen como texto (sin interpretar nada) para que la limpieza decida: así «N/A»,
fechas mezcladas o números con coma llegan intactos a las reglas.

La base usa las mismas variables de entorno que `reglas/datos.py`; la contraseña nunca se
recibe por argumentos ni se escribe en archivos.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

import pandas as pd

SEPARADORES = ",;\t|"


def _separador(ruta: Path, codificacion: str) -> str:
    with open(ruta, encoding=codificacion, newline="") as f:
        cabecera = f.readline()
    return max(SEPARADORES, key=cabecera.count)


def _leer(ruta: Path) -> pd.DataFrame:
    for cod in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(ruta, dtype=str, keep_default_na=False, sep=_separador(ruta, cod),
                               encoding=cod, quoting=csv.QUOTE_MINIMAL)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"No se pudo leer {ruta}")


def buscar_csv(carpeta, tabla: str, otras=()):
    """Archivo de una tabla. Primero `tabla.csv` (o plural); luego el que termine en `_tabla`, `-tabla`
    o `.tabla`, sin robarle el archivo a una tabla de nombre más largo (`detalle_venta` vs `venta`)."""
    opciones = (tabla, tabla + "s", tabla + "es")
    archivos = sorted(r for r in Path(carpeta).iterdir() if r.is_file() and r.suffix.lower() == ".csv")
    for ruta in archivos:
        if ruta.stem.strip().lower() in opciones:
            return ruta
    mas_largas = [o for o in otras if o != tabla and o.endswith(tabla)]
    for ruta in archivos:
        stem = ruta.stem.strip().lower()
        if any(stem.endswith((sep + o,)) for o in opciones for sep in "_-."):
            if not any(stem.endswith(m) or stem.endswith(m + "s") for m in mas_largas):
                return ruta
    return None


def desde_csv(carpeta, nombres) -> dict:
    tablas = {}
    for nombre in nombres:
        ruta = buscar_csv(carpeta, nombre, nombres)
        if ruta is not None:
            tablas[nombre] = _leer(ruta)
    return tablas


def desde_bd(nombres) -> dict:
    import psycopg
    conexion = psycopg.connect(
        host=os.environ.get("FARMACIA_DB_HOST", "localhost"),
        port=int(os.environ.get("FARMACIA_DB_PUERTO", "5432")),
        dbname=os.environ.get("FARMACIA_DB_NOMBRE", "farmacia"),
        user=os.environ.get("FARMACIA_DB_USUARIO", "robotin_gerente"),
        password=os.environ["ROBOTIN_GERENTE_PASSWORD"],
        options="-c search_path=farmacia,public",
    )
    tablas = {}
    with conexion, conexion.cursor() as cur:
        for nombre in nombres:
            cur.execute(f"SELECT * FROM {nombre}")
            cols = [c.name for c in cur.description]
            tablas[nombre] = pd.DataFrame(cur.fetchall(), columns=cols)
    return tablas


def escribir_csv(tablas: dict, carpeta) -> Path:
    destino = Path(carpeta)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, df in tablas.items():
        df.to_csv(destino / f"{nombre}.csv", index=False, encoding="utf-8")
    return destino
