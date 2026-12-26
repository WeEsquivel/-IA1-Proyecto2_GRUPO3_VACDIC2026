"""Dataset de abandono de clientes sin fuga de datos del futuro."""

from .datos import cargar, conectar, normalizar_tablas
from .etiquetas import (
    construir_dataset,
    construir_dataset_cortes,
    etiquetar_abandono,
    explorar_cortes,
    resumen_dataset,
)
from .variables import VARIABLES, calcular_variables

__all__ = [
    "VARIABLES",
    "calcular_variables",
    "cargar",
    "conectar",
    "construir_dataset",
    "construir_dataset_cortes",
    "etiquetar_abandono",
    "explorar_cortes",
    "normalizar_tablas",
    "resumen_dataset",
]
