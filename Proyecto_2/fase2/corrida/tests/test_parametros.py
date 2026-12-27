import json

import pytest

from corrida.parametros import ErrorDeParametros, MODELOS_DEFECTO, cargar_parametros

CLAVE = "clave-de-prueba-no-real"
ENTORNO_BASE = {"ROBOTIN_GERENTE_PASSWORD": CLAVE}


def cargar(argv=(), entorno=None):
    return cargar_parametros(list(argv), {**ENTORNO_BASE, **(entorno or {})})


def test_valores_por_defecto():
    p, clave = cargar()
    assert clave == CLAVE
    assert (p.conexion.host, p.conexion.puerto, p.conexion.nombre, p.conexion.usuario) == (
        "localhost", 5432, "farmacia", "robotin_gerente")
    assert p.fecha_corte is None and p.corte_test is None and p.umbral is None
    assert (p.regresion, p.clasificador, p.criterio_umbral) == ("auto", "gradient_boosting", "f1")
    assert p.pasos == ("pronostico", "abandono", "reglas", "reporte") and p.limpiar is True
    assert p.salida_modelos == str(MODELOS_DEFECTO)


def test_la_clave_es_obligatoria_y_solo_viene_del_entorno():
    with pytest.raises(ErrorDeParametros, match="ROBOTIN_GERENTE_PASSWORD"):
        cargar_parametros([], {})
    with pytest.raises(SystemExit):
        cargar(["--clave", "x"])


def test_la_clave_no_se_acepta_en_el_archivo(tmp_path):
    archivo = tmp_path / "c.json"
    archivo.write_text(json.dumps({"conexion": {"host": "h", "clave": "x"}}), encoding="utf-8")
    with pytest.raises(ErrorDeParametros, match="contraseña"):
        cargar(["--config", str(archivo)])


def test_la_clave_no_aparece_en_los_parametros_publicos():
    p, clave = cargar()
    assert clave not in json.dumps(p.publicos())


def test_prioridad_archivo_entorno_y_argumentos(tmp_path):
    archivo = tmp_path / "c.json"
    archivo.write_text(json.dumps({"conexion": {"host": "del-archivo", "puerto": 6000},
                                   "fecha_corte": "2026-01-31", "regresion": "ridge", "umbral": 0.3}),
                       encoding="utf-8")
    p, _ = cargar(["--config", str(archivo)])
    assert (p.conexion.host, p.conexion.puerto, p.fecha_corte, p.regresion, p.umbral) == (
        "del-archivo", 6000, "2026-01-31", "ridge", 0.3)

    p, _ = cargar(["--config", str(archivo)], {"FARMACIA_DB_HOST": "del-entorno", "PIPELINE_FECHA_CORTE": "2026-02-28",
                                               "PIPELINE_REGRESION": "poisson"})
    assert (p.conexion.host, p.fecha_corte, p.regresion) == ("del-archivo", "2026-02-28", "poisson")

    p, _ = cargar(["--config", str(archivo), "--host", "cli", "--fecha-corte", "2026-03-31", "--regresion", "bosque",
                   "--umbral", "auto"], {"PIPELINE_FECHA_CORTE": "2026-02-28"})
    assert (p.conexion.host, p.fecha_corte, p.regresion, p.umbral) == ("cli", "2026-03-31", "bosque", None)


def test_entorno_de_conexion_y_nombres_del_notebook():
    p, _ = cargar(entorno={"FARMACIA_DB_HOST": "10.0.0.5", "FARMACIA_DB_PUERTO": "5433",
                           "FARMACIA_DB_NOMBRE": "otra", "FARMACIA_DB_USUARIO": "u", "FECHA_CORTE": "2026-05-31",
                           "MODELO": "ridge"})
    assert (p.conexion.host, p.conexion.puerto, p.conexion.nombre, p.conexion.usuario) == ("10.0.0.5", 5433, "otra", "u")
    assert (p.fecha_corte, p.regresion) == ("2026-05-31", "ridge")


def test_url_de_la_base_trae_conexion_y_clave():
    p, clave = cargar_parametros([], {"FARMACIA_DB_URL": "postgresql+psycopg://alguien:secreta@srv:6543/otra"})
    assert (p.conexion.host, p.conexion.puerto, p.conexion.nombre, p.conexion.usuario) == ("srv", 6543, "otra", "alguien")
    assert clave == "secreta"


@pytest.mark.parametrize("argv, mensaje", [
    (["--fecha-corte", "31/01/2026"], "fecha_corte"),
    (["--corte-test", "ayer"], "corte_test"),
    (["--umbral", "1.5"], "umbral"),
    (["--umbral", "0"], "umbral"),
    (["--umbral", "alto"], "umbral"),
    (["--horizonte-dias", "0"], "horizonte_dias"),
    (["--semilla", "x"], "semilla"),
    (["--limpiar", "no", "--pasos", "reporte,magia"], "pasos"),
    (["--fecha-corte", "2026-01-31", "--corte-test", "2026-02-01"], "corte_test"),
])
def test_valores_invalidos(argv, mensaje):
    with pytest.raises(ErrorDeParametros, match=mensaje):
        cargar(argv)


def test_modelos_invalidos_los_rechaza_el_parser():
    for opcion, valor in (("--regresion", "magia"), ("--clasificador", "magia"), ("--criterio-umbral", "magia")):
        with pytest.raises(SystemExit):
            cargar([opcion, valor])


def test_pasos_se_ordenan_y_limpiar_acepta_si_no():
    p, _ = cargar(["--pasos", "reporte, pronostico", "--limpiar", "no"])
    assert p.pasos == ("pronostico", "reporte") and p.limpiar is False
    p, _ = cargar(entorno={"PIPELINE_LIMPIAR": "false"})
    assert p.limpiar is False


def test_archivo_con_parametros_desconocidos_o_ilegible(tmp_path):
    archivo = tmp_path / "c.json"
    archivo.write_text(json.dumps({"fecha_cortee": "2026-01-01"}), encoding="utf-8")
    with pytest.raises(ErrorDeParametros, match="desconocidos"):
        cargar(["--config", str(archivo)])
    archivo.write_text("{no es json", encoding="utf-8")
    with pytest.raises(ErrorDeParametros, match="JSON"):
        cargar(["--config", str(archivo)])
    with pytest.raises(ErrorDeParametros, match="No se pudo leer"):
        cargar(["--config", str(tmp_path / "no_existe.json")])


def test_el_ejemplo_del_repositorio_es_valido():
    from pathlib import Path
    ejemplo = Path(__file__).resolve().parents[1] / "corrida.ejemplo.json"
    p, _ = cargar(["--config", str(ejemplo)])
    assert p.conexion.nombre == "farmacia" and p.umbral is None
