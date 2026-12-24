"""Bitácora de Robotín (issue #43): un archivo JSON Lines con fecha, usuario, rol, tipo, tool y error.

- Nunca guarda contraseñas ni tokens: cualquier JWT que aparezca en un texto se reemplaza por [token].
- Si no se puede escribir (disco lleno, permisos), Robotín sigue funcionando: la bitácora nunca rompe la app.
- Ubicación: BITACORA_RUTA (por defecto logs/bitacora.jsonl, relativo a Proyecto_2/robotin; esa carpeta no se sube a Git).
"""
import json
import os
import re
import sys
import threading
from datetime import datetime
from pathlib import Path

from app.config import RAIZ

MAX_TEXTO = 500
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
_candado = threading.Lock()


def ruta() -> Path:
    indicada = os.getenv("BITACORA_RUTA")
    if not indicada:
        return RAIZ / "logs" / "bitacora.jsonl"
    p = Path(indicada)
    return p if p.is_absolute() else RAIZ / p


def limpiar(texto) -> str:
    texto = _JWT.sub("[token]", str(texto))
    return texto if len(texto) <= MAX_TEXTO else texto[:MAX_TEXTO] + "…"


def registrar(tipo: str, detalle: str = "", *, usuario: str | None = None, rol: str | None = None,
              tool: str | None = None, tarjeta: str | None = None, error: bool = False, ms: float | None = None) -> None:
    entrada = {
        "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
        "usuario": usuario, "rol": rol, "tipo": tipo, "tarjeta": tarjeta, "tool": tool,
        "detalle": limpiar(detalle), "error": bool(error), "ms": None if ms is None else round(ms),
    }
    try:
        destino = ruta()
        destino.parent.mkdir(parents=True, exist_ok=True)
        with _candado, open(destino, "a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"[bitácora] no se pudo escribir: {e}", file=sys.stderr)


def leer(usuario: str | None = None, ultimos: int = 200) -> list[dict]:
    """Últimas entradas (las más recientes primero). Con `usuario`, solo las de esa persona."""
    try:
        with open(ruta(), encoding="utf-8") as f:
            lineas = f.readlines()
    except OSError:
        return []
    entradas = []
    for linea in reversed(lineas):
        try:
            e = json.loads(linea)
        except ValueError:
            continue
        if usuario is None or e.get("usuario") == usuario:
            entradas.append(e)
            if len(entradas) >= ultimos:
                break
    return entradas
