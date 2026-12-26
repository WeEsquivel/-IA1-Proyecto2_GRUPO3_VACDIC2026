"""Variables para pronosticar unidades por producto, sucursal y semana (1 a 4 semanas).

Cada fila es (producto, sucursal, semana de origen, horizonte h). El origen es la última
semana conocida; se pronostica la semana origen + h.
  * Historia (rezagos, medias, casos, inventario): solo hasta el origen.
  * Plan conocido de antemano (calendario, promociones, cierres): de la semana objetivo.
La columna `unidades` es la etiqueta; queda vacía en las semanas futuras.
"""
import numpy as np
import pandas as pd

from .datos import tipificar
from .explicar import SEMANA, lunes

HORIZONTES = (1, 2, 3, 4)
ETIQUETA = "unidades"
CLAVES = ["producto_id", "sucursal_id", "origen", "semana", "h"]


def construir(ventas: pd.DataFrame, t: dict, corte=None) -> pd.DataFrame:
    """`corte`: último día de ventas que se puede usar (por defecto, todo)."""
    t = tipificar(t)
    if corte is not None:
        ventas = ventas[ventas.fecha < pd.Timestamp(corte) + pd.Timedelta(days=1)]
    dias = ventas.fecha.dt.normalize()
    primera = lunes(pd.Series([dias.min() + pd.Timedelta(days=6)]))[0]
    ultima = lunes(pd.Series([dias.max() - pd.Timedelta(days=6)]))[0]
    semanas = pd.date_range(primera, ultima, freq="7D", name="origen")

    productos = t["producto"].set_index("producto_id")
    sucursales = t["sucursal"].set_index("sucursal_id")
    ids = ventas.sucursal.map(dict(zip(sucursales.nombre, sucursales.index)))
    tabla = (ventas.assign(sucursal_id=ids, origen=lunes(ventas.fecha))
             .pivot_table(index="origen", columns=["producto_id", "sucursal_id"],
                          values="cantidad", aggfunc="sum")
             .reindex(index=semanas, columns=pd.MultiIndex.from_product(
                 [productos.index, sucursales.index], names=["producto_id", "sucursal_id"]))
             .fillna(0))

    # historia: el valor en la fila "origen" solo mira esa semana y anteriores
    historia = {f"rezago_{k}": tabla.shift(k) for k in range(4)}
    historia["media_4"] = tabla.rolling(4).mean()
    historia["media_8"] = tabla.rolling(8).mean()
    base = pd.concat({n: d.stack([0, 1]) for n, d in historia.items()}, axis=1).dropna()
    base = base.reset_index()

    base = _inventario(base, t["inventario"], productos, t["laboratorio"])
    base = _casos(base, t["reporte_epidemiologico"], sucursales)

    filas = pd.concat([base.assign(h=h, semana=base.origen + h * SEMANA) for h in HORIZONTES],
                      ignore_index=True)
    reales = tabla.stack([0, 1]).rename(ETIQUETA).rename_axis(
        ["semana", "producto_id", "sucursal_id"]).reset_index()
    filas = filas.merge(reales, on=["semana", "producto_id", "sucursal_id"], how="left")

    anio = filas.semana.dt.isocalendar().week.astype(int)
    filas["semana_anio"] = anio
    filas["sen_anio"] = np.sin(2 * np.pi * anio / 52)
    filas["cos_anio"] = np.cos(2 * np.pi * anio / 52)
    filas["precio_venta"] = filas.producto_id.map(productos.precio_venta).astype(float)
    filas["categoria"] = filas.producto_id.map(productos.categoria)
    filas = _promociones(filas, t["promocion"])
    filas = _cierres(filas, t["evento_sucursal"], sucursales)
    return filas.sort_values(CLAVES, ignore_index=True)


def _inventario(base, inventario, productos, laboratorios):
    """Existencias de la última foto disponible al terminar la semana de origen."""
    inv = inventario.assign(fecha=pd.to_datetime(inventario.fecha).astype("datetime64[ns]"))
    base = base.assign(fin=(base.origen + pd.Timedelta(days=6)).astype("datetime64[ns]"))
    base = pd.merge_asof(
        base.sort_values("fin"),
        inv[["producto_id", "sucursal_id", "fecha", "existencias"]].sort_values("fecha"),
        left_on="fin", right_on="fecha", by=["producto_id", "sucursal_id"])
    base["agotado"] = (base.existencias == 0).astype(int)

    # ¿está agotado un producto de marca con el mismo principio activo?
    tipo = productos.laboratorio_id.map(laboratorios.set_index("laboratorio_id").tipo)
    activo = base.producto_id.map(productos.principio_activo)
    marca_agotada = base.agotado * (base.producto_id.map(tipo) == "marca")
    total = marca_agotada.groupby([base.origen, base.sucursal_id, activo]).transform("sum")
    base["marca_agotada"] = ((total - marca_agotada) > 0).astype(int)
    return base.drop(columns=["fin", "fecha"])


def _casos(base, reportes, sucursales):
    """Casos respiratorios de la región: último reporte y su cambio en 4 semanas."""
    r = reportes.assign(origen=lunes(reportes.semana_inicio))
    casos = r.pivot_table(index="origen", columns="region", values="casos_ira", aggfunc="sum")
    casos = casos.reindex(pd.date_range(casos.index.min(), base.origen.max(), freq="7D")).ffill()
    datos = pd.concat({"casos": casos.stack(), "casos_cambio_4": (casos - casos.shift(4)).stack()},
                      axis=1).rename_axis(["origen", "region"]).reset_index()
    base = base.assign(region=base.sucursal_id.map(sucursales.region))
    return base.merge(datos, on=["origen", "region"], how="left")


def _traslape(filas, inicio, fin):
    """Fracción de la semana objetivo cubierta por el periodo [inicio, fin]."""
    desde = filas.semana.clip(lower=pd.Timestamp(inicio))
    hasta = (filas.semana + pd.Timedelta(days=6)).clip(upper=pd.Timestamp(fin))
    return ((hasta - desde).dt.days + 1).clip(lower=0) / 7


def _promociones(filas, promociones):
    filas["descuento"] = 0.0
    for p in promociones.itertuples():
        aplica = (filas.producto_id == p.producto_id if pd.notna(p.producto_id)
                  else filas.categoria == p.categoria)
        if pd.notna(p.sucursal_id):
            aplica &= filas.sucursal_id == p.sucursal_id
        valor = float(p.descuento_pct) * _traslape(filas, p.fecha_inicio, p.fecha_fin)
        filas["descuento"] = np.maximum(filas.descuento, valor.where(aplica, 0))
    filas["promocion"] = (filas.descuento > 0).astype(int)
    return filas


def _cierres(filas, eventos, sucursales):
    filas["cerrada"] = 0.0
    filas["vecina_cerrada"] = 0.0
    for e in eventos[eventos.tipo.isin(["cierre_temporal", "remodelacion"])].itertuples():
        fin = e.fecha_fin if pd.notna(e.fecha_fin) else filas.semana.max() + SEMANA
        parte = _traslape(filas, e.fecha_inicio, fin)
        propia = filas.sucursal_id == e.sucursal_id
        vecina = (filas.region == sucursales.region[e.sucursal_id]) & ~propia
        filas["cerrada"] = np.maximum(filas.cerrada, parte.where(propia, 0))
        filas["vecina_cerrada"] = np.maximum(filas.vecina_cerrada, parte.where(vecina, 0))
    return filas
