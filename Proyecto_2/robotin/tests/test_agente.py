"""Agente de Robotín (issue #41) con un modelo guionado y los servidores MCP simulados."""
import asyncio
import json
from datetime import date

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app import agente as ag
from app.agente import Agente, ErrorModelo, construir_sistema, recortar
from app.auth import Sesion
from app.config import cargar_roles
from app.herramientas import herramientas_del_rol
from app.mcp_cliente import crear_cliente
from app.tokens import TokenDeSesion

ROLES = cargar_roles()
CLIENTE = Sesion("cliente15", "cliente", cliente_id=15)
FARMA = Sesion("farm.zona10", "farmaceutico", sucursal_id=2)
GERENTE = Sesion("gerente", "gerente")
_ids = iter(range(10_000))


def llama(nombre, **args):
    return AIMessage(content="", tool_calls=[{"name": nombre, "args": args, "id": f"c{next(_ids)}"}])


def dice(texto):
    return AIMessage(content=texto)


class ModeloGuionado:
    """Modelo falso: responde lo que diga el guion, en orden. Un Exception en el guion se lanza."""

    def __init__(self, *guion):
        self.guion, self.recibido, self.herramientas = list(guion), [], "sin bind_tools"

    def bind_tools(self, herramientas):
        self.herramientas = herramientas
        return self

    async def ainvoke(self, mensajes):
        self.recibido.append(list(mensajes))
        paso = self.guion.pop(0)
        paso = paso(mensajes) if callable(paso) else paso
        if isinstance(paso, Exception):
            raise paso
        return paso


def armar(sesion, servidores, modelo, **kw):
    cliente = crear_cliente(TokenDeSesion(sesion), sesion.rol, servidores, ROLES)
    h = herramientas_del_rol(cliente, sesion.rol, ROLES)
    return Agente(modelo, h.tools, construir_sistema(sesion), tarjeta_de=h.tarjeta_de, **kw)


def correr(agente, pregunta, historial=None):
    return asyncio.run(agente.responder(historial or [], pregunta))


# ---------------------------------------------------------------- el caso de la Figura 3
def test_cadena_de_cuatro_herramientas_del_farmaceutico(servidores):
    modelo = ModeloGuionado(
        llama("diagnosticar", sintomas="fiebre y dolor de cuerpo", alergias="penicilina"),
        llama("recomendar_medicamento", diagnostico="síndrome febril", alergias="penicilina"),
        llama("revisar_existencias", medicamento="paracetamol", sucursal="Zona 10"),
        llama("sugerir_alternativa", medicamento="paracetamol", sucursal="Zona 10"),
        dice("Sin existencias de paracetamol; hay Acetaminofén 500 mg (12 unidades)."),
    )
    r = correr(armar(FARMA, servidores, modelo), "Fiebre y dolor de cuerpo, alérgica a la penicilina, ¿qué le doy y hay en Zona 10?")
    assert r.herramientas_usadas == ["diagnosticar", "recomendar_medicamento", "revisar_existencias", "sugerir_alternativa"]
    assert "Acetaminofén" in r.texto
    assert [e.tarjeta for e in r.eventos if e.tipo == "tool"] == ["medicina"] * 4
    # El modelo vio el resultado de cada herramienta antes de decidir la siguiente
    assert any('"unidades": 0' in m.content for m in modelo.recibido[3] if isinstance(m, ToolMessage))


def test_el_modelo_recibe_el_sistema_y_solo_las_tools_de_su_rol(servidores):
    modelo = ModeloGuionado(dice("Hola."))
    correr(armar(CLIENTE, servidores, modelo), "Hola")
    assert {t.name for t in modelo.herramientas} == {t for ts in ROLES["cliente"].values() for t in ts}
    sistema = modelo.recibido[0][0]
    assert isinstance(sistema, SystemMessage) and "cliente15" in sistema.content and "Cliente" in sistema.content


def test_el_token_y_los_ids_internos_no_llegan_al_modelo(servidores):
    modelo = ModeloGuionado(llama("mis_citas"), dice("Tienes una cita."))
    correr(armar(CLIENTE, servidores, modelo), "¿Qué citas tengo?")
    todo = json.dumps([getattr(m, "content", "") for lote in modelo.recibido for m in lote], ensure_ascii=False)
    assert "eyJ" not in todo and "Bearer" not in todo


def test_saludo_sin_herramientas(servidores):
    r = correr(armar(CLIENTE, servidores, ModeloGuionado(dice("¡Hola! ¿En qué te ayudo?"))), "Hola")
    assert r.herramientas_usadas == [] and r.texto.startswith("¡Hola!")


# ---------------------------------------------------------------- permisos
def test_una_tool_que_el_rol_no_tiene_no_se_ejecuta(servidores):
    modelo = ModeloGuionado(llama("diagnosticar", sintomas="fiebre"), dice("No tengo acceso a esa función."))
    r = correr(armar(CLIENTE, servidores, modelo), "Tengo fiebre, ¿qué tengo?")
    assert r.herramientas_usadas == []
    mensaje = next(m for m in r.mensajes if isinstance(m, ToolMessage))
    assert json.loads(mensaje.content)["codigo"] == "NO_ENCONTRADO"
    assert any(e.es_error and e.herramienta == "diagnosticar" for e in r.eventos)


def test_accion_que_modifica_datos_queda_pendiente_de_confirmacion(servidores):
    modelo = ModeloGuionado(
        llama("agendar_cita", servicio="Consulta general", fecha_hora="2026-12-28T10:00", sucursal="Zona 10"))
    r = correr(armar(CLIENTE, servidores, modelo), "Agéndame una cita")
    assert r.pendiente is not None
    assert [a["nombre"] for a in r.pendiente.acciones] == ["agendar_cita"]
    assert r.pendiente.acciones[0]["argumentos"]["sucursal"] == "Zona 10"
    assert r.herramientas_usadas == []                       # nada se ejecutó en el servidor
    assert isinstance(r.mensajes[-1], AIMessage) and r.mensajes[-1].tool_calls
    assert not any(isinstance(m, ToolMessage) for m in r.mensajes)


def test_confirmar_ejecuta_la_accion_y_el_modelo_responde(servidores):
    modelo = ModeloGuionado(
        llama("agendar_cita", servicio="Consulta general", fecha_hora="2026-12-28T10:00", sucursal="Zona 10"),
        dice("Listo, tu cita quedó agendada."))
    a = armar(CLIENTE, servidores, modelo)
    r1 = correr(a, "Agéndame una cita")
    r2 = asyncio.run(a.continuar(r1.mensajes, {r1.pendiente.acciones[0]["id"]}))
    assert r2.pendiente is None and r2.texto == "Listo, tu cita quedó agendada."
    assert r2.herramientas_usadas == ["agendar_cita"]
    resultado = next(m for m in r2.mensajes if isinstance(m, ToolMessage))
    assert json.loads(resultado.content) == {"agendada": True, "cita_id": 101, "cliente_id": 15}


def test_cancelar_no_ejecuta_nada_y_el_modelo_lo_sabe(servidores):
    modelo = ModeloGuionado(
        llama("cancelar_cita", cita_id=101), dice("Entendido, no cancelé la cita."))
    a = armar(CLIENTE, servidores, modelo)
    r1 = correr(a, "Cancela mi cita")
    r2 = asyncio.run(a.continuar(r1.mensajes, set()))
    assert r2.herramientas_usadas == []
    resultado = next(m for m in r2.mensajes if isinstance(m, ToolMessage))
    assert json.loads(resultado.content)["codigo"] == "CANCELADA_POR_EL_USUARIO"
    assert r2.texto == "Entendido, no cancelé la cita."


def test_mensaje_con_una_lectura_y_una_accion_se_pausa_completo(servidores):
    mixto = AIMessage(content="", tool_calls=[
        {"name": "listar_servicios", "args": {}, "id": "m1"},
        {"name": "agendar_cita", "args": {"servicio": "Vacunación", "fecha_hora": "2026-12-29T09:00", "sucursal": "Zona 1"}, "id": "m2"}])
    modelo = ModeloGuionado(mixto, dice("Listo."))
    a = armar(CLIENTE, servidores, modelo)
    r1 = correr(a, "Dime los servicios y agéndame vacunación")
    assert [x["nombre"] for x in r1.pendiente.acciones] == ["agendar_cita"]       # solo se pide confirmar la ✎
    r2 = asyncio.run(a.continuar(r1.mensajes, {"m2"}))
    assert sorted(m.tool_call_id for m in r2.mensajes if isinstance(m, ToolMessage)) == ["m1", "m2"]
    assert r2.herramientas_usadas == ["listar_servicios", "agendar_cita"]


def test_continuar_sin_accion_pendiente_falla(servidores):
    with pytest.raises(ValueError):
        asyncio.run(armar(CLIENTE, servidores, ModeloGuionado()).continuar([HumanMessage(content="hola")], set()))


def test_accion_que_modifica_datos_con_confirmacion_se_ejecuta(servidores):
    visto = []

    async def confirmar(nombre, args):
        visto.append((nombre, args))
        return True

    modelo = ModeloGuionado(
        llama("agendar_cita", servicio="Consulta general", fecha_hora="2026-12-28T10:00", sucursal="Zona 10"),
        dice("Listo, tu cita quedó agendada."))
    r = correr(armar(CLIENTE, servidores, modelo, confirmar=confirmar), "Agéndame una cita")
    assert visto and visto[0][0] == "agendar_cita"
    assert r.herramientas_usadas == ["agendar_cita"]
    mensaje = next(m for m in r.mensajes if isinstance(m, ToolMessage))
    assert json.loads(mensaje.content) == {"agendada": True, "cita_id": 101, "cliente_id": 15}   # el id salió del token


def test_las_tools_de_solo_lectura_no_piden_confirmacion(servidores):
    pedidas = []
    modelo = ModeloGuionado(llama("listar_servicios"), dice("Tenemos tres servicios."))
    r = correr(armar(CLIENTE, servidores, modelo, confirmar=lambda n, a: pedidas.append(n) or True), "¿Qué servicios hay?")
    assert pedidas == [] and r.herramientas_usadas == ["listar_servicios"]


# ---------------------------------------------------------------- errores de herramientas
def test_error_del_servidor_llega_al_modelo_con_su_codigo(servidores):
    modelo = ModeloGuionado(llama("consultar_precio"), dice("Necesito el nombre del producto."))
    r = correr(armar(CLIENTE, servidores, modelo), "¿Cuánto cuesta?")
    mensaje = next(m for m in r.mensajes if isinstance(m, ToolMessage))
    assert "ARGUMENTO_INVALIDO" in mensaje.content
    assert r.herramientas_usadas == []                       # un intento fallido no cuenta como herramienta usada
    assert any(e.es_error for e in r.eventos if e.tipo == "tool")


def test_limite_de_pasos(servidores):
    modelo = ModeloGuionado(*[llama("listar_servicios") for _ in range(20)])
    r = correr(armar(CLIENTE, servidores, modelo, max_pasos=3), "Repite siempre")
    assert "No pude completar" in r.texto
    assert len([e for e in r.eventos if e.tipo == "modelo"]) == 3
    # el historial queda consistente: todas las llamadas tienen su resultado
    llamadas = [c["id"] for m in r.mensajes if isinstance(m, AIMessage) for c in m.tool_calls]
    respuestas = [m.tool_call_id for m in r.mensajes if isinstance(m, ToolMessage)]
    assert sorted(llamadas) == sorted(respuestas)


# ---------------------------------------------------------------- respaldo de modelo
class Limite(Exception):
    pass


def test_si_el_principal_falla_responde_el_respaldo(servidores):
    principal = ModeloGuionado(Limite("429 rate limit"))
    respaldo = ModeloGuionado(dice("Respondo desde el respaldo."))
    r = correr(armar(CLIENTE, servidores, principal, respaldo=respaldo, nombre_modelo="groq", nombre_respaldo="ollama"), "Hola")
    assert r.texto == "Respondo desde el respaldo."
    assert [e.tipo for e in r.eventos] == ["error", "respaldo"]
    assert "groq falló" in r.eventos[0].detalle and "ollama" in r.eventos[1].detalle


def test_si_fallan_los_dos_hay_un_mensaje_claro(servidores):
    r = correr(armar(CLIENTE, servidores, ModeloGuionado(Limite("a")), respaldo=ModeloGuionado(Limite("b"))), "Hola")
    assert "No pude contactar al modelo" in r.texto and r.error
    assert isinstance(r.mensajes[-1], AIMessage)


def test_sin_respaldo_el_error_se_reporta(servidores):
    r = correr(armar(CLIENTE, servidores, ModeloGuionado(Limite("sin internet"))), "Hola")
    assert "No pude contactar" in r.texto


# ---------------------------------------------------------------- varios turnos
def test_el_segundo_turno_ve_los_mensajes_del_primero(servidores):
    modelo = ModeloGuionado(llama("consultar_precio", producto="paracetamol"), dice("Cuesta Q12.50."), dice("Sí, ese mismo."))
    a = armar(CLIENTE, servidores, modelo)
    r1 = correr(a, "¿Cuánto cuesta el paracetamol?")
    r2 = correr(a, "¿Y ese es el de 500 mg?", r1.mensajes)
    visto = modelo.recibido[-1]
    assert any(isinstance(m, ToolMessage) and "12.5" in m.content for m in visto)
    assert [type(m).__name__ for m in visto if isinstance(m, HumanMessage)] == ["HumanMessage", "HumanMessage"]
    assert r2.texto == "Sí, ese mismo."


def test_recortar_no_deja_llamadas_huerfanas():
    historial = []
    for i in range(10):
        historial += [HumanMessage(content=f"p{i}"), AIMessage(content="", tool_calls=[{"name": "x", "args": {}, "id": f"i{i}"}]),
                      ToolMessage(content="ok", tool_call_id=f"i{i}", name="x"), AIMessage(content=f"r{i}")]
    for maximo in range(3, 30):
        corte = recortar(historial, maximo)
        assert corte == [] or isinstance(corte[0], HumanMessage), maximo


# ---------------------------------------------------------------- sin herramientas y prompt
def test_sin_herramientas_el_agente_conversa_igual():
    modelo = ModeloGuionado(dice("Hola, por ahora solo puedo conversar."))
    a = Agente(modelo, [], "sistema")
    assert modelo.herramientas == "sin bind_tools"           # no se llama bind_tools con una lista vacía
    assert correr(a, "Hola").texto.startswith("Hola")


def test_el_prompt_incluye_rol_sucursal_y_fecha():
    s = construir_sistema(FARMA, hoy=date(2026, 12, 22))
    assert "farm.zona10" in s and "Farmacéutico (sucursal 2)" in s and "2026-12-22" in s
    assert "diagnosticar, recomendar_medicamento, revisar_existencias" in s


# ---------------------------------------------------------------- construcción desde variables de entorno
def test_crear_agente_usa_principal_y_respaldo(servidores, monkeypatch):
    monkeypatch.setenv("LLM_PROVEEDOR", "groq"); monkeypatch.setenv("LLM_MODELO", "m1")
    monkeypatch.setenv("LLM_RESPALDO_PROVEEDOR", "ollama"); monkeypatch.setenv("LLM_RESPALDO_MODELO", "m2")
    creados = []
    monkeypatch.setattr(ag, "_crear", lambda p, m: (creados.append((p, m)) or ModeloGuionado(dice("ok")), f"{p or 'groq'} / {m or 'm1'}"))
    agente, caidas = ag.crear_agente(CLIENTE, TokenDeSesion(CLIENTE), servidores, ROLES)
    assert creados == [("ollama", "m2"), (None, None)] and caidas == {}
    assert agente.nombre_modelo == "groq / m1" and agente.nombre_respaldo == "ollama / m2"


def test_si_el_principal_no_se_puede_crear_el_respaldo_lo_reemplaza(servidores, monkeypatch):
    monkeypatch.setenv("LLM_RESPALDO_PROVEEDOR", "ollama"); monkeypatch.setenv("LLM_RESPALDO_MODELO", "m2")

    def crear(p, m):
        if p is None:
            raise RuntimeError("Falta GROQ_API_KEY")
        return ModeloGuionado(dice("ok")), f"{p} / {m}"
    monkeypatch.setattr(ag, "_crear", crear)
    agente, _ = ag.crear_agente(CLIENTE, TokenDeSesion(CLIENTE), servidores, ROLES)
    assert agente.nombre_modelo == "ollama / m2"


def test_sin_ningun_modelo_el_error_se_propaga(servidores, monkeypatch):
    monkeypatch.delenv("LLM_RESPALDO_PROVEEDOR", raising=False)
    monkeypatch.setattr(ag, "_crear", lambda p, m: (_ for _ in ()).throw(RuntimeError("Falta GROQ_API_KEY")))
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        ag.crear_agente(CLIENTE, TokenDeSesion(CLIENTE), servidores, ROLES)


# ---------------------------------------------------------------- tolerancia a fallos (#44)
class ModeloLento:
    def bind_tools(self, herramientas):
        return self

    async def ainvoke(self, mensajes):
        await asyncio.sleep(2)
        return dice("tarde")


def test_un_modelo_que_no_responde_a_tiempo_pasa_al_respaldo(servidores):
    r = correr(armar(CLIENTE, servidores, ModeloLento(), respaldo=ModeloGuionado(dice("Respuesta a tiempo.")),
                     nombre_modelo="lento", timeout_s=0.1), "Hola")
    assert r.texto == "Respuesta a tiempo."
    assert [e.tipo for e in r.eventos] == ["error", "respaldo"] and "TimeoutError" in r.eventos[0].detalle


def test_los_eventos_de_tool_incluyen_el_resultado(servidores):
    modelo = ModeloGuionado(llama("consultar_precio", producto="paracetamol"), dice("Q12.50"))
    r = correr(armar(CLIENTE, servidores, modelo), "precio")
    ev = next(e for e in r.eventos if e.tipo == "tool")
    assert "12.5" in ev.resultado and ev.tarjeta == "soporte" and ev.herramienta == "consultar_precio"


def test_el_prompt_avisa_de_las_tarjetas_caidas():
    s = construir_sistema(CLIENTE, hoy=date(2026, 12, 22), caidas=["Medicina", "Citas"])
    assert "Medicina, Citas" in s and "no responden" in s
    assert "no responden" not in construir_sistema(CLIENTE, hoy=date(2026, 12, 22))
