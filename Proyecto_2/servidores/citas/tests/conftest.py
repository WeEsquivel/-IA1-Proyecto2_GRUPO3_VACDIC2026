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


# ---- datos para las pruebas con base y calendario simulado ----
from datetime import date, datetime, timedelta  # noqa: E402

from server.calendario import ZONA, CalendarioSimulado  # noqa: E402


def proximo(dia_semana: int, semanas: int = 1) -> date:
    """Próxima fecha con ese día ISO (1 = lunes), al menos `semanas` semanas adelante."""
    hoy = date.today() + timedelta(weeks=semanas)
    return hoy + timedelta(days=(dia_semana - hoy.isoweekday()) % 7)


def dia_unico(dia_semana: int = 1) -> date:
    """Un día lejano y distinto en cada llamada: las citas canceladas quedan en la tabla (el servidor no
    puede borrar), así que las pruebas que listan un día completo no deben compartirlo."""
    import random
    return proximo(dia_semana, semanas=random.randint(40, 9000))


def a_hora(dia: date, hh: int, mm: int = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hh, mm, tzinfo=ZONA)


@pytest.fixture
def calendario():
    return CalendarioSimulado()


@pytest.fixture
def url_citas(base, calendario):
    puerto = puerto_libre()
    servidor = arrancar(crear_app(SECRETO, Contexto(base=base, calendario=calendario)), puerto)
    yield f"http://127.0.0.1:{puerto}/mcp"
    servidor.should_exit = True


class Respuesta:
    """Resultado de una tool: isError, los datos ya convertidos de JSON y el código de error."""

    def __init__(self, r):
        import json
        self.isError = r.isError
        self.datos = r.structuredContent if r.structuredContent is not None else json.loads(r.content[0].text)
        self.codigo = self.datos.get("codigo") if r.isError else None
        self.structuredContent = self.datos


def herramienta(url, nombre, argumentos, rol="cliente", **extra):
    async def accion(s):
        return await s.call_tool(nombre, argumentos)
    return Respuesta(llamar(url, accion, token(rol=rol, **extra)))


def cancelar_todo(base):
    """Deja la base sin citas activas (lo hace como farmacéutico de cada sucursal, igual que el servidor)."""
    import psycopg
    with psycopg.connect(**base.dsn, autocommit=True) as c:
        for suc in (1, 2, 3, 4):
            with c.transaction():
                c.execute("SELECT set_config('app.rol','farmaceutico',true), set_config('app.sucursal_id',%s,true)", (str(suc),))
                c.execute("UPDATE agenda.cita SET estado='cancelada' WHERE estado='activa'")


@pytest.fixture
def base_limpia(base):
    cancelar_todo(base)
    yield base
    cancelar_todo(base)


def insertar_cita(base, sucursal, cliente, servicio, inicio, minutos, evento=None):
    """Inserta una cita directo en la base (como farmacéutico de esa sucursal): sirve para fechas que
    la tool rechazaría, como una cita que ya pasó o que empieza en media hora."""
    from server.autenticacion import Identidad
    with base.transaccion(Identidad(sub="f", rol="farmaceutico", sucursal_id=sucursal)) as conn:
        return conn.execute(
            "INSERT INTO agenda.cita (cliente_id, sucursal_id, servicio_id, inicio, fin, creada_por, google_event_id) "
            "VALUES (%s,%s,%s,%s,%s,'farmaceutico',%s) RETURNING cita_id",
            (cliente, sucursal, servicio, inicio, inicio + timedelta(minutes=minutos), evento)).fetchone()["cita_id"]
