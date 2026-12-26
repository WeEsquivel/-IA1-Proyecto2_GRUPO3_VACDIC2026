import pandas as pd

from limpieza.config import Config, Nombre
from limpieza.nombres import calcular_equivalencias, unificar_nombres
from limpieza.texto import espacios, normalizar


def test_variantes_de_un_laboratorio(cfg):
    s = pd.Series(["Bayer"] * 5 + ["BAYER S.A.", "bayer", "Bayer S.A.", "Bayér"])
    mapa = calcular_equivalencias(s, cfg)
    assert set(mapa.values()) == {"Bayer"}
    assert {"BAYER S.A.", "bayer", "Bayer S.A.", "Bayér"} <= set(mapa)


def test_nombres_distintos_no_se_mezclan(cfg):
    s = pd.Series(["Bayer", "Pfizer", "Genfar", "Stark Industries Farma", "Oscorp", "Laboratorios Wakanda"])
    assert calcular_equivalencias(s, cfg) == {}


def test_prefijos_y_sufijos_de_empresa(cfg):
    mapa = calcular_equivalencias(pd.Series(["Wakanda", "Wakanda", "Laboratorios Wakanda", "WAKANDA LTDA."]), cfg)
    assert set(mapa.values()) == {"Wakanda"}


def test_canonico_es_la_forma_mas_frecuente_entre_las_limpias(cfg):
    mapa = calcular_equivalencias(pd.Series(["Genfar"] * 3 + ["GENFAR"] * 2 + ["Genfar S.A."] * 4), cfg)
    assert mapa == {"GENFAR": "Genfar", "Genfar S.A.": "Genfar"}


def test_sin_formas_limpias_gana_la_mas_frecuente(cfg):
    mapa = calcular_equivalencias(pd.Series(["Genfar S.A."] * 3 + ["GENFAR S.A."] * 2), cfg)
    assert mapa == {"GENFAR S.A.": "Genfar S.A."}


def test_empate_prefiere_mixta_sobre_mayusculas(cfg):
    mapa = calcular_equivalencias(pd.Series(["BAYER", "Bayer"]), cfg)
    assert mapa == {"BAYER": "Bayer"}


def test_tabla_de_equivalencias_manda(cfg):
    s = pd.Series(["Bayer"] * 5 + ["Bayr AG", "bayer farma"])
    mapa = calcular_equivalencias(s, cfg, explicitas={"Bayr AG": "Bayer", "BAYER FARMA": "Bayer"})
    assert mapa == {"Bayr AG": "Bayer", "bayer farma": "Bayer"}


def test_equivalencia_explicita_con_nombre_distinto_al_frecuente(cfg):
    s = pd.Series(["Bayer"] * 4 + ["Bayer HealthCare"])
    mapa = calcular_equivalencias(s, cfg, explicitas={"Bayer": "Bayer HealthCare"})
    assert mapa == {"Bayer": "Bayer HealthCare"}


def test_difuso_funde_errores_de_tecleo(cfg):
    s = pd.Series(["Genfar"] * 5 + ["Genfaar", "Genfar"])
    assert calcular_equivalencias(s, cfg) == {}
    assert calcular_equivalencias(s, cfg, difuso=True, umbral=0.88) == {"Genfaar": "Genfar"}


def test_difuso_no_funde_nombres_distintos(cfg):
    s = pd.Series(["Pfizer", "Bayer", "Oscorp", "Genfar"])
    assert calcular_equivalencias(s, cfg, difuso=True, umbral=0.88) == {}


def test_unificar_nombres_reescribe_y_reporta(tabla, cfg, rep):
    df = pd.DataFrame({"id": range(5), "nombre": ["Bayer", "BAYER S.A.", "bayer ", "Pfizer", None]})
    df["nombre"] = df["nombre"].map(lambda v: espacios(v) if isinstance(v, str) else v)
    sal = unificar_nombres(df, tabla(nombres=(Nombre("nombre"),)), cfg, rep)
    assert sal["nombre"].tolist()[:4] == ["Bayer", "Bayer", "Bayer", "Pfizer"] and pd.isna(sal["nombre"].iloc[4])
    assert rep.pasos["nombres"]["unificados"] == 2
    assert rep.pasos["nombres"]["equivalencias"]["nombre"] == {"BAYER S.A.": "Bayer", "bayer": "Bayer"}


def test_equivalencias_desde_la_configuracion(tabla, rep):
    cfg = Config(tablas={}, equivalencias={("t", "nombre"): {"Bayr": "Bayer"}})
    df = pd.DataFrame({"nombre": ["Bayer", "Bayer", "Bayr"]})
    assert unificar_nombres(df, tabla(nombres=(Nombre("nombre"),)), cfg, rep)["nombre"].tolist() == ["Bayer"] * 3


def test_datos_consistentes_no_cambian(tabla, cfg, rep):
    df = pd.DataFrame({"nombre": ["Bayer", "Genfar", "Pfizer", "Bayer"]})
    sal = unificar_nombres(df, tabla(nombres=(Nombre("nombre", difuso=True),)), cfg, rep)
    pd.testing.assert_frame_equal(sal, df)
    assert "nombres" not in rep.pasos or not rep.pasos["nombres"]


def test_normalizar_texto():
    assert normalizar("  Farmacéutica  DE-Latveria ") == "farmaceutica de latveria"
    assert espacios("a \u00a0  b ") == "a b"


def test_prefiere_la_forma_sin_sufijo_de_empresa(cfg):
    s = pd.Series(["Pfizer Inc."] * 3 + ["Pfizer"] * 2 + ["PFIZER"])
    assert set(calcular_equivalencias(s, cfg).values()) == {"Pfizer"}


def test_genero_con_tabla_de_equivalencias(tabla, rep):
    cfg = Config(tablas={}, equivalencias={("t", "genero"): {"femenino": "F", "mujer": "F", "masculino": "M", "hombre": "M"}})
    df = pd.DataFrame({"genero": ["F", "M", "Femenino", "mujer", "hombre", "Masculino", "f", "m", "F"]})
    sal = unificar_nombres(df, tabla(nombres=(Nombre("genero"),)), cfg, rep)
    assert sal["genero"].tolist() == ["F", "M", "F", "F", "M", "M", "F", "M", "F"]
