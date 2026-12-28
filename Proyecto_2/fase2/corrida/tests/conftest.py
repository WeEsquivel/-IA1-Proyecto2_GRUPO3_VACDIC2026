"""Hace importable `corrida` (vive en fase2/) y arma tablas sintéticas sin base de datos."""
import os
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

FASE2 = Path(__file__).resolve().parents[2]
if str(FASE2) not in sys.path:
    sys.path.insert(0, str(FASE2))


@pytest.fixture
def tablas_abandono() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(7)
    inicio, fin = pd.Timestamp("2025-01-01"), pd.Timestamp("2026-06-30")
    clientes, ventas, detalles = [], [], []
    venta_id = 1
    for cid in range(1, 51):
        registro = inicio + pd.Timedelta(days=int(rng.integers(0, 30)))
        clientes.append({"cliente_id": cid, "afiliado_lealtad": cid % 2 == 0, "fecha_registro": registro})
        activo_hasta = fin if cid <= 30 else inicio + pd.Timedelta(days=int(rng.integers(90, 460)))
        t = registro
        while t <= activo_hasta:
            ventas.append({"venta_id": venta_id, "fecha": t, "cliente_id": cid,
                           "total": Decimal(str(round(float(rng.uniform(40, 220)), 2)))})
            detalles.append({"venta_id": venta_id, "producto_id": 2 if cid % 3 == 0 else 1,
                             "cantidad": int(rng.integers(1, 4))})
            venta_id += 1
            t += pd.Timedelta(days=int(rng.integers(8, 25)) if cid <= 30 else int(rng.integers(20, 55)))
    productos = pd.DataFrame([{"producto_id": 1, "categoria": "Analgesicos", "requiere_receta": False},
                              {"producto_id": 2, "categoria": "Antibioticos", "requiere_receta": True}])
    return {"cliente": pd.DataFrame(clientes), "producto": productos,
            "venta": pd.DataFrame(ventas), "detalle_venta": pd.DataFrame(detalles)}


@pytest.fixture
def tablas_reglas() -> dict[str, pd.DataFrame]:
    productos = pd.DataFrame([
        (1, "Antigripal", "paracetamol", "antigripal", 35.0, 16.0, False),
        (2, "Pañuelos", "no aplica", "cuidado personal", 14.0, 6.0, False),
        (3, "Jarabe", "dextrometorfano", "antigripal", 45.0, 22.0, False),
        (4, "Amoxicilina", "amoxicilina", "antibiótico", 55.0, 20.0, True),
        (5, "Vitamina C", "ácido ascórbico", "vitaminas", 38.0, 17.0, False),
        (6, "Aspirina", "ácido acetilsalicílico", "analgésico", 28.0, 15.0, False),
        (7, "Ácido acetilsalicílico", "ácido acetilsalicílico", "analgésico", 12.0, 5.0, False),
    ], columns=["producto_id", "nombre", "principio_activo", "categoria", "precio_venta", "costo", "requiere_receta"])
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
    ventas, detalle = [], []
    for i, canasta in enumerate(canastas, start=1):
        ventas.append((i, pd.Timestamp("2026-01-05") + pd.Timedelta(days=i % 120)))
        detalle += [(i, p) for p in canasta]
    inventario = pd.DataFrame(columns=["producto_id", "sucursal_id", "fecha", "existencias"])
    return {"ventas": pd.DataFrame(ventas, columns=["venta_id", "fecha"]),
            "detalle": pd.DataFrame(detalle, columns=["venta_id", "producto_id"]),
            "productos": productos, "inventario": inventario}


@pytest.fixture(autouse=True)
def entorno_intacto():
    """La corrida deja la conexión en os.environ; cada prueba empieza con el entorno que tenía."""
    antes = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(antes)
