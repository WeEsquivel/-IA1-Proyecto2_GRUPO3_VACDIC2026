"""Segmentacion K-means causal ajustada solo en entrenamiento y serializable a JSON/TS."""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

from .variables import VARIABLES

VARIABLES_KMEANS: tuple[str, ...] = (
    "recencia_dias",
    "frecuencia",
    "monto_total",
    "ticket_promedio",
    "categorias_distintas",
    "pct_receta",
)

VARIABLES_MODELO: tuple[str, ...] = (*VARIABLES, "segmento_kmeans")


def _etiquetar_centroide(z_dict: dict[str, float]) -> str:
    rec = z_dict["recencia_dias"]
    freq = z_dict["frecuencia"]
    monto = z_dict["monto_total"]
    receta = z_dict["pct_receta"]

    partes: list[str] = []
    if rec >= 0.7:
        partes.append("Enfriamiento o inactivo")
    elif rec <= -0.35:
        partes.append("Compra reciente")
    else:
        partes.append("Actividad regular")

    if monto >= 0.6 or freq >= 0.6:
        partes.append("alto valor")
    elif monto <= -0.45 and freq <= -0.4:
        partes.append("bajo gasto")
    elif receta >= 0.6:
        partes.append("enfocado en receta")

    return " - ".join(partes)


class SegmentadorKmeans:
    """Estandariza y agrupa clientes usando exclusivamente estadisticas de train."""

    def __init__(self, variables: tuple[str, ...] = VARIABLES_KMEANS) -> None:
        self.variables = tuple(variables)
        self.k: int = 1
        self.silueta: float | None = None
        self.media_: np.ndarray | None = None
        self.desviacion_: np.ndarray | None = None
        self.centroides_: np.ndarray | None = None
        self.etiquetas_: dict[str, str] = {}

    def _estandarizar(self, df: pd.DataFrame) -> np.ndarray:
        assert self.media_ is not None and self.desviacion_ is not None
        x = df[list(self.variables)].to_numpy(dtype=np.float64)
        return (x - self.media_) / self.desviacion_

    def fit(
        self,
        df_train: pd.DataFrame,
        k: int | None = None,
        k_candidatos: tuple[int, ...] = (2, 3, 4, 5),
        semilla: int = 42,
    ) -> "SegmentadorKmeans":
        x = df_train[list(self.variables)].to_numpy(dtype=np.float64)
        if len(x) == 0:
            raise ValueError("df_train vacio al ajustar SegmentadorKmeans.")

        self.media_ = x.mean(axis=0)
        desv = x.std(axis=0)
        self.desviacion_ = np.where(desv > 1e-12, desv, 1.0)
        z = (x - self.media_) / self.desviacion_

        n_unicos = int(len(np.unique(np.round(z, 8), axis=0)))
        if n_unicos < 2 or (k is not None and k <= 1):
            self.k = 1
            self.silueta = None
            self.centroides_ = z.mean(axis=0, keepdims=True)
            self.etiquetas_ = {"0": "Segmento unico"}
            return self

        if k is not None:
            k_final = min(int(k), n_unicos)
            km = KMeans(n_clusters=k_final, n_init=10, random_state=semilla)
            labels = km.fit_predict(z)
            self.silueta = (
                round(float(silhouette_score(z, labels)), 4)
                if 2 <= len(np.unique(labels)) < len(z)
                else None
            )
            centroides = km.cluster_centers_
        else:
            mejor_km: KMeans | None = None
            mejor_sil = -2.0
            for kc in k_candidatos:
                if kc < 2 or kc >= n_unicos:
                    continue
                km_c = KMeans(n_clusters=int(kc), n_init=10, random_state=semilla)
                lbl_c = km_c.fit_predict(z)
                if len(np.unique(lbl_c)) < 2 or len(np.unique(lbl_c)) >= len(z):
                    continue
                sil = float(silhouette_score(z, lbl_c))
                if sil > mejor_sil + 1e-9:
                    mejor_sil = sil
                    mejor_km = km_c
            if mejor_km is None:
                self.k = 1
                self.silueta = None
                self.centroides_ = z.mean(axis=0, keepdims=True)
                self.etiquetas_ = {"0": "Segmento unico"}
                return self
            self.silueta = round(mejor_sil, 4)
            centroides = mejor_km.cluster_centers_

        idx_rec = self.variables.index("recencia_dias") if "recencia_dias" in self.variables else 0
        idx_monto = self.variables.index("monto_total") if "monto_total" in self.variables else 0
        orden = sorted(
            range(len(centroides)),
            key=lambda i: (float(centroides[i, idx_rec]), -float(centroides[i, idx_monto])),
        )
        centroides_ord = centroides[orden]

        self.k = int(len(centroides_ord))
        self.centroides_ = centroides_ord
        self.etiquetas_ = {
            str(i): _etiquetar_centroide(
                {var: float(centroides_ord[i, j]) for j, var in enumerate(self.variables)}
            )
            for i in range(self.k)
        }
        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        if self.centroides_ is None:
            raise RuntimeError("SegmentadorKmeans no esta ajustado.")
        if df.empty:
            return np.array([], dtype=int)
        z = self._estandarizar(df)
        d2 = ((z[:, None, :] - self.centroides_[None, :, :]) ** 2).sum(axis=2)
        return np.argmin(d2, axis=1).astype(int)

    def agregar_columna(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["segmento_kmeans"] = self.transform(df)
        return out

    def parametros(self) -> dict[str, Any]:
        if self.media_ is None or self.desviacion_ is None or self.centroides_ is None:
            raise RuntimeError("SegmentadorKmeans no esta ajustado.")
        return {
            "variables": list(self.variables),
            "k": int(self.k),
            "silueta": self.silueta,
            "media": [round(float(v), 8) for v in self.media_],
            "desviacion": [round(float(v), 8) for v in self.desviacion_],
            "centroides": [
                [round(float(val), 8) for val in fila] for fila in self.centroides_
            ],
            "etiquetas": dict(self.etiquetas_),
        }