import threading
from pathlib import Path

import janus_swi as janus

RUTA_BASE = Path(__file__).resolve().parent.parent / "prolog" / "medicina.pl"
_cerrojo = threading.Lock()
_cargado = False


def _a_python(valor):
    if isinstance(valor, dict):
        return {k: _a_python(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_a_python(v) for v in valor]
    if valor == "true":
        return True
    if valor == "false":
        return False
    return valor


def cargar() -> None:
    global _cargado
    with _cerrojo:
        if not _cargado:
            janus.consult(str(RUTA_BASE))
            _cargado = True


def consultar(meta: str, **argumentos):
    cargar()
    with _cerrojo:
        respuesta = janus.query_once(meta, argumentos)
    if not respuesta["truth"]:
        raise RuntimeError("El motor de Prolog no devolvió respuesta.")
    return _a_python(respuesta["R"])


def diagnosticar(sintomas, edad, embarazo):
    return consultar("p_diagnosticar(S, E, B, R)", S=sintomas, E=edad, B=embarazo)


def recomendar(enfermedad, sintomas, edad, embarazo, alergias, actuales):
    return consultar("p_recomendar(D, S, E, B, A, M, R)", D=enfermedad, S=sintomas, E=edad,
                     B=embarazo, A=alergias, M=actuales)


def interacciones(medicamentos):
    return consultar("p_interacciones(M, R)", M=medicamentos)


def alternativas(medicamento, edad, embarazo, alergias, actuales):
    return consultar("p_alternativas(M, E, B, A, C, R)", M=medicamento, E=edad, B=embarazo,
                     A=alergias, C=actuales)


def evaluar(medicamento, edad, embarazo, alergias, actuales):
    return consultar("p_evaluar(M, E, B, A, C, R)", M=medicamento, E=edad, B=embarazo,
                     A=alergias, C=actuales)


def enfermedades():
    return consultar("p_enfermedades(R)")


def signos_alarma():
    return consultar("p_signos_alarma(R)")


def ficha(medicamento):
    return consultar("p_ficha(M, R)", M=medicamento)
