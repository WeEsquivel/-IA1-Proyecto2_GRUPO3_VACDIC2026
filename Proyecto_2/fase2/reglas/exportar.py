import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ARCHIVO_REGLAS = "reglas.json"
ARCHIVO_METRICAS = "metrics.json"


def _a_json(reglas: pd.DataFrame) -> list[dict]:
    return [
        {"antecedentes": list(r.antecedentes), "consecuentes": list(r.consecuentes),
         "soporte": round(float(r.soporte), 6), "confianza": round(float(r.confianza), 6),
         "lift": round(float(r.lift), 6)}
        for r in reglas.itertuples()
    ]


def exportar(carpeta: str | Path, reglas: pd.DataFrame, items: pd.DataFrame, parametros: dict,
             metricas: dict, combos: list[dict], mas_vendidos: list[str] | None = None) -> None:
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    generado = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    catalogo = {
        item: {"nombre": f["nombre"], "productos": f["productos"], "requiere_receta": f["requiere_receta"],
               "precio": round(f["precio"], 2), "costo": round(f["costo"], 2)}
        for item, f in items.iterrows()
    }
    contenido = {"generado": generado, "parametros": parametros, "items": catalogo,
                 "mas_vendidos": mas_vendidos or [], "reglas": _a_json(reglas), "combos": combos}
    (carpeta / ARCHIVO_REGLAS).write_text(json.dumps(contenido, ensure_ascii=False, indent=2), encoding="utf-8")
    medidas = {"generado": generado, "parametros": parametros, "reglas": len(reglas), **metricas}
    (carpeta / ARCHIVO_METRICAS).write_text(json.dumps(medidas, ensure_ascii=False, indent=2), encoding="utf-8")


def cargar(carpeta: str | Path) -> dict:
    return json.loads((Path(carpeta) / ARCHIVO_REGLAS).read_text(encoding="utf-8"))
