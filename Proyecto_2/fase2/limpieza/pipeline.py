"""Orquesta las reglas en un orden fijo y arma el reporte.

Orden por tabla: tipos y texto -> fechas -> nombres -> nulos -> duplicados -> atípicos -> duplicados
(otra vez, porque corregir un atípico puede dejar dos filas iguales).
Entre tablas: los padres primero; luego se reasignan las llaves de duplicados fusionados y se
revisan las llaves huérfanas.
"""
from __future__ import annotations

import pandas as pd
from pandas.api.types import is_bool_dtype, is_numeric_dtype

from . import atipicos, duplicados, fechas, integridad, nombres, nulos, recalculo
from .reporte import Reporte, contar_nulos
from .texto import espacios
from .tipos import a_booleano, a_numerico, es_nulo_crudo, limpiar_texto


def _nulos_antes(df, tabla, cfg) -> dict:
    return {c: int(es_nulo_crudo(df[c], cfg.tokens_nulos).sum())
            for c in df.columns if es_nulo_crudo(df[c], cfg.tokens_nulos).any()}


def _tipos(df, tabla, cfg, rep):
    df = df.copy()
    df.columns = [espacios(c) for c in df.columns]
    for col in tabla.columnas:
        if col not in df.columns:
            rep.advertir(f"la columna configurada `{col}` no existe en los datos.")
    for col, tipo in tabla.columnas.items():
        if col not in df.columns:
            continue
        s = df[col]
        if not (s.dtype == object or str(s.dtype) in ("str", "string")):
            if tipo in ("entero", "decimal") and not is_numeric_dtype(s):
                pass
            else:
                continue
        s, tokens, con_espacios = limpiar_texto(s, cfg.tokens_nulos)
        if tokens:
            rep.paso("tipos").setdefault("tokens_a_nulo", {})[col] = tokens
        if con_espacios:
            rep.paso("tipos").setdefault("espacios", {})[col] = con_espacios
        if tipo in ("entero", "decimal"):
            s, malos = a_numerico(s, tipo == "entero")
            if malos:
                rep.paso("tipos").setdefault("numericos_invalidos", {})[col] = malos
        elif tipo == "booleano" and not is_bool_dtype(s):
            s, malos = a_booleano(s, cfg.tokens_verdadero, cfg.tokens_falso)
            if malos:
                rep.paso("tipos").setdefault("booleanos_invalidos", {})[col] = malos
        df[col] = s
    if rep.paso("tipos"):
        rep.decidir('Texto: espacios sobrantes fuera; "", "N/A", "null", "-" y similares son nulos; los números '
                    "y booleanos escritos como texto pasan a su tipo (lo ilegible queda vacío y lo trata la regla de nulos).")
    return df


def _reasignar(df, tabla, remapeos, rep):
    """Las llaves de padres fusionados (laboratorio repetido, venta duplicada) pasan a la que quedó."""
    for ref in tabla.referencias:
        mapa = remapeos.get(ref.padre)
        if mapa and ref.columna in df.columns:
            cambia = df[ref.columna].isin(mapa.keys())
            if cambia.any():
                df = df.copy()
                df.loc[cambia, ref.columna] = df.loc[cambia, ref.columna].map(mapa)
                rep.sumar("integridad", "reasignadas", int(cambia.sum()))
    return df


def limpiar_tabla(df: pd.DataFrame, tabla, cfg, rep, remapeos=None, fuente=None) -> tuple:
    """Aplica las reglas a una tabla. Devuelve (df, remapeo de llaves fusionadas)."""
    df = df.reset_index(drop=True)
    df = _tipos(df, tabla, cfg, rep)
    df = _reasignar(df, tabla, remapeos or {}, rep)       # antes de duplicados: los detalles de una venta repetida también se repiten
    df = fechas.tratar_fechas(df, tabla, cfg, rep)
    df = nombres.unificar_nombres(df, tabla, cfg, rep)
    df = recalculo.recalcular_nulos(df, tabla, fuente or (lambda n: None), cfg, rep)
    df = nulos.tratar_nulos(df, tabla, rep)
    df, remapeo = duplicados.tratar_duplicados(df, tabla, rep)
    df = atipicos.tratar_contrastes(df, tabla, fuente or (lambda n: None), cfg, rep)
    df = atipicos.tratar_rangos(df, tabla, rep)
    df = atipicos.tratar_iqr(df, tabla, rep)
    # corregir un atípico puede dejar dos filas iguales: segunda pasada para que el resultado sea estable
    df, remapeo2 = duplicados.tratar_duplicados(df, tabla, rep)
    remapeo.update(remapeo2)
    return df, remapeo


def limpiar_base(tablas: dict, cfg, origen: str = "") -> tuple:
    """`tablas`: {nombre: DataFrame}. Devuelve ({nombre: DataFrame limpio}, Reporte)."""
    reporte = Reporte(cfg.version_reglas, origen)
    previos: dict = {}

    def fuente(nombre):
        """(bruto, limpio) de otra tabla, limpiada aparte (sin su reporte) para contrastar o recalcular."""
        if nombre not in tablas or nombre not in cfg.tablas:
            return None
        if nombre not in previos:
            bruto = tablas[nombre].reset_index(drop=True)
            tmp = Reporte("previo").nueva_tabla(nombre, len(bruto), {})
            previos[nombre] = (bruto, limpiar_tabla(bruto, cfg.tablas[nombre], cfg, tmp)[0])
        return previos[nombre]

    limpias: dict = {}
    remapeos: dict = {}
    for nombre in cfg.orden_proceso():
        if nombre not in tablas:
            continue
        tabla = cfg.tablas[nombre]
        bruto = tablas[nombre].reset_index(drop=True)
        rep = reporte.nueva_tabla(nombre, len(bruto), _nulos_antes(bruto, tabla, cfg))
        df, remapeo = limpiar_tabla(bruto, tabla, cfg, rep, remapeos, fuente)
        remapeos[nombre] = remapeo
        df = integridad.tratar_referencias(df, tabla, limpias, rep)
        df = df.reset_index(drop=True)
        rep.cerrar(df)
        limpias[nombre] = df
    for nombre, df in tablas.items():
        if nombre not in cfg.tablas:
            reporte.advertencias.append(f"La tabla `{nombre}` no tiene reglas en la configuración: se dejó sin cambios.")
            limpias[nombre] = df
    for nombre in cfg.tablas:
        if nombre not in tablas:
            reporte.advertencias.append(f"La tabla `{nombre}` de la configuración no vino en los datos.")
    return limpias, reporte
