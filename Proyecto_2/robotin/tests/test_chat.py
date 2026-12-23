from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.chat import SISTEMA_BASICO, responder, texto_de


class Falso:
    def __init__(self, respuesta):
        self.respuesta, self.recibido = respuesta, None

    def invoke(self, mensajes):
        self.recibido = mensajes
        return self.respuesta


def test_responder_arma_los_mensajes_en_orden():
    llm = Falso(AIMessage(content="Hola, soy Robotín."))
    texto, ms = responder(llm, [{"role": "user", "content": "hola"}])
    assert texto == "Hola, soy Robotín." and ms >= 0
    assert isinstance(llm.recibido[0], SystemMessage) and llm.recibido[0].content == SISTEMA_BASICO
    assert isinstance(llm.recibido[1], HumanMessage)


def test_historial_largo_se_recorta():
    llm = Falso(AIMessage(content="ok"))
    historial = [{"role": "user" if i % 2 == 0 else "assistant", "content": str(i)} for i in range(50)]
    responder(llm, historial, max_mensajes=10)
    assert len(llm.recibido) == 11            # sistema + los últimos 10


def test_respuesta_en_bloques_como_gemini():
    r = AIMessage(content=[{"type": "text", "text": "Hola "}, {"type": "text", "text": "mundo"}])
    assert texto_de(r) == "Hola mundo"
