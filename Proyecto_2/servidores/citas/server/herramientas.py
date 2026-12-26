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

    # ------------------------------------------------------------------ resources
    def horarios_de_atencion(conn) -> list[dict]:
        dias = {1: "lunes", 2: "martes", 3: "miércoles", 4: "jueves", 5: "viernes", 6: "sábado", 7: "domingo"}
        filas = conn.execute(
            "SELECT servicio_id, sucursal_id, dia_semana, hora_inicio, hora_fin FROM agenda.horario_atencion "
            "ORDER BY servicio_id, sucursal_id, dia_semana").fetchall()
        agrupado: dict[tuple, list] = {}
        for f in filas:
            agrupado.setdefault((f["servicio_id"], f["sucursal_id"], f["hora_inicio"], f["hora_fin"]), []).append(f["dia_semana"])
        return [{"servicio": k[0], "sucursal": k[1], "dias": [dias[d] for d in v],
                 "horario": f"{k[2]:%H:%M}-{k[3]:%H:%M}"} for k, v in agrupado.items()]

    @mcp.resource("citas://servicios", mime_type="application/json",
                  description="Catálogo de servicios, duración, sucursales y horarios de atención.")
    async def recurso_servicios() -> str:
        import json
        ident = identidad_actual()

        def leer(conn):
            return {"servicios": consultas.servicios(conn), "horarios": horarios_de_atencion(conn),
                    "zona_horaria": "America/Guatemala"}
        return json.dumps(await en_transaccion(ident, leer), ensure_ascii=False)

    @mcp.resource("citas://politica-cancelacion", mime_type="text/markdown",
                  description="Plazo y condiciones para cancelar o reprogramar una cita.")
    async def recurso_politica() -> str:
        ident = identidad_actual()
        servicios = await en_transaccion(ident, consultas.servicios)
        lineas = [f"- {s['nombre']}: hasta {s['plazo_cancelacion_horas']} hora(s) antes de la cita." for s in servicios]
        return ("# Política de cancelación\n\n"
                "Una cita se puede cancelar mientras falte al menos el plazo de su servicio:\n\n"
                + "\n".join(lineas) +
                "\n\nPasado el plazo, o una vez que la cita comenzó, ya no se puede cancelar desde Robotín; "
                "hay que hablar con la sucursal.\n\n"
                "Para reprogramar: se cancela la cita dentro del plazo y se agenda una nueva. "
                "Ambos pasos piden confirmación.\n")

    @mcp.resource("citas://agenda/{sucursal}/{fecha}", mime_type="application/json",
                  description="Agenda de una sucursal en una fecha (AAAA-MM-DD).")
    async def recurso_agenda(sucursal: str, fecha: str) -> str:
        import json
        ident = identidad_actual()
        dia = validacion.fecha(fecha, permitir_pasada=True)
        datos = await en_transaccion(ident, lambda conn: operaciones.agenda(conn, ident, sucursal, dia))
        return json.dumps(datos, ensure_ascii=False)

    # ------------------------------------------------------------------ prompts
    @mcp.prompt(description="Pide los datos que faltan, consulta la disponibilidad, propone horarios y confirma antes de agendar.")
    def agendar_guiado(servicio: str) -> str:
        ident = identidad_actual()
        quien = ("Pregunta para qué cliente es la cita y pide su cliente_id."
                 if ident.rol == "farmaceutico" else "La cita es para quien está hablando contigo.")
        return (
            f"Ayuda a agendar una cita del servicio «{servicio}».\n\n"
            "1. Si no tienes el servicio exacto, llama a listar_servicios y confirma cuál quiere.\n"
            f"2. Pregunta lo que falte: la sucursal y el día (AAAA-MM-DD). {quien}\n"
            "3. Llama a consultar_disponibilidad con el servicio, la sucursal y la fecha.\n"
            "4. Propón como máximo tres horarios de los libres y deja que elija; no inventes horarios.\n"
            "5. Antes de agendar, repite servicio, sucursal, día y hora y pide un sí explícito.\n"
            "6. Solo con ese sí llama a agendar_cita. Si responde CONFLICTO, ofrece otro horario libre.\n"
            "7. Al terminar, di el número de cita y recuerda que se puede cancelar según citas://politica-cancelacion.")

    @mcp.prompt(description="Resume la agenda del día: citas, espacios libres y asistencia.")
    def resumen_agenda(sucursal: str, fecha: str) -> str:
        return (
            f"Resume la agenda de la sucursal {sucursal} para el {fecha}.\n\n"
            f"1. Llama a agenda_sucursal con sucursal={sucursal} y fecha={fecha}.\n"
            "2. Lista las citas por hora: servicio, cliente_id y estado. Separa las canceladas.\n"
            "3. Para cada servicio con citas, llama a consultar_disponibilidad y menciona los espacios libres que queden.\n"
            "4. Si el día ya pasó, indica cuántas citas tuvieron asistencia, cuántas no y cuántas faltan por registrar.\n"
            "5. Termina con una línea de total. No inventes datos que las herramientas no devolvieron.")
