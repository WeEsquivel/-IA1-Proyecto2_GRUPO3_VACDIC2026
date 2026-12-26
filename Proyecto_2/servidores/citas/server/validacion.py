"""Validaciones de argumentos que no dependen de la base: fecha, hora y entero positivo."""
import unicodedata
from datetime import date, datetime

from .calendario import ZONA
from .errores import ErrorTool


def ahora() -> datetime:
    return datetime.now(ZONA)


def sin_acentos(texto: str) -> str:
    base = unicodedata.normalize("NFD", str(texto))
    return "".join(c for c in base if unicodedata.category(c) != "Mn").casefold().strip()


def entero_positivo(valor, campo: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, (int, str)):
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{campo} debe ser un número entero positivo.")
    try:
        numero = int(valor)
    except ValueError:
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{campo} debe ser un número entero positivo.") from None
    if numero <= 0:
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{campo} debe ser un número entero positivo.")
    return numero


def fecha(valor: str, permitir_pasada: bool = False) -> date:
    try:
        dia = date.fromisoformat(str(valor).strip())
    except ValueError:
        raise ErrorTool("ARGUMENTO_INVALIDO", "La fecha debe tener el formato AAAA-MM-DD.") from None
    if not permitir_pasada and dia < ahora().date():
        raise ErrorTool("ARGUMENTO_INVALIDO", "La fecha ya pasó: elige hoy o un día futuro.")
    return dia


def inicio_cita(valor: str) -> datetime:
    """Acepta AAAA-MM-DDTHH:MM (hora de Guatemala) o con zona; rechaza fechas pasadas."""
    try:
        momento = datetime.fromisoformat(str(valor).strip())
    except ValueError:
        raise ErrorTool("ARGUMENTO_INVALIDO", "El inicio debe tener el formato AAAA-MM-DDTHH:MM.") from None
    momento = momento.replace(tzinfo=ZONA) if momento.tzinfo is None else momento.astimezone(ZONA)
    if momento <= ahora():
        raise ErrorTool("ARGUMENTO_INVALIDO", "El inicio de la cita ya pasó.")
    return momento
