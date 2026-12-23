"""Funciones de apoyo de las pruebas de Citas."""
from datetime import datetime, timedelta, timezone


def hora(dias=3, h=10, m=0):
    """Un instante futuro y fijo (UTC) para armar citas."""
    base = datetime.now(timezone.utc).replace(hour=h, minute=m, second=0, microsecond=0)
    return base + timedelta(days=dias)


def crear_cita(conn, cliente, sucursal, inicio, minutos=20, servicio="presion", por="cliente"):
    return conn.execute(
        """INSERT INTO agenda.cita (cliente_id, sucursal_id, servicio_id, inicio, fin, creada_por)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING cita_id""",
        (cliente, sucursal, servicio, inicio, inicio + timedelta(minutes=minutos), por),
    ).fetchone()[0]
