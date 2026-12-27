import json
import os

import pandas as pd
import pytest

from corrida import __main__ as principal
from corrida import pasos
from corrida.parametros import cargar_parametros

CLAVE = "clave-de-prueba-no-real"
ENTORNO_BASE = {"ROBOTIN_GERENTE_PASSWORD": CLAVE}


def parametros(tmp_path, *argv):
    p, clave = cargar_parametros(["--salida-modelos", str(tmp_path / "models"),
                                  "--salida-reportes", str(tmp_path / "reportes"), *argv], dict(ENTORNO_BASE))
    return p, clave


def test_recortar_quita_lo_posterior_y_su_detalle(tablas_reglas):
    corte = (pd.Timestamp("2026-01-05") + pd.Timedelta(days=50)).date().isoformat()
    t = pasos.recortar(tablas_reglas, corte, ventas="ventas")
    assert t["ventas"].fecha.max() <= pd.Timestamp(corte) and len(t["ventas"]) < len(tablas_reglas["ventas"])
    assert set(t["detalle"].venta_id) <= set(t["ventas"].venta_id)
    assert len(tablas_reglas["ventas"]) == 100  # no toca la tabla original
    assert pasos.recortar(tablas_reglas, None) is tablas_reglas


def test_abandono_compara_todos_y_exporta_con_el_umbral_ajustado(tmp_path, tablas_abandono):
    p, _ = parametros(tmp_path, "--clasificador", "gradient_boosting")
    r = pasos.paso_abandono(p, tablas_abandono)
    carpeta = tmp_path / "models" / "abandono"
    assert (carpeta / "modelo.onnx").stat().st_size > 0
    comparacion = pd.read_csv(carpeta / "comparacion_clasificadores.csv", index_col="modelo")
    assert {"linea_base", "regresion_logistica", "bosque_aleatorio", "gradient_boosting"} <= set(comparacion.index)
    metricas = json.loads((carpeta / "metrics.json").read_text(encoding="utf-8"))
    assert metricas["modelo"] == r["modelo"] == "gradient_boosting"
    assert metricas["criterio_umbral"] == "f1" and 0 < metricas["umbral"] < 1
    assert "umbral_ajustado" not in metricas


def test_abandono_con_umbral_y_clasificador_indicados(tmp_path, tablas_abandono):
    p, _ = parametros(tmp_path, "--clasificador", "bosque_aleatorio", "--umbral", "0.4")
    r = pasos.paso_abandono(p, tablas_abandono)
    carpeta = tmp_path / "models" / "abandono"
    metricas = json.loads((carpeta / "metrics.json").read_text(encoding="utf-8"))
    assert r["modelo"] == metricas["modelo"] == "bosque_aleatorio"
    assert metricas["umbral"] == 0.4 and metricas["criterio_umbral"] == "manual"
    assert metricas["holdout_umbral_manual"]["umbral"] == 0.4 and 0 < metricas["umbral_ajustado"] < 1
    comparacion = pd.read_csv(carpeta / "comparacion_clasificadores.csv", index_col="modelo")
    assert set(comparacion.umbral) == {0.4}


def test_abandono_respeta_la_fecha_de_corte(tmp_path, tablas_abandono):
    p, _ = parametros(tmp_path, "--fecha-corte", "2026-03-31")
    r = pasos.paso_abandono(p, tablas_abandono)
    metricas = json.loads((tmp_path / "models" / "abandono" / "metrics.json").read_text(encoding="utf-8"))
    assert metricas["particion"]["fecha_max_ventas"] <= "2026-03-31"
    assert r["fecha_corte"] <= "2026-03-31"


def test_abandono_con_corte_de_prueba_explicito(tmp_path, tablas_abandono):
    p, _ = parametros(tmp_path, "--corte-test", "2026-02-15")
    assert pasos.paso_abandono(p, tablas_abandono)["fecha_corte"] == "2026-02-15"


def test_reglas_guarda_en_la_carpeta_de_salida(tmp_path, tablas_reglas):
    p, _ = parametros(tmp_path)
    r = pasos.paso_reglas(p, tablas_reglas)
    carpeta = tmp_path / "models" / "reglas"
    assert r["reglas"] > 0 and (carpeta / "reglas.json").exists() and (carpeta / "metrics.json").exists()


def _falso_pronostico(monkeypatch, calls):
    def pronostico(p):
        calls.append("pronostico")
        return {"modelo": "ridge", "elegido_por": "menor_MAE", "fecha_corte": "2026-01-01",
                "mejora_MAE_pct": 20.0, "cumple_meta": True, "archivos": []}
    monkeypatch.setattr(pasos, "paso_pronostico", pronostico)


def test_ejecutar_corre_en_orden_y_pasa_el_modelo_al_reporte(tmp_path, monkeypatch):
    llamadas = []
    _falso_pronostico(monkeypatch, llamadas)
    monkeypatch.setattr(pasos, "paso_abandono", lambda p: llamadas.append("abandono") or {"archivos": []})
    monkeypatch.setattr(pasos, "paso_reglas", lambda p: llamadas.append("reglas") or {"archivos": []})
    monkeypatch.setattr(pasos, "paso_reporte",
                        lambda p, modelo: llamadas.append(f"reporte:{modelo}") or {"archivos": []})
    p, clave = parametros(tmp_path, "--host", "servidor-x", "--fecha-corte", "2026-01-31")
    resultado = principal.ejecutar(p, clave)
    assert llamadas == ["pronostico", "abandono", "reglas", "reporte:ridge"]
    assert resultado["estado"] == "completo"
    assert os.environ["FARMACIA_DB_HOST"] == "servidor-x" and "FARMACIA_DB_URL" not in os.environ
    guardado = (tmp_path / "models" / "corrida.json").read_text(encoding="utf-8")
    assert json.loads(guardado)["parametros"]["fecha_corte"] == "2026-01-31"
    assert CLAVE not in guardado


def test_un_paso_con_error_se_registra_y_detiene_la_corrida(tmp_path, monkeypatch):
    llamadas = []
    _falso_pronostico(monkeypatch, llamadas)

    def falla(p):
        raise RuntimeError(f"no conecta ({CLAVE})".replace(CLAVE, "x"))
    monkeypatch.setattr(pasos, "paso_abandono", falla)
    monkeypatch.setattr(pasos, "paso_reglas", lambda p: llamadas.append("reglas") or {"archivos": []})
    p, clave = parametros(tmp_path)
    resultado = principal.ejecutar(p, clave)
    assert resultado["estado"] == "con errores" and "reglas" not in llamadas
    assert resultado["pasos"]["abandono"]["estado"] == "error" and "no conecta" in resultado["pasos"]["abandono"]["error"]
    assert (tmp_path / "models" / "corrida.json").exists()


def test_main_devuelve_codigos_de_salida(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ROBOTIN_GERENTE_PASSWORD", CLAVE)
    _falso_pronostico(monkeypatch, [])
    salida = ["--salida-modelos", str(tmp_path / "m"), "--pasos", "pronostico"]
    assert principal.main(salida) == 0
    assert principal.main([*salida, "--umbral", "2"]) == 2
    assert "Parámetros inválidos" in capsys.readouterr().err
    monkeypatch.setattr(pasos, "paso_pronostico", lambda p: (_ for _ in ()).throw(ValueError("mal")))
    assert principal.main(salida) == 1


def _hay_base():
    try:
        import psycopg
        clave = os.environ["ROBOTIN_GERENTE_PASSWORD"]
        psycopg.connect(host=os.environ.get("FARMACIA_DB_HOST", "localhost"),
                        port=os.environ.get("FARMACIA_DB_PUERTO", "5432"),
                        dbname=os.environ.get("FARMACIA_DB_NOMBRE", "farmacia"),
                        user=os.environ.get("FARMACIA_DB_USUARIO", "robotin_gerente"),
                        password=clave, connect_timeout=3).close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _hay_base(), reason="necesita una base farmacia accesible (ROBOTIN_GERENTE_PASSWORD)")
def test_corrida_completa_contra_la_base(tmp_path):
    argv = ["--salida-modelos", str(tmp_path / "models"), "--salida-reportes", str(tmp_path / "reportes"),
            "--regresion", "ridge", "--umbral", "0.4"]
    p, clave = cargar_parametros(argv, dict(os.environ))
    resultado = principal.ejecutar(p, clave)
    assert resultado["estado"] == "completo", resultado["pasos"]
    for archivo in ("pronostico/comparacion_regresion.csv", "pronostico/metrics.json", "abandono/modelo.onnx",
                    "abandono/metrics.json", "abandono/comparacion_clasificadores.csv", "reglas/reglas.json",
                    "corrida.json"):
        assert (tmp_path / "models" / archivo).exists(), archivo
    for archivo in ("reporte_bi.ipynb", "reporte_bi.html"):
        assert (tmp_path / "reportes" / archivo).stat().st_size > 0
    todo = "".join(f.read_text(encoding="utf-8", errors="ignore") for f in tmp_path.rglob("*")
                   if f.is_file() and f.suffix in {".json", ".html", ".ipynb", ".csv"})
    assert clave not in todo


def test_el_reporte_recibe_modelo_y_fecha_tambien_por_el_entorno(tmp_path, monkeypatch):
    import sys
    import types
    recibido = {}
    falso = types.SimpleNamespace(execute_notebook=lambda *a, **k: recibido.update(k["parameters"], **{
        "env_MODELO": os.environ["MODELO"], "env_FECHA_CORTE": os.environ["FECHA_CORTE"]}))
    monkeypatch.setitem(sys.modules, "papermill", falso)
    monkeypatch.setattr("nbformat.read", lambda *a, **k: __import__("nbformat").v4.new_notebook())
    p, _ = parametros(tmp_path, "--fecha-corte", "2026-05-31")
    pasos.paso_reporte(p, "ridge")
    assert recibido["MODELO"] == recibido["env_MODELO"] == "ridge"
    assert recibido["FECHA_CORTE"] == recibido["env_FECHA_CORTE"] == "2026-05-31"
