"""Agente de Robotín (issue #41): LangGraph + herramientas MCP del rol.

Flujo (Figura 3 del enunciado): el modelo decide qué herramienta usar, se ejecuta, el modelo ve el
resultado y decide si necesita otra, hasta dar la respuesta final. Todo queda en eventos para el panel
de trazas. Si el modelo principal falla (límite de uso, sin internet...), se usa el de respaldo.
"""
import asyncio
import inspect
import json
import os
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Annotated, Callable, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from app.config import ETIQUETAS_ROL, RAIZ

MAX_PASOS = 8                 # vueltas máximas al modelo por pregunta
MAX_RESULTADO = 4000          # caracteres de un resultado de tool que ve el modelo
MAX_HISTORIAL = 40            # mensajes que se reenvían al modelo
TIMEOUT_MODELO_S = 60         # segundos que se espera a un modelo antes de pasar al respaldo
PROMPT = RAIZ / "config" / "prompts" / "agente.txt"


class ErrorModelo(Exception):
    """Ni el modelo principal ni el de respaldo respondieron."""


@dataclass
class Evento:
    tipo: str                       # modelo | respaldo | tool | error
    detalle: str
    ms: float | None = None
    tarjeta: str | None = None
    herramienta: str | None = None
    argumentos: dict | None = None
    es_error: bool = False
    resultado: str | None = None     # texto que devolvió la herramienta (recortado)


@dataclass
class Pendiente:
    """Acciones que modifican datos y esperan la confirmación del usuario."""
    acciones: list                  # [{"id", "nombre", "argumentos", "tarjeta"}] solo las ✎
    llamadas: list                  # todas las llamadas del mensaje del modelo


@dataclass
class Resultado:
    texto: str
    mensajes: list                  # historial completo actualizado (sin el mensaje de sistema)
    eventos: list = field(default_factory=list)
    herramientas_usadas: list = field(default_factory=list)   # nombres, en orden, de las tools ejecutadas
    error: str | None = None
    pendiente: Pendiente | None = None   # hay una acción ✎ esperando confirmación


class Estado(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    pasos: int


# ------------------------------------------------------------------ utilidades
def texto_de(contenido) -> str:
    """Texto de la respuesta de un modelo (algunos proveedores devuelven bloques)."""
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, (list, tuple)):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenido)
    return str(contenido)


def construir_sistema(sesion, hoy: date | None = None, ruta: Path = PROMPT, caidas: list | None = None) -> str:
    sucursal = f" (sucursal {sesion.sucursal_id})" if sesion.sucursal_id else ""
    texto = ruta.read_text(encoding="utf-8").format(
        usuario=sesion.usuario, rol=ETIQUETAS_ROL[sesion.rol], sucursal=sucursal,
        fecha=(hoy or date.today()).isoformat(),
    )
    if caidas:
        texto += ("\n\nAviso del sistema: ahora mismo no responden estas tarjetas: " + ", ".join(caidas) +
                  ". No uses sus herramientas; si el usuario necesita algo de ellas, dile con claridad que no están disponibles por ahora.")
    return texto


def recortar(mensajes: list, maximo: int = MAX_HISTORIAL) -> list:
    """Se queda con los últimos mensajes sin dejar llamadas a herramientas huérfanas:
    el historial recortado siempre empieza en un mensaje del usuario."""
    if len(mensajes) <= maximo:
        return list(mensajes)
    corte = mensajes[-maximo:]
    while corte and not isinstance(corte[0], HumanMessage):
        corte = corte[1:]
    return corte


def _error_json(codigo: str, mensaje: str) -> str:
    return json.dumps({"codigo": codigo, "mensaje": mensaje}, ensure_ascii=False)


def _es_error(texto: str) -> bool:
    try:
        datos = json.loads(texto)
    except (ValueError, TypeError):
        return False
    return isinstance(datos, dict) and "codigo" in datos and "mensaje" in datos


def _a_texto(resultado) -> str:
    if isinstance(resultado, tuple):          # (contenido, artefacto)
        resultado = resultado[0]
    texto = json.dumps(resultado, ensure_ascii=False) if isinstance(resultado, dict) else texto_de(resultado)
    return texto if len(texto) <= MAX_RESULTADO else texto[:MAX_RESULTADO] + "… [resultado recortado]"


# Tools marcadas como "modifica datos" en el catálogo del contrato.
TOOLS_QUE_MODIFICAN = frozenset({"reindexar_catalogo", "agendar_cita", "cancelar_cita", "registrar_asistencia"})


def _modifica_datos(tool) -> bool:
    """Modifica datos si está en el catálogo o si el servidor anuncia readOnlyHint = false."""
    nombre = tool.name.split("__")[-1]          # quita el prefijo de tarjeta, si lo tiene
    anuncia = (getattr(tool, "metadata", None) or {}).get("readOnlyHint") is False
    return nombre in TOOLS_QUE_MODIFICAN or anuncia


# ------------------------------------------------------------------ agente
class Agente:
    def __init__(self, modelo, herramientas: list, sistema: str, *, respaldo=None, nombre_modelo: str = "modelo",
                 nombre_respaldo: str = "respaldo", tarjeta_de: dict | None = None, confirmar: Callable | None = None,
                 al_evento: Callable | None = None, max_pasos: int = MAX_PASOS, timeout_s: float | None = None):
        self._tools = {t.name: t for t in herramientas}
        self._modelo = modelo.bind_tools(herramientas) if herramientas else modelo
        self._respaldo = (respaldo.bind_tools(herramientas) if herramientas else respaldo) if respaldo else None
        self._sistema, self._tarjeta_de = sistema, tarjeta_de or {}
        self._confirmar, self._al_evento, self.max_pasos = confirmar, al_evento, max_pasos
        self.nombre_modelo, self.nombre_respaldo = nombre_modelo, nombre_respaldo
        self.timeout_s = timeout_s if timeout_s is not None else float(os.getenv("LLM_TIMEOUT_S") or TIMEOUT_MODELO_S)
        self.eventos: list[Evento] = []
        self._pendiente: Pendiente | None = None
        self._grafo = self._construir()

    def herramienta(self, nombre: str):
        """La herramienta con ese nombre (o None): la usan el evaluador y las pruebas."""
        return self._tools.get(nombre)

    # -------------------------------------------------------------- eventos
    def _emitir(self, evento: Evento) -> None:
        self.eventos.append(evento)
        if self._al_evento:
            self._al_evento(evento)

    # -------------------------------------------------------------- modelo
    async def _invocar_modelo(self, mensajes):
        inicio = time.perf_counter()
        try:
            async with asyncio.timeout(self.timeout_s):
                respuesta = await self._modelo.ainvoke(mensajes)
            self._emitir(Evento("modelo", f"Respuesta de {self.nombre_modelo}", (time.perf_counter() - inicio) * 1000))
            return respuesta
        except Exception as e:      # límite de uso (429), sin conexión, clave inválida...
            self._emitir(Evento("error", f"{self.nombre_modelo} falló: {type(e).__name__}: {str(e)[:140]}",
                                (time.perf_counter() - inicio) * 1000, es_error=True))
            if self._respaldo is None:
                raise ErrorModelo(str(e)) from e
        inicio = time.perf_counter()
        try:
            async with asyncio.timeout(self.timeout_s):
                respuesta = await self._respaldo.ainvoke(mensajes)
        except Exception as e:
            self._emitir(Evento("error", f"{self.nombre_respaldo} (respaldo) falló: {type(e).__name__}: {str(e)[:140]}",
                                es_error=True))
            raise ErrorModelo(str(e)) from e
        self._emitir(Evento("respaldo", f"Respuesta de {self.nombre_respaldo} (modelo de respaldo)",
                            (time.perf_counter() - inicio) * 1000))
        return respuesta

    # -------------------------------------------------------------- herramientas
    async def _confirmado(self, nombre: str, argumentos: dict) -> bool:
        if self._confirmar is None:
            return False
        resultado = self._confirmar(nombre, argumentos)
        return bool(await resultado if inspect.isawaitable(resultado) else resultado)

    async def _ejecutar(self, llamada: dict, confirmadas: set | None = None) -> ToolMessage:
        nombre, args, id_ = llamada["name"], llamada.get("args") or {}, llamada.get("id") or llamada["name"]
        tarjeta = self._tarjeta_de.get(nombre)
        tool = self._tools.get(nombre)
        inicio = time.perf_counter()

        if tool is None:
            contenido = _error_json("NO_ENCONTRADO", f"La herramienta '{nombre}' no está disponible para tu rol.")
        elif _modifica_datos(tool) and not (id_ in confirmadas if confirmadas is not None else await self._confirmado(nombre, args)):
            if confirmadas is not None:     # el usuario vio la acción y la canceló
                contenido = _error_json("CANCELADA_POR_EL_USUARIO",
                                        "El usuario no confirmó la acción: no se ejecutó. Dile que quedó cancelada.")
            else:
                contenido = _error_json(
                    "CONFIRMACION_REQUERIDA",
                    "Esta acción modifica datos y el usuario no la ha confirmado. No se ejecutó: "
                    "muéstrale los datos y pídele que confirme.")
        else:
            try:
                contenido = _a_texto(await tool.ainvoke(args))
            except Exception as e:                       # argumentos inválidos, servidor caído...
                contenido = _error_json("DEPENDENCIA_CAIDA", f"{type(e).__name__}: {str(e)[:200]}")

        es_error = _es_error(contenido)
        resumen = contenido if len(contenido) <= 160 else contenido[:160] + "…"
        prefijo = f"{tarjeta}." if tarjeta else ""
        self._emitir(Evento("tool", f"{prefijo}{nombre}({json.dumps(args, ensure_ascii=False)}) → {resumen}",
                            (time.perf_counter() - inicio) * 1000, tarjeta, nombre, args, es_error, contenido[:500]))
        return ToolMessage(content=contenido, tool_call_id=id_, name=nombre)

    # -------------------------------------------------------------- grafo
    async def _nodo_modelo(self, estado: Estado):
        mensajes = [SystemMessage(content=self._sistema)] + recortar(estado["messages"])
        respuesta = await self._invocar_modelo(mensajes)
        return {"messages": [respuesta], "pasos": estado["pasos"] + 1}

    async def _nodo_herramientas(self, estado: Estado):
        return {"messages": [await self._ejecutar(c) for c in estado["messages"][-1].tool_calls]}

    async def _nodo_limite(self, estado: Estado):
        """Demasiadas vueltas: se cierran las llamadas pendientes para no dejar el historial inconsistente."""
        pendientes = [ToolMessage(content=_error_json("LIMITE_DE_PASOS", "No se ejecutó: se alcanzó el máximo de pasos."),
                                  tool_call_id=c.get("id") or c["name"], name=c["name"])
                      for c in estado["messages"][-1].tool_calls]
        self._emitir(Evento("error", f"Se alcanzó el máximo de {self.max_pasos} pasos", es_error=True))
        cierre = AIMessage(content="No pude completar la consulta en un número razonable de pasos. "
                                   "¿Puedes reformular o dividirla en partes más simples?")
        return {"messages": pendientes + [cierre]}

    def _requiere_confirmacion(self, llamada: dict) -> bool:
        tool = self._tools.get(llamada["name"])
        return tool is not None and _modifica_datos(tool)

    async def _nodo_pendiente(self, estado: Estado):
        """Pausa: hay una acción ✎ y la confirma el usuario en la interfaz (ver `continuar`)."""
        llamadas = estado["messages"][-1].tool_calls
        acciones = [{"id": c.get("id") or c["name"], "nombre": c["name"], "argumentos": c.get("args") or {},
                     "tarjeta": self._tarjeta_de.get(c["name"])} for c in llamadas if self._requiere_confirmacion(c)]
        self._pendiente = Pendiente(acciones, list(llamadas))
        return {}

    def _despues_del_modelo(self, estado: Estado) -> str:
        llamadas = getattr(estado["messages"][-1], "tool_calls", None)
        if not llamadas:
            return END
        if estado["pasos"] >= self.max_pasos:
            return "limite"
        if self._confirmar is None and any(self._requiere_confirmacion(c) for c in llamadas):
            return "pendiente"
        return "herramientas"

    def _construir(self):
        g = StateGraph(Estado)
        g.add_node("modelo", self._nodo_modelo)
        g.add_node("herramientas", self._nodo_herramientas)
        g.add_node("limite", self._nodo_limite)
        g.add_node("pendiente", self._nodo_pendiente)
        g.add_edge(START, "modelo")
        g.add_conditional_edges("modelo", self._despues_del_modelo, ["herramientas", "limite", "pendiente", END])
        g.add_edge("herramientas", "modelo")
        g.add_edge("limite", END)
        g.add_edge("pendiente", END)
        return g.compile()

    # -------------------------------------------------------------- uso
    async def _correr(self, entrada: list) -> Resultado:
        self._pendiente = None
        try:
            estado = await self._grafo.ainvoke({"messages": entrada, "pasos": 0})
        except ErrorModelo as e:
            texto = ("No pude contactar al modelo de lenguaje (ni al de respaldo). "
                     "Revisa tu conexión y la configuración e inténtalo de nuevo.")
            return Resultado(texto, entrada + [AIMessage(content=texto)], list(self.eventos), [], str(e))
        mensajes = estado["messages"]
        usadas = [e.herramienta for e in self.eventos if e.tipo == "tool" and not e.es_error]
        if self._pendiente is not None:
            return Resultado("Necesito tu confirmación para ejecutar esta acción.", mensajes, list(self.eventos),
                             usadas, pendiente=self._pendiente)
        texto = texto_de(mensajes[-1].content).strip() or "No obtuve una respuesta del modelo. Inténtalo de nuevo."
        return Resultado(texto, mensajes, list(self.eventos), usadas)

    async def responder(self, historial: list, pregunta: str) -> Resultado:
        """Responde una pregunta con el historial previo. Devuelve el historial actualizado.

        Si el modelo pide una acción que modifica datos, devuelve `pendiente` y se detiene hasta `continuar`."""
        self.eventos = []
        return await self._correr(recortar(historial) + [HumanMessage(content=pregunta)])

    async def continuar(self, historial: list, confirmadas: set) -> Resultado:
        """Reanuda tras una confirmación: ejecuta las acciones cuyo id está en `confirmadas` (el resto se cancela)."""
        ultimo = historial[-1] if historial else None
        if not isinstance(ultimo, AIMessage) or not ultimo.tool_calls:
            raise ValueError("No hay una acción pendiente en el historial.")
        self.eventos = []
        resultados = [await self._ejecutar(c, set(confirmadas)) for c in ultimo.tool_calls]
        return await self._correr(list(historial) + resultados)


# ------------------------------------------------------------------ construcción desde la configuración
def _crear(proveedor: str | None, modelo: str | None):
    from app.llm import crear_modelo
    return crear_modelo(proveedor, modelo), f"{proveedor or os.getenv('LLM_PROVEEDOR')} / {modelo or os.getenv('LLM_MODELO')}"


def crear_agente(sesion, token, servidores: dict, roles: dict, *, confirmar=None, al_evento=None):
    """Arma el agente del usuario: herramientas de su rol, modelo principal y respaldo.

    Devuelve (agente, tarjetas_caidas). El respaldo sale de LLM_RESPALDO_PROVEEDOR y LLM_RESPALDO_MODELO (opcional).
    """
    from app.herramientas import herramientas_del_rol
    from app.mcp_cliente import crear_cliente

    cliente = crear_cliente(token, sesion.rol, servidores, roles)
    h = herramientas_del_rol(cliente, sesion.rol, roles, servidores["tiempos"]["conexion_s"])

    respaldo = nombre_respaldo = None
    if os.getenv("LLM_RESPALDO_PROVEEDOR") and os.getenv("LLM_RESPALDO_MODELO"):
        try:
            respaldo, nombre_respaldo = _crear(os.getenv("LLM_RESPALDO_PROVEEDOR"), os.getenv("LLM_RESPALDO_MODELO"))
        except Exception:
            respaldo = None        # sin la clave o el paquete del respaldo, se sigue solo con el principal
    try:
        modelo, nombre = _crear(None, None)
    except Exception:
        if respaldo is None:
            raise
        modelo, nombre, respaldo, nombre_respaldo = respaldo, nombre_respaldo, None, None   # el respaldo hace de principal

    caidas = [servidores["servidores"][c]["nombre"] for c in h.caidas]
    agente = Agente(modelo, h.tools, construir_sistema(sesion, caidas=caidas), respaldo=respaldo, nombre_modelo=nombre,
                    nombre_respaldo=nombre_respaldo or "respaldo", tarjeta_de=h.tarjeta_de,
                    confirmar=confirmar, al_evento=al_evento)
    return agente, h.caidas
