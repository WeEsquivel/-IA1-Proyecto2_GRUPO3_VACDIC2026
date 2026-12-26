"""Carga de tablas, armado de ventas y series semanales.

Las ventas se arman en pandas a partir de un diccionario de tablas, venga de PostgreSQL,
de CSV o de la salida del módulo de limpieza (`limpieza.limpiar_base`).
"""
import os
import warnings

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

TABLAS = ["sucursal", "producto", "laboratorio", "venta", "detalle_venta", "promocion",
          "evento_sucursal", "abastecimiento", "inventario", "reporte_epidemiologico"]
FECHAS = {"venta": ["fecha"], "sucursal": ["fecha_apertura"], "promocion": ["fecha_inicio", "fecha_fin"],
          "evento_sucursal": ["fecha_inicio", "fecha_fin"], "inventario": ["fecha"],
          "abastecimiento": ["fecha_pedido", "fecha_entrega"], "reporte_epidemiologico": ["semana_inicio"]}
NUMEROS = {"venta": ["total"], "detalle_venta": ["cantidad", "precio_unitario", "descuento"],
           "producto": ["precio_venta", "costo"], "inventario": ["existencias"],
           "promocion": ["descuento_pct"], "reporte_epidemiologico": ["casos_ira"]}
ENTEROS = ["producto_id", "sucursal_id", "laboratorio_id", "venta_id"]

# Niveles donde se buscan quiebres: nombre -> columnas que identifican cada serie
NIVELES = {
    "sucursal": ["sucursal"],
    "producto": ["producto"],
    "categoria_region": ["categoria", "region"],
}


def url_desde_entorno() -> str | URL:
    """`FARMACIA_DB_URL`, o las variables que usa el módulo de limpieza.

    Así una sola configuración sirve para limpiar y para analizar:
    FARMACIA_DB_HOST, FARMACIA_DB_PUERTO, FARMACIA_DB_NOMBRE, FARMACIA_DB_USUARIO y
    ROBOTIN_GERENTE_PASSWORD (la contraseña nunca va en argumentos ni en archivos).
    """
    if os.environ.get("FARMACIA_DB_URL"):
        return os.environ["FARMACIA_DB_URL"]
    return URL.create(
        "postgresql+psycopg", username=os.environ.get("FARMACIA_DB_USUARIO", "robotin_gerente"),
        password=os.environ["ROBOTIN_GERENTE_PASSWORD"], host=os.environ.get("FARMACIA_DB_HOST", "localhost"),
        port=int(os.environ.get("FARMACIA_DB_PUERTO", "5432")),
        database=os.environ.get("FARMACIA_DB_NOMBRE", "farmacia"))


def cargar_tablas(url: str | None = None) -> dict[str, pd.DataFrame]:
    """Lee de PostgreSQL las tablas que usa el análisis."""
    motor = create_engine(url or url_desde_entorno())
    return {t: pd.read_sql(f"SELECT * FROM farmacia.{t}", motor) for t in TABLAS}


def tipificar(tablas: dict) -> dict[str, pd.DataFrame]:
    """Fechas y números reales, también cuando vienen de un CSV (todo texto) o ya limpios.

    Un valor ilegible queda vacío; las filas sin fecha o sin cantidad no entran a las ventas.
    """
    salida = {}
    for nombre, df in tablas.items():
        df = df.copy()
        for c in FECHAS.get(nombre, []):
            if c in df.columns:
                df[c] = pd.to_datetime(df[c], errors="coerce")
        for c in NUMEROS.get(nombre, []):
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        for c in ENTEROS:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
        salida[nombre] = df
    return salida


def armar_ventas(tablas: dict) -> pd.DataFrame:
    """Una fila por línea de venta con sucursal, región y datos del producto."""
    t = tipificar(tablas)
    sucursal = t["sucursal"][["sucursal_id", "nombre", "region"]].rename(columns={"nombre": "sucursal"})
    producto = t["producto"][["producto_id", "nombre", "presentacion", "categoria", "principio_activo"]
                             ].rename(columns={"nombre": "producto_nombre"})
    ventas = (t["detalle_venta"][["venta_id", "producto_id", "cantidad", "precio_unitario", "descuento"]]
              .merge(t["venta"][["venta_id", "fecha", "sucursal_id"]], on="venta_id")
              .merge(sucursal, on="sucursal_id").merge(producto, on="producto_id"))
    antes = len(ventas)
    ventas = ventas.dropna(subset=["fecha", "cantidad", "precio_unitario"])
    if len(ventas) < antes:
        warnings.warn(f"{antes - len(ventas)} de {antes} líneas de venta se descartaron por fecha, cantidad o "
                      "precio ilegible o vacío. Si no es lo esperado, limpie las tablas antes de analizar.",
                      stacklevel=2)
    ventas["descuento"] = ventas.descuento.fillna(0)
    ventas["monto"] = ventas.cantidad * ventas.precio_unitario * (1 - ventas.descuento / 100)
    ventas["producto"] = ventas.producto_nombre + " · " + ventas.presentacion
    for c in ("producto_id", "cantidad"):
        ventas[c] = ventas[c].astype(int)
    return ventas.drop(columns=["venta_id", "precio_unitario", "descuento"]).reset_index(drop=True)


def cargar_ventas(url: str | None = None) -> pd.DataFrame:
    return armar_ventas(cargar_tablas(url))


def series_semanales(ventas: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    """Unidades por semana (lunes a domingo); una columna por serie.

    Las semanas sin ventas valen 0 y las semanas incompletas de los extremos se
    descartan, porque parecerían caídas que no existen.
    """
    dia = ventas["fecha"].dt.normalize()
    semana = dia - pd.to_timedelta(dia.dt.weekday, unit="D")
    primera = dia.min() + pd.Timedelta(days=(7 - dia.min().weekday()) % 7)
    # lunes de la última semana que llega hasta el domingo
    ultima = dia.max() - pd.Timedelta(days=dia.max().weekday())
    if dia.max().weekday() != 6:
        ultima -= pd.Timedelta(days=7)
    tabla = ventas.assign(semana=semana).pivot_table(
        index="semana", columns=columnas, values="cantidad", aggfunc="sum", fill_value=0
    )
    return tabla.reindex(pd.date_range(primera, ultima, freq="7D"), fill_value=0)
