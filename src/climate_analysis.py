"""Análisis por territorio: Ecuador, una provincia o todas las provincias.

El mismo flujo sirve para cualquier selección; Loja es solo el ejemplo inicial.
Lee los productos de integración (``python -m src.pipeline_clima --generar``)
y produce tablas y gráficos con el territorio y el período en el nombre.

Uso desde la raíz del repositorio::

    python -m src.climate_analysis --territorio Loja
    python -m src.climate_analysis --territorio Ecuador --desde 2018 --hasta 2025
    python -m src.climate_analysis --territorio todas

Desde un notebook::

    from src import climate_analysis as ca
    datos = ca.cargar_datos()
    sel = ca.seleccionar("Loja", 2016, 2025)
    ca.recorrido_territorial(datos, sel)

Reglas:

- un período sin datos produce un mensaje claro (``SinDatosError``), nunca
  una curva de ceros;
- los faltantes se ven como huecos o «sin dato»;
- detecciones y hectáreas van en gráficos separados y nunca se suman;
- un solo eje vertical por gráfico.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FuncFormatter
from matplotlib.patches import Patch

from src import config
from src import pipeline_clima as pc
from src import resumen_nacional as rn
from src import territorio

# ------------------------------------------------------------------
# Estilo
# ------------------------------------------------------------------
AZUL = config.AZUL_PRINCIPAL  # serie principal
AZUL_CLARO = "#8499DF"  # cobertura parcial
AZUL_TENUE = "#C9D1F0"  # resto de provincias cuando se resalta una
GRIS_CONTEXTO = "#C4C8D0"  # años de contexto
GRIS_SIN_DATO = "#ECEDF0"
TEXTO = "#191919"
TEXTO_SECUNDARIO = "#666666"
REJILLA = "#E3E8F4"

MAPA_AZUL = LinearSegmentedColormap.from_list(
    "azul_proyecto", ["#EEF1FB", "#B8C5EF", "#526DCC", AZUL, "#050F5C"]
)

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

ESTILO = {
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.edgecolor": REJILLA,
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "axes.grid.axis": "y",
    "grid.color": REJILLA,
    "grid.linewidth": 0.8,
    "grid.linestyle": "-",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.titlesize": 11,
    "axes.titleweight": "bold",
    "axes.titlecolor": TEXTO,
    "axes.titlelocation": "left",
    "axes.labelcolor": TEXTO_SECUNDARIO,
    "axes.labelsize": 9,
    "xtick.color": TEXTO_SECUNDARIO,
    "ytick.color": TEXTO_SECUNDARIO,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "text.color": TEXTO,
    "legend.frameon": False,
    "legend.fontsize": 8.5,
    "font.size": 9,
    "axes.axisbelow": True,
}


def formato_es(valor: float, decimales: int = 0) -> str:
    """Número con punto de miles y coma decimal (2.500,5)."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


MILES = FuncFormatter(lambda x, _: formato_es(x, 0 if float(x).is_integer() else 1))

# Variables mensuales que pueden graficarse: columna -> (título, unidad).
VARIABLES = {
    "firms_detecciones_n": ("Detecciones FIRMS", "detecciones"),
    "area_quemada_ha": ("Superficie quemada", "ha"),
    "lluvia_mes_mm": ("Lluvia mensual", "mm"),
    "temperatura_media_c": ("Temperatura media", "°C"),
    "humedad_relativa_pct": ("Humedad relativa", "%"),
    "viento_velocidad_ms": ("Velocidad del viento", "m/s"),
}

# Variables explicativas para las asociaciones con la superficie quemada.
EXPLICATIVAS = {
    "lluvia_mes_mm": ("Lluvia del mes", "mm", "lluvia_"),
    "lluvia_mes_previo_mm": ("Lluvia del mes anterior", "mm", "lluvia_"),
    "lluvia_2meses_previos_mm": ("Lluvia de los 2 meses anteriores", "mm", "lluvia_"),
    "temperatura_media_c": ("Temperatura media", "°C", "clima_"),
    "humedad_relativa_pct": ("Humedad relativa", "%", "clima_"),
    "viento_velocidad_ms": ("Velocidad del viento", "m/s", "clima_"),
}

# Indicadores provinciales anuales para mapas y rankings.
INDICADORES = {
    "area_quemada_ha": ("Superficie quemada", "ha"),
    "porcentaje_superficie_quemada": ("Superficie quemada / superficie provincial", "%"),
    "firms_detecciones_n": ("Detecciones FIRMS", "detecciones"),
    "firms_detecciones_por_1000_km2": ("Detecciones FIRMS por 1.000 km²", "detecciones / 1.000 km²"),
}


class SinDatosError(Exception):
    """La selección no tiene datos para lo que se pidió."""


# ------------------------------------------------------------------
# Datos
# ------------------------------------------------------------------
@dataclass
class Datos:
    panel: pd.DataFrame
    catalogo: pd.DataFrame
    limites: gpd.GeoDataFrame
    panel_anual: pd.DataFrame | None = None
    fechas_firms: pd.DataFrame | None = None
    contraste_oficial: pd.DataFrame | None = None


def cargar_datos(raiz: Path = config.RAIZ) -> Datos:
    """Lee el panel generado por integración y las referencias territoriales."""
    procesados = raiz / "data" / "processed"
    ruta_panel = procesados / "panel_clima_incendios.csv"
    if not ruta_panel.exists():
        raise FileNotFoundError(
            f"No existe {ruta_panel}. Ejecuta primero:\n"
            "    python -m src.pipeline_clima --generar"
        )

    leer = lambda ruta: pd.read_csv(ruta, dtype={"provincia_id": "string"})  # noqa: E731
    panel = leer(ruta_panel)
    catalogo = territorio.leer_catalogo()

    ruta_anual = procesados / "panel_anual_area_unica.csv"
    panel_anual = leer(ruta_anual) if ruta_anual.exists() else None

    fechas = None
    ruta_fechas = raiz / pc.RUTA_FECHAS_FIRMS
    if ruta_fechas.exists():
        fechas, errores = pc.validar_fechas_firms(leer(ruta_fechas), catalogo, panel)
        if errores:
            print("Aviso: se ignoran las fechas FIRMS por errores:", *errores, sep="\n  ")

    ruta_contraste = procesados / "sngr_contraste.csv"
    contraste = leer(ruta_contraste) if ruta_contraste.exists() else None

    return Datos(
        panel=panel,
        catalogo=catalogo,
        limites=territorio.leer_limites(),
        panel_anual=panel_anual,
        fechas_firms=fechas,
        contraste_oficial=contraste,
    )


# ------------------------------------------------------------------
# Selección de territorio y período
# ------------------------------------------------------------------
NOMBRES_NACIONAL = {"ECUADOR", "NACIONAL", "PAIS", "PAIS COMPLETO"}
NOMBRES_TODAS = {"TODAS", "TODAS LAS PROVINCIAS", "PROVINCIAS"}


@dataclass(frozen=True)
class Seleccion:
    tipo: str  # "nacional", "provincia" o "todas"
    nombre: str
    provincia_id: str | None
    anio_inicio: int
    anio_fin: int
    anio_detalle: int | None = None

    @property
    def slug(self) -> str:
        return territorio.normalizar_nombre(self.nombre).title().replace(" ", "_")

    @property
    def periodo(self) -> str:
        return f"{self.anio_inicio}–{self.anio_fin}"

    @property
    def sufijo(self) -> str:
        return f"{self.slug}_{self.anio_inicio}-{self.anio_fin}"

    def carpeta(self, raiz: Path = config.RAIZ) -> Path:
        if self.tipo == "nacional":
            return raiz / "graphs" / "nacional"
        if self.tipo == "todas":
            return raiz / "graphs" / "provincias" / "comparacion"
        return raiz / "graphs" / "provincias" / self.slug


def seleccionar(
    territorio_texto: str = "Loja",
    anio_inicio: int = config.ANIO_INICIO,
    anio_fin: int = config.ANIO_FIN,
    anio_detalle: int | None = None,
    catalogo: pd.DataFrame | None = None,
) -> Seleccion:
    """Interpreta «Ecuador», «todas», un nombre de provincia o su código."""
    if not (config.ANIO_INICIO <= anio_inicio <= anio_fin <= config.ANIO_FIN):
        raise ValueError(
            f"Período inválido {anio_inicio}–{anio_fin}: debe estar dentro de "
            f"{config.ANIO_INICIO}–{config.ANIO_FIN} y en orden."
        )
    if anio_detalle is not None and not anio_inicio <= anio_detalle <= anio_fin:
        raise ValueError(f"El año de detalle {anio_detalle} está fuera del período.")

    if catalogo is None:
        catalogo = territorio.leer_catalogo()

    texto = territorio.normalizar_nombre(territorio_texto)
    if texto in NOMBRES_NACIONAL:
        return Seleccion("nacional", "Ecuador", None, anio_inicio, anio_fin, anio_detalle)
    if texto in NOMBRES_TODAS:
        return Seleccion(
            "todas", "Todas las provincias", None, anio_inicio, anio_fin, anio_detalle
        )

    if re.fullmatch(r"\d{1,2}", texto):
        provincia_id = texto.zfill(2)
        if provincia_id not in set(catalogo["provincia_id"]):
            raise ValueError(f"No existe la provincia con código {provincia_id}.")
    else:
        try:
            provincia_id = territorio.asignar_provincia_id(pd.Series([territorio_texto])).item()
        except ValueError:
            raise ValueError(
                f"No reconozco el territorio «{territorio_texto}». Usa «Ecuador», "
                "«todas», el nombre de una provincia o su código (por ejemplo 11)."
            ) from None

    nombre = catalogo.loc[catalogo["provincia_id"].eq(provincia_id), "provincia"].item()
    return Seleccion("provincia", nombre, provincia_id, anio_inicio, anio_fin, anio_detalle)


# ------------------------------------------------------------------
# Series del territorio (mismas reglas que el resumen nacional)
# ------------------------------------------------------------------
def _filtrar(datos: Datos, sel: Seleccion, provincia_id: str | None = None):
    pid = provincia_id or sel.provincia_id
    panel = datos.panel[datos.panel["anio"].between(sel.anio_inicio, sel.anio_fin)]
    anual = datos.panel_anual
    if anual is not None:
        anual = anual[anual["anio"].between(sel.anio_inicio, sel.anio_fin)]
    catalogo, fechas = datos.catalogo, datos.fechas_firms

    if pid is not None:
        panel = panel[panel["provincia_id"].eq(pid)]
        catalogo = catalogo[catalogo["provincia_id"].eq(pid)]
        if anual is not None:
            anual = anual[anual["provincia_id"].eq(pid)]
        if fechas is not None:
            fechas = fechas[fechas["provincia_id"].eq(pid)]
    return panel, anual, catalogo, fechas


def series_territorio(
    datos: Datos,
    sel: Seleccion,
    provincia_id: str | None = None,
    umbral: float | None = config.COBERTURA_MINIMA_PCT,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Series mensual y anual del territorio seleccionado.

    Para una provincia se aplican las mismas funciones del resumen nacional
    sobre esa sola provincia, así las reglas son idénticas en ambas escalas.
    """
    panel, anual, catalogo, fechas = _filtrar(datos, sel, provincia_id)
    mensual = rn.resumen_mensual(panel, catalogo, fechas, None, umbral)
    resumen_anual = rn.resumen_anual(mensual, anual, catalogo, fechas, umbral)
    return mensual, resumen_anual


def exigir_datos(tabla: pd.DataFrame, columnas: list[str], sel: Seleccion, que: str) -> list[str]:
    """Columnas con al menos un dato; error claro si no hay ninguna."""
    con_datos = [c for c in columnas if c in tabla.columns and tabla[c].notna().any()]
    if not con_datos:
        raise SinDatosError(
            f"No hay datos de {que} para {sel.nombre} en {sel.periodo}. "
            "Revisa reports/integracion/calidad_panel.md para ver qué entregas faltan."
        )
    return con_datos


def columna_superficie_anual(anual: pd.DataFrame) -> tuple[str, str]:
    """Usa el área única anual si existe; si no, la suma de áreas mensuales."""
    if "area_quemada_unica_ha" in anual.columns and anual["area_quemada_unica_ha"].notna().any():
        return "area_quemada_unica_ha", "Superficie quemada única anual"
    return "area_quemada_suma_mensual_ha", "Suma de superficies quemadas mensuales"


def anio_maximo(anual: pd.DataFrame, columna: str) -> list[int]:
    """Año(s) con el valor máximo; devuelve todos si hay empate."""
    valores = anual.set_index("anio")[columna].dropna()
    if valores.empty:
        return []
    return [int(a) for a in valores.index[valores.eq(valores.max())]]


def anual_por_provincia(
    datos: Datos, sel: Seleccion, umbral: float | None = config.COBERTURA_MINIMA_PCT
) -> pd.DataFrame:
    """Resumen anual de cada provincia con los indicadores de mapas y rankings."""
    tablas = []
    for _, prov in datos.catalogo.iterrows():
        _, anual = series_territorio(datos, sel, prov["provincia_id"], umbral)
        anual.insert(0, "provincia_id", prov["provincia_id"])
        anual.insert(1, "provincia", prov["provincia"])
        anual["superficie_km2"] = prov["superficie_km2"]
        tablas.append(anual)
    tabla = pd.concat(tablas, ignore_index=True)

    columna_area, _ = columna_superficie_anual(tabla)
    tabla["area_quemada_ha"] = tabla.get(columna_area, np.nan)
    tabla["metrica_superficie"] = columna_area
    # 1 km² = 100 ha  ->  % = 100 × ha / (km² × 100) = ha / km²
    tabla["porcentaje_superficie_quemada"] = tabla["area_quemada_ha"] / tabla["superficie_km2"]
    detecciones = tabla.get("firms_detecciones_n", pd.Series(np.nan, index=tabla.index))
    tabla["firms_detecciones_por_1000_km2"] = 1000 * detecciones / tabla["superficie_km2"]
    return tabla


# ------------------------------------------------------------------
# Gráficos
# ------------------------------------------------------------------
@dataclass
class Grafico:
    nombre: str
    figura: plt.Figure
    tabla: pd.DataFrame

    def guardar(self, carpeta: Path) -> Path:
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / f"{self.nombre}.png"
        self.figura.savefig(ruta, dpi=150, bbox_inches="tight")
        self.tabla.to_csv(carpeta / f"{self.nombre}.csv", index=False, encoding="utf-8")
        plt.close(self.figura)
        return ruta


def _nota(fig: plt.Figure, texto: str) -> None:
    fig.text(0.01, -0.01, texto, ha="left", va="top", fontsize=7.5,
             color=TEXTO_SECUNDARIO, wrap=True)


def _marcar_sin_dato(ax, posiciones) -> None:
    for x in posiciones:
        ax.text(x, 0, "s/d", ha="center", va="bottom", fontsize=7, color=TEXTO_SECUNDARIO)


def grafico_evolucion_anual(datos: Datos, sel: Seleccion) -> Grafico:
    """Superficie quemada y detecciones por año, en paneles separados."""
    _, anual = series_territorio(datos, sel)
    col_area, titulo_area = columna_superficie_anual(anual)
    estado_area = "modis_anual_estado" if col_area == "area_quemada_unica_ha" else "modis_estado"
    candidatos = [
        (col_area, titulo_area, "ha", estado_area),
        ("firms_detecciones_n", "Detecciones FIRMS", "detecciones", "firms_estado"),
    ]
    con_datos = exigir_datos(anual, [c[0] for c in candidatos], sel,
                             "superficie quemada ni detecciones")
    paneles = [c for c in candidatos if c[0] in con_datos]

    with plt.rc_context(ESTILO):
        fig, ejes = plt.subplots(len(paneles), 1, figsize=(9, 3.2 * len(paneles)), sharex=True, squeeze=False)
        for ax, (columna, titulo, unidad, col_estado) in zip(ejes[:, 0], paneles):
            valores = anual[columna]
            estados = anual.get(col_estado, pd.Series("completo", index=anual.index))
            colores = [AZUL if e == "completo" else AZUL_CLARO for e in estados]
            ax.bar(anual["anio"], valores.fillna(0), color=colores, width=0.7)
            _marcar_sin_dato(ax, anual.loc[valores.isna(), "anio"])
            ax.set_title(f"{titulo} ({unidad})")
            ax.set_xticks(anual["anio"])
            ax.yaxis.set_major_formatter(MILES)
            if (estados != "completo").any() and valores.notna().any():
                ax.legend(handles=[Patch(color=AZUL, label="Cobertura completa"),
                                   Patch(color=AZUL_CLARO, label="Cobertura parcial")],
                          loc="upper left")
        fig.suptitle(f"{sel.nombre}: evolución anual {sel.periodo}", x=0.01, ha="left",
                     fontsize=13, fontweight="bold")
        fig.tight_layout()
        _nota(fig, "Detecciones satelitales y hectáreas son métricas distintas y no se suman. "
                   "«s/d»: sin dato (no equivale a cero). Un año con cobertura parcial tiene "
                   "meses o provincias sin observación válida.")

    tabla = anual[["anio"] + [p[0] for p in paneles] + [p[3] for p in paneles if p[3] in anual.columns]]
    return Grafico(f"evolucion_anual_{sel.sufijo}", fig, tabla)


def grafico_serie_mensual(datos: Datos, sel: Seleccion) -> Grafico:
    """Series mensuales alineadas en el tiempo (un panel por variable)."""
    mensual, _ = series_territorio(datos, sel)
    columnas = exigir_datos(mensual, list(VARIABLES), sel, "ninguna variable mensual")
    fechas = pd.to_datetime(dict(year=mensual["anio"], month=mensual["mes"], day=1))

    with plt.rc_context(ESTILO):
        fig, ejes = plt.subplots(len(columnas), 1, figsize=(10, 1.9 * len(columnas) + 0.8),
                                 sharex=True, squeeze=False)
        for ax, columna in zip(ejes[:, 0], columnas):
            titulo, unidad = VARIABLES[columna]
            ax.plot(fechas, mensual[columna], color=AZUL, linewidth=1.6)
            ax.set_title(f"{titulo} ({unidad})", fontsize=9.5)
            ax.yaxis.set_major_formatter(MILES)
            if columna in ("firms_detecciones_n", "area_quemada_ha", "lluvia_mes_mm"):
                ax.set_ylim(bottom=0)
        fig.suptitle(f"{sel.nombre}: series mensuales {sel.periodo}", x=0.01, ha="left",
                     fontsize=13, fontweight="bold")
        fig.tight_layout(rect=(0, 0, 1, 0.98))
        _nota(fig, "Cada panel tiene su propia escala. Los huecos son meses sin dato. "
                   "La coincidencia temporal entre paneles no demuestra causalidad.")

    return Grafico(f"series_mensuales_{sel.sufijo}", fig, mensual[["anio", "mes"] + columnas])


def grafico_estacionalidad(datos: Datos, sel: Seleccion, columna: str = "area_quemada_ha") -> Grafico:
    """Ciclo mensual de cada año; resalta el año de detalle."""
    mensual, anual = series_territorio(datos, sel)
    exigir_datos(mensual, [columna], sel, VARIABLES[columna][0].lower())
    titulo, unidad = VARIABLES[columna]

    detalle = sel.anio_detalle
    if detalle is None:
        totales = mensual.groupby("anio")[columna].sum(min_count=1)
        detalle = int(totales.idxmax()) if totales.notna().any() else None

    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(9, 4.2))
        for anio, grupo in mensual.groupby("anio"):
            es_detalle = anio == detalle
            ax.plot(grupo["mes"], grupo[columna],
                    color=AZUL if es_detalle else GRIS_CONTEXTO,
                    linewidth=2.2 if es_detalle else 1,
                    zorder=3 if es_detalle else 2,
                    label=str(anio) if es_detalle else None)
        ax.plot([], [], color=GRIS_CONTEXTO, linewidth=1, label="Otros años")
        ax.set_xticks(range(1, 13), MESES)
        ax.set_ylim(bottom=0)
        ax.set_ylabel(unidad)
        ax.yaxis.set_major_formatter(MILES)
        ax.legend(loc="upper left")
        ax.set_title(f"{sel.nombre}: {titulo.lower()} por mes de cada año, {sel.periodo}",
                     fontsize=12)
        fig.tight_layout()
        _nota(fig, "Describe los años observados; no demuestra una estacionalidad recurrente. "
                   "Fechas en UTC.")

    tabla = mensual.pivot(index="mes", columns="anio", values=columna).reset_index()
    tabla.columns = [str(c) for c in tabla.columns]
    return Grafico(f"estacionalidad_{columna}_{sel.sufijo}", fig, tabla)


def grafico_detalle_anio(datos: Datos, sel: Seleccion) -> Grafico:
    """Detalle mensual del año con más superficie quemada (o detecciones)."""
    mensual, anual = series_territorio(datos, sel)
    col_area, titulo_area = columna_superficie_anual(anual)
    if anual.get(col_area, pd.Series(dtype=float)).notna().any():
        col_anual, col_mes, titulo, unidad = col_area, "area_quemada_ha", titulo_area, "ha"
    else:
        exigir_datos(anual, ["firms_detecciones_n"], sel, "superficie quemada ni detecciones")
        col_anual, col_mes, titulo, unidad = (
            "firms_detecciones_n", "firms_detecciones_n", "Detecciones FIRMS", "detecciones"
        )

    maximos = [sel.anio_detalle] if sel.anio_detalle else anio_maximo(anual, col_anual)
    anio = maximos[0]
    del_anio = mensual[mensual["anio"].eq(anio)]

    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(9, 3.8))
        ax.bar(del_anio["mes"], del_anio[col_mes].fillna(0), color=AZUL, width=0.7)
        _marcar_sin_dato(ax, del_anio.loc[del_anio[col_mes].isna(), "mes"])
        pico = del_anio[col_mes].idxmax() if del_anio[col_mes].notna().any() else None
        if pico is not None:
            fila = del_anio.loc[pico]
            ax.annotate(f"{formato_es(fila[col_mes])} {unidad}",
                        (fila["mes"], fila[col_mes]), ha="center", va="bottom",
                        xytext=(0, 3), textcoords="offset points", fontsize=8.5)
        ax.set_xticks(range(1, 13), MESES)
        ax.set_ylabel(unidad)
        ax.yaxis.set_major_formatter(MILES)
        motivo = "año elegido" if sel.anio_detalle else "año máximo"
        ax.set_title(f"{sel.nombre}, {anio} ({motivo}): {titulo.lower()} por mes", fontsize=12)
        fig.tight_layout()
        nota = f"Año máximo según «{titulo}»."
        if len(maximos) > 1:
            nota += f" Empate entre {', '.join(map(str, maximos))}; se muestra el primero."
        _nota(fig, nota + " «s/d»: sin dato.")

    return Grafico(f"detalle_{anio}_{sel.sufijo}", fig, del_anio[["anio", "mes", col_mes]])


def _dibujar_provincias(ax, mapa, columna, vmin, vmax, resaltar):
    sin_dato = mapa[columna].isna()
    if sin_dato.any():
        mapa[sin_dato].plot(ax=ax, color=GRIS_SIN_DATO, edgecolor="white", linewidth=0.6)
    if (~sin_dato).any():
        mapa[~sin_dato].plot(ax=ax, column=columna, cmap=MAPA_AZUL, vmin=vmin, vmax=vmax,
                             edgecolor="white", linewidth=0.6)
    if resaltar is not None and mapa["provincia_id"].eq(resaltar).any():
        mapa[mapa["provincia_id"].eq(resaltar)].boundary.plot(ax=ax, color=TEXTO, linewidth=1.6)
    ax.set_axis_off()


def grafico_mapa(datos: Datos, sel: Seleccion, anio: int, indicador: str = "area_quemada_ha",
                 por_provincia: pd.DataFrame | None = None) -> Grafico:
    """Mapa provincial de un indicador en un año, con recuadro de Galápagos.

    La escala va de 0 al máximo del indicador en todo el período, para que
    los mapas de distintos años sean comparables.
    """
    if indicador not in INDICADORES:
        raise ValueError(f"Indicador desconocido: {indicador}. Opciones: {list(INDICADORES)}")
    if por_provincia is None:
        por_provincia = anual_por_provincia(datos, sel)
    titulo, unidad = INDICADORES[indicador]
    exigir_datos(por_provincia, [indicador], sel, titulo.lower())

    del_anio = por_provincia[por_provincia["anio"].eq(anio)]
    vmax = float(por_provincia[indicador].max())
    mapa = datos.limites[["provincia_id", "geometry"]].merge(
        del_anio[["provincia_id", "provincia", indicador]], on="provincia_id", how="left"
    )
    galapagos = mapa["provincia_id"].eq("20")

    with plt.rc_context(ESTILO):
        fig, ax = plt.subplots(figsize=(8, 6.2), layout="constrained")
        _dibujar_provincias(ax, mapa[~galapagos].copy(), indicador, 0, vmax, sel.provincia_id)
        # Galápagos en un recuadro sobre el océano, al noroeste del continente.
        minx, miny, maxx, maxy = mapa[~galapagos].total_bounds
        ax.set_xlim(minx - 0.45 * (maxx - minx), maxx + 0.02 * (maxx - minx))
        ax.set_ylim(miny - 0.02 * (maxy - miny), maxy + 0.02 * (maxy - miny))
        recuadro = ax.inset_axes([0.0, 0.66, 0.3, 0.3])
        _dibujar_provincias(recuadro, mapa[galapagos].copy(), indicador, 0, vmax, sel.provincia_id)
        recuadro.set_axis_on()
        recuadro.set_xticks([])
        recuadro.set_yticks([])
        recuadro.set_xlabel("")
        recuadro.set_ylabel("")
        recuadro.grid(False)
        for borde in recuadro.spines.values():
            borde.set_visible(True)
            borde.set_color(REJILLA)
        recuadro.set_title("Galápagos (escala distinta)", fontsize=7.5, fontweight="normal",
                           color=TEXTO_SECUNDARIO)

        barra = fig.colorbar(plt.cm.ScalarMappable(cmap=MAPA_AZUL, norm=plt.Normalize(0, vmax)),
                             ax=ax, shrink=0.55, pad=0.02)
        barra.set_label(unidad, color=TEXTO_SECUNDARIO)
        barra.ax.yaxis.set_major_formatter(MILES)
        barra.outline.set_visible(False)
        if mapa[indicador].isna().any():
            ax.legend(handles=[Patch(color=GRIS_SIN_DATO, label="Sin dato")], loc="lower left")
        ax.set_title(f"{titulo} por provincia, {anio}", fontsize=12)
        metrica = del_anio["metrica_superficie"].iloc[0] if indicador.startswith(("area", "porcentaje")) and len(del_anio) else ""
        _nota(fig, f"Escala de 0 al máximo de {sel.periodo}, igual en todos los años. "
                   + ("Superficie calculada con «suma de áreas mensuales»; puede contar dos veces un lugar. "
                      if metrica == "area_quemada_suma_mensual_ha" else "")
                   + "Límites geoBoundaries 2011 (referencia, no oficial).")

    tabla = del_anio[["provincia_id", "provincia", indicador]]
    return Grafico(f"mapa_{indicador}_{anio}_{sel.sufijo}", fig, tabla)


def grafico_ranking(datos: Datos, sel: Seleccion, indicador: str = "area_quemada_ha",
                    por_provincia: pd.DataFrame | None = None) -> Grafico:
    """Provincias ordenadas por el indicador del período; resalta la seleccionada.

    Totales (ha, detecciones) se suman en el período; las métricas relativas
    se recalculan sobre esos totales. Provincias con años sin dato se marcan.
    """
    if por_provincia is None:
        por_provincia = anual_por_provincia(datos, sel)
    titulo, unidad = INDICADORES[indicador]
    base = "firms_detecciones_n" if indicador.startswith("firms") else "area_quemada_ha"
    exigir_datos(por_provincia, [base], sel, titulo.lower())

    agrupado = por_provincia.groupby(["provincia_id", "provincia", "superficie_km2"], as_index=False).agg(
        total=(base, lambda s: s.sum(min_count=1)),
        anios_con_dato=(base, "count"),
    )
    n_anios = sel.anio_fin - sel.anio_inicio + 1
    if indicador == "porcentaje_superficie_quemada":
        agrupado["valor"] = agrupado["total"] / agrupado["superficie_km2"] / n_anios
        unidad = "% promedio anual"
    elif indicador == "firms_detecciones_por_1000_km2":
        agrupado["valor"] = 1000 * agrupado["total"] / agrupado["superficie_km2"]
        unidad = "detecciones / 1.000 km² en el período"
    else:
        agrupado["valor"] = agrupado["total"]
        unidad = f"{unidad} en el período"
    agrupado["incompleto"] = agrupado["anios_con_dato"] < n_anios
    agrupado = agrupado.sort_values("valor", ascending=True, na_position="first")

    with plt.rc_context({**ESTILO, "axes.grid.axis": "x"}):
        fig, ax = plt.subplots(figsize=(8.5, 7))
        if sel.provincia_id:
            colores = [AZUL if p == sel.provincia_id else AZUL_TENUE for p in agrupado["provincia_id"]]
        else:
            colores = [AZUL] * len(agrupado)
        posiciones = range(len(agrupado))
        ax.barh(posiciones, agrupado["valor"].fillna(0), color=colores, height=0.7)
        etiquetas = [
            p + (" *" if incompleto else "")
            for p, incompleto in zip(agrupado["provincia"], agrupado["incompleto"])
        ]
        ax.set_yticks(posiciones, etiquetas)
        for texto, pid in zip(ax.get_yticklabels(), agrupado["provincia_id"]):
            if pid == sel.provincia_id:
                texto.set_fontweight("bold")
                texto.set_color(TEXTO)
        # Etiqueta de valor solo para la provincia seleccionada y la primera.
        for i, fila in enumerate(agrupado.itertuples()):
            if pd.notna(fila.valor) and (fila.provincia_id == sel.provincia_id or i == len(agrupado) - 1):
                ax.text(fila.valor, i, f" {formato_es(fila.valor, 1)}",
                        va="center", fontsize=8, color=TEXTO)
        ax.set_xlabel(unidad)
        ax.xaxis.set_major_formatter(MILES)
        ax.set_title(f"{titulo}: provincias, {sel.periodo}", fontsize=12)
        fig.tight_layout()
        nota = "* Provincia con años sin dato: su total es parcial." if agrupado["incompleto"].any() else ""
        if indicador in ("porcentaje_superficie_quemada", "firms_detecciones_por_1000_km2"):
            nota = (nota + " Denominador: superficie provincial del catálogo "
                    "(no superficie de vegetación).").strip()
        _nota(fig, nota)

    tabla = agrupado.sort_values("valor", ascending=False)[
        ["provincia_id", "provincia", "total", "anios_con_dato", "valor", "incompleto"]
    ]
    return Grafico(f"ranking_{indicador}_{sel.sufijo}", fig, tabla)


def grafico_asociaciones(datos: Datos, sel: Seleccion,
                         umbral: float | None = config.COBERTURA_MINIMA_PCT) -> Grafico:
    """Superficie quemada frente a lluvia y clima (provincia-mes), con n visible."""
    panel, _, _, _ = _filtrar(datos, sel)
    exigir_datos(panel, ["area_quemada_ha"], sel, "superficie quemada")
    explicativas = [c for c in EXPLICATIVAS if c in panel.columns and panel[c].notna().any()]
    if not explicativas:
        raise SinDatosError(f"No hay datos de lluvia ni clima para {sel.nombre} en {sel.periodo}.")

    acepta_modis = rn.filas_aceptadas(panel, "modis_", umbral) & panel["area_quemada_ha"].notna()
    columnas = 3 if len(explicativas) > 2 else len(explicativas)
    filas = int(np.ceil(len(explicativas) / columnas))
    resumen = []

    with plt.rc_context({**ESTILO, "axes.grid.axis": "both"}):
        fig, ejes = plt.subplots(filas, columnas, figsize=(3.6 * columnas, 3.2 * filas),
                                 sharey=True, squeeze=False)
        for ax, x in zip(ejes.flat, explicativas):
            titulo, unidad, prefijo = EXPLICATIVAS[x]
            acepta = acepta_modis & rn.filas_aceptadas(panel, prefijo, umbral) & panel[x].notna()
            if x != "lluvia_mes_mm" and x.startswith("lluvia_") and "lluvia_antecedentes_completos" in panel.columns:
                acepta &= panel["lluvia_antecedentes_completos"].astype("boolean").fillna(False).astype(bool)
            usadas = panel[acepta]
            ax.scatter(usadas[x], usadas["area_quemada_ha"], s=14, color=AZUL, alpha=0.45,
                       edgecolors="white", linewidths=0.4)
            ax.set_title(titulo, fontsize=9.5)
            ax.set_xlabel(f"{unidad}   ·   n = {len(usadas)}, excluidas = {len(panel) - len(usadas)}")
            ax.yaxis.set_major_formatter(MILES)
            resumen.append({"variable": x, "n": len(usadas), "excluidas": len(panel) - len(usadas)})
        for ax in list(ejes.flat)[len(explicativas):]:
            ax.set_visible(False)
        for ax in ejes[:, 0]:
            ax.set_ylabel("Superficie quemada (ha)")
        fig.suptitle(f"{sel.nombre}: superficie quemada mensual frente a lluvia y clima, {sel.periodo}",
                     x=0.01, ha="left", fontsize=12, fontweight="bold")
        fig.tight_layout()
        _nota(fig, "Cada punto es una provincia-mes. Exploración descriptiva: lluvia, clima e "
                   "incendios comparten estacionalidad, por lo que una relación visible no implica "
                   "causalidad. Excluidas: faltantes o fuera de la regla de cobertura "
                   f"({rn.descripcion_regla(umbral)}).")

    return Grafico(f"asociaciones_{sel.sufijo}", fig, pd.DataFrame(resumen))


# ------------------------------------------------------------------
# Recorrido completo de una selección
# ------------------------------------------------------------------
def contraste_oficial(datos: Datos, sel: Seleccion) -> pd.DataFrame | None:
    """Filas del contraste SNGR que corresponden al territorio y período."""
    tabla = datos.contraste_oficial
    if tabla is None:
        return None
    if "anio" in tabla.columns:
        tabla = tabla[pd.to_numeric(tabla["anio"], errors="coerce").between(sel.anio_inicio, sel.anio_fin)]
    if sel.tipo == "provincia" and "provincia_id" in tabla.columns:
        return tabla[tabla["provincia_id"].eq(sel.provincia_id)]
    if sel.tipo == "nacional" and "provincia_id" in tabla.columns:
        return tabla[tabla["provincia_id"].isna()]
    return tabla


def recorrido_territorial(datos: Datos, sel: Seleccion, raiz: Path = config.RAIZ,
                          mostrar: bool = False) -> dict[str, Path | str]:
    """Genera todos los gráficos posibles de la selección.

    Lo que no tiene datos se informa y se omite; no detiene el resto.
    """
    carpeta = sel.carpeta(raiz)
    salidas: dict[str, Path | str] = {}

    def intentar(nombre, funcion, *args, **kwargs):
        try:
            grafico = funcion(*args, **kwargs)
        except SinDatosError as exc:
            salidas[nombre] = f"omitido: {exc}"
            return None
        if mostrar:
            plt.show()
        salidas[nombre] = grafico.guardar(carpeta)
        return grafico

    if sel.tipo != "todas":
        intentar("evolucion_anual", grafico_evolucion_anual, datos, sel)
        intentar("series_mensuales", grafico_serie_mensual, datos, sel)
        intentar("estacionalidad_superficie", grafico_estacionalidad, datos, sel, "area_quemada_ha")
        intentar("estacionalidad_detecciones", grafico_estacionalidad, datos, sel, "firms_detecciones_n")
        intentar("detalle_anio", grafico_detalle_anio, datos, sel)
        intentar("asociaciones", grafico_asociaciones, datos, sel)

    por_provincia = anual_por_provincia(datos, sel)
    for indicador in INDICADORES:
        intentar(f"ranking_{indicador}", grafico_ranking, datos, sel, indicador, por_provincia)

    _, anual = series_territorio(datos, sel)
    col_area, _ = columna_superficie_anual(anual)
    anio_mapa = sel.anio_detalle or next(iter(anio_maximo(anual, col_area)), sel.anio_fin)
    for indicador in INDICADORES:
        intentar(f"mapa_{indicador}", grafico_mapa, datos, sel, anio_mapa, indicador, por_provincia)

    contraste = contraste_oficial(datos, sel)
    if contraste is None:
        salidas["contraste_oficial"] = "omitido: no hay data/processed/sngr_contraste.csv"
    else:
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / f"contraste_oficial_{sel.sufijo}.csv"
        contraste.to_csv(ruta, index=False, encoding="utf-8")
        salidas["contraste_oficial"] = ruta

    salidas["recurrencia_espacial"] = (
        "omitido: requiere una entrega con celdas georreferenciadas; "
        "el panel provincial no permite identificar sitios que se queman repetidamente"
    )
    return salidas


def main() -> None:
    parser = argparse.ArgumentParser(description="Análisis por territorio y período")
    parser.add_argument("--territorio", default="Loja",
                        help="Ecuador, todas, nombre o código de provincia (por defecto Loja)")
    parser.add_argument("--desde", type=int, default=config.ANIO_INICIO)
    parser.add_argument("--hasta", type=int, default=config.ANIO_FIN)
    parser.add_argument("--detalle", type=int, default=None, help="Año de detalle (opcional)")
    args = parser.parse_args()

    plt.switch_backend("Agg")
    try:
        datos = cargar_datos()
        sel = seleccionar(args.territorio, args.desde, args.hasta, args.detalle, datos.catalogo)
    except (FileNotFoundError, ValueError) as exc:
        raise SystemExit(f"Error: {exc}") from None
    print(f"Territorio: {sel.nombre} · Período: {sel.periodo}\n")
    for nombre, salida in recorrido_territorial(datos, sel).items():
        texto = salida.relative_to(config.RAIZ) if isinstance(salida, Path) else salida
        print(f"- {nombre}: {texto}")


if __name__ == "__main__":
    main()
