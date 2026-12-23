import re
import unicodedata

from .errores import ErrorTool

MAX_LISTA = 30
MAX_TEXTO = 80


def normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFD", str(texto).strip().lower())
    base = "".join(c for c in base if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", base).strip("_")


def lista_de_textos(valor, nombre: str, obligatoria: bool = False) -> list[str]:
    if valor is None:
        valor = []
    if not isinstance(valor, list):
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{nombre} debe ser una lista de textos.")
    if obligatoria and not valor:
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{nombre} no puede estar vacía.")
    if len(valor) > MAX_LISTA:
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{nombre} admite como máximo {MAX_LISTA} elementos.")
    salida = []
    for item in valor:
        if not isinstance(item, str) or not item.strip() or len(item) > MAX_TEXTO:
            raise ErrorTool("ARGUMENTO_INVALIDO", f"{nombre} tiene un elemento vacío o demasiado largo.")
        normal = normalizar(item)
        if normal:
            salida.append(normal)
    if obligatoria and not salida:
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{nombre} no tiene elementos válidos.")
    return salida


def principios(valor, nombre: str, obligatoria: bool = False) -> list[str]:
    if isinstance(valor, list):
        valor = [parte for item in valor if isinstance(item, str) for parte in item.split("+")]
    return lista_de_textos(valor, nombre, obligatoria)


def edad(valor) -> int:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor != int(valor):
        raise ErrorTool("ARGUMENTO_INVALIDO", "La edad debe ser un número entero de años.")
    if not 0 <= valor <= 120:
        raise ErrorTool("ARGUMENTO_INVALIDO", "La edad debe estar entre 0 y 120 años.")
    return int(valor)


def peso(valor) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErrorTool("ARGUMENTO_INVALIDO", "El peso debe ser un número en kilogramos.")
    if not 0.5 <= valor <= 300:
        raise ErrorTool("ARGUMENTO_INVALIDO", "El peso debe estar entre 0.5 y 300 kg.")
    return float(valor)


def embarazo(valor, edad_anios: int) -> str:
    if not isinstance(valor, bool):
        raise ErrorTool("ARGUMENTO_INVALIDO", "El embarazo debe indicarse como verdadero o falso.")
    if valor and not 10 <= edad_anios <= 60:
        raise ErrorTool("ARGUMENTO_INVALIDO", "El embarazo no es posible con la edad indicada.")
    return "si" if valor else "no"


def texto(valor, nombre: str, obligatorio: bool = True) -> str | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if obligatorio:
            raise ErrorTool("ARGUMENTO_INVALIDO", f"{nombre} es obligatorio.")
        return None
    if not isinstance(valor, str) or len(valor) > MAX_TEXTO:
        raise ErrorTool("ARGUMENTO_INVALIDO", f"{nombre} debe ser un texto de hasta {MAX_TEXTO} caracteres.")
    return valor.strip()
