"""Lectura y validación de roles.yaml y servers.yaml."""
import os
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent          # Proyecto_2/robotin
ROLES_VALIDOS = ("cliente", "farmaceutico", "gerente")
ETIQUETAS_ROL = {"cliente": "Cliente", "farmaceutico": "Farmacéutico", "gerente": "Gerente"}


class ErrorConfiguracion(Exception):
    """Un archivo de configuración falta o tiene un formato inválido."""


def _leer_yaml(ruta: Path) -> dict:
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = yaml.safe_load(f)
    except FileNotFoundError as e:
        raise ErrorConfiguracion(f"No existe el archivo de configuración: {ruta}") from e
    except yaml.YAMLError as e:
        raise ErrorConfiguracion(f"YAML inválido en {ruta}: {e}") from e
    if not isinstance(datos, dict):
        raise ErrorConfiguracion(f"{ruta} debe ser un mapa YAML.")
    return datos


def _ruta_servidores() -> Path:
    """config/servers.yaml, o el archivo indicado en SERVERS_YAML (relativo a Proyecto_2/robotin)."""
    indicada = os.getenv("SERVERS_YAML")
    if not indicada:
        return RAIZ / "config" / "servers.yaml"
    ruta = Path(indicada)
    return ruta if ruta.is_absolute() else RAIZ / ruta


def cargar_servidores(ruta: Path | None = None) -> dict:
    """Devuelve {'servidores': {clave: {url, nombre}}, 'tiempos': {...}}."""
    datos = _leer_yaml(ruta or _ruta_servidores())
    servidores = datos.get("servidores")
    if not isinstance(servidores, dict) or not servidores:
        raise ErrorConfiguracion("servers.yaml necesita la sección 'servidores'.")
    for clave, s in servidores.items():
        if not isinstance(s, dict) or not s.get("url") or not s.get("nombre"):
            raise ErrorConfiguracion(f"El servidor '{clave}' necesita 'url' y 'nombre'.")
    tiempos = {"conexion_s": 3, "llamada_s": 30, **(datos.get("tiempos") or {})}
    return {"servidores": servidores, "tiempos": tiempos}


def cargar_roles(ruta: Path | None = None, servidores: dict | None = None) -> dict:
    """Devuelve {rol: {tarjeta: [tools]}} y valida roles, tarjetas y nombres de tools."""
    datos = _leer_yaml(ruta or RAIZ / "config" / "roles.yaml")
    claves = set((servidores or cargar_servidores())["servidores"])
    for rol, tarjetas in datos.items():
        if rol not in ROLES_VALIDOS:
            raise ErrorConfiguracion(f"Rol desconocido en roles.yaml: '{rol}'.")
        if not isinstance(tarjetas, dict):
            raise ErrorConfiguracion(f"El rol '{rol}' debe tener un mapa de tarjetas.")
        for tarjeta, tools in tarjetas.items():
            if tarjeta not in claves:
                raise ErrorConfiguracion(f"El rol '{rol}' usa la tarjeta '{tarjeta}', que no está en servers.yaml.")
            if not isinstance(tools, list) or not all(isinstance(t, str) and t for t in tools):
                raise ErrorConfiguracion(f"Las tools de '{rol}/{tarjeta}' deben ser una lista de nombres.")
    faltan = [r for r in ROLES_VALIDOS if r not in datos]
    if faltan:
        raise ErrorConfiguracion(f"Faltan roles en roles.yaml: {', '.join(faltan)}.")
    return datos
