import os

import psycopg
import pytest
from psycopg import errors


def _conectar(usuario: str, var_clave: str):
    return psycopg.connect(
        host=os.environ.get("FARMACIA_DB_HOST", "localhost"),
        port=int(os.environ.get("FARMACIA_DB_PUERTO", "5432")),
        dbname=os.environ.get("FARMACIA_DB_NOMBRE", "farmacia"),
        user=usuario,
        password=os.environ[var_clave],
        autocommit=True,
    )


def test_cliente_permitido():
    with _conectar("robotin_cliente", "ROBOTIN_CLIENTE_PASSWORD") as conn:
        for vista in ("v_catalogo_publico", "v_sucursal"):
            conn.execute(f"SELECT * FROM {vista} LIMIT 1").fetchall()


@pytest.mark.parametrize(
    "objeto",
    [
        "farmacia.producto",
        "farmacia.venta",
        "farmacia.cliente",
        "farmacia.usuario_app",
        "vistas.v_inventario_actual",
        "vistas.v_catalogo",
        "vistas.v_indicaciones",
    ],
)
def test_cliente_denegado(objeto: str):
    with _conectar("robotin_cliente", "ROBOTIN_CLIENTE_PASSWORD") as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(f"SELECT * FROM {objeto} LIMIT 1")


def test_farmaceutico_permitido():
    with _conectar("robotin_farmaceutico", "ROBOTIN_FARMACEUTICO_PASSWORD") as conn:
        for vista in (
            "v_catalogo_publico",
            "v_catalogo",
            "v_inventario_actual",
            "v_sucursal",
            "v_indicaciones",
        ):
            conn.execute(f"SELECT * FROM {vista} LIMIT 1").fetchall()


@pytest.mark.parametrize(
    "objeto",
    [
        "farmacia.producto",
        "farmacia.venta",
        "farmacia.cliente",
        "farmacia.usuario_app",
    ],
)
def test_farmaceutico_denegado(objeto: str):
    with _conectar("robotin_farmaceutico", "ROBOTIN_FARMACEUTICO_PASSWORD") as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(f"SELECT * FROM {objeto} LIMIT 1")


def test_gerente_permitido_y_restricciones():
    with _conectar("robotin_gerente", "ROBOTIN_GERENTE_PASSWORD") as conn:
        for obj in ("farmacia.venta", "farmacia.cliente", "farmacia.producto", "vistas.v_catalogo_publico"):
            conn.execute(f"SELECT * FROM {obj} LIMIT 1").fetchall()

        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM farmacia.usuario_app LIMIT 1")

        with pytest.raises(errors.ReadOnlySqlTransaction):
            conn.execute("DELETE FROM farmacia.venta WHERE false")

        timeout = conn.execute("SHOW statement_timeout").fetchone()[0]
        assert timeout == "5s"

        with pytest.raises(errors.QueryCanceled):
            conn.execute("SELECT pg_sleep(6)")


def test_auth_permitido_y_denegado():
    with _conectar("robotin_auth", "ROBOTIN_AUTH_PASSWORD") as conn:
        conn.execute("SELECT count(*) FROM usuario_app").fetchone()
        hashed = conn.execute("SELECT crypt('prueba', gen_salt('bf'))").fetchone()[0]
        assert hashed.startswith("$2")

        for obj in ("farmacia.venta", "farmacia.producto", "vistas.v_catalogo_publico"):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(f"SELECT * FROM {obj} LIMIT 1")

        with pytest.raises((errors.ReadOnlySqlTransaction, errors.InsufficientPrivilege)):
            conn.execute("DELETE FROM usuario_app WHERE false")
