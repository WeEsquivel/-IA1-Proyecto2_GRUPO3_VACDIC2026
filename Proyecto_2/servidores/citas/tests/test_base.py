"""El contexto del token llega a PostgreSQL con SET LOCAL al inicio de cada transacción."""
import os

import pytest

from server.autenticacion import Identidad
from server.base import BaseCitas, fijar_contexto


def contexto(conn):
    return conn.execute(
        "SELECT current_setting('app.rol', true) AS rol, current_setting('app.cliente_id', true) AS cliente, "
        "current_setting('app.sucursal_id', true) AS sucursal").fetchone()


def test_la_transaccion_fija_rol_cliente_y_sucursal(base):
    with base.transaccion(Identidad(sub="a", rol="cliente", cliente_id=7)) as conn:
        assert contexto(conn) == {"rol": "cliente", "cliente": "7", "sucursal": ""}
    with base.transaccion(Identidad(sub="b", rol="farmaceutico", sucursal_id=3)) as conn:
        assert contexto(conn) == {"rol": "farmaceutico", "cliente": "", "sucursal": "3"}


def test_el_contexto_no_se_filtra_a_la_transaccion_siguiente(base):
    with base.transaccion(Identidad(sub="a", rol="cliente", cliente_id=7)):
        pass
    with base.transaccion(Identidad(sub="g", rol="gerente")) as conn:
        assert contexto(conn) == {"rol": "gerente", "cliente": "", "sucursal": ""}


def test_set_local_se_pierde_al_terminar_la_transaccion(base):
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(**base.dsn, autocommit=True, row_factory=dict_row) as conn:
        with conn.transaction():
            fijar_contexto(conn, Identidad(sub="a", rol="cliente", cliente_id=7))
        assert contexto(conn)["rol"] in ("", None)


def test_sin_contexto_la_seguridad_por_filas_no_deja_ver_citas(base):
    import psycopg
    with psycopg.connect(**base.dsn, autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM agenda.cita").fetchone()[0] == 0


def test_base_caida_es_dependencia_caida():
    from server.errores import ErrorTool
    malo = BaseCitas({"host": "127.0.0.1", "port": 1, "dbname": "x", "user": "x", "password": "x", "connect_timeout": 1})
    with pytest.raises(ErrorTool) as e:
        with malo.transaccion(Identidad(sub="g", rol="gerente")):
            pass
    assert e.value.codigo == "DEPENDENCIA_CAIDA"
