"""Filtro de herramientas del rol (issue #40)."""
import asyncio
import json
import time

from langchain_mcp_adapters.client import MultiServerMCPClient

from app.auth import Sesion
from app.config import cargar_roles
from app.herramientas import herramientas_del_rol
from app.mcp_cliente import _conexion, crear_cliente
from app.tokens import TokenDeSesion
from simulados.lanzador import ServidoresSimulados
from tests.conftest import SECRETO, _servidores_con

ROLES = cargar_roles()
CLIENTE = Sesion("cliente15", "cliente", cliente_id=15)
FARMA = Sesion("farm.zona1", "farmaceutico", sucursal_id=1)
GERENTE = Sesion("gerente", "gerente")


def nombres(resultado):
    return {t.name for t in resultado.tools}


def test_cada_rol_recibe_exactamente_las_tools_de_roles_yaml(servidores):
    for sesion in (CLIENTE, FARMA, GERENTE):
        cliente = crear_cliente(TokenDeSesion(sesion), sesion.rol, servidores, ROLES)
        r = herramientas_del_rol(cliente, sesion.rol, ROLES)
        esperadas = {t for tools in ROLES[sesion.rol].values() for t in tools}
        assert nombres(r) == esperadas and r.caidas == {}, sesion.rol


def test_el_gerente_recibe_25_tools_y_el_cliente_13(servidores):
    g = herramientas_del_rol(crear_cliente(TokenDeSesion(GERENTE), "gerente", servidores, ROLES), "gerente", ROLES)
    c = herramientas_del_rol(crear_cliente(TokenDeSesion(CLIENTE), "cliente", servidores, ROLES), "cliente", ROLES)
    assert (len(g.tools), len(c.tools)) == (25, 13)


def test_si_el_servidor_ofrece_de_mas_roles_yaml_manda(servidores):
    roles = {"gerente": {"soporte": ["buscar_producto"]}}
    r = herramientas_del_rol(crear_cliente(TokenDeSesion(GERENTE), "gerente", servidores, roles), "gerente", roles)
    assert nombres(r) == {"buscar_producto"}


def test_nombres_repetidos_llevan_prefijo_de_tarjeta_y_siguen_funcionando(simulados):
    # Dos "tarjetas" distintas que apuntan al mismo servidor => la misma tool llega dos veces
    token = TokenDeSesion(CLIENTE)
    tiempos = {"llamada_s": 30, "conexion_s": 3}
    cliente = MultiServerMCPClient({
        "tienda_a": _conexion(simulados.urls["soporte"], token, tiempos),
        "tienda_b": _conexion(simulados.urls["soporte"], token, tiempos),
    })
    roles = {"cliente": {"tienda_a": ["consultar_precio", "consultar_politica"], "tienda_b": ["consultar_precio"]}}
    r = herramientas_del_rol(cliente, "cliente", roles)
    assert nombres(r) == {"tienda_a__consultar_precio", "tienda_b__consultar_precio", "consultar_politica"}
    prefijada = next(t for t in r.tools if t.name == "tienda_b__consultar_precio")
    salida = asyncio.run(prefijada.ainvoke({"producto": "paracetamol"}))
    assert "12.5" in json.dumps(salida)               # la llamada usó el nombre original en el servidor


def test_una_tarjeta_caida_se_reporta_y_las_demas_siguen():
    with ServidoresSimulados(SECRETO) as s:
        servidores = _servidores_con(s.urls)
        s.detener_uno("citas")
        time.sleep(1.0)
        cliente = crear_cliente(TokenDeSesion(CLIENTE), "cliente", servidores, ROLES)
        r = herramientas_del_rol(cliente, "cliente", ROLES)
    assert set(r.caidas) == {"citas"} and "no está en línea" in r.caidas["citas"]
    assert nombres(r) == {t for c, ts in ROLES["cliente"].items() if c != "citas" for t in ts}


def test_el_token_no_aparece_en_las_herramientas_que_ve_el_modelo(servidores):
    cliente = crear_cliente(TokenDeSesion(GERENTE), "gerente", servidores, ROLES)
    r = herramientas_del_rol(cliente, "gerente", ROLES)
    for t in r.tools:
        assert "eyJ" not in json.dumps({"n": t.name, "d": t.description, "a": str(t.args)})
