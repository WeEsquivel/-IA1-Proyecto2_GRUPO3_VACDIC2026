import re
import unicodedata


def normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFD", str(texto).strip().lower())
    base = "".join(c for c in base if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", base).strip()
