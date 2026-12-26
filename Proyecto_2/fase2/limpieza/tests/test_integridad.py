import pandas as pd

from limpieza.config import Referencia
from limpieza.integridad import tratar_referencias


def test_huerfana_se_excluye(tabla, rep):
    df = pd.DataFrame({"id": [1, 2, 3], "padre": [10, 99, 10]})
    sal = tratar_referencias(df, tabla(referencias=(Referencia("padre", "p", "id"),)), {"p": pd.DataFrame({"id": [10]})}, rep)
    assert sal["id"].tolist() == [1, 3] and rep.pasos["integridad"]["huerfanas_excluidas"] == 1


def test_huerfana_se_anula_y_el_nulo_no_cuenta(tabla, rep):
    df = pd.DataFrame({"id": [1, 2, 3], "padre": [10.0, 99.0, None]})
    sal = tratar_referencias(df, tabla(referencias=(Referencia("padre", "p", "id", decision="anular"),)),
                             {"p": pd.DataFrame({"id": [10]})}, rep)
    assert len(sal) == 3 and sal["padre"].isna().tolist() == [False, True, True]
    assert rep.pasos["integridad"]["huerfanas_anuladas"] == 1


def test_sin_tabla_padre_se_advierte(tabla, rep):
    df = pd.DataFrame({"padre": [1]})
    assert len(tratar_referencias(df, tabla(referencias=(Referencia("padre", "p", "id"),)), {}, rep)) == 1
    assert rep.advertencias
