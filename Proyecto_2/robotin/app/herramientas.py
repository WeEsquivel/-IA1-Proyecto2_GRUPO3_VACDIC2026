"""Herramientas que Robotín entrega al modelo de lenguaje (issue #40).

Capa 1 de permisos (docs/contratos.md, sección 3): al modelo solo llegan las tools que
roles.yaml permite al rol, aunque un servidor ofrezca más. Si dos tarjetas ofrecen una tool
con el mismo nombre, se antepone el nombre de la tarjeta (tarjeta__tool); la llamada al
servidor sigue usando el nombre original.
"""
import asyncio
from collections import Counter
from dataclasses import dataclass, field

from app.mcp_cliente import explicar_error


@dataclass
class ResultadoHerramientas:
    tools: list = field(default_factory=list)      # herramientas de LangChain listas para el agente
    caidas: dict = field(default_factory=dict)     # {tarjeta: motivo} de las tarjetas que no respondieron
    tarjeta_de: dict = field(default_factory=dict)  # {nombre de la tool que ve el modelo: tarjeta}


async def herramientas_del_rol_async(cliente, rol: str, roles: dict, conexion_s: float = 3) -> ResultadoHerramientas:
    permitidas = roles[rol]

    async def de_una(tarjeta):
        async with asyncio.timeout(conexion_s):
            return await cliente.get_tools(server_name=tarjeta)

    resultados = await asyncio.gather(*(de_una(c) for c in permitidas), return_exceptions=True)

    salida = ResultadoHerramientas()
    por_tarjeta = {}
    for tarjeta, r in zip(permitidas, resultados):
        if isinstance(r, BaseException):
            salida.caidas[tarjeta] = explicar_error(r)
            continue
        por_tarjeta[tarjeta] = [t for t in r if t.name in permitidas[tarjeta]]

    repetidos = {n for n, k in Counter(t.name for ts in por_tarjeta.values() for t in ts).items() if k > 1}
    for tarjeta, ts in por_tarjeta.items():
        for t in ts:
            t = t.model_copy(update={"name": f"{tarjeta}__{t.name}"}) if t.name in repetidos else t
            salida.tools.append(t)
            salida.tarjeta_de[t.name] = tarjeta
    return salida


def herramientas_del_rol(cliente, rol: str, roles: dict, conexion_s: float = 3) -> ResultadoHerramientas:
    """Versión síncrona para Streamlit."""
    return asyncio.run(herramientas_del_rol_async(cliente, rol, roles, conexion_s))
