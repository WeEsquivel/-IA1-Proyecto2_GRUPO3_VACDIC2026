import threading
from datetime import timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from server.autenticacion import Identidad

from .conftest import a_hora, herramienta, proximo


@pytest.fixture(autouse=True)
def limpiar(base):
    yield
    with psycopg.connect(**base.dsn, autocommit=True, row_factory=dict_row) as c:
        with c.transaction():
            c.execute("SELECT set_config('app.rol','farmaceutico',true), set_config('app.sucursal_id','1',true)")
            c.execute("UPDATE agenda.cita SET estado='cancelada' WHERE estado='activa' AND sucursal_id=1")
        for suc in (2, 3, 4):
            with c.transaction():
                c.execute("SELECT set_config('app.rol','farmaceutico',true), set_config('app.sucursal_id',%s,true)", (str(suc),))
                c.execute("UPDATE agenda.cita SET estado='cancelada' WHERE estado='activa'")


def citas(base, sucursal=None):
    with base.transaccion(Identidad(sub="g", rol="gerente")) as conn:
        return conn.execute("SELECT * FROM agenda.cita WHERE estado='activa' ORDER BY cita_id").fetchall()


def agendar(url, dia, hora, servicio="presion", sucursal=1, rol="cliente", **extra):
    return herramienta(url, "agendar_cita",
                       {"servicio": servicio, "sucursal": sucursal,
                        "inicio": f"{dia.isoformat()}T{hora}", **extra.pop("args", {})}, rol=rol, **extra)


def test_cliente_agenda_y_queda_en_la_base_y_en_el_calendario(url_citas, calendario, base):
    dia = proximo(1)
    r = herramienta(url_citas, "agendar_cita", {"servicio": "presion", "sucursal": 1, "inicio": f"{dia}T09:00"}, rol="cliente", cliente_id=7)
    assert not r.isError
    assert r.datos["fin"].endswith("09:10-06:00")
    filas = citas(base)
    assert len(filas) == 1 and filas[0]["cliente_id"] == 7 and filas[0]["creada_por"] == "cliente"
    assert filas[0]["google_event_id"] in calendario.eventos
    assert calendario.eventos[filas[0]["google_event_id"]]["cita_id"] == str(r.datos["cita_id"])


def test_el_cliente_ignora_el_cliente_id_que_mande_como_argumento(url_citas, base):
    dia = proximo(1)
    r = herramienta(url_citas, "agendar_cita",
                    {"servicio": "presion", "sucursal": 1, "inicio": f"{dia}T09:00", "cliente_id": 999},
                    rol="cliente", cliente_id=7)
    assert not r.isError
    assert [f["cliente_id"] for f in citas(base)] == [7]


def test_farmaceutico_agenda_para_un_cliente_en_su_sucursal(url_citas, base):
    dia = proximo(2)
    r = herramienta(url_citas, "agendar_cita",
                    {"servicio": "glucosa", "sucursal": 2, "inicio": f"{dia}T10:00", "cliente_id": 42},
                    rol="farmaceutico", sucursal_id=2)
    assert not r.isError
    fila = citas(base)[0]
    assert (fila["cliente_id"], fila["sucursal_id"], fila["creada_por"]) == (42, 2, "farmaceutico")


def test_farmaceutico_sin_cliente_id_es_argumento_invalido(url_citas):
    r = herramienta(url_citas, "agendar_cita", {"servicio": "glucosa", "sucursal": 2,
                    "inicio": f"{proximo(2)}T10:00"}, rol="farmaceutico", sucursal_id=2)
    assert r.codigo == "ARGUMENTO_INVALIDO"


def test_farmaceutico_no_agenda_en_otra_sucursal(url_citas, base):
    r = herramienta(url_citas, "agendar_cita", {"servicio": "glucosa", "sucursal": 3,
                    "inicio": f"{proximo(2)}T10:00", "cliente_id": 4}, rol="farmaceutico", sucursal_id=2)
    assert r.codigo == "PERMISO_DENEGADO" and citas(base) == []


def test_gerente_no_puede_agendar(url_citas):
    r = herramienta(url_citas, "agendar_cita", {"servicio": "glucosa", "sucursal": 2,
                    "inicio": f"{proximo(2)}T10:00"}, rol="gerente")
    assert r.codigo == "PERMISO_DENEGADO"


def test_rechaza_fechas_pasadas(url_citas, base):
    r = agendar(url_citas, proximo(1) - timedelta(weeks=4), "09:00")
    assert r.codigo == "ARGUMENTO_INVALIDO" and citas(base) == []


@pytest.mark.parametrize("hora", ["07:50", "16:55", "17:00", "23:00", "03:00"])
def test_rechaza_horas_fuera_de_atencion(url_citas, base, hora):
    r = agendar(url_citas, proximo(1), hora)           # presión dura 10 min; lunes abre 08:00 y cierra 17:00
    assert r.codigo == "ARGUMENTO_INVALIDO" and citas(base) == []


def test_la_ultima_cita_del_dia_si_cabe(url_citas):
    assert not agendar(url_citas, proximo(1), "16:50").isError


def test_domingo_no_hay_atencion(url_citas):
    assert agendar(url_citas, proximo(7), "10:00").codigo == "ARGUMENTO_INVALIDO"


def test_sabado_cierra_a_la_una(url_citas):
    assert not agendar(url_citas, proximo(6), "12:50").isError
    assert agendar(url_citas, proximo(6), "13:00").codigo == "ARGUMENTO_INVALIDO"


def test_servicio_y_sucursal_inexistentes_o_no_ofrecidos(url_citas, base):
    dia = proximo(1)
    assert agendar(url_citas, dia, "09:00", servicio="botox").codigo == "NO_ENCONTRADO"
    assert agendar(url_citas, dia, "09:00", sucursal=99).codigo == "NO_ENCONTRADO"
    assert agendar(url_citas, dia, "09:00", servicio="vacunacion", sucursal=2).codigo == "NO_DISPONIBLE"
    assert citas(base) == []


def test_formato_de_inicio_invalido(url_citas):
    r = herramienta(url_citas, "agendar_cita", {"servicio": "presion", "sucursal": 1, "inicio": "mañana a las 9"})
    assert r.codigo == "ARGUMENTO_INVALIDO"


def test_si_google_falla_hay_rollback_y_no_queda_la_cita(url_citas, calendario, base):
    calendario.falla = True
    r = agendar(url_citas, proximo(1), "09:00")
    assert r.codigo == "DEPENDENCIA_CAIDA"
    assert citas(base) == [] and calendario.eventos == {}


def test_si_falla_la_base_despues_de_crear_el_evento_se_borra_el_evento(url_citas, calendario, base, monkeypatch):
    from server import operaciones
    original = operaciones.consultas.calendario_de
    llamadas = []

    def espiar(conn, suc):
        llamadas.append(suc)
        return original(conn, suc)
    monkeypatch.setattr(operaciones.consultas, "calendario_de", espiar)

    class Roto:
        def __init__(self, c): self.c = c
        def __getattr__(self, n): return getattr(self.c, n)
        def execute(self, sql, *a, **k):
            if sql.startswith("UPDATE agenda.cita SET google_event_id"):
                raise RuntimeError("falla simulada")
            return self.c.execute(sql, *a, **k)

    original_agendar = operaciones.agendar
    monkeypatch.setattr(operaciones, "agendar", lambda conn, *a, **k: original_agendar(Roto(conn), *a, **k))
    r = agendar(url_citas, proximo(1), "09:00")
    assert r.codigo == "ERROR_INTERNO"
    assert calendario.eventos == {} and citas(base) == []


def test_horario_ocupado_en_el_calendario_es_conflicto_y_no_deja_cita(url_citas, calendario, base):
    from server.consultas import calendario_de
    dia = proximo(3)
    with base.transaccion(Identidad(sub="g", rol="gerente")) as conn:
        cal = calendario_de(conn, 1)
    calendario.bloquear(cal, a_hora(dia, 9), a_hora(dia, 10))
    r = agendar(url_citas, dia, "09:30")
    assert r.codigo == "CONFLICTO" and citas(base) == []


def test_mismo_horario_dos_veces_es_conflicto(url_citas, base):
    dia = proximo(1)
    assert not agendar(url_citas, dia, "09:00", cliente_id=1).isError
    r = agendar(url_citas, dia, "09:05", cliente_id=2)          # se traslapa con 09:00-09:10
    assert r.codigo == "CONFLICTO"
    assert len(citas(base)) == 1


def test_citas_pegadas_no_chocan(url_citas):
    dia = proximo(1)
    assert not agendar(url_citas, dia, "09:00", cliente_id=1).isError
    assert not agendar(url_citas, dia, "09:10", cliente_id=2).isError


def test_misma_hora_en_otra_sucursal_no_choca(url_citas):
    dia = proximo(1)
    assert not agendar(url_citas, dia, "09:00", sucursal=1, cliente_id=1).isError
    assert not agendar(url_citas, dia, "09:00", sucursal=2, cliente_id=2).isError


def test_cero_dobles_reservas_si_muchos_clientes_agendan_a_la_vez(url_citas, base):
    dia = proximo(4)
    resultados = []

    def intentar(n):
        resultados.append(herramienta(url_citas, "agendar_cita",
                          {"servicio": "asesoria", "sucursal": 1, "inicio": f"{dia}T11:00"},
                          rol="cliente", cliente_id=100 + n))

    hilos = [threading.Thread(target=intentar, args=(n,)) for n in range(8)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    ganadores = [r for r in resultados if not r.isError]
    assert len(ganadores) == 1
    assert {r.codigo for r in resultados if r.isError} == {"CONFLICTO"}
    assert len(citas(base)) == 1
