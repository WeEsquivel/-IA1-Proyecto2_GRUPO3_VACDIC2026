import base64
import json
import time

import httpx
import jwt

from conftest import SECRETO, token

CUERPO = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
CABECERAS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def pedir(url, jwt_token=None, extra=None):
    cabeceras = dict(CABECERAS, **(extra or {}))
    if jwt_token:
        cabeceras["Authorization"] = f"Bearer {jwt_token}"
    return httpx.post(url, json=CUERPO, headers=cabeceras)


def test_sin_token_da_401(url_medicina):
    r = pedir(url_medicina)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_token_alterado_da_401(url_medicina):
    cabecera, cuerpo, firma = token().split(".")
    alterado = f"{cabecera}.{cuerpo}.{firma[:-2]}xx"
    assert pedir(url_medicina, alterado).status_code == 401


def test_token_con_otro_secreto_da_401(url_medicina):
    ahora = int(time.time())
    falso = jwt.encode({"sub": "x", "rol": "gerente", "exp": ahora + 60}, "x" * 40, algorithm="HS256")
    assert pedir(url_medicina, falso).status_code == 401


def test_token_vencido_da_401(url_medicina):
    assert pedir(url_medicina, token(minutos=-5)).status_code == 401


def test_token_algoritmo_none_da_401(url_medicina):
    def b64(datos):
        return base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b"=").decode()

    cuerpo = {"sub": "x", "rol": "gerente", "exp": int(time.time()) + 60}
    sin_firma = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(cuerpo)}."
    assert pedir(url_medicina, sin_firma).status_code == 401


def test_token_con_otro_algoritmo_da_401(url_medicina):
    ahora = int(time.time())
    hs512 = jwt.encode({"sub": "x", "rol": "gerente", "exp": ahora + 60}, SECRETO, algorithm="HS512")
    assert pedir(url_medicina, hs512).status_code == 401


def test_rol_desconocido_da_401(url_medicina):
    assert pedir(url_medicina, token(rol="administrador")).status_code == 401


def test_vigencia_mayor_a_cinco_minutos_da_401(url_medicina):
    assert pedir(url_medicina, token(minutos=60)).status_code == 401


def test_cliente_no_usa_medicina(url_medicina):
    assert pedir(url_medicina, token(rol="cliente")).status_code == 403


def test_origen_ajeno_se_rechaza(url_medicina):
    r = pedir(url_medicina, token(), {"Origin": "http://sitio-ajeno.example"})
    assert r.status_code == 403


def test_farmaceutico_y_gerente_pasan(url_medicina):
    for rol in ("farmaceutico", "gerente"):
        assert pedir(url_medicina, token(rol=rol)).status_code == 200
