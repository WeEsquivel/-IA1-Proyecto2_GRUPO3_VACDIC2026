"""Calendario de las sucursales: cliente real de Google Calendar y calendario simulado para pruebas.

Los dos ofrecen lo mismo:
  ocupado(calendario_id, desde, hasta)            -> [(inicio, fin), ...]   (freebusy)
  crear_evento(calendario_id, resumen, inicio, fin, cita_id) -> id del evento
  borrar_evento(calendario_id, evento_id)
  marcar_asistencia(calendario_id, evento_id, asistio)

Google: cuenta de servicio con los calendarios compartidos con permiso de cambios. El cliente NO se
agrega como invitado. El id de la cita queda en las propiedades extendidas privadas del evento.
Las credenciales viven fuera del repositorio (GOOGLE_CREDENCIALES_RUTA) y no se escriben en bitácoras.
"""
import itertools
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from .errores import ErrorTool

ZONA = ZoneInfo("America/Guatemala")
ALCANCE = ["https://www.googleapis.com/auth/calendar"]


def _caido(detalle: str = "") -> ErrorTool:
    return ErrorTool("DEPENDENCIA_CAIDA", "No se pudo consultar Google Calendar. Intenta de nuevo en unos minutos.")


class GoogleCalendario:
    def __init__(self, servicio=None, ruta_credenciales: str | None = None):
        self._servicio = servicio
        self._ruta = ruta_credenciales

    @property
    def servicio(self):
        if self._servicio is None:
            ruta = self._ruta or os.environ.get("GOOGLE_CREDENCIALES_RUTA", "")
            if not ruta or not os.path.isfile(ruta):
                raise _caido()
            from google.oauth2 import service_account
            from googleapiclient.discovery import build

            credenciales = service_account.Credentials.from_service_account_file(ruta, scopes=ALCANCE)
            self._servicio = build("calendar", "v3", credentials=credenciales, cache_discovery=False)
        return self._servicio

    def ocupado(self, calendario_id, desde: datetime, hasta: datetime):
        try:
            r = self.servicio.freebusy().query(body={
                "timeMin": desde.isoformat(), "timeMax": hasta.isoformat(),
                "timeZone": "America/Guatemala", "items": [{"id": calendario_id}],
            }).execute()
            ocupados = r["calendars"][calendario_id].get("busy", [])
            return [(datetime.fromisoformat(o["start"]), datetime.fromisoformat(o["end"])) for o in ocupados]
        except ErrorTool:
            raise
        except Exception:
            raise _caido() from None

    def crear_evento(self, calendario_id, resumen, inicio: datetime, fin: datetime, cita_id) -> str:
        cuerpo = {
            "summary": resumen,
            "start": {"dateTime": inicio.isoformat(), "timeZone": "America/Guatemala"},
            "end": {"dateTime": fin.isoformat(), "timeZone": "America/Guatemala"},
            "extendedProperties": {"private": {"cita_id": str(cita_id)}},
        }
        try:
            return self.servicio.events().insert(calendarId=calendario_id, body=cuerpo).execute()["id"]
        except ErrorTool:
            raise
        except Exception:
            raise _caido() from None

    def borrar_evento(self, calendario_id, evento_id) -> None:
        try:
            self.servicio.events().delete(calendarId=calendario_id, eventId=evento_id).execute()
        except ErrorTool:
            raise
        except Exception as error:
            if getattr(getattr(error, "resp", None), "status", None) in (404, 410):
                return                          # el evento ya no existe: el resultado buscado es el mismo
            raise _caido() from None

    def marcar_asistencia(self, calendario_id, evento_id, asistio: bool) -> None:
        try:
            self.servicio.events().patch(
                calendarId=calendario_id, eventId=evento_id,
                body={"extendedProperties": {"private": {"asistio": "si" if asistio else "no"}}},
            ).execute()
        except ErrorTool:
            raise
        except Exception:
            raise _caido() from None


class CalendarioSimulado:
    """Calendario en memoria para pruebas: sin red ni credenciales."""

    def __init__(self):
        self.eventos: dict[str, dict] = {}
        self.bloqueos: list[tuple[str, datetime, datetime]] = []
        self.falla = False                     # True: toda llamada falla como si Google estuviera caído
        self._ids = itertools.count(1)

    def _revisar(self):
        if self.falla:
            raise _caido()

    def bloquear(self, calendario_id, inicio: datetime, fin: datetime):
        """Un evento que no es una cita (por ejemplo, la farmacia cerró un rato)."""
        self.bloqueos.append((calendario_id, inicio, fin))

    def ocupado(self, calendario_id, desde, hasta):
        self._revisar()
        propios = [(e["inicio"], e["fin"]) for e in self.eventos.values() if e["calendario"] == calendario_id]
        ajenos = [(i, f) for c, i, f in self.bloqueos if c == calendario_id]
        return [(i, f) for i, f in propios + ajenos if i < hasta and f > desde]

    def crear_evento(self, calendario_id, resumen, inicio, fin, cita_id) -> str:
        self._revisar()
        evento_id = f"evt{next(self._ids)}"
        self.eventos[evento_id] = dict(calendario=calendario_id, resumen=resumen, inicio=inicio, fin=fin,
                                       cita_id=str(cita_id), asistio=None)
        return evento_id

    def borrar_evento(self, calendario_id, evento_id) -> None:
        self._revisar()
        self.eventos.pop(evento_id, None)

    def marcar_asistencia(self, calendario_id, evento_id, asistio: bool) -> None:
        self._revisar()
        if evento_id in self.eventos:
            self.eventos[evento_id]["asistio"] = asistio
