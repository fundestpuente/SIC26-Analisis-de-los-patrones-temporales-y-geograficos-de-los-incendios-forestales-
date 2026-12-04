"""Pruebas del catálogo territorial y del pipeline de integración.

Ejecutar desde la raíz del repositorio::

    python -m pytest

Las tablas de estas pruebas son ficticias y mínimas: solo sirven para
comprobar las reglas del contrato, no son resultados del proyecto.
"""

import numpy as np
import pandas as pd
import pytest

from src import pipeline_clima as pc
from src import territorio


@pytest.fixture(scope="module")
def catalogo():
    return territorio.leer_catalogo()


def lluvia_valida(catalogo, n_provincias=24):
    """Entrega de lluvia mínima y coherente, para modificar en cada prueba."""
    malla = pc.crear_malla(catalogo)
    malla = malla[malla["provincia_id"].isin(catalogo["provincia_id"][:n_provincias])]
    dias = [pd.Period(f"{a}-{m:02d}").days_in_month for a, m in zip(malla.anio, malla.mes)]
    return malla.assign(
        lluvia_mes_mm=100.0,
        lluvia_mes_previo_mm=90.0,
        lluvia_2meses_previos_mm=180.0,
        dias_esperados=dias,
        dias_disponibles=dias,
        area_observable_km2=1000.0,
        porcentaje_area_observable=50.0,
        estado_observacion="completo",
        antecedentes_completos="true",
        fuente="CHIRPS",
        version="v2.0 Final",
    ).reset_index(drop=True)


# ------------------------------------------------------------------
# Catálogo y nombres
# ------------------------------------------------------------------
def test_catalogo_conserva_ceros_iniciales(catalogo):
    assert catalogo["provincia_id"].iloc[0] == "01"
    assert catalogo.loc[catalogo["provincia"].eq("Loja"), "provincia_id"].item() == "11"


@pytest.mark.parametrize(
    "nombre, esperado",
    [
        ("LOJA", "11"),
        ("STO. DOMINGO DE LOS TSÁCHILAS", "23"),
        ("canar", "03"),
        ("Galapagos", "20"),
        ("  los   ríos ", "12"),
    ],
)
def test_variantes_de_nombre(nombre, esperado):
    assert territorio.asignar_provincia_id(pd.Series([nombre])).item() == esperado


def test_nombre_desconocido_se_detiene():
    with pytest.raises(ValueError, match="Quito"):
        territorio.asignar_provincia_id(pd.Series(["Quito"]))


# ------------------------------------------------------------------
# Malla
# ------------------------------------------------------------------
def test_malla_mensual_completa(catalogo):
    malla = pc.crear_malla(catalogo)
    assert len(malla) == 2880
    assert not malla.duplicated(pc.CLAVE_MENSUAL).any()
    assert malla["provincia_id"].nunique() == 24
    assert malla.groupby("provincia_id").size().eq(120).all()
    assert "20" in set(malla["provincia_id"])  # Galápagos
    assert (malla["anio"].min(), malla["anio"].max()) == (2016, 2025)


def test_malla_anual(catalogo):
    assert len(pc.crear_malla(catalogo, nivel="anual")) == 240


# ------------------------------------------------------------------
# Panel sin entregas y con plantillas vacías
# ------------------------------------------------------------------
def test_panel_sin_entregas_conserva_malla(catalogo):
    panel, resultados = pc.construir_panel(datos={}, catalogo=catalogo)
    assert len(panel) == 2880
    assert all(r.estado == "no_entregada" for r in resultados)
    assert "lluvia_estado_observacion" in panel.columns
    assert panel["lluvia_mes_mm"].isna().all()


@pytest.mark.parametrize("entrada", pc.ENTRADAS, ids=lambda e: e.codigo)
def test_plantilla_vacia_es_valida(entrada, catalogo):
    resultado = pc.validar_entrega(pc.plantilla(entrada), entrada, catalogo)
    assert resultado.estado == "valida", resultado.errores


def test_plantillas_vacias_construyen_panel(catalogo):
    datos = {e.codigo: pc.plantilla(e) for e in pc.ENTRADAS_MENSUALES}
    panel, resultados = pc.construir_panel(datos=datos, catalogo=catalogo)
    assert len(panel) == 2880
    assert all(r.estado == "valida" for r in resultados)


# ------------------------------------------------------------------
# Unión
# ------------------------------------------------------------------
def test_entrega_valida_se_une_sin_perder_filas(catalogo):
    panel, (r_lluvia,) = pc.construir_panel(
        datos={"E5": lluvia_valida(catalogo)},
        entradas=(pc.LLUVIA,),
        catalogo=catalogo,
    )
    assert r_lluvia.estado == "valida", r_lluvia.errores
    assert len(panel) == 2880
    assert panel["lluvia_mes_mm"].eq(100).all()


def test_entrega_parcial_deja_faltantes_y_no_ceros(catalogo):
    parcial = lluvia_valida(catalogo, n_provincias=3)
    panel, (resultado,) = pc.construir_panel(
        datos={"E5": parcial}, entradas=(pc.LLUVIA,), catalogo=catalogo
    )
    assert resultado.estado == "valida", resultado.errores
    assert len(panel) == 2880
    assert panel["lluvia_mes_mm"].notna().sum() == 3 * 120
    assert not panel["lluvia_mes_mm"].eq(0).any()


def test_cero_y_faltante_se_conservan(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "lluvia_mes_mm"] = 0.0
    entrega.loc[1, ["lluvia_mes_mm", "area_observable_km2", "porcentaje_area_observable"]] = [
        np.nan,
        0.0,
        0.0,
    ]
    entrega.loc[1, "estado_observacion"] = "sin_datos"
    panel, (resultado,) = pc.construir_panel(
        datos={"E5": entrega}, entradas=(pc.LLUVIA,), catalogo=catalogo
    )
    assert resultado.estado == "valida", resultado.errores
    fila0 = panel.merge(entrega.iloc[[0]][pc.CLAVE_MENSUAL])
    fila1 = panel.merge(entrega.iloc[[1]][pc.CLAVE_MENSUAL])
    assert fila0["lluvia_mes_mm"].item() == 0
    assert pd.isna(fila1["lluvia_mes_mm"].item())


def test_columnas_de_calidad_no_chocan_entre_fuentes(catalogo):
    datos = {e.codigo: pc.plantilla(e) for e in pc.ENTRADAS_MENSUALES}
    panel, _ = pc.construir_panel(datos=datos, catalogo=catalogo)
    for prefijo in ("lluvia_", "modis_", "clima_"):
        assert f"{prefijo}porcentaje_area_observable" in panel.columns
    assert "porcentaje_area_observable" not in panel.columns


def test_entrega_con_solo_nombres_recibe_provincia_id(catalogo):
    entrega = lluvia_valida(catalogo).drop(columns="provincia_id")
    entrega["provincia"] = entrega["provincia"].str.upper()
    resultado = pc.validar_entrega(entrega, pc.LLUVIA, catalogo)
    assert resultado.estado == "valida", resultado.errores
    assert set(resultado.datos["provincia_id"]) == set(catalogo["provincia_id"])


# ------------------------------------------------------------------
# Errores que deben detener una entrega
# ------------------------------------------------------------------
def errores_de(entrega, catalogo, entrada=pc.LLUVIA):
    resultado = pc.validar_entrega(entrega, entrada, catalogo)
    assert resultado.estado == "con_errores"
    assert resultado.datos is None
    return " | ".join(resultado.errores)


def test_clave_duplicada(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega = pd.concat([entrega, entrega.iloc[[5]]])
    resultado = pc.validar_entrega(entrega, pc.LLUVIA, catalogo)
    assert resultado.estado == "con_errores"
    assert len(resultado.duplicados) == 2


def test_duplicado_no_llega_al_panel(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega = pd.concat([entrega, entrega.iloc[[5]]])
    panel, (resultado,) = pc.construir_panel(
        datos={"E5": entrega}, entradas=(pc.LLUVIA,), catalogo=catalogo
    )
    assert resultado.estado == "con_errores"
    assert len(panel) == 2880
    assert panel["lluvia_mes_mm"].isna().all()


def test_provincia_id_sin_cero_inicial(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega["provincia_id"] = entrega["provincia_id"].str.lstrip("0")
    assert "cero inicial" in errores_de(entrega, catalogo)


def test_provincia_fuera_del_catalogo(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "provincia_id"] = "25"
    assert "fuera del catálogo" in errores_de(entrega.drop(columns="provincia"), catalogo)


def test_provincia_id_y_nombre_no_coinciden(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "provincia"] = "Loja"  # la fila 0 es Azuay ("01")
    assert "no coincide" in errores_de(entrega, catalogo)


def test_anio_fuera_del_periodo(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "anio"] = 2015
    assert "anio fuera" in errores_de(entrega, catalogo)


def test_columna_faltante(catalogo):
    entrega = lluvia_valida(catalogo).drop(columns="lluvia_mes_previo_mm")
    assert "lluvia_mes_previo_mm" in errores_de(entrega, catalogo)


def test_lluvia_negativa(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "lluvia_mes_mm"] = -1
    assert "menores que 0" in errores_de(entrega, catalogo)


def test_coma_decimal(catalogo):
    entrega = lluvia_valida(catalogo).astype({"lluvia_mes_mm": "object"})
    entrega.loc[0, "lluvia_mes_mm"] = "100,5"
    assert "punto decimal" in errores_de(entrega, catalogo)


def test_porcentaje_mayor_que_100(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "porcentaje_area_observable"] = 150
    assert "mayores que 100" in errores_de(entrega, catalogo)


def test_area_observable_mayor_que_provincia(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "area_observable_km2"] = 1_000_000
    assert "superficie provincial" in errores_de(entrega, catalogo)


def test_sin_datos_con_cero_es_error(catalogo):
    entrega = lluvia_valida(catalogo)
    entrega.loc[0, "estado_observacion"] = "sin_datos"
    entrega.loc[0, "lluvia_mes_mm"] = 0.0
    assert "debe quedar vacío" in errores_de(entrega, catalogo)


def test_febrero_bisiesto(catalogo):
    entrega = lluvia_valida(catalogo)
    febrero_2024 = entrega["anio"].eq(2024) & entrega["mes"].eq(2)
    entrega.loc[febrero_2024, ["dias_esperados", "dias_disponibles"]] = 28
    assert "bisiestos" in errores_de(entrega, catalogo)


def test_temperatura_en_kelvin(catalogo):
    clima = pc.crear_malla(catalogo).assign(
        temperatura_media_c=295.0,
        humedad_relativa_pct=80.0,
        viento_velocidad_ms=2.0,
        area_observable_km2=1000.0,
        porcentaje_area_observable=100.0,
        estado_observacion="completo",
        fuente="ERA5-Land",
        version="",
    )
    assert "¿Error de unidad?" in errores_de(clima, catalogo, pc.CLIMA)


def test_firms_dias_sin_detecciones(catalogo):
    firms = pc.crear_malla(catalogo).assign(
        firms_detecciones_n=0,
        firms_dias_con_deteccion_n=0,
        firms_sensor="VIIRS S-NPP",
        firms_filtro="type=0; confidence in (n,h)",
    )
    firms.loc[0, "firms_dias_con_deteccion_n"] = 2
    assert "incoherentes" in errores_de(firms, catalogo, pc.FIRMS)


# ------------------------------------------------------------------
# Adaptadores
# ------------------------------------------------------------------
def clima_formato_era5(catalogo):
    """Esquema de la entrega de María Fernanda (ERA5LAND_V1), valores ficticios."""
    return pc.crear_malla(catalogo).assign(
        temperatura_media_c=18.0,
        humedad_relativa_media_pct=80.0,
        viento_velocidad_media_ms=1.2,
        area_observable_km2=100.0,
        porcentaje_area_observable=100.01,
        estado_observacion="completo",
        fuente="Copernicus/ECMWF",
        metodologia_id="ERA5LAND_V1",
    )


def test_adaptador_clima_traduce_al_contrato(catalogo):
    adaptado, notas = pc.adaptar_clima_era5(clima_formato_era5(catalogo))
    resultado = pc.validar_entrega(adaptado, pc.CLIMA, catalogo)
    assert resultado.estado == "valida", resultado.errores
    assert resultado.datos["humedad_relativa_pct"].eq(80).all()
    assert resultado.datos["clima_version"].eq("ERA5LAND_V1").all()
    assert any("recortados a 100" in n for n in notas)


def test_adaptador_no_oculta_porcentajes_imposibles(catalogo):
    entrega = clima_formato_era5(catalogo)
    entrega.loc[0, "porcentaje_area_observable"] = 120
    adaptado, _ = pc.adaptar_clima_era5(entrega)
    assert "mayores que 100" in errores_de(adaptado, catalogo, pc.CLIMA)


def test_ruta_del_contrato_tiene_prioridad_sobre_adaptador(tmp_path, monkeypatch, catalogo):
    monkeypatch.setattr(pc.config, "RAIZ", tmp_path)
    original = tmp_path / pc.ADAPTADORES["E4"].archivo
    original.parent.mkdir(parents=True)
    clima_formato_era5(catalogo).to_csv(original, index=False)

    tabla, notas = pc.leer_entrega(pc.CLIMA)
    assert "humedad_relativa_pct" in tabla.columns
    assert "adaptador" in notas[0]

    contrato = tmp_path / pc.CLIMA.archivo
    adaptado, _ = pc.adaptar_clima_era5(clima_formato_era5(catalogo))
    adaptado.assign(temperatura_media_c=25.0).to_csv(contrato, index=False)
    tabla, notas = pc.leer_entrega(pc.CLIMA)
    assert tabla["temperatura_media_c"].eq(25).all()
    assert notas == []


def test_entrega_real_de_clima_es_valida(catalogo):
    adaptador = pc.ADAPTADORES["E4"]
    if not adaptador.ruta.exists():
        pytest.skip("La entrega de clima no está en el repositorio.")
    tabla, _ = pc.leer_entrega(pc.CLIMA)
    resultado = pc.validar_entrega(tabla, pc.CLIMA, catalogo)
    assert resultado.estado == "valida", resultado.errores
    assert len(resultado.datos) == 2880
