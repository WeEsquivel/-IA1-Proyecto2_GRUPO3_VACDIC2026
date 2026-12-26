"""Utilidades de texto, sin valores de datos escritos."""
import re
import unicodedata


def normalizar(texto) -> str:
    """minúsculas, sin tildes, sin signos y con espacios simples."""
    base = unicodedata.normalize("NFD", str(texto).strip().lower())
    base = "".join(c for c in base if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", base).strip()


def espacios(texto: str) -> str:
    """Quita espacios en los extremos y repetidos (incluidos los no separables)."""
    return re.sub(r"\s+", " ", str(texto).replace("\u00a0", " ")).strip()


def clave_texto(texto) -> str:
    """Para comparar valores como correos: minúsculas, sin tildes y espacios simples (conserva signos)."""
    base = unicodedata.normalize("NFD", espacios(texto).lower())
    return "".join(c for c in base if unicodedata.category(c) != "Mn")
