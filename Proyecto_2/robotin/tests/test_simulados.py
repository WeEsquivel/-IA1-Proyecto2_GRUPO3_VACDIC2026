"""El catálogo simulado cumple el contrato, y los servidores simulados se comportan como los reales."""
import asyncio
import json
import time

import httpx
import jwt
import pytest
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.auth import Sesion
from app.config import cargar_roles
from app.mcp_cliente import TokenAuth, _conexion
from app.tokens import TokenDeSesion
from simulados.catalogo import ROL_DE_LETRA, TARJETAS
from tests.conftest import SECRETO

ROLES = ("cliente", "farmaceutico", "gerente")
CLIENTE = Sesion("cliente15", "cliente", cliente_id=15)
FARMA = Sesion("farm.zona1", "farmaceutico", sucursal_id=1)
GERENTE = Sesion("gerente", "gerente")


# ------------------------------------------------------------- catálogo vs contrato
def test_el_catalogo_coincide_con_roles_yaml():
    roles = cargar_roles()
    for rol in ROLES:
        esperado = {c: set(t) for c, t in roles[rol].items()}
        real = {c: {t.nombre for t in tj.tools if rol in t.roles} for c, tj in TARJETAS.items()}
        real = {c: v for c, v in real.items() if v}
        assert real == esperado, f"El catálogo simulado y roles.yaml difieren para el rol {rol}"


def test_cantidades_de_la_figura_5():
    esperado = {"medicina": (5, 3, 2), "soporte": (5, 3, 2), "marketing": (8, 5, 3), "base_datos": (4, 2, 1), "citas": (7, 3, 2)}
    assert {c: (len(t.tools), len(t.recursos), len(t.prompts)) for c, t in TARJETAS.items()} == esperado


def test_tools_que_modifican_datos_son_las_de_la_figura_5():
    modifican = {t.nombre for tj in TARJETAS.values() for t in tj.tools if t.modifica}
    assert modifican == {"reindexar_catalogo", "agendar_cita", "cancelar_cita", "registrar_asistencia"}


def test_letras_de_roles():
    assert set(ROL_DE_LETRA.values()) == set(ROLES)


# ------------------------------------------------------------- seguridad HTTP de los servidores
def _post(url, token=None, origen=None):
    cab = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if token:
        cab["Authorization"] = f"Bearer {token}"
    if origen:
        cab["Origin"] = origen
    return httpx.post(url, headers=cab, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})


def _token(claims, secreto=SECRETO, algoritmo="HS256"):
    return jwt.encode(claims, secreto, algorithm=algoritmo)


def test_sin_token_401(simulados):
    r = _post(simulados.urls["citas"])
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_token_alterado_o_de_otro_secreto_401(simulados):
    t = _token({"sub": "gerente", "rol": "gerente", "exp": int(time.time()) + 60}, secreto="x" * 40)
    assert _post(simulados.urls["citas"], t).status_code == 401


def test_token_vencido_401(simulados):
    t = _token({"sub": "gerente", "rol": "gerente", "exp": int(time.time()) - 3600})
    assert _post(simulados.urls["citas"], t).status_code == 401


def test_token_sin_exp_401(simulados):
    assert _post(simulados.urls["citas"], _token({"sub": "gerente", "rol": "gerente"})).status_code == 401


def test_algoritmo_none_401(simulados):
    t = jwt.encode({"sub": "gerente", "rol": "gerente", "exp": int(time.time()) + 60}, None, algorithm="none")
    assert _post(simulados.urls["citas"], t).status_code == 401


def test_rol_desconocido_401(simulados):
    t = _token({"sub": "x", "rol": "superusuario", "exp": int(time.time()) + 60})
    assert _post(simulados.urls["citas"], t).status_code == 401


def test_cliente_sin_cliente_id_401(simulados):
    t = _token({"sub": "cliente15", "rol": "cliente", "exp": int(time.time()) + 60})
    assert _post(simulados.urls["citas"], t).status_code == 401


def test_origin_ajeno_403(simulados):
    t = _token({"sub": "gerente", "rol": "gerente", "exp": int(time.time()) + 60})
    assert _post(simulados.urls["citas"], t, origen="http://sitio-malicioso.example").status_code == 403


def test_origin_local_permitido(simulados):
    t = _token({"sub": "gerente", "rol": "gerente", "exp": int(time.time()) + 60})
    assert _post(simulados.urls["citas"], t, origen="http://localhost:8501").status_code == 200


# ------------------------------------------------------------- comportamiento por rol
def _cliente_mcp(simulados, sesion, tarjeta):
    return MultiServerMCPClient({tarjeta: _conexion(simulados.urls[tarjeta], TokenDeSesion(sesion),
                                                    {"llamada_s": 30, "conexion_s": 3})})


def test_tool_fuera_del_rol_da_permiso_denegado(simulados):
    async def intento():
        async with _cliente_mcp(simulados, CLIENTE, "soporte").session("soporte") as s:
            return await s.call_tool("reindexar_catalogo", {})
    r = asyncio.run(intento())
    assert r.isError
    assert json.loads(r.content[0].text)["codigo"] == "PERMISO_DENEGADO"


def test_argumentos_obligatorios_faltantes(simulados):
    async def intento():
        async with _cliente_mcp(simulados, CLIENTE, "soporte").session("soporte") as s:
            return await s.call_tool("consultar_precio", {})
    r = asyncio.run(intento())
    assert r.isError
    assert json.loads(r.content[0].text)["codigo"] == "ARGUMENTO_INVALIDO"


def test_resource_fuera_del_rol_se_rechaza(simulados):
    async def intento():
        async with _cliente_mcp(simulados, CLIENTE, "marketing").session("marketing") as s:
            return await s.read_resource("marketing://variables")
    with pytest.raises(Exception):
        asyncio.run(intento())


def test_resource_de_plantilla_para_el_rol_correcto(simulados):
    async def intento():
        async with _cliente_mcp(simulados, FARMA, "medicina").session("medicina") as s:
            return await s.read_resource("medicina://medicamentos/paracetamol")
    r = asyncio.run(intento())
    assert "paracetamol" in r.contents[0].text


def test_prompt_con_argumentos(simulados):
    async def intento():
        async with _cliente_mcp(simulados, GERENTE, "base_datos").session("base_datos") as s:
            return await s.get_prompt("pregunta_a_sql", {"pregunta": "¿cuántas ventas hubo?"})
    r = asyncio.run(intento())
    assert "ventas" in r.messages[0].content.text


def test_la_identidad_sale_del_token_y_no_de_los_argumentos(simulados):
    async def intento():
        async with _cliente_mcp(simulados, CLIENTE, "citas").session("citas") as s:
            return await s.call_tool("mis_citas", {"cliente_id": 999})     # argumento ajeno: se ignora
    r = asyncio.run(intento())
    assert json.loads(r.content[0].text)["cliente_id"] == 15


def test_las_tools_que_modifican_se_anuncian_como_no_solo_lectura(simulados):
    async def intento():
        async with _cliente_mcp(simulados, CLIENTE, "citas").session("citas") as s:
            return (await s.list_tools()).tools
    tools = {t.name: t for t in asyncio.run(intento())}
    assert tools["agendar_cita"].annotations.readOnlyHint is False
    assert tools["listar_servicios"].annotations.readOnlyHint is True
