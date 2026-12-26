"""Tools, resources y prompts de Citas. Cada tool lee la identidad del token y abre su propia transacción."""
import asyncio

from . import consultas, operaciones, validacion
from .autenticacion import identidad_actual
from .calendario import GoogleCalendario


def registrar(mcp, contexto) -> None:
    def calendario():
        if contexto.calendario is None:
            contexto.calendario = GoogleCalendario()
        return contexto.calendario

    @mcp.tool()
    async def listar_servicios() -> dict:
        """Servicios disponibles con su duración, el plazo para cancelar y las sucursales donde se ofrecen."""
        ident = identidad_actual()

        def trabajo():
            with contexto.base.transaccion(ident) as conn:
                return consultas.servicios(conn)

        return {"servicios": await asyncio.to_thread(trabajo)}

    @mcp.tool()
    async def consultar_disponibilidad(servicio: str, sucursal: str | int, fecha: str) -> dict:
        """Espacios libres de un día para un servicio en una sucursal, según el horario de atención
        y los eventos del calendario. servicio: clave o nombre (vacunacion); sucursal: número o nombre
        (Zona 10); fecha: AAAA-MM-DD."""
        ident = identidad_actual()
        dia = validacion.fecha(fecha)

        def trabajo():
            with contexto.base.transaccion(ident) as conn:
                return consultas.disponibilidad(conn, calendario(), servicio, sucursal, dia)

        return await asyncio.to_thread(trabajo)

    @mcp.tool()
    async def agendar_cita(servicio: str, sucursal: str | int, inicio: str, cliente_id: int | None = None) -> dict:
        """Agenda una cita: verifica de nuevo la disponibilidad, la guarda en PostgreSQL y crea el evento
        en Google Calendar en la misma transacción. inicio: AAAA-MM-DDTHH:MM (hora de Guatemala).
        cliente_id solo lo usa el farmacéutico; para el cliente se toma siempre del token."""
        ident = identidad_actual()
        momento = validacion.inicio_cita(inicio)

        def trabajo():
            hecho = {}
            try:
                with contexto.base.transaccion(ident) as conn:
                    resultado, cal_id, evento_id = operaciones.agendar(
                        conn, ident, calendario(), servicio, sucursal, momento, cliente_id)
                    hecho.update(cal=cal_id, evento=evento_id)
                return resultado
            except BaseException:
                operaciones.compensar(contexto.calendario, hecho.get("cal"), hecho.get("evento"))
                raise

        return await asyncio.to_thread(trabajo)

    def en_transaccion(ident, funcion):
        def trabajo():
            with contexto.base.transaccion(ident) as conn:
                return funcion(conn)
        return asyncio.to_thread(trabajo)

    @mcp.tool()
    async def mis_citas() -> dict:
        """Citas futuras del cliente del token, leídas de PostgreSQL con seguridad por filas."""
        ident = identidad_actual()
        return {"citas": await en_transaccion(ident, lambda conn: operaciones.mis_citas(conn, ident))}

    @mcp.tool()
    async def cancelar_cita(cita_id: int) -> dict:
        """Cancela una cita propia (o de su sucursal, si quien cancela es el farmacéutico) dentro del plazo
        de la política: la marca como cancelada y borra el evento del calendario."""
        ident = identidad_actual()
        return await en_transaccion(
            ident, lambda conn: operaciones.cancelar(conn, ident, calendario(), validacion.entero_positivo(cita_id, "cita_id")))

    @mcp.tool()
    async def agenda_sucursal(sucursal: str | int, fecha: str) -> dict:
        """Citas del día en una sucursal con servicio, cliente y estado. fecha: AAAA-MM-DD."""
        ident = identidad_actual()
        dia = validacion.fecha(fecha, permitir_pasada=True)
        return await en_transaccion(ident, lambda conn: operaciones.agenda(conn, ident, sucursal, dia))

    @mcp.tool()
    async def registrar_asistencia(cita_id: int, asistio: bool) -> dict:
        """Marca si el cliente asistió a una cita de su sucursal (en la base y en el evento del calendario)."""
        ident = identidad_actual()
        return await en_transaccion(
            ident, lambda conn: operaciones.registrar_asistencia(
                conn, ident, calendario(), validacion.entero_positivo(cita_id, "cita_id"), asistio))
