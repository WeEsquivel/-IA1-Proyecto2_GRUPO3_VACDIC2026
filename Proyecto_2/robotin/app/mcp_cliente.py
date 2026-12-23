"""Conexión de Robotín con los servidores MCP (Streamable HTTP).

- Usa MultiServerMCPClient con las direcciones de servers.yaml.
- El token viaja en el encabezado Authorization de CADA solicitud y se renueva solo
  (ver TokenAuth); el modelo de lenguaje nunca lo ve.
- Solo se contactan las tarjetas que el rol puede ver (roles.yaml).
- Cada tarjeta se consulta por separado y con tiempo límite: si una cae, las demás siguen.
"""
import asyncio
import time
from dataclasses import dataclass, field
from datetime import timedelta

import httpx
from langchain_mcp_adapters.client import MultiServerMCPClient


class TokenAuth(httpx.Auth):
    """Agrega 'Authorization: Bearer <token vigente>' a cada solicitud HTTP."""

    def __init__(self, token_de_sesion):
        self._token = token_de_sesion

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self._token.obtener()}"
        yield request


@dataclass
class EstadoTarjeta:
    clave: str
    nombre: str
    en_linea: bool
    mensaje: str = ""
    ms: int | None = None
    tools: list = field(default_factory=list)         # solo las que roles.yaml permite al rol
    recursos: list = field(default_factory=list)      # URIs y plantillas de URI
    prompts: list = field(default_factory=list)
    ignoradas: list = field(default_factory=list)     # tools que el servidor ofrece pero roles.yaml no permite
    faltantes: list = field(default_factory=list)     # tools de roles.yaml que el servidor no ofrece


def _hojas(exc: BaseException):
    """Aplana los ExceptionGroup que genera anyio al fallar una conexión."""
    if isinstance(exc, BaseExceptionGroup):
        for e in exc.exceptions:
            yield from _hojas(e)
    else:
        yield exc


def explicar_error(exc: BaseException) -> str:
    """Mensaje corto y entendible para la interfaz."""
    hojas = list(_hojas(exc))
    for e in hojas:
        if isinstance(e, httpx.HTTPStatusError):
            codigo = e.response.status_code
            if codigo == 401:
                return "El servidor rechazó el token (401): revisa que JWT_SECRETO sea el mismo."
            if codigo == 403:
                return "El servidor negó el acceso (403)."
            return f"El servidor respondió con error HTTP {codigo}."
    for e in hojas:
        if isinstance(e, (httpx.ConnectError, ConnectionError)):
            return "No se pudo conectar: el servidor no está en línea."
        if isinstance(e, (httpx.TimeoutException, TimeoutError, asyncio.TimeoutError)):
            return "Sin respuesta (tiempo agotado)."
    e = hojas[0]
    return f"{type(e).__name__}: {str(e)[:120]}"


def _conexion(url: str, token_de_sesion, tiempos: dict) -> dict:
    return {
        "transport": "streamable_http",
        "url": url,
        "auth": TokenAuth(token_de_sesion),
        "timeout": timedelta(seconds=tiempos["llamada_s"]),
    }


async def _consultar_una(cliente, clave, servidor, permitidas, conexion_s) -> EstadoTarjeta:
    estado = EstadoTarjeta(clave, servidor["nombre"], False)
    inicio = time.perf_counter()
    try:
        async with asyncio.timeout(conexion_s):
            async with cliente.session(clave) as sesion:
                ofrecidas = [t.name for t in (await sesion.list_tools()).tools]
                recursos = [str(r.uri) for r in (await sesion.list_resources()).resources]
                recursos += [r.uriTemplate for r in (await sesion.list_resource_templates()).resourceTemplates]
                prompts = [p.name for p in (await sesion.list_prompts()).prompts]
        estado.en_linea = True
        estado.tools = [t for t in ofrecidas if t in permitidas]
        estado.ignoradas = [t for t in ofrecidas if t not in permitidas]
        estado.faltantes = [t for t in permitidas if t not in ofrecidas]
        estado.recursos, estado.prompts = recursos, prompts
        estado.mensaje = "En línea"
    except BaseException as e:      # incluye los ExceptionGroup de la conexión
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        estado.mensaje = explicar_error(e)
    estado.ms = round((time.perf_counter() - inicio) * 1000)
    return estado


async def consultar_tarjetas_async(token_de_sesion, rol: str, servidores: dict, roles: dict) -> list[EstadoTarjeta]:
    """Estado, y capacidades descubiertas, de cada tarjeta que el rol puede ver."""
    tarjetas = roles[rol]
    tiempos = servidores["tiempos"]
    conexiones = {c: _conexion(servidores["servidores"][c]["url"], token_de_sesion, tiempos) for c in tarjetas}
    cliente = MultiServerMCPClient(conexiones)
    estados = await asyncio.gather(*(
        _consultar_una(cliente, c, servidores["servidores"][c], tools, tiempos["conexion_s"])
        for c, tools in tarjetas.items()
    ))
    return list(estados)


def consultar_tarjetas(token_de_sesion, rol: str, servidores: dict, roles: dict) -> list[EstadoTarjeta]:
    """Versión síncrona para Streamlit."""
    return asyncio.run(consultar_tarjetas_async(token_de_sesion, rol, servidores, roles))


def crear_cliente(token_de_sesion, rol: str, servidores: dict, roles: dict) -> MultiServerMCPClient:
    """Cliente MCP con solo las tarjetas del rol, listo para que el agente obtenga las herramientas."""
    tiempos = servidores["tiempos"]
    return MultiServerMCPClient({
        c: _conexion(servidores["servidores"][c]["url"], token_de_sesion, tiempos) for c in roles[rol]
    })
