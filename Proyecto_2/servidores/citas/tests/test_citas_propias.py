"""mis_citas, cancelar_cita, agenda_sucursal y registrar_asistencia."""
import uuid
from datetime import timedelta

import pytest

from server.calendario import ZONA
from server.validacion import ahora

from .conftest import dia_unico, herramienta, insertar_cita, proximo


@pytest.fixture(autouse=True)
def limpio(base_limpia):
    return base_limpia


def agendar(url, dia, hora, cliente=7, sucursal=1, servicio="presion"):
    r = herramienta(url, "agendar_cita", {"servicio": servicio, "sucursal": sucursal, "inicio": f"{dia}T{hora}"},
                    rol="cliente", cliente_id=cliente)
    assert not r.isError, r.datos
    return r.datos["cita_id"]


# ---------------------------------------------------------------- mis_citas
def test_mis_citas_solo_devuelve_las_del_cliente_del_token(url_citas):
    dia = proximo(1)
    propia = agendar(url_citas, dia, "09:00", cliente=7)
    agendar(url_citas, dia, "09:10", cliente=8)
    r = herramienta(url_citas, "mis_citas", {}, cliente_id=7)
    assert [c["cita_id"] for c in r.datos["citas"]] == [propia]
    ajena = herramienta(url_citas, "mis_citas", {}, cliente_id=8)
    assert len(ajena.datos["citas"]) == 1 and ajena.datos["citas"][0]["cita_id"] != propia


def test_mis_citas_solo_las_futuras_y_activas(url_citas, base_limpia):
    dia = proximo(1)
    cancelada = agendar(url_citas, dia, "09:00")
    insertar_cita(base_limpia, 4, 7, "glucosa", ahora() - timedelta(days=2), 15)       # ya pasó
    agendar(url_citas, dia, "09:10")
    assert not herramienta(url_citas, "cancelar_cita", {"cita_id": cancelada}, cliente_id=7).isError
    citas = herramienta(url_citas, "mis_citas", {}, cliente_id=7).datos["citas"]
    assert len(citas) == 1 and citas[0]["inicio"].endswith("09:10-06:00")


def test_mis_citas_sin_citas_devuelve_lista_vacia(url_citas):
    assert herramienta(url_citas, "mis_citas", {}, cliente_id=555).datos["citas"] == []


@pytest.mark.parametrize("rol,extra", [("farmaceutico", {"sucursal_id": 1}), ("gerente", {})])
def test_mis_citas_es_solo_del_cliente(url_citas, rol, extra):
    assert herramienta(url_citas, "mis_citas", {}, rol=rol, **extra).codigo == "PERMISO_DENEGADO"


# ------------------------------------------------------------ cancelar_cita
def test_cliente_cancela_su_cita_y_se_borra_el_evento(url_citas, calendario):
    cita = agendar(url_citas, proximo(1), "09:00")
    assert len(calendario.eventos) == 1
    r = herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7)
    assert r.datos == {"cita_id": cita, "estado": "cancelada"}
    assert calendario.eventos == {}
    assert herramienta(url_citas, "mis_citas", {}, cliente_id=7).datos["citas"] == []


def test_el_espacio_cancelado_vuelve_a_estar_libre(url_citas):
    dia = proximo(1)
    cita = agendar(url_citas, dia, "09:00")
    herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7)
    assert agendar(url_citas, dia, "09:00", cliente=9)


def test_cliente_no_puede_cancelar_la_cita_de_otro(url_citas, calendario, base_limpia):
    cita = agendar(url_citas, proximo(1), "09:00", cliente=7)
    r = herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=8)
    assert r.codigo == "NO_ENCONTRADO"                   # ni siquiera confirma que existe
    assert len(calendario.eventos) == 1
    assert len(herramienta(url_citas, "mis_citas", {}, cliente_id=7).datos["citas"]) == 1


def test_cancelar_dos_veces(url_citas):
    cita = agendar(url_citas, proximo(1), "09:00")
    herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7)
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7).codigo == "CONFLICTO"


def test_cancelar_fuera_del_plazo_se_rechaza(url_citas, base_limpia, calendario):
    # presión: plazo de 1 hora; una cita que empieza en 30 minutos ya no se puede cancelar
    cita = insertar_cita(base_limpia, 4, 7, "presion", ahora() + timedelta(minutes=30), 10, evento=f"evt-{uuid.uuid4().hex}")
    r = herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7)
    assert r.codigo == "CONFLICTO" and "plazo" in r.datos["mensaje"]
    assert len(herramienta(url_citas, "mis_citas", {}, cliente_id=7).datos["citas"]) == 1


def test_cancelar_justo_dentro_del_plazo_si_se_puede(url_citas, base_limpia):
    cita = insertar_cita(base_limpia, 4, 7, "presion", ahora() + timedelta(hours=1, minutes=10), 10)
    assert not herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7).isError


def test_el_plazo_depende_del_servicio(url_citas, base_limpia):
    # asesoría: 4 horas. A las 3 horas ya no; presión (1 h) con la misma anticipación sí.
    tarde = insertar_cita(base_limpia, 4, 7, "asesoria", ahora() + timedelta(hours=3), 30)
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": tarde}, cliente_id=7).codigo == "CONFLICTO"
    bien = insertar_cita(base_limpia, 3, 7, "presion", ahora() + timedelta(hours=3), 10)
    assert not herramienta(url_citas, "cancelar_cita", {"cita_id": bien}, cliente_id=7).isError


def test_cita_que_ya_paso_no_se_cancela(url_citas, base_limpia):
    cita = insertar_cita(base_limpia, 4, 7, "presion", ahora() - timedelta(hours=5), 10)
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7).codigo == "CONFLICTO"


def test_si_google_falla_la_cita_sigue_activa(url_citas, calendario):
    cita = agendar(url_citas, proximo(1), "09:00")
    calendario.falla = True
    r = herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, cliente_id=7)
    assert r.codigo == "DEPENDENCIA_CAIDA"
    calendario.falla = False
    assert len(herramienta(url_citas, "mis_citas", {}, cliente_id=7).datos["citas"]) == 1


def test_farmaceutico_cancela_citas_de_su_sucursal_pero_no_de_otra(url_citas):
    propia = agendar(url_citas, proximo(1), "09:00", sucursal=1)
    ajena = agendar(url_citas, proximo(1), "09:00", sucursal=2, cliente=8)
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": ajena}, rol="farmaceutico", sucursal_id=1).codigo == "NO_ENCONTRADO"
    assert not herramienta(url_citas, "cancelar_cita", {"cita_id": propia}, rol="farmaceutico", sucursal_id=1).isError


def test_gerente_no_cancela(url_citas):
    cita = agendar(url_citas, proximo(1), "09:00")
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": cita}, rol="gerente").codigo == "PERMISO_DENEGADO"


@pytest.mark.parametrize("valor", [0, -3])
def test_cita_id_invalido(url_citas, valor):
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": valor}, cliente_id=7).codigo == "ARGUMENTO_INVALIDO"


def test_cita_id_inexistente(url_citas):
    assert herramienta(url_citas, "cancelar_cita", {"cita_id": 987654}, cliente_id=7).codigo == "NO_ENCONTRADO"


# --------------------------------------------------------- agenda_sucursal
def test_farmaceutico_solo_ve_la_agenda_de_su_sucursal(url_citas):
    dia = dia_unico(2)
    agendar(url_citas, dia, "09:00", sucursal=1, cliente=7)
    agendar(url_citas, dia, "09:00", sucursal=2, cliente=8)
    r = herramienta(url_citas, "agenda_sucursal", {"sucursal": 1, "fecha": dia.isoformat()},
                    rol="farmaceutico", sucursal_id=1)
    assert [c["cliente_id"] for c in r.datos["citas"]] == [7]
    assert r.datos["citas"][0]["servicio_nombre"] == "Toma de presión" and r.datos["citas"][0]["estado"] == "activa"
    otra = herramienta(url_citas, "agenda_sucursal", {"sucursal": 2, "fecha": dia.isoformat()},
                       rol="farmaceutico", sucursal_id=1)
    assert otra.codigo == "PERMISO_DENEGADO"


def test_gerente_ve_todas_las_sucursales_en_solo_lectura(url_citas):
    dia = dia_unico(2)
    agendar(url_citas, dia, "09:00", sucursal=1, cliente=7)
    agendar(url_citas, dia, "09:00", sucursal=2, cliente=8)
    for suc, cliente in ((1, 7), (2, 8)):
        r = herramienta(url_citas, "agenda_sucursal", {"sucursal": suc, "fecha": dia.isoformat()}, rol="gerente")
        assert [c["cliente_id"] for c in r.datos["citas"]] == [cliente]


def test_agenda_incluye_canceladas_y_ordena_por_hora(url_citas):
    dia = dia_unico(2)
    agendar(url_citas, dia, "10:00")
    cancelada = agendar(url_citas, dia, "09:00")
    herramienta(url_citas, "cancelar_cita", {"cita_id": cancelada}, cliente_id=7)
    r = herramienta(url_citas, "agenda_sucursal", {"sucursal": 1, "fecha": dia.isoformat()}, rol="gerente")
    assert [(c["inicio"][11:16], c["estado"]) for c in r.datos["citas"]] == [("09:00", "cancelada"), ("10:00", "activa")]


def test_agenda_de_un_dia_sin_citas_o_pasado(url_citas):
    vacia = herramienta(url_citas, "agenda_sucursal", {"sucursal": 3, "fecha": proximo(1).isoformat()}, rol="gerente")
    assert vacia.datos["citas"] == []
    pasado = (ahora().date() - timedelta(days=30)).isoformat()
    assert not herramienta(url_citas, "agenda_sucursal", {"sucursal": 3, "fecha": pasado}, rol="gerente").isError


def test_el_cliente_no_puede_ver_la_agenda(url_citas):
    r = herramienta(url_citas, "agenda_sucursal", {"sucursal": 1, "fecha": proximo(1).isoformat()}, cliente_id=7)
    assert r.codigo == "PERMISO_DENEGADO"


def test_agenda_con_sucursal_inexistente(url_citas):
    r = herramienta(url_citas, "agenda_sucursal", {"sucursal": 77, "fecha": proximo(1).isoformat()}, rol="gerente")
    assert r.codigo == "NO_ENCONTRADO"


# ------------------------------------------------------ registrar_asistencia
def test_farmaceutico_marca_asistencia_en_la_base_y_en_el_evento(url_citas, base_limpia, calendario):
    cal = "cal-x"
    evento = calendario.crear_evento(cal, "x", ahora(), ahora() + timedelta(minutes=10), 1)
    cita = insertar_cita(base_limpia, 1, 7, "presion", ahora() - timedelta(hours=1), 10, evento=evento)
    r = herramienta(url_citas, "registrar_asistencia", {"cita_id": cita, "asistio": True},
                    rol="farmaceutico", sucursal_id=1)
    assert r.datos == {"cita_id": cita, "asistio": True}
    assert calendario.eventos[evento]["asistio"] is True
    ag = herramienta(url_citas, "agenda_sucursal", {"sucursal": 1, "fecha": ahora().date().isoformat()}, rol="gerente")
    assert [c["asistio"] for c in ag.datos["citas"] if c["cita_id"] == cita] == [True]


def test_se_puede_corregir_la_asistencia(url_citas, base_limpia):
    cita = insertar_cita(base_limpia, 1, 7, "presion", ahora() - timedelta(hours=1), 10)
    for valor in (True, False):
        assert not herramienta(url_citas, "registrar_asistencia", {"cita_id": cita, "asistio": valor},
                               rol="farmaceutico", sucursal_id=1).isError


def test_solo_el_farmaceutico_registra_asistencia(url_citas, base_limpia):
    cita = insertar_cita(base_limpia, 1, 7, "presion", ahora() - timedelta(hours=1), 10)
    assert herramienta(url_citas, "registrar_asistencia", {"cita_id": cita, "asistio": True}, cliente_id=7).codigo == "PERMISO_DENEGADO"
    assert herramienta(url_citas, "registrar_asistencia", {"cita_id": cita, "asistio": True}, rol="gerente").codigo == "PERMISO_DENEGADO"


def test_farmaceutico_no_marca_citas_de_otra_sucursal(url_citas, base_limpia):
    cita = insertar_cita(base_limpia, 2, 7, "presion", ahora() - timedelta(hours=1), 10)
    r = herramienta(url_citas, "registrar_asistencia", {"cita_id": cita, "asistio": True},
                    rol="farmaceutico", sucursal_id=1)
    assert r.codigo == "NO_ENCONTRADO"


def test_no_se_marca_asistencia_de_una_cita_futura_ni_cancelada(url_citas, base_limpia):
    futura = insertar_cita(base_limpia, 1, 7, "presion", ahora() + timedelta(days=2), 10)
    assert herramienta(url_citas, "registrar_asistencia", {"cita_id": futura, "asistio": True},
                       rol="farmaceutico", sucursal_id=1).codigo == "CONFLICTO"
    herramienta(url_citas, "cancelar_cita", {"cita_id": futura}, rol="farmaceutico", sucursal_id=1)
    assert herramienta(url_citas, "registrar_asistencia", {"cita_id": futura, "asistio": True},
                       rol="farmaceutico", sucursal_id=1).codigo == "CONFLICTO"
