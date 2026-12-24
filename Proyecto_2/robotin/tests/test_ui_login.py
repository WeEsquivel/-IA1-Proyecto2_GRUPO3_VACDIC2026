"""Prueba de la pantalla de inicio de sesión con el motor de pruebas de Streamlit."""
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
