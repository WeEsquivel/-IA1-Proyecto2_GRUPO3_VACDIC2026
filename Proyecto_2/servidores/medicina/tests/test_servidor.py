import json
from urllib.parse import quote

import pytest
from mcp import ClientSession
from conftest import INVENTARIO, llamar, peticiones_bd, token


def datos(resultado):
    return json.loads(resultado.content[0].text)


def llamar_tool(url, nombre, argumentos, jwt_token=None):
    return llamar(url, lambda s: s.call_tool(nombre, argumentos), jwt_token)


PACIENTE = {"edad": 30, "peso_kg": 62.0, "embarazo": False}


def test_lista_las_cinco_tools(url_medicina):
    herramientas = llamar(url_medicina, lambda s: s.list_tools())
    assert {t.name for t in herramientas.tools} == {
        "diagnosticar", "recomendar_medicamento", "verificar_interacciones",
        "revisar_existencias", "sugerir_alternativa",
    }


def test_lista_resources_y_prompts(url_medicina):
    recursos = llamar(url_medicina, lambda s: s.list_resources())
    plantillas = llamar(url_medicina, lambda s: s.list_resource_templates())
    prompts = llamar(url_medicina, lambda s: s.list_prompts())
    assert {str(r.uri) for r in recursos.resources} == {"medicina://enfermedades", "medicina://signos-alarma"}
    assert {t.uriTemplate for t in plantillas.resourceTemplates} == {"medicina://medicamentos/{principio_activo}"}
    assert {p.name for p in prompts.prompts} == {"consulta_paciente", "revisar_tratamiento"}


def test_diagnosticar_gripe(url_medicina):
    r = llamar_tool(url_medicina, "diagnosticar",
                    {"sintomas": ["Fiebre", "dolor de cuerpo"], "alergias": ["penicilina"], **PACIENTE})
    assert not r.isError
    cuerpo = r.structuredContent
    assert cuerpo["diagnosticos"][0]["enfermedad"] == "gripe"
    assert cuerpo["referir"] == "no"


def test_signo_de_alarma_refiere(url_medicina):
    r = llamar_tool(url_medicina, "diagnosticar",
                    {"sintomas": ["fiebre", "dificultad para respirar"], **PACIENTE})
    assert r.structuredContent["referir"] == "emergencias"


def test_recomendar_descarta_por_alergia(url_medicina):
    r = llamar_tool(url_medicina, "recomendar_medicamento",
                    {"diagnostico": "Faringitis", "alergias": ["penicilina"], **PACIENTE})
    cuerpo = r.structuredContent
    seguros = {m["medicamento"] for m in cuerpo["seguros"]}
    descartados = {m["medicamento"] for m in cuerpo["descartados"]}
    assert "amoxicilina" in descartados and "amoxicilina" not in seguros
    assert "paracetamol" in seguros


def test_recomendar_con_alarma_no_recomienda(url_medicina):
    r = llamar_tool(url_medicina, "recomendar_medicamento",
                    {"diagnostico": "gripe", "sintomas": ["fiebre", "confusion"], **PACIENTE})
    assert r.structuredContent["recomienda"] is False
    assert r.structuredContent["referir"] == "emergencias"


def test_diagnostico_desconocido(url_medicina):
    r = llamar_tool(url_medicina, "recomendar_medicamento", {"diagnostico": "fiebre inventada", **PACIENTE})
    assert r.isError
    assert datos(r)["codigo"] == "NO_ENCONTRADO"


def test_entradas_fuera_de_rango(url_medicina):
    casos = [
        {"sintomas": ["fiebre"], "edad": 200, "peso_kg": 60.0, "embarazo": False},
        {"sintomas": ["fiebre"], "edad": 30, "peso_kg": -4.0, "embarazo": False},
        {"sintomas": ["fiebre"], "edad": 8, "peso_kg": 25.0, "embarazo": True},
        {"sintomas": [], "edad": 30, "peso_kg": 60.0, "embarazo": False},
    ]
    for argumentos in casos:
        r = llamar_tool(url_medicina, "diagnosticar", argumentos)
        assert r.isError
        assert datos(r)["codigo"] == "ARGUMENTO_INVALIDO"
        assert set(datos(r)) == {"codigo", "mensaje"}


def test_interacciones(url_medicina):
    r = llamar_tool(url_medicina, "verificar_interacciones", {"medicamentos": ["Ibuprofeno", "Aspirina", "warfarina"]})
    gravedades = {(p["a"], p["b"]): p["gravedad"] for p in r.structuredContent["pares"]}
    assert gravedades[("acido_acetilsalicilico", "ibuprofeno")] == "grave"
    assert len(gravedades) == 3


def test_interacciones_pide_dos(url_medicina):
    r = llamar_tool(url_medicina, "verificar_interacciones", {"medicamentos": ["ibuprofeno"]})
    assert datos(r)["codigo"] == "ARGUMENTO_INVALIDO"


def test_existencias_en_una_sucursal(url_medicina):
    r = llamar_tool(url_medicina, "revisar_existencias", {"medicamento": "acetaminofen", "sucursal": "Zona 10"})
    cuerpo = r.structuredContent
    assert cuerpo["disponible"] is True
    assert cuerpo["unidades_total"] == 12


def test_existencias_sin_sucursal_solo_con_unidades(url_medicina):
    r = llamar_tool(url_medicina, "revisar_existencias", {"medicamento": "Ibuprofeno"})
    cuerpo = r.structuredContent
    assert [e["sucursal"] for e in cuerpo["existencias"]] == ["Zona 1"]


def test_existencias_agotado(url_medicina):
    r = llamar_tool(url_medicina, "revisar_existencias", {"medicamento": "Ibuprofeno", "sucursal": "Zona 10"})
    assert not r.isError
    assert r.structuredContent["disponible"] is False


def test_existencias_producto_inexistente(url_medicina):
    r = llamar_tool(url_medicina, "revisar_existencias", {"medicamento": "producto inexistente"})
    assert datos(r)["codigo"] == "NO_ENCONTRADO"


def test_existencias_rechaza_caracteres_de_sql(url_medicina):
    r = llamar_tool(url_medicina, "revisar_existencias", {"medicamento": "x'; DROP TABLE producto; --"})
    assert r.isError
    assert not any("DROP" in sql for sql in peticiones_bd)


def test_la_consulta_a_la_bd_usa_token_de_servicio(url_medicina):
    llamar_tool(url_medicina, "revisar_existencias", {"medicamento": "loratadina", "sucursal": "Zona 10"})
    assert any("loratadina" in sql for sql in peticiones_bd)


def test_a_consultar_solo_se_le_manda_sql(url_medicina, monkeypatch):
    original = ClientSession.call_tool
    enviados = []

    async def espia(sesion, nombre, argumentos=None, *resto, **opciones):
        if nombre == "consultar":
            enviados.append(set(argumentos))
        return await original(sesion, nombre, argumentos, *resto, **opciones)

    monkeypatch.setattr(ClientSession, "call_tool", espia)
    llamar_tool(url_medicina, "revisar_existencias", {"medicamento": "loratadina"})
    assert enviados == [{"sql"}]


def test_alternativa_con_existencias(url_medicina):
    r = llamar_tool(url_medicina, "sugerir_alternativa",
                    {"medicamento": "Ibuprofeno", "sucursal": "Zona 10", "edad": 30, "peso_kg": 62.0,
                     "embarazo": True})
    cuerpo = r.structuredContent
    principios = {o["principio_activo"] for o in cuerpo["otras_opciones"]}
    assert "paracetamol" in principios
    assert "acido_acetilsalicilico" not in principios


def test_alternativa_del_mismo_principio(url_medicina):
    r = llamar_tool(url_medicina, "sugerir_alternativa",
                    {"medicamento": "Acetaminofén", "sucursal": "Zona 10", "edad": 30, "peso_kg": 62.0,
                     "embarazo": False})
    productos = [f["producto"] for f in r.structuredContent["mismo_principio"]]
    assert productos == ["Paracetamol Genfar"]


def test_resources(url_medicina):
    enfermedades = llamar(url_medicina, lambda s: s.read_resource("medicina://enfermedades"))
    assert any(e["enfermedad"] == "gripe" for e in json.loads(enfermedades.contents[0].text))
    alarmas = llamar(url_medicina, lambda s: s.read_resource("medicina://signos-alarma"))
    assert any(a["destino"] == "emergencias" for a in json.loads(alarmas.contents[0].text))
    ficha = llamar(url_medicina, lambda s: s.read_resource("medicina://medicamentos/Ibuprofeno"))
    assert json.loads(ficha.contents[0].text)["requiere_receta"] == "no"


def test_prompts(url_medicina):
    r = llamar(url_medicina, lambda s: s.get_prompt(
        "consulta_paciente", {"sintomas": "fiebre", "edad": "30", "sucursal": "Zona 10"}))
    texto = r.messages[0].content.text
    for nombre in ("diagnosticar", "recomendar_medicamento", "revisar_existencias", "sugerir_alternativa"):
        assert nombre in texto
    assert "no sustituye" in texto


def test_argumentos_faltantes_o_de_otro_tipo_dan_error_del_contrato(url_medicina):
    for argumentos in ({"sintomas": ["fiebre"], "edad": 30}, {"sintomas": ["fiebre"], "edad": "treinta", "peso_kg": 60, "embarazo": False}):
        r = llamar_tool(url_medicina, "diagnosticar", argumentos)
        assert r.isError
        assert datos(r)["codigo"] == "ARGUMENTO_INVALIDO"


def test_alternativa_no_ofrece_combinados_contraindicados(url_medicina):
    r = llamar_tool(url_medicina, "sugerir_alternativa", {
        "medicamento": "Ibuprofeno", "sucursal": "Zona 10", "edad": 30, "peso_kg": 60, "embarazo": True,
    })
    assert not r.isError
    assert "Antigripal" not in r.content[0].text


@pytest.mark.parametrize("nombre", ["COVID-19", "Resfriado común"])
def test_recomendar_por_el_nombre_visible(url_medicina, nombre):
    r = llamar_tool(url_medicina, "recomendar_medicamento", {"diagnostico": nombre, **PACIENTE})
    assert not r.isError


@pytest.mark.parametrize("nombre, principio", [
    ("Suero de rehidratación oral", "suero_oral"),
    ("Hidróxido de aluminio y magnesio", "hidroxido_aluminio_magnesio"),
])
def test_ficha_por_el_nombre_visible(url_medicina, nombre, principio):
    ficha = llamar(url_medicina, lambda s: s.read_resource(f"medicina://medicamentos/{quote(nombre)}"))
    assert json.loads(ficha.contents[0].text)["medicamento"] == principio


def test_interacciones_pide_dos_distintos(url_medicina):
    r = llamar_tool(url_medicina, "verificar_interacciones", {"medicamentos": ["ibuprofeno", "Ibuprofeno"]})
    assert datos(r)["codigo"] == "ARGUMENTO_INVALIDO"


def test_las_tools_solo_leen(url_medicina):
    herramientas = llamar(url_medicina, lambda s: s.list_tools())
    assert all(t.annotations.readOnlyHint for t in herramientas.tools)


def test_alternativa_no_ofrece_receta_por_venta_libre(url_medicina):
    r = llamar_tool(url_medicina, "sugerir_alternativa", {"medicamento": "ibuprofeno", "sucursal": "Zona 10", **PACIENTE})
    assert {o["principio_activo"] for o in r.structuredContent["otras_opciones"]} == {"paracetamol"}
