"""Conexión a la base de Citas como `robotin_citas` (nunca como postgres).

Cada transacción empieza fijando el contexto que viene del token con SET LOCAL (set_config con
`true`): rol, cliente y sucursal. Así la seguridad por filas de citas.sql decide qué filas se ven
o se tocan, aunque el código tuviera un error. El contexto dura solo esa transacción.

Las llamadas son bloqueantes: las tools las ejecutan con asyncio.to_thread.
"""
import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .autenticacion import Identidad
from .errores import ErrorTool


def dsn_desde_entorno() -> dict:
    clave = os.environ.get("ROBOTIN_CITAS_PASSWORD")
    if not clave:
        raise RuntimeError("Falta ROBOTIN_CITAS_PASSWORD.")
    return dict(
        host=os.environ.get("CITAS_DB_HOST", "localhost"),
        port=int(os.environ.get("CITAS_DB_PUERTO", "5433")),
        dbname=os.environ.get("CITAS_DB_NOMBRE", "citas"),
        user="robotin_citas",
        password=clave,
        connect_timeout=5,
    )


def fijar_contexto(conn, ident: Identidad) -> None:
    """Primera sentencia de cada transacción. Lo único que entra es lo que trae el token."""
    conn.execute(
        "SELECT set_config('app.rol', %s, true), set_config('app.cliente_id', %s, true), "
        "set_config('app.sucursal_id', %s, true)",
        (ident.rol, str(ident.cliente_id or ""), str(ident.sucursal_id or "")),
    )


class BaseCitas:
    def __init__(self, dsn: dict | None = None):
        self._dsn = dsn

    @property
    def dsn(self) -> dict:
        if self._dsn is None:
            self._dsn = dsn_desde_entorno()
        return self._dsn

    @contextmanager
    def transaccion(self, ident: Identidad):
        """BEGIN; SET LOCAL del contexto; ...; COMMIT (o ROLLBACK si algo falla)."""
        try:
            conn = psycopg.connect(**self.dsn, autocommit=True, row_factory=dict_row)
        except psycopg.OperationalError:
            raise ErrorTool("DEPENDENCIA_CAIDA", "No se pudo conectar con la base de Citas.") from None
        try:
            with conn.transaction():
                fijar_contexto(conn, ident)
                yield conn
        finally:
            conn.close()
