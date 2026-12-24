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
from app.contexto import MAX_ADJUNTOS, componer_con_adjuntos
from app.mcp_cliente import ErrorContexto, consultar_tarjetas, expandir_uri, leer_recurso, obtener_prompt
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
    for clave in ("sesion", "token", "mensajes", "historial", "agente", "trazas", "estado_tarjetas", "pendiente", "decision",
                  "adjuntos", "recurso_abierto", "prompts_generados", "prompt_a_enviar", "prompt_enviado"):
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
                            estado_tarjetas=None, pendiente=None, decision=None, adjuntos=[], recurso_abierto=None,
                            prompts_generados={}, prompt_a_enviar=None, prompt_enviado=None, fallos=0)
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
    if m.get("prompt"):
        st.caption(f"📝 Prompt: {m['prompt']}")
    st.markdown(m["content"])
    if m.get("adjuntos"):
        st.caption("📎 Recursos adjuntos: " + ", ".join(m["adjuntos"]))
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
            resultado = ejecutar(st.session_state.agente.continuar(st.session_state.historial, confirmadas))
            aplicar_resultado(resultado)
        except Exception as e:
            registrar("error", f"No se pudo continuar: {type(e).__name__}: {str(e)[:200]}", error=True)
            st.session_state.mensajes.append({"role": "assistant", "herramientas": [],
                                              "content": "No pude completar la acción. Inténtalo de nuevo."})


def quitar_adjunto(i: int) -> None:
    st.session_state.adjuntos.pop(i)


def procesar_pregunta(sesion, servidores, roles, pregunta: str, prompt: str | None = None) -> bool:
    """Envía la pregunta al agente (con los recursos adjuntos). Devuelve True si queda una acción por confirmar."""
    adjuntos, st.session_state.adjuntos = st.session_state.adjuntos, []
    mensaje = {"role": "user", "content": pregunta, "adjuntos": [a["uri"] for a in adjuntos], "prompt": prompt}
    st.session_state.mensajes.append(mensaje)
    log("mensaje", pregunta + (f" [prompt: {prompt}]" if prompt else "") +
        (f" [adjuntos: {', '.join(mensaje['adjuntos'])}]" if adjuntos else ""))
    with st.chat_message("user"):
        mostrar_mensaje(mensaje)
    hay_pendiente = False
    with st.chat_message("assistant"):
        with st.spinner("Pensando..."):
            try:
                agente = obtener_agente(sesion, servidores, roles)
                resultado = ejecutar(agente.responder(st.session_state.historial, componer_con_adjuntos(pregunta, adjuntos)))
                hay_pendiente = aplicar_resultado(resultado)
            except Exception as e:      # falta la clave del modelo, el paquete del proveedor, etc.
                registrar("error", f"{type(e).__name__}: {str(e)[:200]}", error=True)
                st.session_state.mensajes.append({
                    "role": "assistant", "herramientas": [],
                    "content": "No pude iniciar el asistente. Revisa la configuración del modelo de lenguaje (.env) e inténtalo de nuevo."})
        if not hay_pendiente:
            mostrar_mensaje(st.session_state.mensajes[-1])
    return hay_pendiente


def pestaña_chat(sesion, servidores, roles) -> None:
    if st.session_state.get("decision") is not None:
        resolver_decision()
    for m in st.session_state.mensajes:
        with st.chat_message(m["role"]):
            mostrar_mensaje(m)
    pendiente = st.session_state.get("pendiente")
    if pendiente is not None:
        panel_confirmacion(pendiente)
    for i, a in enumerate(st.session_state.adjuntos):
        c1, c2 = st.columns([8, 1])
        c1.caption(f"📎 Se enviará con tu próximo mensaje: {a['tarjeta']} · {a['uri']}")
        c2.button("Quitar", key=f"quitar_{i}", on_click=quitar_adjunto, args=(i,))
    enviado = st.session_state.pop("prompt_a_enviar", None)          # lo deja el menú de prompts
    entrada = st.chat_input("Escribe tu mensaje" if pendiente is None else "Confirma o cancela la acción pendiente",
                            disabled=pendiente is not None)
    if pendiente is not None:
        enviado = None
    if entrada:
        pregunta, prompt = entrada, None
    elif enviado:
        pregunta, prompt = enviado["texto"], enviado["nombre"]
        st.session_state.prompt_enviado = prompt
    else:
        return
    if procesar_pregunta(sesion, servidores, roles, pregunta, prompt):
        st.rerun()           # muestra el panel de confirmación y deshabilita el campo de texto


# ----------------------------------------------------------------- recursos y prompts (#42)
def abrir_recurso(sesion, servidores, roles, e, uri: str) -> None:
    inicio = time.perf_counter()
    try:
        contenido = leer_recurso(st.session_state.token, sesion.rol, servidores, roles, e.clave, uri)
    except ErrorContexto as err:
        st.session_state.recurso_abierto = None
        st.error(str(err))
        registrar("error", f"No se pudo abrir {uri}: {err}", tarjeta=e.clave, error=True)
        return
    st.session_state.recurso_abierto = {"uri": uri, "tarjeta": e.nombre, "clave": e.clave, "contenido": contenido}
    registrar("recurso", f"Abierto {uri}", (time.perf_counter() - inicio) * 1000, tarjeta=e.clave)


def adjuntar_abierto() -> None:
    abierto = st.session_state.get("recurso_abierto")
    adjuntos = st.session_state.adjuntos
    if not abierto or any(a["uri"] == abierto["uri"] for a in adjuntos):
        return
    if len(adjuntos) >= MAX_ADJUNTOS:
        st.toast(f"Máximo {MAX_ADJUNTOS} recursos por mensaje.")
        return
    adjuntos.append(dict(abierto))
    st.toast("Recurso adjuntado: irá con tu próximo mensaje del chat.")


def panel_recursos(sesion, servidores, roles) -> None:
    st.subheader("Recursos")
    st.caption("Datos de referencia de cada tarjeta. Ábrelos para leerlos y adjúntalos al chat si quieres preguntar sobre ellos.")
    con_recursos = [e for e in st.session_state.estado_tarjetas if e.en_linea and e.recursos_detalle]
    if not con_recursos:
        st.info("Ninguna tarjeta en línea ofrece recursos para tu rol.")
    for e in con_recursos:
        with st.expander(f"{e.nombre} · {len(e.recursos_detalle)}"):
            for r in e.recursos_detalle:
                st.markdown(f"`{r['uri']}`" + (f" · {r['descripcion']}" if r["descripcion"] else ""))
                valores = {p: st.text_input(p, key=f"par_{e.clave}_{r['uri']}_{p}") for p in r["parametros"]}
                if st.button("Abrir", key=f"abrir_{e.clave}_{r['uri']}"):
                    try:
                        abrir_recurso(sesion, servidores, roles, e, expandir_uri(r["uri"], valores))
                    except ErrorContexto as err:
                        st.warning(str(err))
    abierto = st.session_state.get("recurso_abierto")
    if abierto:
        with st.container(border=True):
            st.markdown(f"**{abierto['tarjeta']}** · `{abierto['uri']}`")
            st.text(abierto["contenido"])
            st.button("Adjuntar al chat", key="adjuntar", on_click=adjuntar_abierto)


def enviar_prompt(clave: str, nombre: str) -> None:
    st.session_state.prompt_a_enviar = {"texto": st.session_state[f"txt_{clave}"], "nombre": nombre}


def generar_prompt(sesion, servidores, roles, e, p: dict, valores: dict, clave: str) -> None:
    faltan = [a["nombre"] for a in p["argumentos"] if a["requerido"] and not str(valores.get(a["nombre"], "")).strip()]
    if faltan:
        st.warning(f"Completa: {', '.join(faltan)}.")
        return
    inicio = time.perf_counter()
    try:
        texto = obtener_prompt(st.session_state.token, sesion.rol, servidores, roles, e.clave, p["nombre"], valores)
    except ErrorContexto as err:
        st.error(str(err))
        registrar("error", f"No se pudo obtener el prompt {p['nombre']}: {err}", tarjeta=e.clave, error=True)
        return
    st.session_state[f"txt_{clave}"] = texto                  # lo que se verá (y se podrá editar) en el área de texto
    st.session_state.prompts_generados[clave] = True
    registrar("prompt", f"Generado {p['nombre']}", (time.perf_counter() - inicio) * 1000, tarjeta=e.clave)


def panel_prompts(sesion, servidores, roles) -> None:
    st.subheader("Prompts")
    st.caption("Plantillas de mensaje de cada tarjeta. Completa los datos, revisa el mensaje y envíalo al chat.")
    if st.session_state.get("prompt_enviado"):
        st.success(f"Prompt «{st.session_state.prompt_enviado}» enviado: la respuesta está en la pestaña Chat.")
        st.session_state.prompt_enviado = None
    con_prompts = [e for e in st.session_state.estado_tarjetas if e.en_linea and e.prompts_detalle]
    if not con_prompts:
        st.info("Ninguna tarjeta en línea ofrece prompts para tu rol.")
    for e in con_prompts:
        with st.expander(f"{e.nombre} · {len(e.prompts_detalle)}"):
            for p in e.prompts_detalle:
                clave = f"{e.clave}__{p['nombre']}"
                st.markdown(f"**{p['nombre']}**" + (f" · {p['descripcion']}" if p["descripcion"] else ""))
                valores = {a["nombre"]: st.text_input(a["nombre"] + (" *" if a["requerido"] else ""), help=a["descripcion"] or None,
                                                      key=f"arg_{clave}_{a['nombre']}") for a in p["argumentos"]}
                if st.button("Generar mensaje", key=f"gen_{clave}"):
                    generar_prompt(sesion, servidores, roles, e, p, valores, clave)
                if st.session_state.prompts_generados.get(clave):
                    st.text_area("Mensaje que se enviará al chat (puedes editarlo)", key=f"txt_{clave}", height=140)
                    st.button("Enviar al chat", key=f"env_{clave}", on_click=enviar_prompt, args=(clave, p["nombre"]),
                              disabled=st.session_state.get("pendiente") is not None,
                              help="Hay una acción pendiente de confirmar en el chat." if st.session_state.get("pendiente") else None)


def pestaña_contexto(sesion, servidores, roles) -> None:
    izquierda, derecha = st.columns(2)
    with izquierda:
        panel_recursos(sesion, servidores, roles)
    with derecha:
        panel_prompts(sesion, servidores, roles)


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
    chat, contexto, tarjetas, trazas, bit = st.tabs(["Chat", "Recursos y prompts", "Tarjetas", "Trazas", "Bitácora"])
    with chat:
        pestaña_chat(sesion, servidores, roles)
    with contexto:
        pestaña_contexto(sesion, servidores, roles)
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
