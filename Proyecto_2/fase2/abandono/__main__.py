"""CLI para explorar cortes, exportar datasets, comparar, calibrar o exportar a ONNX."""

import argparse
import json
from pathlib import Path

from .calibracion import (
    COSTO_CAMPANA_DEFECTO,
    CRITERIOS_UMBRAL,
    MARGEN_60D_DEFECTO,
    METODOS_CALIBRACION,
    TASA_RESCATE_DEFECTO,
    calibrar_y_ajustar_umbral,
    formatear_resumen_calibracion,
)
from .datos import cargar, conectar
from .entrenamiento import (
    MODELOS_CANDIDATOS,
    evaluar_clasificadores,
    formatear_tabla_comparativa,
    particion_temporal,
)
from .etiquetas import construir_dataset, explorar_cortes, resumen_dataset
from .exportacion import OPSET_DEFECTO, OPSET_ML_DEFECTO, exportar_modelo_onnx

SALIDA_MODELOS_DEFECTO = Path(__file__).resolve().parents[2] / "models" / "abandono"


def main() -> None:
    parser = argparse.ArgumentParser(description="Etiquetas, variables, clasificadores, calibracion y exportacion ONNX de abandono.")
    parser.add_argument("--explorar", action="store_true", help="Muestra rangos, brechas y balance por corte/horizonte.")
    parser.add_argument("--entrenar", action="store_true", help="Entrena lineas base y cuatro clasificadores con particion temporal.")
    parser.add_argument("--calibrar", action="store_true", help="Calibra probabilidades y ajusta umbral sobre OOF temporal.")
    parser.add_argument("--exportar", action="store_true", help="Exporta modelo.onnx y metrics.json y valida paridad ONNX.")
    parser.add_argument("--modelo", choices=("auto", *MODELOS_CANDIDATOS), default="auto", help="Clasificador (defecto: auto por OOF PR-AUC).")
    parser.add_argument("--metodo-calibracion", choices=("auto", *METODOS_CALIBRACION), default="auto", help="Metodo de calibracion (defecto: auto).")
    parser.add_argument("--criterio-umbral", choices=CRITERIOS_UMBRAL, default="costo", help="Criterio para ajustar el umbral (defecto: costo).")
    parser.add_argument("--costo-campana", type=float, default=COSTO_CAMPANA_DEFECTO, help="Costo de contactar un cliente en GTQ (defecto: 25.0).")
    parser.add_argument("--margen-60d", type=float, default=MARGEN_60D_DEFECTO, help="Margen esperado en riesgo a 60 dias en GTQ (defecto: 200.0).")
    parser.add_argument("--tasa-rescate", type=float, default=TASA_RESCATE_DEFECTO, help="Fraccion recuperada al contactar a un cliente en fuga (defecto: 0.40).")
    parser.add_argument("--k-segmentos", type=int, default=None, help="Numero fijo de segmentos K-means (defecto: auto por silueta en train).")
    parser.add_argument("--salida-dir", type=str, default=str(SALIDA_MODELOS_DEFECTO), help="Carpeta destino para modelo.onnx y metrics.json.")
    parser.add_argument("--clientes-riesgo-csv", type=str, default=None, help="Ruta opcional para exportar la lista de clientes en riesgo por segmento.")
    parser.add_argument("--opset", type=int, default=OPSET_DEFECTO, help="Opset principal ONNX (defecto: 17).")
    parser.add_argument("--opset-ml", type=int, default=OPSET_ML_DEFECTO, help="Opset ai.onnx.ml (defecto: 3).")
    parser.add_argument("--tolerancia-onnx", type=float, default=1e-4, help="Tolerancia maxima abs sklearn vs ONNX.")
    parser.add_argument("--n-bins", type=int, default=10, help="Cantidad de bins para ECE y curva de confiabilidad.")
    parser.add_argument("--solo-resumen", action="store_true", help="En --calibrar, imprime solo el resumen tabular compacto.")
    parser.add_argument("--fecha-corte", type=str, help="Fecha de corte YYYY-MM-DD para exportar dataset.")
    parser.add_argument("--corte-test", type=str, help="Fecha de corte YYYY-MM-DD para holdout (defecto: ultima ventana completa).")
    parser.add_argument("--horizonte-dias", type=int, default=60, help="Ventana futura de abandono en dias (defecto: 60).")
    parser.add_argument("--paso-dias", type=int, default=30, help="Separacion en dias entre cortes de entrenamiento (defecto: 30).")
    parser.add_argument("--min-historia-dias", type=int, default=90, help="Historia minima antes del primer corte de entrenamiento.")
    parser.add_argument("--solo-activos", action="store_true", help="Entrena y evalua solo clientes con recencia <= horizonte.")
    parser.add_argument("--umbral", type=float, default=0.5, help="Umbral de probabilidad para --entrenar (defecto: 0.5).")
    parser.add_argument("--semilla", type=int, default=42, help="Semilla aleatoria reproducible.")
    parser.add_argument("--csv-salida", type=str, help="Ruta opcional para guardar el dataset CSV.")
    parser.add_argument("--salida-json", type=str, help="Ruta opcional para guardar el reporte JSON.")
    args = parser.parse_args()

    with conectar() as conexion:
        tablas = cargar(conexion)

    nombres_suc = (
        {int(r["sucursal_id"]): str(r["nombre"]) for _, r in tablas["sucursal"].iterrows()}
        if "sucursal" in tablas and not tablas["sucursal"].empty
        else {}
    )

    if args.explorar:
        print(json.dumps(explorar_cortes(tablas), indent=2, ensure_ascii=False))
        return

    if args.entrenar:
        df_train, df_test, meta = particion_temporal(
            tablas,
            fecha_corte_test=args.corte_test,
            horizonte_dias=args.horizonte_dias,
            paso_dias=args.paso_dias,
            min_historia_dias=args.min_historia_dias,
            solo_activos=args.solo_activos,
        )
        resultado = evaluar_clasificadores(
            df_train,
            df_test,
            horizonte_dias=args.horizonte_dias,
            semilla=args.semilla,
            umbral=args.umbral,
            incluir_cv=True,
            k_segmentos=args.k_segmentos,
        )
        reporte = {"particion": meta, **resultado}
        if args.salida_json:
            salida = Path(args.salida_json)
            salida.parent.mkdir(parents=True, exist_ok=True)
            salida.write_text(json.dumps(reporte, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        print(json.dumps(reporte, indent=2, ensure_ascii=False))
        print("\n=== Resumen holdout (* mejor clasificador por PR-AUC) ===")
        print(formatear_tabla_comparativa(resultado))
        return

    if args.calibrar:
        df_train, df_test, meta = particion_temporal(
            tablas,
            fecha_corte_test=args.corte_test,
            horizonte_dias=args.horizonte_dias,
            paso_dias=args.paso_dias,
            min_historia_dias=args.min_historia_dias,
            solo_activos=args.solo_activos,
        )
        resultado = calibrar_y_ajustar_umbral(
            df_train,
            df_test,
            nombre_modelo=args.modelo,
            metodo_calibracion=args.metodo_calibracion,
            criterio_umbral=args.criterio_umbral,
            horizonte_dias=args.horizonte_dias,
            semilla=args.semilla,
            n_bins=args.n_bins,
            costo_campana=args.costo_campana,
            margen_60d=args.margen_60d,
            tasa_rescate=args.tasa_rescate,
            k_segmentos=args.k_segmentos,
        )
        reporte = {"particion": meta, **resultado}
        if args.salida_json:
            salida = Path(args.salida_json)
            salida.parent.mkdir(parents=True, exist_ok=True)
            salida.write_text(json.dumps(reporte, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        if not args.solo_resumen:
            print(json.dumps(reporte, indent=2, ensure_ascii=False))
            print()
        print(formatear_resumen_calibracion(resultado))
        return

    if args.exportar:
        df_train, df_test, meta = particion_temporal(
            tablas,
            fecha_corte_test=args.corte_test,
            horizonte_dias=args.horizonte_dias,
            paso_dias=args.paso_dias,
            min_historia_dias=args.min_historia_dias,
            solo_activos=args.solo_activos,
        )
        metricas = exportar_modelo_onnx(
            df_train,
            df_test,
            salida_dir=args.salida_dir,
            meta_particion=meta,
            nombre_modelo=args.modelo,
            metodo_calibracion=args.metodo_calibracion,
            criterio_umbral=args.criterio_umbral,
            horizonte_dias=args.horizonte_dias,
            semilla=args.semilla,
            n_bins=args.n_bins,
            opset=args.opset,
            opset_ml=args.opset_ml,
            tolerancia=args.tolerancia_onnx,
            costo_campana=args.costo_campana,
            margen_60d=args.margen_60d,
            tasa_rescate=args.tasa_rescate,
            k_segmentos=args.k_segmentos,
            nombres_sucursales=nombres_suc,
            clientes_riesgo_csv=args.clientes_riesgo_csv,
        )
        resumen = {
            "salida_dir": str(args.salida_dir),
            "clasificador": metricas["clasificador"],
            "fecha_corte": metricas["fecha_corte"],
            "horizonte_dias": metricas["horizonte_dias"],
            "umbral": metricas["umbral"],
            "criterio_umbral": metricas["criterio_umbral"],
            "variables": metricas["variables"],
            "k_segmentos": metricas["segmentacion_kmeans"]["k"],
            "matriz_confusion": metricas["matriz_confusion"],
            "holdout_umbral": metricas["holdout"]["calibrado_umbral_optimo"],
            "holdout_activos_umbral": metricas["holdout_activos"].get("calibrado_umbral_optimo"),
            "importancia_permutacion_top5": metricas["importancia_permutacion"][:5],
            "explicacion_cliente_ejemplo": metricas["explicacion_cliente_ejemplo"],
            "total_clientes_en_riesgo": metricas["clientes_riesgo_por_segmento"]["total_clientes_en_riesgo"],
            "onnx": metricas["onnx"],
        }
        print(json.dumps(resumen, indent=2, ensure_ascii=False))
        return

    if not args.fecha_corte:
        parser.error("Debe indicar --explorar, --entrenar, --calibrar, --exportar o --fecha-corte YYYY-MM-DD.")

    df = construir_dataset(tablas, args.fecha_corte, horizonte_dias=args.horizonte_dias)
    if args.csv_salida:
        salida = Path(args.csv_salida)
        salida.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(salida, index=False)

    print(json.dumps(resumen_dataset(df), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()