import base64
import json
import time

import jwt
import pytest

from server.autenticacion import (Identidad, TokenInvalido, cliente_efectivo, identidad_desde_claims,
                                  verificar)
from server.errores import ErrorTool

from .conftest import SECRETO, peticion, token


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


def test_token_valido_entra(url_sin_base):
    r = peticion(url_sin_base, bearer(token()))
    assert r.status_code == 200


def test_sin_token_es_401_con_www_authenticate(url_sin_base):
    r = peticion(url_sin_base)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_token_alterado_es_401(url_sin_base):
    t = token()
    cabecera, cuerpo, firma = t.split(".")
    otro = base64.urlsafe_b64encode(json.dumps({"sub": "x", "rol": "gerente", "exp": int(time.time()) + 60}).encode()).rstrip(b"=").decode()
    r = peticion(url_sin_base, bearer(f"{cabecera}.{otro}.{firma}"))
    assert r.status_code == 401


def test_token_firmado_con_otro_secreto_es_401(url_sin_base):
    r = peticion(url_sin_base, bearer(token(secreto="otro" * 12)))
    assert r.status_code == 401


def test_token_vencido_es_401(url_sin_base):
    r = peticion(url_sin_base, bearer(token(minutos=-5)))
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_token_sin_exp_es_401(url_sin_base):
    t = jwt.encode({"sub": "x", "rol": "cliente", "cliente_id": 1}, SECRETO, algorithm="HS256")
    assert peticion(url_sin_base, bearer(t)).status_code == 401


def test_alg_none_es_401(url_sin_base):
    t = jwt.encode({"sub": "x", "rol": "gerente", "exp": int(time.time()) + 60}, None, algorithm="none")
    assert peticion(url_sin_base, bearer(t)).status_code == 401


def test_rol_desconocido_es_401(url_sin_base):
    assert peticion(url_sin_base, bearer(token(rol="administrador"))).status_code == 401
    assert peticion(url_sin_base, bearer(token(rol="farmacéutico", sucursal_id=1))).status_code == 401


def test_vigencia_mayor_a_cinco_minutos_es_401(url_sin_base):
    assert peticion(url_sin_base, bearer(token(minutos=60))).status_code == 401


def test_esquema_distinto_de_bearer_es_401(url_sin_base):
    assert peticion(url_sin_base, {"Authorization": f"Basic {token()}"}).status_code == 401


def test_origin_ajeno_es_403(url_sin_base):
    r = peticion(url_sin_base, {**bearer(token()), "Origin": "https://sitio-malo.example"})
    assert r.status_code == 403


def test_origin_de_la_lista_permitida_entra(url_sin_base, monkeypatch):
    monkeypatch.setenv("ORIGENES_PERMITIDOS", "https://panel.example")
    r = peticion(url_sin_base, {**bearer(token()), "Origin": "https://panel.example"})
    assert r.status_code == 200


def test_cliente_sin_cliente_id_en_el_token_es_403(url_sin_base):
    t = jwt.encode({"sub": "x", "rol": "cliente", "exp": int(time.time()) + 60}, SECRETO, algorithm="HS256")
    assert peticion(url_sin_base, bearer(t)).status_code == 403


def test_farmaceutico_sin_sucursal_en_el_token_es_403(url_sin_base):
    t = jwt.encode({"sub": "x", "rol": "farmaceutico", "exp": int(time.time()) + 60}, SECRETO, algorithm="HS256")
    assert peticion(url_sin_base, bearer(t)).status_code == 403


def test_verificar_acepta_hasta_treinta_segundos_de_tolerancia():
    verificar(token(minutos=-0.2), SECRETO)           # venció hace 12 s: dentro de la tolerancia
    with pytest.raises(TokenInvalido):
        verificar(token(minutos=-1), SECRETO)


def test_identidad_cliente_ignora_sucursal_y_farmaceutico_ignora_cliente():
    c = identidad_desde_claims({"sub": "a", "rol": "cliente", "cliente_id": 7, "sucursal_id": 2})
    f = identidad_desde_claims({"sub": "b", "rol": "farmaceutico", "sucursal_id": 2, "cliente_id": 7})
    assert (c.cliente_id, c.sucursal_id) == (7, None)
    assert (f.cliente_id, f.sucursal_id) == (None, 2)


def test_rol_cliente_ignora_cualquier_cliente_id_de_argumento():
    ident = Identidad(sub="a", rol="cliente", cliente_id=7)
    assert cliente_efectivo(ident, 999) == 7
    assert cliente_efectivo(ident, None) == 7


def test_farmaceutico_debe_indicar_cliente_y_gerente_no_agenda():
    f = Identidad(sub="b", rol="farmaceutico", sucursal_id=2)
    assert cliente_efectivo(f, 5) == 5
    with pytest.raises(ErrorTool) as e:
        cliente_efectivo(f, None)
    assert e.value.codigo == "ARGUMENTO_INVALIDO"
    with pytest.raises(ErrorTool) as e:
        cliente_efectivo(Identidad(sub="g", rol="gerente"), 5)
    assert e.value.codigo == "PERMISO_DENEGADO"


def test_el_token_no_se_escribe_en_la_bitacora(url_sin_base, caplog):
    caplog.set_level("INFO")
    t = token(sub="usuario:secreto-no")
    peticion(url_sin_base, bearer(t))
    assert t not in caplog.text
