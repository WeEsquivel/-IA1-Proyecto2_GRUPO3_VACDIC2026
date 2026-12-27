"""Archivos de Docker de Robotín (issue #46): pruebas estáticas, sin necesidad de tener Docker instalado."""
import re
import socket

import httpx
import pytest
import yaml

from app.config import RAIZ, cargar_roles, cargar_servidores
from simulados.lanzador import PUERTOS_CONTRATO, ServidoresSimulados, puerto_libre
from tests.conftest import SECRETO

RAIZ_REPO = RAIZ.parent.parent
COMPOSE = RAIZ.parent / "despliegue" / "computadora-4" / "docker-compose.yml"
DOCKERFILE = RAIZ / "Dockerfile"
ENV_EJEMPLO = RAIZ_REPO / ".env.example"


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def _variables(texto: str) -> set:
    return set(re.findall(r"\$\{([A-Z0-9_]+)", texto))


# ---------------------------------------------------------------- Dockerfile
def test_el_dockerfile_copia_solo_lo_que_existe():
    for linea in DOCKERFILE.read_text(encoding="utf-8").splitlines():
        if linea.startswith("COPY "):
            origen = linea.split()[1]
            assert (RAIZ / origen).exists(), f"COPY de algo que no existe: {origen}"


def test_el_dockerfile_corre_sin_privilegios_con_healthcheck_y_el_puerto_correcto():
    d = DOCKERFILE.read_text(encoding="utf-8")
    assert d.startswith("# Imagen de Robotín") and "FROM python:3.12-slim" in d
    assert re.search(r"^USER robotin$", d, re.M), "debe correr sin privilegios de administrador"
    assert "HEALTHCHECK" in d and "/_stcore/health" in d
    assert "EXPOSE 8501" in d and "--server.port=8501" in d and "--server.address=0.0.0.0" in d


def test_la_imagen_no_lleva_secretos():
    d = DOCKERFILE.read_text(encoding="utf-8")
    assert not re.search(r"^(ENV|ARG)\s+\w*(SECRET|PASSWORD|API_KEY|CLAVE)", d, re.M | re.I)
    assert "COPY .env" not in d and "COPY . " not in d


def test_dockerignore_excluye_lo_sensible():
    lineas = {x.strip() for x in (RAIZ / ".dockerignore").read_text(encoding="utf-8").splitlines()}
    assert {".env", "logs/", "tests/", ".venv/", "__pycache__/"} <= lineas


# ---------------------------------------------------------------- docker-compose
def test_el_compose_define_robotin_y_los_simulados_opcionales(compose):
    assert set(compose["services"]) == {"robotin", "simulados"}
    assert compose["services"]["simulados"]["profiles"] == ["simulados"]
    assert "profiles" not in compose["services"]["robotin"]
    assert compose["services"]["robotin"]["image"] == compose["services"]["simulados"]["image"]       # se construye una vez


def test_el_secreto_es_obligatorio_y_ninguna_clave_va_escrita(compose):
    entorno = compose["services"]["robotin"]["environment"]
    assert entorno["JWT_SECRETO"].startswith("${JWT_SECRETO:?")
    for nombre, valor in entorno.items():
        if re.search(r"SECRET|PASSWORD|API_KEY|CLAVE", nombre):
            assert str(valor).startswith("${"), f"{nombre} no debe tener un valor escrito en el compose"


def test_la_ruta_del_compose_a_la_imagen_existe(compose):
    # Solo "robotin" construye la imagen; "simulados" la reutiliza.
    assert (COMPOSE.parent / compose["services"]["robotin"]["build"]).resolve() == RAIZ
    assert "build" not in compose["services"]["simulados"]


def test_el_contenedor_resuelve_los_nombres_de_servers_yaml(compose):
    extra = {e.split(":")[0] for e in compose["services"]["robotin"]["extra_hosts"]}
    hosts = {re.match(r"https?://([^:/]+)", s["url"]).group(1) for s in cargar_servidores()["servidores"].values()}
    assert hosts <= extra, f"nombres de servers.yaml que el contenedor no sabe resolver: {hosts - extra}"
    assert "host.docker.internal" in extra
    assert compose["services"]["robotin"]["environment"]["FARMACIA_DB_HOST"] in extra


def test_las_direcciones_sin_configurar_no_impiden_arrancar(compose):
    for e in compose["services"]["robotin"]["extra_hosts"]:
        if "IP_INT" in e:
            assert ":-" in e, "IP_INT* debe tener un valor por defecto para que el compose arranque"


def test_ollama_no_apunta_a_localhost_dentro_del_contenedor(compose):
    assert "localhost" not in compose["services"]["robotin"]["environment"]["OLLAMA_BASE_URL"].replace("${OLLAMA_BASE_URL_DOCKER:-", "")


def test_la_evaluacion_y_la_bitacora_tienen_volumen(compose):
    vols = compose["services"]["robotin"]["volumes"]
    assert "../../evaluacion:/srv/evaluacion" in vols
    assert any(v.endswith(":/srv/robotin/logs") for v in vols)
    assert (COMPOSE.parent / "../../evaluacion").resolve().is_dir()


def test_el_puerto_publicado_es_el_de_streamlit(compose):
    assert compose["services"]["robotin"]["ports"] == ["${ROBOTIN_PUERTO:-8501}:8501"]


@pytest.mark.skipif(not ENV_EJEMPLO.exists(), reason="no hay .env.example en la raíz")
def test_todas_las_variables_del_compose_estan_documentadas_en_env_example():
    documentadas = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", ENV_EJEMPLO.read_text(encoding="utf-8"), re.M))
    faltan = _variables(COMPOSE.read_text(encoding="utf-8")) - documentadas
    assert not faltan, f"variables del compose que faltan en .env.example: {sorted(faltan)}"


def test_el_servers_yaml_de_docker_apunta_al_contenedor_de_simulados():
    servidores = cargar_servidores(RAIZ / "config" / "servers.docker.yaml")
    cargar_roles(servidores=servidores)
    for clave, s in servidores["servidores"].items():
        assert s["url"] == f"http://simulados:{PUERTOS_CONTRATO[clave]}/mcp"


# ---------------------------------------------------------------- servidores simulados escuchando para otro contenedor
def test_los_simulados_pueden_escuchar_en_todas_las_interfaces():
    puertos = {c: puerto_libre() for c in PUERTOS_CONTRATO}
    with ServidoresSimulados(SECRETO, puertos=puertos, host="0.0.0.0") as s:
        assert httpx.post(f"http://127.0.0.1:{puertos['citas']}/mcp", json={}).status_code == 401      # responde (y exige token)
        with socket.create_connection(("127.0.0.1", puertos["medicina"]), timeout=2):
            pass
        assert s.urls["citas"].startswith("http://0.0.0.0:")
