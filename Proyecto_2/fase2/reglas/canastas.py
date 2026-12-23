import pandas as pd

NIVELES = ("producto", "principio_activo", "categoria")


def _etiqueta(productos: pd.DataFrame, nivel: str) -> pd.Series:
    if nivel not in NIVELES:
        raise ValueError(f"nivel debe ser uno de {NIVELES}")
    base = productos.set_index("producto_id")
    if nivel == "producto":
        return base.index.to_series().astype(str)
    texto = base[nivel].fillna("").str.strip().str.lower()
    vacio = texto.isin(["", "no aplica"])
    # si no tiene dato se queda como producto
    return texto.where(~vacio, "producto " + base.index.to_series().astype(str))


def catalogo_de_items(productos: pd.DataFrame, nivel: str = "producto") -> pd.DataFrame:
    etiquetas = _etiqueta(productos, nivel)
    base = productos.set_index("producto_id").assign(item=etiquetas)
    base["margen"] = base["precio_venta"] - base["costo"]
    filas = []
    for item, grupo in base.groupby("item"):
        nombres = sorted(grupo["nombre"].unique())
        filas.append({
            "item": item,
            "nombre": nombres[0] if nivel == "producto" else item,
            "productos": [int(i) for i in grupo.index],
            "requiere_receta": bool(grupo["requiere_receta"].any()),
            "precio": float(grupo["precio_venta"].mean()),
            "costo": float(grupo["costo"].mean()),
            "margen": float(grupo["margen"].mean()),
        })
    return pd.DataFrame(filas).set_index("item")


def construir_canastas(detalle: pd.DataFrame, productos: pd.DataFrame, nivel: str = "producto") -> pd.Series:
    etiquetas = _etiqueta(productos, nivel)
    lineas = detalle[["venta_id", "producto_id"]].copy()
    lineas["item"] = lineas["producto_id"].map(etiquetas)
    lineas = lineas.dropna(subset=["item"]).drop_duplicates(["venta_id", "item"])
    return lineas.groupby("venta_id")["item"].agg(frozenset)
