import time

import jwt
import pytest

from app.auth import Sesion
from app.tokens import ErrorToken, TokenDeSesion, firmar_token

SECRETO = "s" * 40
CLIENTE = Sesion("cliente15", "cliente", cliente_id=15)
FARMACEUTICO = Sesion("farm.zona1", "farmaceutico", sucursal_id=1)
GERENTE = Sesion("gerente", "gerente")


def decodificar(token):
    return jwt.decode(token, SECRETO, algorithms=["HS256"])


def test_claims_del_cliente():
    c = decodificar(firmar_token(CLIENTE, secreto=SECRETO))
    assert (c["sub"], c["rol"], c["cliente_id"]) == ("cliente15", "cliente", 15)
    assert "sucursal_id" not in c


def test_claims_del_farmaceutico():
    c = decodificar(firmar_token(FARMACEUTICO, secreto=SECRETO))
    assert (c["rol"], c["sucursal_id"]) == ("farmaceutico", 1)
    assert "cliente_id" not in c


def test_claims_del_gerente():
    c = decodificar(firmar_token(GERENTE, secreto=SECRETO))
    assert c["rol"] == "gerente"
    assert "cliente_id" not in c and "sucursal_id" not in c


def test_vigencia_de_5_minutos_por_defecto():
    ahora = 1_800_000_000
    token = firmar_token(GERENTE, secreto=SECRETO, ahora=ahora)
    c = jwt.decode(token, SECRETO, algorithms=["HS256"], options={"verify_exp": False})
    assert c["exp"] == ahora + 300


def test_no_lleva_iat_para_evitar_problemas_de_reloj():
    assert "iat" not in decodificar(firmar_token(GERENTE, secreto=SECRETO))


def test_vigencia_mayor_a_5_minutos_se_rechaza():
    with pytest.raises(ErrorToken):
        firmar_token(GERENTE, minutos=6, secreto=SECRETO)
    with pytest.raises(ErrorToken):
        firmar_token(GERENTE, minutos=0, secreto=SECRETO)


def test_secreto_corto_o_ausente(monkeypatch):
    monkeypatch.delenv("JWT_SECRETO", raising=False)
    with pytest.raises(ErrorToken):
        firmar_token(GERENTE)
    with pytest.raises(ErrorToken):
        firmar_token(GERENTE, secreto="corto")


def test_otro_secreto_no_verifica():
    token = firmar_token(GERENTE, secreto=SECRETO)
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, "x" * 40, algorithms=["HS256"])


def test_un_token_sin_firma_no_es_valido():
    sin_firma = jwt.encode({"sub": "gerente", "rol": "gerente", "exp": int(time.time()) + 60}, None, algorithm="none")
    with pytest.raises(jwt.InvalidAlgorithmError):
        jwt.decode(sin_firma, SECRETO, algorithms=["HS256"])


def test_token_vencido():
    token = firmar_token(GERENTE, secreto=SECRETO, ahora=time.time() - 3600)
    with pytest.raises(jwt.ExpiredSignatureError):
        decodificar(token)


def test_token_de_sesion_renueva_antes_de_vencer(monkeypatch):
    monkeypatch.setenv("JWT_SECRETO", SECRETO)
    reloj = {"t": 1_800_000_000.0}
    ts = TokenDeSesion(GERENTE, margen_s=60, reloj=lambda: reloj["t"])
    t1 = ts.obtener()
    assert ts.obtener() == t1 and ts.renovaciones == 1          # sigue vigente: no renueva
    reloj["t"] += 300 - 59                                        # quedan 59 s: dentro del margen
    t2 = ts.obtener()
    assert t2 != t1 and ts.renovaciones == 2
    exp = jwt.decode(t2, SECRETO, algorithms=["HS256"], options={"verify_exp": False})["exp"]
    assert exp == int(reloj["t"]) + 300
