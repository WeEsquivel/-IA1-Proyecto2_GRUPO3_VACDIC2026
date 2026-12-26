"""Pasa cada columna a su tipo y detecta nulos escritos como texto ("N/A", "-", "")."""
from __future__ import annotations

import re
from decimal import Decimal

import numpy as np
import pandas as pd

from .texto import espacios


def _es_texto(valor) -> bool:
    return isinstance(valor, str)


def es_nulo_crudo(serie: pd.Series, tokens) -> pd.Series:
    """Nulo de verdad o texto que significa "sin dato"."""
    vacio = serie.isna()
    como_texto = serie.map(lambda v: _es_texto(v) and espacios(v).lower() in tokens)
    return vacio | como_texto.astype(bool)


def limpiar_texto(serie: pd.Series, tokens) -> tuple:
    """Espacios simples y tokens de nulo -> NaN. Devuelve (serie, tokens_a_nulo, textos_con_espacios)."""
    nulos_texto = serie.map(lambda v: _es_texto(v) and espacios(v).lower() in tokens).astype(bool)
    original = serie.astype(object)
    nueva = original.map(lambda v: espacios(v) if _es_texto(v) else v).astype(object)
    cambiados = original.map(lambda v: _es_texto(v)).astype(bool) & (original != nueva) & ~nulos_texto
    nueva[nulos_texto] = np.nan
    return nueva, int(nulos_texto.sum()), int(cambiados.sum())


_MONEDA = re.compile(r"(?i)\b(gtq|usd|q|us\$)\b|[$€£]")


def _a_numero(valor):
    if valor is None or (isinstance(valor, float) and np.isnan(valor)):
        return np.nan
    if isinstance(valor, bool):
        return float(valor)
    if isinstance(valor, (int, float, np.integer, np.floating, Decimal)):
        return float(valor)
    texto = _MONEDA.sub("", str(valor)).replace(" ", "").replace("\u00a0", "")
    texto = re.sub(r"^Q(?=[\d.,-])", "", texto)
    if not texto:
        return np.nan
    if "," in texto and "." in texto:
        decimal = "," if texto.rfind(",") > texto.rfind(".") else "."
        miles = "." if decimal == "," else ","
        texto = texto.replace(miles, "").replace(decimal, ".")
    elif "," in texto:
        texto = texto.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", texto) else texto.replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return np.nan


def a_numerico(serie: pd.Series, entero: bool) -> tuple:
    """Devuelve (serie, inválidos). Inválido = texto que no es número (o decimal en columna entera)."""
    ya_nulo = serie.isna()
    unicos = pd.unique(serie.dropna())
    mapa = {u: _a_numero(u) for u in unicos}
    numeros = serie.map(lambda v: mapa.get(v, np.nan) if not pd.isna(v) else np.nan).astype(float)
    invalidos = numeros.isna() & ~ya_nulo
    if entero:
        no_entero = numeros.notna() & (numeros != numeros.round())
        invalidos |= no_entero
        numeros[no_entero] = np.nan
        return numeros.astype("Int64"), int(invalidos.sum())
    return numeros, int(invalidos.sum())


def a_booleano(serie: pd.Series, verdadero, falso) -> tuple:
    def convertir(v):
        if pd.isna(v):
            return pd.NA
        if isinstance(v, (bool, np.bool_)):
            return bool(v)
        t = espacios(v).lower()
        if t in verdadero:
            return True
        if t in falso:
            return False
        return None
    convertidos = serie.map(convertir)
    invalidos = convertidos.map(lambda v: v is None)
    convertidos = convertidos.map(lambda v: pd.NA if v is None else v).astype("boolean")
    return convertidos, int(invalidos.sum())
