"""Capa 2: cada rol ve solo lo que puede usar."""
from .conftest import llamar, token


def nombres(url, rol, **extra):
    async def accion(s):
        return ([t.name for t in (await s.list_tools()).tools],
                [str(r.uri) for r in (await s.list_resources()).resources]
                + [t.uriTemplate for t in (await s.list_resource_templates()).resourceTemplates],
                [p.name for p in (await s.list_prompts()).prompts])
    return llamar(url, accion, token(rol=rol, **extra))


def test_las_listas_se_responden_para_cada_rol(url_sin_base):
    for rol in ("cliente", "farmaceutico", "gerente"):
        t, r, p = nombres(url_sin_base, rol)
        assert isinstance(t, list) and isinstance(r, list) and isinstance(p, list)


def test_herramienta_fuera_del_rol_se_rechaza_con_permiso_denegado(url_sin_base):
    async def accion(s):
        return await s.call_tool("registrar_asistencia", {"cita_id": 1, "asistio": True})
    res = llamar(url_sin_base, accion, token(rol="cliente"))
    assert res.isError
    assert res.structuredContent["codigo"] == "PERMISO_DENEGADO"


def test_herramienta_inexistente_tambien_es_permiso_denegado(url_sin_base):
    async def accion(s):
        return await s.call_tool("borrar_todo", {})
    res = llamar(url_sin_base, accion, token(rol="gerente"))
    assert res.isError and res.structuredContent["codigo"] == "PERMISO_DENEGADO"
