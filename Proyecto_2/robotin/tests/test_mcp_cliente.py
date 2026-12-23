"""Conexión de Robotín con los servidores MCP: token en Authorization, estado y descubrimiento."""
import asyncio
import json
import time

import httpx
import pytest

from app.auth import Sesion
from app.config import cargar_roles
from app.mcp_cliente import TokenAuth, consultar_tarjetas, crear_cliente, explicar_error
from app.tokens import TokenDeSesion, firmar_token
from simulados.lanzador import ServidoresSimulados
from tests.conftest import SECRETO, _servidores_con

CLIENTE = Sesion("cliente15", "cliente", cliente_id=15)
GERENTE = Sesion("gerente", "gerente")
ROLES = cargar_roles()


def por_clave(estados):
    return {e.clave: e for e in estados}


def test_el_cliente_ve_sus_cuatro_tarjetas_en_linea(servidores):
    estados = por_clave(consultar_tarjetas(TokenDeSesion(CLIENTE), "cliente", servidores, ROLES))
    assert set(estados) == {"soporte", "base_datos", "citas", "marketing"}
    assert all(e.en_linea for e in estados.values())
    for clave, e in estados.items():
        assert sorted(e.tools) == sorted(ROLES["cliente"][clave])
        assert e.faltantes == [] and e.ignoradas == []


def test_el_gerente_ve_las_cinco_y_las_8_tools_de_marketing(servidores):
    estados = por_clave(consultar_tarjetas(TokenDeSesion(GERENTE), "gerente", servidores, ROLES))
    assert set(estados) == {"medicina", "soporte", "marketing", "base_datos", "citas"}
    assert len(estados["marketing"].tools) == 8
    assert len(estados["marketing"].recursos) == 5 and len(estados["marketing"].prompts) == 3


def test_el_cliente_no_contacta_a_medicina(servidores):
    estados = consultar_tarjetas(TokenDeSesion(CLIENTE), "cliente", servidores, ROLES)
    assert "medicina" not in {e.clave for e in estados}


def test_token_con_otro_secreto_marca_rechazo_401(servidores, monkeypatch):
    monkeypatch.setenv("JWT_SECRETO", "x" * 40)
    estados = consultar_tarjetas(TokenDeSesion(GERENTE), "gerente", servidores, ROLES)
    assert not any(e.en_linea for e in estados)
    assert all("401" in e.mensaje for e in estados)


def test_una_tarjeta_apagada_no_afecta_a_las_demas():
    with ServidoresSimulados(SECRETO) as s:
        servidores = _servidores_con(s.urls)
        s.detener_uno("citas")
        time.sleep(1.0)
        inicio = time.time()
        estados = por_clave(consultar_tarjetas(TokenDeSesion(GERENTE), "gerente", servidores, ROLES))
        assert time.time() - inicio < 4          # no espera más que el tiempo límite de conexión
    assert not estados["citas"].en_linea and "no está en línea" in estados["citas"].mensaje
    assert all(e.en_linea for c, e in estados.items() if c != "citas")


def test_direccion_inexistente_no_bloquea(servidores):
    malos = {**servidores, "servidores": {**servidores["servidores"],
             "soporte": {"nombre": "Soporte al cliente", "url": "http://servidor-que-no-existe.invalid:8002/mcp"}}}
    inicio = time.time()
    estados = por_clave(consultar_tarjetas(TokenDeSesion(CLIENTE), "cliente", malos, ROLES))
    assert time.time() - inicio < 6
    assert not estados["soporte"].en_linea and estados["citas"].en_linea


def test_discrepancias_entre_servidor_y_roles_yaml(servidores):
    roles = {"cliente": {"soporte": ["buscar_producto", "herramienta_que_no_existe"]}}
    e = consultar_tarjetas(TokenDeSesion(CLIENTE), "cliente", servidores, roles)[0]
    assert e.tools == ["buscar_producto"]
    assert e.faltantes == ["herramienta_que_no_existe"]
    assert set(e.ignoradas) == {"consultar_precio", "consultar_politica", "buscar_en_internet"}


class TokenContador:
    """Cuenta cuántas veces se pide el token y entrega uno vigente cada vez."""

    def __init__(self, sesion):
        self.sesion, self.llamadas = sesion, 0

    def obtener(self):
        self.llamadas += 1
        return firmar_token(self.sesion)


def test_el_token_se_pide_en_cada_solicitud_http(servidores):
    t = TokenContador(GERENTE)
    consultar_tarjetas(t, "gerente", servidores, ROLES)
    assert t.llamadas > len(ROLES["gerente"])          # más de una solicitud por tarjeta


def test_token_auth_agrega_el_encabezado():
    t = TokenContador(GERENTE)
    req = httpx.Request("POST", "http://x/mcp")
    next(TokenAuth(t).auth_flow(req))
    assert req.headers["Authorization"].startswith("Bearer eyJ")


def test_el_agente_podra_obtener_las_tools_del_rol_y_usarlas(servidores):
    cliente = crear_cliente(TokenDeSesion(CLIENTE), "cliente", servidores, ROLES)
    tools = asyncio.run(cliente.get_tools())
    nombres = {t.name for t in tools}
    assert nombres == {t for tools in ROLES["cliente"].values() for t in tools}
    assert "reindexar_catalogo" not in nombres and "diagnosticar" not in nombres
    precio = next(t for t in tools if t.name == "consultar_precio")
    salida = asyncio.run(precio.ainvoke({"producto": "paracetamol"}))
    assert "12.5" in json.dumps(salida)


def test_explicar_error_aplana_grupos_de_excepciones():
    resp = httpx.Response(401, request=httpx.Request("POST", "http://x"))
    grupo = BaseExceptionGroup("g", [httpx.HTTPStatusError("x", request=resp.request, response=resp)])
    assert "401" in explicar_error(grupo)
    assert "no está en línea" in explicar_error(BaseExceptionGroup("g", [httpx.ConnectError("x")]))
    assert "tiempo agotado" in explicar_error(TimeoutError())
