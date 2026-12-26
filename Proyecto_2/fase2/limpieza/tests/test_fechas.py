from datetime import datetime

import pandas as pd
import pytest

from limpieza.fechas import convertir_fechas, leer_fecha, tratar_fechas
from limpieza.config import OrdenFechas


@pytest.mark.parametrize("texto,esperado", [
    ("2026-01-31", datetime(2026, 1, 31)),
    ("2026/01/31", datetime(2026, 1, 31)),
    ("2026-01-31 10:30:15", datetime(2026, 1, 31, 10, 30, 15)),
    ("2026-01-31T10:30:15", datetime(2026, 1, 31, 10, 30, 15)),
    ("2026-01-31 10:30:15.250000", datetime(2026, 1, 31, 10, 30, 15, 250000)),
    ("31/01/2026", datetime(2026, 1, 31)),
    ("31-01-2026", datetime(2026, 1, 31)),
    ("31.01.2026", datetime(2026, 1, 31)),
    ("31/01/26", datetime(2026, 1, 31)),
    ("01/31/2026", datetime(2026, 1, 31)),            # solo puede ser mes/día
    ("5 de enero de 2026", datetime(2026, 1, 5)),
    ("05-ene-2026", datetime(2026, 1, 5)),
    ("enero 5, 2026", datetime(2026, 1, 5)),
    ("20260131", datetime(2026, 1, 31)),
    ("31/01/2026 3:05 pm", datetime(2026, 1, 31, 15, 5)),
])
def test_formatos_validos(texto, esperado):
    assert leer_fecha(texto)[0] == esperado


@pytest.mark.parametrize("texto", ["31/02/2026", "2026-13-01", "2026-02-30", "32/01/2026", "99/99/2026",
                                   "ayer", "", "0000-00-00", "13/13/2026", "2026-01-31 25:00:00"])
def test_fechas_imposibles_se_rechazan(texto):
    assert leer_fecha(texto)[0] is None


def test_ambigua_usa_dia_primero_y_se_cuenta(cfg):
    s = pd.Series(["05/01/2026", "31/01/2026", "2026-01-05"])
    sal, est, _ = convertir_fechas(s, cfg)
    assert sal.iloc[0] == pd.Timestamp("2026-01-05") and est["ambiguas"] == 1


def test_ambigua_con_mes_primero(cfg_mes_primero):
    sal, est, _ = convertir_fechas(pd.Series(["05/01/2026"]), cfg_mes_primero)
    assert sal.iloc[0] == pd.Timestamp("2026-05-01") and est["ambiguas"] == 1


def test_estadisticas_formatos_mezclados(cfg):
    s = pd.Series(["2026-01-05", "05/01/2026", "5 de enero de 2026", "30/02/2026", None, "basura"])
    sal, est, ejemplos = convertir_fechas(s, cfg)
    assert sal.dropna().nunique() == 1
    assert est["corregidas"] == 2 and est["rechazadas"] == 2
    assert sal.isna().tolist() == [False, False, False, True, True, True]
    assert set(ejemplos) == {"30/02/2026", "basura"}


def test_anio_fuera_de_rango_se_rechaza(cfg):
    sal, est, _ = convertir_fechas(pd.Series(["1800-01-01", "2500-01-01", "2026-01-01"]), cfg)
    assert est["rechazadas"] == 2 and sal.notna().sum() == 1


def test_fecha_futura_cercana_no_se_rechaza(cfg):
    sal, est, _ = convertir_fechas(pd.Series(["2031-06-30"]), cfg)
    assert est["rechazadas"] == 0 and sal.notna().all()


def test_columna_ya_fecha_solo_revisa_rango(cfg):
    s = pd.Series([pd.Timestamp("2026-01-01 08:11:56.105227"), pd.Timestamp("1800-01-01")])
    sal, est, _ = convertir_fechas(s, cfg)
    assert sal.iloc[0] == s.iloc[0] and pd.isna(sal.iloc[1]) and est["rechazadas"] == 1


def test_objetos_date_de_la_base_pasan_igual(cfg):
    from datetime import date
    sal, est, _ = convertir_fechas(pd.Series([date(2026, 1, 5), None], dtype=object), cfg)
    assert sal.iloc[0] == pd.Timestamp("2026-01-05") and est["corregidas"] == 0


def test_fecha_fin_anterior_al_inicio(tabla, cfg, rep):
    df = pd.DataFrame({"i": pd.to_datetime(["2026-01-10", "2026-01-10"]), "f": pd.to_datetime(["2026-01-05", "2026-01-20"])})
    t = tabla(orden_fechas=(OrdenFechas("i", "f", decision="corregir"),))
    sal = tratar_fechas(df, t, cfg, rep)
    assert sal["f"].isna().tolist() == [True, False] and len(sal) == 2
    t2 = tabla(orden_fechas=(OrdenFechas("i", "f", decision="excluir"),))
    assert len(tratar_fechas(df, t2, cfg, rep)) == 1


def test_tratar_fechas_reporta_y_deja_nulo_el_imposible(tabla, cfg, rep):
    df = pd.DataFrame({"f": ["2026-01-05", "05/01/2026", "31/02/2026"]})
    sal = tratar_fechas(df, tabla(columnas={"f": "fecha"}), cfg, rep)
    assert sal["f"].isna().tolist() == [False, False, True]
    assert rep.pasos["fechas"]["corregidas"] == 1 and rep.pasos["fechas"]["rechazadas"] == 1
    assert any("31/02/2026" in a for a in rep.advertencias)


def test_anio_de_dos_digitos_nunca_nace_en_el_futuro(cfg):
    from dataclasses import replace
    c = replace(cfg, anio_pivote=26)
    s = pd.Series(["14-08-50", "19-07-00", "01-02-04", "09-03-91", "27-02-26", "27-02-27"])
    sal, _, _ = convertir_fechas(s, c)
    assert [d.year for d in sal] == [1950, 2000, 2004, 1991, 2026, 1927]


def test_fecha_centinela_de_excel_se_rechaza(cfg):
    sal, est, _ = convertir_fechas(pd.Series(["1900-01-01", "1990-05-05"]), cfg)
    assert est["rechazadas"] == 1 and pd.isna(sal.iloc[0])
