"""Reporte antes y después, una prueba por regla y datos limpios sin alterar."""
import json
from pathlib import Path

import pandas as pd
import pytest

from limpieza import CONFIG_FARMACIA, limpiar_base

from datos_sucios import base_sucia

AQUI = Path(__file__).parent


@pytest.fixture(scope="module")
def corrida():
    return limpiar_base(base_sucia(), CONFIG_FARMACIA, "prueba")


# ------------------------------------------------------------------ reporte
def test_el_reporte_trae_filas_y_nulos_antes_y_despues_por_tabla(corrida):
    _, rep = corrida
    for nombre, t in rep.a_dict()["tablas"].items():
        for clave in ("filas_antes", "filas_despues", "filas_quitadas", "nulos_antes", "nulos_despues"):
            assert clave in t, (nombre, clave)
        assert t["filas_antes"] - t["filas_despues"] == t["filas_quitadas"]


def test_el_reporte_cuenta_duplicados_fechas_atipicos_y_nombres(corrida):
    _, rep = corrida
    pasos = {n: t["pasos"] for n, t in rep.a_dict()["tablas"].items()}
    assert pasos["venta"]["duplicados"] == {"exactos": 1, "logicos": 1}
    assert pasos["venta"]["fechas"]["rechazadas"] == 1 and pasos["venta"]["fechas"]["corregidas"] >= 1
    assert pasos["venta"]["atipicos"]["excluidos"] == 1
    assert pasos["laboratorio"]["nombres"]["unificados"] == 2
    assert pasos["producto"]["nulos"]["imputados"]["precio_venta"] == 1


def test_los_nulos_cambian_entre_antes_y_despues(corrida):
    _, rep = corrida
    v = rep.a_dict()["tablas"]["venta"]
    assert v["nulos_antes"]["total"] == 1 and "total" not in v["nulos_despues"]
    p = rep.a_dict()["tablas"]["producto"]
    assert p["nulos_antes"]["precio_venta"] == 1 and "precio_venta" not in p["nulos_despues"]


def test_el_markdown_resume_antes_y_despues_de_cada_regla(corrida):
    _, rep = corrida
    md = rep.a_markdown()
    for texto in ("## Resumen antes y después", "Filas antes", "Filas después", "Nulos antes → después",
                  "Duplicados exactos", "Fechas corregidas", "Fechas rechazadas", "Atípicos tratados",
                  "Nombres unificados"):
        assert texto in md, texto
    for tabla in ("laboratorio", "producto", "sucursal", "venta", "detalle_venta"):
        assert f"`{tabla}`" in md or f"| {tabla} " in md, tabla


def test_el_reporte_se_guarda_en_json_y_markdown(corrida, tmp_path):
    _, rep = corrida
    carpeta = rep.guardar(tmp_path)
    datos = json.loads((carpeta / "reporte_limpieza.json").read_text(encoding="utf-8"))
    assert datos["version_reglas"] == rep.version_reglas and set(datos["tablas"]) == set(rep.tablas)
    assert (carpeta / "reporte_limpieza.md").read_text(encoding="utf-8").startswith("# Reporte de limpieza de datos")
    rechazados = pd.read_csv(carpeta / "rechazados" / "venta.csv")
    assert "motivo" in rechazados.columns and len(rechazados) >= 3


def test_cada_decision_del_reporte_dice_que_regla_se_aplico(corrida):
    _, rep = corrida
    decisiones = " ".join(d for t in rep.tablas.values() for d in t.decisiones)
    for clave in ("obligatorio", "Duplicado exacto", "Fechas:", "IQR", "se unifican"):
        assert clave in decisiones, clave


# ---------------------------------------------------- una prueba por cada regla
REGLAS = {
    "nulos": "test_nulos.py",
    "duplicados": "test_duplicados.py",
    "fechas": "test_fechas.py",
    "atipicos": "test_atipicos.py",
    "nombres": "test_nombres.py",
    "integridad": "test_integridad.py",
}


@pytest.mark.parametrize("regla,archivo", REGLAS.items())
def test_cada_regla_tiene_su_archivo_de_pruebas(regla, archivo):
    assert (AQUI.parent / f"{regla}.py").exists(), f"falta el módulo {regla}.py"
    texto = (AQUI / archivo).read_text(encoding="utf-8")
    assert texto.count("\ndef test_") >= 3, f"{archivo} debería probar la regla {regla} con varios casos"
    assert f"limpieza.{regla}" in texto or regla in texto


# ------------------------------------------------ datos limpios no se alteran
def test_correr_dos_veces_no_cambia_nada(corrida):
    limpias, _ = corrida
    otra, rep = limpiar_base(limpias, CONFIG_FARMACIA, "segunda pasada")
    assert not rep.hubo_cambios()
    for nombre, df in limpias.items():
        pd.testing.assert_frame_equal(df.reset_index(drop=True), otra[nombre].reset_index(drop=True))


def test_datos_validos_pasan_igual_y_sin_filas_rechazadas():
    producto = pd.DataFrame({"producto_id": [1, 2, 3], "nombre": ["Aspirina", "Ibuprofeno", "Jarabe"],
                             "laboratorio_id": [1, 1, 2], "presentacion": ["500 mg", "400 mg", "120 ml"],
                             "categoria": ["analgesico", "analgesico", "tos"],
                             "precio_venta": [10.0, 20.0, 15.0], "costo": [6.0, 12.0, 9.0]})
    lab = pd.DataFrame({"laboratorio_id": [1, 2], "nombre": ["Bayer", "Genfar"], "tipo": ["marca", "generico"]})
    limpias, rep = limpiar_base({"laboratorio": lab, "producto": producto}, CONFIG_FARMACIA, "validos")
    pd.testing.assert_frame_equal(limpias["producto"].reset_index(drop=True), producto, check_dtype=False)
    pd.testing.assert_frame_equal(limpias["laboratorio"].reset_index(drop=True), lab, check_dtype=False)
    assert not rep.hubo_cambios()
    assert all(not t.rechazadas for t in rep.tablas.values())


def test_el_reporte_de_datos_limpios_dice_cero_cambios(tmp_path):
    lab = pd.DataFrame({"laboratorio_id": [1, 2], "nombre": ["Bayer", "Genfar"], "tipo": ["marca", "generico"]})
    _, rep = limpiar_base({"laboratorio": lab}, CONFIG_FARMACIA, "validos")
    t = rep.a_dict()["tablas"]["laboratorio"]
    assert t["filas_antes"] == t["filas_despues"] == 2 and t["filas_quitadas"] == 0 and not any(t["pasos"].values())
