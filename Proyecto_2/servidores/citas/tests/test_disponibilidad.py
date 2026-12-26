from datetime import timedelta

from .conftest import a_hora, herramienta, proximo


def test_listar_servicios_incluye_duracion_y_sucursales(url_citas):
    r = herramienta(url_citas, "listar_servicios", {})
    assert not r.isError
    por_clave = {s["servicio"]: s for s in r.structuredContent["servicios"]}
    assert set(por_clave) == {"vacunacion", "presion", "glucosa", "asesoria"}
    assert por_clave["vacunacion"]["duracion_min"] == 20
    assert [s["sucursal"] for s in por_clave["vacunacion"]["sucursales"]] == [1, 3]
    assert len(por_clave["presion"]["sucursales"]) == 4


def test_los_tres_roles_pueden_listar_y_consultar(url_citas):
    dia = proximo(1).isoformat()
    for rol in ("cliente", "farmaceutico", "gerente"):
        assert not herramienta(url_citas, "listar_servicios", {}, rol=rol).isError
        r = herramienta(url_citas, "consultar_disponibilidad",
                        {"servicio": "presion", "sucursal": 2, "fecha": dia}, rol=rol)
        assert not r.isError, rol


def test_respeta_el_horario_de_atencion_de_lunes_a_viernes(url_citas):
    # presión: 10 min, lunes 08:00-17:00 -> 54 espacios, el primero a las 08:00 y el último termina a las 17:00
    r = herramienta(url_citas, "consultar_disponibilidad",
                    {"servicio": "presion", "sucursal": "Zona 10", "fecha": proximo(1).isoformat()})
    libres = r.structuredContent["libres"]
    assert len(libres) == 54
    assert libres[0]["inicio"].endswith("08:00-06:00")
    assert libres[-1]["fin"].endswith("17:00-06:00")


def test_sabado_cierra_a_la_una_y_domingo_no_atiende(url_citas):
    sabado = herramienta(url_citas, "consultar_disponibilidad",
                         {"servicio": "presion", "sucursal": 1, "fecha": proximo(6).isoformat()})
    assert sabado.structuredContent["libres"][0]["inicio"].endswith("09:00-06:00")
    assert sabado.structuredContent["libres"][-1]["fin"].endswith("13:00-06:00")
    domingo = herramienta(url_citas, "consultar_disponibilidad",
                          {"servicio": "presion", "sucursal": 1, "fecha": proximo(7).isoformat()})
    assert domingo.structuredContent["libres"] == []
    assert "no atiende" in domingo.structuredContent["motivo"]


def test_descuenta_los_eventos_del_calendario_google(url_citas, calendario, base):
    dia = proximo(2)
    calendario.bloquear(calendario_de_sucursal(base, 1), a_hora(dia, 9), a_hora(dia, 10))
    r = herramienta(url_citas, "consultar_disponibilidad",
                    {"servicio": "asesoria", "sucursal": 1, "fecha": dia.isoformat()})
    inicios = [x["inicio"][11:16] for x in r.structuredContent["libres"]]
    assert "08:30" in inicios and "09:00" not in inicios and "09:30" not in inicios and "10:00" in inicios


def test_descuenta_las_citas_que_el_rol_puede_ver(url_citas, calendario, base):
    from server.autenticacion import Identidad
    dia = proximo(3)
    with base.transaccion(Identidad(sub="f", rol="farmaceutico", sucursal_id=2)) as conn:
        conn.execute("INSERT INTO agenda.cita (cliente_id, sucursal_id, servicio_id, inicio, fin, creada_por) "
                     "VALUES (5, 2, 'glucosa', %s, %s, 'farmaceutico')", (a_hora(dia, 8), a_hora(dia, 8, 15)))
    try:
        r = herramienta(url_citas, "consultar_disponibilidad",
                        {"servicio": "glucosa", "sucursal": 2, "fecha": dia.isoformat()},
                        rol="farmaceutico", sucursal_id=2)
        assert r.structuredContent["libres"][0]["inicio"].endswith("08:15-06:00")
    finally:
        with base.transaccion(Identidad(sub="f", rol="farmaceutico", sucursal_id=2)) as conn:
            conn.execute("UPDATE agenda.cita SET estado = 'cancelada' WHERE cliente_id = 5 AND sucursal_id = 2")


def test_fecha_pasada_se_rechaza(url_citas):
    ayer = (proximo(1) - timedelta(weeks=3)).isoformat()
    r = herramienta(url_citas, "consultar_disponibilidad", {"servicio": "presion", "sucursal": 1, "fecha": ayer})
    assert r.isError and r.structuredContent["codigo"] == "ARGUMENTO_INVALIDO"


def test_fecha_con_formato_malo_se_rechaza(url_citas):
    r = herramienta(url_citas, "consultar_disponibilidad", {"servicio": "presion", "sucursal": 1, "fecha": "25/12/2027"})
    assert r.isError and r.structuredContent["codigo"] == "ARGUMENTO_INVALIDO"


def test_servicio_o_sucursal_inexistente(url_citas):
    dia = proximo(1).isoformat()
    s = herramienta(url_citas, "consultar_disponibilidad", {"servicio": "botox", "sucursal": 1, "fecha": dia})
    assert s.structuredContent["codigo"] == "NO_ENCONTRADO"
    suc = herramienta(url_citas, "consultar_disponibilidad", {"servicio": "presion", "sucursal": 99, "fecha": dia})
    assert suc.structuredContent["codigo"] == "NO_ENCONTRADO"


def test_servicio_que_la_sucursal_no_ofrece(url_citas):
    r = herramienta(url_citas, "consultar_disponibilidad",
                    {"servicio": "vacunacion", "sucursal": 2, "fecha": proximo(1).isoformat()})
    assert r.structuredContent["codigo"] == "NO_DISPONIBLE"


def test_acepta_el_nombre_con_acentos_y_mayusculas(url_citas):
    r = herramienta(url_citas, "consultar_disponibilidad",
                    {"servicio": "VACUNACIÓN", "sucursal": "quetzaltenango", "fecha": proximo(1).isoformat()})
    assert not r.isError and r.structuredContent["sucursal"] == 3


def test_google_caido_es_dependencia_caida(url_citas, calendario):
    calendario.falla = True
    r = herramienta(url_citas, "consultar_disponibilidad",
                    {"servicio": "presion", "sucursal": 1, "fecha": proximo(1).isoformat()})
    assert r.structuredContent["codigo"] == "DEPENDENCIA_CAIDA"


def calendario_de_sucursal(base, sucursal):
    from server.autenticacion import Identidad
    from server.consultas import calendario_de
    with base.transaccion(Identidad(sub="g", rol="gerente")) as conn:
        return calendario_de(conn, sucursal)
