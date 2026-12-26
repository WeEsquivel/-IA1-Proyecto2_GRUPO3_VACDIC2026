"""Detección de quiebres: desviación respecto a la mediana móvil de semanas normales.

Para cada semana:
  esperado = mediana de las últimas `ventana` semanas NO anómalas
  z        = residuo de devianza de Poisson (adecuado para conteos pequeños)
La semana es anómala si |z| >= z_min y el cambio relativo >= cambio_min.
Un quiebre son al menos `min_semanas` semanas anómalas seguidas en la misma dirección.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .datos import NIVELES, series_semanales


@dataclass(frozen=True)
class Parametros:
    ventana: int = 8          # semanas normales usadas como referencia
    z_min: float = 2.5
    cambio_min: float = 0.40  # 40 % arriba o abajo de lo esperado
    min_semanas: int = 2      # una semana suelta se considera ruido
    min_esperado: float = 4   # series más pequeñas son demasiado ruidosas
    max_congelado: int = 16   # después, el cambio pasa a ser el nivel normal


def devianza(y: float, e: float) -> float:
    """Distancia con signo entre un conteo observado y el esperado."""
    log = y * np.log(y / e) if y > 0 else 0.0
    return float(np.sign(y - e) * np.sqrt(max(2 * (log - (y - e)), 0.0)))


def marcar(serie: pd.Series, p: Parametros = Parametros()) -> pd.DataFrame:
    """Devuelve observado, esperado, z y signo (-1, 0, 1) de cada semana."""
    y_todas = serie.to_numpy(dtype=float)
    normales: list[float] = []          # unidades de semanas normales
    esperado = np.full(len(serie), np.nan)
    z = np.zeros(len(serie))
    signo = np.zeros(len(serie), dtype=int)
    congeladas = 0
    for i, y in enumerate(y_todas):
        if len(normales) >= p.ventana:
            e = float(np.median(normales[-p.ventana:]))
            esperado[i] = e
            if e > 0:
                z[i] = devianza(y, e)
            if e >= p.min_esperado and abs(z[i]) >= p.z_min and abs(y - e) >= p.cambio_min * e:
                signo[i] = int(np.sign(y - e))
        if signo[i] == 0:
            normales.append(y)
            congeladas = 0
        else:
            congeladas += 1
            if congeladas >= p.max_congelado:
                desde = i - p.ventana + 1
                normales = list(y_todas[desde : i + 1])
                congeladas = 0
    return pd.DataFrame(
        {"observado": serie.to_numpy(), "esperado": esperado, "z": z, "signo": signo},
        index=serie.index,
    )


def episodios(marcas: pd.DataFrame, p: Parametros = Parametros()) -> list[dict]:
    """Agrupa semanas anómalas consecutivas de la misma dirección."""
    grupo = (marcas["signo"] != marcas["signo"].shift()).cumsum()
    salida = []
    for _, g in marcas.groupby(grupo):
        signo = g["signo"].iloc[0]
        if signo == 0 or len(g) < p.min_semanas:
            continue
        esperado, observado = g["esperado"].sum(), g["observado"].sum()
        salida.append({
            "direccion": "subida" if signo > 0 else "caída",
            "inicio": g.index[0],
            "fin": g.index[-1] + pd.Timedelta(days=6),
            "semanas": len(g),
            "esperado": round(float(esperado)),
            "observado": int(observado),
            "cambio_pct": round(float(observado / max(esperado, 1) - 1) * 100),
            "puntaje": round(float(abs(observado - esperado) / np.sqrt(max(esperado, 1))), 1),
        })
    return salida


def detectar(ventas: pd.DataFrame, p: Parametros = Parametros()) -> pd.DataFrame:
    """Busca quiebres en todos los niveles; los más fuertes quedan primero."""
    filas = []
    for nivel, columnas in NIVELES.items():
        tabla = series_semanales(ventas, columnas)
        for clave in tabla.columns:
            nombre = " / ".join(clave) if isinstance(clave, tuple) else clave
            for e in episodios(marcar(tabla[clave], p), p):
                filas.append({"nivel": nivel, "serie": nombre, **e})
    columnas = ["nivel", "serie", "direccion", "inicio", "fin", "semanas",
                "esperado", "observado", "cambio_pct", "puntaje"]
    return pd.DataFrame(filas, columns=columnas).sort_values(
        "puntaje", ascending=False, ignore_index=True)
