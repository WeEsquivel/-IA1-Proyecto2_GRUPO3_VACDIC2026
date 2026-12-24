"""Servidor MCP simulado de una tarjeta.

Hace lo mismo que debe hacer un servidor real según docs/contratos.md:
  - valida el token (HS256, exp obligatorio, 30 s de tolerancia) y responde 401 si falla;
  - valida el encabezado Origin;
  - entrega en tools/resources/prompts solo lo que corresponde al ROL DEL TOKEN;
  - rechaza con PERMISO_DENEGADO una tool que el rol no tiene;
  - responde los errores como texto JSON {"codigo", "mensaje"}.
Las respuestas son datos fijos (simulacro).
"""
import json
import re
from urllib.parse import unquote, urlparse

import jwt
import mcp.types as types
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import ReadResourceContents
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from simulados.catalogo import Tarjeta

ROLES_VALIDOS = ("cliente", "farmaceutico", "gerente")
ORIGENES_PERMITIDOS = ("localhost", "127.0.0.1", "[::1]")


class ErrorHerramienta(Exception):
    """Error de una tool con el formato del contrato: texto JSON {"codigo", "mensaje"}."""

    def __init__(self, codigo: str, mensaje: str):
        super().__init__(json.dumps({"codigo": codigo, "mensaje": mensaje}, ensure_ascii=False))


class TokenInvalido(Exception):
    pass


def validar_token(cabecera: str | None, secreto: str) -> dict:
    """Devuelve los claims del token o lanza TokenInvalido."""
    if not cabecera or not cabecera.lower().startswith("bearer "):
        raise TokenInvalido("Falta el encabezado Authorization: Bearer.")
    try:
        c = jwt.decode(cabecera[7:].strip(), secreto, algorithms=["HS256"], leeway=30,
                       options={"require": ["exp", "sub", "rol"]})
    except jwt.PyJWTError as e:
        raise TokenInvalido(f"Token inválido: {type(e).__name__}") from e
    if c["rol"] not in ROLES_VALIDOS:
        raise TokenInvalido("Rol desconocido.")
    es_servicio = str(c["sub"]).startswith("servicio:")
    if c["rol"] == "cliente" and not isinstance(c.get("cliente_id"), int):
        raise TokenInvalido("Un token de cliente necesita cliente_id.")
    if c["rol"] == "farmaceutico" and not es_servicio and not isinstance(c.get("sucursal_id"), int):
        raise TokenInvalido("Un token de farmacéutico necesita sucursal_id.")
    return c


class AutenticacionASGI:
    """Middleware ASGI: 401 sin token válido, 403 con un Origin no permitido."""

    def __init__(self, app, secreto: str):
        self.app, self.secreto = app, secreto

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cab = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        origen = cab.get("origin")
        if origen and (urlparse(origen).hostname or "") not in ORIGENES_PERMITIDOS \
                and not (urlparse(origen).hostname or "").startswith("robotin-"):
            return await JSONResponse({"error": "Origin no permitido"}, status_code=403)(scope, receive, send)
        try:
            validar_token(cab.get("authorization"), self.secreto)
        except TokenInvalido as e:
            return await JSONResponse({"error": str(e)}, status_code=401,
                                      headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
        return await self.app(scope, receive, send)


def _coincide(plantilla: str, uri: str) -> dict | None:
    patron = "^" + re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>[^/]+)", re.escape(plantilla)) + "$"
    m = re.match(patron, uri)
    return {k: unquote(v) for k, v in m.groupdict().items()} if m else None


class ServidorSimulado(FastMCP):
    def __init__(self, tarjeta: Tarjeta, secreto: str, host: str = "127.0.0.1", puerto: int = 8000):
        super().__init__(
            name=f"{tarjeta.nombre} (simulado)", host=host, port=puerto,
            stateless_http=True, json_response=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        self.tarjeta, self.secreto = tarjeta, secreto

    # ------------------------------------------------------------------ identidad
    def _claims(self) -> dict:
        peticion = self.get_context().request_context.request
        return validar_token(peticion.headers.get("authorization"), self.secreto)

    def _rol(self) -> str:
        return self._claims()["rol"]

    # ------------------------------------------------------------------ tools
    async def list_tools(self):
        rol = self._rol()
        return [
            types.Tool(name=t.nombre, description=t.descripcion, inputSchema=t.esquema(),
                       annotations=types.ToolAnnotations(readOnlyHint=not t.modifica))
            for t in self.tarjeta.tools if rol in t.roles
        ]

    async def call_tool(self, name, arguments):
        claims = self._claims()
        tool = next((t for t in self.tarjeta.tools if t.nombre == name), None)
        if tool is None:
            raise ErrorHerramienta("NO_ENCONTRADO", f"La herramienta '{name}' no existe.")
        if claims["rol"] not in tool.roles:
            raise ErrorHerramienta("PERMISO_DENEGADO", f"El rol {claims['rol']} no puede usar '{name}'.")
        arguments = arguments or {}
        faltan = [n for n, (_, req, _) in tool.parametros.items() if req and arguments.get(n) in (None, "")]
        if faltan:
            raise ErrorHerramienta("ARGUMENTO_INVALIDO", f"Faltan argumentos obligatorios: {', '.join(faltan)}.")
        texto = json.dumps(tool.responde(arguments, claims), ensure_ascii=False)
        return [types.TextContent(type="text", text=texto)]

    # ------------------------------------------------------------------ resources
    async def list_resources(self):
        rol = self._rol()
        return [types.Resource(uri=r.uri, name=r.nombre, description=r.descripcion, mimeType="text/plain")
                for r in self.tarjeta.recursos if rol in r.roles and not r.es_plantilla]

    async def list_resource_templates(self):
        rol = self._rol()
        return [types.ResourceTemplate(uriTemplate=r.uri, name=r.nombre, description=r.descripcion, mimeType="text/plain")
                for r in self.tarjeta.recursos if rol in r.roles and r.es_plantilla]

    async def read_resource(self, uri):
        rol = self._rol()
        uri = str(uri)
        for r in self.tarjeta.recursos:
            parametros = _coincide(r.uri, uri) if r.es_plantilla else ({} if r.uri == uri else None)
            if parametros is None:
                continue
            if rol not in r.roles:
                raise ErrorHerramienta("PERMISO_DENEGADO", f"El rol {rol} no puede leer '{uri}'.")
            return [ReadResourceContents(content=r.contenido(parametros), mime_type="text/plain")]
        raise ErrorHerramienta("NO_ENCONTRADO", f"No existe el recurso '{uri}'.")

    # ------------------------------------------------------------------ prompts
    async def list_prompts(self):
        rol = self._rol()
        return [types.Prompt(name=p.nombre, description=p.descripcion,
                             arguments=[types.PromptArgument(name=n, description=d, required=req) for n, d, req in p.argumentos])
                for p in self.tarjeta.prompts if rol in p.roles]

    async def get_prompt(self, name, arguments=None):
        rol = self._rol()
        p = next((x for x in self.tarjeta.prompts if x.nombre == name), None)
        if p is None:
            raise ErrorHerramienta("NO_ENCONTRADO", f"No existe el prompt '{name}'.")
        if rol not in p.roles:
            raise ErrorHerramienta("PERMISO_DENEGADO", f"El rol {rol} no puede usar el prompt '{name}'.")
        texto = p.texto(arguments or {})
        return types.GetPromptResult(description=p.descripcion, messages=[
            types.PromptMessage(role="user", content=types.TextContent(type="text", text=texto))])

    def aplicacion(self):
        """App ASGI lista para uvicorn: el servidor MCP detrás del middleware de autenticación."""
        return AutenticacionASGI(self.streamable_http_app(), self.secreto)
