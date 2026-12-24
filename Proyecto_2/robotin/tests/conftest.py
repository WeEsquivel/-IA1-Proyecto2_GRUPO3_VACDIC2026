"""Fixtures compartidas: servidores MCP simulados en localhost (puertos libres)."""
import pytest

from app.config import cargar_servidores
from simulados.lanzador import ServidoresSimulados

SECRETO = "s" * 40


@pytest.fixture(autouse=True)
def secreto_jwt(monkeypatch):
    monkeypatch.setenv("JWT_SECRETO", SECRETO)


@pytest.fixture(autouse=True)
def bitacora_temporal(monkeypatch, tmp_path):
    """Ninguna prueba escribe en la bitácora real."""
    monkeypatch.setenv("BITACORA_RUTA", str(tmp_path / "bitacora.jsonl"))


@pytest.fixture(scope="session")
def simulados():
    with ServidoresSimulados(SECRETO) as s:
        yield s


def _servidores_con(urls: dict) -> dict:
    base = cargar_servidores()
    return {
        "servidores": {c: {**v, "url": urls.get(c, v["url"])} for c, v in base["servidores"].items()},
        "tiempos": {**base["tiempos"], "conexion_s": 3},
    }


@pytest.fixture
def servidores(simulados):
    """Contenido de servers.yaml apuntando a los simulados."""
    return _servidores_con(simulados.urls)


@pytest.fixture(scope="session")
def servers_yaml_local(simulados, tmp_path_factory):
    """Archivo servers.yaml real (en disco) apuntando a los simulados, para la prueba de la interfaz."""
    import yaml
    ruta = tmp_path_factory.mktemp("config") / "servers.yaml"
    contenido = {"servidores": _servidores_con(simulados.urls)["servidores"], "tiempos": {"conexion_s": 3, "llamada_s": 30}}
    ruta.write_text(yaml.safe_dump(contenido, allow_unicode=True), encoding="utf-8")
    return str(ruta)
