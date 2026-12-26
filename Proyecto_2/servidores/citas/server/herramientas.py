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
