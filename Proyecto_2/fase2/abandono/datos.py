"""Carga y normalizacion de tablas necesarias para el modelo de abandono."""

import os

import pandas as pd
import psycopg

CONSULTAS = {
    "cliente": (
        "SELECT cliente_id, afiliado_lealtad, fecha_registro FROM cliente"
    ),
    "venta": (
        "SELECT venta_id, fecha, cliente_id, total, sucursal_id FROM venta"
    ),
    "detalle_venta": (
        "SELECT venta_id, producto_id, cantidad, descuento FROM detalle_venta"
    ),
    "producto": (
        "SELECT producto_id, categoria, requiere_receta FROM producto"
    ),
    "sucursal": (
        "SELECT sucursal_id, nombre FROM sucursal"
    ),
    "promocion": (
        "SELECT promocion_id, producto_id, categoria, sucursal_id, "
        "fecha_inicio, fecha_fin, descuento_pct FROM promocion"
    ),
}

TABLAS_REQUERIDAS = ("cliente", "venta", "detalle_venta", "producto")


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


def _a_fecha(serie: pd.Series) -> pd.Series:
    if serie.empty:
        return pd.Series(pd.DatetimeIndex([], dtype="datetime64[ns]"), index=serie.index)
    fechas = pd.to_datetime(serie, errors="coerce", format="mixed")
    if getattr(fechas.dt, "tz", None) is not None:
        fechas = fechas.dt.tz_localize(None)
    return fechas.dt.normalize()


def _a_bool(serie: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(serie):
        return serie.fillna(False).astype(bool)
    texto = serie.astype(str).str.strip().str.lower()
    return texto.isin({"true", "1", "t", "si", "sí", "yes"})


def normalizar_tablas(tablas: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    faltantes = [t for t in TABLAS_REQUERIDAS if t not in tablas]
    if faltantes:
        raise ValueError(f"Faltan tablas requeridas: {', '.join(faltantes)}")

    cliente = tablas["cliente"].copy()
    cliente["cliente_id"] = pd.to_numeric(cliente["cliente_id"], errors="coerce").astype("Int64")
    cliente["afiliado_lealtad"] = _a_bool(cliente["afiliado_lealtad"])
    cliente["fecha_registro"] = _a_fecha(cliente["fecha_registro"])

    venta = tablas["venta"].copy()
    venta["venta_id"] = pd.to_numeric(venta["venta_id"], errors="coerce").astype("Int64")
    venta["cliente_id"] = pd.to_numeric(venta["cliente_id"], errors="coerce").astype("Int64")
    venta["fecha"] = _a_fecha(venta["fecha"])
    venta["total"] = pd.to_numeric(venta["total"], errors="coerce").astype(float)
    if "sucursal_id" in venta.columns:
        venta["sucursal_id"] = pd.to_numeric(venta["sucursal_id"], errors="coerce").astype("Int64")
    else:
        venta["sucursal_id"] = pd.Series(0, index=venta.index, dtype="Int64")

    detalle = tablas["detalle_venta"].copy()
    detalle["venta_id"] = pd.to_numeric(detalle["venta_id"], errors="coerce").astype("Int64")
    detalle["producto_id"] = pd.to_numeric(detalle["producto_id"], errors="coerce").astype("Int64")
    detalle["cantidad"] = pd.to_numeric(detalle["cantidad"], errors="coerce").astype(float)
    if "descuento" in detalle.columns:
        detalle["descuento"] = pd.to_numeric(detalle["descuento"], errors="coerce").fillna(0.0).astype(float)
    else:
        detalle["descuento"] = pd.Series(0.0, index=detalle.index, dtype=float)

    producto = tablas["producto"].copy()
    producto["producto_id"] = pd.to_numeric(producto["producto_id"], errors="coerce").astype("Int64")
    producto["categoria"] = producto["categoria"].astype(str).str.strip()
    producto["requiere_receta"] = _a_bool(producto["requiere_receta"])

    if "sucursal" in tablas and not tablas["sucursal"].empty:
        sucursal = tablas["sucursal"].copy()
        sucursal["sucursal_id"] = pd.to_numeric(sucursal["sucursal_id"], errors="coerce").astype("Int64")
        sucursal["nombre"] = sucursal["nombre"].astype(str).str.strip()
    else:
        sucursal = pd.DataFrame(
            {
                "sucursal_id": pd.Series(dtype="Int64"),
                "nombre": pd.Series(dtype="object"),
            }
        )

    if "promocion" in tablas and not tablas["promocion"].empty:
        promocion = tablas["promocion"].copy()
        promocion["promocion_id"] = pd.to_numeric(promocion["promocion_id"], errors="coerce").astype("Int64")
        promocion["producto_id"] = pd.to_numeric(promocion["producto_id"], errors="coerce").astype("Int64")
        promocion["categoria"] = promocion["categoria"].where(promocion["categoria"].notna(), None)
        promocion["sucursal_id"] = pd.to_numeric(promocion["sucursal_id"], errors="coerce").astype("Int64")
        promocion["fecha_inicio"] = _a_fecha(promocion["fecha_inicio"])
        promocion["fecha_fin"] = _a_fecha(promocion["fecha_fin"])
        promocion["descuento_pct"] = pd.to_numeric(promocion["descuento_pct"], errors="coerce").fillna(0.0).astype(float)
    else:
        promocion = pd.DataFrame(
            {
                "promocion_id": pd.Series(dtype="Int64"),
                "producto_id": pd.Series(dtype="Int64"),
                "categoria": pd.Series(dtype="object"),
                "sucursal_id": pd.Series(dtype="Int64"),
                "fecha_inicio": pd.Series(pd.DatetimeIndex([], dtype="datetime64[ns]")),
                "fecha_fin": pd.Series(pd.DatetimeIndex([], dtype="datetime64[ns]")),
                "descuento_pct": pd.Series(dtype="float64"),
            }
        )

    return {
        "cliente": cliente,
        "venta": venta,
        "detalle_venta": detalle,
        "producto": producto,
        "sucursal": sucursal,
        "promocion": promocion,
    }


def cargar(conexion: psycopg.Connection) -> dict[str, pd.DataFrame]:
    tablas: dict[str, pd.DataFrame] = {}
    with conexion.cursor() as cursor:
        for nombre, sql in CONSULTAS.items():
            cursor.execute(sql)
            columnas = [c.name for c in cursor.description]
            tablas[nombre] = pd.DataFrame(cursor.fetchall(), columns=columnas)
    return normalizar_tablas(tablas)