import pandas as pd

from pipeline.explicar import Criterios, efecto, periodos_brote, periodos_desabasto

LUNES = pd.date_range("2030-01-07", periods=20, freq="7D")


def test_brote_solo_donde_suben_los_casos():
    filas = [{"semana_inicio": d, "region": r, "casos_ira": 400 if r == "A" and 8 <= i < 14 else 100}
             for i, d in enumerate(LUNES) for r in "ABC"]
    [b] = periodos_brote(pd.DataFrame(filas))
    assert (b["region"], b["inicio"], b["casos"]) == ("A", LUNES[8], 2400)


def test_desabasto_requiere_inventario_en_cero_y_pedido_fallido():
    inv = pd.DataFrame({"producto_id": 1, "fecha": LUNES[:6], "existencias": [9, 0, 0, 9, 0, 9]})
    ab = pd.DataFrame({"producto_id": [1], "estado": ["no_surtido"], "fecha_pedido": [LUNES[1]]})
    primero = periodos_desabasto(inv, ab, Criterios(margen_pedido=0))
    assert [(p["inicio"], p["fin"]) for p in primero] == [(LUNES[1], LUNES[3] - pd.Timedelta(days=1))]


def test_efecto_en_unidades_y_dinero():
    cantidades = [10] * 12 + [25] * 2 + [10] * 6
    ventas = pd.DataFrame({"fecha": LUNES, "cantidad": cantidades,
                           "monto": [c * 2.0 for c in cantidades]})
    e = efecto(ventas, ventas.cantidad >= 0, LUNES[12], LUNES[13] + pd.Timedelta(days=6))
    assert (e["unidades"], e["esperadas"], e["efecto_q"]) == (50, 20, 60.0)
