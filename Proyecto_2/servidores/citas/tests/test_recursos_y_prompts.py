import json

import pytest

from .conftest import dia_unico, herramienta, llamar, token


def listas(url, rol, **extra):
    async def accion(s):
        return ([t.name for t in (await s.list_tools()).tools],
                [str(r.uri) for r in (await s.list_resources()).resources],
                [t.uriTemplate for t in (await s.list_resource_templates()).resourceTemplates],
                [p.name for p in (await s.list_prompts()).prompts])
    return llamar(url, accion, token(rol=rol, **extra))


def leer(url, uri, rol="cliente", **extra):
    async def accion(s):
        return (await s.read_resource(uri)).contents[0].text
    return llamar(url, accion, token(rol=rol, **extra))


def prompt(url, nombre, argumentos, rol="cliente", **extra):
    async def accion(s):
        return (await s.get_prompt(nombre, argumentos)).messages[0].content.text
    return llamar(url, accion, token(rol=rol, **extra))


TODAS = {"listar_servicios", "consultar_disponibilidad", "agendar_cita", "mis_citas", "cancelar_cita",
         "agenda_sucursal", "registrar_asistencia"}


# ------------------------------------------------- catálogo completo: 7 tools, 3 resources, 2 prompts
def test_el_catalogo_completo_tiene_7_tools_3_resources_y_2_prompts(url_citas):
    vistos_t, vistos_r, vistos_p = set(), set(), set()
    for rol, extra in (("cliente", {}), ("farmaceutico", {}), ("gerente", {})):
        t, r, plantillas, p = listas(url_citas, rol, **extra)
        vistos_t |= set(t); vistos_r |= set(r) | set(plantillas); vistos_p |= set(p)
    assert vistos_t == TODAS
    assert vistos_r == {"citas://servicios", "citas://politica-cancelacion", "citas://agenda/{sucursal}/{fecha}"}
    assert vistos_p == {"agendar_guiado", "resumen_agenda"}


# ------------------------------------------------- lo que ve cada rol (capa 2 del contrato)
def test_cliente_ve_solo_lo_suyo(url_citas):
    t, r, plantillas, p = listas(url_citas, "cliente")
    assert set(t) == {"listar_servicios", "consultar_disponibilidad", "agendar_cita", "mis_citas", "cancelar_cita"}
    assert set(r) == {"citas://servicios", "citas://politica-cancelacion"} and plantillas == []
    assert p == ["agendar_guiado"]


def test_farmaceutico_ve_agenda_y_asistencia_pero_no_mis_citas(url_citas):
    t, r, plantillas, p = listas(url_citas, "farmaceutico")
    assert set(t) == {"listar_servicios", "consultar_disponibilidad", "agendar_cita", "cancelar_cita",
                      "agenda_sucursal", "registrar_asistencia"}
    assert plantillas == ["citas://agenda/{sucursal}/{fecha}"]
    assert set(p) == {"agendar_guiado", "resumen_agenda"}


def test_gerente_es_solo_lectura(url_citas):
    t, r, plantillas, p = listas(url_citas, "gerente")
    assert set(t) == {"listar_servicios", "consultar_disponibilidad", "agenda_sucursal"}
    assert set(r) == {"citas://servicios", "citas://politica-cancelacion"}
    assert plantillas == ["citas://agenda/{sucursal}/{fecha}"] and p == ["resumen_agenda"]


# ------------------------------------------------- resources
def test_resource_servicios_trae_catalogo_y_horarios(url_citas):
    datos = json.loads(leer(url_citas, "citas://servicios"))
    assert {s["servicio"] for s in datos["servicios"]} == {"vacunacion", "presion", "glucosa", "asesoria"}
    vac = [h for h in datos["horarios"] if h["servicio"] == "vacunacion" and h["sucursal"] == 1]
    assert {(tuple(h["dias"]), h["horario"]) for h in vac} == {
        (("lunes", "martes", "miércoles", "jueves", "viernes"), "08:00-17:00"), (("sábado",), "09:00-13:00")}


def test_resource_politica_menciona_cada_plazo(url_citas):
    texto = leer(url_citas, "citas://politica-cancelacion", rol="gerente")
    assert "Vacunación: hasta 2 hora(s)" in texto and "Asesoría farmacéutica: hasta 4 hora(s)" in texto


def test_resource_agenda_para_farmaceutico_y_gerente(url_citas, base_limpia):
    dia = dia_unico(2)
    herramienta(url_citas, "agendar_cita", {"servicio": "presion", "sucursal": 1, "inicio": f"{dia}T09:00"},
                rol="cliente", cliente_id=7)
    uri = f"citas://agenda/1/{dia}"
    for rol, extra in (("farmaceutico", {"sucursal_id": 1}), ("gerente", {})):
        datos = json.loads(leer(url_citas, uri, rol=rol, **extra))
        assert [c["cliente_id"] for c in datos["citas"]] == [7]


def test_resource_agenda_de_otra_sucursal_no_se_lee_como_farmaceutico(url_citas):
    with pytest.raises(Exception):
        leer(url_citas, f"citas://agenda/2/{dia_unico(2)}", rol="farmaceutico", sucursal_id=1)


def test_cliente_no_puede_leer_la_agenda(url_citas):
    with pytest.raises(Exception):
        leer(url_citas, f"citas://agenda/1/{dia_unico(2)}", rol="cliente", cliente_id=7)


def test_resource_agenda_con_fecha_mala_falla(url_citas):
    with pytest.raises(Exception):
        leer(url_citas, "citas://agenda/1/pronto", rol="gerente")


# ------------------------------------------------- prompts
def test_agendar_guiado_pide_confirmacion_y_usa_las_tools(url_citas):
    texto = prompt(url_citas, "agendar_guiado", {"servicio": "vacunación"})
    for clave in ("vacunación", "consultar_disponibilidad", "agendar_cita", "sí explícito"):
        assert clave in texto
    assert "cliente_id" not in texto


def test_agendar_guiado_del_farmaceutico_pide_el_cliente(url_citas):
    assert "cliente_id" in prompt(url_citas, "agendar_guiado", {"servicio": "glucosa"}, rol="farmaceutico", sucursal_id=1)


def test_resumen_agenda_menciona_los_datos_pedidos(url_citas):
    texto = prompt(url_citas, "resumen_agenda", {"sucursal": "2", "fecha": "2027-01-15"}, rol="gerente")
    assert "agenda_sucursal" in texto and "2027-01-15" in texto and "asistencia" in texto


def test_prompt_fuera_del_rol_se_rechaza(url_citas):
    with pytest.raises(Exception):
        prompt(url_citas, "resumen_agenda", {"sucursal": "1", "fecha": "2027-01-15"}, rol="cliente", cliente_id=7)
    with pytest.raises(Exception):
        prompt(url_citas, "agendar_guiado", {"servicio": "glucosa"}, rol="gerente")
