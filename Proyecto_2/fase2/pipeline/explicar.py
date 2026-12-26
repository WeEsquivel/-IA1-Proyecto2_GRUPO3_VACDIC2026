"""Explica quiebres cruzando las ventas con promociones, eventos, abastecimiento y
reportes epidemiológicos.

Cada tabla propone periodos con una posible causa; para cada uno se mide el efecto en
las ventas. Referencia ("esperado"):
  promoción, evento, desabasto: promedio semanal de las 8 semanas previas.
  brote: participación de la región en la categoría fuera de brotes, aplicada al total
         del país en el periodo (así se descuenta la temporada).
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .datos import cargar_tablas, tipificar  # noqa: F401  (cargar_tablas se reexporta)
from .quiebres import devianza

SEMANA = pd.Timedelta(days=7)


@dataclass(frozen=True)
class Criterios:
    semanas_previas: int = 8
    razon_brote: float = 1.5   # casos región/resto frente a su valor habitual
    semanas_brote: int = 3
    margen_pedido: int = 30    # días para asociar un pedido no surtido al inventario en 0
    z_min: float = 2.5
    cambio_min: float = 0.25


def lunes(fechas):
    fechas = pd.to_datetime(fechas)
    return (fechas - pd.to_timedelta(fechas.dt.weekday, unit="D")).dt.normalize()


def periodos_brote(reportes: pd.DataFrame, c: Criterios = Criterios()) -> list[dict]:
    casos = reportes.assign(semana=lunes(reportes.semana_inicio)).pivot_table(
        index="semana", columns="region", values="casos_ira", aggfunc="sum")
    salida = []
    for region in casos.columns:
        razon = casos[region] / casos.drop(columns=region).sum(axis=1)
        alto = razon > c.razon_brote * razon.median()
        for _, g in razon.groupby((alto != alto.shift()).cumsum()):
            if alto[g.index[0]] and len(g) >= c.semanas_brote:
                salida.append({"region": region, "inicio": g.index[0],
                               "fin": g.index[-1] + pd.Timedelta(days=6),
                               "casos": int(casos.loc[g.index, region].sum())})
    return salida


def periodos_desabasto(inventario: pd.DataFrame, ab: pd.DataFrame,
                       c: Criterios = Criterios()) -> list[dict]:
    """Inventario total en cero, confirmado por pedidos no surtidos cercanos."""
    total = inventario.assign(fecha=pd.to_datetime(inventario.fecha)).groupby(
        ["producto_id", "fecha"]).existencias.sum()
    fallidos = ab[ab.estado == "no_surtido"]
    fechas_fallidas = pd.to_datetime(fallidos.fecha_pedido)
    margen = pd.Timedelta(days=c.margen_pedido)
    salida = []
    for producto, serie in total.groupby(level=0):
        serie = serie.droplevel(0).sort_index()
        cero = serie == 0
        for _, g in serie.groupby((cero != cero.shift()).cumsum()):
            if g.iloc[0] != 0:
                continue
            inicio = g.index[0]
            despues = serie.index[serie.index > g.index[-1]]
            fin = (despues[0] if len(despues) else g.index[-1] + SEMANA) - pd.Timedelta(days=1)
            n = int(((fallidos.producto_id == producto)
                     & fechas_fallidas.between(inicio - margen, fin + margen)).sum())
            if n:
                salida.append({"producto_id": producto, "inicio": inicio, "fin": fin,
                               "pedidos_no_surtidos": n})
    return salida


def efecto(ventas, filtro, inicio, fin, c: Criterios = Criterios()) -> dict | None:
    """Compara las semanas del periodo con las semanas previas."""
    v = ventas[filtro].assign(semana=lambda d: lunes(d.fecha))
    primera = lunes(ventas.fecha).min() + SEMANA      # la primera puede estar incompleta
    desde = inicio - pd.Timedelta(days=inicio.weekday())
    semanas = pd.date_range(desde, fin, freq="7D")
    previas = pd.date_range(max(primera, desde - c.semanas_previas * SEMANA),
                            desde - SEMANA, freq="7D")
    if len(previas) < 4:
        return None
    por_semana = v.groupby("semana")[["cantidad", "monto"]].sum()
    antes = por_semana.reindex(previas, fill_value=0).mean() * len(semanas)
    ahora = por_semana.reindex(semanas, fill_value=0).sum()
    return resumen(ahora.cantidad, antes.cantidad, ahora.monto, antes.monto)


def resumen(unidades, esperadas, monto, monto_esperado) -> dict:
    return {"unidades": int(unidades), "esperadas": round(float(esperadas)),
            "efecto_unidades": round(float(unidades - esperadas)),
            "efecto_q": round(float(monto - monto_esperado), 2),
            "cambio_pct": round(float(unidades / esperadas - 1) * 100) if esperadas else None,
            "z": round(devianza(unidades, esperadas), 1) if esperadas else None}


def relevante(e: dict | None, c: Criterios) -> bool:
    return bool(e and e["z"] is not None and abs(e["z"]) >= c.z_min
                and abs(e["cambio_pct"]) >= c.cambio_min * 100)


def explicar(ventas: pd.DataFrame, t: dict, c: Criterios = Criterios()) -> pd.DataFrame:
    """Una fila por cada efecto en ventas asociado a una causa registrada."""
    t = tipificar(t)
    sucursales = t["sucursal"].set_index("sucursal_id")
    productos = t["producto"].set_index("producto_id")
    filas = []

    def claves(tipo, filtro):
        v = ventas[filtro]
        if tipo.startswith("sucursal"):
            return set(v.sucursal)
        return set(v.producto) | set(v.categoria + " / " + v.region)

    def agregar(tipo, causa, afectado, p, e, filtro):
        filas.append({"tipo": tipo, "causa": causa, "afectado": afectado,
                      "inicio": p["inicio"], "fin": p["fin"], **e,
                      "evidencia_fuerte": relevante(e, c), "series": claves(tipo, filtro)})

    def medir(tipo, causa, afectado, p, filtro):
        e = efecto(ventas, filtro, p["inicio"], p["fin"], c)
        if e:
            agregar(tipo, causa, afectado, p, e, filtro)

    for r in t["promocion"].itertuples():
        p = {"inicio": pd.Timestamp(r.fecha_inicio), "fin": pd.Timestamp(r.fecha_fin)}
        if pd.notna(r.producto_id):
            filtro, afectado = ventas.producto_id == r.producto_id, productos.nombre[r.producto_id]
        else:
            filtro, afectado = ventas.categoria == r.categoria, r.categoria
        if pd.notna(r.sucursal_id):
            nombre = sucursales.nombre[r.sucursal_id]
            filtro, afectado = filtro & (ventas.sucursal == nombre), f"{afectado} en {nombre}"
        medir("promoción", f"{r.nombre} ({r.descuento_pct:.0f} %)", afectado, p, filtro)

    for r in t["evento_sucursal"].itertuples():
        inicio = pd.Timestamp(r.fecha_inicio)
        fin = pd.Timestamp(r.fecha_fin) if pd.notna(r.fecha_fin) else inicio + 4 * SEMANA
        p, s = {"inicio": inicio, "fin": fin}, sucursales.loc[r.sucursal_id]
        causa = f"{r.tipo} de {s.nombre}"
        medir("sucursal", causa, s.nombre, p, ventas.sucursal == s.nombre)
        for vecina in sucursales[(sucursales.region == s.region) & (sucursales.nombre != s.nombre)].nombre:
            medir("sucursal vecina", causa, vecina, p, ventas.sucursal == vecina)

    for p in periodos_desabasto(t["inventario"], t["abastecimiento"], c):
        prod = productos.loc[p["producto_id"]]
        causa = f"{p['pedidos_no_surtidos']} pedidos no surtidos de {prod.nombre}"
        medir("desabasto", causa, prod.nombre, p, ventas.producto_id == p["producto_id"])
        for otro, q in productos[productos.principio_activo == prod.principio_activo].iterrows():
            if otro != p["producto_id"]:
                medir("sustituto", causa, q.nombre, p, ventas.producto_id == otro)

    brotes = periodos_brote(t["reporte_epidemiologico"], c)
    v = ventas.assign(semana=lunes(ventas.fecha))
    for p in brotes:
        dentro = (v.semana >= p["inicio"]) & (v.semana <= p["fin"])
        en_brote = np.zeros(len(v), dtype=bool)
        for q in brotes:
            if q["region"] == p["region"]:
                en_brote |= (v.semana >= q["inicio"]) & (v.semana <= q["fin"])
        for categoria, g in v.groupby("categoria"):
            fuera, periodo = g[~en_brote[v.categoria == categoria]], g[dentro[g.index]]
            total_fuera = fuera.cantidad.sum()
            if not total_fuera:
                continue
            propia = fuera[fuera.region == p["region"]]
            aqui = periodo[periodo.region == p["region"]]
            e = resumen(aqui.cantidad.sum(),
                        propia.cantidad.sum() / total_fuera * periodo.cantidad.sum(),
                        aqui.monto.sum(),
                        propia.monto.sum() / fuera.monto.sum() * periodo.monto.sum())
            # un brote solo explica subidas
            if e["efecto_unidades"] > 0 and relevante(e, c):
                agregar("brote", f"{p['casos']} casos respiratorios en {p['region']}",
                        f"{categoria} / {p['region']}", p, e,
                        (ventas.categoria == categoria) & (ventas.region == p["region"]))

    return pd.DataFrame(filas)


def cruzar(quiebres: pd.DataFrame, causas: pd.DataFrame) -> pd.DataFrame:
    """Añade a cada quiebre detectado las causas que coinciden en serie y fechas."""
    fuertes = causas[causas.evidencia_fuerte]
    explicacion = []
    for q in quiebres.itertuples():
        coincide = [f"{c.tipo}: {c.causa}" for c in fuertes.itertuples()
                    if q.serie in c.series and q.inicio <= c.fin and q.fin >= c.inicio]
        explicacion.append("; ".join(dict.fromkeys(coincide)) or "sin causa registrada")
    return quiebres.assign(explicacion=explicacion)
