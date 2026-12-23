from collections import Counter

import pandas as pd

from .negocio import candidatas


def dividir_por_fecha(ventas: pd.DataFrame, semanas_prueba: int = 4):
    if semanas_prueba < 1:
        raise ValueError("semanas_prueba debe ser al menos 1")
    fechas = pd.to_datetime(ventas["fecha"])
    corte = fechas.max().normalize() - pd.Timedelta(weeks=semanas_prueba)
    antiguas = ventas.loc[fechas < corte, "venta_id"]
    recientes = ventas.loc[fechas >= corte, "venta_id"]
    return set(antiguas), set(recientes), corte


def mas_vendidos(canastas: pd.Series) -> list[str]:
    conteo = Counter(item for canasta in canastas for item in canasta)
    return [item for item, _ in sorted(conteo.items(), key=lambda par: (-par[1], par[0]))]


def evaluar(reglas: pd.DataFrame, entrenamiento: pd.Series, prueba: pd.Series, k: int = 5,
            orden: str = "confianza") -> dict:
    populares = mas_vendidos(entrenamiento)
    consultas = aciertos_reglas = aciertos_base = aciertos_mixto = con_reglas = 0
    for canasta in prueba:
        if len(canasta) < 2:
            continue
        for semilla in canasta:
            otros = canasta - {semilla}
            consultas += 1
            recomendados = list(candidatas(reglas, {semilla}, orden)["item"])[:k]
            base = [p for p in populares if p != semilla][:k]
            relleno = recomendados + [p for p in base if p not in recomendados]
            if recomendados:
                con_reglas += 1
            aciertos_reglas += bool(set(recomendados) & otros)
            aciertos_base += bool(set(base) & otros)
            aciertos_mixto += bool(set(relleno[:k]) & otros)

    def tasa(x):
        return round(x / consultas, 4) if consultas else 0.0

    return {
        "k": k,
        "consultas": consultas,
        "canastas_prueba": int(sum(len(c) >= 2 for c in prueba)),
        "acierto_reglas": tasa(aciertos_reglas),
        "acierto_mas_vendidos": tasa(aciertos_base),
        "acierto_reglas_con_relleno": tasa(aciertos_mixto),
        "cobertura_reglas": tasa(con_reglas),
        "supera_linea_base": tasa(aciertos_reglas) > tasa(aciertos_base),
    }
