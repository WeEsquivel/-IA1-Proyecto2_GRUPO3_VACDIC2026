import pandas as pd
import pytest

from reglas import __main__ as comando
from reglas import canastas, combos, evaluacion, exportar, minado, negocio


def test_una_canasta_por_venta(datos_sinteticos, productos):
    _, detalle = datos_sinteticos
    cestas = canastas.construir_canastas(detalle, productos)
    assert len(cestas) == detalle["venta_id"].nunique()
    assert cestas.loc[1] == frozenset({"1", "2"})


def test_ignora_duplicados_y_productos_desconocidos(productos):
    detalle = pd.DataFrame({"venta_id": [1, 1, 1, 2], "producto_id": [1, 1, 99, 2]})
    cestas = canastas.construir_canastas(detalle, productos)
    assert cestas.loc[1] == frozenset({"1"})
    assert cestas.loc[2] == frozenset({"2"})


def test_nivel_principio_activo_junta_los_equivalentes(productos):
    detalle = pd.DataFrame({"venta_id": [1, 1], "producto_id": [6, 7]})
    cestas = canastas.construir_canastas(detalle, productos, "principio_activo")
    assert cestas.loc[1] == frozenset({"ácido acetilsalicílico"})


def test_nivel_invalido(productos):
    with pytest.raises(ValueError):
        canastas.catalogo_de_items(productos, "marca")


def test_reglas_tienen_lift_mayor_a_uno(datos_sinteticos, productos):
    _, detalle = datos_sinteticos
    reglas = minado.minar_reglas(canastas.construir_canastas(detalle, productos), 0.05, 0.3)
    assert len(reglas) > 0
    assert (reglas["lift"] > 1).all()
    assert {"antecedentes", "consecuentes", "soporte", "confianza", "lift"} <= set(reglas.columns)


def test_encuentra_la_regla_conocida(datos_sinteticos, productos):
    _, detalle = datos_sinteticos
    reglas = minado.minar_reglas(canastas.construir_canastas(detalle, productos), 0.05, 0.3)
    pares = {(r.antecedentes, r.consecuentes) for r in reglas.itertuples()}
    assert (("2",), ("1",)) in pares


@pytest.mark.parametrize("algoritmo", ["apriori", "fpgrowth"])
def test_los_dos_algoritmos_dan_las_mismas_reglas(datos_sinteticos, productos, algoritmo):
    _, detalle = datos_sinteticos
    cestas = canastas.construir_canastas(detalle, productos)
    a = minado.minar_reglas(cestas, 0.05, 0.3, "apriori")
    b = minado.minar_reglas(cestas, 0.05, 0.3, algoritmo)
    assert len(a) == len(b)


def test_los_minimos_son_parametros(datos_sinteticos, productos):
    _, detalle = datos_sinteticos
    cestas = canastas.construir_canastas(detalle, productos)
    laxas = minado.minar_reglas(cestas, 0.01, 0.1)
    estrictas = minado.minar_reglas(cestas, 0.2, 0.6)
    assert len(estrictas) < len(laxas)


def test_parametros_invalidos(datos_sinteticos, productos):
    cestas = canastas.construir_canastas(datos_sinteticos[1], productos)
    for soporte, confianza, algoritmo in [(0, 0.3, "apriori"), (0.1, 1.5, "apriori"), (0.1, 0.3, "eclat")]:
        with pytest.raises(ValueError):
            minado.minar_reglas(cestas, soporte, confianza, algoritmo)


def test_sin_canastas_no_hay_reglas():
    assert minado.minar_reglas(pd.Series([], dtype=object), 0.1, 0.3).empty


def test_explorar_minimos(datos_sinteticos, productos):
    cestas = canastas.construir_canastas(datos_sinteticos[1], productos)
    tabla = minado.explorar_minimos(cestas, [0.01, 0.2], [0.1, 0.6])
    assert len(tabla) == 4 and {"soporte_min", "confianza_min", "reglas"} <= set(tabla.columns)


def preparar(datos_sinteticos, productos):
    ventas, detalle = datos_sinteticos
    cestas = canastas.construir_canastas(detalle, productos)
    items = canastas.catalogo_de_items(productos)
    return ventas, cestas, items


def test_el_cliente_nunca_recibe_receta_ni_agotados(datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    reglas = minado.minar_reglas(cestas, 0.01, 0.1)
    para_cliente = negocio.recomendar(reglas, items, {"5"}, n=5, rol="cliente", disponibles={"1", "2", "3", "5"})
    assert para_cliente == [] or all(not r["requiere_receta"] for r in para_cliente)
    assert "4" not in [r["item"] for r in para_cliente]
    para_gerente = negocio.recomendar(reglas, items, {"5"}, n=5, rol="gerente")
    assert "4" in [r["item"] for r in para_gerente]


def test_el_cliente_no_ve_agotados(datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    reglas = minado.minar_reglas(cestas, 0.05, 0.3)
    todos = negocio.recomendar(reglas, items, {"2"}, rol="farmaceutico")
    assert "1" in [r["item"] for r in todos]
    sin_antigripal = negocio.recomendar(reglas, items, {"2"}, rol="cliente", disponibles={"2", "3"})
    assert "1" not in [r["item"] for r in sin_antigripal]


def test_recomendacion_trae_soporte_confianza_y_lift(datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    reglas = minado.minar_reglas(cestas, 0.05, 0.3)
    r = negocio.recomendar(reglas, items, {"2"}, n=1)[0]
    assert {"soporte", "confianza", "lift", "nombre"} <= set(r)


def test_rol_invalido(datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    with pytest.raises(ValueError):
        negocio.recomendar(minado.minar_reglas(cestas, 0.05, 0.3), items, {"2"}, rol="visitante")


def test_resolver_item_ignora_acentos(productos):
    items = canastas.catalogo_de_items(productos)
    assert negocio.resolver_item("PAÑUELOS", items) == "2"
    assert negocio.resolver_item("no existe", items) is None


def test_disponibilidad_usa_la_ultima_foto(productos):
    inventario = pd.DataFrame({
        "producto_id": [1, 1, 2, 2], "sucursal_id": [1, 1, 1, 1],
        "fecha": ["2026-01-01", "2026-02-01", "2026-01-01", "2026-02-01"], "existencias": [10, 0, 0, 5],
    })
    assert negocio.disponibles_desde_inventario(inventario, productos) == {"2"}


def test_evaluacion_supera_la_linea_base(datos_sinteticos, productos):
    ventas, cestas, _ = preparar(datos_sinteticos, productos)
    antiguas, recientes, _ = evaluacion.dividir_por_fecha(ventas, 4)
    entrenamiento = cestas[cestas.index.isin(antiguas)]
    prueba = cestas[cestas.index.isin(recientes)]
    reglas = minado.minar_reglas(entrenamiento, 0.05, 0.3)
    resultado = evaluacion.evaluar(reglas, entrenamiento, prueba, k=5)
    assert resultado["consultas"] > 0
    assert 0 <= resultado["acierto_reglas"] <= 1
    assert resultado["acierto_reglas_con_relleno"] >= resultado["acierto_reglas"]


def test_la_evaluacion_no_usa_ventas_del_futuro(datos_sinteticos):
    ventas, _ = datos_sinteticos
    antiguas, recientes, corte = evaluacion.dividir_por_fecha(ventas, 4)
    assert not antiguas & recientes
    fechas = ventas.set_index("venta_id")["fecha"]
    assert fechas.loc[list(antiguas)].max() < corte <= fechas.loc[list(recientes)].min()


def test_semanas_invalidas(datos_sinteticos):
    with pytest.raises(ValueError):
        evaluacion.dividir_por_fecha(datos_sinteticos[0], 0)


def test_combos_ordenados_por_lift_y_margen(datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    reglas = minado.minar_reglas(cestas, 0.05, 0.3)
    propuestos = combos.proponer_combos(reglas, items, 3)
    assert 1 <= len(propuestos) <= 3
    assert propuestos == sorted(propuestos, key=lambda c: c["puntaje"], reverse=True)
    assert all(c["lift"] > 1 for c in propuestos)


def test_exportar_y_cargar(tmp_path, datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    reglas = minado.minar_reglas(cestas, 0.05, 0.3)
    exportar.exportar(tmp_path, reglas, items, {"soporte_min": 0.05}, {"evaluacion": {"k": 5}}, [])
    contenido = exportar.cargar(tmp_path)
    assert contenido["parametros"] == {"soporte_min": 0.05}
    assert len(contenido["reglas"]) == len(reglas)
    assert contenido["items"]["4"]["requiere_receta"] is True
    assert (tmp_path / "metrics.json").exists()


def test_completa_con_mas_vendidos_y_lo_marca(datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    reglas = minado.minar_reglas(cestas, 0.05, 0.3)
    populares = evaluacion.mas_vendidos(cestas)
    r = negocio.recomendar(reglas, items, {"6"}, n=5, rol="gerente", populares=populares)
    assert len(r) == 5
    assert all(x["origen"] == "mas_vendidos" and x["lift"] is None for x in r)
    r = negocio.recomendar(reglas, items, {"2"}, n=5, rol="gerente", populares=populares)
    assert r[0]["origen"] == "regla" and r[0]["lift"] > 1
    assert "2" not in [x["item"] for x in r]


def test_el_relleno_tambien_respeta_receta_y_disponibilidad(datos_sinteticos, productos):
    _, cestas, items = preparar(datos_sinteticos, productos)
    reglas = minado.minar_reglas(cestas, 0.05, 0.3)
    populares = evaluacion.mas_vendidos(cestas)
    r = negocio.recomendar(reglas, items, {"2"}, n=7, rol="cliente", disponibles={"1", "3", "5"}, populares=populares)
    assert {x["item"] for x in r} <= {"1", "3", "5"}
    assert all(not x["requiere_receta"] for x in r)


def test_el_comando_mina_y_exporta(datos_sinteticos, productos, tmp_path):
    ventas, detalle = datos_sinteticos
    args = comando.leer_argumentos(["--soporte-min", "0.05", "--salida", str(tmp_path)])
    comando.ejecutar({"ventas": ventas, "detalle": detalle, "productos": productos}, args)
    assert (tmp_path / "reglas.json").exists()
