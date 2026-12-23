import pandas as pd

from .canastas import catalogo_de_items

AVISO = "Es una sugerencia comercial y no sustituye la consulta con la tarjeta de Medicina."
ROLES = ("cliente", "farmaceutico", "gerente")
ORDEN = {"confianza": ["confianza", "lift"], "lift": ["lift", "confianza"]}


def disponibles_desde_inventario(inventario: pd.DataFrame, productos: pd.DataFrame, nivel: str = "producto",
                                 sucursal_id: int | None = None) -> set[str]:
    from .canastas import _etiqueta

    foto = inventario.sort_values("fecha").groupby(["producto_id", "sucursal_id"]).tail(1)
    if sucursal_id is not None:
        foto = foto[foto["sucursal_id"] == sucursal_id]
    con_stock = foto[foto["existencias"] > 0]["producto_id"].unique()
    etiquetas = _etiqueta(productos, nivel)
    return set(etiquetas[etiquetas.index.isin(con_stock)])


def candidatas(reglas: pd.DataFrame, semilla: set[str], orden: str = "confianza") -> pd.DataFrame:
    if reglas.empty:
        return pd.DataFrame(columns=["item", "soporte", "confianza", "lift"])
    aplican = reglas[reglas["antecedentes"].map(lambda a: set(a) <= semilla)]
    filas = []
    for _, r in aplican.iterrows():
        for item in r["consecuentes"]:
            if item not in semilla:
                filas.append({"item": item, "soporte": r["soporte"], "confianza": r["confianza"], "lift": r["lift"]})
    if not filas:
        return pd.DataFrame(columns=["item", "soporte", "confianza", "lift"])
    claves = ORDEN[orden]
    ordenadas = pd.DataFrame(filas).sort_values(claves, ascending=False)
    return ordenadas.drop_duplicates("item").reset_index(drop=True)


def _permitido(item: str, items: pd.DataFrame, rol: str, disponibles: set[str] | None) -> bool:
    if rol != "cliente":
        return True
    if items.loc[item, "requiere_receta"]:
        return False
    return disponibles is None or item in disponibles


def recomendar(reglas: pd.DataFrame, items: pd.DataFrame, semilla: set[str], n: int = 5, rol: str = "gerente",
               disponibles: set[str] | None = None, orden: str = "confianza",
               populares: list[str] | None = None) -> list[dict]:
    if rol not in ROLES:
        raise ValueError(f"rol debe ser uno de {ROLES}")
    encontradas = candidatas(reglas, set(semilla), orden)
    salida = []
    for _, fila in encontradas.iterrows():
        if fila["item"] not in items.index or not _permitido(fila["item"], items, rol, disponibles):
            continue
        info = items.loc[fila["item"]]
        salida.append({
            "item": fila["item"], "nombre": info["nombre"], "productos": info["productos"], "origen": "regla",
            "soporte": round(float(fila["soporte"]), 6), "confianza": round(float(fila["confianza"]), 6),
            "lift": round(float(fila["lift"]), 6), "requiere_receta": bool(info["requiere_receta"]),
        })
        if len(salida) == n:
            return salida
    for item in populares or []:
        if item in semilla or item not in items.index or any(r["item"] == item for r in salida):
            continue
        if not _permitido(item, items, rol, disponibles):
            continue
        info = items.loc[item]
        salida.append({
            "item": item, "nombre": info["nombre"], "productos": info["productos"], "origen": "mas_vendidos",
            "soporte": None, "confianza": None, "lift": None, "requiere_receta": bool(info["requiere_receta"]),
        })
        if len(salida) == n:
            break
    return salida


def resolver_item(texto: str, items: pd.DataFrame) -> str | None:
    from .normalizar import normalizar

    buscado = normalizar(texto)
    for item, fila in items.iterrows():
        if normalizar(str(fila["nombre"])) == buscado or normalizar(str(item)) == buscado:
            return item
    return None
