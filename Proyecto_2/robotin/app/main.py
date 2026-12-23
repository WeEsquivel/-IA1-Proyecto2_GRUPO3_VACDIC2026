"""Robotín · inicio de sesión por rol y pantalla principal.

Ejecutar desde Proyecto_2/robotin:   streamlit run app/main.py
"""
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # para importar `app.*`

import streamlit as st
from dotenv import load_dotenv

from app.auth import ErrorAutenticacion, autenticar
from app.chat import responder
from app.config import ETIQUETAS_ROL, ErrorConfiguracion, cargar_roles, cargar_servidores
from app.mcp_cliente import consultar_tarjetas
from app.tokens import ErrorToken, TokenDeSesion

load_dotenv()

MAX_FALLOS = 5
BLOQUEO_S = 30
PROPOSITO = (
    "Asistente de la farmacia: consulta medicamentos y existencias, orienta con síntomas, "
    "agenda citas y apoya la gestión del negocio, según tu rol."
)

st.set_page_config(page_title="Robotín", page_icon="💊", layout="wide")


# ----------------------------------------------------------------- utilidades
def registrar(tipo: str, detalle: str, ms: float | None = None) -> None:
    st.session_state.trazas.append(
        {"hora": datetime.now().strftime("%H:%M:%S"), "tipo": tipo, "detalle": detalle,
         "ms": None if ms is None else round(ms)}
    )


@st.cache_resource(show_spinner=False)
def configuracion():
    servidores = cargar_servidores()
    return servidores, cargar_roles(servidores=servidores)


@st.cache_resource(show_spinner=False)
def modelo_de_lenguaje():
    from app.llm import crear_modelo
    return crear_modelo()


def modelo_en_uso() -> str:
    proveedor, modelo = os.getenv("LLM_PROVEEDOR", "—"), os.getenv("LLM_MODELO", "—")
    return f"{proveedor} / {modelo}"


def cerrar_sesion() -> None:
    for clave in ("sesion", "token", "mensajes", "trazas", "estado_tarjetas"):
        st.session_state.pop(clave, None)


# ----------------------------------------------------------------- inicio de sesión
def pantalla_login() -> None:
    st.title("Robotín")
    st.caption(PROPOSITO)
    ahora = time.time()
    bloqueado_hasta = st.session_state.get("bloqueado_hasta", 0)
    if ahora < bloqueado_hasta:
        st.warning(f"Demasiados intentos fallidos. Espera {int(bloqueado_hasta - ahora) + 1} s e inténtalo de nuevo.")
        return

    with st.form("login"):
        usuario = st.text_input("Usuario", key="usuario")
        clave = st.text_input("Contraseña", type="password", key="clave")
        enviado = st.form_submit_button("Ingresar")
    if not enviado:
        return

    try:
        sesion = autenticar(usuario, clave)
    except ErrorAutenticacion as e:
        st.error(str(e))
        return
    if sesion is None:
        st.session_state.fallos = st.session_state.get("fallos", 0) + 1
        if st.session_state.fallos >= MAX_FALLOS:
            st.session_state.fallos = 0
            st.session_state.bloqueado_hasta = time.time() + BLOQUEO_S
            st.warning(f"Demasiados intentos fallidos. Espera {BLOQUEO_S} s e inténtalo de nuevo.")
        else:
            st.error("Usuario o contraseña incorrectos.")
        return

    try:
        token = TokenDeSesion(sesion)
        token.obtener()           # falla aquí, y no más tarde, si JWT_SECRETO es inválido
    except ErrorToken as e:
        st.error(str(e))
        return

    st.session_state.update(sesion=sesion, token=token, mensajes=[], trazas=[], estado_tarjetas=None, fallos=0)
    registrar("sesión", f"Ingreso de {sesion.usuario} (rol {sesion.rol}); token firmado, vigencia {os.getenv('JWT_EXPIRA_MINUTOS') or 5} min")
    st.rerun()


# ----------------------------------------------------------------- pantalla principal
def actualizar_estado(sesion, servidores, roles) -> None:
    with st.spinner("Conectando con las tarjetas..."):
        estados = consultar_tarjetas(st.session_state.token, sesion.rol, servidores, roles)
    st.session_state.estado_tarjetas = estados
    for e in estados:
        registrar("conexión", f"{e.nombre}: {e.mensaje}", e.ms)


def pedir_actualizacion() -> None:
    st.session_state.estado_tarjetas = None


def panel_lateral(sesion) -> None:
    with st.sidebar:
        st.header("Robotín")
        st.caption(PROPOSITO)
        st.markdown(f"**Usuario:** {sesion.usuario}  \n**Rol:** {ETIQUETAS_ROL[sesion.rol]}")
        if sesion.sucursal_id:
            st.caption(f"Sucursal {sesion.sucursal_id}")
        st.markdown(f"**Modelo:** {modelo_en_uso()}")
        st.divider()
        st.subheader("Tarjetas disponibles")
        for e in st.session_state.estado_tarjetas:
            if e.en_linea:
                st.markdown(f"🟢 **{e.nombre}** · {len(e.tools)} tools")
                if e.faltantes:
                    st.caption(f"Falta en el servidor: {', '.join(e.faltantes)}")
                if e.ignoradas:
                    st.caption(f"Ignoradas por roles.yaml: {', '.join(e.ignoradas)}")
            else:
                st.markdown(f"🔴 **{e.nombre}** · caída")
                st.caption(e.mensaje)
        st.button("Actualizar estado", on_click=pedir_actualizacion)
        st.divider()
        st.button("Cerrar sesión", on_click=cerrar_sesion)


def pestaña_chat() -> None:
    for m in st.session_state.mensajes:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
    pregunta = st.chat_input("Escribe tu mensaje")
    if not pregunta:
        return
    st.session_state.mensajes.append({"role": "user", "content": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)
    with st.chat_message("assistant"):
        with st.spinner("Pensando..."):
            try:
                texto, ms = responder(modelo_de_lenguaje(), st.session_state.mensajes)
                registrar("modelo", f"Respuesta de {modelo_en_uso()}", ms)
            except Exception as e:      # límite de uso, sin conexión, clave ausente...
                texto = "No pude contactar al modelo de lenguaje. Revisa tu conexión y la configuración e inténtalo de nuevo."
                registrar("error", f"{type(e).__name__}: {str(e)[:150]}")
        st.markdown(texto)
    st.session_state.mensajes.append({"role": "assistant", "content": texto})


def pestaña_trazas() -> None:
    if not st.session_state.trazas:
        st.info("Aún no hay eventos en esta sesión.")
        return
    st.dataframe(st.session_state.trazas, width="stretch", hide_index=True)


def pestaña_tarjetas() -> None:
    for e in st.session_state.estado_tarjetas:
        with st.expander(f"{'🟢' if e.en_linea else '🔴'} {e.nombre}", expanded=False):
            if not e.en_linea:
                st.write(e.mensaje)
                continue
            st.caption(f"Respondió en {e.ms} ms")
            st.markdown("**Tools:** " + (", ".join(f"`{t}`" for t in e.tools) or "—"))
            st.markdown("**Resources:** " + (", ".join(f"`{r}`" for r in e.recursos) or "—"))
            st.markdown("**Prompts:** " + (", ".join(f"`{p}`" for p in e.prompts) or "—"))


def pantalla_principal(sesion) -> None:
    try:
        servidores, roles = configuracion()
    except ErrorConfiguracion as e:
        st.error(f"Error de configuración: {e}")
        st.stop()
    if st.session_state.get("estado_tarjetas") is None:
        actualizar_estado(sesion, servidores, roles)
    panel_lateral(sesion)
    st.title("Robotín")
    st.caption(f"Sesión de {sesion.usuario} · {ETIQUETAS_ROL[sesion.rol]}")
    chat, tarjetas, trazas = st.tabs(["Chat", "Tarjetas", "Trazas"])
    with chat:
        pestaña_chat()
    with tarjetas:
        pestaña_tarjetas()
    with trazas:
        pestaña_trazas()


if "sesion" in st.session_state:
    pantalla_principal(st.session_state.sesion)
else:
    pantalla_login()
