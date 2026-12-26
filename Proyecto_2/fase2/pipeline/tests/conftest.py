"""Hace importable `pipeline` (vive en fase2/), igual que en limpieza y reglas.

Así las pruebas corren igual desde la raíz del repositorio, desde Proyecto_2 o desde fase2.
"""
import sys
from pathlib import Path

FASE2 = Path(__file__).resolve().parents[2]
if str(FASE2) not in sys.path:
    sys.path.insert(0, str(FASE2))
