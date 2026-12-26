"""Pronóstico de 4 semanas: líneas base contra modelos de regresión, validando en el tiempo."""
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import PoissonRegressor, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .variables import CLAVES, ETIQUETA

CATEGORICAS = ["producto_id", "sucursal_id", "categoria"]
# líneas base: la columna de variables que se usa tal cual como pronóstico
BASES = {"base_ultima_semana": "rezago_0", "base_media_4": "media_4"}
MODELOS = {
    "ridge": lambda: Ridge(alpha=10.0),
    "bosque": lambda: RandomForestRegressor(
        n_estimators=200, min_samples_leaf=10, max_features=0.5, n_jobs=-1, random_state=0),
    "boosting": lambda: HistGradientBoostingRegressor(
        loss="poisson", learning_rate=0.03, max_iter=200, min_samples_leaf=50, random_state=0),
    "poisson": lambda: PoissonRegressor(alpha=0.1, max_iter=1000),
}


def crear(nombre: str):
    """El escalado y la codificación se ajustan solo con los datos de entrenamiento."""
    if nombre not in MODELOS:
        raise ValueError(f"Modelo desconocido: {nombre}. Opciones: {', '.join(MODELOS)}")

    def numericas(X):
        return [c for c in X.columns if c not in CATEGORICAS]

    previo = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAS),
        ("num", StandardScaler(), numericas)])
    return make_pipeline(previo, MODELOS[nombre]())


def _x(filas):
    return filas.drop(columns=[c for c in [*CLAVES, ETIQUETA, "region"]
                               if c in filas.columns and c not in CATEGORICAS])


def entrenar(filas, nombre):
    return crear(nombre).fit(_x(filas), filas[ETIQUETA])


def predecir(modelo, filas) -> np.ndarray:
    return np.clip(modelo.predict(_x(filas)), 0, None)


def cortes(X, semanas=8, n=3):
    """n ventanas de prueba consecutivas al final de la historia.

    Entrenamiento: semanas objetivo hasta el corte. Prueba: orígenes desde el corte.
    """
    ultima = X.loc[X[ETIQUETA].notna(), "semana"].max()
    for i in reversed(range(n)):
        fin = ultima - pd.Timedelta(weeks=i * semanas)
        corte = fin - pd.Timedelta(weeks=semanas)
        entreno = X[X.semana <= corte]
        prueba = X[(X.origen >= corte) & (X.semana <= fin)]
        yield corte, fin, entreno.dropna(subset=[ETIQUETA]), prueba.dropna(subset=[ETIQUETA])


def comparar(X, modelos=tuple(MODELOS), semanas=8, n=3) -> pd.DataFrame:
    """MAE y RMSE de cada línea base y modelo, por ventana de prueba."""
    filas = []
    for corte, fin, entreno, prueba in cortes(X, semanas, n):
        predicciones = {b: prueba[col].to_numpy() for b, col in BASES.items()}
        for m in modelos:
            predicciones[m] = predecir(entrenar(entreno, m), prueba)
        for nombre, p in predicciones.items():
            error = prueba[ETIQUETA].to_numpy() - p
            filas.append({"prueba_desde": corte + pd.Timedelta(weeks=1), "prueba_hasta": fin,
                          "modelo": nombre, "MAE": np.abs(error).mean(),
                          "RMSE": np.sqrt((error ** 2).mean())})
    return pd.DataFrame(filas)


def resumen(comparacion: pd.DataFrame) -> pd.DataFrame:
    """Promedio de las ventanas y mejora frente a la mejor línea base (positivo = mejor)."""
    r = comparacion.groupby("modelo")[["MAE", "RMSE"]].mean().sort_values("MAE")
    mejor_base = r.loc[list(BASES), "MAE"].min()
    r["mejora_MAE_pct"] = (1 - r.MAE / mejor_base) * 100
    return r


def pronosticar(X, nombre: str) -> pd.DataFrame:
    """Entrena con todo lo conocido y pronostica las 4 semanas después del último origen."""
    futuras = X[X.origen == X.origen.max()]
    modelo = entrenar(X.dropna(subset=[ETIQUETA]), nombre)
    return futuras[["producto_id", "sucursal_id", "semana", "h"]].assign(
        pronostico=predecir(modelo, futuras), modelo=nombre).reset_index(drop=True)
