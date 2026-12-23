import pandas as pd


def proponer_combos(reglas: pd.DataFrame, items: pd.DataFrame, n: int = 3) -> list[dict]:
    vistos = set()
    filas = []
    for _, r in reglas.iterrows():
        if len(r["antecedentes"]) != 1 or len(r["consecuentes"]) != 1:
            continue
        a, b = r["antecedentes"][0], r["consecuentes"][0]
        if (a, b) in vistos or (b, a) in vistos or a not in items.index or b not in items.index:
            continue
        vistos.add((a, b))
        margen = float(items.loc[a, "margen"] + items.loc[b, "margen"])
        filas.append({
            "items": [a, b], "nombres": [items.loc[a, "nombre"], items.loc[b, "nombre"]],
            "soporte": round(float(r["soporte"]), 6), "confianza": round(float(r["confianza"]), 6),
            "lift": round(float(r["lift"]), 6), "margen_unitario": round(margen, 2),
            "puntaje": round(float(r["lift"]) * margen, 4),
            "requiere_receta": bool(items.loc[a, "requiere_receta"] or items.loc[b, "requiere_receta"]),
        })
    ordenados = sorted(filas, key=lambda f: f["puntaje"], reverse=True)
    return ordenados[:n]
