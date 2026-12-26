import json
from dataclasses import replace

import pandas as pd
import pytest

from limpieza import CONFIG_FARMACIA, limpiar_base
from limpieza.config import Config, Iqr, Nombre, Rango, Referencia, Tabla
from limpieza.__main__ import main

from datos_sucios import base_sucia


def _config_de_prueba():
    """Igual a la de la farmacia, pero con grupos de 3 para que la base chica alcance el IQR."""
    det = CONFIG_FARMACIA.tablas["detalle_venta"]
    iqr = tuple(replace(r, min_grupo=3) for r in det.iqr)
    return replace(CONFIG_FARMACIA, tablas={**CONFIG_FARMACIA.tablas, "detalle_venta": replace(det, iqr=iqr)})


@pytest.fixture(scope="module")
def resultado():
    return limpiar_base(base_sucia(), _config_de_prueba(), "prueba")


def test_laboratorios_unificados_y_fusionados(resultado):
    limpias, rep = resultado
    lab = limpias["laboratorio"]
    assert sorted(lab["nombre"]) == ["Bayer", "Genfar", "Pfizer"]
    assert lab["laboratorio_id"].tolist() == [1, 4, 5]
    assert rep.tablas["laboratorio"].pasos["nombres"]["unificados"] == 2
    assert rep.tablas["laboratorio"].pasos["duplicados"]["exactos"] == 1
    assert rep.tablas["laboratorio"].pasos["duplicados"]["por_clave"] == 2


def test_productos_apuntan_al_laboratorio_que_quedo(resultado):
    limpias, _ = resultado
    prod = limpias["producto"].set_index("producto_id")
    assert prod.loc[2, "laboratorio_id"] == 1                  # era 2 (BAYER S.A.), fusionado con 1
    assert 4 not in prod.index                                  # laboratorio 99 no existe


def test_precio_nulo_se_imputa_por_categoria(resultado):
    limpias, _ = resultado
    assert limpias["producto"]["precio_venta"].notna().all()
    assert limpias["producto"].set_index("producto_id").loc[3, "precio_venta"] == 15.0   # sin otros de su categoría: mediana de todos


def test_sucursal_region_y_fecha(resultado):
    limpias, rep = resultado
    s = limpias["sucursal"]
    assert set(s["region"]) == {"Metropolitana"}
    assert s["fecha_apertura"].tolist() == [pd.Timestamp("2020-03-15"), pd.Timestamp("2021-07-01")]
    assert rep.tablas["sucursal"].pasos["fechas"]["corregidas"] == 1


def test_ventas(resultado):
    limpias, rep = resultado
    v = limpias["venta"]
    assert v["venta_id"].tolist() == [1, 2, 7]
    p = rep.tablas["venta"].pasos
    assert p["duplicados"]["exactos"] == 1 and p["duplicados"]["logicos"] == 1
    assert p["fechas"]["rechazadas"] == 1
    assert p["atipicos"]["excluidos"] == 1                      # total negativo
    assert p["nulos"]["eliminadas"] >= 2                        # fecha imposible y total N/A


def test_detalle(resultado):
    limpias, rep = resultado
    d = limpias["detalle_venta"]
    assert (d["cantidad"] > 0).all()                            # cantidad negativa excluida
    assert (d["descuento"].between(0, 100)).all()               # descuento 150 % excluido
    assert set(d["precio_unitario"]) == {10.0, 20.0}            # precio 0 y 1000 -> típico del producto
    assert 4 not in d["detalle_id"].tolist() and 7 not in d["detalle_id"].tolist() and 10 not in d["detalle_id"].tolist()
    # 5 (precio 0), 6 (precio x100) y 9 ("10,00", sin descuento) acaban siendo la misma línea: queda una
    assert len(set(d["detalle_id"]) & {5, 6, 9}) == 1
    p = rep.tablas["detalle_venta"].pasos
    assert p["atipicos"]["excluidos"] == 2 and p["atipicos"]["corregidos"] == 2
    assert p["duplicados"]["logicos"] >= 3                      # detalle 3 (venta repetida) y dos más


def test_la_venta_duplicada_reasigna_sus_detalles(resultado):
    limpias, rep = resultado
    d = limpias["detalle_venta"]
    assert (d["venta_id"] == 3).sum() == 0
    assert rep.tablas["detalle_venta"].pasos["integridad"]["reasignadas"] >= 1


def test_el_reporte_cuadra(resultado):
    limpias, rep = resultado
    for nombre, t in rep.tablas.items():
        assert t.filas_despues == len(limpias[nombre])
        assert t.filas_antes - t.filas_despues == sum(len(r) for r in t.rechazadas)
    assert rep.hubo_cambios()


def test_reporte_json_y_markdown(resultado, tmp_path):
    _, rep = resultado
    rep.guardar(tmp_path)
    datos = json.loads((tmp_path / "reporte_limpieza.json").read_text(encoding="utf-8"))
    assert datos["esquema"] == "limpieza/1" and set(datos["tablas"]) == set(rep.tablas)
    assert datos["tablas"]["venta"]["filas_antes"] == 8
    md = (tmp_path / "reporte_limpieza.md").read_text(encoding="utf-8")
    assert "## Resumen antes y después" in md and "## venta" in md and "BAYER S.A." in md
    assert (tmp_path / "rechazados" / "venta.csv").exists()
    motivos = pd.read_csv(tmp_path / "rechazados" / "venta.csv")["motivo"].tolist()
    assert any("duplicado exacto" in m for m in motivos)


def test_entrada_no_se_modifica():
    base = base_sucia()
    copia = {k: v.copy() for k, v in base.items()}
    limpiar_base(base, CONFIG_FARMACIA)
    for k in base:
        pd.testing.assert_frame_equal(base[k], copia[k])


def test_ejecutar_dos_veces_da_lo_mismo(resultado):
    limpias, _ = resultado
    otra, rep2 = limpiar_base({k: v.astype(object) for k, v in limpias.items() if k in base_sucia()}, CONFIG_FARMACIA)
    for k, df in limpias.items():
        if k in otra:
            assert len(otra[k]) == len(df), k
    assert not rep2.hubo_cambios()


def _tabla_limpia():
    cfg = Config(tablas={
        "marca": Tabla("marca", columnas={"marca_id": "entero", "nombre": "texto", "creada": "fecha", "ventas": "decimal"},
                       clave_primaria=("marca_id",), obligatorias=("marca_id",), clave_unica=("nombre",),
                       rangos=(Rango("ventas", minimo=0),), iqr=(Iqr("ventas", decision="excluir"),),
                       nombres=(Nombre("nombre", difuso=True),)),
    })
    df = pd.DataFrame({"marca_id": [1, 2, 3, 4], "nombre": ["Acme", "Zeta", "Omega", "Delta Corp"],
                       "creada": pd.to_datetime(["2020-01-01", "2020-02-01", "2020-03-01", "2020-04-01"]),
                       "ventas": [10.5, 11.0, 9.75, 10.0]})
    return cfg, df


def test_datos_limpios_pasan_sin_cambios_con_otra_configuracion():
    """Nada de nombres ni valores escritos en el código: otra tabla, otras reglas, mismo resultado."""
    cfg, df = _tabla_limpia()
    limpias, rep = limpiar_base({"marca": df}, cfg)
    pd.testing.assert_frame_equal(limpias["marca"], df, check_dtype=False)
    assert not rep.hubo_cambios()


def test_tabla_sin_reglas_se_deja_igual_con_advertencia():
    cfg, df = _tabla_limpia()
    limpias, rep = limpiar_base({"marca": df, "otra": pd.DataFrame({"a": [1]})}, cfg)
    assert len(limpias["otra"]) == 1 and any("otra" in a for a in rep.advertencias)


def test_falta_una_tabla_se_avisa():
    cfg, df = _tabla_limpia()
    _, rep = limpiar_base({}, cfg)
    assert any("marca" in a for a in rep.advertencias)


def test_orden_de_proceso_padres_primero():
    t = {"hijo": Tabla("hijo", referencias=(Referencia("p", "padre", "id"),)), "padre": Tabla("padre")}
    assert Config(tablas=t).orden_proceso() == ["padre", "hijo"]


def test_cli_de_punta_a_punta(tmp_path):
    entrada = tmp_path / "entrada"
    entrada.mkdir()
    for nombre, df in base_sucia().items():
        df.to_csv(entrada / f"{nombre}.csv", index=False)
    salida = tmp_path / "salida"
    assert main(["--entrada", str(entrada), "--salida", str(salida)]) == 0
    assert (salida / "reporte_limpieza.md").exists() and (salida / "reporte_limpieza.json").exists()
    laboratorios = pd.read_csv(salida / "datos" / "laboratorio.csv")
    assert sorted(laboratorios["nombre"]) == ["Bayer", "Genfar", "Pfizer"]
    assert len(pd.read_csv(salida / "datos" / "venta.csv")) == 3


def test_cli_sin_datos_falla_con_codigo_2(tmp_path):
    (tmp_path / "vacia").mkdir()
    assert main(["--entrada", str(tmp_path / "vacia"), "--salida", str(tmp_path / "s")]) == 2


def test_cli_mes_primero(tmp_path):
    entrada = tmp_path / "e"
    entrada.mkdir()
    pd.DataFrame({"sucursal_id": ["1"], "nombre": ["Central"], "region": ["Sur"], "fecha_apertura": ["05/01/2020"],
                  "estado": ["abierta"]}).to_csv(entrada / "sucursal.csv", index=False)
    main(["--entrada", str(entrada), "--salida", str(tmp_path / "s1")])
    main(["--entrada", str(entrada), "--salida", str(tmp_path / "s2"), "--mes-primero"])
    assert pd.read_csv(tmp_path / "s1" / "datos" / "sucursal.csv")["fecha_apertura"][0] == "2020-01-05"
    assert pd.read_csv(tmp_path / "s2" / "datos" / "sucursal.csv")["fecha_apertura"][0] == "2020-05-01"


def test_buscar_csv_acepta_nombres_con_prefijo_y_plural(tmp_path):
    from limpieza.cargar import buscar_csv
    for n in ("practica_ventas.csv", "Producto.CSV", "otra.csv"):
        (tmp_path / n).write_text("a\n1\n")
    assert buscar_csv(tmp_path, "venta").name == "practica_ventas.csv"
    assert buscar_csv(tmp_path, "producto").name == "Producto.CSV"
    assert buscar_csv(tmp_path, "cliente") is None


def test_csv_con_punto_y_coma_y_latin1(tmp_path):
    from limpieza.cargar import desde_csv
    (tmp_path / "laboratorio.csv").write_bytes("laboratorio_id;nombre;tipo\n1;Farmacéutica;marca\n".encode("latin-1"))
    assert desde_csv(tmp_path, ["laboratorio"])["laboratorio"]["nombre"][0] == "Farmacéutica"
