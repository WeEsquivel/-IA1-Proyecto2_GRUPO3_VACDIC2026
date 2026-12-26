"""Reglas que miran otra tabla: contraste de precios y total recalculado."""
import pandas as pd

from limpieza import limpiar_base
from limpieza.config import Config, Contraste, Recalculo, Tabla


def _cfg():
    return Config(tablas={
        "item": Tabla("item", columnas={"item_id": "entero", "precio": "decimal"}, clave_primaria=("item_id",),
                      contrastes=(Contraste("precio", "linea", "item_id", "precio_unitario"),)),
        "orden": Tabla("orden", columnas={"orden_id": "entero", "total": "decimal"}, clave_primaria=("orden_id",),
                       recalcular=(Recalculo("total", "linea", "orden_id", "cantidad", "precio_unitario", "descuento"),),
                       obligatorias=("orden_id", "total")),
        "linea": Tabla("linea", columnas={"linea_id": "entero", "orden_id": "entero", "item_id": "entero", "cantidad": "entero",
                                          "precio_unitario": "decimal", "descuento": "decimal"}, clave_primaria=("linea_id",),
                       rangos=(), obligatorias=("linea_id",)),
    })


def _datos():
    return {
        "item": pd.DataFrame({"item_id": ["1", "2", "3"], "precio": ["1400", "0", "12.5"]}),
        "orden": pd.DataFrame({"orden_id": ["1", "2", "3"], "total": ["", "", "99"]}),
        "linea": pd.DataFrame({
            "linea_id": ["1", "2", "3", "4"], "orden_id": ["1", "1", "2", "3"], "item_id": ["1", "1", "2", "3"],
            "cantidad": ["2", "1", "1", "1"], "precio_unitario": ["14.00", "14.00", "20.00", "12.50"],
            "descuento": ["0", "50", "0", "0"]}),
    }


def test_contraste_corrige_precio_x100_y_cero_con_el_de_las_ventas():
    limpias, rep = limpiar_base(_datos(), _cfg())
    assert limpias["item"]["precio"].tolist() == [14.0, 20.0, 12.5]
    assert rep.tablas["item"].pasos["atipicos"]["corregidos"] == 2


def test_total_vacio_se_recalcula_desde_las_lineas():
    limpias, rep = limpiar_base(_datos(), _cfg())
    o = limpias["orden"].set_index("orden_id")["total"]
    assert o.loc[1] == 2 * 14 + 14 * 0.5 and o.loc[2] == 20.0 and o.loc[3] == 99.0
    assert rep.tablas["orden"].pasos["nulos"]["recalculados"] == {"total": 2}


def test_no_recalcula_si_se_perdio_una_linea():
    d = _datos()
    d["linea"].loc[1, "cantidad"] = "-5"                   # la línea 2 de la orden 1 se excluye
    cfg = _cfg()
    cfg.tablas["linea"] = Tabla("linea", columnas=cfg.tablas["linea"].columnas, clave_primaria=("linea_id",),
                                obligatorias=("linea_id",),
                                rangos=(__import__("limpieza").Rango("cantidad", minimo=0, minimo_exclusivo=True),))
    limpias, _ = limpiar_base(d, cfg)
    assert 1 not in limpias["orden"]["orden_id"].tolist()   # total incompleto -> vacío -> la venta se elimina
    assert 2 in limpias["orden"]["orden_id"].tolist()


def test_total_con_valor_no_se_toca():
    limpias, _ = limpiar_base(_datos(), _cfg())
    assert limpias["orden"].set_index("orden_id").loc[3, "total"] == 99.0
