"""Robotín · inicio de sesión por rol, chat con el agente, trazas, bitácora y confirmación de acciones.

Ejecutar desde Proyecto_2/robotin:   streamlit run app/main.py
"""
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # para importar `app.*`

import streamlit as st
from dotenv import load_dotenv

from app import bitacora
from app.agente import crear_agente
from app.auth import ErrorAutenticacion, autenticar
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
COLUMNAS_TRAZAS = ["hora", "tipo", "tarjeta", "herramienta", "argumentos", "detalle", "ms", "estado"]

st.set_page_config(page_title="Robotín", page_icon="💊", layout="wide")


# ----------------------------------------------------------------- trazas y bitácora
def log(tipo: str, detalle: str = "", **kw) -> None:
    """Escribe en la bitácora con el usuario de la sesión (si ya hay una)."""
    s = st.session_state.get("sesion")
    kw.setdefault("usuario", s.usuario if s else None)
    kw.setdefault("rol", s.rol if s else None)
    bitacora.registrar(tipo, detalle, **kw)


def registrar(tipo: str, detalle: str, ms: float | None = None, *, tarjeta=None, herramienta=None,
              argumentos=None, error: bool = False) -> None:
    """Una fila del panel de trazas y una entrada de la bitácora."""
    st.session_state.trazas.append({
        "hora": datetime.now().strftime("%H:%M:%S"), "tipo": tipo, "tarjeta": tarjeta, "herramienta": herramienta,
        "argumentos": json.dumps(argumentos, ensure_ascii=False) if argumentos else "", "detalle": detalle,
        "ms": None if ms is None else round(ms), "estado": "error" if error else "ok"})
    log(tipo, detalle, tool=herramienta, tarjeta=tarjeta, error=error, ms=ms)


def registrar_evento(e) -> None:
    """Evento del agente (modelo, respaldo, tool o error)."""
    registrar(e.tipo, e.resultado if e.tipo == "tool" and e.resultado else e.detalle, e.ms,
              tarjeta=e.tarjeta, herramienta=e.herramienta, argumentos=e.argumentos, error=e.es_error)


@st.cache_resource(show_spinner=False)
def configuracion():
    servidores = cargar_servidores()
    return servidores, cargar_roles(servidores=servidores)


def modelo_en_uso() -> str:
    texto = f"{os.getenv('LLM_PROVEEDOR', '—')} / {os.getenv('LLM_MODELO', '—')}"
    if os.getenv("LLM_RESPALDO_PROVEEDOR") and os.getenv("LLM_RESPALDO_MODELO"):
        texto += f" (respaldo: {os.getenv('LLM_RESPALDO_PROVEEDOR')} / {os.getenv('LLM_RESPALDO_MODELO')})"
    return texto


def ejecutar(corrutina):
    """Corre una corrutina siempre en el mismo bucle de eventos de la sesión.

    El agente vive en la sesión y su cliente del modelo queda atado al bucle donde se usó por primera vez.
    """
    if "runner" not in st.session_state:
        st.session_state.runner = asyncio.Runner()
    return st.session_state.runner.run(corrutina)


def cerrar_sesion() -> None:
    if "runner" in st.session_state:
        st.session_state.pop("runner").close()
    log("sesión", "Cierre de sesión")
    for clave in ("sesion", "token", "mensajes", "historial", "agente", "trazas", "estado_tarjetas", "pendiente", "decision"):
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
        log("sesión", f"No se pudo consultar las cuentas: {e}", error=True, usuario=(usuario or "").strip()[:64] or None)
        return
    if sesion is None:
        log("sesión", "Intento de ingreso fallido", error=True, usuario=(usuario or "").strip()[:64] or None)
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
        log("sesión", f"No se pudo firmar el token: {e}", error=True, usuario=sesion.usuario, rol=sesion.rol)
        return

    st.session_state.update(sesion=sesion, token=token, mensajes=[], historial=[], agente=None, trazas=[],
                            estado_tarjetas=None, pendiente=None, decision=None, fallos=0)
    registrar("sesión", f"Ingreso de {sesion.usuario} (rol {sesion.rol}); token firmado, vigencia {os.getenv('JWT_EXPIRA_MINUTOS') or 5} min")
    st.rerun()


# ----------------------------------------------------------------- estado de las tarjetas
def actualizar_estado(sesion, servidores, roles) -> None:
    try:
        with st.spinner("Conectando con las tarjetas..."):
            estados = consultar_tarjetas(st.session_state.token, sesion.rol, servidores, roles)
    except Exception as e:                    # no debería ocurrir: cada tarjeta se consulta por separado
        estados = []
        registrar("error", f"No se pudo consultar las tarjetas: {type(e).__name__}: {str(e)[:150]}", error=True)
    st.session_state.estado_tarjetas = estados
    for e in estados:
        registrar("conexión", f"{e.nombre}: {e.mensaje}", e.ms, tarjeta=e.clave, error=not e.en_linea)


def pedir_actualizacion() -> None:
    st.session_state.estado_tarjetas = None
    st.session_state.agente = None          # se vuelve a armar con las tarjetas que estén en línea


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


# ----------------------------------------------------------------- chat con el agente
def obtener_agente(sesion, servidores, roles):
    if st.session_state.get("agente") is None:
        agente, caidas = crear_agente(sesion, st.session_state.token, servidores, roles, al_evento=registrar_evento)
        st.session_state.agente = agente
        for tarjeta, motivo in caidas.items():
            registrar("error", f"Sin herramientas de {tarjeta}: {motivo}", tarjeta=tarjeta, error=True)
    return st.session_state.agente


def mostrar_mensaje(m: dict) -> None:
    st.markdown(m["content"])
    if m.get("herramientas"):
        st.caption("🔧 Herramientas usadas: " + " → ".join(m["herramientas"]))


def aplicar_resultado(resultado) -> bool:
    """Guarda el resultado del agente. Devuelve True si quedó una acción esperando confirmación."""
    st.session_state.historial = resultado.mensajes
    if resultado.pendiente is not None:
        st.session_state.pendiente = resultado.pendiente
        for a in resultado.pendiente.acciones:
            registrar("confirmación", f"Pendiente de confirmar: {a['nombre']}", tarjeta=a["tarjeta"],
                      herramienta=a["nombre"], argumentos=a["argumentos"])
        return True
    st.session_state.mensajes.append({"role": "assistant", "content": resultado.texto,
                                      "herramientas": resultado.herramientas_usadas})
    return False


def decidir(valor: bool) -> None:
    st.session_state.decision = valor


def panel_confirmacion(pendiente) -> None:
    with st.container(border=True):
        st.markdown("**Esta acción modifica datos y necesita tu confirmación**")
        for a in pendiente.acciones:
            st.markdown(f"- `{a['nombre']}`" + (f" · {a['tarjeta']}" if a["tarjeta"] else ""))
            st.json(a["argumentos"], expanded=True)
        c1, c2 = st.columns(2)
        c1.button("Confirmar", key="confirmar", type="primary", on_click=decidir, args=(True,))
        c2.button("Cancelar", key="cancelar", on_click=decidir, args=(False,))


def resolver_decision() -> None:
    """El usuario pulsó Confirmar o Cancelar: se reanuda el agente."""
    decision, pendiente = st.session_state.decision, st.session_state.get("pendiente")
    st.session_state.decision, st.session_state.pendiente = None, None
    if pendiente is None:
        return
    for a in pendiente.acciones:
        registrar("confirmación", ("Confirmada" if decision else "Cancelada") + f" por el usuario: {a['nombre']}",
                  tarjeta=a["tarjeta"], herramienta=a["nombre"], argumentos=a["argumentos"], error=not decision)
    confirmadas = {a["id"] for a in pendiente.acciones} if decision else set()
    with st.spinner("Continuando..."):
        try:
            resultado = asyncio.run(st.session_state.agente.continuar(st.session_state.historial, confirmadas))
            aplicar_resultado(resultado)
        except Exception as e:
            registrar("error", f"No se pudo continuar: {type(e).__name__}: {str(e)[:200]}", error=True)
            st.session_state.mensajes.append({"role": "assistant", "herramientas": [],
                                              "content": "No pude completar la acción. Inténtalo de nuevo."})


def pestaña_chat(sesion, servidores, roles) -> None:
    if st.session_state.get("decision") is not None:
        resolver_decision()
    for m in st.session_state.mensajes:
        with st.chat_message(m["role"]):
            mostrar_mensaje(m)
    pendiente = st.session_state.get("pendiente")
    if pendiente is not None:
        panel_confirmacion(pendiente)
    pregunta = st.chat_input("Escribe tu mensaje" if pendiente is None else "Confirma o cancela la acción pendiente",
                             disabled=pendiente is not None)
    if not pregunta:
        return
    st.session_state.mensajes.append({"role": "user", "content": pregunta})
    log("mensaje", pregunta)
    with st.chat_message("user"):
        st.markdown(pregunta)
    hay_pendiente = False
    with st.chat_message("assistant"):
        with st.spinner("Pensando..."):
            try:
                agente = obtener_agente(sesion, servidores, roles)
                resultado = ejecutar(agente.responder(st.session_state.historial, pregunta))
                hay_pendiente = aplicar_resultado(resultado)
            except Exception as e:      # falta la clave del modelo, el paquete del proveedor, etc.
                registrar("error", f"{type(e).__name__}: {str(e)[:200]}", error=True)
                st.session_state.mensajes.append({
                    "role": "assistant", "herramientas": [],
                    "content": "No pude iniciar el asistente. Revisa la configuración del modelo de lenguaje (.env) e inténtalo de nuevo."})
        if not hay_pendiente:
            mostrar_mensaje(st.session_state.mensajes[-1])
    if hay_pendiente:
        st.rerun()           # muestra el panel de confirmación y deshabilita el campo de texto


# ----------------------------------------------------------------- trazas, bitácora y tarjetas
def pestaña_trazas() -> None:
    if not st.session_state.trazas:
        st.info("Aún no hay eventos en esta sesión.")
        return
    filas = [{c: f.get(c) for c in COLUMNAS_TRAZAS} for f in st.session_state.trazas]
    st.dataframe(filas, width="stretch", hide_index=True)


def pestaña_bitacora(sesion) -> None:
    solo_mia = sesion.rol != "gerente"
    st.caption("Tus eventos registrados." if solo_mia else "Eventos de todos los usuarios (vista de gerente).")
    entradas = bitacora.leer(usuario=sesion.usuario if solo_mia else None, ultimos=200)
    if not entradas:
        st.info("La bitácora está vacía.")
        return
    columnas = ["fecha", "usuario", "rol", "tipo", "tarjeta", "tool", "detalle", "error", "ms"]
    st.dataframe([{c: e.get(c) for c in columnas} for e in entradas], width="stretch", hide_index=True)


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
    caidas = [e.nombre for e in st.session_state.estado_tarjetas if not e.en_linea]
    if caidas:
        st.warning(f"Sin conexión con: {', '.join(caidas)}. Robotín sigue funcionando con las demás tarjetas; "
                   "usa «Actualizar estado» para reintentar.")
    chat, tarjetas, trazas, bit = st.tabs(["Chat", "Tarjetas", "Trazas", "Bitácora"])
    with chat:
        pestaña_chat(sesion, servidores, roles)
    with tarjetas:
        pestaña_tarjetas()
    with trazas:
        pestaña_trazas()
    with bit:
        pestaña_bitacora(sesion)


if "sesion" in st.session_state:
    pantalla_principal(st.session_state.sesion)
else:
    pantalla_login()
