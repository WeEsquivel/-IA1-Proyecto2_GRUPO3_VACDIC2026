import numpy as np
import pandas as pd

from limpieza.nulos import tratar_nulos
from limpieza.tipos import es_nulo_crudo, limpiar_texto
from limpieza.config import Config


def test_tokens_de_nulo_se_reconocen(cfg):
    s = pd.Series(["a", "", "N/A", " null ", "-", "None", "nan", "valor", None])
    nueva, tokens, _ = limpiar_texto(s, cfg.tokens_nulos)
    assert nueva.isna().tolist() == [False, True, True, True, True, True, True, False, True]
    assert tokens == 6
    assert es_nulo_crudo(s, cfg.tokens_nulos).sum() == 7


def test_obligatorio_nulo_elimina_la_fila(tabla, rep):
    df = pd.DataFrame({"id": [1, 2, None], "x": [1, 2, 3]})
    sal = tratar_nulos(df, tabla(obligatorias=("id",)), rep)
    assert sal["id"].tolist() == [1, 2]
    assert rep.pasos["nulos"]["eliminadas"] == 1
    assert len(rep.rechazadas[0]) == 1


def test_nulo_permitido_se_conserva(tabla, rep):
    df = pd.DataFrame({"id": [1, 2], "cliente": [5.0, np.nan]})
    sal = tratar_nulos(df, tabla(obligatorias=("id",)), rep)
    assert sal["cliente"].isna().sum() == 1
    assert "nulos" not in rep.pasos or not rep.pasos["nulos"]


def test_imputa_con_mediana(tabla, rep):
    df = pd.DataFrame({"p": [10.0, 20.0, 30.0, np.nan]})
    sal = tratar_nulos(df, tabla(imputar={"p": "mediana"}), rep)
    assert sal["p"].tolist() == [10.0, 20.0, 30.0, 20.0]
    assert rep.pasos["nulos"]["imputados"] == {"p": 1}


def test_imputa_con_mediana_del_grupo(tabla, rep):
    df = pd.DataFrame({"g": ["a", "a", "a", "b", "b", "b"], "p": [1.0, 3.0, np.nan, 100.0, 300.0, np.nan]})
    sal = tratar_nulos(df, tabla(imputar={"p": "mediana_por:g"}), rep)
    assert sal["p"].tolist() == [1.0, 3.0, 2.0, 100.0, 300.0, 200.0]


def test_imputa_moda_cero_y_constante(tabla, rep):
    df = pd.DataFrame({"c": ["x", "x", "y", None], "d": [0.0, 5.0, np.nan, 5.0], "e": ["a", None, "b", "c"]})
    sal = tratar_nulos(df, tabla(imputar={"c": "moda", "d": "cero", "e": "constante:sin dato"}), rep)
    assert sal["c"].tolist() == ["x", "x", "y", "x"]
    assert sal["d"].tolist() == [0.0, 5.0, 0.0, 5.0]
    assert sal["e"].tolist() == ["a", "sin dato", "b", "c"]


def test_la_decision_queda_justificada_en_el_reporte(tabla, rep):
    tratar_nulos(pd.DataFrame({"id": [1], "p": [1.0]}), tabla(obligatorias=("id",), imputar={"p": "mediana"}), rep)
    texto = " ".join(rep.decisiones)
    assert "`id` es obligatorio" in texto and "mediana" in texto


def test_datos_sin_nulos_no_cambian(tabla, rep):
    df = pd.DataFrame({"id": [1, 2], "p": [1.5, 2.5]})
    sal = tratar_nulos(df, tabla(obligatorias=("id",), imputar={"p": "mediana"}), rep)
    pd.testing.assert_frame_equal(sal, df)
