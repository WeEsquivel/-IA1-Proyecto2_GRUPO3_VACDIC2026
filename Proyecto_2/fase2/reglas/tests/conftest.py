import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture
def productos():
    return pd.DataFrame([
        (1, "Antigripal", "paracetamol + fenilefrina", "antigripal", 35.0, 16.0, False),
        (2, "Pañuelos", "no aplica", "cuidado personal", 14.0, 6.0, False),
        (3, "Jarabe", "dextrometorfano", "antigripal", 45.0, 22.0, False),
        (4, "Amoxicilina", "amoxicilina", "antibiótico", 55.0, 20.0, True),
        (5, "Vitamina C", "ácido ascórbico", "vitaminas", 38.0, 17.0, False),
        (6, "Aspirina", "ácido acetilsalicílico", "analgésico", 28.0, 15.0, False),
        (7, "Ácido acetilsalicílico", "ácido acetilsalicílico", "analgésico", 12.0, 5.0, False),
    ], columns=["producto_id", "nombre", "principio_activo", "categoria", "precio_venta", "costo", "requiere_receta"])


def _ventas(canastas, inicio="2026-01-05", cada_dia=True):
    ventas, detalle = [], []
    fecha = pd.Timestamp(inicio)
    for i, canasta in enumerate(canastas, start=1):
        ventas.append((i, fecha + pd.Timedelta(days=i % 120 if cada_dia else 0)))
        detalle += [(i, p) for p in canasta]
    return (pd.DataFrame(ventas, columns=["venta_id", "fecha"]),
            pd.DataFrame(detalle, columns=["venta_id", "producto_id"]))


@pytest.fixture
def datos_sinteticos():
    canastas = []
    for i in range(100):
        if i % 4 == 0:
            canastas.append([1, 2])
        elif i % 4 == 1:
            canastas.append([1, 3])
        elif i % 10 == 2:
            canastas.append([4, 5])
        elif i % 10 == 3:
            canastas.append([5])
        else:
            canastas.append([6] if i % 2 else [7])
    return _ventas(canastas)
