"""Operaciones que modifican citas. Cada una corre dentro de UNA transacción de PostgreSQL."""
from datetime import datetime, timedelta

from psycopg import errors

from . import consultas
from .autenticacion import Identidad, cliente_efectivo
from .calendario import ZONA
from .errores import ErrorTool

LLAVE_CANDADO = 7005       # espacio de candados de este servidor (el segundo número es la sucursal)


def validar_horario(conn, servicio: dict, sucursal_id: int, inicio: datetime) -> datetime:
    """La cita debe caber completa dentro del horario de atención de ese día. Devuelve la hora de fin."""
    fin = inicio + timedelta(minutes=servicio["duracion_min"])
    local = inicio.astimezone(ZONA)
    h = consultas.horario(conn, servicio["servicio_id"], sucursal_id, local.date())
    if h is None:
        raise ErrorTool("ARGUMENTO_INVALIDO", "La sucursal no atiende este servicio ese día.")
    abre = datetime.combine(local.date(), h["hora_inicio"], tzinfo=ZONA)
    cierra = datetime.combine(local.date(), h["hora_fin"], tzinfo=ZONA)
    if inicio < abre or fin > cierra:
        raise ErrorTool(
            "ARGUMENTO_INVALIDO",
            f"Fuera del horario de atención: ese día es de {h['hora_inicio']:%H:%M} a {h['hora_fin']:%H:%M} "
            f"y {servicio['nombre']} dura {servicio['duracion_min']} minutos.")
    return fin


def agendar(conn, ident: Identidad, calendario, servicio, sucursal, inicio: datetime, cliente_id_argumento):
    """INSERT de la cita y evento de Google en la misma transacción.

    Si Google falla se lanza la excepción y la transacción hace ROLLBACK: no queda cita sin evento.
    Si el COMMIT fallara después de crear el evento, quien llama borra el evento (ver `compensar`).
    """
    cliente = cliente_efectivo(ident, cliente_id_argumento)
    s, suc = consultas.resolver_servicio(conn, servicio), consultas.resolver_sucursal(conn, sucursal)
    if ident.rol == "farmaceutico" and suc["sucursal_id"] != ident.sucursal_id:
        raise ErrorTool("PERMISO_DENEGADO", "Un farmacéutico solo agenda en su propia sucursal.")
    if not consultas.ofrece(conn, s["servicio_id"], suc["sucursal_id"]):
        raise ErrorTool("NO_DISPONIBLE", f"{s['nombre']} no se ofrece en la sucursal {suc['sucursal_nombre']}.")
    fin = validar_horario(conn, s, suc["sucursal_id"], inicio)

    # Un candado por sucursal hasta el COMMIT: dos reservas simultáneas se turnan en vez de
    # trabarse entre sí en el índice de exclusión (PostgreSQL abortaría una con "deadlock detected").
    conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (LLAVE_CANDADO, suc["sucursal_id"]))
    try:
        with conn.transaction():          # punto de guardado: un choque no deja la transacción abortada
            fila = conn.execute(
                "INSERT INTO agenda.cita (cliente_id, sucursal_id, servicio_id, inicio, fin, creada_por) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING cita_id",
                (cliente, suc["sucursal_id"], s["servicio_id"], inicio, fin, ident.rol)).fetchone()
    except errors.ExclusionViolation:
        raise ErrorTool("CONFLICTO", "Ese horario ya fue tomado. Consulta la disponibilidad y elige otro.") from None
    except (errors.DeadlockDetected, errors.SerializationFailure):
        raise ErrorTool("CONFLICTO", "Otra reserva se estaba procesando a la vez. Intenta de nuevo.") from None
    except errors.InsufficientPrivilege:
        raise ErrorTool("PERMISO_DENEGADO", "No tienes permiso para agendar esta cita.") from None
    cita_id = fila["cita_id"]

    calendario_id = consultas.calendario_de(conn, suc["sucursal_id"])
    evento_id = None
    if calendario_id:
        if calendario.ocupado(calendario_id, inicio, fin):
            raise ErrorTool("CONFLICTO", "Ese horario ya está ocupado en el calendario de la sucursal.")
        evento_id = calendario.crear_evento(calendario_id, f"{s['nombre']} (cita {cita_id})", inicio, fin, cita_id)
        try:
            conn.execute("UPDATE agenda.cita SET google_event_id = %s WHERE cita_id = %s", (evento_id, cita_id))
        except BaseException:
            compensar(calendario, calendario_id, evento_id)
            raise
    return dict(cita_id=cita_id, servicio=s["servicio_id"], sucursal=suc["sucursal_id"],
                inicio=inicio.astimezone(ZONA).isoformat(timespec="minutes"),
                fin=fin.astimezone(ZONA).isoformat(timespec="minutes"), estado="activa"), calendario_id, evento_id


def compensar(calendario, calendario_id, evento_id) -> None:
    """Si la base no pudo confirmar, el evento recién creado se borra para no dejar uno huérfano."""
    if calendario_id and evento_id:
        try:
            calendario.borrar_evento(calendario_id, evento_id)
        except Exception:
            pass





COLUMNAS = ("c.cita_id, c.cliente_id, c.sucursal_id, c.servicio_id, s.nombre AS servicio_nombre, "
            "c.inicio, c.fin, c.estado, c.asistio")


def _cita_json(f: dict) -> dict:
    return dict(cita_id=f["cita_id"], cliente_id=f["cliente_id"], sucursal=f["sucursal_id"],
                servicio=f["servicio_id"], servicio_nombre=f["servicio_nombre"],
                inicio=f["inicio"].astimezone(ZONA).isoformat(timespec="minutes"),
                fin=f["fin"].astimezone(ZONA).isoformat(timespec="minutes"),
                estado=f["estado"], asistio=f["asistio"])


def mis_citas(conn, ident: Identidad) -> list[dict]:
    """Citas futuras activas. Salen de PostgreSQL: la seguridad por filas deja solo las del cliente del token."""
    filas = conn.execute(
        f"SELECT {COLUMNAS} FROM agenda.cita c JOIN agenda.servicio s USING (servicio_id) "
        "WHERE c.estado = 'activa' AND c.inicio > now() ORDER BY c.inicio").fetchall()
    return [_cita_json(f) for f in filas]


def _buscar(conn, cita_id: int, bloquear: bool = False) -> dict:
    f = conn.execute(
        f"SELECT {COLUMNAS}, c.google_event_id, s.plazo_cancelacion_horas AS plazo FROM agenda.cita c "
        "JOIN agenda.servicio s USING (servicio_id) "
        "WHERE c.cita_id = %s" + (" FOR UPDATE OF c" if bloquear else ""), (cita_id,)).fetchone()
    if f is None:     # no existe, o la seguridad por filas no deja verla: para quien pregunta es lo mismo
        raise ErrorTool("NO_ENCONTRADO", f"No existe la cita {cita_id}.")
    return f


def cancelar(conn, ident: Identidad, calendario, cita_id: int):
    from .validacion import ahora

    if ident.rol not in ("cliente", "farmaceutico"):
        raise ErrorTool("PERMISO_DENEGADO", "Tu rol no puede cancelar citas.")
    f = _buscar(conn, cita_id, bloquear=True)
    if f["estado"] != "activa":
        raise ErrorTool("CONFLICTO", "La cita ya estaba cancelada.")
    if f["inicio"] <= ahora():
        raise ErrorTool("CONFLICTO", "La cita ya comenzó o pasó: no se puede cancelar.")
    limite = f["inicio"] - timedelta(hours=f["plazo"])
    if ahora() > limite:
        raise ErrorTool(
            "CONFLICTO",
            f"Fuera del plazo de cancelación: {f['servicio_nombre']} se cancela con al menos {f['plazo']} "
            f"hora(s) de anticipación (hasta {limite.astimezone(ZONA):%Y-%m-%d %H:%M}).")
    actualizadas = conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cita_id = %s", (cita_id,)).rowcount
    if actualizadas != 1:
        raise ErrorTool("PERMISO_DENEGADO", "No tienes permiso para cancelar esta cita.")
    calendario_id = consultas.calendario_de(conn, f["sucursal_id"])
    if f["google_event_id"] and calendario_id:
        calendario.borrar_evento(calendario_id, f["google_event_id"])     # si falla: ROLLBACK, sigue activa
    return dict(cita_id=cita_id, estado="cancelada")


def agenda(conn, ident: Identidad, sucursal, dia) -> dict:
    suc = consultas.resolver_sucursal(conn, sucursal)
    if ident.rol == "farmaceutico" and suc["sucursal_id"] != ident.sucursal_id:
        raise ErrorTool("PERMISO_DENEGADO", "Un farmacéutico solo ve la agenda de su sucursal.")
    desde = datetime.combine(dia, datetime.min.time(), tzinfo=ZONA)
    filas = conn.execute(
        f"SELECT {COLUMNAS} FROM agenda.cita c JOIN agenda.servicio s USING (servicio_id) "
        "WHERE c.sucursal_id = %s AND c.inicio >= %s AND c.inicio < %s ORDER BY c.inicio",
        (suc["sucursal_id"], desde, desde + timedelta(days=1))).fetchall()
    return dict(sucursal=suc["sucursal_id"], sucursal_nombre=suc["sucursal_nombre"], fecha=dia.isoformat(),
                citas=[_cita_json(f) for f in filas])


def registrar_asistencia(conn, ident: Identidad, calendario, cita_id: int, asistio: bool):
    from .validacion import ahora

    if ident.rol != "farmaceutico":
        raise ErrorTool("PERMISO_DENEGADO", "Solo el farmacéutico registra la asistencia.")
    f = _buscar(conn, cita_id, bloquear=True)
    if f["estado"] != "activa":
        raise ErrorTool("CONFLICTO", "La cita está cancelada: no tiene asistencia que registrar.")
    if f["inicio"] > ahora():
        raise ErrorTool("CONFLICTO", "La cita todavía no ha comenzado.")
    if conn.execute("UPDATE agenda.cita SET asistio = %s WHERE cita_id = %s", (asistio, cita_id)).rowcount != 1:
        raise ErrorTool("PERMISO_DENEGADO", "No tienes permiso para modificar esta cita.")
    calendario_id = consultas.calendario_de(conn, f["sucursal_id"])
    if f["google_event_id"] and calendario_id:
        calendario.marcar_asistencia(calendario_id, f["google_event_id"], asistio)
    return dict(cita_id=cita_id, asistio=asistio)
