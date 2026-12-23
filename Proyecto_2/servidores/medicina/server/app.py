import json
import logging
import os
from functools import wraps
from typing import Any
from urllib.parse import unquote

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolRequest, ServerResult, ToolAnnotations
from mcp.server.transport_security import TransportSecuritySettings

from . import motor, validacion as v
from .autenticacion import ProteccionToken, secreto_desde_entorno
from .errores import ErrorTool, resultado_error
from .existencias import ClienteBaseDatos

registro = logging.getLogger("medicina")

AVISO = "Esta orientación no sustituye la valoración de un profesional de la salud."

mcp = FastMCP(
    "medicina",
    json_response=True,
    stateless_http=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

base_datos = ClienteBaseDatos()
LECTURA = ToolAnnotations(readOnlyHint=True, idempotentHint=True)


def con_errores(funcion):

    @wraps(funcion)
    async def envuelta(*args, **kwargs):
        try:
            return await funcion(*args, **kwargs)
        except ErrorTool as error:
            return resultado_error(error.codigo, error.mensaje)
        except Exception:
            registro.exception("fallo inesperado en %s", funcion.__name__)
            return resultado_error("ERROR_INTERNO", "Ocurrió un error interno en el servidor de Medicina.")

    return envuelta


def datos_paciente(edad, peso_kg, embarazo, alergias, medicamentos_actuales):
    anios = v.edad(edad)
    return {
        "edad": anios,
        "peso": v.peso(peso_kg),
        "embarazo": v.embarazo(embarazo, anios),
        "alergias": v.principios(alergias, "alergias"),
        "actuales": v.principios(medicamentos_actuales, "medicamentos_actuales"),
    }


@mcp.tool(annotations=LECTURA)
@con_errores
async def diagnosticar(
    sintomas: list[str],
    edad: int,
    peso_kg: float,
    embarazo: bool,
    alergias: list[str] | None = None,
    medicamentos_actuales: list[str] | None = None,
) -> dict[str, Any]:
    """Diagnósticos compatibles con su justificación y alarmas"""
    lista = v.lista_de_textos(sintomas, "sintomas", obligatoria=True)
    p = datos_paciente(edad, peso_kg, embarazo, alergias, medicamentos_actuales)
    return motor.diagnosticar(lista, p["edad"], p["embarazo"])


@mcp.tool(annotations=LECTURA)
@con_errores
async def recomendar_medicamento(
    diagnostico: str,
    edad: int,
    peso_kg: float,
    embarazo: bool,
    alergias: list[str] | None = None,
    medicamentos_actuales: list[str] | None = None,
    sintomas: list[str] | None = None,
) -> dict[str, Any]:
    """Medicamentos seguros y descartados. No recomienda si hay alarma"""
    nombre = v.normalizar(v.texto(diagnostico, "diagnostico"))
    p = datos_paciente(edad, peso_kg, embarazo, alergias, medicamentos_actuales)
    lista = v.lista_de_textos(sintomas, "sintomas")
    resultado = motor.recomendar(nombre, lista, p["edad"], p["embarazo"], p["alergias"], p["actuales"])
    if not resultado.get("encontrado"):
        raise ErrorTool("NO_ENCONTRADO", "Ese diagnóstico no está en la base de conocimiento de Medicina.")
    return resultado


@mcp.tool(annotations=LECTURA)
@con_errores
async def verificar_interacciones(medicamentos: list[str]) -> dict[str, Any]:
    """Pares de medicamentos que interactúan"""
    lista = v.principios(medicamentos, "medicamentos", obligatoria=True)
    if len(set(lista)) < 2:
        raise ErrorTool("ARGUMENTO_INVALIDO", "Se necesitan al menos dos medicamentos.")
    return motor.interacciones(lista)


def _unidades(fila) -> int:
    try:
        return int(fila.get("existencias") or 0)
    except (TypeError, ValueError):
        return 0


def _disponibles(filas: list[dict]) -> list[dict]:
    return [
        {"sucursal": f.get("sucursal"), "producto": f.get("producto"),
         "principio_activo": f.get("principio_activo"), "unidades": _unidades(f)}
        for f in filas
        if _unidades(f) > 0
    ]


def _apto(principio: str | None, p: dict) -> bool:
    for componente in v.principios([principio or ""], "principio_activo"):
        e = motor.evaluar(componente, p["edad"], p["embarazo"], p["alergias"], p["actuales"])
        if e.get("conocido") and not e.get("seguro"):
            return False
    return True


@mcp.tool(annotations=LECTURA)
@con_errores
async def revisar_existencias(medicamento: str, sucursal: str | None = None) -> dict[str, Any]:
    """Unidades disponibles en una sucursal o en todas"""
    nombre = v.texto(medicamento, "medicamento")
    destino = v.texto(sucursal, "sucursal", obligatorio=False)
    termino = v.normalizar(nombre)
    filas = await base_datos.existencias(termino, destino)
    if not filas:
        general = await base_datos.existencias(termino) if destino else []
        if not general:
            raise ErrorTool("NO_ENCONTRADO", "No hay ningún producto que coincida con ese medicamento.")
    disponibles = _disponibles(filas)
    return {
        "medicamento": nombre,
        "sucursal": destino,
        "disponible": bool(disponibles),
        "existencias": disponibles,
        "unidades_total": sum(d["unidades"] for d in disponibles),
    }


@mcp.tool(annotations=LECTURA)
@con_errores
async def sugerir_alternativa(
    medicamento: str,
    sucursal: str,
    edad: int,
    peso_kg: float,
    embarazo: bool,
    alergias: list[str] | None = None,
    medicamentos_actuales: list[str] | None = None,
) -> dict[str, Any]:
    """Opciones seguras para el paciente con existencias"""
    nombre = v.texto(medicamento, "medicamento")
    destino = v.texto(sucursal, "sucursal")
    p = datos_paciente(edad, peso_kg, embarazo, alergias, medicamentos_actuales)
    termino = v.normalizar(nombre)

    en_cualquier_sucursal = await base_datos.existencias(termino)
    principios_activos = {
        f.get("principio_activo") for f in en_cualquier_sucursal if f.get("principio_activo")
    } or {termino.replace("_", " ")}

    mismo_principio = []
    for principio in sorted(principios_activos):
        if not _apto(principio, p):
            continue
        for fila in _disponibles(await base_datos.existencias(v.normalizar(principio), destino)):
            mismo = v.normalizar(fila["principio_activo"] or "") == v.normalizar(principio)
            if mismo and v.normalizar(fila["producto"]) != termino:
                mismo_principio.append(fila)

    otras = []
    componentes = {c for p in principios_activos for c in v.principios([p], "principio_activo")}
    for componente in sorted(componentes):
        resultado = motor.alternativas(componente, p["edad"], p["embarazo"], p["alergias"], p["actuales"])
        for alterna in resultado["alternativas"]:
            filas = [
                f for f in _disponibles(await base_datos.existencias(alterna["medicamento"], destino))
                if _apto(f["principio_activo"], p)
            ]
            if filas:
                otras.append({
                    "principio_activo": alterna["medicamento"],
                    "nombre": alterna["nombre"],
                    "dosis": alterna["dosis"],
                    "requiere_receta": alterna["requiere_receta"],
                    "advertencias": alterna["advertencias"],
                    "productos": filas,
                })
    if not mismo_principio and not otras:
        raise ErrorTool("NO_DISPONIBLE", "No hay alternativas seguras con existencias en esa sucursal.")
    return {"medicamento": nombre, "sucursal": destino,
            "mismo_principio": mismo_principio, "otras_opciones": otras}


@mcp.resource("medicina://enfermedades", mime_type="application/json")
def recurso_enfermedades() -> str:
    """Enfermedades de la base de conocimiento con sus criterios de diagnóstico y de exclusión."""
    return json.dumps(motor.enfermedades(), ensure_ascii=False)


@mcp.resource("medicina://signos-alarma", mime_type="application/json")
def recurso_signos_alarma() -> str:
    """Signos de alarma y a dónde referir en cada caso."""
    return json.dumps(motor.signos_alarma(), ensure_ascii=False)


@mcp.resource("medicina://medicamentos/{principio_activo}", mime_type="application/json")
def recurso_medicamento(principio_activo: str) -> str:
    """Ficha completa de un medicamento"""
    ficha = motor.ficha(v.normalizar(unquote(principio_activo)))
    if not ficha.get("encontrado"):
        raise ValueError("Ese principio activo no está en la base de conocimiento de Medicina.")
    return json.dumps(ficha, ensure_ascii=False)


@mcp.prompt()
def consulta_paciente(sintomas: str, edad: str, sucursal: str) -> str:
    """Guía para encadenar diagnóstico, recomendación y existencias."""
    return (
        f"Paciente de {edad} años con estos síntomas: {sintomas}. Sucursal: {sucursal}.\n"
        "1. Llama a diagnosticar. Si hay signo de alarma, refiere al médico o a emergencias y no recomiendes nada más.\n"
        "2. Si no hay alarma, llama a recomendar_medicamento con el diagnóstico más probable.\n"
        "3. Con cada medicamento seguro, llama a revisar_existencias en la sucursal indicada.\n"
        "4. Si no hay existencias, llama a sugerir_alternativa.\n"
        "Usa solo las dosis que devuelven las tools y no inventes ninguna. "
        f"Cierra con este aviso: {AVISO}"
    )


@mcp.prompt()
def revisar_tratamiento(medicamentos_actuales: str) -> str:
    """Guía para revisar el tratamiento actual de un paciente."""
    return (
        f"Medicamentos actuales del paciente: {medicamentos_actuales}.\n"
        "Llama a verificar_interacciones con esa lista y explica cada riesgo encontrado, "
        "ordenado de mayor a menor gravedad. Si no hay interacciones, dilo con claridad. "
        f"Cierra con este aviso: {AVISO}"
    )


def _con_argumentos_invalidos(manejador):

    async def envuelto(peticion):
        respuesta = await manejador(peticion)
        resultado = respuesta.root
        if getattr(resultado, "isError", False) and not (resultado.structuredContent or {}).get("codigo"):
            texto = resultado.content[0].text if resultado.content else ""
            if "validation error" in texto:
                campos = sorted({linea for linea in texto.splitlines()[1:] if linea and not linea.startswith(" ")})
                detalle = ", ".join(campos) if campos else "argumentos"
                return ServerResult(resultado_error("ARGUMENTO_INVALIDO", f"Argumentos inválidos o faltantes: {detalle}."))
        return respuesta

    return envuelto


def crear_app(secreto: str | None = None):
    motor.cargar()
    manejadores = mcp._mcp_server.request_handlers
    if not getattr(manejadores[CallToolRequest], "_envuelto", False):
        nuevo = _con_argumentos_invalidos(manejadores[CallToolRequest])
        nuevo._envuelto = True
        manejadores[CallToolRequest] = nuevo
    return ProteccionToken(mcp.streamable_http_app(), secreto or secreto_desde_entorno())


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    puerto = int(os.environ.get("PUERTO", "8001"))
    registro.info("Servidor MCP de Medicina en http://0.0.0.0:%s/mcp", puerto)
    uvicorn.run(crear_app(), host="0.0.0.0", port=puerto, log_level="warning")
