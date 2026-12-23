"""Fixtures de las pruebas de la base de Citas.

Se conectan como robotin_citas (el mismo usuario que usa el servidor), nunca como postgres.
Cada prueba corre dentro de una transacción que se deshace al terminar, así la base
queda igual que como la dejaron los scripts 00 a 03.

Variables de entorno (las mismas de .env.example):
  CITAS_DB_HOST (localhost), CITAS_DB_PUERTO (5433), CITAS_DB_NOMBRE (citas),
  ROBOTIN_CITAS_PASSWORD (obligatoria; sin valor las pruebas se omiten).
"""
import os

import psycopg
import pytest


@pytest.fixture(scope="session")
def dsn():
    password = os.environ.get("ROBOTIN_CITAS_PASSWORD")
    if not password:
        pytest.skip("Falta ROBOTIN_CITAS_PASSWORD: no hay base de Citas contra la que probar")
    return dict(
        host=os.environ.get("CITAS_DB_HOST", "localhost"),
        port=int(os.environ.get("CITAS_DB_PUERTO", "5433")),
        dbname=os.environ.get("CITAS_DB_NOMBRE", "citas"),
        user="robotin_citas",
        password=password,
    )


@pytest.fixture
def conn(dsn):
    with psycopg.connect(**dsn, autocommit=False) as c:
        yield c
        c.rollback()


class Contexto:
    """Hace lo mismo que el servidor: fija rol y cliente/sucursal con SET LOCAL."""

    def __init__(self, conn):
        self.conn = conn

    def como(self, rol, cliente=None, sucursal=None):
        # set_config(..., true) equivale a SET LOCAL: dura solo esta transacción.
        self.conn.execute("SELECT set_config('app.rol', %s, true)", (rol,))
        self.conn.execute("SELECT set_config('app.cliente_id', %s, true)", (str(cliente) if cliente else "",))
        self.conn.execute("SELECT set_config('app.sucursal_id', %s, true)", (str(sucursal) if sucursal else "",))
        return self.conn


@pytest.fixture
def ctx(conn):
    return Contexto(conn)
