import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules, fpgrowth
from mlxtend.preprocessing import TransactionEncoder

ALGORITMOS = {"apriori": apriori, "fpgrowth": fpgrowth}
COLUMNAS = ["antecedentes", "consecuentes", "soporte", "confianza", "lift"]


def _validar(soporte_min: float, confianza_min: float, algoritmo: str) -> None:
    if not 0 < soporte_min <= 1:
        raise ValueError("soporte_min debe estar entre 0 y 1")
    if not 0 < confianza_min <= 1:
        raise ValueError("confianza_min debe estar entre 0 y 1")
    if algoritmo not in ALGORITMOS:
        raise ValueError(f"algoritmo debe ser uno de {tuple(ALGORITMOS)}")


def _matriz(canastas: pd.Series) -> pd.DataFrame:
    transacciones = [sorted(c) for c in canastas]
    codificador = TransactionEncoder()
    return pd.DataFrame(codificador.fit(transacciones).transform(transacciones), columns=codificador.columns_)


def minar_reglas(canastas: pd.Series, soporte_min: float, confianza_min: float,
                 algoritmo: str = "fpgrowth", largo_max: int = 3) -> pd.DataFrame:
    _validar(soporte_min, confianza_min, algoritmo)
    if len(canastas) == 0:
        return pd.DataFrame(columns=COLUMNAS)
    matriz = _matriz(canastas)
    frecuentes = ALGORITMOS[algoritmo](matriz, min_support=soporte_min, use_colnames=True, max_len=largo_max)
    if frecuentes.empty or (frecuentes["itemsets"].map(len) < 2).all():
        return pd.DataFrame(columns=COLUMNAS)
    reglas = association_rules(frecuentes, num_itemsets=len(matriz), metric="confidence",
                               min_threshold=confianza_min)
    reglas = reglas[reglas["lift"] > 1]
    salida = pd.DataFrame({
        "antecedentes": reglas["antecedents"].map(lambda s: tuple(sorted(s))),
        "consecuentes": reglas["consequents"].map(lambda s: tuple(sorted(s))),
        "soporte": reglas["support"],
        "confianza": reglas["confidence"],
        "lift": reglas["lift"],
    })
    return salida.sort_values(["lift", "confianza"], ascending=False).reset_index(drop=True)


def explorar_minimos(canastas: pd.Series, soportes: list[float], confianzas: list[float],
                     algoritmo: str = "fpgrowth") -> pd.DataFrame:
    filas = []
    for s in soportes:
        for c in confianzas:
            reglas = minar_reglas(canastas, s, c, algoritmo)
            filas.append({"soporte_min": s, "confianza_min": c, "reglas": len(reglas),
                          "lift_maximo": float(reglas["lift"].max()) if len(reglas) else 0.0})
    return pd.DataFrame(filas)
