"""Hace importable `limpieza` (vive en fase2/) y arma ayudas comunes de prueba."""
import sys
from dataclasses import replace
from pathlib import Path

import pytest

FASE2 = Path(__file__).resolve().parents[2]
if str(FASE2) not in sys.path:
    sys.path.insert(0, str(FASE2))

from limpieza.config import Config, Tabla  # noqa: E402
from limpieza.reporte import Reporte  # noqa: E402


@pytest.fixture
def cfg():
    return Config(tablas={})


@pytest.fixture
def cfg_mes_primero(cfg):
    return replace(cfg, dia_primero=False)


@pytest.fixture
def rep():
    """Reporte de una tabla de prueba."""
    return Reporte("prueba").nueva_tabla("t", 0, {})


@pytest.fixture
def tabla():
    """Constructor de tablas de prueba: tabla(columnas={...}, rangos=(...))."""
    def _crear(**kw):
        return Tabla(nombre=kw.pop("nombre", "t"), **kw)
    return _crear
