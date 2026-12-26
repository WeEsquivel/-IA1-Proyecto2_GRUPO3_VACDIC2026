"""Qué puede usar cada rol en Citas (docs/contratos.md, sección 4; roles.yaml del contrato).

C = cliente, F = farmacéutico, G = gerente. Las listas tools/list, resources/list y prompts/list
solo muestran lo que el rol del token puede usar, y una llamada fuera de esa lista se rechaza
con PERMISO_DENEGADO aunque el cliente conozca el nombre.
"""

TOOLS = {
    "listar_servicios": {"cliente", "farmaceutico", "gerente"},
    "consultar_disponibilidad": {"cliente", "farmaceutico", "gerente"},
    "agendar_cita": {"cliente", "farmaceutico"},
    "mis_citas": {"cliente"},
    "cancelar_cita": {"cliente", "farmaceutico"},
    "agenda_sucursal": {"farmaceutico", "gerente"},
    "registrar_asistencia": {"farmaceutico"},
}

RESOURCES = {
    "citas://servicios": {"cliente", "farmaceutico", "gerente"},
    "citas://politica-cancelacion": {"cliente", "farmaceutico", "gerente"},
    "citas://agenda/{sucursal}/{fecha}": {"farmaceutico", "gerente"},
}

PROMPTS = {
    "agendar_guiado": {"cliente", "farmaceutico"},
    "resumen_agenda": {"farmaceutico", "gerente"},
}


def tool_permitida(nombre: str, rol: str) -> bool:
    return rol in TOOLS.get(nombre, set())


def prompt_permitido(nombre: str, rol: str) -> bool:
    return rol in PROMPTS.get(nombre, set())


def recurso_permitido(uri_o_plantilla: str, rol: str) -> bool:
    return rol in RESOURCES.get(uri_o_plantilla, set())
