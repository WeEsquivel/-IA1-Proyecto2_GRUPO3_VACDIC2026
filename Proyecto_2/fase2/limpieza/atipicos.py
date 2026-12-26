"""Regla 4 · Atípicos: reglas de negocio primero, estadística después.

1. Rango de negocio (`Rango`): lo imposible (cantidad ≤ 0, precio 0, descuento 150 %) no es
   un dato raro sino un error. Decisión por regla: excluir la fila o corregir con la mediana
   de su grupo (por ejemplo, la del producto).
2. IQR (`Iqr`): fuera de [Q1 − k·IQR, Q3 + k·IQR] dentro de cada grupo. Si el grupo es casi
   constante (IQR = 0) se usa un múltiplo de la mediana. Solo se evalúan grupos con datos
   suficientes. Decisión por regla: excluir, corregir o conservar y reportar.

Un valor raro pero posible (un pico de casos, una compra grande) se conserva y se reporta:
quitarlo cambiaría datos válidos.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import VERBO


def _numero(serie: pd.Series) -> pd.Series:
    return pd.to_numeric(serie, errors="coerce").astype(float)


def _mediana_grupo(df, col, grupo, buenos) -> pd.Series:
    valores = _numero(df[col]).where(buenos)
    global_ = valores.median() if valores.notna().any() else np.nan
    if grupo and grupo in df.columns:
        med = valores.groupby(df[grupo]).transform("median")
        return med.fillna(global_)
    return pd.Series(global_, index=df.index)


def _asignar(df, col, mask, valores):
    nuevos = valores[mask]
    if str(df[col].dtype) in ("Int64", "int64"):
        nuevos = nuevos.round()
    df.loc[mask, col] = nuevos.astype(df[col].dtype) if str(df[col].dtype) == "Int64" else nuevos


def _aplicar(df, col, mal, decision, grupo, rep, motivo):
    """Ejecuta la decisión sobre las filas marcadas. Devuelve el df."""
    n = int(mal.sum())
    if not n:
        return df
    if decision == "excluir":
        rep.rechazar(df[mal], motivo)
        rep.sumar("atipicos", "excluidos", n)
        return df[~mal]
    if decision == "corregir":
        med = _mediana_grupo(df, col, grupo, ~mal & df[col].notna())
        sin = mal & med.isna()
        if sin.any():
            rep.rechazar(df[sin], motivo + " (sin valores válidos para corregir)")
            rep.sumar("atipicos", "excluidos", int(sin.sum()))
        ok = mal & ~sin
        _asignar(df, col, ok, med)
        rep.sumar("atipicos", "corregidos", int(ok.sum()))
        return df[~sin]
    rep.sumar("atipicos", "conservados", n)
    return df


def tratar_rangos(df: pd.DataFrame, tabla, rep) -> pd.DataFrame:
    df = df.copy()
    for r in tabla.rangos:
        if r.columna not in df.columns:
            continue
        v = _numero(df[r.columna])
        mal = pd.Series(False, index=df.index)
        if r.minimo is not None:
            mal |= (v <= r.minimo) if r.minimo_exclusivo else (v < r.minimo)
        if r.maximo is not None:
            mal |= (v >= r.maximo) if r.maximo_exclusivo else (v > r.maximo)
        mal = mal & v.notna()
        n = int(mal.sum())
        if n:
            rep.paso("atipicos").setdefault("detectados_rango", {})
            d = rep.paso("atipicos")["detectados_rango"]
            d[r.columna] = d.get(r.columna, 0) + n
        lim_min = "" if r.minimo is None else ("> " if r.minimo_exclusivo else "≥ ") + f"{r.minimo:g}"
        lim_max = "" if r.maximo is None else ("< " if r.maximo_exclusivo else "≤ ") + f"{r.maximo:g}"
        limites = " y ".join(x for x in (lim_min, lim_max) if x)
        rep.decidir(f"`{r.columna}` debe ser {limites}: lo que no cumple se {VERBO[r.decision]}"
                    + (f" (mediana de `{r.grupo}`)" if r.decision == "corregir" and r.grupo else "")
                    + (f". {r.motivo}" if r.motivo else "."))
        df = _aplicar(df, r.columna, mal, r.decision, r.grupo, rep, f"fuera de rango «{r.columna}» ({limites})")
    return df


def _limites(valores: pd.Series, regla):
    q1, q3 = valores.quantile([0.25, 0.75])
    iqr = q3 - q1
    if iqr > 0:
        return q1 - regla.k * iqr, q3 + regla.k * iqr
    mediana = valores.median()
    if mediana > 0:
        return mediana / regla.razon_constante, mediana * regla.razon_constante
    return None


def tratar_iqr(df: pd.DataFrame, tabla, rep) -> pd.DataFrame:
    df = df.copy()
    for r in tabla.iqr:
        if r.columna not in df.columns:
            continue
        v = _numero(df[r.columna])
        mal = pd.Series(False, index=df.index)
        if r.grupo and r.grupo in df.columns:
            grupos = df.groupby(r.grupo, dropna=True).groups.values()
        else:
            grupos = [df.index]
        for idx in grupos:
            vals = v.loc[idx].dropna()
            if len(vals) < r.min_grupo:
                continue
            lim = _limites(vals, r)
            if lim is None:
                continue
            mal.loc[vals.index[(vals < lim[0]) | (vals > lim[1])]] = True
        n = int(mal.sum())
        if n:
            d = rep.paso("atipicos").setdefault("detectados_iqr", {})
            d[r.columna] = d.get(r.columna, 0) + n
        donde = f" dentro de cada `{r.grupo}`" if r.grupo else ""
        rep.decidir(f"`{r.columna}`: fuera de Q1 − {r.k:g}·IQR / Q3 + {r.k:g}·IQR{donde} (grupos de al menos "
                    f"{r.min_grupo} datos; si el IQR es 0, más de {r.razon_constante:g} veces la mediana o menos de su "
                    f"{r.razon_constante:g}-ava parte) se {VERBO[r.decision]}." + (f" {r.motivo}" if r.motivo else ""))
        df = _aplicar(df, r.columna, mal, r.decision, r.grupo, rep, f"atípico por IQR «{r.columna}»")
    return df


def tratar_contrastes(df: pd.DataFrame, tabla, fuente, cfg, rep) -> pd.DataFrame:
    """`fuente(nombre)` -> (bruto, limpio) de la otra tabla, o None."""
    from .tipos import a_numerico, limpiar_texto
    df = df.copy()
    for r in tabla.contrastes:
        if r.columna not in df.columns:
            continue
        rep.decidir(f"`{r.columna}` se contrasta con la mediana de `{r.tabla}.{r.columna_otra}` por `{r.llave}`: si es ≤ 0 o "
                    f"se aparta más de {r.razon:g} veces, se {VERBO[r.decision]}"
                    + (" con esa mediana." if r.decision == "corregir" else ".") + (f" {r.motivo}" if r.motivo else ""))
        datos = fuente(r.tabla)
        if datos is None or r.llave not in df.columns:
            continue
        otra = datos[0]
        if r.llave not in otra.columns or r.columna_otra not in otra.columns:
            continue
        num = lambda s: a_numerico(limpiar_texto(s, cfg.tokens_nulos)[0], False)[0]
        o = pd.DataFrame({"k": num(otra[r.llave]), "v": num(otra[r.columna_otra])})
        mediana = o[o["v"] > 0].groupby("k")["v"].median()
        ref = num(df[r.llave]).map(mediana)
        v = _numero(df[r.columna])
        mal = v.notna() & ref.notna() & ((v <= 0) | (v > ref * r.razon) | (v < ref / r.razon))
        n = int(mal.sum())
        if not n:
            continue
        d = rep.paso("atipicos").setdefault("detectados_contraste", {})
        d[r.columna] = d.get(r.columna, 0) + n
        if r.decision == "corregir":
            df.loc[mal, r.columna] = ref[mal]
            rep.sumar("atipicos", "corregidos", n)
        elif r.decision == "excluir":
            rep.rechazar(df[mal], f"«{r.columna}» no concuerda con `{r.tabla}`")
            rep.sumar("atipicos", "excluidos", n)
            df = df[~mal]
    return df
