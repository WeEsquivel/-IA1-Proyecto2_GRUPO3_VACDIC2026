"""Catálogo simulado de las cinco tarjetas MCP.

Reproduce lo que define docs/contratos.md (sección 4, Figura 5 del enunciado): nombres exactos de
tools, resources y prompts, y qué roles los reciben. Las respuestas son datos fijos de práctica.
Sirve para desarrollar y probar Robotín sin depender de los servidores reales de los compañeros.
"""
import json
from dataclasses import dataclass
from typing import Callable

ROL_DE_LETRA = {"C": "cliente", "F": "farmaceutico", "G": "gerente"}

SERVICIOS = ["Vacunación", "Toma de presión", "Prueba de glucosa", "Asesoría farmacéutica"]   # los de la base de ejemplo

# Citas de práctica con dueño, para probar que un cliente no ve ni cancela las de otro.
CITAS_SIMULADAS = {
    101: {"cita_id": 101, "cliente_id": 15, "servicio": "Toma de presión", "fecha_hora": "2026-12-28T10:00", "sucursal": "Zona 10"},
    102: {"cita_id": 102, "cliente_id": 27, "servicio": "Vacunación", "fecha_hora": "2026-12-29T09:00", "sucursal": "Zona 1"},
    103: {"cita_id": 103, "cliente_id": 27, "servicio": "Prueba de glucosa", "fecha_hora": "2026-12-30T11:30", "sucursal": "Zona 10"},
}


class ErrorHerramienta(Exception):
    """Error de una tool con el formato del contrato: texto JSON {"codigo", "mensaje"}."""

    def __init__(self, codigo: str, mensaje: str):
        super().__init__(json.dumps({"codigo": codigo, "mensaje": mensaje}, ensure_ascii=False))


def _cancelar(a: dict, c: dict) -> dict:
    cita = CITAS_SIMULADAS.get(a.get("cita_id"))
    # Como con la seguridad por filas de PostgreSQL: la cita ajena "no existe" para el cliente.
    if cita is None or (c["rol"] == "cliente" and cita["cliente_id"] != c.get("cliente_id")):
        raise ErrorHerramienta("NO_ENCONTRADO", f"No existe la cita {a.get('cita_id')}.")
    return {"cancelada": True, "cita_id": a.get("cita_id")}


def _roles(letras: str) -> frozenset:
    return frozenset(ROL_DE_LETRA[x] for x in letras)


@dataclass(frozen=True)
class Tool:
    nombre: str
    roles: frozenset
    descripcion: str
    parametros: dict                  # nombre -> (tipo, requerido, descripción)
    responde: Callable                # (argumentos, claims) -> dict
    modifica: bool = False            # ✎ en la Figura 5: Robotín pide confirmación

    def esquema(self) -> dict:
        return {
            "type": "object",
            "properties": {n: {"type": t, "description": d} for n, (t, _, d) in self.parametros.items()},
            "required": [n for n, (_, req, _) in self.parametros.items() if req],
        }


@dataclass(frozen=True)
class Recurso:
    uri: str                          # puede ser una plantilla: medicina://medicamentos/{principio_activo}
    roles: frozenset
    nombre: str
    descripcion: str
    contenido: Callable               # (parámetros de la URI) -> str

    @property
    def es_plantilla(self) -> bool:
        return "{" in self.uri


@dataclass(frozen=True)
class Plantilla:
    nombre: str
    roles: frozenset
    descripcion: str
    argumentos: tuple                 # ((nombre, descripción, requerido), ...)
    texto: Callable                   # (argumentos) -> str


@dataclass(frozen=True)
class Tarjeta:
    clave: str
    nombre: str
    tools: tuple
    recursos: tuple
    prompts: tuple


def _t(nombre, roles, descripcion, parametros, responde, modifica=False):
    return Tool(nombre, _roles(roles), descripcion, parametros, responde, modifica)


def _r(uri, roles, nombre, descripcion, contenido):
    return Recurso(uri, _roles(roles), nombre, descripcion, contenido)


def _p(nombre, roles, descripcion, argumentos, texto):
    return Plantilla(nombre, _roles(roles), descripcion, tuple(argumentos), texto)


S = "string"
I = "integer"
B = "boolean"
N = "number"

# --------------------------------------------------------------------------- Medicina
MEDICINA = Tarjeta(
    "medicina", "Medicina",
    tools=(
        _t("diagnosticar", "FG", "Orienta un diagnóstico a partir de síntomas y alergias usando la base de conocimiento médica.",
           {"sintomas": (S, True, "Síntomas del paciente"), "alergias": (S, False, "Alergias conocidas")},
           lambda a, c: {"diagnostico": "síndrome febril", "justificacion": f"Síntomas reportados: {a.get('sintomas')}", "sospecha_dengue": True}),
        _t("recomendar_medicamento", "FG", "Recomienda un medicamento seguro para un diagnóstico, descartando contraindicados y alergias.",
           {"diagnostico": (S, True, "Diagnóstico"), "alergias": (S, False, "Alergias conocidas")},
           lambda a, c: {"medicamento": "paracetamol", "nota": "Descarta AINE si hay sospecha de dengue."}),
        _t("verificar_interacciones", "FG", "Verifica interacciones entre medicamentos (lista separada por comas).",
           {"medicamentos": (S, True, "Medicamentos separados por comas")},
           lambda a, c: {"medicamentos": a.get("medicamentos"), "interacciones": []}),
        _t("revisar_existencias", "FG", "Revisa las existencias de un medicamento en una sucursal.",
           {"medicamento": (S, True, "Principio activo"), "sucursal": (S, True, "Nombre de la sucursal")},
           lambda a, c: {"medicamento": a.get("medicamento"), "sucursal": a.get("sucursal"),
                         "unidades": 0 if "paracetamol" in str(a.get("medicamento", "")).lower() else 15}),
        _t("sugerir_alternativa", "FG", "Sugiere una alternativa segura y con existencias cuando un medicamento no está disponible.",
           {"medicamento": (S, True, "Principio activo no disponible"), "sucursal": (S, True, "Nombre de la sucursal")},
           lambda a, c: {"alternativa": "Acetaminofén 500 mg (genérico)", "unidades": 12}),
    ),
    recursos=(
        _r("medicina://enfermedades", "FG", "enfermedades", "Enfermedades que conoce la base de conocimiento.",
           lambda p: "gripe, dengue, rinofaringitis, gastroenteritis, hipertensión"),
        _r("medicina://medicamentos/{principio_activo}", "FG", "medicamento", "Ficha de un medicamento por principio activo.",
           lambda p: f"Ficha de {p['principio_activo']}: indicaciones, contraindicaciones e interacciones (simulado)."),
        _r("medicina://signos-alarma", "FG", "signos-alarma", "Signos de alarma que requieren atención médica inmediata.",
           lambda p: "Dificultad para respirar, fiebre mayor a 39 °C por más de 3 días, sangrado, confusión."),
    ),
    prompts=(
        _p("consulta_paciente", "FG", "Guía una consulta con un paciente.", [("sintomas", "Síntomas del paciente", True)],
           lambda a: f"Atiende a un paciente con estos síntomas: {a.get('sintomas')}. Diagnostica, recomienda y revisa existencias."),
        _p("revisar_tratamiento", "FG", "Revisa un tratamiento por seguridad.", [("medicamentos", "Medicamentos del tratamiento", True)],
           lambda a: f"Revisa interacciones y contraindicaciones de: {a.get('medicamentos')}."),
    ),
)

# --------------------------------------------------------------------------- Soporte
SOPORTE = Tarjeta(
    "soporte", "Soporte al cliente",
    tools=(
        _t("buscar_producto", "CFG", "Busca productos del catálogo por nombre o descripción.",
           {"consulta": (S, True, "Texto a buscar")},
           lambda a, c: {"encontrado": False, "mensaje": "No existe en el catálogo."} if "zorbatrex" in str(a.get("consulta", "")).lower()
           else {"encontrado": True, "resultados": [{"producto": a.get("consulta"), "presentacion": "500 mg"}]}),
        _t("consultar_precio", "CFG", "Consulta el precio en quetzales de un producto del catálogo.",
           {"producto": (S, True, "Nombre del producto"), "presentacion": (S, False, "Presentación")},
           lambda a, c: ({"encontrado": True, "producto": a.get("producto"), "precio_q": 12.50}
                         if "paracetamol" in str(a.get("producto", "")).lower()
                         else {"encontrado": False, "mensaje": "El producto no existe en el catálogo."})),
        _t("consultar_politica", "CFG", "Consulta una política de la farmacia (devoluciones, envíos, garantías, horarios).",
           {"tema": (S, True, "Tema de la política")},
           lambda a, c: {"tema": a.get("tema"), "politica": "Se aceptan devoluciones de productos sellados dentro de 7 días."}),
        _t("reindexar_catalogo", "G", "Reconstruye el índice de búsqueda con el catálogo actual. Modifica datos.",
           {}, lambda a, c: {"reindexado": True, "documentos": 19}, modifica=True),
        _t("buscar_en_internet", "CFG", "Busca información general en internet (opcional).",
           {"consulta": (S, True, "Texto a buscar")},
           lambda a, c: {"resultados": [{"titulo": "Resultado simulado", "resumen": f"Información sobre {a.get('consulta')}"}]}),
    ),
    recursos=(
        _r("soporte://indice", "CFG", "indice", "Estado del índice de búsqueda.", lambda p: "19 documentos indexados (simulado)."),
        _r("soporte://documentos", "CFG", "documentos", "Lista de documentos indexados.", lambda p: "catalogo.csv, politicas.md"),
        _r("soporte://documentos/{id}", "CFG", "documento", "Contenido de un documento indexado.",
           lambda p: f"Contenido del documento {p['id']} (simulado)."),
    ),
    prompts=(
        _p("atencion_cliente", "CFG", "Guía la atención a un cliente.", [("consulta", "Consulta del cliente", True)],
           lambda a: f"Atiende con amabilidad esta consulta usando solo datos del catálogo: {a.get('consulta')}"),
        _p("comparar_productos", "CFG", "Compara dos productos del catálogo.",
           [("producto_a", "Primer producto", True), ("producto_b", "Segundo producto", True)],
           lambda a: f"Compara {a.get('producto_a')} con {a.get('producto_b')} usando precios y presentaciones del catálogo."),
    ),
)

# --------------------------------------------------------------------------- Marketing
MARKETING = Tarjeta(
    "marketing", "Marketing",
    tools=(
        _t("evaluar_k", "G", "Evalúa distintos valores de k para la segmentación (codo y silueta).",
           {"k_min": (I, False, "k mínimo"), "k_max": (I, False, "k máximo")},
           lambda a, c: {"mejor_k": 4, "silueta": {"3": 0.41, "4": 0.47, "5": 0.43}}),
        _t("segmentar_clientes", "G", "Segmenta a los clientes con K-means.", {"k": (I, True, "Número de segmentos")},
           lambda a, c: {"k": a.get("k"), "segmentos": [{"id": i, "clientes": 20 + i} for i in range(int(a.get("k", 4) or 4))]}),
        _t("describir_segmento", "G", "Describe un segmento en lenguaje de negocio.", {"segmento_id": (I, True, "Id del segmento")},
           lambda a, c: {"segmento_id": a.get("segmento_id"), "descripcion": "Clientes frecuentes de ticket medio (simulado)."}),
        _t("segmento_de_cliente", "G", "Indica a qué segmento pertenece un cliente.", {"cliente_id": (I, True, "Id del cliente")},
           lambda a, c: {"cliente_id": a.get("cliente_id"), "segmento_id": 2}),
        _t("riesgo_abandono", "G", "Probabilidad de que un cliente deje de comprar.", {"cliente_id": (I, True, "Id del cliente")},
           lambda a, c: {"cliente_id": a.get("cliente_id"), "probabilidad": 0.37, "version_modelo": "simulado"}),
        _t("clientes_en_riesgo", "G", "Lista los clientes con mayor riesgo de abandono.",
           {"umbral": (N, False, "Probabilidad mínima"), "limite": (I, False, "Máximo de clientes")},
           lambda a, c: {"clientes": [{"cliente_id": 15, "probabilidad": 0.81}, {"cliente_id": 27, "probabilidad": 0.74}]}),
        _t("productos_relacionados", "CFG", "Productos que suelen comprarse junto con uno dado.", {"producto": (S, True, "Producto base")},
           lambda a, c: {"producto": a.get("producto"), "relacionados": ["suero oral", "termómetro"]}),
        _t("proponer_campana", "G", "Propone una campaña concreta para un segmento.",
           {"segmento_id": (I, True, "Id del segmento"), "objetivo": (S, True, "Objetivo de la campaña")},
           lambda a, c: {"canal": "WhatsApp", "descuento": "10 %", "mensaje": f"Campaña para {a.get('objetivo')} (simulado)"}),
    ),
    recursos=(
        _r("marketing://variables", "G", "variables", "Variables usadas en la segmentación.", lambda p: "recencia, frecuencia, monto"),
        _r("marketing://segmentacion/actual", "G", "segmentacion", "Segmentación vigente.", lambda p: "4 segmentos (simulado)."),
        _r("marketing://segmentos/{id}", "G", "segmento", "Detalle de un segmento.", lambda p: f"Segmento {p['id']} (simulado)."),
        _r("marketing://modelos-abandono", "G", "modelos-abandono", "Métricas del modelo de abandono.", lambda p: "ROC-AUC 0.78 (simulado)."),
        _r("marketing://reglas-asociacion", "G", "reglas-asociacion", "Reglas de asociación vigentes.", lambda p: "paracetamol → suero oral (lift 2.1)."),
    ),
    prompts=(
        _p("plan_de_campanas", "G", "Arma un plan de campañas.", [("objetivo", "Objetivo general", True)],
           lambda a: f"Diseña un plan de campañas para: {a.get('objetivo')}."),
        _p("explicar_segmentacion", "G", "Explica la segmentación a un directivo.", [],
           lambda a: "Explica la segmentación vigente sin jerga técnica."),
        _p("plan_de_retencion", "G", "Plan de retención de clientes en riesgo.", [("umbral", "Probabilidad mínima", False)],
           lambda a: "Arma un plan de retención para los clientes en riesgo."),
    ),
)

# --------------------------------------------------------------------------- Base de datos
BASE_DATOS = Tarjeta(
    "base_datos", "Base de datos",
    tools=(
        _t("listar_vistas", "CFG", "Lista las vistas a las que tu rol puede acceder.", {},
           lambda a, c: {"vistas": ["v_catalogo_publico", "v_sucursales"]}),
        _t("describir_vista", "CFG", "Describe las columnas de una vista.", {"vista": (S, True, "Nombre de la vista")},
           lambda a, c: {"vista": a.get("vista"), "columnas": ["producto_id", "nombre", "precio"]}),
        _t("consultar", "CFG", "Ejecuta una consulta SELECT de solo lectura.", {"sql": (S, True, "Sentencia SELECT")},
           lambda a, c: {"filas": [{"producto_id": 1, "nombre": "Paracetamol 500 mg", "precio": 12.5}], "truncado": False}),
        _t("explicar_consulta", "G", "Muestra el plan de ejecución de una consulta.", {"sql": (S, True, "Sentencia SELECT")},
           lambda a, c: {"plan": "Seq Scan on v_catalogo_publico (simulado)"}),
    ),
    recursos=(
        _r("bd://vistas", "CFG", "vistas", "Vistas disponibles.", lambda p: "v_catalogo_publico, v_sucursales"),
        _r("bd://vistas/{nombre}", "CFG", "vista", "Detalle de una vista.", lambda p: f"Vista {p['nombre']}: producto_id, nombre, precio (simulado)."),
    ),
    prompts=(
        _p("pregunta_a_sql", "CFG", "Convierte una pregunta en una consulta SQL segura.", [("pregunta", "Pregunta en lenguaje natural", True)],
           lambda a: f"Convierte en un SELECT usando solo las vistas permitidas: {a.get('pregunta')}"),
    ),
)

# --------------------------------------------------------------------------- Citas
CITAS = Tarjeta(
    "citas", "Citas",
    tools=(
        _t("listar_servicios", "CFG", "Lista los servicios que se pueden agendar.", {},
           lambda a, c: {"servicios": SERVICIOS}),
        _t("consultar_disponibilidad", "CFG", "Horarios libres de un servicio en una sucursal y fecha (AAAA-MM-DD).",
           {"servicio": (S, True, "Servicio"), "fecha": (S, True, "Fecha AAAA-MM-DD"), "sucursal": (S, True, "Sucursal")},
           lambda a, c: {"servicio": a.get("servicio"), "fecha": a.get("fecha"), "sucursal": a.get("sucursal"), "horarios": ["09:00", "10:00", "15:30"]}),
        _t("agendar_cita", "CF", "Agenda una cita. Modifica datos: requiere confirmación del usuario.",
           {"servicio": (S, True, "Servicio"), "fecha_hora": (S, True, "Fecha y hora"), "sucursal": (S, True, "Sucursal"),
            "cliente_id": (I, False, "Solo para el farmacéutico; el cliente siempre es el del token")},
           lambda a, c: {"agendada": True, "cita_id": 104,
                         "cliente_id": c.get("cliente_id") if c["rol"] == "cliente" else a.get("cliente_id")}, modifica=True),
        _t("mis_citas", "C", "Citas del cliente que inició sesión.", {},
           lambda a, c: {"cliente_id": c.get("cliente_id"),
                         "citas": [x for x in CITAS_SIMULADAS.values() if x["cliente_id"] == c.get("cliente_id")]}),
        _t("cancelar_cita", "CF", "Cancela una cita. Modifica datos: requiere confirmación del usuario.",
           {"cita_id": (I, True, "Id de la cita")}, _cancelar, modifica=True),
        _t("agenda_sucursal", "FG", "Agenda de una sucursal en una fecha.",
           {"sucursal": (S, True, "Sucursal"), "fecha": (S, True, "Fecha AAAA-MM-DD")},
           lambda a, c: {"sucursal": a.get("sucursal"), "fecha": a.get("fecha"),
                         "citas": [x for x in CITAS_SIMULADAS.values() if x["sucursal"] == a.get("sucursal")]}),
        _t("registrar_asistencia", "F", "Registra si el cliente asistió a la cita. Modifica datos.",
           {"cita_id": (I, True, "Id de la cita"), "asistio": (B, True, "Si asistió")},
           lambda a, c: {"cita_id": a.get("cita_id"), "asistio": a.get("asistio"), "registrado": True}, modifica=True),
    ),
    recursos=(
        _r("citas://servicios", "CFG", "servicios", "Servicios agendables.", lambda p: ", ".join(SERVICIOS)),
        _r("citas://politica-cancelacion", "CFG", "politica-cancelacion", "Política de cancelación.",
           lambda p: "Se puede cancelar hasta 2 horas antes de la cita."),
        _r("citas://agenda/{sucursal}/{fecha}", "FG", "agenda", "Agenda de una sucursal y fecha.",
           lambda p: f"Agenda de {p['sucursal']} el {p['fecha']} (simulado)."),
    ),
    prompts=(
        _p("agendar_guiado", "CF", "Guía paso a paso para agendar una cita.", [],
           lambda a: "Ayuda al usuario a elegir servicio, sucursal, fecha y hora, y pide confirmación antes de agendar."),
        _p("resumen_agenda", "FG", "Resume la agenda de un día.", [("fecha", "Fecha AAAA-MM-DD", True)],
           lambda a: f"Resume la agenda del {a.get('fecha')}."),
    ),
)

TARJETAS = {t.clave: t for t in (MEDICINA, SOPORTE, MARKETING, BASE_DATOS, CITAS)}
