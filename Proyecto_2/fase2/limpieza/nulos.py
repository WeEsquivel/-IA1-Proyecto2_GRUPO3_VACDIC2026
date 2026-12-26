"""Regla 1 · Valores nulos: cuándo se elimina y cuándo se imputa.

- Campo obligatorio vacío -> se elimina la fila. No se puede inventar una llave, una fecha de
  venta o un producto; una fila así no sirve para ningún análisis.
- Campo con estrategia de imputación -> se rellena (mediana, moda, cero, constante o mediana
  del grupo) y se anota en el reporte, con su justificación.
- El resto de los nulos se conserva: muchos son legítimos (cliente no identificado,
  pedido no surtido sin fecha de entrega, promoción sin sucursal).
"""
from __future__ import annotations

import pandas as pd

JUSTIFICACION = {
    "mediana": "mediana: resistente a valores extremos, adecuada para cantidades y precios",
    "moda": "moda: la categoría más frecuente, sin inventar valores nuevos",
    "cero": "cero: la ausencia equivale a «ninguno»",
    "constante": "valor constante indicado en la configuración",
    "mediana_por": "mediana del grupo: un precio o cantidad se parece más a los de su mismo grupo",
}


def tratar_nulos(df: pd.DataFrame, tabla, rep) -> pd.DataFrame:
    for col in tabla.obligatorias:
        if col not in df.columns:
            continue
        mascara = df[col].isna()
        if mascara.any():
            rep.rechazar(df[mascara], f"nulo en campo obligatorio «{col}»")
            rep.sumar("nulos", "eliminadas", int(mascara.sum()))
            df = df[~mascara]
        rep.decidir(f"`{col}` es obligatorio: si falta, la fila se elimina (no se puede inferir).")
    for col, estrategia in tabla.imputar.items():
        if col not in df.columns:
            continue
        base, _, arg = estrategia.partition(":")
        rep.decidir(f"`{col}` se imputa con {JUSTIFICACION.get(base, base)}.")
        mascara = df[col].isna()
        if not mascara.any():
            continue
        df = df.copy()
        if base == "mediana":
            df.loc[mascara, col] = df[col].median()
        elif base == "mediana_por":
            medianas = df.groupby(arg)[col].transform("median")
            df.loc[mascara, col] = medianas[mascara].fillna(df[col].median())
        elif base == "moda":
            moda = df[col].mode(dropna=True)
            if len(moda):
                df.loc[mascara, col] = moda.iloc[0]
        elif base == "cero":
            df.loc[mascara, col] = 0
        elif base == "constante":
            df.loc[mascara, col] = arg
        quedan = int(df[col].isna().sum())
        imputados = int(mascara.sum()) - quedan
        if imputados:
            rep.paso("nulos").setdefault("imputados", {})[col] = imputados
    return df
