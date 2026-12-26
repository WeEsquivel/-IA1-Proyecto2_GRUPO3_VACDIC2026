import pandas as pd

from limpieza.duplicados import tratar_duplicados


def test_duplicado_exacto_se_quita(tabla, rep):
    df = pd.DataFrame({"id": [1, 1, 2], "x": ["a", "a", "b"]})
    sal, _ = tratar_duplicados(df, tabla(), rep)
    assert sal["id"].tolist() == [1, 2]
    assert rep.pasos["duplicados"]["exactos"] == 1


def test_misma_llave_con_otro_contenido_deja_la_mas_completa(tabla, rep):
    df = pd.DataFrame({"id": [1, 1], "x": [None, "completo"], "y": [None, 5.0]})
    sal, _ = tratar_duplicados(df, tabla(clave_primaria=("id",)), rep)
    assert len(sal) == 1 and sal.iloc[0]["x"] == "completo"
    assert rep.pasos["duplicados"]["por_clave"] == 1


def test_duplicado_logico_misma_venta_con_diferencias_menores(tabla, rep):
    df = pd.DataFrame({
        "venta_id": [1, 2, 3],
        "sucursal_id": [1, 1, 1], "cliente_id": [7, 7, 7],
        "fecha": pd.to_datetime(["2026-03-01 10:15:05", "2026-03-01 10:15:40", "2026-03-01 11:00:00"]),
        "total": [100.0, 100.001, 100.0],
    })
    t = tabla(clave_primaria=("venta_id",), clave_logica=("sucursal_id", "cliente_id", "fecha", "total"),
              logica_exige=("cliente_id",))
    sal, remapeo = tratar_duplicados(df, t, rep)
    assert sal["venta_id"].tolist() == [1, 3]          # 2 es la misma venta que 1 (mismo minuto y total)
    assert remapeo == {2: 1}
    assert rep.pasos["duplicados"]["logicos"] == 1


def test_logico_no_se_aplica_sin_cliente(tabla, rep):
    df = pd.DataFrame({"venta_id": [1, 2], "cliente_id": [None, None], "total": [5.0, 5.0]})
    t = tabla(clave_primaria=("venta_id",), clave_logica=("cliente_id", "total"), logica_exige=("cliente_id",))
    sal, _ = tratar_duplicados(df, t, rep)
    assert len(sal) == 2          # dos ventas anónimas del mismo monto pueden ser distintas


def test_clave_unica_fusiona_y_reasigna(tabla, rep):
    df = pd.DataFrame({"id": [1, 2, 3], "nombre": ["Bayer", "Bayer", "Genfar"]})
    sal, remapeo = tratar_duplicados(df, tabla(clave_primaria=("id",), clave_unica=("nombre",)), rep)
    assert sal["id"].tolist() == [1, 3] and remapeo == {2: 1}


def test_clave_unica_compara_sin_importar_mayusculas_ni_espacios(tabla, rep):
    df = pd.DataFrame({"id": [1, 2], "correo": ["Ana@x.com", " ana@X.com "]})
    sal, _ = tratar_duplicados(df, tabla(clave_primaria=("id",), clave_unica=("correo",)), rep)
    assert len(sal) == 1


def test_clave_unica_no_confunde_correos_distintos(tabla, rep):
    df = pd.DataFrame({"id": [1, 2], "correo": ["a.b@x.com", "ab@x.com"]})
    sal, _ = tratar_duplicados(df, tabla(clave_primaria=("id",), clave_unica=("correo",)), rep)
    assert len(sal) == 2


def test_sin_duplicados_no_cambia_nada(tabla, rep):
    df = pd.DataFrame({"id": [1, 2], "x": ["a", "b"]})
    sal, remapeo = tratar_duplicados(df, tabla(clave_primaria=("id",)), rep)
    pd.testing.assert_frame_equal(sal, df)
    assert remapeo == {}


def test_a_igualdad_gana_la_fila_que_no_esta_en_mayusculas(tabla, rep):
    df = pd.DataFrame({"id": [2, 2], "nombre": ["ANDREA PÉREZ", "Andrea Pérez"], "correo": ["a@x.com", "a@x.com"]})
    sal, _ = tratar_duplicados(df, tabla(clave_primaria=("id",)), rep)
    assert sal["nombre"].tolist() == ["Andrea Pérez"]
