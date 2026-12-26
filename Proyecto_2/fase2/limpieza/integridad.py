"""Regla 6 · Integridad entre tablas: filas que apuntan a algo que no existe.

Después de limpiar las tablas padre (y de fusionar sus duplicados), una venta de una
sucursal que no existe o un detalle de una venta que se eliminó no se puede analizar. Cada
`Referencia` decide: `excluir` la fila o `anular` el valor (solo si la columna admite nulo).
"""
from __future__ import annotations

import pandas as pd

from .config import VERBO


def tratar_referencias(df: pd.DataFrame, tabla, limpias: dict, rep) -> pd.DataFrame:
    df = df.copy()
    for ref in tabla.referencias:
        if ref.columna not in df.columns:
            continue
        padre = limpias.get(ref.padre)
        if padre is None or ref.columna_padre not in padre.columns:
            rep.advertir(f"`{ref.columna}` no se pudo verificar: falta la tabla `{ref.padre}`.")
            continue
        huerfana = df[ref.columna].notna() & ~df[ref.columna].isin(padre[ref.columna_padre])
        n = int(huerfana.sum())
        rep.decidir(f"`{ref.columna}` debe existir en `{ref.padre}.{ref.columna_padre}`: si no, se {VERBO[ref.decision]}"
                    + (" la fila." if ref.decision == "excluir" else " el valor."))
        if not n:
            continue
        if ref.decision == "excluir":
            rep.rechazar(df[huerfana], f"`{ref.columna}` no existe en `{ref.padre}`")
            rep.sumar("integridad", "huerfanas_excluidas", n)
            df = df[~huerfana]
        else:
            df.loc[huerfana, ref.columna] = pd.NA
            rep.sumar("integridad", "huerfanas_anuladas", n)
    return df
