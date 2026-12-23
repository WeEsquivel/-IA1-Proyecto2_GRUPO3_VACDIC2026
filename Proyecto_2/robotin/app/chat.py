"""Conversación básica con el modelo de lenguaje (sin herramientas todavía)."""
import time

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

SISTEMA_BASICO = (
    "Eres Robotín, el asistente de una farmacia en Guatemala. Responde siempre en español, "
    "con amabilidad y de forma breve. Por ahora no tienes herramientas conectadas: si te piden "
    "precios, existencias, citas o datos reales, explica que todavía no puedes consultarlos y "
    "no inventes nada."
)


def texto_de(respuesta) -> str:
    contenido = respuesta.content
    if isinstance(contenido, str):
        return contenido
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in contenido)


def responder(llm, historial: list[dict], sistema: str = SISTEMA_BASICO, max_mensajes: int = 20):
    """Devuelve (texto, milisegundos). `historial` es una lista de {'role', 'content'}."""
    mensajes = [SystemMessage(content=sistema)]
    for m in historial[-max_mensajes:]:
        clase = HumanMessage if m["role"] == "user" else AIMessage
        mensajes.append(clase(content=m["content"]))
    inicio = time.perf_counter()
    respuesta = llm.invoke(mensajes)
    return texto_de(respuesta), (time.perf_counter() - inicio) * 1000
