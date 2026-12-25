"""Prueba de la pantalla de inicio de sesión con el motor de pruebas de Streamlit."""
import json
from pathlib import Path

import pytest
import streamlit as st
from streamlit.proto.TextInput_pb2 import TextInput
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app" / "main.py")


@pytest.fixture(autouse=True)
def entorno(monkeypatch, servers_yaml_local):
    st.cache_resource.clear()          # la configuración se guarda en caché dentro del proceso
    monkeypatch.setenv("SERVERS_YAML", servers_yaml_local)
    monkeypatch.setenv("AUTH_MODO", "demo")
    monkeypatch.setenv("AUTH_DEMO_CLAVE", "demo-clave-123")
    monkeypatch.setenv("JWT_SECRETO", "s" * 40)
    monkeypatch.setenv("LLM_PROVEEDOR", "groq")
    monkeypatch.setenv("LLM_MODELO", "modelo-de-prueba")


def abrir():
    return AppTest.from_file(APP, default_timeout=30).run()


def entrar(at, usuario, clave):
    at.text_input(key="usuario").set_value(usuario)
    at.text_input(key="clave").set_value(clave)
    at.button[0].click()
    return at.run()


def textos_lateral(at):
    return " ".join(m.value for m in at.sidebar.markdown)


def test_muestra_el_formulario_de_acceso():
    at = abrir()
    assert not at.exception
    assert at.title[0].value == "Robotín"
    assert at.text_input(key="clave").proto.type == TextInput.PASSWORD


def test_credenciales_incorrectas():
    at = entrar(abrir(), "gerente", "mala")
    assert not at.exception
    assert any("incorrectos" in e.value for e in at.error)
    assert "sesion" not in at.session_state


def test_el_gerente_ve_sus_cinco_tarjetas():
    at = entrar(abrir(), "gerente", "demo-clave-123")
    assert not at.exception
    lateral = textos_lateral(at)
    assert "Gerente" in lateral and "groq / modelo-de-prueba" in lateral
    for nombre in ("Medicina", "Soporte al cliente", "Marketing", "Base de datos", "Citas"):
        assert nombre in lateral


def test_el_cliente_no_ve_medicina():
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    lateral = textos_lateral(at)
    assert "Cliente" in lateral
    assert "Medicina" not in lateral and "Citas" in lateral


def test_cerrar_sesion_vuelve_al_login():
    at = entrar(abrir(), "gerente", "demo-clave-123")
    next(b for b in at.sidebar.button if b.label == "Cerrar sesión").click()
    at.run()
    assert "sesion" not in at.session_state
    assert at.text_input(key="usuario") is not None


def test_el_token_nunca_se_muestra():
    at = entrar(abrir(), "gerente", "demo-clave-123")
    pantalla = " ".join(m.value for m in at.markdown) + " " + textos_lateral(at)
    assert "eyJ" not in pantalla                   # los JWT empiezan por eyJ


def test_bloqueo_tras_cinco_intentos_fallidos():
    at = abrir()
    for _ in range(5):
        at = entrar(at, "gerente", "mala")
    assert any("Demasiados intentos" in w.value for w in at.warning)


def test_las_tarjetas_aparecen_en_linea(servers_yaml_local):
    at = entrar(abrir(), "gerente", "demo-clave-123")
    lateral = textos_lateral(at)
    assert lateral.count("🟢") == 5 and "🔴" not in lateral
    assert "Marketing** · 8 tools" in lateral


def test_una_tarjeta_caida_se_ve_como_caida(monkeypatch, tmp_path):
    import yaml
    contenido = yaml.safe_load(open(Path(APP).parent.parent / "config" / "servers.local.yaml", encoding="utf-8"))
    contenido["servidores"]["medicina"]["url"] = "http://127.0.0.1:9/mcp"      # puerto sin servicio
    ruta = tmp_path / "servers.yaml"
    ruta.write_text(yaml.safe_dump(contenido, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("SERVERS_YAML", str(ruta))
    at = entrar(abrir(), "gerente", "demo-clave-123")
    lateral = textos_lateral(at)
    assert "🔴 **Medicina** · caída" in lateral
    assert "no está en línea" in " ".join(c.value for c in at.sidebar.caption)


def test_actualizar_estado_vuelve_a_consultar(servers_yaml_local):
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    antes = len(at.session_state["trazas"])
    boton = next(b for b in at.sidebar.button if b.label == "Actualizar estado")
    boton.click()
    at.run()
    assert len(at.session_state["trazas"]) > antes


def test_chat_con_el_agente_usa_la_herramienta_y_la_muestra(monkeypatch):
    from app import agente as ag
    from tests.test_agente import ModeloGuionado, dice, llama

    modelo = ModeloGuionado(llama("consultar_precio", producto="paracetamol"), dice("El paracetamol cuesta Q12.50."))
    monkeypatch.setattr(ag, "_crear", lambda p, m: (modelo, "prueba / modelo"))
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("¿Cuánto cuesta el paracetamol?").run()
    assert not at.exception
    textos = [m.value for m in at.chat_message[1].markdown] if len(at.chat_message) > 1 else []
    assert any("Q12.50" in t for t in textos)
    assert any("consultar_precio" in c.value for c in at.chat_message[1].caption)
    tipos = [t["tipo"] for t in at.session_state["trazas"]]
    assert "tool" in tipos and "modelo" in tipos


def test_el_chat_avisa_si_no_hay_modelo_configurado(monkeypatch):
    from app import agente as ag
    monkeypatch.setattr(ag, "_crear", lambda p, m: (_ for _ in ()).throw(RuntimeError("Falta GROQ_API_KEY")))
    monkeypatch.delenv("LLM_RESPALDO_PROVEEDOR", raising=False)
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("Hola").run()
    assert not at.exception
    assert any("No pude iniciar el asistente" in m.value for m in at.chat_message[1].markdown)
    assert any(t["tipo"] == "error" for t in at.session_state["trazas"])


# ---------------------------------------------------------------- confirmación de acciones (#43)
def _modelo_de_cita():
    from tests.test_agente import ModeloGuionado, dice, llama
    return ModeloGuionado(
        llama("agendar_cita", servicio="Consulta general", fecha_hora="2026-12-28T10:00", sucursal="Zona 10"),
        dice("Listo, tu cita quedó agendada."))


def _pedir_cita(monkeypatch):
    from app import agente as ag
    modelo = _modelo_de_cita()
    monkeypatch.setattr(ag, "_crear", lambda p, m: (modelo, "prueba / modelo"))
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("Agéndame una cita de consulta general").run()
    return at


def test_la_accion_espera_la_confirmacion_y_bloquea_el_chat(monkeypatch):
    at = _pedir_cita(monkeypatch)
    assert not at.exception
    assert at.session_state["pendiente"] is not None
    assert at.chat_input[0].disabled
    assert any("necesita tu confirmación" in m.value for m in at.markdown)
    assert at.button(key="confirmar") is not None and at.button(key="cancelar") is not None
    assert not any(t["tipo"] == "tool" for t in at.session_state["trazas"])      # aún no se ejecutó nada


def test_confirmar_ejecuta_la_accion(monkeypatch):
    at = _pedir_cita(monkeypatch)
    at.button(key="confirmar").click()
    at.run()
    assert not at.exception
    assert at.session_state["pendiente"] is None and not at.chat_input[0].disabled
    assert at.session_state["mensajes"][-1]["content"] == "Listo, tu cita quedó agendada."
    assert at.session_state["mensajes"][-1]["herramientas"] == ["agendar_cita"]
    tipos = [(t["tipo"], t["estado"]) for t in at.session_state["trazas"]]
    assert ("confirmación", "ok") in tipos and ("tool", "ok") in tipos


def test_cancelar_no_ejecuta_la_accion(monkeypatch):
    from app import agente as ag
    from tests.test_agente import ModeloGuionado, dice, llama
    modelo = ModeloGuionado(llama("cancelar_cita", cita_id=101), dice("Entendido, la cita sigue vigente."))
    monkeypatch.setattr(ag, "_crear", lambda p, m: (modelo, "prueba / modelo"))
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("Cancela mi cita").run()
    at.button(key="cancelar").click()
    at.run()
    assert at.session_state["pendiente"] is None
    assert at.session_state["mensajes"][-1]["content"] == "Entendido, la cita sigue vigente."
    assert at.session_state["mensajes"][-1]["herramientas"] == []
    assert not any(t["tipo"] == "tool" and t["estado"] == "ok" for t in at.session_state["trazas"])
    assert any(t["tipo"] == "confirmación" and t["estado"] == "error" and "Cancelada" in t["detalle"] for t in at.session_state["trazas"])


# ---------------------------------------------------------------- trazas y bitácora
def test_el_panel_de_trazas_registra_tarjeta_tool_argumentos_resultado_y_tiempo(monkeypatch):
    from app import agente as ag
    from tests.test_agente import ModeloGuionado, dice, llama
    modelo = ModeloGuionado(llama("consultar_precio", producto="paracetamol"), dice("Cuesta Q12.50."))
    monkeypatch.setattr(ag, "_crear", lambda p, m: (modelo, "prueba / modelo"))
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("¿Cuánto cuesta el paracetamol?").run()
    fila = next(t for t in at.session_state["trazas"] if t["tipo"] == "tool")
    assert fila["tarjeta"] == "soporte" and fila["herramienta"] == "consultar_precio"
    assert "paracetamol" in fila["argumentos"] and "12.5" in fila["detalle"]
    assert fila["ms"] is not None and fila["estado"] == "ok"


def test_la_bitacora_guarda_mensaje_rol_tool_y_error(monkeypatch):
    from app import agente as ag
    from app import bitacora
    from tests.test_agente import ModeloGuionado, dice, llama
    modelo = ModeloGuionado(llama("consultar_precio"), dice("Necesito el producto."))      # sin argumentos => error del servidor
    monkeypatch.setattr(ag, "_crear", lambda p, m: (modelo, "prueba / modelo"))
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("¿Cuánto cuesta?").run()
    entradas = bitacora.leer()
    assert any(e["tipo"] == "sesión" and e["usuario"] == "cliente15" for e in entradas)
    assert any(e["tipo"] == "mensaje" and e["detalle"] == "¿Cuánto cuesta?" and e["rol"] == "cliente" for e in entradas)
    assert any(e["tipo"] == "tool" and e["tool"] == "consultar_precio" and e["error"] for e in entradas)


def test_los_intentos_fallidos_quedan_en_la_bitacora():
    from app import bitacora
    entrar(abrir(), "gerente", "mala")
    assert any(e["tipo"] == "sesión" and e["error"] and e["usuario"] == "gerente" for e in bitacora.leer())
    assert "mala" not in json.dumps(bitacora.leer())                           # nunca la contraseña


def _usuarios_en_bitacora(at):
    tabla = next(d.value for d in at.dataframe if "fecha" in d.value.columns)
    return set(tabla["usuario"].dropna())


def test_cada_usuario_ve_solo_su_bitacora_y_el_gerente_ve_todo():
    from app import bitacora
    bitacora.registrar("mensaje", "de otra persona", usuario="farm.zona1", rol="farmaceutico")
    cliente = entrar(abrir(), "cliente15", "demo-clave-123")
    assert _usuarios_en_bitacora(cliente) == {"cliente15"}
    gerente = entrar(abrir(), "gerente", "demo-clave-123")
    assert {"farm.zona1", "gerente"} <= _usuarios_en_bitacora(gerente)


# ---------------------------------------------------------------- tolerancia a fallos (#44)
def test_aviso_cuando_una_tarjeta_esta_caida(monkeypatch, tmp_path):
    import yaml
    contenido = yaml.safe_load(open(Path(APP).parent.parent / "config" / "servers.local.yaml", encoding="utf-8"))
    contenido["servidores"]["medicina"]["url"] = "http://127.0.0.1:9/mcp"
    ruta = tmp_path / "servers.yaml"
    ruta.write_text(yaml.safe_dump(contenido, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("SERVERS_YAML", str(ruta))
    at = entrar(abrir(), "gerente", "demo-clave-123")
    assert any("Sin conexión con: Medicina" in w.value for w in at.warning)
    assert not at.exception


def test_si_fallan_los_dos_modelos_la_app_sigue_en_pie(monkeypatch):
    from app import agente as ag
    from tests.test_agente import Limite, ModeloGuionado
    monkeypatch.setattr(ag, "_crear", lambda p, m: (ModeloGuionado(Limite("429")), "groq / x"))
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("Hola").run()
    assert not at.exception
    assert "No pude contactar al modelo" in at.session_state["mensajes"][-1]["content"]
    assert any(t["tipo"] == "error" for t in at.session_state["trazas"])
    at.chat_input[0].set_value("¿Sigues ahí?").run()                           # y se puede seguir escribiendo
    assert not at.exception and len(at.session_state["mensajes"]) == 4


# ---------------------------------------------------------------- recursos y prompts (#42)
def _con_modelo(monkeypatch, *guion):
    from app import agente as ag
    from tests.test_agente import ModeloGuionado
    modelo = ModeloGuionado(*guion)
    monkeypatch.setattr(ag, "_crear", lambda p, m: (modelo, "prueba / modelo"))
    return modelo


def _etiquetas(at):
    return [x.label for x in at.expander]


def test_cada_rol_ve_solo_los_recursos_y_prompts_que_le_corresponden():
    cliente = entrar(abrir(), "cliente15", "demo-clave-123")
    etiquetas = _etiquetas(cliente)
    assert "Citas · 2" in etiquetas and "Soporte al cliente · 3" in etiquetas       # recursos y prompts de cliente
    assert not any(e.startswith(("Marketing", "Medicina")) for e in etiquetas)
    gerente = entrar(abrir(), "gerente", "demo-clave-123")
    assert "Marketing · 5" in _etiquetas(gerente) and "Medicina · 3" in _etiquetas(gerente)


def test_abrir_un_recurso_muestra_su_contenido_y_queda_en_las_trazas():
    at = entrar(abrir(), "farm.zona1", "demo-clave-123")
    at.button(key="abrir_medicina_medicina://enfermedades").click()
    at.run()
    assert not at.exception
    assert "dengue" in at.session_state["recurso_abierto"]["contenido"]
    assert any("dengue" in t.value for t in at.text)
    assert any(t["tipo"] == "recurso" and "medicina://enfermedades" in t["detalle"] for t in at.session_state["trazas"])


def test_una_plantilla_pide_sus_parametros_antes_de_abrirse():
    at = entrar(abrir(), "gerente", "demo-clave-123")
    clave = "citas_citas://agenda/{sucursal}/{fecha}"
    at.text_input(key=f"par_{clave}_sucursal").set_value("Zona 10")
    at.button(key=f"abrir_{clave}").click()
    at.run()
    assert any("Completa: fecha" in w.value for w in at.warning)
    assert at.session_state["recurso_abierto"] is None
    at.text_input(key=f"par_{clave}_fecha").set_value("2026-12-28")
    at.button(key=f"abrir_{clave}").click()
    at.run()
    assert not at.exception
    contenido = at.session_state["recurso_abierto"]["contenido"]
    assert "Zona 10" in contenido and "2026-12-28" in contenido


def test_adjuntar_un_recurso_lo_envia_con_el_siguiente_mensaje(monkeypatch):
    from tests.test_agente import dice
    modelo = _con_modelo(monkeypatch, dice("Esas son las enfermedades que conozco."))
    at = entrar(abrir(), "farm.zona1", "demo-clave-123")
    at.button(key="abrir_medicina_medicina://enfermedades").click()
    at.run()
    at.button(key="adjuntar").click()
    at.run()
    assert [a["uri"] for a in at.session_state["adjuntos"]] == ["medicina://enfermedades"]
    assert any("Se enviará con tu próximo mensaje" in c.value for c in at.caption)
    at.chat_input[0].set_value("¿Qué enfermedades conoces?").run()
    assert not at.exception
    enviado = modelo.recibido[0][-1].content                    # lo que recibió el modelo
    assert '<recurso uri="medicina://enfermedades" tarjeta="Medicina">' in enviado and "dengue" in enviado
    assert enviado.endswith("Pregunta del usuario: ¿Qué enfermedades conoces?")
    mensaje = at.session_state["mensajes"][0]
    assert mensaje["content"] == "¿Qué enfermedades conoces?" and mensaje["adjuntos"] == ["medicina://enfermedades"]
    assert at.session_state["adjuntos"] == []                   # se consumieron


def test_quitar_un_adjunto():
    at = entrar(abrir(), "farm.zona1", "demo-clave-123")
    at.button(key="abrir_medicina_medicina://enfermedades").click()
    at.run()
    at.button(key="adjuntar").click()
    at.run()
    at.button(key="quitar_0").click()
    at.run()
    assert at.session_state["adjuntos"] == []


def test_un_recurso_no_se_adjunta_dos_veces():
    at = entrar(abrir(), "farm.zona1", "demo-clave-123")
    at.button(key="abrir_medicina_medicina://enfermedades").click()
    at.run()
    for _ in range(2):
        at.button(key="adjuntar").click()
        at.run()
    assert len(at.session_state["adjuntos"]) == 1


def test_un_prompt_pide_sus_argumentos_se_edita_y_se_envia_al_chat(monkeypatch):
    from tests.test_agente import dice
    modelo = _con_modelo(monkeypatch, dice("Hubo 120 ventas (dato simulado)."))
    at = entrar(abrir(), "gerente", "demo-clave-123")
    clave = "base_datos__pregunta_a_sql"
    at.button(key=f"gen_{clave}").click()
    at.run()
    assert any("Completa: pregunta" in w.value for w in at.warning)                       # el argumento es obligatorio
    at.text_input(key=f"arg_{clave}_pregunta").set_value("¿cuántas ventas hubo?")
    at.button(key=f"gen_{clave}").click()
    at.run()
    assert "¿cuántas ventas hubo?" in at.text_area(key=f"txt_{clave}").value
    at.text_area(key=f"txt_{clave}").set_value("¿cuántas ventas hubo en noviembre?")        # el usuario lo edita
    at.button(key=f"env_{clave}").click()
    at.run()
    assert not at.exception
    assert "en noviembre" in modelo.recibido[0][-1].content
    usuario, asistente = at.session_state["mensajes"][-2:]
    assert usuario["prompt"] == "pregunta_a_sql" and asistente["content"] == "Hubo 120 ventas (dato simulado)."
    assert any("pregunta_a_sql" in s.value and "enviado" in s.value for s in at.success)


def test_el_prompt_no_se_envia_mientras_hay_una_accion_pendiente(monkeypatch):
    from tests.test_agente import dice, llama
    _con_modelo(monkeypatch, llama("agendar_cita", servicio="Consulta general", fecha_hora="2026-12-28T10:00", sucursal="Zona 10"),
                dice("Listo."))
    at = entrar(abrir(), "cliente15", "demo-clave-123")
    at.chat_input[0].set_value("Agéndame una cita").run()
    assert at.session_state["pendiente"] is not None
    at.button(key="gen_citas__agendar_guiado").click()
    at.run()
    assert at.button(key="env_citas__agendar_guiado").disabled
