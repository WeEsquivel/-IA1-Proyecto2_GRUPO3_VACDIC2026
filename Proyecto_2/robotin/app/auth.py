"""Inicio de sesión de Robotín.

Lee la cuenta de la tabla usuario_app de la base de la farmacia con el usuario
robotin_auth (solo SELECT sobre esa tabla) y verifica la contraseña con bcrypt.

AUTH_MODO=bd    (por defecto) consulta la base de la farmacia.
AUTH_MODO=demo  cuentas de práctica en memoria para desarrollar sin base de datos;
                su contraseña sale de AUTH_DEMO_CLAVE (en .env, nunca en el repositorio).
"""
import os
from dataclasses import dataclass
from typing import Callable

import bcrypt

from app.config import ROLES_VALIDOS

LONGITUD_MAX_USUARIO = 64
BYTES_MAX_CLAVE = 72     # límite de bcrypt


class ErrorAutenticacion(Exception):
    """No se pudo consultar el servicio de cuentas (distinto de credenciales incorrectas)."""


@dataclass(frozen=True)
class Sesion:
    usuario: str
    rol: str
    cliente_id: int | None = None
    sucursal_id: int | None = None


@dataclass(frozen=True)
class FilaUsuario:
    usuario: str
    hash_contrasena: str
    rol: str
    cliente_id: int | None
    sucursal_id: int | None


# Hash de relleno: se verifica aunque el usuario no exista, para que el tiempo de
# respuesta no delate qué cuentas existen.
_HASH_FALSO = bcrypt.hashpw(b"relleno", bcrypt.gensalt(rounds=6))


def verificar_clave(clave: str, hash_guardado: str) -> bool:
    try:
        return bcrypt.checkpw(clave.encode("utf-8"), hash_guardado.encode("utf-8"))
    except ValueError:        # hash mal formado
        return False


def buscar_en_bd(usuario: str) -> FilaUsuario | None:
    """Consulta usuario_app con robotin_auth. Las credenciales salen de variables de entorno."""
    try:
        import psycopg
        with psycopg.connect(
            host=os.getenv("FARMACIA_DB_HOST", "localhost"),
            port=int(os.getenv("FARMACIA_DB_PUERTO") or 5432),
            dbname=os.getenv("FARMACIA_DB_NOMBRE", "farmacia"),
            user="robotin_auth",
            password=os.environ["ROBOTIN_AUTH_PASSWORD"],
            connect_timeout=5,
        ) as con:
            fila = con.execute(
                "SELECT usuario, hash_contrasena, rol, cliente_id, sucursal_id "
                "FROM usuario_app WHERE usuario = %s",
                (usuario,),
            ).fetchone()
    except KeyError as e:
        raise ErrorAutenticacion("Falta ROBOTIN_AUTH_PASSWORD en el entorno (.env).") from e
    except Exception as e:     # conexión rechazada, tiempo agotado, tabla inexistente...
        raise ErrorAutenticacion(f"No se pudo consultar la base de cuentas ({type(e).__name__}).") from e
    return FilaUsuario(*fila) if fila else None


def crear_buscador_demo(clave_demo: str) -> Callable[[str], FilaUsuario | None]:
    """Cuentas de práctica con los mismos nombres de la base de ejemplo del auxiliar."""
    h = bcrypt.hashpw(clave_demo.encode("utf-8"), bcrypt.gensalt(rounds=6)).decode()
    cuentas = {
        "cliente15": FilaUsuario("cliente15", h, "cliente", 15, None),
        "cliente27": FilaUsuario("cliente27", h, "cliente", 27, None),
        "farm.zona1": FilaUsuario("farm.zona1", h, "farmaceutico", None, 1),
        "farm.zona10": FilaUsuario("farm.zona10", h, "farmaceutico", None, 2),
        "gerente": FilaUsuario("gerente", h, "gerente", None, None),
    }
    return cuentas.get


def buscador_por_defecto() -> Callable[[str], FilaUsuario | None]:
    modo = (os.getenv("AUTH_MODO") or "bd").strip().lower()
    if modo == "demo":
        clave = os.getenv("AUTH_DEMO_CLAVE", "")
        if len(clave) < 8:
            raise ErrorAutenticacion("AUTH_MODO=demo necesita AUTH_DEMO_CLAVE (mínimo 8 caracteres) en .env.")
        return crear_buscador_demo(clave)
    if modo != "bd":
        raise ErrorAutenticacion(f"AUTH_MODO inválido: '{modo}'. Opciones: bd, demo.")
    return buscar_en_bd


def autenticar(usuario: str, clave: str,
               buscar: Callable[[str], FilaUsuario | None] | None = None) -> Sesion | None:
    """Devuelve la Sesion si las credenciales son correctas, o None si no lo son.

    Lanza ErrorAutenticacion solo si el servicio de cuentas no responde.
    """
    usuario = (usuario or "").strip()
    clave = clave or ""
    if (not usuario or len(usuario) > LONGITUD_MAX_USUARIO
            or not clave or len(clave.encode("utf-8")) > BYTES_MAX_CLAVE):
        return None

    fila = (buscar or buscador_por_defecto())(usuario)
    hash_a_verificar = fila.hash_contrasena if fila else _HASH_FALSO.decode()
    correcta = verificar_clave(clave, hash_a_verificar)
    if not fila or not correcta or fila.rol not in ROLES_VALIDOS:
        return None
    return Sesion(fila.usuario, fila.rol, fila.cliente_id, fila.sucursal_id)
