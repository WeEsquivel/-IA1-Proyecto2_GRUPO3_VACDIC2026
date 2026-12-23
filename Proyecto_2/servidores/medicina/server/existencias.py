import json
import os
import re

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .autenticacion import firmar_servicio
from .errores import ErrorTool

SEGURO = re.compile(r"^[a-z0-9 +.\-]{1,80}$")
LIMITE_FILAS = 200


def _vista(variable: str, defecto: str) -> str:
    vista = os.environ.get(variable, defecto)
    if not re.fullmatch(r"[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)?", vista):
        raise RuntimeError(f"{variable} no es un nombre de vista válido.")
    return vista


def construir_sql(termino: str, sucursal: str | None = None) -> str:
    termino = termino.lower().replace("_", " ")
    if not SEGURO.match(termino):
        raise ErrorTool("ARGUMENTO_INVALIDO", "El nombre del medicamento tiene caracteres no permitidos.")
    sin_acentos = "translate(lower({}), 'áéíóúüñ', 'aeiouun')"
    producto = sin_acentos.format("i.producto")
    principio = sin_acentos.format("c.principio_activo")
    filtro = f"({producto} LIKE '%{termino}%' OR {principio} LIKE '%{termino}%')"
    if sucursal:
        suc = sucursal.lower().replace("_", " ")
        if not SEGURO.match(suc):
            raise ErrorTool("ARGUMENTO_INVALIDO", "El nombre de la sucursal tiene caracteres no permitidos.")
        filtro += f" AND {sin_acentos.format('i.sucursal')} = '{suc}'"
    return (
        "SELECT i.producto, c.principio_activo, i.presentacion, i.sucursal, i.existencias "
        f"FROM {_vista('BD_VISTA_INVENTARIO', 'v_inventario_actual')} i "
        f"JOIN {_vista('BD_VISTA_CATALOGO', 'v_catalogo')} c USING (producto_id) "
        f"WHERE {filtro} ORDER BY i.producto, i.sucursal"
    )


def _filas(contenido: dict) -> list[dict]:
    filas = contenido.get("filas", contenido.get("rows", []))
    columnas = contenido.get("columnas", contenido.get("columns"))
    salida = []
    for fila in filas:
        if isinstance(fila, dict):
            salida.append(fila)
        elif columnas:
            salida.append(dict(zip(columnas, fila)))
    return salida


class ClienteBaseDatos:

    def __init__(self, url: str | None = None, secreto: str | None = None):
        self.url = url or os.environ.get("BD_MCP_URL", "")
        self.secreto = secreto

    async def consultar(self, sql: str) -> list[dict]:
        if not self.url:
            raise ErrorTool("DEPENDENCIA_CAIDA", "No está configurada la dirección del servidor de Base de datos.")
        from .autenticacion import secreto_desde_entorno

        token = firmar_servicio(self.secreto or secreto_desde_entorno())
        try:
            async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=10) as http:
                async with streamable_http_client(self.url, http_client=http) as (lectura, escritura, _):
                    async with ClientSession(lectura, escritura) as sesion:
                        await sesion.initialize()
                        respuesta = await sesion.call_tool("consultar", {"sql": sql, "limite": LIMITE_FILAS})
        except Exception:
            raise ErrorTool("DEPENDENCIA_CAIDA", "No se pudo consultar el servidor de Base de datos.") from None
        texto = "".join(getattr(c, "text", "") for c in respuesta.content)
        if respuesta.isError:
            raise ErrorTool("DEPENDENCIA_CAIDA", "El servidor de Base de datos rechazó la consulta.")
        contenido = respuesta.structuredContent or json.loads(texto or "{}")
        return _filas(contenido)

    async def existencias(self, termino: str, sucursal: str | None = None) -> list[dict]:
        return await self.consultar(construir_sql(termino, sucursal))
