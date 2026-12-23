import asyncio
import re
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
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from server import app as aplicacion
from server.autenticacion import ProteccionToken, firmar_servicio
from server.existencias import ClienteBaseDatos

SECRETO = secrets.token_hex(24)

INVENTARIO = [
    {"producto": "Acetaminofén", "principio_activo": "paracetamol", "sucursal": "Zona 10", "existencias": 12, "fecha": "2026-11-30"},
    {"producto": "Paracetamol Genfar", "principio_activo": "paracetamol", "sucursal": "Zona 10", "existencias": 5, "fecha": "2026-11-30"},
    {"producto": "Acetaminofén", "principio_activo": "paracetamol", "sucursal": "Zona 1", "existencias": 0, "fecha": "2026-11-30"},
    {"producto": "Ibuprofeno", "principio_activo": "ibuprofeno", "sucursal": "Zona 10", "existencias": 0, "fecha": "2026-11-30"},
    {"producto": "Ibuprofeno", "principio_activo": "ibuprofeno", "sucursal": "Zona 1", "existencias": 8, "fecha": "2026-11-30"},
    {"producto": "Amoxicilina", "principio_activo": "amoxicilina", "sucursal": "Zona 10", "existencias": 20, "fecha": "2026-11-30"},
    {"producto": "Antigripal", "principio_activo": "paracetamol + fenilefrina", "sucursal": "Zona 10", "existencias": 9, "fecha": "2026-11-30"},
    {"producto": "Loratadina", "principio_activo": "loratadina", "sucursal": "Zona 10", "existencias": 7, "fecha": "2026-11-30"},
]

peticiones_bd = []


def sin_acentos(texto: str) -> str:
    tabla = str.maketrans("áéíóúüñ", "aeiouun")
    return texto.lower().translate(tabla)


def crear_bd_falsa(secreto: str) -> FastMCP:
    bd = FastMCP(
        "bd-falsa",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @bd.tool()
    def consultar(sql: str, limite: int = 100) -> dict:
        peticiones_bd.append(sql)
        termino = re.search(r"LIKE '%([^%]+)%'", sql).group(1)
        sucursal = re.search(r"i\.sucursal\)?, '[^']*', '[^']*'\) = '([^']+)'", sql)
        filas = [
            f for f in INVENTARIO
            if termino in sin_acentos(f["producto"]) or termino in sin_acentos(f["principio_activo"])
        ]
        if sucursal:
            filas = [f for f in filas if sin_acentos(f["sucursal"]) == sucursal.group(1)]
        return {"columnas": list(INVENTARIO[0]), "filas": [list(f.values()) for f in filas],
                "total": len(filas), "sql": sql}

    return bd


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def arrancar(app, puerto: int) -> uvicorn.Server:
    servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_level="error"))
    threading.Thread(target=servidor.run, daemon=True).start()
    for _ in range(100):
        if servidor.started:
            return servidor
        time.sleep(0.05)
    raise RuntimeError("El servidor de prueba no arrancó.")


@pytest.fixture(scope="session")
def secreto():
    return SECRETO


@pytest.fixture(scope="session")
def url_bd():
    puerto = puerto_libre()
    app = ProteccionToken(crear_bd_falsa(SECRETO).streamable_http_app(), SECRETO)
    servidor = arrancar(app, puerto)
    yield f"http://127.0.0.1:{puerto}/mcp"
    servidor.should_exit = True


@pytest.fixture(scope="session")
def url_medicina(url_bd, secreto):
    aplicacion.base_datos = ClienteBaseDatos(url_bd, secreto)
    puerto = puerto_libre()
    servidor = arrancar(aplicacion.crear_app(secreto), puerto)
    yield f"http://127.0.0.1:{puerto}/mcp"
    servidor.should_exit = True


def token(rol="farmaceutico", sub="usuario:prueba", minutos=5, **extra):
    ahora = int(time.time())
    claims = {"sub": sub, "rol": rol, "iat": ahora, "exp": ahora + minutos * 60, **extra}
    return jwt.encode(claims, SECRETO, algorithm="HS256")


@pytest.fixture
def token_farmaceutico():
    return token()


def llamar(url, accion, jwt_token=None):

    async def correr():
        cabeceras = {"Authorization": f"Bearer {jwt_token or token()}"}
        async with httpx.AsyncClient(headers=cabeceras, timeout=15) as http:
            async with streamable_http_client(url, http_client=http) as (lectura, escritura, _):
                async with ClientSession(lectura, escritura) as sesion:
                    await sesion.initialize()
                    return await accion(sesion)

    return asyncio.run(correr())
