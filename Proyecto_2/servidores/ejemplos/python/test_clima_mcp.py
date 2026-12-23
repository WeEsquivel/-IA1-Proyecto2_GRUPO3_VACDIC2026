"""Pruebas del servidor de ejemplo: levantan clima_mcp.py por HTTP y lo usan como cliente MCP."""
import asyncio
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from mcp.client import Client

AQUI = Path(__file__).parent


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def url():
    puerto = _puerto_libre()
    env = {**os.environ, "PUERTO": str(puerto), "HOST": "127.0.0.1"}
    proc = subprocess.Popen([sys.executable, str(AQUI / "clima_mcp.py")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", puerto), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("El servidor no abrió el puerto")
        yield f"http://127.0.0.1:{puerto}/mcp"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def correr(coro):
    return asyncio.run(coro)


def test_lista_tools_resources_y_prompts(url):
    async def f():
        async with Client(url) as c:
            tools = {t.name for t in (await c.list_tools()).tools}
            recursos = {str(r.uri) for r in (await c.list_resources()).resources}
            prompts = {p.name for p in (await c.list_prompts()).prompts}
            return tools, recursos, prompts

    tools, recursos, prompts = correr(f())
    assert tools == {"temperatura", "probabilidad_lluvia", "pronostico", "a_fahrenheit"}
    assert "clima://ciudades" in recursos
    assert prompts == {"que_ropa", "planear_salida"}


def test_tool_con_argumentos_validos(url):
    async def f():
        async with Client(url) as c:
            return await c.call_tool("temperatura", {"ciudad": "lima"})

    r = correr(f())
    assert not r.is_error
    assert r.structured_content == {"result": 19}


def test_tool_con_argumentos_invalidos_devuelve_error(url):
    async def f():
        async with Client(url) as c:
            return await c.call_tool("temperatura", {"ciudad": "narnia"})

    r = correr(f())
    assert r.is_error
    assert "narnia" in r.content[0].text


def test_resource_y_prompt(url):
    async def f():
        async with Client(url) as c:
            recurso = await c.read_resource("clima://ciudades")
            prompt = await c.get_prompt("que_ropa", {"ciudad": "madrid"})
            return recurso, prompt

    recurso, prompt = correr(f())
    assert "guatemala" in recurso.contents[0].text
    assert "madrid" in prompt.messages[0].content.text


def test_solo_existe_el_endpoint_mcp(url):
    base = url.rsplit("/mcp", 1)[0]
    peticion = urllib.request.Request(base + "/otra", data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(peticion, timeout=5)
    assert e.value.code == 404
