import numpy as np
import pandas as pd

from limpieza.atipicos import tratar_iqr, tratar_rangos
from limpieza.config import Iqr, Rango


def test_cantidad_negativa_se_excluye(tabla, rep):
    df = pd.DataFrame({"cantidad": [1, 2, -3, 0]})
    sal = tratar_rangos(df, tabla(rangos=(Rango("cantidad", minimo=0, minimo_exclusivo=True),)), rep)
    assert sal["cantidad"].tolist() == [1, 2]
    assert rep.pasos["atipicos"]["excluidos"] == 2 and rep.pasos["atipicos"]["detectados_rango"] == {"cantidad": 2}
    assert len(rep.rechazadas[0]) == 2


def test_precio_cero_se_corrige_con_la_mediana_del_producto(tabla, rep):
    df = pd.DataFrame({"p": [1, 1, 1, 2, 2], "precio": [10.0, 10.0, 0.0, 50.0, 50.0]})
    sal = tratar_rangos(df, tabla(rangos=(Rango("precio", minimo=0, minimo_exclusivo=True, grupo="p", decision="corregir"),)), rep)
    assert sal["precio"].tolist() == [10.0, 10.0, 10.0, 50.0, 50.0]
    assert rep.pasos["atipicos"]["corregidos"] == 1


def test_descuento_fuera_de_0_100(tabla, rep):
    df = pd.DataFrame({"d": [0, 30, 100, 150, -5]})
    sal = tratar_rangos(df, tabla(rangos=(Rango("d", minimo=0, maximo=100),)), rep)
    assert sal["d"].tolist() == [0, 30, 100]


def test_valores_en_el_limite_son_validos(tabla, rep):
    df = pd.DataFrame({"e": [0, 1]})
    assert len(tratar_rangos(df, tabla(rangos=(Rango("e", minimo=0),)), rep)) == 2


def test_decision_conservar_no_toca_pero_reporta(tabla, rep):
    df = pd.DataFrame({"e": [-1, 5]})
    sal = tratar_rangos(df, tabla(rangos=(Rango("e", minimo=0, decision="conservar"),)), rep)
    assert len(sal) == 2 and rep.pasos["atipicos"]["detectados_rango"] == {"e": 1}


def test_corregir_sin_valores_validos_excluye(tabla, rep):
    df = pd.DataFrame({"precio": [0.0, 0.0]})
    sal = tratar_rangos(df, tabla(rangos=(Rango("precio", minimo=0, minimo_exclusivo=True, decision="corregir"),)), rep)
    assert len(sal) == 0


def test_iqr_detecta_precio_cien_veces_mayor(tabla, rep):
    df = pd.DataFrame({"g": ["a"] * 10 + ["b"] * 10, "precio": [10.0] * 9 + [1000.0] + [20.0] * 10})
    sal = tratar_iqr(df, tabla(iqr=(Iqr("precio", grupo="g", decision="corregir"),)), rep)
    assert sal["precio"].tolist() == [10.0] * 10 + [20.0] * 10
    assert rep.pasos["atipicos"]["corregidos"] == 1


def test_iqr_con_dispersion_real(tabla, rep):
    df = pd.DataFrame({"x": [10, 11, 12, 11, 10, 12, 11, 10, 11, 500]})
    sal = tratar_iqr(df, tabla(iqr=(Iqr("x", decision="excluir"),)), rep)
    assert 500 not in sal["x"].tolist() and len(sal) == 9


def test_iqr_respeta_grupos_chicos(tabla, rep):
    df = pd.DataFrame({"x": [1.0, 1.0, 900.0]})
    assert len(tratar_iqr(df, tabla(iqr=(Iqr("x", decision="excluir", min_grupo=8),)), rep)) == 3


def test_iqr_no_marca_datos_constantes(tabla, rep):
    df = pd.DataFrame({"x": [82.0] * 20})
    assert len(tratar_iqr(df, tabla(iqr=(Iqr("x", decision="excluir"),)), rep)) == 20


def test_iqr_conservar_solo_reporta(tabla, rep):
    df = pd.DataFrame({"x": [10, 11, 12, 11, 10, 12, 11, 10, 11, 500]})
    sal = tratar_iqr(df, tabla(iqr=(Iqr("x", decision="conservar"),)), rep)
    assert len(sal) == 10 and rep.pasos["atipicos"]["detectados_iqr"] == {"x": 1}


def test_datos_validos_no_cambian(tabla, rep):
    df = pd.DataFrame({"c": [1, 2, 3], "p": [10.0, 10.5, 11.0]})
    t = tabla(rangos=(Rango("c", minimo=0, minimo_exclusivo=True),), iqr=(Iqr("p", decision="excluir"),))
    pd.testing.assert_frame_equal(tratar_iqr(tratar_rangos(df, t, rep), t, rep), df)


def test_columna_entera_con_nulos_se_corrige_sin_romper(tabla, rep):
    df = pd.DataFrame({"g": ["a"] * 4, "n": pd.array([5, 5, -1, None], dtype="Int64")})
    sal = tratar_rangos(df, tabla(rangos=(Rango("n", minimo=0, grupo="g", decision="corregir"),)), rep)
    assert sal["n"].tolist()[:3] == [5, 5, 5]
