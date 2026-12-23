import argparse
from pathlib import Path

from . import canastas, combos, datos, evaluacion, exportar, minado


def leer_argumentos(argv=None):
    p = argparse.ArgumentParser(prog="reglas", description="Mina y exporta las reglas de asociación")
    p.add_argument("--nivel", choices=canastas.NIVELES, default="producto", help="qué cuenta como ítem de la canasta")
    p.add_argument("--algoritmo", choices=tuple(minado.ALGORITMOS), default="fpgrowth")
    p.add_argument("--soporte-min", type=float, default=0.005)
    p.add_argument("--confianza-min", type=float, default=0.2)
    p.add_argument("--largo-max", type=int, default=3, help="máximo de ítems por regla")
    p.add_argument("--semanas-prueba", type=int, default=4, help="semanas finales que se usan para evaluar")
    p.add_argument("--k", type=int, default=5, help="recomendaciones evaluadas por consulta")
    p.add_argument("--orden", choices=("confianza", "lift"), default="confianza")
    p.add_argument("--salida", default="../models/reglas")
    return p.parse_args(argv)


def ejecutar(tablas: dict, args) -> None:
    productos = tablas["productos"]
    items = canastas.catalogo_de_items(productos, args.nivel)
    todas = canastas.construir_canastas(tablas["detalle"], productos, args.nivel)

    antiguas, recientes, corte = evaluacion.dividir_por_fecha(tablas["ventas"], args.semanas_prueba)
    entrenamiento = todas[todas.index.isin(antiguas)]
    prueba = todas[todas.index.isin(recientes)]

    reglas_de_prueba = minado.minar_reglas(entrenamiento, args.soporte_min, args.confianza_min,
                                           args.algoritmo, args.largo_max)
    metricas = {
        "fecha_corte": corte.date().isoformat(),
        "canastas_entrenamiento": int(len(entrenamiento)),
        "canastas_prueba": int(len(prueba)),
        "reglas_de_entrenamiento": int(len(reglas_de_prueba)),
        "evaluacion": evaluacion.evaluar(reglas_de_prueba, entrenamiento, prueba, args.k, args.orden),
    }

    # para guardar se usan todas las ventas
    reglas = minado.minar_reglas(todas, args.soporte_min, args.confianza_min, args.algoritmo, args.largo_max)
    parametros = {"nivel": args.nivel, "algoritmo": args.algoritmo, "soporte_min": args.soporte_min,
                  "confianza_min": args.confianza_min, "largo_max": args.largo_max, "orden": args.orden,
                  "canastas": int(len(todas))}
    exportar.exportar(Path(args.salida), reglas, items, parametros, metricas, combos.proponer_combos(reglas, items),
                       evaluacion.mas_vendidos(todas))
    ev = metricas["evaluacion"]
    print(f"{len(reglas)} reglas guardadas en {args.salida}")
    print(f"Acierto@{ev['k']}: reglas {ev['acierto_reglas']:.1%}, más vendidos {ev['acierto_mas_vendidos']:.1%}")


def main(argv=None) -> None:
    args = leer_argumentos(argv)
    with datos.conectar() as conexion:
        ejecutar(datos.cargar(conexion), args)


if __name__ == "__main__":
    main()
