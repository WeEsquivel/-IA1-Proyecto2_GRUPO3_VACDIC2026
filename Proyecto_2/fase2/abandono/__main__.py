"""CLI para explorar cortes, exportar datasets o comparar clasificadores de abandono."""

import argparse
import json
from pathlib import Path

from .datos import cargar, conectar
from .entrenamiento import (
    evaluar_clasificadores,
    formatear_tabla_comparativa,
    particion_temporal,
)
from .etiquetas import construir_dataset, explorar_cortes, resumen_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Etiquetas, variables y clasificadores de abandono sin fuga temporal.")
    parser.add_argument("--explorar", action="store_true", help="Muestra rangos, brechas y balance por corte/horizonte.")
    parser.add_argument("--entrenar", action="store_true", help="Entrena linea base y tres clasificadores con particion temporal.")
    parser.add_argument("--fecha-corte", type=str, help="Fecha de corte YYYY-MM-DD para exportar dataset.")
    parser.add_argument("--corte-test", type=str, help="Fecha de corte YYYY-MM-DD para holdout (defecto: ultima ventana completa).")
    parser.add_argument("--horizonte-dias", type=int, default=90, help="Ventana futura de abandono en dias (defecto: 90).")
    parser.add_argument("--paso-dias", type=int, default=30, help="Separacion en dias entre cortes de entrenamiento (defecto: 30).")
    parser.add_argument("--min-historia-dias", type=int, default=90, help="Historia minima antes del primer corte de entrenamiento.")
    parser.add_argument("--solo-activos", action="store_true", help="Entrena y evalua solo clientes con recencia <= horizonte.")
    parser.add_argument("--umbral", type=float, default=0.5, help="Umbral de probabilidad para metricas binarias (defecto: 0.5).")
    parser.add_argument("--semilla", type=int, default=42, help="Semilla aleatoria reproducible.")
    parser.add_argument("--csv-salida", type=str, help="Ruta opcional para guardar el dataset CSV.")
    parser.add_argument("--salida-json", type=str, help="Ruta opcional para guardar el reporte JSON de entrenamiento.")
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

    if not args.fecha_corte:
        parser.error("Debe indicar --explorar, --entrenar o --fecha-corte YYYY-MM-DD.")

    df = construir_dataset(tablas, args.fecha_corte, horizonte_dias=args.horizonte_dias)
    if args.csv_salida:
        salida = Path(args.csv_salida)
        salida.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(salida, index=False)

    print(json.dumps(resumen_dataset(df), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
