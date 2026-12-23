import bcrypt
import pytest

from app.auth import (ErrorAutenticacion, FilaUsuario, Sesion, autenticar, buscador_por_defecto,
                      crear_buscador_demo, verificar_clave)


def hash_pg(clave: str) -> str:
    """Mismo formato que crypt(clave, gen_salt('bf')) de PostgreSQL: prefijo $2a$ y costo 6."""
    return bcrypt.hashpw(clave.encode(), bcrypt.gensalt(rounds=6, prefix=b"2a")).decode()


CLAVE = "Clave-de-prueba-1"
FILAS = {
    "cliente15": FilaUsuario("cliente15", hash_pg(CLAVE), "cliente", 15, None),
    "farm.zona1": FilaUsuario("farm.zona1", hash_pg(CLAVE), "farmaceutico", None, 1),
    "gerente": FilaUsuario("gerente", hash_pg(CLAVE), "gerente", None, None),
    "raro": FilaUsuario("raro", hash_pg(CLAVE), "superusuario", None, None),
}
buscar = FILAS.get


def test_hash_de_postgres_se_verifica():
    assert verificar_clave(CLAVE, FILAS["gerente"].hash_contrasena)
    assert not verificar_clave("otra", FILAS["gerente"].hash_contrasena)


def test_hash_mal_formado_no_rompe():
    assert not verificar_clave(CLAVE, "esto-no-es-un-hash")


def test_cliente_con_su_id():
    assert autenticar("cliente15", CLAVE, buscar) == Sesion("cliente15", "cliente", 15, None)


def test_farmaceutico_con_su_sucursal():
    assert autenticar("farm.zona1", CLAVE, buscar) == Sesion("farm.zona1", "farmaceutico", None, 1)


def test_gerente():
    assert autenticar("gerente", CLAVE, buscar).rol == "gerente"


def test_clave_incorrecta_y_usuario_inexistente_dan_lo_mismo():
    assert autenticar("gerente", "mala", buscar) is None
    assert autenticar("no_existe", CLAVE, buscar) is None


def test_rol_fuera_del_contrato_se_rechaza():
    assert autenticar("raro", CLAVE, buscar) is None


@pytest.mark.parametrize("usuario,clave", [("", CLAVE), ("gerente", ""), ("g" * 65, CLAVE), ("gerente", "x" * 73)])
def test_entradas_invalidas(usuario, clave):
    assert autenticar(usuario, clave, buscar) is None


def test_se_ignoran_espacios_alrededor_del_usuario():
    assert autenticar("  gerente  ", CLAVE, buscar) is not None


def test_falla_la_base_de_cuentas():
    def caida(_):
        raise ErrorAutenticacion("sin conexión")
    with pytest.raises(ErrorAutenticacion):
        autenticar("gerente", CLAVE, caida)


def test_modo_demo(monkeypatch):
    monkeypatch.setenv("AUTH_MODO", "demo")
    monkeypatch.setenv("AUTH_DEMO_CLAVE", "demo-clave-123")
    s = autenticar("farm.zona10", "demo-clave-123")
    assert s == Sesion("farm.zona10", "farmaceutico", None, 2)
    assert autenticar("farm.zona10", "otra-clave") is None


def test_modo_demo_exige_clave(monkeypatch):
    monkeypatch.setenv("AUTH_MODO", "demo")
    monkeypatch.delenv("AUTH_DEMO_CLAVE", raising=False)
    with pytest.raises(ErrorAutenticacion):
        buscador_por_defecto()


def test_modo_invalido(monkeypatch):
    monkeypatch.setenv("AUTH_MODO", "otro")
    with pytest.raises(ErrorAutenticacion):
        buscador_por_defecto()


def test_el_modo_bd_sin_contrasena_da_un_error_claro(monkeypatch):
    monkeypatch.delenv("AUTH_MODO", raising=False)
    monkeypatch.delenv("ROBOTIN_AUTH_PASSWORD", raising=False)
    with pytest.raises(ErrorAutenticacion, match="ROBOTIN_AUTH_PASSWORD"):
        autenticar("gerente", CLAVE)


def test_cuentas_demo_tienen_los_roles_esperados():
    b = crear_buscador_demo("demo-clave-123")
    assert b("cliente15").rol == "cliente" and b("cliente15").cliente_id == 15
    assert b("farm.zona1").sucursal_id == 1
    assert b("gerente").rol == "gerente"
    assert b("nadie") is None
