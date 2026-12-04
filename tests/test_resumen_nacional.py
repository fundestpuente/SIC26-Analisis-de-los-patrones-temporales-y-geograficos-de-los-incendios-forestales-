"""Pruebas de las reglas de agregación nacional (contrato, sección 4).

Los valores son ficticios y pequeños para poder comprobar a mano cada regla.
"""

import numpy as np
import pandas as pd
import pytest

from src import pipeline_clima as pc
from src import resumen_nacional as rn
from src import territorio
from test_pipeline_clima import lluvia_valida


@pytest.fixture(scope="module")
def catalogo():
    return territorio.leer_catalogo()


def panel_con(catalogo, **entregas):
    panel, resultados = pc.construir_panel(datos=entregas, catalogo=catalogo)
    for r in resultados:
        assert r.estado in ("valida", "no_entregada"), r.errores
    return panel


def lluvia_dos_provincias(catalogo):
    """Azuay: 100 mm sobre 1.000 km²; Bolívar: 200 mm sobre 3.000 km²."""
    entrega = lluvia_valida(catalogo, n_provincias=2)
    azuay = entrega["provincia_id"].eq("01")
    entrega.loc[azuay, ["lluvia_mes_mm", "area_observable_km2", "porcentaje_area_observable"]] = [
        100.0, 1000.0, 12.5,
    ]
    entrega.loc[~azuay, ["lluvia_mes_mm", "area_observable_km2", "porcentaje_area_observable"]] = [
        200.0, 3000.0, 40.0,
    ]
    return entrega


# ------------------------------------------------------------------
# Promedios ponderados por área
# ------------------------------------------------------------------
def test_lluvia_nacional_ponderada_por_area(catalogo):
    panel = panel_con(catalogo, E5=lluvia_dos_provincias(catalogo))
    mensual = rn.resumen_mensual(panel, catalogo, umbral=None)
    # (100×1000 + 200×3000) / 4000 = 175, no el promedio simple 150.
    assert mensual["lluvia_mes_mm"].eq(175).all()
    assert mensual["lluvia_provincias_con_dato_n"].eq(2).all()
    assert mensual["lluvia_estado"].eq("parcial").all()


def test_cobertura_nacional_por_superficie(catalogo):
    panel = panel_con(catalogo, E5=lluvia_dos_provincias(catalogo))
    mensual = rn.resumen_mensual(panel, catalogo, umbral=None)
    esperado = 100 * 4000 / catalogo["superficie_km2"].sum()
    assert mensual["lluvia_porcentaje_area_observable"].iloc[0] == pytest.approx(esperado)


def test_umbral_de_cobertura_excluye_provincias(catalogo):
    panel = panel_con(catalogo, E5=lluvia_dos_provincias(catalogo))
    mensual = rn.resumen_mensual(panel, catalogo, umbral=30)
    # Azuay (12,5 %) queda fuera; solo Bolívar.
    assert mensual["lluvia_mes_mm"].eq(200).all()
    assert mensual["regla_cobertura"].iloc[0] == "porcentaje_area_observable >= 30"


def test_regla_pendiente_queda_registrada(catalogo):
    mensual = rn.resumen_mensual(panel_con(catalogo), catalogo, umbral=None)
    assert mensual["regla_cobertura"].str.startswith("pendiente").all()


def test_sin_datos_no_cuenta_como_cero(catalogo):
    entrega = lluvia_dos_provincias(catalogo)
    bolivar = entrega["provincia_id"].eq("02")
    entrega.loc[bolivar, "lluvia_mes_mm"] = np.nan
    entrega.loc[bolivar, "estado_observacion"] = "sin_datos"
    panel = panel_con(catalogo, E5=entrega)
    mensual = rn.resumen_mensual(panel, catalogo, umbral=None)
    assert mensual["lluvia_mes_mm"].eq(100).all()
    assert mensual["lluvia_provincias_con_dato_n"].eq(1).all()


def test_sin_entrega_queda_vacio(catalogo):
    mensual = rn.resumen_mensual(panel_con(catalogo), catalogo, umbral=None)
    assert len(mensual) == 120
    assert mensual["lluvia_mes_mm"].isna().all()
    assert mensual["area_quemada_ha"].isna().all()
    assert mensual["lluvia_estado"].eq("sin_datos").all()


# ------------------------------------------------------------------
# Sumas
# ------------------------------------------------------------------
def area_quemada(catalogo, provincias, ha=10.0):
    malla = pc.crear_malla(catalogo)
    malla = malla[malla["provincia_id"].isin(provincias)]
    return malla.assign(
        area_quemada_ha=ha,
        area_observable_km2=100.0,
        porcentaje_area_observable=100.0,
        estado_observacion="completo",
        fuente="MODIS MCD64A1",
        version="061",
    )


def test_hectareas_completas_con_24_provincias(catalogo):
    panel = panel_con(catalogo, E2=area_quemada(catalogo, catalogo["provincia_id"]))
    mensual = rn.resumen_mensual(panel, catalogo, umbral=None)
    assert mensual["area_quemada_ha"].eq(240).all()
    assert mensual["modis_estado"].eq("completo").all()


def test_hectareas_parciales_si_faltan_provincias(catalogo):
    panel = panel_con(catalogo, E2=area_quemada(catalogo, ["01", "11"]))
    mensual = rn.resumen_mensual(panel, catalogo, umbral=None)
    assert mensual["area_quemada_ha"].eq(20).all()
    assert mensual["modis_estado"].eq("parcial").all()


# ------------------------------------------------------------------
# FIRMS: días únicos
# ------------------------------------------------------------------
def firms_y_fechas(catalogo):
    """Enero 2016: Azuay y Loja detectan el mismo día; Loja otro día más."""
    malla = pc.crear_malla(catalogo).assign(
        firms_detecciones_n=0,
        firms_dias_con_deteccion_n=0,
        firms_sensor="VIIRS S-NPP",
        firms_filtro="type=0; confidence in (n,h)",
    )
    ene = malla["anio"].eq(2016) & malla["mes"].eq(1)
    malla.loc[ene & malla["provincia_id"].eq("01"), ["firms_detecciones_n", "firms_dias_con_deteccion_n"]] = [3, 1]
    malla.loc[ene & malla["provincia_id"].eq("11"), ["firms_detecciones_n", "firms_dias_con_deteccion_n"]] = [5, 2]
    fechas = pd.DataFrame(
        {
            "provincia_id": ["01", "11", "11"],
            "fecha_utc": ["2016-01-05", "2016-01-05", "2016-01-20"],
        }
    )
    return malla, fechas


def test_dias_con_deteccion_son_unicos(catalogo):
    firms, fechas = firms_y_fechas(catalogo)
    panel = panel_con(catalogo, E1=firms)
    fechas_ok, errores = pc.validar_fechas_firms(fechas, catalogo, panel)
    assert errores == []
    mensual = rn.resumen_mensual(panel, catalogo, fechas_ok, umbral=None)
    enero = mensual.iloc[0]
    assert enero["firms_detecciones_n"] == 8
    # Suma provincial sería 3 días; el país tuvo 2 días distintos.
    assert enero["firms_dias_con_deteccion_n"] == 2
    assert mensual["firms_dias_con_deteccion_n"].iloc[1:].eq(0).all()


def test_sin_fechas_no_se_calculan_dias_nacionales(catalogo):
    firms, _ = firms_y_fechas(catalogo)
    mensual = rn.resumen_mensual(panel_con(catalogo, E1=firms), catalogo, None, umbral=None)
    assert mensual["firms_dias_con_deteccion_n"].isna().all()


def test_fechas_incoherentes_con_panel(catalogo):
    firms, fechas = firms_y_fechas(catalogo)
    panel = panel_con(catalogo, E1=firms)
    _, errores = pc.validar_fechas_firms(fechas.iloc[:2], catalogo, panel)
    assert any("no coinciden" in e for e in errores)


# ------------------------------------------------------------------
# Resumen anual
# ------------------------------------------------------------------
def test_lluvia_anual_exige_12_meses(catalogo):
    entrega = lluvia_dos_provincias(catalogo)
    quitar = entrega["anio"].eq(2017) & entrega["mes"].eq(6)
    panel = panel_con(catalogo, E5=entrega[~quitar])
    mensual = rn.resumen_mensual(panel, catalogo, umbral=None)
    anual = rn.resumen_anual(mensual, umbral=None).set_index("anio")
    assert anual.loc[2016, "lluvia_anual_mm"] == 175 * 12
    assert np.isnan(anual.loc[2017, "lluvia_anual_mm"])
    assert anual.loc[2017, "lluvia_meses_con_dato_n"] == 11


def test_temperatura_anual_pondera_por_dias(catalogo):
    clima = pc.crear_malla(catalogo).assign(
        temperatura_media_c=20.0,
        humedad_relativa_pct=80.0,
        viento_velocidad_ms=2.0,
        area_observable_km2=100.0,
        porcentaje_area_observable=100.0,
        estado_observacion="completo",
        fuente="ERA5-Land",
        version="",
    )
    clima.loc[clima["mes"].eq(2), "temperatura_media_c"] = 10.0
    mensual = rn.resumen_mensual(panel_con(catalogo, E4=clima), catalogo, umbral=None)
    anual = rn.resumen_anual(mensual, umbral=None).set_index("anio")
    # 2017: febrero tiene 28 de 365 días.
    esperado = (20 * 337 + 10 * 28) / 365
    assert anual.loc[2017, "temperatura_media_c"] == pytest.approx(esperado)
    assert anual.loc[2017, "temperatura_media_c"] != pytest.approx((20 * 11 + 10) / 12)


def test_area_unica_y_suma_mensual_son_distintas(catalogo):
    mensual_e2 = area_quemada(catalogo, catalogo["provincia_id"], ha=10.0)
    anual_e3 = pc.crear_malla(catalogo, nivel="anual").assign(
        # Menor que la suma mensual: hubo lugares quemados más de una vez.
        area_quemada_unica_ha=50.0,
        area_observable_km2=100.0,
        porcentaje_area_observable=100.0,
        estado_observacion="completo",
    )
    panel = panel_con(catalogo, E2=mensual_e2)
    panel_anual, _ = pc.construir_panel({"E3": anual_e3}, pc.ENTRADAS_ANUALES, catalogo)
    mensual = rn.resumen_mensual(panel, catalogo, umbral=None)
    anual = rn.resumen_anual(mensual, panel_anual, catalogo, umbral=None)
    assert anual["area_quemada_suma_mensual_ha"].eq(24 * 10 * 12).all()
    assert anual["area_quemada_unica_ha"].eq(24 * 50).all()


# ------------------------------------------------------------------
# Productos escritos
# ------------------------------------------------------------------
def test_generar_productos_sin_entregas(tmp_path):
    productos = pc.generar_productos(raiz=tmp_path, datos={}, umbral=None)
    assert len(productos["panel_clima_incendios"]) == 2880
    assert len(productos["resumen_nacional_mes"]) == 120
    assert len(productos["resumen_nacional_anio"]) == 10
    diccionario = productos["diccionario_panel"]
    assert set(diccionario["campo"]) == set(productos["panel_clima_incendios"].columns)
    assert diccionario["definicion"].ne("").all()
    informe = (tmp_path / "reports/integracion/calidad_panel.md").read_text()
    assert "no_entregada" in informe
    leido = pd.read_csv(
        tmp_path / "data/processed/panel_clima_incendios.csv",
        dtype={"provincia_id": "string"},
    )
    assert leido["provincia_id"].iloc[0] == "01"


def test_generar_productos_guarda_duplicados(tmp_path, catalogo):
    entrega = lluvia_valida(catalogo)
    entrega = pd.concat([entrega, entrega.iloc[[0]]])
    pc.generar_productos(raiz=tmp_path, datos={"E5": entrega}, umbral=None)
    duplicados = pd.read_csv(tmp_path / "reports/integracion/duplicados/E5.csv")
    assert len(duplicados) == 2


def test_clima_anual_pondera_por_area_observable(catalogo):
    """Un mes con menos superficie observada pesa menos en el promedio anual."""
    clima = pc.crear_malla(catalogo).assign(
        temperatura_media_c=20.0,
        humedad_relativa_pct=80.0,
        viento_velocidad_ms=2.0,
        area_observable_km2=100.0,
        porcentaje_area_observable=100.0,
        estado_observacion="completo",
        fuente="ERA5-Land",
        version="",
    )
    # Enero 2017 (31 días): 10 °C pero con la mitad de área observada.
    enero = clima["anio"].eq(2017) & clima["mes"].eq(1)
    clima.loc[enero, ["temperatura_media_c", "area_observable_km2"]] = [10.0, 50.0]
    mensual = rn.resumen_mensual(panel_con(catalogo, E4=clima), catalogo, umbral=None)
    anual = rn.resumen_anual(mensual, umbral=None).set_index("anio")
    peso_enero = 31 * 50
    peso_resto = (365 - 31) * 100
    esperado = (10 * peso_enero + 20 * peso_resto) / (peso_enero + peso_resto)
    assert anual.loc[2017, "temperatura_media_c"] == pytest.approx(esperado)
