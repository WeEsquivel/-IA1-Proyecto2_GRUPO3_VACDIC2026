import contextvars
import json
import logging
import os
import time
from urllib.parse import urlparse

import jwt

ROLES = {"cliente", "farmaceutico", "gerente"}
ROLES_MEDICINA = {"farmaceutico", "gerente"}
DURACION_MAXIMA = 300
TOLERANCIA = 30
LARGO_MINIMO_SECRETO = 32

registro = logging.getLogger("medicina.acceso")
identidad = contextvars.ContextVar("identidad", default=None)


class TokenInvalido(Exception):
    pass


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


def firmar_servicio(secreto: str, sub: str = "servicio:medicina", rol: str = "farmaceutico") -> str:
    ahora = int(time.time())
    return jwt.encode({"sub": sub, "rol": rol, "iat": ahora, "exp": ahora + DURACION_MAXIMA},
                      secreto, algorithm="HS256")


def _origenes_permitidos() -> set[str]:
    crudo = os.environ.get("ORIGENES_PERMITIDOS", "")
    return {o.strip() for o in crudo.split(",") if o.strip()}


class ProteccionToken:

    def __init__(self, app, secreto: str, roles_permitidos=ROLES_MEDICINA):
        self.app = app
        self.secreto = secreto
        self.roles_permitidos = roles_permitidos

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

        autorizacion = cabeceras.get("authorization", "")
        esquema, _, token = autorizacion.partition(" ")
        if esquema.lower() != "bearer" or not token.strip():
            await self._responder(send, 401, "PERMISO_DENEGADO", "Falta el token.", bearer=True)
            return
        try:
            claims = verificar(token.strip(), self.secreto)
        except TokenInvalido:
            await self._responder(send, 401, "PERMISO_DENEGADO", "Token inválido.", bearer=True)
            return
        if claims["rol"] not in self.roles_permitidos:
            registro.info("rechazado sub=%s rol=%s", claims["sub"], claims["rol"])
            await self._responder(send, 403, "PERMISO_DENEGADO", "El rol no puede usar esta tarjeta.")
            return

        registro.info("acceso sub=%s rol=%s", claims["sub"], claims["rol"])
        marca = identidad.set({"sub": claims["sub"], "rol": claims["rol"]})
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
