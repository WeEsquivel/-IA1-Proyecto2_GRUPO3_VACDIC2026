"""Regla 1b · Un total vacío no se pierde si las líneas de la venta lo permiten.

total = suma de cantidad × precio × (1 − descuento / 100) de las líneas de la venta, **ya
limpias**. Es más fiable que imputar una mediana: es el dato que el sistema habría guardado.
Solo se recalcula si la venta conserva todas sus líneas: si alguna se excluyó (cantidad
negativa, 999...), el total sería incompleto y la venta queda con el total vacío.
"""
from __future__ import annotations

import pandas as pd

from .tipos import a_numerico, limpiar_texto


def _num(serie, cfg):
    s, _, _ = limpiar_texto(serie, cfg.tokens_nulos)
    return a_numerico(s, False)[0]


def totales_desde_detalle(bruto: pd.DataFrame, limpio: pd.DataFrame, regla, cfg) -> pd.Series:
    """{llave: total} de las ventas que conservan todas sus líneas."""
    necesarias = (regla.llave, regla.cantidad, regla.precio)
    if any(c not in bruto.columns or c not in limpio.columns for c in necesarias):
        return pd.Series(dtype=float)
    antes = _num(bruto.drop_duplicates()[regla.llave], cfg).value_counts()
    d = limpio.copy()
    d["_llave"] = _num(d[regla.llave], cfg)
    descuento = _num(d[regla.descuento], cfg).fillna(0) if regla.descuento in d.columns else 0.0
    d["_s"] = _num(d[regla.cantidad], cfg) * _num(d[regla.precio], cfg) * (1 - descuento / 100)
    despues = d.groupby("_llave").size()
    completas = despues[despues == antes.reindex(despues.index)].index
    return d[d["_llave"].isin(completas)].groupby("_llave")["_s"].sum().round(2)


def recalcular_nulos(df: pd.DataFrame, tabla, fuente, cfg, rep) -> pd.DataFrame:
    """`fuente(nombre)` -> (bruto, limpio) de la tabla de líneas, o None si no vino."""
    for regla in tabla.recalcular:
        if regla.columna not in df.columns:
            continue
        rep.decidir(f"`{regla.columna}` vacío se recalcula con la suma de las líneas de `{regla.detalle}` ya limpias "
                    "(cantidad × precio × (1 − descuento)), solo si la venta conserva todas sus líneas; si no, "
                    "queda vacío y la regla de nulos decide." + (f" {regla.motivo}" if regla.motivo else ""))
        faltan = df[regla.columna].isna()
        datos = fuente(regla.detalle) if faltan.any() else None
        if datos is None:
            continue
        totales = totales_desde_detalle(*datos, regla, cfg)
        nuevos = _num(df[tabla.clave_primaria[0]], cfg).map(totales)
        usar = faltan & nuevos.notna()
        if usar.any():
            df = df.copy()
            df.loc[usar, regla.columna] = nuevos[usar]
            rep.paso("nulos").setdefault("recalculados", {})[regla.columna] = int(usar.sum())
    return df
