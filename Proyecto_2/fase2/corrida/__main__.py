"""Un solo comando para toda la Fase 2: `python -m corrida` (desde fase2/)."""
import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import pasos
from .parametros import ErrorDeParametros, cargar_parametros


def ejecutar(parametros, clave: str) -> dict:
    """Corre los pasos pedidos, en orden; si uno falla, lo registra y se detiene."""
    pasos.aplicar_conexion(parametros, clave)
    resultado = {"inicio": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                 "parametros": parametros.publicos(), "pasos": {}, "estado": "completo"}
    acciones = {"pronostico": pasos.paso_pronostico, "abandono": pasos.paso_abandono, "reglas": pasos.paso_reglas}
    modelo_regresion = None
    for nombre in parametros.pasos:
        t0 = time.perf_counter()
        print(f"[{nombre}] ...", flush=True)
        try:
            if nombre == "reporte":
                salida = pasos.paso_reporte(parametros, modelo_regresion)
            else:
                salida = acciones[nombre](parametros)
            if nombre == "pronostico":
                modelo_regresion = salida["modelo"]
            resultado["pasos"][nombre] = {"estado": "ok", "segundos": round(time.perf_counter() - t0, 1), **salida}
            print(f"[{nombre}] listo en {resultado['pasos'][nombre]['segundos']} s", flush=True)
        except Exception as error:  # el resumen debe quedar escrito aunque un paso falle
            traceback.print_exc()
            resultado["pasos"][nombre] = {"estado": "error", "segundos": round(time.perf_counter() - t0, 1),
                                          "error": f"{type(error).__name__}: {error}"[-1500:]}
            resultado["estado"] = "con errores"
            break
    resultado["fin"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    pasos.escribir_json(Path(parametros.salida_modelos) / "corrida.json", resultado)
    return resultado


def main(argv=None) -> int:
    try:
        parametros, clave = cargar_parametros(argv)
    except ErrorDeParametros as error:
        print(f"Parámetros inválidos: {error}", file=sys.stderr)
        return 2
    resultado = ejecutar(parametros, clave)
    print(json.dumps({k: {"estado": v["estado"], "segundos": v["segundos"]} for k, v in resultado["pasos"].items()},
                     indent=2, ensure_ascii=False))
    print(f"Resumen: {Path(parametros.salida_modelos) / 'corrida.json'}")
    return 0 if resultado["estado"] == "completo" else 1


if __name__ == "__main__":
    sys.exit(main())
