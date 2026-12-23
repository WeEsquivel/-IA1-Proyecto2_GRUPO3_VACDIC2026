import os

import pandas as pd
import psycopg

CONSULTAS = {
    "ventas": "SELECT venta_id, fecha FROM venta",
    "detalle": "SELECT venta_id, producto_id FROM detalle_venta",
    "productos": "SELECT producto_id, nombre, principio_activo, categoria, precio_venta, costo, "
                 "requiere_receta FROM producto",
    "inventario": "SELECT producto_id, sucursal_id, fecha, existencias FROM inventario",
}


def conectar() -> psycopg.Connection:
    clave = os.environ.get("ROBOTIN_GERENTE_PASSWORD")
    if not clave:
        raise RuntimeError("Falta ROBOTIN_GERENTE_PASSWORD en el entorno.")
    return psycopg.connect(
        host=os.environ.get("FARMACIA_DB_HOST", "localhost"),
        port=os.environ.get("FARMACIA_DB_PUERTO", "5432"),
        dbname=os.environ.get("FARMACIA_DB_NOMBRE", "farmacia"),
        user=os.environ.get("FARMACIA_DB_USUARIO", "robotin_gerente"),
        password=clave,
        options="-c search_path=farmacia,public",
    )


def cargar(conexion: psycopg.Connection) -> dict[str, pd.DataFrame]:
    tablas = {}
    with conexion.cursor() as cursor:
        for nombre, sql in CONSULTAS.items():
            cursor.execute(sql)
            columnas = [c.name for c in cursor.description]
            tablas[nombre] = pd.DataFrame(cursor.fetchall(), columns=columnas)
    for nombre in ("precio_venta", "costo"):
        tablas["productos"][nombre] = tablas["productos"][nombre].astype(float)
    tablas["productos"]["requiere_receta"] = tablas["productos"]["requiere_receta"].astype(bool)
    return tablas
