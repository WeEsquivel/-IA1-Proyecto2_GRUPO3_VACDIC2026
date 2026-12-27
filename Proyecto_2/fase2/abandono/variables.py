"""Variables de comportamiento por cliente alineadas con clienteBd.ts."""

import numpy as np
import pandas as pd

from .datos import normalizar_tablas

VARIABLES: tuple[str, ...] = (
    "recencia_dias",
    "frecuencia",
    "monto_total",
    "ticket_promedio",
    "unidades_totales",
    "categorias_distintas",
    "pct_receta",
    "antiguedad_dias",
    "afiliado_lealtad",
    "tendencia_compras_90d",
    "pct_uso_promocion",
    "sucursal_habitual_id",
)

COLUMNAS_SALIDA: tuple[str, ...] = ("cliente_id", "fecha_corte", *VARIABLES)


def normalizar_fecha_corte(fecha_corte: str | pd.Timestamp) -> pd.Timestamp:
    ts = pd.Timestamp(fecha_corte)
    if pd.isna(ts):
        raise ValueError("fecha_corte no es una fecha valida.")
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return ts.normalize()


def _mascara_en_promocion(
    det_hist: pd.DataFrame,
    promocion: pd.DataFrame,
) -> pd.Series:
    en_promo = det_hist["descuento"].fillna(0.0) > 0.0
    if promocion.empty:
        return en_promo

    for _, promo in promocion.iterrows():
        f_ini = promo["fecha_inicio"]
        f_fin = promo["fecha_fin"]
        if pd.isna(f_ini) or pd.isna(f_fin):
            continue
        m = (det_hist["fecha"] >= f_ini) & (det_hist["fecha"] <= f_fin)
        if pd.notna(promo["sucursal_id"]):
            m &= det_hist["sucursal_id"] == int(promo["sucursal_id"])
        if pd.notna(promo["producto_id"]):
            m &= det_hist["producto_id"] == int(promo["producto_id"])
        elif promo["categoria"] is not None and str(promo["categoria"]).strip():
            m &= det_hist["categoria"] == str(promo["categoria"]).strip()
        else:
            continue
        en_promo = en_promo | m
    return en_promo


def calcular_variables(
    tablas: dict[str, pd.DataFrame],
    fecha_corte: str | pd.Timestamp,
) -> pd.DataFrame:
    """Calcula variables de cada cliente usando unicamente datos <= fecha_corte."""
    corte = normalizar_fecha_corte(fecha_corte)
    t = normalizar_tablas(tablas)

    venta = t["venta"]
    venta_hist = venta.loc[
        venta["cliente_id"].notna() & venta["fecha"].notna() & (venta["fecha"] <= corte)
    ].copy()

    if venta_hist.empty:
        return pd.DataFrame(columns=list(COLUMNAS_SALIDA))

    if venta_hist["total"].isna().any():
        raise ValueError("Hay ventas con total nulo o no numerico en el historial.")
    if venta_hist["venta_id"].isna().any():
        raise ValueError("Hay ventas con venta_id nulo en el historial.")

    venta_hist["cliente_id"] = venta_hist["cliente_id"].astype("int64")
    venta_hist["venta_id"] = venta_hist["venta_id"].astype("int64")

    ventas_cli = (
        venta_hist.groupby("cliente_id", as_index=False)
        .agg(
            frecuencia=("venta_id", "nunique"),
            monto_total=("total", "sum"),
            ticket_promedio=("total", "mean"),
            ultima_compra=("fecha", "max"),
        )
    )

    lim_90 = corte - pd.Timedelta(days=90)
    lim_180 = corte - pd.Timedelta(days=180)
    ult_90 = (
        venta_hist.loc[venta_hist["fecha"] > lim_90]
        .groupby("cliente_id", as_index=False)["venta_id"]
        .nunique()
        .rename(columns={"venta_id": "compras_ult_90d"})
    )
    prev_90 = (
        venta_hist.loc[(venta_hist["fecha"] > lim_180) & (venta_hist["fecha"] <= lim_90)]
        .groupby("cliente_id", as_index=False)["venta_id"]
        .nunique()
        .rename(columns={"venta_id": "compras_prev_90d"})
    )

    v_suc = venta_hist.loc[venta_hist["sucursal_id"].notna()].copy()
    if v_suc.empty:
        suc_cli = pd.DataFrame(
            {
                "cliente_id": pd.Series(dtype="int64"),
                "sucursal_habitual_id": pd.Series(dtype="int64"),
            }
        )
    else:
        v_suc["sucursal_id"] = v_suc["sucursal_id"].astype("int64")
        suc_cnt = (
            v_suc.groupby(["cliente_id", "sucursal_id"], as_index=False)
            .agg(cnt=("venta_id", "nunique"), ult_f=("fecha", "max"))
            .sort_values(
                ["cliente_id", "cnt", "ult_f", "sucursal_id"],
                ascending=[True, False, False, True],
            )
            .drop_duplicates(subset=["cliente_id"], keep="first")
        )
        suc_cli = suc_cnt[["cliente_id", "sucursal_id"]].rename(
            columns={"sucursal_id": "sucursal_habitual_id"}
        )

    detalle = t["detalle_venta"].dropna(subset=["venta_id", "producto_id"]).copy()
    producto = t["producto"].dropna(subset=["producto_id"]).copy()

    if not detalle.empty and detalle["cantidad"].isna().any():
        raise ValueError("Hay lineas de detalle_venta con cantidad nula o no numerica.")

    detalle["venta_id"] = detalle["venta_id"].astype("int64")
    detalle["producto_id"] = detalle["producto_id"].astype("int64")
    producto["producto_id"] = producto["producto_id"].astype("int64")

    det_hist = (
        detalle.merge(
            venta_hist[["venta_id", "cliente_id", "fecha", "sucursal_id"]],
            on="venta_id",
            how="inner",
        )
        .merge(
            producto[["producto_id", "categoria", "requiere_receta"]],
            on="producto_id",
            how="inner",
        )
    )

    if det_hist.empty:
        detalle_cli = pd.DataFrame(
            {
                "cliente_id": pd.Series(dtype="int64"),
                "unidades_totales": pd.Series(dtype="float64"),
                "categorias_distintas": pd.Series(dtype="int64"),
                "pct_receta": pd.Series(dtype="float64"),
                "ventas_con_promo": pd.Series(dtype="int64"),
            }
        )
    else:
        det_hist["unidades_receta"] = np.where(
            det_hist["requiere_receta"], det_hist["cantidad"], 0.0
        )
        detalle_base = (
            det_hist.groupby("cliente_id", as_index=False)
            .agg(
                unidades_totales=("cantidad", "sum"),
                categorias_distintas=("categoria", "nunique"),
                unidades_receta=("unidades_receta", "sum"),
            )
        )
        detalle_base["pct_receta"] = np.where(
            detalle_base["unidades_totales"] > 0,
            detalle_base["unidades_receta"] / detalle_base["unidades_totales"],
            0.0,
        )
        detalle_base["pct_receta"] = detalle_base["pct_receta"].clip(0.0, 1.0).round(4)

        en_promo = _mascara_en_promocion(det_hist, t["promocion"])
        promo_cli = (
            det_hist.loc[en_promo]
            .groupby("cliente_id", as_index=False)["venta_id"]
            .nunique()
            .rename(columns={"venta_id": "ventas_con_promo"})
        )
        detalle_cli = (
            detalle_base.drop(columns=["unidades_receta"])
            .merge(promo_cli, on="cliente_id", how="left")
        )
        detalle_cli["ventas_con_promo"] = detalle_cli["ventas_con_promo"].fillna(0).astype(int)

    cliente = t["cliente"].dropna(subset=["cliente_id"]).copy()
    cliente["cliente_id"] = cliente["cliente_id"].astype("int64")

    df = (
        cliente[["cliente_id", "afiliado_lealtad", "fecha_registro"]]
        .merge(ventas_cli, on="cliente_id", how="inner")
        .merge(ult_90, on="cliente_id", how="left")
        .merge(prev_90, on="cliente_id", how="left")
        .merge(suc_cli, on="cliente_id", how="left")
        .merge(detalle_cli, on="cliente_id", how="left")
    )

    if df["fecha_registro"].isna().any():
        raise ValueError("Hay clientes en la cohorte sin fecha_registro valida.")

    df["unidades_totales"] = df["unidades_totales"].fillna(0).round().astype(int)
    df["categorias_distintas"] = df["categorias_distintas"].fillna(0).astype(int)
    df["pct_receta"] = df["pct_receta"].fillna(0.0).astype(float).round(4)
    df["frecuencia"] = df["frecuencia"].astype(int)
    df["monto_total"] = df["monto_total"].astype(float).round(2)
    df["ticket_promedio"] = df["ticket_promedio"].astype(float).round(2)
    df["recencia_dias"] = (corte - df["ultima_compra"]).dt.days.clip(lower=0).astype(int)
    df["antiguedad_dias"] = (corte - df["fecha_registro"]).dt.days.clip(lower=0).astype(int)
    df["afiliado_lealtad"] = df["afiliado_lealtad"].astype(int)

    compras_ult = df["compras_ult_90d"].fillna(0).astype(float)
    compras_prev = df["compras_prev_90d"].fillna(0).astype(float)
    df["tendencia_compras_90d"] = ((compras_ult - compras_prev) / (compras_prev + 1.0)).round(4)

    ventas_promo = df["ventas_con_promo"].fillna(0).astype(float)
    df["pct_uso_promocion"] = np.where(
        df["frecuencia"] > 0,
        ventas_promo / df["frecuencia"].astype(float),
        0.0,
    )
    df["pct_uso_promocion"] = df["pct_uso_promocion"].clip(0.0, 1.0).round(4)
    df["sucursal_habitual_id"] = df["sucursal_habitual_id"].fillna(0).astype(int)
    df["fecha_corte"] = corte.strftime("%Y-%m-%d")

    return (
        df[list(COLUMNAS_SALIDA)]
        .sort_values("cliente_id")
        .reset_index(drop=True)
    )