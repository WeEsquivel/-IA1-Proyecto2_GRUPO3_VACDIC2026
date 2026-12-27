"""CLI para explorar cortes, exportar datasets, comparar o calibrar clasificadores de abandono."""

import argparse
import json
from pathlib import Path

from .calibracion import (
    CRITERIOS_UMBRAL,
    METODOS_CALIBRACION,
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Etiquetas, variables, clasificadores y calibracion de abandono sin fuga temporal.")
    parser.add_argument("--explorar", action="store_true", help="Muestra rangos, brechas y balance por corte/horizonte.")
    parser.add_argument("--entrenar", action="store_true", help="Entrena linea base y tres clasificadores con particion temporal.")
    parser.add_argument("--calibrar", action="store_true", help="Calibra probabilidades y ajusta umbral sobre OOF temporal.")
    parser.add_argument("--modelo", choices=("auto", *MODELOS_CANDIDATOS), default="auto", help="Clasificador a calibrar (defecto: auto por PR-AUC OOF).")
    parser.add_argument("--metodo-calibracion", choices=("auto", *METODOS_CALIBRACION), default="auto", help="Metodo de calibracion (defecto: auto por Brier OOF).")
    parser.add_argument("--criterio-umbral", choices=CRITERIOS_UMBRAL, default="f2", help="Criterio para ajustar el umbral (defecto: f2).")
    parser.add_argument("--n-bins", type=int, default=10, help="Cantidad de bins para ECE y curva de confiabilidad.")
    parser.add_argument("--solo-resumen", action="store_true", help="En --calibrar, imprime solo el resumen tabular compacto.")
    parser.add_argument("--fecha-corte", type=str, help="Fecha de corte YYYY-MM-DD para exportar dataset.")
    parser.add_argument("--corte-test", type=str, help="Fecha de corte YYYY-MM-DD para holdout (defecto: ultima ventana completa).")
    parser.add_argument("--horizonte-dias", type=int, default=90, help="Ventana futura de abandono en dias (defecto: 90).")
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

    if not args.fecha_corte:
        parser.error("Debe indicar --explorar, --entrenar, --calibrar o --fecha-corte YYYY-MM-DD.")

    df = construir_dataset(tablas, args.fecha_corte, horizonte_dias=args.horizonte_dias)
    if args.csv_salida:
        salida = Path(args.csv_salida)
        salida.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(salida, index=False)

    print(json.dumps(resumen_dataset(df), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
