"""Módulo de limpieza de datos (Fase 2, Módulo 9).

Uso rápido:

    from limpieza import limpiar_base, CONFIG_FARMACIA
    limpias, reporte = limpiar_base(tablas, CONFIG_FARMACIA)
    reporte.guardar("reportes/limpieza")

Cada regla vive en su propio archivo (nulos, duplicados, fechas, atipicos, nombres,
integridad) y se prueba por separado. Los valores concretos de los datos (nombres de
laboratorios, fechas, precios) nunca se escriben en el código: todo sale de la
configuración por tabla (`config_farmacia.py`) o de los propios datos.
"""
from .config import Config, Contraste, Iqr, Nombre, OrdenFechas, Rango, Recalculo, Referencia, Tabla
from .config_farmacia import CONFIG_FARMACIA
from .pipeline import limpiar_base, limpiar_tabla
from .reporte import Reporte

__all__ = [
    "CONFIG_FARMACIA", "Config", "Contraste", "Iqr", "Nombre", "OrdenFechas", "Rango", "Recalculo", "Referencia",
    "Reporte", "Tabla", "limpiar_base", "limpiar_tabla",
]
