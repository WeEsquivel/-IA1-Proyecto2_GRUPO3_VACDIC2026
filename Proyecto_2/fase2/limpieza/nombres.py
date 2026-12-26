"""Regla 5 · Nombres de laboratorio y producto inconsistentes.

«Bayer», «BAYER S.A.» y «bayer » son el mismo laboratorio. Se agrupan por una *clave*:
minúsculas, sin tildes ni signos, sin espacios repetidos y sin palabras de empresa
(S.A., Ltda., Laboratorios, Farma...; lista en `Config.sufijos_empresa`).

1. Tabla de equivalencias explícita (`Config.equivalencias[(tabla, columna)]`): manda sobre todo.
2. Misma clave -> mismo nombre.
3. Opcional (`Nombre.difuso`): claves muy parecidas (difflib, `umbral`) se funden.

Nombre final: el explícito de la tabla o, si no, la forma más frecuente sin sufijo de empresa
(«Pfizer» antes que «Pfizer Inc.»; ante empate, la que no esté toda en mayúsculas o minúsculas). Solo se reescribe un grupo que tenga más de una
forma escrita: los datos que ya son consistentes no se tocan.
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

import pandas as pd

from .texto import normalizar

MAX_UNICOS_DIFUSO = 2000


def _clave(valor, palabras: frozenset, frases: list) -> str:
    k = normalizar(valor)
    for frase in frases:
        k = re.sub(rf"\b{frase}\b", " ", k)
    tokens = [t for t in k.split() if t not in palabras]
    return " ".join(tokens) if tokens else normalizar(valor)


def _preparar_sufijos(cfg):
    suf = {normalizar(s) for s in cfg.sufijos_empresa}
    return frozenset(s for s in suf if " " not in s), [s for s in suf if " " in s]


def _mejor_forma(contador: Counter, clave: str = "") -> str:
    """La más frecuente. Si hay formas sin sufijo de empresa («Pfizer» frente a «Pfizer Inc.»), solo compiten esas."""
    sin_sufijo = [f for f in contador if normalizar(f) == clave]
    candidatas = sin_sufijo or list(contador)
    return sorted(candidatas, key=lambda f: (-contador[f], f.isupper() or f.islower(), len(f), f))[0]


def calcular_equivalencias(valores: pd.Series, cfg, explicitas=None, difuso=False, umbral=0.88) -> dict:
    """{variante: nombre final} solo para lo que cambia."""
    palabras, frases = _preparar_sufijos(cfg)
    explicitas = {normalizar(k): v for k, v in (explicitas or {}).items()}
    grupos: dict = {}
    forzados: dict = {}
    for forma, n in valores.value_counts().items():
        nf = normalizar(forma)
        if nf in explicitas:
            canonico = explicitas[nf]
            clave = _clave(canonico, palabras, frases)
            forzados[clave] = canonico
        else:
            clave = _clave(forma, palabras, frases)
        grupos.setdefault(clave, Counter())[forma] += int(n)
    if difuso and 1 < len(grupos) <= MAX_UNICOS_DIFUSO:
        orden = sorted(grupos, key=lambda k: -sum(grupos[k].values()))
        destino = {}
        for i, k in enumerate(orden):
            for anterior in orden[:i]:
                if destino.get(anterior, anterior) != anterior:
                    continue
                if SequenceMatcher(None, k, anterior).ratio() >= umbral:
                    destino[k] = anterior
                    break
        for k, a in destino.items():
            grupos[a].update(grupos.pop(k))
            if k in forzados and a not in forzados:
                forzados[a] = forzados.pop(k)
    mapa = {}
    for clave, formas in grupos.items():
        canonico = forzados.get(clave) or _mejor_forma(formas, clave)
        for forma in formas:
            if forma != canonico:
                mapa[forma] = canonico
    return mapa


def unificar_nombres(df: pd.DataFrame, tabla, cfg, rep) -> pd.DataFrame:
    df = df.copy()
    for regla in tabla.nombres:
        if regla.columna not in df.columns:
            continue
        validos = df[regla.columna].notna()
        if not validos.any():
            continue
        textos = df.loc[validos, regla.columna].astype(str)
        mapa = calcular_equivalencias(textos, cfg, cfg.equivalencias.get((tabla.nombre, regla.columna)),
                                      regla.difuso, regla.umbral)
        rep.decidir(f"`{regla.columna}`: se unifican las variantes que solo difieren en mayúsculas, tildes, signos, "
                    "espacios o sufijos de empresa"
                    + (f" y las muy parecidas (similitud ≥ {regla.umbral:g})" if regla.difuso else "")
                    + "; el nombre final es el de la tabla de equivalencias o, si no hay, el más frecuente.")
        if not mapa:
            continue
        cambia = textos.isin(mapa.keys())
        df.loc[cambia[cambia].index, regla.columna] = textos[cambia].map(mapa)
        rep.sumar("nombres", "unificados", int(cambia.sum()))
        rep.paso("nombres").setdefault("equivalencias", {}).setdefault(regla.columna, {}).update(mapa)
    return df
