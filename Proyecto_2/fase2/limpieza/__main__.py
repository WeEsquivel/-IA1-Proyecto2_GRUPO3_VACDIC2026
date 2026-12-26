"""Uso:

    python -m limpieza --entrada datos_practica/ --salida salida/
    python -m limpieza --bd --salida salida/          (usa FARMACIA_DB_* y ROBOTIN_GERENTE_PASSWORD)

Escribe `salida/datos/<tabla>.csv` (limpios), `salida/reporte_limpieza.json|md` y
`salida/rechazados/<tabla>.csv`. No toca la entrada.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from .cargar import desde_bd, desde_csv, escribir_csv
from .config_farmacia import CONFIG_FARMACIA
from .pipeline import limpiar_base


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="limpieza", description="Limpia los datos de la farmacia y genera el reporte.")
    origen = p.add_mutually_exclusive_group(required=True)
    origen.add_argument("--entrada", help="carpeta con un CSV por tabla")
    origen.add_argument("--bd", action="store_true", help="leer de PostgreSQL (variables de entorno)")
    p.add_argument("--salida", required=True, help="carpeta donde se escribe todo")
    p.add_argument("--mes-primero", action="store_true", help="leer 05/01/2026 como 1 de mayo (por defecto, 5 de enero)")
    args = p.parse_args(argv)

    cfg = replace(CONFIG_FARMACIA, dia_primero=not args.mes_primero)
    nombres = list(cfg.tablas)
    tablas = desde_bd(nombres) if args.bd else desde_csv(args.entrada, nombres)
    if not tablas:
        print("No se encontró ninguna tabla conocida en la entrada.", file=sys.stderr)
        return 2
    limpias, reporte = limpiar_base(tablas, cfg, "PostgreSQL" if args.bd else str(args.entrada))
    salida = Path(args.salida)
    escribir_csv(limpias, salida / "datos")
    reporte.guardar(salida)
    for nombre, t in reporte.tablas.items():
        print(f"{nombre:<24} {t.filas_antes:>7} -> {t.filas_despues:<7}")
    print(f"\nReporte: {salida / 'reporte_limpieza.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
