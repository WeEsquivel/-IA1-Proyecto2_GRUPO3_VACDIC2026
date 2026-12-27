"""Parámetros de la corrida: conexión, fechas de corte, regresión, clasificador y umbral.

Orden de prioridad (gana el de más abajo): valores por defecto, archivo JSON (`--config`),
variables de entorno `PIPELINE_*` y argumentos de la línea de comandos. La contraseña de la
base nunca viaja en un archivo ni en un argumento: solo en `ROBOTIN_GERENTE_PASSWORD`
(o dentro de `FARMACIA_DB_URL`).
"""
import argparse
import json
import os
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path

from sqlalchemy.engine import make_url

from abandono.calibracion import CRITERIOS_UMBRAL
from abandono.entrenamiento import MODELOS_CANDIDATOS
from pipeline.pronostico import MODELOS as REGRESIONES

FASE2 = Path(__file__).resolve().parents[1]
MODELOS_DEFECTO = FASE2.parent / "models"
REPORTES_DEFECTO = FASE2 / "reportes"

REGRESION_OPCIONES = ("auto", *REGRESIONES)
CLASIFICADOR_OPCIONES = ("auto", *MODELOS_CANDIDATOS)
PASOS = ("pronostico", "abandono", "reglas", "reporte")


class ErrorDeParametros(ValueError):
    """Un parámetro falta o tiene un valor que no sirve."""


@dataclass
class Conexion:
    host: str = "localhost"
    puerto: int = 5432
    nombre: str = "farmacia"
    usuario: str = "robotin_gerente"

    def entorno(self) -> dict[str, str]:
        return {"FARMACIA_DB_HOST": self.host, "FARMACIA_DB_PUERTO": str(self.puerto),
                "FARMACIA_DB_NOMBRE": self.nombre, "FARMACIA_DB_USUARIO": self.usuario}


@dataclass
class Parametros:
    conexion: Conexion = field(default_factory=Conexion)
    fecha_corte: str | None = None       # último día de ventas que se usa en todo el análisis
    corte_test: str | None = None        # inicio del holdout del clasificador (defecto: última ventana completa)
    regresion: str = "auto"              # modelo de pronóstico; auto = el de menor MAE
    clasificador: str = "gradient_boosting"
    umbral: float | None = None          # None = lo ajusta `criterio_umbral` sobre predicciones fuera de muestra
    criterio_umbral: str = "f1"
    horizonte_dias: int = 90
    paso_dias: int = 30
    min_historia_dias: int = 90
    semilla: int = 42
    limpiar: bool = True
    pasos: tuple[str, ...] = PASOS
    salida_modelos: str = str(MODELOS_DEFECTO)
    salida_reportes: str = str(REPORTES_DEFECTO)

    def publicos(self) -> dict:
        """Los parámetros tal como se guardan en el resultado de la corrida (sin secretos)."""
        datos = asdict(self)
        datos["pasos"] = list(self.pasos)
        return datos


def _fecha(valor, nombre: str) -> str | None:
    if valor in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valor)).isoformat()
    except ValueError:
        raise ErrorDeParametros(f"{nombre} debe ser una fecha YYYY-MM-DD, no {valor!r}.") from None


def _bool(valor, nombre: str) -> bool:
    if isinstance(valor, bool):
        return valor
    texto = str(valor).strip().lower()
    if texto in {"1", "true", "si", "sí", "yes", "t"}:
        return True
    if texto in {"0", "false", "no", "f"}:
        return False
    raise ErrorDeParametros(f"{nombre} debe ser verdadero o falso, no {valor!r}.")


def _entero(valor, nombre: str, minimo: int) -> int:
    try:
        numero = int(str(valor).strip())
    except ValueError:
        raise ErrorDeParametros(f"{nombre} debe ser un entero, no {valor!r}.") from None
    if numero < minimo:
        raise ErrorDeParametros(f"{nombre} debe ser mayor o igual a {minimo}.")
    return numero


def _opcion(valor, nombre: str, opciones) -> str:
    if valor not in opciones:
        raise ErrorDeParametros(f"{nombre} debe ser uno de {', '.join(opciones)}; llegó {valor!r}.")
    return valor


def _umbral(valor):
    if valor in (None, "", "auto"):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise ErrorDeParametros(f"umbral debe ser un número entre 0 y 1 o 'auto', no {valor!r}.") from None
    if not 0.0 < numero < 1.0:
        raise ErrorDeParametros("umbral debe estar entre 0 y 1 (sin incluirlos).")
    return numero


def _pasos(valor) -> tuple[str, ...]:
    lista = [p.strip() for p in valor.split(",")] if isinstance(valor, str) else list(valor)
    for p in lista:
        _opcion(p, "pasos", PASOS)
    if not lista:
        raise ErrorDeParametros("pasos no puede quedar vacío.")
    return tuple(p for p in PASOS if p in lista)


def _desde_url(url: str) -> tuple[Conexion, str | None]:
    partes = make_url(url)
    base = Conexion()
    return Conexion(host=partes.host or base.host, puerto=partes.port or base.puerto,
                    nombre=partes.database or base.nombre, usuario=partes.username or base.usuario), partes.password


def resolver_conexion(archivo: dict, entorno, cli: dict) -> tuple[Conexion, str]:
    """Conexión y contraseña. La contraseña solo sale del entorno (o de FARMACIA_DB_URL)."""
    if "clave" in archivo or "password" in archivo:
        raise ErrorDeParametros("La contraseña no va en el archivo de configuración: use ROBOTIN_GERENTE_PASSWORD.")
    datos = asdict(Conexion())
    clave_url = None
    if entorno.get("FARMACIA_DB_URL"):
        desde_url, clave_url = _desde_url(entorno["FARMACIA_DB_URL"])
        datos.update(asdict(desde_url))
    for destino, variable in (("host", "FARMACIA_DB_HOST"), ("puerto", "FARMACIA_DB_PUERTO"),
                              ("nombre", "FARMACIA_DB_NOMBRE"), ("usuario", "FARMACIA_DB_USUARIO")):
        if entorno.get(variable):
            datos[destino] = entorno[variable]
    datos.update({k: v for k, v in archivo.items() if k in datos and v not in (None, "")})
    datos.update({k: v for k, v in cli.items() if v not in (None, "")})
    conexion = Conexion(host=str(datos["host"]), puerto=_entero(datos["puerto"], "puerto", 1),
                        nombre=str(datos["nombre"]), usuario=str(datos["usuario"]))
    clave = entorno.get("ROBOTIN_GERENTE_PASSWORD") or clave_url
    if not clave:
        raise ErrorDeParametros("Falta ROBOTIN_GERENTE_PASSWORD en el entorno (o la clave dentro de FARMACIA_DB_URL).")
    return conexion, clave


_ENTORNO = {  # campo -> variable de entorno
    "fecha_corte": ("PIPELINE_FECHA_CORTE", "FECHA_CORTE"), "corte_test": ("PIPELINE_CORTE_TEST",),
    "regresion": ("PIPELINE_REGRESION", "MODELO"), "clasificador": ("PIPELINE_CLASIFICADOR",),
    "umbral": ("PIPELINE_UMBRAL",), "criterio_umbral": ("PIPELINE_CRITERIO_UMBRAL",),
    "horizonte_dias": ("PIPELINE_HORIZONTE_DIAS",), "paso_dias": ("PIPELINE_PASO_DIAS",),
    "min_historia_dias": ("PIPELINE_MIN_HISTORIA_DIAS",), "semilla": ("PIPELINE_SEMILLA",),
    "limpiar": ("PIPELINE_LIMPIAR",), "pasos": ("PIPELINE_PASOS",),
    "salida_modelos": ("PIPELINE_SALIDA_MODELOS",), "salida_reportes": ("PIPELINE_SALIDA_REPORTES",),
}


def _leer_archivo(ruta: str | None) -> dict:
    if not ruta:
        return {}
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except OSError as error:
        raise ErrorDeParametros(f"No se pudo leer el archivo de configuración {ruta}: {error}") from None
    except json.JSONDecodeError as error:
        raise ErrorDeParametros(f"El archivo de configuración {ruta} no es JSON válido: {error}") from None
    if not isinstance(datos, dict):
        raise ErrorDeParametros("El archivo de configuración debe ser un objeto JSON.")
    desconocidos = set(datos) - {f.name for f in fields(Parametros)}
    if desconocidos:
        raise ErrorDeParametros(f"Parámetros desconocidos en el archivo: {', '.join(sorted(desconocidos))}.")
    return datos


def crear_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="corrida", description="Corre toda la Fase 2: pronóstico, abandono, reglas y reporte de BI.")
    p.add_argument("--config", help="archivo JSON con los parámetros (ver corrida/corrida.ejemplo.json)")
    g = p.add_argument_group("conexión (la contraseña va en ROBOTIN_GERENTE_PASSWORD)")
    g.add_argument("--host")
    g.add_argument("--puerto")
    g.add_argument("--base", dest="nombre_bd", help="nombre de la base (defecto: farmacia)")
    g.add_argument("--usuario")
    f = p.add_argument_group("fechas de corte (YYYY-MM-DD)")
    f.add_argument("--fecha-corte", help="último día de ventas que se usa en todo el análisis")
    f.add_argument("--corte-test", help="inicio del holdout del clasificador (defecto: última ventana completa)")
    m = p.add_argument_group("modelos")
    m.add_argument("--regresion", choices=REGRESION_OPCIONES, help="modelo de pronóstico (defecto: auto)")
    m.add_argument("--clasificador", choices=CLASIFICADOR_OPCIONES, help="clasificador de abandono (defecto: gradient_boosting)")
    m.add_argument("--umbral", help="umbral de probabilidad entre 0 y 1, o auto (defecto: auto)")
    m.add_argument("--criterio-umbral", choices=CRITERIOS_UMBRAL, help="criterio del umbral automático (defecto: f1)")
    m.add_argument("--horizonte-dias", help="ventana futura de abandono (defecto: 90)")
    m.add_argument("--paso-dias", help="separación entre cortes de entrenamiento (defecto: 30)")
    m.add_argument("--min-historia-dias", help="historia mínima antes del primer corte (defecto: 90)")
    m.add_argument("--semilla", help="semilla aleatoria (defecto: 42)")
    o = p.add_argument_group("ejecución")
    o.add_argument("--limpiar", choices=("si", "no"), help="pasar las tablas por la limpieza antes de analizar (defecto: si)")
    o.add_argument("--pasos", help=f"lista separada por comas de {', '.join(PASOS)} (defecto: todos)")
    o.add_argument("--salida-modelos", help="carpeta models/ (defecto: Proyecto_2/models)")
    o.add_argument("--salida-reportes", help="carpeta del reporte (defecto: fase2/reportes)")
    return p


def cargar_parametros(argv=None, entorno=None) -> tuple[Parametros, str]:
    """Devuelve los parámetros ya validados y la contraseña de la base."""
    entorno = os.environ if entorno is None else entorno
    args = crear_parser().parse_args(argv)
    archivo = _leer_archivo(args.config)
    valores = {f.name: getattr(Parametros(), f.name) for f in fields(Parametros) if f.name != "conexion"}
    valores.update({k: v for k, v in archivo.items() if k != "conexion"})
    for campo, variables in _ENTORNO.items():
        for variable in variables:
            if entorno.get(variable) not in (None, ""):
                valores[campo] = entorno[variable]
                break
    cli = {"fecha_corte": args.fecha_corte, "corte_test": args.corte_test, "regresion": args.regresion,
           "clasificador": args.clasificador, "umbral": args.umbral, "criterio_umbral": args.criterio_umbral,
           "horizonte_dias": args.horizonte_dias, "paso_dias": args.paso_dias,
           "min_historia_dias": args.min_historia_dias, "semilla": args.semilla, "limpiar": args.limpiar,
           "pasos": args.pasos, "salida_modelos": args.salida_modelos, "salida_reportes": args.salida_reportes}
    valores.update({k: v for k, v in cli.items() if v is not None})

    conexion, clave = resolver_conexion(
        archivo.get("conexion", {}), entorno,
        {"host": args.host, "puerto": args.puerto, "nombre": args.nombre_bd, "usuario": args.usuario})
    parametros = Parametros(
        conexion=conexion,
        fecha_corte=_fecha(valores["fecha_corte"], "fecha_corte"),
        corte_test=_fecha(valores["corte_test"], "corte_test"),
        regresion=_opcion(valores["regresion"], "regresion", REGRESION_OPCIONES),
        clasificador=_opcion(valores["clasificador"], "clasificador", CLASIFICADOR_OPCIONES),
        umbral=_umbral(valores["umbral"]),
        criterio_umbral=_opcion(valores["criterio_umbral"], "criterio_umbral", CRITERIOS_UMBRAL),
        horizonte_dias=_entero(valores["horizonte_dias"], "horizonte_dias", 1),
        paso_dias=_entero(valores["paso_dias"], "paso_dias", 1),
        min_historia_dias=_entero(valores["min_historia_dias"], "min_historia_dias", 0),
        semilla=_entero(valores["semilla"], "semilla", 0),
        limpiar=_bool(valores["limpiar"], "limpiar"),
        pasos=_pasos(valores["pasos"]),
        salida_modelos=str(valores["salida_modelos"]),
        salida_reportes=str(valores["salida_reportes"]),
    )
    if parametros.fecha_corte and parametros.corte_test and parametros.corte_test > parametros.fecha_corte:
        raise ErrorDeParametros("corte_test no puede ser posterior a fecha_corte.")
    return parametros, clave
