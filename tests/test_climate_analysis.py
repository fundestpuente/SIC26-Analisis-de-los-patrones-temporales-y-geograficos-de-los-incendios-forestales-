"""Pruebas del selector de territorio y de los gráficos.

Los datos son ficticios y mínimos; solo comprueban el comportamiento.
"""

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest

from src import climate_analysis as ca
from src import pipeline_clima as pc
from src import territorio


@pytest.fixture(scope="module")
def catalogo():
    return territorio.leer_catalogo()


def datos_con(catalogo, **entregas) -> ca.Datos:
    panel, _ = pc.construir_panel(datos=entregas, catalogo=catalogo)
    panel_anual, _ = pc.construir_panel(
        datos={"E3": entregas.get("E3")}, entradas=pc.ENTRADAS_ANUALES, catalogo=catalogo
    )
    return ca.Datos(panel=panel, catalogo=catalogo, limites=territorio.leer_limites(),
                    panel_anual=panel_anual)


def area_quemada(catalogo, ha_loja=10.0, ha_resto=1.0):
    malla = pc.crear_malla(catalogo)
    ha = np.where(malla["provincia_id"].eq("11"), ha_loja, ha_resto)
    return malla.assign(
        area_quemada_ha=ha,
        area_observable_km2=100.0,
        porcentaje_area_observable=100.0,
        estado_observacion="completo",
        fuente="MODIS MCD64A1",
        version="061",
    )


# ------------------------------------------------------------------
# Selección
# ------------------------------------------------------------------
@pytest.mark.parametrize(
    "texto, tipo, nombre",
    [
        ("Loja", "provincia", "Loja"),
        ("LOJA", "provincia", "Loja"),
        ("11", "provincia", "Loja"),
        ("1", "provincia", "Azuay"),
        ("santo domingo", "provincia", "Santo Domingo de los Tsáchilas"),
        ("Ecuador", "nacional", "Ecuador"),
        ("país", "nacional", "Ecuador"),
        ("todas", "todas", "Todas las provincias"),
    ],
)
def test_seleccionar(texto, tipo, nombre, catalogo):
    sel = ca.seleccionar(texto, catalogo=catalogo)
    assert (sel.tipo, sel.nombre) == (tipo, nombre)


def test_carpetas_y_nombres_incluyen_territorio_y_periodo(catalogo):
    loja = ca.seleccionar("Loja", 2018, 2024, catalogo=catalogo)
    assert loja.carpeta().as_posix().endswith("graphs/provincias/Loja")
    assert loja.sufijo == "Loja_2018-2024"
    assert ca.seleccionar("Ecuador", catalogo=catalogo).carpeta().as_posix().endswith("graphs/nacional")
    tsachilas = ca.seleccionar("23", catalogo=catalogo)
    assert tsachilas.slug == "Santo_Domingo_De_Los_Tsachilas"


@pytest.mark.parametrize("inicio, fin", [(2015, 2020), (2020, 2018), (2016, 2026)])
def test_periodo_invalido(inicio, fin, catalogo):
    with pytest.raises(ValueError, match="Período inválido"):
        ca.seleccionar("Loja", inicio, fin, catalogo=catalogo)


def test_territorio_desconocido(catalogo):
    with pytest.raises(ValueError, match="No reconozco"):
        ca.seleccionar("Quito", catalogo=catalogo)


# ------------------------------------------------------------------
# Series y reglas
# ------------------------------------------------------------------
def test_serie_de_provincia_usa_sus_propios_valores(catalogo):
    datos = datos_con(catalogo, E2=area_quemada(catalogo))
    mensual, anual = ca.series_territorio(datos, ca.seleccionar("Loja", catalogo=catalogo))
    assert mensual["area_quemada_ha"].eq(10).all()
    assert anual["area_quemada_suma_mensual_ha"].eq(120).all()
    nacional, _ = ca.series_territorio(datos, ca.seleccionar("Ecuador", catalogo=catalogo))
    assert nacional["area_quemada_ha"].eq(10 + 23).all()


def test_periodo_recorta_las_series(catalogo):
    datos = datos_con(catalogo, E2=area_quemada(catalogo))
    mensual, anual = ca.series_territorio(datos, ca.seleccionar("Loja", 2020, 2022, catalogo=catalogo))
    assert len(mensual) == 36
    assert anual["anio"].tolist() == [2020, 2021, 2022]


def test_anio_maximo_con_empate():
    anual = pd.DataFrame({"anio": [2016, 2017, 2018], "x": [5.0, 9.0, 9.0]})
    assert ca.anio_maximo(anual, "x") == [2017, 2018]
    assert ca.anio_maximo(anual.assign(x=np.nan), "x") == []


def test_porcentaje_de_superficie_quemada(catalogo):
    datos = datos_con(catalogo, E2=area_quemada(catalogo))
    sel = ca.seleccionar("Loja", catalogo=catalogo)
    tabla = ca.anual_por_provincia(datos, sel)
    loja = tabla[tabla["provincia_id"].eq("11")].iloc[0]
    # 120 ha en una provincia de S km²: 100 × 120 / (S × 100) = 120 / S %.
    assert loja["porcentaje_superficie_quemada"] == pytest.approx(120 / loja["superficie_km2"])


# ------------------------------------------------------------------
# Gráficos
# ------------------------------------------------------------------
def test_sin_datos_da_mensaje_claro_y_no_ceros(catalogo):
    datos = datos_con(catalogo)
    sel = ca.seleccionar("Loja", catalogo=catalogo)
    with pytest.raises(ca.SinDatosError, match="No hay datos .* Loja"):
        ca.grafico_evolucion_anual(datos, sel)


def test_recorrido_sin_datos_informa_y_no_falla(tmp_path, catalogo):
    salidas = ca.recorrido_territorial(datos_con(catalogo), ca.seleccionar("Loja", catalogo=catalogo),
                                       raiz=tmp_path)
    assert all(isinstance(v, str) and v.startswith("omitido") for v in salidas.values())
    assert not (tmp_path / "graphs").exists()


def test_recorrido_con_datos_guarda_png_y_tabla(tmp_path, catalogo):
    datos = datos_con(catalogo, E2=area_quemada(catalogo))
    sel = ca.seleccionar("Loja", catalogo=catalogo)
    salidas = ca.recorrido_territorial(datos, sel, raiz=tmp_path)
    carpeta = tmp_path / "graphs" / "provincias" / "Loja"
    assert (carpeta / "evolucion_anual_Loja_2016-2025.png").exists()
    assert (carpeta / "evolucion_anual_Loja_2016-2025.csv").exists()
    assert isinstance(salidas["mapa_area_quemada_ha"], type(carpeta))
    # Sin FIRMS ni clima, esos gráficos se omiten con motivo.
    assert salidas["ranking_firms_detecciones_n"].startswith("omitido")
    assert salidas["asociaciones"].startswith("omitido")


def test_ranking_resalta_y_ordena(catalogo):
    datos = datos_con(catalogo, E2=area_quemada(catalogo))
    grafico = ca.grafico_ranking(datos, ca.seleccionar("Loja", catalogo=catalogo), "area_quemada_ha")
    assert grafico.tabla.iloc[0]["provincia"] == "Loja"
    assert grafico.tabla.iloc[0]["valor"] == 10 * 120
    assert not grafico.tabla["incompleto"].any()


def test_mapa_escala_fija_en_el_periodo(catalogo):
    entrega = area_quemada(catalogo)
    entrega.loc[entrega["anio"].eq(2016), "area_quemada_ha"] *= 2
    datos = datos_con(catalogo, E2=entrega)
    sel = ca.seleccionar("Ecuador", catalogo=catalogo)
    grafico = ca.grafico_mapa(datos, sel, 2020, "area_quemada_ha")
    barra = grafico.figura.axes[-1]
    assert barra.get_ylim()[1] == pytest.approx(10 * 12 * 2)
