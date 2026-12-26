"""CLI para explorar cortes o exportar el dataset de abandono."""

import argparse
import json
from pathlib import Path

from .datos import cargar, conectar
from .etiquetas import construir_dataset, explorar_cortes, resumen_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Etiquetas y variables de abandono sin fuga temporal.")
    parser.add_argument("--explorar", action="store_true", help="Muestra rangos, brechas y balance por corte/horizonte.")
    parser.add_argument("--fecha-corte", type=str, help="Fecha de corte YYYY-MM-DD.")
    parser.add_argument("--horizonte-dias", type=int, default=90, help="Ventana futura de abandono en dias (defecto: 90).")
    parser.add_argument("--csv-salida", type=str, help="Ruta opcional para guardar el dataset CSV.")
    args = parser.parse_args()

    with conectar() as conexion:
        tablas = cargar(conexion)

    if args.explorar:
        print(json.dumps(explorar_cortes(tablas), indent=2, ensure_ascii=False))
        return

    if not args.fecha_corte:
        parser.error("Debe indicar --fecha-corte YYYY-MM-DD o --explorar.")

    df = construir_dataset(tablas, args.fecha_corte, horizonte_dias=args.horizonte_dias)
    if args.csv_salida:
        salida = Path(args.csv_salida)
        salida.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(salida, index=False)

    print(json.dumps(resumen_dataset(df), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
