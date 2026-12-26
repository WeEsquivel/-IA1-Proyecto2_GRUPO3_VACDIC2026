"""Servidor MCP de Citas: FastMCP sobre Streamable HTTP en /mcp (puerto 8005 por defecto)."""
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import ValidationError

from . import herramientas, permisos
from .autenticacion import ProteccionToken, identidad_actual, secreto_desde_entorno
from .base import BaseCitas
from .errores import ErrorTool, resultado_error

registro = logging.getLogger("citas")


@dataclass
class Contexto:
    """Dependencias de las tools: se reemplazan en las pruebas (base de prueba, calendario simulado)."""

    base: BaseCitas = field(default_factory=BaseCitas)
    calendario: Any = None


def _codigo_de(error: BaseException) -> tuple[str, str]:
    causa = error.__cause__ or error
    if isinstance(causa, ErrorTool):
        return causa.codigo, causa.mensaje
    if isinstance(causa, ValidationError):
        campos = ", ".join(str(".".join(map(str, e["loc"]))) for e in causa.errors()) or "argumentos"
        return "ARGUMENTO_INVALIDO", f"Argumentos inválidos: {campos}."
    registro.exception("error interno en una tool")
    return "ERROR_INTERNO", "Ocurrió un error interno."


class ServidorCitas(FastMCP):
    """FastMCP con listas y llamadas filtradas por el rol del token (capa 2 del contrato)."""

    def _rol(self) -> str:
        return identidad_actual().rol

    async def list_tools(self):
        rol = self._rol()
        return [t for t in await super().list_tools() if permisos.tool_permitida(t.name, rol)]

    async def list_resources(self):
        rol = self._rol()
        return [r for r in await super().list_resources() if permisos.recurso_permitido(str(r.uri), rol)]

    async def list_resource_templates(self):
        rol = self._rol()
        return [t for t in await super().list_resource_templates()
                if permisos.recurso_permitido(t.uriTemplate, rol)]

    async def list_prompts(self):
        rol = self._rol()
        return [p for p in await super().list_prompts() if permisos.prompt_permitido(p.name, rol)]

    async def call_tool(self, name, arguments):
        if not permisos.tool_permitida(name, self._rol()):
            return resultado_error("PERMISO_DENEGADO", f"Tu rol no puede usar la herramienta {name}.")
        try:
            return await super().call_tool(name, arguments)
        except ToolError as error:
            codigo, mensaje = _codigo_de(error)
            return resultado_error(codigo, mensaje)
        except ErrorTool as error:
            return resultado_error(error.codigo, error.mensaje)

    async def get_prompt(self, name, arguments=None):
        if not permisos.prompt_permitido(name, self._rol()):
            raise ValueError(f"Tu rol no puede usar el prompt {name}.")
        return await super().get_prompt(name, arguments)

    async def read_resource(self, uri):
        rol = self._rol()
        if not any(permisos.recurso_permitido(p, rol) and _coincide(p, str(uri)) for p in permisos.RESOURCES):
            raise ValueError("Tu rol no puede leer este recurso.")
        return await super().read_resource(uri)


def _coincide(plantilla: str, uri: str) -> bool:
    if "{" not in plantilla:
        return plantilla == uri
    return uri.startswith(plantilla.split("{", 1)[0])


def crear_servidor(contexto: Contexto | None = None) -> ServidorCitas:
    servidor = ServidorCitas(
        "citas",
        json_response=True,
        stateless_http=True,
        # El Origin lo valida ProteccionToken contra ORIGENES_PERMITIDOS; aquí se apaga la
        # validación de Host del SDK, que rechazaría el nombre de Tailscale o de Docker.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    herramientas.registrar(servidor, contexto or Contexto())
    return servidor


def crear_app(secreto: str, contexto: Contexto | None = None) -> ProteccionToken:
    return ProteccionToken(crear_servidor(contexto).streamable_http_app(), secreto)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    puerto = int(os.environ.get("PUERTO", "8005"))
    uvicorn.run(crear_app(secreto_desde_entorno()), host="0.0.0.0", port=puerto, log_level="warning")
