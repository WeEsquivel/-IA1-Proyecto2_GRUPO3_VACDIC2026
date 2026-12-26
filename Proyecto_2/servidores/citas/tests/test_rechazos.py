"""Rechazo de token inválido, de citas ajenas y de herramientas fuera del rol, sobre el servidor completo."""
import time

import jwt
import pytest

from .conftest import SECRETO, dia_unico, herramienta, peticion, token


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


MALOS = {
    "sin token": None,
    "firma de otro secreto": token(secreto="x" * 40),
    "vencido": token(minutos=-10),
    "alg none": jwt.encode({"sub": "a", "rol": "gerente", "exp": int(time.time()) + 60}, None, algorithm="none"),
    "rol desconocido": token(rol="superadmin"),
    "sin exp": jwt.encode({"sub": "a", "rol": "gerente"}, SECRETO, algorithm="HS256"),
    "basura": "esto.no.es-un-jwt",
}


@pytest.mark.parametrize("caso", list(MALOS))
def test_token_invalido_es_401_en_el_servidor_completo(url_citas, caso):
    t = MALOS[caso]
    r = peticion(url_citas, bearer(t) if t else None)
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_origin_ajeno_se_rechaza_aunque_el_token_sea_bueno(url_citas):
    assert peticion(url_citas, {**bearer(token()), "Origin": "https://malo.example"}).status_code == 403


def test_cliente_no_ve_ni_cancela_ni_marca_citas_ajenas(url_citas, base_limpia):
    dia = dia_unico(3)
    cita = herramienta(url_citas, "agendar_cita", {"servicio": "presion", "sucursal": 1, "inicio": f"{dia}T09:00"},
                       rol="cliente", cliente_id=1).datos["cita_id"]
    intruso = dict(rol="cliente", cliente_id=2)
    assert herramienta(url_citas, "mis_citas", {}, **intruso).datos["citas"] == []
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, **intruso).codigo == "NO_ENCONTRADO"
    assert herramienta(url_citas, "registrar_asistencia", {"cita_id": cita, "asistio": True}, **intruso).codigo == "PERMISO_DENEGADO"
    assert herramienta(url_citas, "agenda_sucursal", {"sucursal": 1, "fecha": dia.isoformat()}, **intruso).codigo == "PERMISO_DENEGADO"
    assert len(herramienta(url_citas, "mis_citas", {}, rol="cliente", cliente_id=1).datos["citas"]) == 1


def test_cliente_no_puede_agendar_a_nombre_de_otro(url_citas, base_limpia):
    dia = dia_unico(3)
    r = herramienta(url_citas, "agendar_cita",
                    {"servicio": "presion", "sucursal": 1, "inicio": f"{dia}T09:00", "cliente_id": 999},
                    rol="cliente", cliente_id=1)
    assert not r.isError
    assert herramienta(url_citas, "mis_citas", {}, rol="cliente", cliente_id=999).datos["citas"] == []
    assert len(herramienta(url_citas, "mis_citas", {}, rol="cliente", cliente_id=1).datos["citas"]) == 1


def test_gerente_solo_lee(url_citas):
    dia = dia_unico(3).isoformat()
    for nombre, args in (("agendar_cita", {"servicio": "presion", "sucursal": 1, "inicio": f"{dia}T09:00"}),
                         ("cancelar_cita", {"cita_id": 1}), ("registrar_asistencia", {"cita_id": 1, "asistio": True}),
                         ("mis_citas", {})):
        assert herramienta(url_citas, nombre, args, rol="gerente").codigo == "PERMISO_DENEGADO", nombre


def test_la_base_no_entrega_citas_ajenas_ni_con_sql_directo(base, base_limpia):
    """Aunque el código tuviera un error, PostgreSQL filtra por el contexto del token."""
    from server.autenticacion import Identidad
    from .conftest import insertar_cita, proximo
    from server.calendario import ZONA
    from datetime import datetime
    dia = dia_unico(3)
    insertar_cita(base, 1, 1, "presion", datetime(dia.year, dia.month, dia.day, 9, tzinfo=ZONA), 10)
    with base.transaccion(Identidad(sub="x", rol="cliente", cliente_id=2)) as conn:
        assert conn.execute("SELECT count(*) AS n FROM agenda.cita WHERE cliente_id <> 2").fetchone()["n"] == 0
    with base.transaccion(Identidad(sub="x", rol="farmaceutico", sucursal_id=2)) as conn:
        assert conn.execute("SELECT count(*) AS n FROM agenda.cita WHERE sucursal_id = 1").fetchone()["n"] == 0
    with base.transaccion(Identidad(sub="x", rol="gerente")) as conn:
        assert conn.execute("SELECT count(*) AS n FROM agenda.cita WHERE sucursal_id = 1 AND estado='activa'").fetchone()["n"] == 1
