import json

from mcp.types import CallToolResult, TextContent


class ErrorTool(Exception):
    def __init__(self, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


def resultado_error(codigo: str, mensaje: str) -> CallToolResult:
    datos = {"codigo": codigo, "mensaje": mensaje}
    cuerpo = json.dumps(datos, ensure_ascii=False)
    return CallToolResult(isError=True, content=[TextContent(type="text", text=cuerpo)], structuredContent=datos)
