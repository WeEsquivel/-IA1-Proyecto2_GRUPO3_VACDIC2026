"""Tabla de compras para 4 semanas y decisiones de precio o promoción con su evidencia."""
import numpy as np
import pandas as pd

from .datos import tipificar
from .explicar import efecto
from .pronostico import cortes, entrenar, predecir, pronosticar
from .variables import ETIQUETA

SERIE = ["producto_id", "sucursal_id"]


def error_4_semanas(X, modelo: str) -> pd.Series:
    """Desviación del error del total de 4 semanas, por producto, en validación."""
    errores = []
    for *_, entreno, prueba in cortes(X):
        p = prueba.assign(error=prueba[ETIQUETA] - predecir(entrenar(entreno, modelo), prueba))
        total = p.groupby([*SERIE, "origen"]).error.agg(["sum", "count"])
        errores.append(total[total["count"] == 4]["sum"])
    return pd.concat(errores).groupby(level="producto_id").std()


def tabla_compras(X, t: dict, modelo: str = "ridge", z: float = 1.65, corte=None) -> pd.DataFrame:
    """comprar = pronóstico 4 semanas + stock de seguridad (z * error) - existencias."""
    t = tipificar(t)
    demanda = pronosticar(X, modelo).groupby(SERIE).pronostico.sum()
    inv = t["inventario"].assign(fecha=pd.to_datetime(t["inventario"].fecha))
    if corte is not None:
        inv = inv[inv.fecha <= pd.Timestamp(corte)]
    existencias = inv.sort_values("fecha").groupby(SERIE).existencias.last()

    tabla = demanda.to_frame("pronostico_4_sem").join(existencias).reset_index()
    tabla["existencias"] = tabla.existencias.fillna(0).astype(int)
    tabla["stock_seguridad"] = z * tabla.producto_id.map(error_4_semanas(X, modelo))
    falta = tabla.pronostico_4_sem + tabla.stock_seguridad - tabla.existencias
    tabla["comprar"] = np.ceil(falta.clip(lower=0)).astype(int)

    productos = t["producto"].set_index("producto_id")
    tabla["producto"] = tabla.producto_id.map(productos.nombre + " · " + productos.presentacion)
    tabla["sucursal"] = tabla.sucursal_id.map(t["sucursal"].set_index("sucursal_id").nombre)
    tabla["laboratorio"] = tabla.producto_id.map(productos.laboratorio_id).map(
        t["laboratorio"].set_index("laboratorio_id").nombre)
    tabla["inversion_q"] = tabla.comprar * tabla.producto_id.map(productos.costo).astype(float)
    columnas = ["sucursal", "producto", "laboratorio", "pronostico_4_sem", "stock_seguridad",
                "existencias", "comprar", "inversion_q"]
    return tabla[columnas].round(1).sort_values(["sucursal", "comprar"], ascending=[True, False],
                                                ignore_index=True)


def margen_promociones(ventas, t: dict) -> pd.DataFrame:
    """Margen ganado o perdido por cada promoción frente a las 8 semanas previas."""
    t = tipificar(t)
    productos = t["producto"].set_index("producto_id")
    filas = []
    for p in t["promocion"].itertuples():
        aplica = (ventas.producto_id == p.producto_id if pd.notna(p.producto_id)
                  else ventas.categoria == p.categoria)
        if pd.notna(p.sucursal_id):
            nombre = t["sucursal"].set_index("sucursal_id").nombre[p.sucursal_id]
            aplica &= ventas.sucursal == nombre
        for producto in ventas[aplica].producto_id.unique():
            prod = productos.loc[producto]
            precio, costo = float(prod.precio_venta), float(prod.costo)
            filtro = aplica & (ventas.producto_id == producto)
            e = efecto(ventas, filtro, pd.Timestamp(p.fecha_inicio), pd.Timestamp(p.fecha_fin))
            if not e:
                continue
            en_periodo = filtro & ventas.fecha.dt.normalize().between(
                pd.Timestamp(p.fecha_inicio), pd.Timestamp(p.fecha_fin))
            v = ventas[en_periodo]
            margen = v.monto.sum() - v.cantidad.sum() * costo
            sin_promo = e["esperadas"] * (precio - costo)
            con_descuento = precio * (1 - float(p.descuento_pct) / 100) - costo
            filas.append({
                "promocion": p.nombre, "producto": prod.nombre,
                "descuento_pct": float(p.descuento_pct), "unidades": int(v.cantidad.sum()),
                "esperadas_sin_promo": e["esperadas"], "margen_q": round(margen, 2),
                "margen_esperado_q": round(sin_promo, 2),
                "diferencia_q": round(margen - sin_promo, 2),
                "veces_para_empatar": round((precio - costo) / con_descuento, 2)
                if con_descuento > 0 else np.inf})
    return pd.DataFrame(filas)


def decisiones(ventas, t: dict, causas: pd.DataFrame) -> list[dict]:
    """Una decisión por cada promoción, brote y sustitución con evidencia en los datos."""
    salida = []
    for p in margen_promociones(ventas, t).itertuples():
        gana = p.diferencia_q > 0
        salida.append({
            "decision": (f"Repetir «{p.promocion}» al {p.descuento_pct:.0f} %" if gana else
                         f"No repetir «{p.promocion}» al {p.descuento_pct:.0f} %"),
            "evidencia": (f"{p.producto}: {p.unidades} unidades contra {p.esperadas_sin_promo} "
                          f"esperadas; margen Q{p.margen_q:,.0f} contra Q{p.margen_esperado_q:,.0f} "
                          f"(diferencia Q{p.diferencia_q:,.0f}). Para empatar había que vender "
                          f"{p.veces_para_empatar} veces lo normal.")})
    fuertes = causas[causas.evidencia_fuerte]
    for c in fuertes[fuertes.tipo == "brote"].itertuples():
        salida.append({
            "decision": f"No descontar {c.afectado} durante un brote; asegurar existencias",
            "evidencia": (f"{c.causa}: {c.unidades} unidades contra {c.esperadas} esperadas "
                          f"({c.cambio_pct:+d} %), {c.efecto_q:+,.0f} Q en ventas.")})
    for c in fuertes[fuertes.tipo == "sustituto"].itertuples():
        salida.append({
            "decision": (f"Ante desabasto de marca, ofrecer {c.afectado} a su precio normal "
                         "y reforzar su inventario"),
            "evidencia": (f"{c.causa}: {c.afectado} vendió {c.unidades} contra {c.esperadas} "
                          f"esperadas ({c.cambio_pct:+d} %).")})
    return salida
