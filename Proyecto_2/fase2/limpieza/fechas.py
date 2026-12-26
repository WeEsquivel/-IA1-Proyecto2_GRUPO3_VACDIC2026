"""Regla 3 · Fechas: formatos mezclados y fechas imposibles.

Formatos aceptados: ISO (2026-01-31, 2026/01/31, 2026-01-31T10:30:00), día/mes/año con
/, - o . (31/01/2026, 31-01-26), meses en texto en español o inglés (31 de enero de 2026,
31-ene-2026, enero 31, 2026) y compacto (20260131).

- Año de 2 dígitos (14-08-50): hasta el año actual se toma como 20xx y más allá como 19xx (50 → 1950, 04 → 2004); así nadie nace en el futuro.
- 05/01/2026 es ambigua: se lee día primero (`Config.dia_primero`) y se cuenta como ambigua.
  Si un número es mayor que 12 no hay duda (31/01 o 01/31) y se usa el orden que sirva.
- Imposible (31/02/2026, mes 13, texto sin fecha, año fuera de rango) -> se rechaza: la celda
  queda vacía y el nulo lo trata la regla de nulos (si el campo es obligatorio, se elimina la fila).
- Si la columna ya viene con tipo fecha, solo se revisa el rango.
"""
from __future__ import annotations

import re
from datetime import date, datetime

import numpy as np
import pandas as pd
from pandas.api.types import is_datetime64_any_dtype

from .config import VERBO

MESES = {
    "enero": 1, "ene": 1, "jan": 1, "january": 1, "febrero": 2, "feb": 2, "february": 2,
    "marzo": 3, "mar": 3, "march": 3, "abril": 4, "abr": 4, "apr": 4, "april": 4,
    "mayo": 5, "may": 5, "junio": 6, "jun": 6, "june": 6, "julio": 7, "jul": 7, "july": 7,
    "agosto": 8, "ago": 8, "aug": 8, "august": 8, "septiembre": 9, "setiembre": 9, "sep": 9,
    "sept": 9, "september": 9, "octubre": 10, "oct": 10, "october": 10, "noviembre": 11,
    "nov": 11, "november": 11, "diciembre": 12, "dic": 12, "dec": 12, "december": 12,
}

_HORA = (r"(?:[T ,]+(\d{1,2}):(\d{2})(?::(\d{2})(?:[.,](\d{1,9}))?)?\s*([ap])?\.?\s?(?:m\.?)?)?"
         r"\s*(?:Z|[+-]\d{2}:?\d{2})?")
ISO = re.compile(r"^(\d{4})([-/.])(\d{1,2})[-/.](\d{1,2})" + _HORA + "$", re.I)
DMA = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})" + _HORA + "$", re.I)
COMPACTA = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
DIA_MES_TEXTO = re.compile(r"^(\d{1,2})\s*(?:de\s+)?-?([a-záéíóú]+)\.?-?\s*(?:de\s+|,\s*)?(\d{4})" + _HORA + "$", re.I)
MES_DIA_TEXTO = re.compile(r"^([a-záéíóú]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})" + _HORA + "$", re.I)


def _hora(g):
    """g = (h, m, s, fracción, a/p) -> (h, m, s, microsegundos) o None si es imposible."""
    h, m, s, frac, ampm = g
    if h is None:
        return 0, 0, 0, 0
    h, m, s = int(h), int(m), int(s or 0)
    micro = int((frac or "0").ljust(6, "0")[:6])
    if ampm:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if ampm.lower() == "p" else 0)
    return h, m, s, micro


def _construir(y, mo, d, hora):
    if hora is None:
        return None
    try:
        return datetime(int(y), int(mo), int(d), *hora)
    except ValueError:
        return None


def leer_fecha(valor, dia_primero: bool = True, pivote: int = 26):
    """-> (datetime | None, etiqueta de formato, ambigua)."""
    if isinstance(valor, pd.Timestamp):
        return valor.to_pydatetime(warn=False).replace(tzinfo=None), "tipo_fecha", False
    if isinstance(valor, datetime):
        return valor.replace(tzinfo=None), "tipo_fecha", False
    if isinstance(valor, date):
        return datetime(valor.year, valor.month, valor.day), "tipo_fecha", False
    if isinstance(valor, np.datetime64):
        t = pd.Timestamp(valor)
        return t.to_pydatetime(warn=False), "tipo_fecha", False
    if not isinstance(valor, str):
        return None, "no_es_fecha", False
    t = valor.strip()
    m = ISO.match(t)
    if m:
        y, sep, mo, d, *hr = m.groups()
        return _construir(y, mo, d, _hora(hr)), ("iso" if sep == "-" else "iso_otro"), False
    m = DMA.match(t)
    if m:
        a, b, y, *hr = m.groups()
        y = int(y) + (0 if len(m.group(3)) == 4 else (2000 if int(y) <= pivote else 1900))
        a, b = int(a), int(b)
        if a > 12 and b > 12:
            return None, "dia_mes_anio", False
        if a > 12:
            return _construir(y, b, a, _hora(hr)), "dia_mes_anio", False
        if b > 12:
            return _construir(y, a, b, _hora(hr)), "mes_dia_anio", False
        if a == b:
            return _construir(y, a, b, _hora(hr)), "dia_mes_anio", False
        d, mo = (a, b) if dia_primero else (b, a)
        return _construir(y, mo, d, _hora(hr)), ("dia_mes_anio" if dia_primero else "mes_dia_anio"), True
    m = COMPACTA.match(t)
    if m:
        return _construir(*m.groups(), (0, 0, 0, 0)), "compacta", False
    m = DIA_MES_TEXTO.match(t)
    if m:
        d, nombre, y, *hr = m.groups()
        mes = MESES.get(nombre.lower())
        return (_construir(y, mes, d, _hora(hr)) if mes else None), "mes_en_texto", False
    m = MES_DIA_TEXTO.match(t)
    if m:
        nombre, d, y, *hr = m.groups()
        mes = MESES.get(nombre.lower())
        return (_construir(y, mes, d, _hora(hr)) if mes else None), "mes_en_texto", False
    return None, "no_es_fecha", False


def convertir_fechas(serie: pd.Series, cfg) -> tuple:
    """-> (serie datetime64, estadísticas, ejemplos rechazados)."""
    minimo, maximo = pd.Timestamp(cfg.fecha_minima), pd.Timestamp(cfg.fecha_maxima)
    est = {"corregidas": 0, "rechazadas": 0, "ambiguas": 0, "formatos": {}}
    ejemplos: list = []
    if is_datetime64_any_dtype(serie):
        s = serie.dt.tz_localize(None) if getattr(serie.dt, "tz", None) is not None else serie
        fuera = s.notna() & ((s < minimo) | (s > maximo))
        est["rechazadas"] = int(fuera.sum())
        ejemplos = [str(v) for v in s[fuera].head(3)]
        return s.mask(fuera), est, ejemplos
    cache: dict = {}
    resultado, textos_ok = [], 0
    for v in serie:
        if v is None or (not isinstance(v, str) and pd.isna(v)):
            resultado.append(pd.NaT)
            continue
        clave = v if isinstance(v, str) else (type(v), v)
        if clave not in cache:
            dt, etiqueta, ambigua = leer_fecha(v, cfg.dia_primero, cfg.pivote_anio())
            if dt is not None and not (minimo <= pd.Timestamp(dt) <= maximo if 1700 < dt.year < 2260 else False):
                dt, etiqueta = None, "fuera_de_rango"
            cache[clave] = (pd.Timestamp(dt) if dt is not None else pd.NaT, etiqueta, ambigua)
        ts, etiqueta, ambigua = cache[clave]
        resultado.append(ts)
        if ts is pd.NaT or pd.isna(ts):
            est["rechazadas"] += 1
            if len(ejemplos) < 3 and str(v) not in ejemplos:
                ejemplos.append(str(v))
            continue
        est["formatos"][etiqueta] = est["formatos"].get(etiqueta, 0) + 1
        if etiqueta not in ("iso", "tipo_fecha"):
            est["corregidas"] += 1
        if ambigua:
            est["ambiguas"] += 1
    salida = pd.Series(resultado, index=serie.index, dtype="datetime64[ns]")
    return salida, est, ejemplos


def tratar_fechas(df: pd.DataFrame, tabla, cfg, rep) -> pd.DataFrame:
    df = df.copy()
    for col, tipo in tabla.columnas.items():
        if tipo != "fecha" or col not in df.columns:
            continue
        nuevo, est, ejemplos = convertir_fechas(df[col], cfg)
        df[col] = nuevo
        for clave in ("corregidas", "rechazadas", "ambiguas"):
            if est[clave]:
                rep.paso("fechas").setdefault(clave, 0)
                rep.paso("fechas")[clave] += est[clave]
        if est["formatos"]:
            f = rep.paso("fechas").setdefault("formatos", {})
            for k, n in est["formatos"].items():
                f[k] = f.get(k, 0) + n
        if est["rechazadas"]:
            rep.advertir(f"`{col}`: {est['rechazadas']} fecha(s) imposibles o ilegibles quedaron vacías "
                         f"(ej.: {', '.join(ejemplos)}).")
        if est["ambiguas"]:
            rep.advertir(f"`{col}`: {est['ambiguas']} fecha(s) con día y mes ≤ 12 se leyeron como "
                         f"{'día/mes' if cfg.dia_primero else 'mes/día'}.")
    if any(t == "fecha" for t in tabla.columnas.values()):
        rep.decidir("Fechas: se aceptan varios formatos y todas quedan como fecha real; si es imposible "
                    "(31/02, mes 13, texto), se vacía y la regla de nulos decide. Ambigua (05/01) = día primero.")
    for regla in tabla.orden_fechas:
        if regla.antes not in df.columns or regla.despues not in df.columns:
            continue
        mal = df[regla.antes].notna() & df[regla.despues].notna() & (df[regla.despues] < df[regla.antes])
        if not mal.any():
            continue
        rep.paso("fechas")["fuera_de_orden"] = rep.paso("fechas").get("fuera_de_orden", 0) + int(mal.sum())
        if regla.decision == "excluir":
            rep.rechazar(df[mal], f"`{regla.despues}` anterior a `{regla.antes}`")
            rep.sumar("fechas", "rechazadas", int(mal.sum()))
            df = df[~mal]
        elif regla.decision == "corregir":
            df.loc[mal, regla.despues] = pd.NaT
            rep.sumar("fechas", "corregidas", int(mal.sum()))
        rep.decidir(f"`{regla.despues}` no puede ser anterior a `{regla.antes}`: se {VERBO[regla.decision]}."
                    + (f" {regla.motivo}" if regla.motivo else ""))
    return df
