"""Resúmenes nacionales mensuales y anuales a partir del panel provincial.

Implementa las reglas de agregación del contrato (sección 4):

- conteos y hectáreas se suman; si faltan provincias, el total se marca
  como parcial en lugar de presentarse como nacional completo;
- lluvia, temperatura, humedad y viento se promedian ponderando por el área
  observable de cada provincia, nunca con un promedio simple de 24 valores;
- los días con detección FIRMS se cuentan como días únicos del país a
  partir de las fechas, sin sumar días provinciales;
- la cobertura nacional se calcula con superficies, no promediando
  porcentajes;
- la lluvia anual suma los 12 acumulados mensuales y los promedios
  climáticos anuales ponderan cada mes por días × área observable; si
  falta algún mes, el valor anual queda vacío.

Este módulo solo transforma tablas; no lee ni escribe archivos.
"""

from __future__ import annotations

import calendar

import numpy as np
import pandas as pd

from src import config

# Variables promediadas por área: variable -> prefijo de sus columnas de calidad.
PROMEDIOS_POR_AREA = {
    "lluvia_mes_mm": "lluvia_",
    "temperatura_media_c": "clima_",
    "humedad_relativa_pct": "clima_",
    "viento_velocidad_ms": "clima_",
}

# Variables que se suman entre provincias: variable -> prefijo de calidad.
SUMAS_CON_COBERTURA = {"area_quemada_ha": "modis_"}

# Fuentes con columnas de calidad: prefijo -> variables principales.
FUENTES_CON_CALIDAD = {
    "modis_": ["area_quemada_ha"],
    "lluvia_": ["lluvia_mes_mm"],
    "clima_": ["temperatura_media_c", "humedad_relativa_pct", "viento_velocidad_ms"],
}

ESTADOS_ACEPTADOS = ("completo", "parcial")


# ------------------------------------------------------------------
# Utilidades
# ------------------------------------------------------------------
def media_ponderada(valores: pd.Series, pesos: pd.Series) -> float:
    """Promedio ponderado ignorando faltantes; NaN si no hay pesos válidos."""
    usar = valores.notna() & pesos.notna() & (pesos > 0)
    if not usar.any():
        return np.nan
    v = valores[usar].astype("float64")
    w = pesos[usar].astype("float64")
    return float((v * w).sum() / w.sum())


def filas_aceptadas(
    panel: pd.DataFrame, prefijo: str, umbral: float | None
) -> pd.Series:
    """Filas provinciales que cumplen la regla de cobertura de una fuente."""
    estado = panel[f"{prefijo}estado_observacion"].astype("string")
    aceptadas = estado.isin(ESTADOS_ACEPTADOS).fillna(False)
    if umbral is not None:
        porcentaje = pd.to_numeric(
            panel[f"{prefijo}porcentaje_area_observable"], errors="coerce"
        )
        aceptadas &= (porcentaje >= umbral).fillna(False)
    return aceptadas.astype(bool)


def estado_nacional(n_aceptadas: int, todas_completas: bool, total: int) -> str:
    if n_aceptadas == 0:
        return "sin_datos"
    if n_aceptadas == total and todas_completas:
        return "completo"
    return "parcial"


def descripcion_regla(umbral: float | None) -> str:
    if umbral is None:
        return "pendiente: todos los meses con dato, ponderados por área observable"
    return f"porcentaje_area_observable >= {umbral:g}"


# ------------------------------------------------------------------
# Resumen mensual
# ------------------------------------------------------------------
def _resumen_de_un_mes(
    grupo: pd.DataFrame, superficie_total: float, umbral: float | None
) -> dict:
    n_prov = len(grupo)
    fila: dict = {}

    # FIRMS: suma de detecciones de las provincias con dato.
    if "firms_detecciones_n" in grupo.columns:
        con_dato = grupo["firms_detecciones_n"].notna()
        fila["firms_detecciones_n"] = (
            grupo.loc[con_dato, "firms_detecciones_n"].sum() if con_dato.any() else np.nan
        )
        fila["firms_provincias_con_dato_n"] = int(con_dato.sum())
        fila["firms_estado"] = estado_nacional(int(con_dato.sum()), True, n_prov)

    # Fuentes con cobertura espacial.
    for prefijo, variables in FUENTES_CON_CALIDAD.items():
        if f"{prefijo}estado_observacion" not in grupo.columns:
            continue
        aceptadas = filas_aceptadas(grupo, prefijo, umbral)
        sub = grupo[aceptadas]
        area = pd.to_numeric(sub[f"{prefijo}area_observable_km2"], errors="coerce")

        for variable in variables:
            if variable in SUMAS_CON_COBERTURA:
                valores = sub[variable]
                fila[variable] = valores.sum() if valores.notna().any() else np.nan
            else:
                fila[variable] = media_ponderada(sub[variable], area)

        todas_completas = sub[f"{prefijo}estado_observacion"].eq("completo").all()
        area_total = area.sum() if area.notna().any() else np.nan
        fila[f"{prefijo}provincias_con_dato_n"] = int(aceptadas.sum())
        fila[f"{prefijo}area_observable_km2"] = area_total
        fila[f"{prefijo}porcentaje_area_observable"] = (
            100 * area_total / superficie_total if pd.notna(area_total) else np.nan
        )
        fila[f"{prefijo}estado"] = estado_nacional(
            int(aceptadas.sum()), bool(todas_completas), n_prov
        )

    return fila


def resumen_mensual(
    panel: pd.DataFrame,
    catalogo: pd.DataFrame,
    fechas_firms: pd.DataFrame | None = None,
    sin_asignacion_firms: pd.DataFrame | None = None,
    umbral: float | None = config.COBERTURA_MINIMA_PCT,
) -> pd.DataFrame:
    """Una fila por año y mes con las variables nacionales y su cobertura."""
    superficie_total = float(catalogo["superficie_km2"].sum())

    filas = []
    for (anio, mes), grupo in panel.groupby(["anio", "mes"], sort=True):
        fila = {"anio": int(anio), "mes": int(mes)}
        fila.update(_resumen_de_un_mes(grupo, superficie_total, umbral))
        filas.append(fila)
    resumen = pd.DataFrame(filas)

    # Días únicos con detección en el país.
    if "firms_detecciones_n" in resumen.columns:
        resumen["firms_dias_con_deteccion_n"] = dias_unicos_mensuales(
            resumen, fechas_firms
        )

    # Detecciones fuera de los límites provinciales (se informan aparte).
    if sin_asignacion_firms is not None:
        resumen = resumen.merge(
            sin_asignacion_firms[["anio", "mes", "firms_detecciones_n"]].rename(
                columns={"firms_detecciones_n": "firms_sin_asignacion_n"}
            ),
            on=["anio", "mes"],
            how="left",
            validate="one_to_one",
        )

    resumen["dias_mes"] = [
        calendar.monthrange(a, m)[1] for a, m in zip(resumen["anio"], resumen["mes"])
    ]
    resumen["regla_cobertura"] = descripcion_regla(umbral)
    return resumen


def dias_unicos_mensuales(
    resumen: pd.DataFrame, fechas_firms: pd.DataFrame | None
) -> pd.Series:
    """Días distintos del mes con al menos una detección en alguna provincia.

    Sin la tabla de fechas no se puede calcular: queda vacío. Un mes sin
    fechas pero con detecciones nacionales conocidas (0) vale 0.
    """
    if fechas_firms is None:
        return pd.Series(np.nan, index=resumen.index)

    fechas = pd.to_datetime(fechas_firms["fecha_utc"]).dt.normalize()
    conteo = (
        pd.DataFrame({"anio": fechas.dt.year, "mes": fechas.dt.month, "fecha": fechas})
        .groupby(["anio", "mes"])["fecha"]
        .nunique()
    )
    dias = pd.Series(
        [conteo.get((a, m), 0) for a, m in zip(resumen["anio"], resumen["mes"])],
        index=resumen.index,
        dtype="float64",
    )
    return dias.where(resumen["firms_detecciones_n"].notna())


# ------------------------------------------------------------------
# Resumen anual
# ------------------------------------------------------------------
def _estado_anual(estados: pd.Series) -> str:
    if estados.eq("sin_datos").all():
        return "sin_datos"
    if estados.eq("completo").all() and len(estados) == 12:
        return "completo"
    return "parcial"


def resumen_anual(
    mensual: pd.DataFrame,
    panel_anual: pd.DataFrame | None = None,
    catalogo: pd.DataFrame | None = None,
    fechas_firms: pd.DataFrame | None = None,
    umbral: float | None = config.COBERTURA_MINIMA_PCT,
) -> pd.DataFrame:
    """Una fila por año. Un valor anual exige los 12 meses con dato."""
    filas = []
    for anio, meses in mensual.groupby("anio", sort=True):
        fila: dict = {"anio": int(anio)}
        completos_12 = len(meses) == 12

        if "firms_detecciones_n" in meses.columns:
            ok = completos_12 and meses["firms_detecciones_n"].notna().all()
            fila["firms_detecciones_n"] = meses["firms_detecciones_n"].sum() if ok else np.nan
            fila["firms_meses_con_dato_n"] = int(meses["firms_detecciones_n"].notna().sum())
            fila["firms_estado"] = _estado_anual(meses["firms_estado"])
            fila["firms_dias_con_deteccion_n"] = np.nan
            if fechas_firms is not None and ok:
                fechas = pd.to_datetime(fechas_firms["fecha_utc"]).dt.normalize()
                fila["firms_dias_con_deteccion_n"] = float(
                    fechas[fechas.dt.year.eq(anio)].nunique()
                )

        if "area_quemada_ha" in meses.columns:
            ok = completos_12 and meses["area_quemada_ha"].notna().all()
            # Métrica distinta del área única: puede contar dos veces un lugar.
            fila["area_quemada_suma_mensual_ha"] = (
                meses["area_quemada_ha"].sum() if ok else np.nan
            )
            fila["modis_meses_con_dato_n"] = int(meses["area_quemada_ha"].notna().sum())
            fila["modis_estado"] = _estado_anual(meses["modis_estado"])

        if "lluvia_mes_mm" in meses.columns:
            ok = completos_12 and meses["lluvia_mes_mm"].notna().all()
            fila["lluvia_anual_mm"] = meses["lluvia_mes_mm"].sum() if ok else np.nan
            fila["lluvia_meses_con_dato_n"] = int(meses["lluvia_mes_mm"].notna().sum())
            fila["lluvia_estado"] = _estado_anual(meses["lluvia_estado"])

        # Cada mes pesa según su duración y su superficie observada
        # (área × días): febrero pesa menos que enero y un mes con menos
        # cobertura pesa menos. Equivale a promediar todas las horas-área.
        if "clima_area_observable_km2" in meses.columns:
            pesos_clima = meses["dias_mes"] * meses["clima_area_observable_km2"]
        else:
            pesos_clima = meses["dias_mes"]
        for variable in ("temperatura_media_c", "humedad_relativa_pct", "viento_velocidad_ms"):
            if variable not in meses.columns:
                continue
            ok = completos_12 and meses[variable].notna().all()
            fila[variable] = media_ponderada(meses[variable], pesos_clima) if ok else np.nan
        if "clima_estado" in meses.columns:
            fila["clima_meses_con_dato_n"] = int(
                meses["temperatura_media_c"].notna().sum()
            )
            fila["clima_estado"] = _estado_anual(meses["clima_estado"])

        filas.append(fila)

    anual = pd.DataFrame(filas)

    if panel_anual is not None and "area_quemada_unica_ha" in panel_anual.columns:
        anual = anual.merge(
            resumen_area_unica(panel_anual, catalogo, umbral),
            on="anio",
            how="left",
            validate="one_to_one",
        )

    anual["regla_cobertura"] = descripcion_regla(umbral)
    return anual


def resumen_area_unica(
    panel_anual: pd.DataFrame,
    catalogo: pd.DataFrame,
    umbral: float | None,
) -> pd.DataFrame:
    """Suma del área única anual de las provincias (no se solapan)."""
    superficie_total = float(catalogo["superficie_km2"].sum())
    prefijo = "modis_anual_"
    filas = []
    for anio, grupo in panel_anual.groupby("anio", sort=True):
        aceptadas = filas_aceptadas(grupo, prefijo, umbral)
        sub = grupo[aceptadas]
        area = pd.to_numeric(sub[f"{prefijo}area_observable_km2"], errors="coerce")
        valores = sub["area_quemada_unica_ha"]
        filas.append(
            {
                "anio": int(anio),
                "area_quemada_unica_ha": valores.sum() if valores.notna().any() else np.nan,
                "modis_anual_provincias_con_dato_n": int(aceptadas.sum()),
                "modis_anual_porcentaje_area_observable": (
                    100 * area.sum() / superficie_total if area.notna().any() else np.nan
                ),
                "modis_anual_estado": estado_nacional(
                    int(aceptadas.sum()),
                    bool(sub[f"{prefijo}estado_observacion"].eq("completo").all()),
                    len(grupo),
                ),
            }
        )
    return pd.DataFrame(filas)
