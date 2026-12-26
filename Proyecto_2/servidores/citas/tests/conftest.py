import asyncio
import os
import secrets
import socket
import threading
import time

import httpx
import jwt
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from server.app import Contexto, crear_app
from server.base import BaseCitas

SECRETO = secrets.token_hex(24)


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def arrancar(app, puerto):
    servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_level="error"))
    threading.Thread(target=servidor.run, daemon=True).start()
    for _ in range(100):
        if servidor.started:
            return servidor
        time.sleep(0.05)
    raise RuntimeError("El servidor de prueba no arrancó.")


def hay_base() -> bool:
    return bool(os.environ.get("ROBOTIN_CITAS_PASSWORD"))


@pytest.fixture(scope="session")
def secreto():
    return SECRETO


@pytest.fixture(scope="session")
def base():
    if not hay_base():
        pytest.skip("Falta ROBOTIN_CITAS_PASSWORD: no hay base de Citas contra la que probar")
    return BaseCitas()


@pytest.fixture(scope="session")
def url(base):
    puerto = puerto_libre()
    servidor = arrancar(crear_app(SECRETO, Contexto(base=base)), puerto)
    yield f"http://127.0.0.1:{puerto}/mcp"
    servidor.should_exit = True


@pytest.fixture(scope="session")
def url_sin_base():
    """Servidor que nunca toca la base: sirve para las pruebas de token, Origin y listas."""
    puerto = puerto_libre()
    servidor = arrancar(crear_app(SECRETO, Contexto()), puerto)
    yield f"http://127.0.0.1:{puerto}/mcp"
    servidor.should_exit = True


def token(rol="cliente", sub="usuario:prueba", minutos=5, secreto=None, algoritmo="HS256", **extra):
    ahora = int(time.time())
    if rol == "cliente":
        extra.setdefault("cliente_id", 1)
    if rol == "farmaceutico":
        extra.setdefault("sucursal_id", 1)
    claims = {"sub": sub, "rol": rol, "iat": ahora, "exp": ahora + int(minutos * 60), **extra}
    return jwt.encode(claims, secreto or SECRETO, algorithm=algoritmo)


def llamar(url, accion, jwt_token=None, cabeceras=None):
    async def correr():
        h = {"Authorization": f"Bearer {jwt_token or token()}", **(cabeceras or {})}
        async with httpx.AsyncClient(headers=h, timeout=20) as http:
            async with streamable_http_client(url, http_client=http) as (lectura, escritura, _):
                async with ClientSession(lectura, escritura) as sesion:
                    await sesion.initialize()
                    return await accion(sesion)

    return asyncio.run(correr())


def peticion(url, cabeceras=None):
    """POST crudo de initialize, para ver el código HTTP que recibe un token malo."""
    cuerpo = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                         "clientInfo": {"name": "prueba", "version": "0"}}}
    h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", **(cabeceras or {})}
    return httpx.post(url, json=cuerpo, headers=h, timeout=10)
