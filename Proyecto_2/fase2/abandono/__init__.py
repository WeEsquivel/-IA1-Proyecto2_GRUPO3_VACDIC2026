"""Dataset, entrenamiento, calibracion y exportacion ONNX de abandono sin fuga temporal."""

from .calibracion import (
    CRITERIOS_UMBRAL,
    METODOS_CALIBRACION,
    CalibradorProbabilidad,
    calcular_ece,
    calcular_metricas_calibracion,
    calibrar_y_ajustar_umbral,
    formatear_resumen_calibracion,
    generar_predicciones_oof_temporal,
    seleccionar_umbral,
)
from .datos import cargar, conectar, normalizar_tablas
from .entrenamiento import (
    MODELOS_CANDIDATOS,
    calcular_metricas,
    construir_modelos,
    evaluar_clasificadores,
    formatear_tabla_comparativa,
    generar_cortes_entrenamiento,
    particion_temporal,
)
from .etiquetas import (
    construir_dataset,
    construir_dataset_cortes,
    etiquetar_abandono,
    explorar_cortes,
    resumen_dataset,
)
from .exportacion import (
    OPSET_DEFECTO,
    OPSET_ML_DEFECTO,
    calcular_importancia_variables,
    convertir_a_onnx,
    exportar_modelo_onnx,
    extraer_probabilidades_onnx,
    verificar_paridad_onnx,
)
from .variables import VARIABLES, calcular_variables

__all__ = [
    "CRITERIOS_UMBRAL",
    "METODOS_CALIBRACION",
    "MODELOS_CANDIDATOS",
    "OPSET_DEFECTO",
    "OPSET_ML_DEFECTO",
    "VARIABLES",
    "CalibradorProbabilidad",
    "calcular_ece",
    "calcular_importancia_variables",
    "calcular_metricas",
    "calcular_metricas_calibracion",
    "calcular_variables",
    "calibrar_y_ajustar_umbral",
    "cargar",
    "conectar",
    "construir_dataset",
    "construir_dataset_cortes",
    "construir_modelos",
    "convertir_a_onnx",
    "etiquetar_abandono",
    "evaluar_clasificadores",
    "explorar_cortes",
    "exportar_modelo_onnx",
    "extraer_probabilidades_onnx",
    "formatear_resumen_calibracion",
    "formatear_tabla_comparativa",
    "generar_cortes_entrenamiento",
    "generar_predicciones_oof_temporal",
    "normalizar_tablas",
    "particion_temporal",
    "resumen_dataset",
    "seleccionar_umbral",
    "verificar_paridad_onnx",
]
