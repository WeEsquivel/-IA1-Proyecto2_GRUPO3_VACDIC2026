"""Configuración de las reglas de limpieza.

Cada tabla declara sus columnas y qué regla se aplica a cuáles. Las decisiones
(excluir, corregir o conservar) viven aquí, no escondidas en el código, para que el grupo
pueda cambiarlas sin tocar las reglas.
"""
from __future__ import annotations

from dataclasses import dataclass, field

DECISIONES = ("excluir", "corregir", "conservar", "anular")
VERBO = {"excluir": "excluye", "corregir": "corrige", "conservar": "conserva y reporta", "anular": "anula"}
TIPOS = ("texto", "entero", "decimal", "fecha", "booleano")


@dataclass(frozen=True)
class Rango:
    """Regla de negocio: un valor fuera de [minimo, maximo] es imposible."""
    columna: str
    minimo: float | None = None
    maximo: float | None = None
    minimo_exclusivo: bool = False       # True: el mínimo mismo ya es inválido (precio > 0)
    maximo_exclusivo: bool = False
    grupo: str | None = None             # con decision="corregir": mediana de este grupo
    decision: str = "excluir"
    motivo: str = ""


@dataclass(frozen=True)
class Iqr:
    """Regla estadística: fuera de [Q1 - k*IQR, Q3 + k*IQR] dentro de cada grupo.

    Si el grupo es casi constante (IQR = 0), un valor es atípico cuando supera
    `razon_constante` veces la mediana o es menor que su `razon_constante`-ésima parte.
    Los grupos con menos de `min_grupo` datos no se evalúan.
    """
    columna: str
    grupo: str | None = None
    k: float = 3.0
    min_grupo: int = 8
    razon_constante: float = 10.0
    decision: str = "conservar"
    motivo: str = ""


@dataclass(frozen=True)
class OrdenFechas:
    """`antes` no puede ser posterior a `despues` (pedido/entrega, inicio/fin)."""
    antes: str
    despues: str
    decision: str = "excluir"            # corregir = deja `despues` vacío
    motivo: str = ""


@dataclass(frozen=True)
class Nombre:
    """Columna de texto cuyas variantes de escritura se unifican."""
    columna: str
    difuso: bool = False                 # coincidencia aproximada además de la normalizada
    umbral: float = 0.88


@dataclass(frozen=True)
class Referencia:
    """Llave foránea. `anular` deja vacío el valor huérfano; `excluir` borra la fila."""
    columna: str
    padre: str
    columna_padre: str
    decision: str = "excluir"


@dataclass(frozen=True)
class Contraste:
    """Compara `columna` con la mediana por `llave` de otra tabla (el precio del producto contra
    el precio de sus ventas). Un valor ≤ 0 o que se aparte más de `razon` veces se corrige con
    esa mediana, que es el valor que el sistema usó en realidad."""
    columna: str
    tabla: str
    llave: str
    columna_otra: str
    razon: float = 10.0
    decision: str = "corregir"
    motivo: str = ""


@dataclass(frozen=True)
class Recalculo:
    """Rellena `columna` vacía con la suma de las líneas de otra tabla (total de la venta).

    Solo se usan líneas válidas (cantidad > 0, precio > 0, descuento 0-100, sin repetir) y solo
    si la venta tiene al menos una y todas sus líneas son válidas.
    """
    columna: str
    detalle: str
    llave: str
    cantidad: str
    precio: str
    descuento: str | None = None
    motivo: str = ""


@dataclass(frozen=True)
class Tabla:
    nombre: str
    columnas: dict = field(default_factory=dict)         # columna -> tipo (TIPOS)
    clave_primaria: tuple = ()
    obligatorias: tuple = ()                             # nulo -> se elimina la fila
    imputar: dict = field(default_factory=dict)          # columna -> estrategia
    clave_unica: tuple = ()                              # única en el negocio (nombre, correo)
    clave_logica: tuple = ()                             # misma venta registrada dos veces
    logica_exige: tuple = ()                             # columnas que deben tener valor
    rangos: tuple = ()
    iqr: tuple = ()
    orden_fechas: tuple = ()
    nombres: tuple = ()
    referencias: tuple = ()
    recalcular: tuple = ()
    contrastes: tuple = ()


@dataclass
class Config:
    tablas: dict
    orden: tuple = ()                                    # vacío: se deduce de las referencias
    tokens_nulos: frozenset = frozenset(
        {"", "na", "n/a", "n.a.", "null", "none", "nan", "nil", "-", "--", "s/d", "sin dato", "?"})
    tokens_verdadero: frozenset = frozenset({"true", "t", "1", "si", "sí", "s", "y", "yes", "verdadero"})
    tokens_falso: frozenset = frozenset({"false", "f", "0", "no", "n", "falso"})
    dia_primero: bool = True                             # 05/01/2026 = 5 de enero
    fecha_minima: str = "1901-01-01"                     # 1900-01-01 es el «sin fecha» de Excel/SQL Server;
    # solo se descarta lo imposible,
    fecha_maxima: str = "2100-12-31"                     # nunca "fechas futuras": podrían ser válidas
    sufijos_empresa: frozenset = frozenset({
        "sa", "s a", "s.a", "sas", "srl", "s r l", "ltda", "ltd", "inc", "corp", "co", "cia",
        "gmbh", "ag", "llc", "de c v", "cv", "laboratorios", "laboratorio", "lab", "labs",
        "farmaceutica", "farmaceutico", "farma", "pharma", "industrias", "industries"})
    equivalencias: dict = field(default_factory=dict)    # (tabla, columna) -> {variante: canónico}
    anio_pivote: int | None = None                       # None: los dos últimos dígitos del año actual
    version_reglas: str = "0.1-borrador"

    def pivote_anio(self) -> int:
        from datetime import date
        return self.anio_pivote if self.anio_pivote is not None else date.today().year % 100

    def orden_proceso(self) -> list:
        """Padres antes que hijos (necesario para reasignar y revisar llaves foráneas)."""
        if self.orden:
            return [t for t in self.orden if t in self.tablas] + \
                   [t for t in self.tablas if t not in self.orden]
        pendientes, listo = dict(self.tablas), []
        while pendientes:
            avance = False
            for nombre, tabla in list(pendientes.items()):
                padres = {r.padre for r in tabla.referencias if r.padre != nombre and r.padre in self.tablas}
                if padres <= set(listo):
                    listo.append(nombre)
                    del pendientes[nombre]
                    avance = True
            if not avance:                              # ciclo: se procesa lo que quede
                listo.extend(pendientes)
                break
        return listo
