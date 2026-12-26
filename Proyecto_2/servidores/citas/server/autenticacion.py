"""Capa 2 del contrato (docs/contratos.md, sección 2): valida el token y el Origin.

Un token malo (falta, alterado, vencido, otro algoritmo, rol desconocido) recibe 401 con
`WWW-Authenticate: Bearer`. El rol, el cliente y la sucursal salen SOLO del token: ninguna tool
los recibe como argumento de confianza. Nunca se escribe el token en bitácoras; solo `sub` y `rol`.
"""
import contextvars
import json
import logging
import os
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import jwt

from .errores import ErrorTool

ROLES = {"cliente", "farmaceutico", "gerente"}
DURACION_MAXIMA = 300
TOLERANCIA = 30
LARGO_MINIMO_SECRETO = 32

registro = logging.getLogger("citas.acceso")


@dataclass(frozen=True)
class Identidad:
    sub: str
    rol: str
    cliente_id: int | None = None
    sucursal_id: int | None = None


identidad = contextvars.ContextVar("identidad", default=None)


class TokenInvalido(Exception):
    pass


def identidad_actual() -> Identidad:
    actual = identidad.get()
    if actual is None:
        raise ErrorTool("PERMISO_DENEGADO", "No hay una sesión autenticada.")
    return actual


def secreto_desde_entorno() -> str:
    secreto = os.environ.get("JWT_SECRETO", "")
    if len(secreto) < LARGO_MINIMO_SECRETO:
        raise RuntimeError("JWT_SECRETO falta o tiene menos de 32 caracteres.")
    return secreto


def verificar(token: str, secreto: str) -> dict:
    try:
        claims = jwt.decode(
            token,
            secreto,
            algorithms=["HS256"],
            leeway=TOLERANCIA,
            options={"require": ["exp", "sub", "rol"]},
        )
    except jwt.PyJWTError as error:
        raise TokenInvalido(type(error).__name__) from None
    if claims["rol"] not in ROLES:
        raise TokenInvalido("rol desconocido")
    if claims["exp"] - time.time() > DURACION_MAXIMA + TOLERANCIA:
        raise TokenInvalido("vigencia mayor a 5 minutos")
    return claims


def _entero(valor):
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor > 0 else None


def identidad_desde_claims(claims: dict) -> Identidad:
    """Falla con ErrorTool si el token no trae lo que su rol necesita en Citas."""
    rol = claims["rol"]
    cliente, sucursal = _entero(claims.get("cliente_id")), _entero(claims.get("sucursal_id"))
    if rol == "cliente" and cliente is None:
        raise ErrorTool("PERMISO_DENEGADO", "El token de cliente no trae cliente_id.")
    if rol == "farmaceutico" and sucursal is None:
        raise ErrorTool("PERMISO_DENEGADO", "El token de farmacéutico no trae sucursal_id.")
    return Identidad(
        sub=str(claims["sub"]),
        rol=rol,
        cliente_id=cliente if rol == "cliente" else None,
        sucursal_id=sucursal if rol == "farmaceutico" else None,
    )


def cliente_efectivo(ident: Identidad, cliente_id_argumento) -> int:
    """Cliente al que pertenece la cita: el del token si es cliente; el argumento solo para el farmacéutico."""
    if ident.rol == "cliente":
        return ident.cliente_id           # cualquier cliente_id que llegue como argumento se ignora
    if ident.rol == "farmaceutico":
        valor = _entero(cliente_id_argumento)
        if valor is None:
            raise ErrorTool("ARGUMENTO_INVALIDO", "El farmacéutico debe indicar el cliente_id (entero positivo).")
        return valor
    raise ErrorTool("PERMISO_DENEGADO", "El rol gerente es de solo lectura en Citas.")


def _origenes_permitidos() -> set[str]:
    crudo = os.environ.get("ORIGENES_PERMITIDOS", "")
    return {o.strip() for o in crudo.split(",") if o.strip()}


class ProteccionToken:
    """Envoltura ASGI: todo lo que no pase estas comprobaciones nunca llega a las tools."""

    def __init__(self, app, secreto: str):
        self.app = app
        self.secreto = secreto

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cabeceras = {k.decode().lower(): v.decode() for k, v in scope["headers"]}

        origen = cabeceras.get("origin")
        if origen and origen not in _origenes_permitidos():
            if urlparse(origen).netloc != cabeceras.get("host", ""):
                await self._responder(send, 403, "PERMISO_DENEGADO", "Origen no permitido.")
                return

        esquema, _, token = cabeceras.get("authorization", "").partition(" ")
        if esquema.lower() != "bearer" or not token.strip():
            await self._responder(send, 401, "PERMISO_DENEGADO", "Falta el token.", bearer=True)
            return
        try:
            claims = verificar(token.strip(), self.secreto)
        except TokenInvalido:
            await self._responder(send, 401, "PERMISO_DENEGADO", "Token inválido.", bearer=True)
            return
        try:
            quien = identidad_desde_claims(claims)
        except ErrorTool as error:
            registro.info("rechazado sub=%s rol=%s", claims.get("sub"), claims["rol"])
            await self._responder(send, 403, error.codigo, error.mensaje)
            return

        registro.info("acceso sub=%s rol=%s", quien.sub, quien.rol)
        marca = identidad.set(quien)
        try:
            await self.app(scope, receive, send)
        finally:
            identidad.reset(marca)

    @staticmethod
    async def _responder(send, estado, codigo, mensaje, bearer=False):
        cuerpo = json.dumps({"codigo": codigo, "mensaje": mensaje}, ensure_ascii=False).encode()
        cabeceras = [(b"content-type", b"application/json"), (b"content-length", str(len(cuerpo)).encode())]
        if bearer:
            cabeceras.append((b"www-authenticate", b"Bearer"))
        await send({"type": "http.response.start", "status": estado, "headers": cabeceras})
        await send({"type": "http.response.body", "body": cuerpo})
