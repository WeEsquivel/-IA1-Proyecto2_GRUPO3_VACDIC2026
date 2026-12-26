"""Tools, resources y prompts de Citas. Cada tool lee la identidad del token y abre su propia transacción."""
import asyncio

from . import consultas, validacion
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
