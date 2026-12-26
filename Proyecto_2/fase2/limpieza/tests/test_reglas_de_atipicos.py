"""Atípicos y nombres con la configuración real de la farmacia: cada decisión está justificada y
cada regla hace lo que dice."""
import pandas as pd
import pytest

from limpieza import CONFIG_FARMACIA, limpiar_base
from limpieza.config import DECISIONES, Config, Iqr, Nombre, Rango, Tabla


def _reglas():
    for tabla in CONFIG_FARMACIA.tablas.values():
        for r in tabla.rangos:
            yield tabla.nombre, "rango", r
        for r in tabla.iqr:
            yield tabla.nombre, "iqr", r
        for r in tabla.contrastes:
            yield tabla.nombre, "contraste", r
        for r in tabla.orden_fechas:
            yield tabla.nombre, "orden_fechas", r


def test_toda_regla_de_atipicos_usa_una_decision_valida():
    reglas = list(_reglas())
    assert reglas, "la configuración no define reglas de atípicos"
    for tabla, tipo, r in reglas:
        assert r.decision in DECISIONES, (tabla, tipo, r)


def test_toda_regla_que_corrige_o_excluye_explica_por_que():
    """La decisión justificada es parte del criterio: ningún atípico se trata sin motivo escrito."""
    sin_motivo = [(t, tipo, getattr(r, "columna", None)) for t, tipo, r in _reglas()
                  if r.decision in ("corregir", "excluir", "anular") and not r.motivo.strip()]
    assert sin_motivo == []


def test_el_iqr_usa_umbral_amplio_para_no_borrar_compras_grandes_normales():
    for _, _, r in (x for x in _reglas() if x[1] == "iqr" and x[0] == "detalle_venta"):
        assert r.k >= 3.0


def test_iqr_detecta_el_999_y_respeta_las_compras_grandes():
    cfg = Config(tablas={"d": Tabla("d", columnas={"g": "texto", "x": "entero"},
                                    iqr=(Iqr("x", grupo="g", k=10, min_grupo=5, decision="excluir"),))})
    x = [1, 2, 1, 3, 2, 1, 2, 12, 999]                # 12 es una compra grande normal
    df = pd.DataFrame({"g": ["a"] * len(x), "x": [str(v) for v in x]})
    limpias, rep = limpiar_base({"d": df}, cfg)
    assert 999 not in limpias["d"]["x"].tolist() and 12 in limpias["d"]["x"].tolist()
    assert rep.tablas["d"].pasos["atipicos"]["excluidos"] == 1


def test_iqr_en_grupo_casi_constante_usa_la_razon_con_la_mediana():
    cfg = Config(tablas={"d": Tabla("d", columnas={"g": "texto", "p": "decimal"},
                                    iqr=(Iqr("p", grupo="g", k=3, min_grupo=5, razon_constante=10, decision="excluir"),))})
    df = pd.DataFrame({"i": list("1234567"), "g": ["a"] * 7, "p": ["10", "10", "10", "10", "10", "10", "1000"]})
    cfg.tablas["d"] = Tabla("d", columnas={"i": "entero", "g": "texto", "p": "decimal"}, clave_primaria=("i",),
                            iqr=cfg.tablas["d"].iqr)
    limpias, _ = limpiar_base({"d": df}, cfg)
    assert limpias["d"]["p"].tolist() == [10.0] * 6


def test_grupos_chicos_no_se_evaluan():
    cfg = Config(tablas={"d": Tabla("d", columnas={"g": "texto", "p": "decimal"},
                                    iqr=(Iqr("p", grupo="g", k=3, min_grupo=8, decision="excluir"),))})
    df = pd.DataFrame({"g": ["a"] * 4, "p": ["1", "2", "3", "900"]})
    limpias, _ = limpiar_base({"d": df}, cfg)
    assert len(limpias["d"]) == 4


@pytest.mark.parametrize("decision,esperado", [("excluir", [5.0, 7.0]), ("corregir", [5.0, 7.0, 6.0]),
                                               ("conservar", [5.0, 7.0, -3.0])])
def test_rango_con_cada_decision(decision, esperado):
    cfg = Config(tablas={"d": Tabla("d", columnas={"p": "decimal"},
                                    rangos=(Rango("p", minimo=0, decision=decision, motivo="prueba"),))})
    limpias, rep = limpiar_base({"d": pd.DataFrame({"p": ["5", "7", "-3"]})}, cfg)
    assert limpias["d"]["p"].tolist() == esperado


def test_normaliza_laboratorios_con_tabla_de_equivalencias():
    cfg = Config(
        tablas={"producto": Tabla("producto", columnas={"producto_id": "entero", "laboratorio": "texto"},
                                  clave_primaria=("producto_id",), nombres=(Nombre("laboratorio"),))},
        equivalencias={("producto", "laboratorio"): {"mk": "Merck", "m.k.": "Merck"}})
    df = pd.DataFrame({"producto_id": ["1", "2", "3", "4"], "laboratorio": ["Merck", "MK", "m.k.", "Bayer"]})
    limpias, _ = limpiar_base({"producto": df}, cfg)
    assert limpias["producto"]["laboratorio"].tolist() == ["Merck", "Merck", "Merck", "Bayer"]


def test_normaliza_laboratorios_con_coincidencia_aproximada():
    cfg = Config(tablas={"producto": Tabla("producto", columnas={"producto_id": "entero", "laboratorio": "texto"},
                                           clave_primaria=("producto_id",),
                                           nombres=(Nombre("laboratorio", difuso=True),))})
    df = pd.DataFrame({"producto_id": ["1", "2", "3", "4"],
                       "laboratorio": ["Pfizer", "Pfizzer", "PFIZER Inc.", "Bayer"]})
    limpias, rep = limpiar_base({"producto": df}, cfg)
    assert limpias["producto"]["laboratorio"].tolist() == ["Pfizer", "Pfizer", "Pfizer", "Bayer"]
    assert rep.tablas["producto"].pasos["nombres"]["unificados"] >= 2


def test_nombres_distintos_no_se_confunden():
    cfg = Config(tablas={"producto": Tabla("producto", columnas={"producto_id": "entero", "laboratorio": "texto"},
                                           clave_primaria=("producto_id",),
                                           nombres=(Nombre("laboratorio", difuso=True),))})
    df = pd.DataFrame({"producto_id": ["1", "2"], "laboratorio": ["Bayer", "Bausch"]})
    limpias, _ = limpiar_base({"producto": df}, cfg)
    assert limpias["producto"]["laboratorio"].tolist() == ["Bayer", "Bausch"]
