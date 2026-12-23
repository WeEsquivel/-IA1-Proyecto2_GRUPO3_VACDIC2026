"""Prueba de la pantalla de inicio de sesión con el motor de pruebas de Streamlit."""
from pathlib import Path

import pytest
from streamlit.proto.TextInput_pb2 import TextInput
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app" / "main.py")


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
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
    at.sidebar.button[0].click()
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
