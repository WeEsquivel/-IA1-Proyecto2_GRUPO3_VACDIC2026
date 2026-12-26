"""El módulo no depende de la farmacia: con solo una Config limpia las tablas de otra base.

La base de ejemplo es la de una clínica (pacientes y consultas). Las tres reglas de este Issue
—nulos, duplicados y fechas— se aplican por configuración, sin tocar el código.
"""
import pandas as pd
import pytest

from limpieza import limpiar_base
from limpieza.config import Config, Tabla


def _tabla(filas, columnas):
    return pd.DataFrame(filas, columns=columnas, dtype=str)


@pytest.fixture(scope="module")
def clinica():
    cfg = Config(
        version_reglas="prueba-clinica",
        tablas={
            "paciente": Tabla(
                "paciente",
                columnas={"paciente_id": "entero", "nombre": "texto", "correo": "texto", "nacimiento": "fecha",
                          "peso_kg": "decimal"},
                clave_primaria=("paciente_id",),
                obligatorias=("paciente_id", "nombre"),
                imputar={"peso_kg": "mediana"},
                clave_unica=("correo",),
            ),
            "consulta": Tabla(
                "consulta",
                columnas={"consulta_id": "entero", "paciente_id": "entero", "fecha": "fecha", "motivo": "texto"},
                clave_primaria=("consulta_id",),
                obligatorias=("consulta_id", "fecha"),
                clave_logica=("paciente_id", "fecha", "motivo"),
                logica_exige=("paciente_id", "fecha"),
            ),
        })
    pacientes = _tabla([
        ["1", "Ana López", "ana@x.com", "05/01/1990", "60"],
        ["2", "Luis Pérez", "luis@x.com", "1985-07-20", "80"],
        ["3", "Marta Ruiz", "marta@x.com", "3 de marzo de 1979", "N/A"],      # peso nulo: se imputa
        ["3", "Marta Ruiz", "marta@x.com", "3 de marzo de 1979", "N/A"],      # duplicado exacto
        ["4", "Ana López", "ana@x.com", "1990-01-05", "61"],                  # mismo correo que el 1
        ["", "Sin llave", "s@x.com", "2000-01-01", "70"],                     # llave vacía: se elimina
        ["5", "Pedro Gil", "pedro@x.com", "31/02/1990", "75"],                # fecha imposible
        ["6", "Rosa Mena", "rosa@x.com", "1900-01-01", "55"],                 # «sin fecha» de Excel
    ], ["paciente_id", "nombre", "correo", "nacimiento", "peso_kg"])
    consultas = _tabla([
        ["1", "1", "2026-02-01", "control"],
        ["2", "1", "01/02/2026", "control"],                                   # misma consulta, otro formato
        ["3", "2", "2026-02-02", "dolor"],
        ["4", "2", "", "dolor"],                                               # sin fecha: se elimina
        ["5", "3", "2026/02/03", "fiebre"],
    ], ["consulta_id", "paciente_id", "fecha", "motivo"])
    return limpiar_base({"paciente": pacientes, "consulta": consultas}, cfg, "clinica")


def test_nulos_obligatorio_se_elimina_y_numerico_se_imputa(clinica):
    limpias, rep = clinica
    p = limpias["paciente"].set_index("paciente_id")
    assert "" not in p.index.astype(str) and p["peso_kg"].notna().all()
    assert p.loc[3, "peso_kg"] == 61.0                      # mediana de 55, 60, 61, 75, 80
    assert rep.tablas["paciente"].pasos["nulos"]["eliminadas"] == 1
    assert rep.tablas["paciente"].pasos["nulos"]["imputados"] == {"peso_kg": 2}     # las dos copias de Marta, antes de quitar el duplicado


def test_cada_decision_de_nulos_queda_justificada(clinica):
    _, rep = clinica
    texto = " ".join(rep.tablas["paciente"].decisiones)
    assert "`paciente_id` es obligatorio" in texto and "no se puede inferir" in texto
    assert "`peso_kg` se imputa con mediana" in texto and "resistente a valores extremos" in texto


def test_duplicado_exacto_y_por_clave_unica(clinica):
    limpias, rep = clinica
    paso = rep.tablas["paciente"].pasos["duplicados"]
    assert paso["exactos"] == 1 and paso["por_clave"] == 1
    assert limpias["paciente"]["correo"].is_unique


def test_duplicado_logico_entre_formatos_de_fecha_distintos(clinica):
    limpias, rep = clinica
    c = limpias["consulta"]
    assert c["consulta_id"].tolist() == [1, 3, 5]
    assert rep.tablas["consulta"].pasos["duplicados"]["logicos"] == 1


def test_fechas_quedan_en_un_solo_formato_y_las_imposibles_se_rechazan(clinica):
    limpias, rep = clinica
    p = limpias["paciente"].set_index("paciente_id")
    assert p.loc[1, "nacimiento"] == pd.Timestamp("1990-01-05")
    assert p.loc[3, "nacimiento"] == pd.Timestamp("1979-03-03")
    assert pd.api.types.is_datetime64_any_dtype(limpias["paciente"]["nacimiento"])
    assert pd.isna(p.loc[5, "nacimiento"]) and pd.isna(p.loc[6, "nacimiento"])      # 31/02 y 1900-01-01
    assert rep.tablas["paciente"].pasos["fechas"]["rechazadas"] == 2
    assert limpias["consulta"]["fecha"].dt.strftime("%Y-%m-%d").tolist() == ["2026-02-01", "2026-02-02", "2026-02-03"]


def test_lo_eliminado_queda_en_rechazados_con_su_motivo(clinica):
    _, rep = clinica
    assert rep.tablas["consulta"].rechazadas and rep.tablas["paciente"].rechazadas
