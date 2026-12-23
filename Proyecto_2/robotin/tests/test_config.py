import pytest

from app.config import ErrorConfiguracion, cargar_roles, cargar_servidores

TARJETAS = {"medicina", "soporte", "marketing", "base_datos", "citas"}


def test_los_archivos_reales_cargan():
    servidores = cargar_servidores()
    roles = cargar_roles(servidores=servidores)
    assert set(servidores["servidores"]) == TARJETAS
    assert set(roles) == {"cliente", "farmaceutico", "gerente"}


def test_puertos_del_contrato():
    s = cargar_servidores()["servidores"]
    for clave, puerto in {"medicina": 8001, "soporte": 8002, "marketing": 8003, "base_datos": 8004, "citas": 8005}.items():
        assert s[clave]["url"].endswith(f":{puerto}/mcp")


def test_el_cliente_no_ve_medicina_y_solo_una_tool_de_marketing():
    roles = cargar_roles()
    assert "medicina" not in roles["cliente"]
    assert roles["cliente"]["marketing"] == ["productos_relacionados"]
    assert roles["farmaceutico"]["marketing"] == ["productos_relacionados"]


def test_el_gerente_ve_las_cinco_tarjetas_y_las_8_tools_de_marketing():
    g = cargar_roles()["gerente"]
    assert set(g) == TARJETAS
    assert len(g["marketing"]) == 8


def test_permisos_de_tools_que_modifican_datos():
    roles = cargar_roles()
    assert "reindexar_catalogo" in roles["gerente"]["soporte"]
    assert "reindexar_catalogo" not in roles["cliente"]["soporte"]
    assert "reindexar_catalogo" not in roles["farmaceutico"]["soporte"]
    assert "registrar_asistencia" in roles["farmaceutico"]["citas"]
    assert "registrar_asistencia" not in roles["cliente"]["citas"]
    assert "agendar_cita" not in roles["gerente"]["citas"]       # el gerente solo lee citas
    assert "explicar_consulta" in roles["gerente"]["base_datos"]
    assert "explicar_consulta" not in roles["cliente"]["base_datos"]


def test_no_hay_tools_repetidas_dentro_de_una_tarjeta():
    for rol, tarjetas in cargar_roles().items():
        for tarjeta, tools in tarjetas.items():
            assert len(tools) == len(set(tools)), f"{rol}/{tarjeta}"


def test_rol_desconocido(tmp_path):
    f = tmp_path / "roles.yaml"
    f.write_text("superusuario:\n  citas: [mis_citas]\n", encoding="utf-8")
    with pytest.raises(ErrorConfiguracion, match="Rol desconocido"):
        cargar_roles(f)


def test_tarjeta_que_no_esta_en_servers(tmp_path):
    f = tmp_path / "roles.yaml"
    f.write_text("cliente:\n  tienda: [x]\nfarmaceutico: {}\ngerente: {}\n", encoding="utf-8")
    with pytest.raises(ErrorConfiguracion, match="no está en servers.yaml"):
        cargar_roles(f)


def test_faltan_roles(tmp_path):
    f = tmp_path / "roles.yaml"
    f.write_text("cliente:\n  citas: [mis_citas]\n", encoding="utf-8")
    with pytest.raises(ErrorConfiguracion, match="Faltan roles"):
        cargar_roles(f)


def test_archivo_inexistente(tmp_path):
    with pytest.raises(ErrorConfiguracion):
        cargar_servidores(tmp_path / "no_existe.yaml")
