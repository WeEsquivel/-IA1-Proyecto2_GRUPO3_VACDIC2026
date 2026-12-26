import pandas as pd

from fase2.pipeline.datos import series_semanales
from fase2.pipeline.quiebres import episodios, marcar


def serie(valores):
    return pd.Series(valores, index=pd.date_range("2030-01-07", periods=len(valores), freq="7D"))


def quiebres(valores):
    return episodios(marcar(serie(valores)))


def test_serie_estable_no_tiene_quiebres():
    assert quiebres([20, 22, 19, 21, 20, 18, 23, 20] * 3) == []


def test_detecta_pico_sostenido():
    [e] = quiebres([20] * 12 + [45, 50, 48] + [20] * 6)
    assert (e["direccion"], e["semanas"], e["observado"], e["esperado"]) == ("subida", 3, 143, 60)


def test_detecta_caida_a_cero():
    [e] = quiebres([20] * 12 + [0] * 4 + [20] * 4)
    assert (e["direccion"], e["cambio_pct"]) == ("caída", -100)


def test_una_sola_semana_es_ruido():
    assert quiebres([20] * 12 + [50] + [20] * 6) == []


def test_no_usa_el_futuro():
    base = [20] * 12 + [45, 50]
    pd.testing.assert_frame_equal(marcar(serie(base)), marcar(serie(base + [0] * 5)).iloc[:14])


def test_semanas_incompletas_se_descartan():
    # de miércoles a miércoles: solo la semana del medio está completa
    ventas = pd.DataFrame({"fecha": pd.to_datetime(["2030-01-02", "2030-01-09", "2030-01-16"]),
                           "cantidad": [1, 2, 3], "sucursal": "A"})
    assert list(series_semanales(ventas, ["sucursal"]).index) == [pd.Timestamp("2030-01-07")]


def test_caida_a_cero_en_producto_de_poco_volumen():
    [e] = quiebres([6] * 12 + [0] * 4 + [6] * 4)
    assert e["direccion"] == "caída"
