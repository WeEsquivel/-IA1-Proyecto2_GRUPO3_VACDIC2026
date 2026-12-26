"""Consultas de solo lectura sobre servicios, sucursales y disponibilidad."""
from datetime import date, datetime, time, timedelta

from .calendario import ZONA
from .errores import ErrorTool
from .validacion import ahora, sin_acentos


def servicios(conn) -> list[dict]:
    filas = conn.execute(
        "SELECT s.servicio_id, s.nombre, s.duracion_min, s.plazo_cancelacion_horas, "
        "h.sucursal_id, h.sucursal_nombre "
        "FROM agenda.servicio s JOIN (SELECT DISTINCT servicio_id, sucursal_id, sucursal_nombre "
        "FROM agenda.horario_atencion) h USING (servicio_id) ORDER BY s.nombre, h.sucursal_id").fetchall()
    resultado: dict[str, dict] = {}
    for f in filas:
        s = resultado.setdefault(f["servicio_id"], dict(
            servicio=f["servicio_id"], nombre=f["nombre"], duracion_min=f["duracion_min"],
            plazo_cancelacion_horas=f["plazo_cancelacion_horas"], sucursales=[]))
        s["sucursales"].append({"sucursal": f["sucursal_id"], "nombre": f["sucursal_nombre"]})
    return list(resultado.values())


def resolver_servicio(conn, valor) -> dict:
    """El servicio se puede dar por su clave (vacunacion) o por su nombre (Vacunación)."""
    buscado = sin_acentos(valor)
    for s in conn.execute("SELECT servicio_id, nombre, duracion_min, plazo_cancelacion_horas FROM agenda.servicio").fetchall():
        if buscado in (sin_acentos(s["servicio_id"]), sin_acentos(s["nombre"])):
            return s
    raise ErrorTool("NO_ENCONTRADO", f"No existe el servicio «{valor}». Usa listar_servicios para ver los disponibles.")


def resolver_sucursal(conn, valor) -> dict:
    """La sucursal se puede dar por su número o por su nombre (Zona 10)."""
    filas = conn.execute("SELECT DISTINCT sucursal_id, sucursal_nombre FROM agenda.horario_atencion").fetchall()
    texto = str(valor).strip()
    if texto.isdigit():
        for f in filas:
            if f["sucursal_id"] == int(texto):
                return f
    else:
        for f in filas:
            if sin_acentos(f["sucursal_nombre"]) == sin_acentos(texto):
                return f
    raise ErrorTool("NO_ENCONTRADO", f"No existe la sucursal «{valor}».")


def horario(conn, servicio_id: str, sucursal_id: int, dia: date) -> dict | None:
    return conn.execute(
        "SELECT hora_inicio, hora_fin, calendario_google FROM agenda.horario_atencion "
        "WHERE servicio_id = %s AND sucursal_id = %s AND dia_semana = %s",
        (servicio_id, sucursal_id, dia.isoweekday())).fetchone()


def calendario_de(conn, sucursal_id: int) -> str | None:
    f = conn.execute("SELECT calendario_google FROM agenda.horario_atencion WHERE sucursal_id = %s "
                     "AND calendario_google IS NOT NULL LIMIT 1", (sucursal_id,)).fetchone()
    return f["calendario_google"] if f else None


def ofrece(conn, servicio_id: str, sucursal_id: int) -> bool:
    return conn.execute("SELECT 1 FROM agenda.horario_atencion WHERE servicio_id = %s AND sucursal_id = %s LIMIT 1",
                        (servicio_id, sucursal_id)).fetchone() is not None


def citas_activas(conn, sucursal_id: int, desde: datetime, hasta: datetime) -> list[tuple[datetime, datetime]]:
    """Las que la seguridad por filas deja ver a este rol (el cliente ve solo las suyas)."""
    filas = conn.execute(
        "SELECT inicio, fin FROM agenda.cita WHERE sucursal_id = %s AND estado = 'activa' "
        "AND inicio < %s AND fin > %s", (sucursal_id, hasta, desde)).fetchall()
    return [(f["inicio"], f["fin"]) for f in filas]


def espacios_libres(horario_dia: dict, duracion_min: int, dia: date, ocupados) -> list[tuple[datetime, datetime]]:
    """Espacios del tamaño del servicio, uno tras otro desde la apertura, sin chocar con nada ocupado."""
    abre = datetime.combine(dia, horario_dia["hora_inicio"], tzinfo=ZONA)
    cierra = datetime.combine(dia, horario_dia["hora_fin"], tzinfo=ZONA)
    paso, libres, actual = timedelta(minutes=duracion_min), [], abre
    adelante = ahora()
    while actual + paso <= cierra:
        fin = actual + paso
        if actual > adelante and not any(i < fin and f > actual for i, f in ocupados):
            libres.append((actual, fin))
        actual = fin
    return libres


def disponibilidad(conn, calendario, servicio, sucursal, dia: date) -> dict:
    s, suc = resolver_servicio(conn, servicio), resolver_sucursal(conn, sucursal)
    if not ofrece(conn, s["servicio_id"], suc["sucursal_id"]):
        raise ErrorTool("NO_DISPONIBLE", f"{s['nombre']} no se ofrece en la sucursal {suc['sucursal_nombre']}.")
    h = horario(conn, s["servicio_id"], suc["sucursal_id"], dia)
    base = dict(servicio=s["servicio_id"], sucursal=suc["sucursal_id"], sucursal_nombre=suc["sucursal_nombre"],
                fecha=dia.isoformat(), duracion_min=s["duracion_min"])
    if h is None:
        return {**base, "libres": [], "motivo": "La sucursal no atiende este servicio ese día."}
    desde = datetime.combine(dia, time.min, tzinfo=ZONA)
    hasta = desde + timedelta(days=1)
    ocupados = citas_activas(conn, suc["sucursal_id"], desde, hasta)
    if h["calendario_google"]:
        ocupados += calendario.ocupado(h["calendario_google"], desde, hasta)
    libres = espacios_libres(h, s["duracion_min"], dia, ocupados)
    return {**base, "libres": [{"inicio": i.isoformat(timespec="minutes"), "fin": f.isoformat(timespec="minutes")}
                               for i, f in libres],
            "motivo": None if libres else "No quedan espacios libres ese día."}
