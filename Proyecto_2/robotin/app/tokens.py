"""Firma de tokens de sesión (JWT HS256) según docs/contratos.md, sección 2."""
import os
import time

import jwt

MAX_MINUTOS = 5          # contrato: vigencia de 5 minutos como máximo
LONGITUD_MIN_SECRETO = 32


class ErrorToken(Exception):
    """No se puede firmar un token (secreto ausente o corto, vigencia inválida)."""


def _secreto(secreto: str | None) -> str:
    s = secreto if secreto is not None else os.getenv("JWT_SECRETO", "")
    if len(s) < LONGITUD_MIN_SECRETO:
        raise ErrorToken(
            f"JWT_SECRETO debe tener al menos {LONGITUD_MIN_SECRETO} caracteres (defínelo en .env)."
        )
    return s


def _minutos(minutos: int | None) -> int:
    m = minutos if minutos is not None else int(os.getenv("JWT_EXPIRA_MINUTOS") or MAX_MINUTOS)
    if not 1 <= m <= MAX_MINUTOS:
        raise ErrorToken(f"La vigencia del token debe estar entre 1 y {MAX_MINUTOS} minutos (recibido {m}).")
    return m


def claims_de(sesion, minutos: int, ahora: float) -> dict:
    """Claims del contrato: sub, rol, cliente_id (solo cliente), sucursal_id (solo farmacéutico) y exp.

    No se incluye `iat` (es opcional en el contrato): algunas librerías rechazan un token cuyo `iat`
    está en el futuro, y los relojes de las cuatro computadoras no están perfectamente sincronizados.
    """
    claims = {"sub": sesion.usuario, "rol": sesion.rol, "exp": int(ahora) + minutos * 60}
    if sesion.rol == "cliente":
        claims["cliente_id"] = sesion.cliente_id
    if sesion.rol == "farmaceutico":
        claims["sucursal_id"] = sesion.sucursal_id
    return claims


def firmar_token(sesion, minutos: int | None = None, secreto: str | None = None,
                 ahora: float | None = None) -> str:
    return jwt.encode(
        claims_de(sesion, _minutos(minutos), time.time() if ahora is None else ahora),
        _secreto(secreto), algorithm="HS256",
    )


class TokenDeSesion:
    """Entrega siempre un token vigente: lo renueva cuando le queda poco para vencer."""

    def __init__(self, sesion, minutos: int | None = None, margen_s: int = 60, reloj=time.time):
        self._sesion, self._minutos, self._margen, self._reloj = sesion, minutos, margen_s, reloj
        self._token: str | None = None
        self._vence = 0.0
        self.renovaciones = 0

    def obtener(self) -> str:
        ahora = self._reloj()
        if self._token is None or ahora >= self._vence - self._margen:
            self._token = firmar_token(self._sesion, self._minutos, ahora=ahora)
            self._vence = ahora + _minutos(self._minutos) * 60
            self.renovaciones += 1
        return self._token
