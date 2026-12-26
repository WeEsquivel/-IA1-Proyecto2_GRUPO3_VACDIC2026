"""Construccion de etiquetas de abandono y datasets temporales sin fuga."""

from collections.abc import Sequence

import pandas as pd

from .datos import normalizar_tablas
from .variables import VARIABLES, calcular_variables, normalizar_fecha_corte


def _validar_horizonte(horizonte_dias: int) -> int:
    if not isinstance(horizonte_dias, int) or isinstance(horizonte_dias, bool) or horizonte_dias < 1:
        raise ValueError("horizonte_dias debe ser un entero mayor o igual a 1.")
    return horizonte_dias


def etiquetar_abandono(
    tablas: dict[str, pd.DataFrame],
    fecha_corte: str | pd.Timestamp,
    horizonte_dias: int = 90,
    permitir_ventana_incompleta: bool = False,
) -> pd.DataFrame:
    """Etiqueta clientes activos <= fecha_corte segun si compran en (fecha_corte, fecha_corte + horizonte_dias].

    abandono = 1 si el cliente no registra ninguna compra en la ventana futura; 0 si regresa.
    """
    corte = normalizar_fecha_corte(fecha_corte)
    horizonte = _validar_horizonte(horizonte_dias)
    fin_ventana = corte + pd.Timedelta(days=horizonte)

    t = normalizar_tablas(tablas)
    venta = t["venta"]
    venta_id = venta.loc[venta["cliente_id"].notna() & venta["fecha"].notna()].copy()

    columnas_vacias = ["cliente_id", "fecha_corte", "fin_ventana", "compras_futuro", "abandono"]
    if venta_id.empty:
        return pd.DataFrame(columns=columnas_vacias)

    venta_id["cliente_id"] = venta_id["cliente_id"].astype("int64")
    venta_id["venta_id"] = venta_id["venta_id"].astype("int64")

    max_fecha = venta_id["fecha"].max()
    if not permitir_ventana_incompleta and fin_ventana > max_fecha:
        raise ValueError(
            f"La ventana futura hasta {fin_ventana.strftime('%Y-%m-%d')} excede la ultima venta "
            f"disponible ({max_fecha.strftime('%Y-%m-%d')})."
        )

    cohorte = (
        venta_id.loc[venta_id["fecha"] <= corte, ["cliente_id"]]
        .drop_duplicates()
        .sort_values("cliente_id")
    )
    if cohorte.empty:
        return pd.DataFrame(columns=columnas_vacias)

    futuras = venta_id.loc[(venta_id["fecha"] > corte) & (venta_id["fecha"] <= fin_ventana)]
    compras_futuro = (
        futuras.groupby("cliente_id", as_index=False)["venta_id"]
        .nunique()
        .rename(columns={"venta_id": "compras_futuro"})
    )

    etiquetas = cohorte.merge(compras_futuro, on="cliente_id", how="left")
    etiquetas["compras_futuro"] = etiquetas["compras_futuro"].fillna(0).astype(int)
    etiquetas["abandono"] = (etiquetas["compras_futuro"] == 0).astype(int)
    etiquetas["fecha_corte"] = corte.strftime("%Y-%m-%d")
    etiquetas["fin_ventana"] = fin_ventana.strftime("%Y-%m-%d")

    return etiquetas[columnas_vacias].reset_index(drop=True)


def construir_dataset(
    tablas: dict[str, pd.DataFrame],
    fecha_corte: str | pd.Timestamp,
    horizonte_dias: int = 90,
    permitir_ventana_incompleta: bool = False,
) -> pd.DataFrame:
    """Une variables (<= fecha_corte) y etiqueta abandono (> fecha_corte) sin columnas del futuro."""
    t = normalizar_tablas(tablas)
    feats = calcular_variables(t, fecha_corte)
    etiquetas = etiquetar_abandono(
        t,
        fecha_corte,
        horizonte_dias=horizonte_dias,
        permitir_ventana_incompleta=permitir_ventana_incompleta,
    )

    columnas = ["cliente_id", "fecha_corte", "fin_ventana", *VARIABLES, "abandono"]
    if feats.empty or etiquetas.empty:
        return pd.DataFrame(columns=columnas)

    dataset = feats.merge(
        etiquetas[["cliente_id", "fin_ventana", "abandono"]],
        on="cliente_id",
        how="inner",
    )
    return dataset[columnas].sort_values("cliente_id").reset_index(drop=True)


def construir_dataset_cortes(
    tablas: dict[str, pd.DataFrame],
    fechas_corte: Sequence[str | pd.Timestamp],
    horizonte_dias: int = 90,
    permitir_ventana_incompleta: bool = False,
) -> pd.DataFrame:
    """Construye un panel apilado de varias fechas de corte para validacion temporal."""
    if not fechas_corte:
        raise ValueError("fechas_corte debe contener al menos una fecha.")

    t = normalizar_tablas(tablas)
    partes = []
    cortes_norm = sorted({normalizar_fecha_corte(f) for f in fechas_corte})
    for corte in cortes_norm:
        ds = construir_dataset(
            t,
            corte,
            horizonte_dias=horizonte_dias,
            permitir_ventana_incompleta=permitir_ventana_incompleta,
        )
        if not ds.empty:
            partes.append(ds)

    columnas = ["cliente_id", "fecha_corte", "fin_ventana", *VARIABLES, "abandono"]
    if not partes:
        return pd.DataFrame(columns=columnas)

    return (
        pd.concat(partes, ignore_index=True)
        .sort_values(["fecha_corte", "cliente_id"])
        .reset_index(drop=True)
    )


def resumen_dataset(df: pd.DataFrame) -> dict[str, object]:
    total = int(len(df))
    positivos = int(df["abandono"].sum()) if total > 0 else 0
    return {
        "filas": total,
        "clientes_unicos": int(df["cliente_id"].nunique()) if total > 0 else 0,
        "cortes": sorted(df["fecha_corte"].unique().tolist()) if total > 0 else [],
        "abandono_positivos": positivos,
        "abandono_tasa": round(positivos / total, 4) if total > 0 else 0.0,
        "nulos_variables": {c: int(df[c].isna().sum()) for c in VARIABLES} if total > 0 else {},
    }


def explorar_cortes(
    tablas: dict[str, pd.DataFrame],
    horizontes: Sequence[int] = (30, 60, 90, 120),
    cantidad_cortes: int = 4,
) -> dict[str, object]:
    """Diagnostica rangos de fechas, intervalos de recompra y balance de clases."""
    t = normalizar_tablas(tablas)
    venta = t["venta"]
    venta_id = venta.loc[venta["cliente_id"].notna() & venta["fecha"].notna()].copy()
    if venta_id.empty:
        return {"ventas_identificadas": 0, "escenarios": []}

    venta_id["cliente_id"] = venta_id["cliente_id"].astype("int64")
    fecha_min = venta_id["fecha"].min()
    fecha_max = venta_id["fecha"].max()
    max_h = max(horizontes)

    # Intervalos entre dias de compra distintos por cliente.
    dias_cli = venta_id[["cliente_id", "fecha"]].drop_duplicates().sort_values(["cliente_id", "fecha"])
    brechas = dias_cli.groupby("cliente_id")["fecha"].diff().dt.days.dropna()
    percentiles = (
        {
            "p25": float(brechas.quantile(0.25)),
            "p50": float(brechas.quantile(0.50)),
            "p75": float(brechas.quantile(0.75)),
            "p90": float(brechas.quantile(0.90)),
        }
        if not brechas.empty
        else {}
    )

    limite_sup = fecha_max - pd.Timedelta(days=max_h)
    escenarios: list[dict[str, object]] = []
    if limite_sup > fecha_min:
        span_dias = (limite_sup - fecha_min).days
        fracciones = [0.4 + 0.6 * i / max(1, cantidad_cortes - 1) for i in range(cantidad_cortes)]
        cortes = sorted({fecha_min + pd.Timedelta(days=int(span_dias * f)) for f in fracciones})
        for h in horizontes:
            for corte in cortes:
                ds = construir_dataset(t, corte, horizonte_dias=h)
                if ds.empty:
                    continue
                pos = int(ds["abandono"].sum())
                escenarios.append(
                    {
                        "fecha_corte": corte.strftime("%Y-%m-%d"),
                        "horizonte_dias": int(h),
                        "clientes": int(len(ds)),
                        "abandono_1": pos,
                        "tasa_abandono": round(pos / len(ds), 4),
                    }
                )

    return {
        "ventas_totales": int(len(venta)),
        "ventas_identificadas": int(len(venta_id)),
        "clientes_con_compras": int(venta_id["cliente_id"].nunique()),
        "fecha_min_ventas": fecha_min.strftime("%Y-%m-%d"),
        "fecha_max_ventas": fecha_max.strftime("%Y-%m-%d"),
        "brechas_recompra_dias": percentiles,
        "escenarios": escenarios,
    }
