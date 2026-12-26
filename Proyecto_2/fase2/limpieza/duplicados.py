"""Regla 2 · Duplicados exactos, por llave y lógicos.

- Exacto: todas las columnas iguales (después de unificar texto, fechas y números) -> se
  conserva la primera.
- Por llave primaria: la misma llave con contenido distinto -> se conserva la fila más completa.
- Lógico: la misma venta registrada dos veces con diferencias menores. Se define con
  `clave_logica` (fechas al minuto, textos normalizados, decimales a 2 posiciones) y solo entre
  filas con valor en `logica_exige`. Se conserva la más completa.

Cuando se elimina una fila con otra llave, se devuelve el mapa {llave quitada: llave conservada}
para reasignar las tablas hijas.
"""
from __future__ import annotations

import pandas as pd
from pandas.api.types import is_datetime64_any_dtype, is_float_dtype

from .texto import clave_texto


def _orden_por_completitud(df: pd.DataFrame):
    """Más datos primero; a igualdad, la que tenga menos textos en MAYÚSCULAS (la copia ensuciada
    suele ser la que está gritando); a igualdad, la primera del archivo."""
    completitud = df.notna().sum(axis=1)
    gritos = df.apply(lambda col: col.map(lambda v: isinstance(v, str) and len(v) > 2 and v.isupper() and v.replace(" ", "").isalpha())
                      ).sum(axis=1)
    return df.assign(_c=completitud, _g=gritos).sort_values(["_c", "_g"], ascending=[False, True], kind="stable").index


def _normalizar_clave(df: pd.DataFrame, columnas) -> pd.DataFrame:
    partes = {}
    for c in columnas:
        s = df[c]
        if is_datetime64_any_dtype(s):
            s = s.dt.floor("min")
        elif is_float_dtype(s):
            s = s.round(2)
        elif s.dtype == object or str(s.dtype) in ("str", "string"):
            s = s.map(lambda v: clave_texto(v) if isinstance(v, str) else v)
        partes[c] = s
    return pd.DataFrame(partes)


def _quitar_por_clave(df, columnas, evaluar, pk):
    """Quita las filas repetidas según `columnas`. Devuelve (df, quitadas, remapeo)."""
    if not len(df):
        return df, df.iloc[0:0], {}
    clave = _normalizar_clave(df, columnas)
    elegibles = evaluar & clave.notna().all(axis=1)
    clave_ok = clave[elegibles]
    repetidas = clave_ok.duplicated(keep=False)
    if not repetidas.any():
        return df, df.iloc[0:0], {}
    orden = [i for i in _orden_por_completitud(df) if i in set(clave_ok[repetidas].index)]
    ordenado = clave_ok.loc[orden]
    grupo = ordenado.groupby(list(ordenado.columns), sort=False).ngroup()
    es_primera = ~grupo.duplicated(keep="first")
    quitar_idx = grupo.index[~es_primera]
    remapeo = {}
    if pk and len(pk) == 1:
        pk_col = pk[0]
        conservada = df.loc[grupo.index, pk_col].groupby(grupo.values).transform("first")
        for idx in quitar_idx:
            viejo, nuevo = df.at[idx, pk_col], conservada.at[idx]
            if pd.notna(viejo) and pd.notna(nuevo) and viejo != nuevo:
                remapeo[viejo] = nuevo
    mascara = df.index.isin(quitar_idx)
    return df[~mascara], df[mascara], remapeo


def tratar_duplicados(df: pd.DataFrame, tabla, rep) -> tuple:
    remapeo: dict = {}
    # 1) exactos
    exactos = df.duplicated(keep="first")
    if exactos.any():
        rep.rechazar(df[exactos], "duplicado exacto")
        rep.sumar("duplicados", "exactos", int(exactos.sum()))
        df = df[~exactos]
    rep.decidir("Duplicado exacto: se conserva la primera fila y se quitan las demás.")
    # 2) misma llave primaria con contenido distinto
    pk = tuple(c for c in tabla.clave_primaria if c in df.columns)
    if pk:
        df, quitadas, _ = _quitar_por_clave(df, pk, pd.Series(True, index=df.index), ())
        if len(quitadas):
            rep.rechazar(quitadas, "misma llave primaria con otro contenido")
            rep.sumar("duplicados", "por_clave", len(quitadas))
        rep.decidir("Misma llave primaria con otro contenido: se conserva la fila con más datos completos.")
    # 2b) clave única de negocio (nombre, correo...): se unifica y se reasigna a las tablas hijas
    unica = tuple(c for c in tabla.clave_unica if c in df.columns)
    if unica and len(unica) == len(tabla.clave_unica):
        df, quitadas, remapeo_u = _quitar_por_clave(df, unica, pd.Series(True, index=df.index), pk)
        remapeo.update(remapeo_u)
        if len(quitadas):
            rep.rechazar(quitadas, "repite la clave única: " + ", ".join(unica))
            rep.sumar("duplicados", "por_clave", len(quitadas))
        rep.decidir("Clave única (" + ", ".join(unica) + "): la repetida se fusiona con la fila más completa y "
                    "las tablas hijas apuntan a la que queda.")
    # 3) lógicos
    logica = tuple(c for c in tabla.clave_logica if c in df.columns)
    if logica and len(logica) == len(tabla.clave_logica):
        exige = [c for c in tabla.logica_exige if c in df.columns]
        evaluar = df[exige].notna().all(axis=1) if exige else pd.Series(True, index=df.index)
        df, quitadas, remapeo_l = _quitar_por_clave(df, logica, evaluar, pk)
        remapeo.update(remapeo_l)
        if len(quitadas):
            rep.rechazar(quitadas, "duplicado lógico: " + ", ".join(logica))
            rep.sumar("duplicados", "logicos", len(quitadas))
        rep.decidir("Duplicado lógico (misma " + ", ".join(logica) + "): se conserva la fila con más datos completos"
                    + (f"; solo se evalúa si hay valor en {', '.join(exige)}." if exige else "."))
    return df, remapeo
