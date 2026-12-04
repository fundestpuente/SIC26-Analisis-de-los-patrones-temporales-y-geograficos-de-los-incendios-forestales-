"""Recepción, validación y unión de las entregas del equipo.

Implementa las reglas de ``docs/CONTRATO_DATOS.md``:

- crea la malla maestra provincia × año × mes (24 × 120 = 2.880 filas);
- valida cada entrega antes de unirla (claves, provincias, período,
  duplicados, tipos, rangos, cero frente a faltante);
- une las entregas válidas 1 a 1 sin perder ni multiplicar filas;
- antepone el prefijo de la fuente a las columnas de calidad.

Uso desde la raíz del repositorio::

    python -m src.pipeline_clima              # estado de las entregas
    python -m src.pipeline_clima --generar    # panel, resúmenes e informe
    python -m src.pipeline_clima --plantillas # CSV vacíos con el esquema

Una entrega que no existe todavía no es un error: se informa como
«no entregada» y sus columnas quedan vacías en el panel.
"""

from __future__ import annotations

import argparse
import calendar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from src import config
from src import territorio

CLAVE_MENSUAL = ["provincia_id", "anio", "mes"]
CLAVE_ANUAL = ["provincia_id", "anio"]

ESTADOS_OBSERVACION = {"completo", "parcial", "sin_datos"}
VALORES_VERDADEROS = {"true", "1", "si", "sí"}
VALORES_FALSOS = {"false", "0", "no"}

# Columnas de calidad comunes (contrato, sección 1.4).
CALIDAD = ("area_observable_km2", "porcentaje_area_observable", "estado_observacion")


# ------------------------------------------------------------------
# Definición de las entregas
# ------------------------------------------------------------------
@dataclass(frozen=True)
class Variable:
    nombre: str
    tipo: str  # "entero", "decimal", "texto", "booleano", "estado"
    minimo: float | None = None
    maximo: float | None = None


@dataclass(frozen=True)
class Entrada:
    codigo: str
    nombre: str
    archivo: str
    responsable: str
    nivel: str  # "mensual" o "anual"
    variables: tuple[Variable, ...]
    prefijo: str = ""
    # Columnas que reciben el prefijo de la fuente al unir.
    a_prefijar: tuple[str, ...] = ()
    # Variables que deben estar vacías si estado_observacion = sin_datos.
    principales: tuple[str, ...] = ()

    @property
    def clave(self) -> list[str]:
        return CLAVE_MENSUAL if self.nivel == "mensual" else CLAVE_ANUAL

    @property
    def ruta(self) -> Path:
        return config.RAIZ / self.archivo


def _calidad() -> tuple[Variable, ...]:
    return (
        Variable("area_observable_km2", "decimal", 0, None),
        Variable("porcentaje_area_observable", "decimal", 0, 100),
        Variable("estado_observacion", "estado"),
    )


FIRMS = Entrada(
    codigo="E1",
    nombre="Detecciones FIRMS",
    archivo="data/processed/firms_provincia_mes.csv",
    responsable="Equipo FIRMS (por confirmar)",
    nivel="mensual",
    variables=(
        Variable("firms_detecciones_n", "entero", 0, None),
        Variable("firms_dias_con_deteccion_n", "entero", 0, 31),
        Variable("firms_sensor", "texto"),
        Variable("firms_filtro", "texto"),
    ),
)

AREA_QUEMADA = Entrada(
    codigo="E2",
    nombre="Superficie quemada mensual",
    archivo="data/processed/area_quemada_provincia_mes.csv",
    responsable="Equipo de superficie quemada (por confirmar)",
    nivel="mensual",
    variables=(
        Variable("area_quemada_ha", "decimal", 0, None),
        *_calidad(),
        Variable("fuente", "texto"),
        Variable("version", "texto"),
    ),
    prefijo="modis_",
    a_prefijar=(*CALIDAD, "fuente", "version"),
    principales=("area_quemada_ha",),
)

AREA_UNICA_ANUAL = Entrada(
    codigo="E3",
    nombre="Superficie quemada única anual",
    archivo="data/processed/area_quemada_unica_anual_provincia.csv",
    responsable="Equipo de superficie quemada (por confirmar)",
    nivel="anual",
    variables=(
        Variable("area_quemada_unica_ha", "decimal", 0, None),
        *_calidad(),
    ),
    prefijo="modis_anual_",
    a_prefijar=CALIDAD,
    principales=("area_quemada_unica_ha",),
)

CLIMA = Entrada(
    codigo="E4",
    nombre="Temperatura, humedad y viento",
    archivo="data/processed/clima_provincia_mes.csv",
    responsable="María Fernanda",
    nivel="mensual",
    variables=(
        # Rangos de plausibilidad para medias provinciales mensuales;
        # sirven para detectar errores de unidad (K en vez de °C, etc.).
        Variable("temperatura_media_c", "decimal", -15, 40),
        Variable("humedad_relativa_pct", "decimal", 0, 100),
        Variable("viento_velocidad_ms", "decimal", 0, 40),
        *_calidad(),
        Variable("fuente", "texto"),
        Variable("version", "texto"),
    ),
    prefijo="clima_",
    a_prefijar=(*CALIDAD, "fuente", "version"),
    principales=(
        "temperatura_media_c",
        "humedad_relativa_pct",
        "viento_velocidad_ms",
    ),
)

LLUVIA = Entrada(
    codigo="E5",
    nombre="Lluvia y antecedentes",
    archivo="data/processed/lluvia_provincia_mes.csv",
    responsable="Responsable de lluvias",
    nivel="mensual",
    variables=(
        # Un acumulado mensual provincial > 3.000 mm sugiere error de unidad.
        Variable("lluvia_mes_mm", "decimal", 0, 3000),
        Variable("lluvia_mes_previo_mm", "decimal", 0, 3000),
        Variable("lluvia_2meses_previos_mm", "decimal", 0, 6000),
        Variable("dias_esperados", "entero", 28, 31),
        Variable("dias_disponibles", "entero", 0, 31),
        *_calidad(),
        Variable("antecedentes_completos", "booleano"),
        Variable("fuente", "texto"),
        Variable("version", "texto"),
    ),
    prefijo="lluvia_",
    a_prefijar=(
        *CALIDAD,
        "dias_esperados",
        "dias_disponibles",
        "antecedentes_completos",
        "fuente",
        "version",
    ),
    principales=("lluvia_mes_mm",),
)

# Entregas que se unen al panel mensual, en este orden.
ENTRADAS_MENSUALES = (FIRMS, AREA_QUEMADA, CLIMA, LLUVIA)
ENTRADAS_ANUALES = (AREA_UNICA_ANUAL,)
ENTRADAS = ENTRADAS_MENSUALES + ENTRADAS_ANUALES


# ------------------------------------------------------------------
# Malla maestra
# ------------------------------------------------------------------
def crear_malla(
    catalogo: pd.DataFrame | None = None,
    nivel: str = "mensual",
    anio_inicio: int = config.ANIO_INICIO,
    anio_fin: int = config.ANIO_FIN,
) -> pd.DataFrame:
    """Todas las combinaciones provincia × año (× mes), sin datos."""
    if catalogo is None:
        catalogo = territorio.leer_catalogo()

    provincias = catalogo[["provincia_id", "provincia"]].sort_values("provincia_id")
    anios = pd.DataFrame({"anio": range(anio_inicio, anio_fin + 1)})

    malla = provincias.merge(anios, how="cross")
    if nivel == "mensual":
        meses = pd.DataFrame({"mes": range(1, 13)})
        malla = malla.merge(meses, how="cross")
    elif nivel != "anual":
        raise ValueError(f"Nivel desconocido: {nivel}")

    malla["provincia_id"] = malla["provincia_id"].astype("string")
    malla["anio"] = malla["anio"].astype("int64")
    if nivel == "mensual":
        malla["mes"] = malla["mes"].astype("int64")

    return malla.reset_index(drop=True)


# ------------------------------------------------------------------
# Validación
# ------------------------------------------------------------------
@dataclass
class ResultadoValidacion:
    entrada: Entrada
    estado: str  # "no_entregada", "valida" o "con_errores"
    filas: int = 0
    errores: list[str] = field(default_factory=list)
    duplicados: pd.DataFrame | None = None
    datos: pd.DataFrame | None = None  # entrega preparada para unir
    notas: list[str] = field(default_factory=list)  # adaptadores aplicados, etc.

    def resumen(self) -> str:
        e = self.entrada
        linea = f"[{e.codigo}] {e.nombre}: {self.estado}"
        if self.estado != "no_entregada":
            linea += f" ({self.filas} filas)"
        for nota in self.notas:
            linea += f"\n      · {nota}"
        for error in self.errores:
            linea += f"\n      - {error}"
        return linea


# ------------------------------------------------------------------
# Adaptadores: entregas con otro esquema que se traducen al contrato
# sin modificar el archivo original del responsable.
# ------------------------------------------------------------------
@dataclass(frozen=True)
class Adaptador:
    codigo: str  # entrega del contrato ("E4", ...)
    archivo: str  # ruta del archivo original, relativa a la raíz
    descripcion: str
    funcion: Callable[[pd.DataFrame], tuple[pd.DataFrame, list[str]]]

    @property
    def ruta(self) -> Path:
        return config.RAIZ / self.archivo


def adaptar_clima_era5(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Entrega de clima de María Fernanda (ERA5LAND_V1) -> contrato E4.

    - humedad_relativa_media_pct -> humedad_relativa_pct
    - viento_velocidad_media_ms  -> viento_velocidad_ms
    - version <- metodologia_id (ERA5LAND_V1)
    - porcentaje_area_observable entre 100 y 100,5 se recorta a 100: es
      redondeo de los píxeles de borde (la misma tolerancia que usa su
      informe de calidad). Valores mayores siguen siendo un error.
    """
    notas = []
    adaptado = df.rename(
        columns={
            "humedad_relativa_media_pct": "humedad_relativa_pct",
            "viento_velocidad_media_ms": "viento_velocidad_ms",
        }
    )
    if "version" not in adaptado.columns and "metodologia_id" in adaptado.columns:
        adaptado["version"] = adaptado["metodologia_id"]

    porcentaje = pd.to_numeric(adaptado["porcentaje_area_observable"], errors="coerce")
    redondeo = porcentaje.gt(100) & porcentaje.le(100.5)
    if redondeo.any():
        adaptado.loc[redondeo, "porcentaje_area_observable"] = 100.0
        notas.append(
            f"{int(redondeo.sum())} valores de porcentaje_area_observable entre 100 y "
            "100,5 recortados a 100 (redondeo de bordes)."
        )
    return adaptado, notas


ADAPTADORES = {
    "E4": Adaptador(
        codigo="E4",
        archivo="data/processed/graphs/clima_provincia_mes.csv",
        descripcion="clima ERA5-Land de María Fernanda (esquema ERA5LAND_V1)",
        funcion=adaptar_clima_era5,
    ),
}


def leer_entrega(entrada: Entrada) -> tuple[pd.DataFrame | None, list[str]]:
    """Lee la entrega desde la ruta del contrato o, si no existe, mediante su adaptador.

    Devuelve (tabla, notas). La ruta del contrato siempre tiene prioridad.
    """
    if entrada.ruta.exists():
        return pd.read_csv(entrada.ruta, dtype={"provincia_id": "string"}), []

    adaptador = ADAPTADORES.get(entrada.codigo)
    if adaptador is None or not adaptador.ruta.exists():
        return None, []

    original = pd.read_csv(adaptador.ruta, dtype={"provincia_id": "string"})
    adaptado, notas = adaptador.funcion(original)
    return adaptado, [f"Leída con adaptador desde {adaptador.archivo} ({adaptador.descripcion})."] + notas


def _a_booleano(serie: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Devuelve (valores booleanos, máscara de valores no interpretables)."""
    texto = serie.astype("string").str.strip().str.lower()
    resultado = pd.Series(pd.NA, index=serie.index, dtype="boolean")
    resultado[texto.isin(VALORES_VERDADEROS)] = True
    resultado[texto.isin(VALORES_FALSOS)] = False
    invalidos = serie.notna() & resultado.isna()
    return resultado, invalidos


def _ejemplos(valores, n: int = 5) -> str:
    valores = list(dict.fromkeys(valores))
    texto = ", ".join(str(v) for v in valores[:n])
    return texto + (" …" if len(valores) > n else "")


def validar_entrega(
    datos: pd.DataFrame,
    entrada: Entrada,
    catalogo: pd.DataFrame | None = None,
    anio_inicio: int = config.ANIO_INICIO,
    anio_fin: int = config.ANIO_FIN,
) -> ResultadoValidacion:
    """Comprueba una entrega contra el contrato y la prepara para unir."""
    if catalogo is None:
        catalogo = territorio.leer_catalogo()

    df = datos.copy()
    errores: list[str] = []
    resultado = ResultadoValidacion(entrada, "con_errores", filas=len(df))

    # 1. Columnas obligatorias -------------------------------------
    claves_sin_provincia = [c for c in entrada.clave if c != "provincia_id"]
    if "provincia_id" not in df.columns and "provincia" not in df.columns:
        errores.append("Falta la columna provincia_id (o al menos provincia).")
    faltantes = [
        c
        for c in claves_sin_provincia + [v.nombre for v in entrada.variables]
        if c not in df.columns
    ]
    if faltantes:
        errores.append(f"Faltan columnas: {faltantes}")
    if errores:
        resultado.errores = errores
        return resultado

    # 2. Provincia ---------------------------------------------------
    ids_validos = set(catalogo["provincia_id"])
    if "provincia_id" not in df.columns:
        try:
            df["provincia_id"] = territorio.asignar_provincia_id(df["provincia"])
        except ValueError as exc:
            errores.append(str(exc))
    else:
        df["provincia_id"] = df["provincia_id"].astype("string").str.strip()
        mal_formados = df["provincia_id"].notna() & ~df["provincia_id"].str.fullmatch(
            r"\d{2}"
        ).fillna(False)
        if mal_formados.any():
            errores.append(
                "provincia_id debe ser texto de 2 dígitos (\"01\" … \"24\"); "
                f"valores recibidos: {_ejemplos(df.loc[mal_formados, 'provincia_id'])}. "
                "¿Se perdió el cero inicial al abrir el archivo en Excel?"
            )

        if "provincia" in df.columns:
            try:
                segun_nombre = territorio.asignar_provincia_id(
                    df["provincia"], permitir_desconocidos=True
                )
                no_coincide = (
                    segun_nombre.notna()
                    & df["provincia_id"].notna()
                    & segun_nombre.ne(df["provincia_id"]).fillna(False)
                )
                if no_coincide.any():
                    pares = (
                        df.loc[no_coincide, ["provincia_id", "provincia"]]
                        .astype(str)
                        .agg(" = ".join, axis=1)
                    )
                    errores.append(
                        "provincia_id no coincide con el nombre de provincia: "
                        f"{_ejemplos(pares)}"
                    )
            except ValueError as exc:  # pragma: no cover - por seguridad
                errores.append(str(exc))

    if "provincia_id" in df.columns:
        ausentes = df["provincia_id"].isna()
        if ausentes.any():
            errores.append(f"{int(ausentes.sum())} filas sin provincia_id.")
        desconocidas = df["provincia_id"].notna() & ~df["provincia_id"].isin(ids_validos)
        if desconocidas.any():
            errores.append(
                "provincia_id fuera del catálogo: "
                f"{_ejemplos(df.loc[desconocidas, 'provincia_id'])}"
            )

    # 3. Período -----------------------------------------------------
    for columna, minimo, maximo in (
        ("anio", anio_inicio, anio_fin),
        ("mes", 1, 12),
    ):
        if columna not in entrada.clave:
            continue
        numeros = pd.to_numeric(df[columna], errors="coerce")
        invalidos = numeros.isna() | numeros.mod(1).ne(0)
        fuera = ~invalidos & ~numeros.between(minimo, maximo)
        if invalidos.any():
            errores.append(
                f"{columna} vacío o no entero en {int(invalidos.sum())} filas."
            )
        if fuera.any():
            errores.append(
                f"{columna} fuera de {minimo}–{maximo}: "
                f"{_ejemplos(numeros[fuera].astype(int))}"
            )
        df[columna] = numeros.astype("Int64")

    # 4. Duplicados de clave ----------------------------------------
    duplicada = df.duplicated(subset=entrada.clave, keep=False)
    if duplicada.any():
        resultado.duplicados = df.loc[duplicada].sort_values(entrada.clave)
        errores.append(
            f"{int(duplicada.sum())} filas con clave repetida "
            f"({', '.join(entrada.clave)}). Ver resultado.duplicados."
        )

    # 5. Tipos y rangos ---------------------------------------------
    for variable in entrada.variables:
        columna = df[variable.nombre]
        if variable.tipo in ("entero", "decimal"):
            numeros = pd.to_numeric(columna, errors="coerce")
            no_numericos = columna.notna() & numeros.isna()
            if no_numericos.any():
                errores.append(
                    f"{variable.nombre}: valores no numéricos "
                    f"({_ejemplos(columna[no_numericos])}). Usar punto decimal "
                    "y sin separador de miles."
                )
            infinitos = numeros.isin([np.inf, -np.inf])
            if infinitos.any():
                errores.append(f"{variable.nombre}: hay valores infinitos.")
                numeros = numeros.mask(infinitos)
            if variable.tipo == "entero":
                no_enteros = numeros.notna() & numeros.mod(1).ne(0)
                if no_enteros.any():
                    errores.append(f"{variable.nombre}: debe ser entero.")
            if variable.minimo is not None and (numeros < variable.minimo).any():
                errores.append(
                    f"{variable.nombre}: valores menores que {variable.minimo} "
                    f"({_ejemplos(numeros[numeros < variable.minimo])})."
                )
            if variable.maximo is not None and (numeros > variable.maximo).any():
                errores.append(
                    f"{variable.nombre}: valores mayores que {variable.maximo} "
                    f"({_ejemplos(numeros[numeros > variable.maximo])}). "
                    "¿Error de unidad?"
                )
            df[variable.nombre] = (
                numeros.astype("Int64")
                if variable.tipo == "entero" and not numeros.mod(1).ne(0).any()
                else numeros.astype("float64")
            )
        elif variable.tipo == "booleano":
            valores, invalidos = _a_booleano(columna)
            if invalidos.any():
                errores.append(
                    f"{variable.nombre}: use true/false "
                    f"(recibido: {_ejemplos(columna[invalidos])})."
                )
            df[variable.nombre] = valores
        elif variable.tipo == "estado":
            texto = columna.astype("string").str.strip()
            invalidos = texto.notna() & ~texto.isin(ESTADOS_OBSERVACION)
            if invalidos.any():
                errores.append(
                    f"{variable.nombre}: valores permitidos "
                    f"{sorted(ESTADOS_OBSERVACION)} (recibido: "
                    f"{_ejemplos(texto[invalidos])})."
                )
            df[variable.nombre] = texto
        else:  # texto
            df[variable.nombre] = columna.astype("string")

    # 6. Coherencia entre columnas ----------------------------------
    errores.extend(_comprobaciones_cruzadas(df, entrada, catalogo))

    resultado.errores = errores
    if errores:
        return resultado

    resultado.estado = "valida"
    resultado.datos = preparar_para_union(df, entrada)
    return resultado


def _dias_del_mes(df: pd.DataFrame) -> pd.Series:
    return pd.Series(
        [
            calendar.monthrange(int(a), int(m))[1]
            if pd.notna(a) and pd.notna(m)
            else pd.NA
            for a, m in zip(df["anio"], df["mes"])
        ],
        index=df.index,
        dtype="Int64",
    )


def _comprobaciones_cruzadas(
    df: pd.DataFrame, entrada: Entrada, catalogo: pd.DataFrame
) -> list[str]:
    errores = []
    columnas = set(df.columns)

    # Área observable no mayor que la superficie provincial (1 % de margen).
    if "area_observable_km2" in columnas:
        superficie = df["provincia_id"].map(
            catalogo.set_index("provincia_id")["superficie_km2"]
        )
        excede = df["area_observable_km2"] > superficie * 1.01
        if excede.any():
            errores.append(
                f"area_observable_km2 mayor que la superficie provincial en "
                f"{int(excede.sum())} filas."
            )

    # Sin datos implica variables principales vacías (no cero).
    if "estado_observacion" in columnas and entrada.principales:
        sin_datos = df["estado_observacion"].eq("sin_datos").fillna(False)
        for nombre in entrada.principales:
            con_valor = sin_datos & df[nombre].notna()
            if con_valor.any():
                errores.append(
                    f"{nombre} tiene valor en {int(con_valor.sum())} filas con "
                    "estado_observacion = sin_datos; debe quedar vacío."
                )

    # Días: no más que los del mes calendario.
    if "mes" in df.columns:
        dias_mes = _dias_del_mes(df)
        for nombre in ("firms_dias_con_deteccion_n", "dias_disponibles"):
            if nombre in columnas:
                excede = df[nombre] > dias_mes
                if excede.fillna(False).any():
                    errores.append(
                        f"{nombre} supera los días del mes en "
                        f"{int(excede.fillna(False).sum())} filas."
                    )
        if "dias_esperados" in columnas:
            distinto = df["dias_esperados"].notna() & df["dias_esperados"].ne(dias_mes)
            if distinto.fillna(False).any():
                errores.append(
                    "dias_esperados no coincide con los días del mes calendario "
                    f"en {int(distinto.fillna(False).sum())} filas (revisar bisiestos)."
                )

    if {"dias_disponibles", "dias_esperados"} <= columnas:
        excede = df["dias_disponibles"] > df["dias_esperados"]
        if excede.fillna(False).any():
            errores.append("dias_disponibles mayor que dias_esperados.")

    # FIRMS: no puede haber días con detección sin detecciones, ni al revés.
    if {"firms_detecciones_n", "firms_dias_con_deteccion_n"} <= columnas:
        det = df["firms_detecciones_n"]
        dias = df["firms_dias_con_deteccion_n"]
        incoherente = ((det == 0) & (dias > 0)) | ((det > 0) & (dias == 0)) | (dias > det)
        if incoherente.fillna(False).any():
            errores.append(
                "firms_detecciones_n y firms_dias_con_deteccion_n incoherentes en "
                f"{int(incoherente.fillna(False).sum())} filas."
            )

    return errores


# ------------------------------------------------------------------
# Preparación y unión
# ------------------------------------------------------------------
def preparar_para_union(df: pd.DataFrame, entrada: Entrada) -> pd.DataFrame:
    """Conserva clave y variables, y antepone el prefijo de la fuente."""
    columnas = entrada.clave + [v.nombre for v in entrada.variables]
    preparado = df[columnas].copy()
    renombres = {c: f"{entrada.prefijo}{c}" for c in entrada.a_prefijar}
    preparado = preparado.rename(columns=renombres)
    preparado["anio"] = preparado["anio"].astype("int64")
    if "mes" in preparado.columns:
        preparado["mes"] = preparado["mes"].astype("int64")
    return preparado


def unir_entregas(
    malla: pd.DataFrame, preparados: list[pd.DataFrame], clave: list[str]
) -> pd.DataFrame:
    """Une 1 a 1 sobre la malla; falla si cambia el número de filas."""
    panel = malla.copy()
    filas = len(panel)
    for preparado in preparados:
        repetidas = set(panel.columns) & (set(preparado.columns) - set(clave))
        if repetidas:
            raise ValueError(f"Columnas repetidas entre entregas: {sorted(repetidas)}")
        panel = panel.merge(preparado, on=clave, how="left", validate="one_to_one")
        if len(panel) != filas:  # pragma: no cover - validate ya lo impide
            raise AssertionError("La unión cambió el número de filas.")
    return panel


def columnas_vacias(entrada: Entrada) -> list[str]:
    """Nombres finales en el panel de las columnas de una entrega."""
    return [
        f"{entrada.prefijo}{v.nombre}" if v.nombre in entrada.a_prefijar else v.nombre
        for v in entrada.variables
    ]


def construir_panel(
    datos: dict[str, pd.DataFrame | None] | None = None,
    entradas: tuple[Entrada, ...] = ENTRADAS_MENSUALES,
    catalogo: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, list[ResultadoValidacion]]:
    """Malla + entregas válidas. Las no entregadas o con errores quedan vacías.

    ``datos`` permite pasar tablas en memoria (por código de entrega, "E1"…);
    si es None se leen los archivos definidos en el contrato.
    """
    if catalogo is None:
        catalogo = territorio.leer_catalogo()

    nivel = entradas[0].nivel
    if any(e.nivel != nivel for e in entradas):
        raise ValueError("No se pueden mezclar entregas mensuales y anuales.")

    malla = crear_malla(catalogo, nivel=nivel)
    resultados, preparados = [], []

    for entrada in entradas:
        if datos is not None:
            tabla, notas = datos.get(entrada.codigo), []
        else:
            tabla, notas = leer_entrega(entrada)
        if tabla is None:
            resultado = ResultadoValidacion(entrada, "no_entregada")
        else:
            resultado = validar_entrega(tabla, entrada, catalogo)
        resultado.notas = notas + resultado.notas
        resultados.append(resultado)

        if resultado.datos is not None:
            preparados.append(resultado.datos)
        else:
            # Sin entrega válida: columnas presentes pero vacías.
            vacia = pd.DataFrame(
                {c: pd.Series(dtype="float64") for c in columnas_vacias(entrada)}
            )
            preparados.append(pd.concat([malla[entrada.clave].iloc[:0], vacia], axis=1))

    clave = entradas[0].clave
    for p in preparados:
        p["anio"] = p["anio"].astype("int64")
        if "mes" in clave:
            p["mes"] = p["mes"].astype("int64")
        p["provincia_id"] = p["provincia_id"].astype("string")

    panel = unir_entregas(malla, preparados, clave)
    return panel, resultados


# ------------------------------------------------------------------
# Tablas complementarias de FIRMS (contrato, E1)
# ------------------------------------------------------------------
RUTA_FECHAS_FIRMS = "data/processed/firms_fechas_provincia.csv"
RUTA_SIN_ASIGNACION_FIRMS = "data/processed/firms_sin_asignacion_mes.csv"


def validar_fechas_firms(
    datos: pd.DataFrame,
    catalogo: pd.DataFrame,
    panel: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame | None, list[str]]:
    """Fechas UTC con detección por provincia: una fila por provincia y día."""
    errores: list[str] = []
    faltantes = {"provincia_id", "fecha_utc"} - set(datos.columns)
    if faltantes:
        return None, [f"Faltan columnas: {sorted(faltantes)}"]

    df = datos[["provincia_id", "fecha_utc"]].copy()
    df["provincia_id"] = df["provincia_id"].astype("string").str.strip()
    desconocidas = ~df["provincia_id"].isin(set(catalogo["provincia_id"])).fillna(False)
    if desconocidas.any():
        errores.append(
            f"provincia_id fuera del catálogo: {_ejemplos(df.loc[desconocidas, 'provincia_id'])}"
        )

    fechas = pd.to_datetime(df["fecha_utc"], errors="coerce", utc=True)
    if fechas.isna().any():
        errores.append(f"{int(fechas.isna().sum())} fechas no interpretables.")
    df["fecha_utc"] = fechas.dt.tz_localize(None).dt.normalize()
    fuera = df["fecha_utc"].notna() & ~df["fecha_utc"].dt.year.between(
        config.ANIO_INICIO, config.ANIO_FIN
    )
    if fuera.any():
        errores.append(f"{int(fuera.sum())} fechas fuera de {config.ANIO_INICIO}–{config.ANIO_FIN}.")

    if df.duplicated().any():
        errores.append(
            f"{int(df.duplicated().sum())} filas repetidas de provincia y día "
            "(debe haber una fila por provincia y día con detección)."
        )

    # Coherencia con los días por provincia y mes del panel.
    if not errores and panel is not None and "firms_dias_con_deteccion_n" in panel.columns:
        conteo = (
            df.assign(anio=df["fecha_utc"].dt.year, mes=df["fecha_utc"].dt.month)
            .groupby(["provincia_id", "anio", "mes"])
            .size()
            .rename("dias_segun_fechas")
            .reset_index()
        )
        conteo["provincia_id"] = conteo["provincia_id"].astype("string")
        cruce = panel[["provincia_id", "anio", "mes", "firms_dias_con_deteccion_n"]].merge(
            conteo, on=["provincia_id", "anio", "mes"], how="left"
        )
        cruce["dias_segun_fechas"] = cruce["dias_segun_fechas"].fillna(0)
        con_dato = cruce["firms_dias_con_deteccion_n"].notna()
        distinto = con_dato & cruce["firms_dias_con_deteccion_n"].ne(cruce["dias_segun_fechas"])
        if distinto.any():
            errores.append(
                "Las fechas no coinciden con firms_dias_con_deteccion_n en "
                f"{int(distinto.sum())} combinaciones provincia–mes."
            )

    return (None if errores else df), errores


def validar_sin_asignacion_firms(
    datos: pd.DataFrame,
) -> tuple[pd.DataFrame | None, list[str]]:
    """Detecciones mensuales fuera de los límites provinciales."""
    errores: list[str] = []
    faltantes = {"anio", "mes", "firms_detecciones_n"} - set(datos.columns)
    if faltantes:
        return None, [f"Faltan columnas: {sorted(faltantes)}"]

    df = datos[["anio", "mes", "firms_detecciones_n"]].apply(pd.to_numeric, errors="coerce")
    if df.isna().any().any():
        errores.append("Valores vacíos o no numéricos.")
    if (df["firms_detecciones_n"] < 0).any():
        errores.append("firms_detecciones_n negativo.")
    if (~df["anio"].between(config.ANIO_INICIO, config.ANIO_FIN) | ~df["mes"].between(1, 12)).any():
        errores.append("Año o mes fuera del período.")
    if df.duplicated(["anio", "mes"]).any():
        errores.append("Meses repetidos.")
    if errores:
        return None, errores
    return df.astype({"anio": "int64", "mes": "int64"}), []


# ------------------------------------------------------------------
# Diccionario y productos de integración
# ------------------------------------------------------------------
# campo base -> (definición, unidad, fuente, agregación nacional)
DESCRIPCIONES = {
    "provincia_id": ("Código DPA del INEC (texto de 2 dígitos)", "", "Catálogo", "—"),
    "provincia": ("Nombre canónico de la provincia", "", "Catálogo", "—"),
    "anio": ("Año calendario (UTC)", "año", "—", "—"),
    "mes": ("Mes calendario (UTC), 1 a 12", "mes", "—", "—"),
    "firms_detecciones_n": (
        "Detecciones satelitales que pasan el filtro acordado; no son incendios",
        "detecciones", "E1 FIRMS", "Suma de provincias",
    ),
    "firms_dias_con_deteccion_n": (
        "Días UTC distintos con al menos una detección",
        "días", "E1 FIRMS", "Días únicos desde firms_fechas_provincia.csv",
    ),
    "firms_sensor": ("Sensor satelital", "", "E1 FIRMS", "—"),
    "firms_filtro": ("Filtro aplicado a las detecciones", "", "E1 FIRMS", "—"),
    "area_quemada_ha": (
        "Superficie detectada como quemada en el mes (no equivale a bosque)",
        "ha", "E2 superficie quemada", "Suma de provincias aceptadas; parcial si faltan",
    ),
    "temperatura_media_c": (
        "Temperatura media provincial del mes", "°C", "E4 clima",
        "Promedio ponderado por área observable",
    ),
    "humedad_relativa_pct": (
        "Humedad relativa media provincial del mes", "%", "E4 clima",
        "Promedio ponderado por área observable",
    ),
    "viento_velocidad_ms": (
        "Velocidad media del viento (desde componentes u y v)", "m/s", "E4 clima",
        "Promedio ponderado por área observable",
    ),
    "lluvia_mes_mm": (
        "Promedio provincial del acumulado mensual", "mm", "E5 lluvias",
        "Promedio ponderado por área observable",
    ),
    "lluvia_mes_previo_mm": ("Lluvia del mes calendario anterior", "mm", "E5 lluvias", "—"),
    "lluvia_2meses_previos_mm": (
        "Suma de los dos meses anteriores, sin el actual", "mm", "E5 lluvias", "—",
    ),
}

CALIDAD_DESCRIPCIONES = {
    "area_observable_km2": ("Superficie provincial con datos válidos", "km²", "Suma"),
    "porcentaje_area_observable": (
        "100 × área observable / superficie provincial", "%",
        "100 × área observable nacional / superficie nacional",
    ),
    "estado_observacion": ("completo, parcial o sin_datos", "", "Estado nacional derivado"),
    "dias_esperados": ("Días del mes calendario", "días", "—"),
    "dias_disponibles": ("Días con imagen disponible", "días", "—"),
    "antecedentes_completos": ("Meses previos cumplen la regla de calidad", "", "—"),
    "fuente": ("Producto de origen", "", "—"),
    "version": ("Versión del producto", "", "—"),
}

FUENTE_POR_PREFIJO = {"modis_": "E2 superficie quemada", "clima_": "E4 clima", "lluvia_": "E5 lluvias"}

FALTANTE = (
    "Sin entrega, sin observación válida o excluido por la entrega; "
    "nunca significa cero"
)


def diccionario_panel(columnas: list[str]) -> pd.DataFrame:
    filas = []
    for campo in columnas:
        if campo in DESCRIPCIONES:
            definicion, unidad, fuente, agregacion = DESCRIPCIONES[campo]
        else:
            prefijo = next((p for p in FUENTE_POR_PREFIJO if campo.startswith(p)), "")
            base = campo[len(prefijo):]
            definicion, unidad, agregacion = CALIDAD_DESCRIPCIONES.get(base, ("", "", ""))
            fuente = FUENTE_POR_PREFIJO.get(prefijo, "")
        filas.append(
            {
                "campo": campo,
                "definicion": definicion,
                "unidad": unidad,
                "fuente": fuente,
                "agregacion_nacional": agregacion,
                "significado_faltante": "" if campo in CLAVE_MENSUAL + ["provincia"] else FALTANTE,
                "transformacion": (
                    "Prefijo de la fuente agregado por integración"
                    if any(campo.startswith(p) for p in FUENTE_POR_PREFIJO)
                    and campo not in DESCRIPCIONES
                    else ""
                ),
            }
        )
    return pd.DataFrame(filas)


def _tabla_md(df: pd.DataFrame) -> str:
    """Tabla Markdown simple (sin depender de tabulate)."""
    columnas = [str(c) for c in df.columns]
    lineas = [
        "| " + " | ".join(columnas) + " |",
        "| " + " | ".join("---" for _ in columnas) + " |",
    ]
    for fila in df.itertuples(index=False):
        lineas.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in fila) + " |")
    return "\n".join(lineas)


def informe_calidad(
    panel: pd.DataFrame,
    resultados: list[ResultadoValidacion],
    complementarias: dict[str, list[str] | None],
    umbral: float | None,
) -> str:
    from src.resumen_nacional import descripcion_regla

    principales = {
        "E1 FIRMS": "firms_detecciones_n",
        "E2 Superficie quemada": "area_quemada_ha",
        "E4 Clima": "temperatura_media_c",
        "E5 Lluvia": "lluvia_mes_mm",
    }

    partes = [
        "# Calidad del panel provincial mensual",
        "",
        "Generado por `python -m src.pipeline_clima --generar`. No editar a mano.",
        "",
        f"- Filas del panel: {len(panel)} (esperadas 2.880)",
        f"- Claves únicas: {not panel.duplicated(CLAVE_MENSUAL).any()}",
        f"- Regla de cobertura: {descripcion_regla(umbral)}",
        "",
        "## Entregas",
        "",
    ]
    for r in resultados:
        partes.append(f"- {r.resumen()}")
    for nombre, errores in complementarias.items():
        if errores is None:
            partes.append(f"- {nombre}: no_entregada")
        elif errores:
            partes.append(f"- {nombre}: con_errores")
            partes.extend(f"      - {e}" for e in errores)
        else:
            partes.append(f"- {nombre}: valida")

    completitud = pd.DataFrame(
        {
            "fuente": list(principales),
            "filas_con_dato": [int(panel[c].notna().sum()) for c in principales.values()],
        }
    )
    completitud["porcentaje"] = (100 * completitud["filas_con_dato"] / len(panel)).round(1)
    partes += ["", "## Completitud por fuente", "", _tabla_md(completitud)]

    for nivel, titulo in ((["provincia_id", "provincia"], "provincia"), (["anio"], "año")):
        tabla = (
            panel.groupby(nivel, sort=True)[list(principales.values())]
            .agg(lambda s: round(100 * s.notna().mean(), 1))
            .rename(columns={v: k for k, v in principales.items()})
            .reset_index()
        )
        partes += ["", f"## Porcentaje de meses con dato por {titulo}", "", _tabla_md(tabla)]

    partes += [
        "",
        "## Lectura",
        "",
        "Un porcentaje bajo indica meses sin entrega o sin observación válida; "
        "esas celdas están vacías en el panel y no se tratan como cero.",
        "",
    ]
    return "\n".join(partes)


def generar_productos(
    raiz: Path = config.RAIZ,
    datos: dict[str, pd.DataFrame | None] | None = None,
    umbral: float | None = config.COBERTURA_MINIMA_PCT,
) -> dict[str, pd.DataFrame]:
    """Construye y guarda el panel, los resúmenes, el diccionario y el informe.

    ``datos`` permite pasar tablas en memoria (claves "E1"…"E5", "fechas_firms",
    "sin_asignacion_firms"); si es None se leen los archivos del contrato.
    """
    from src import resumen_nacional as rn

    catalogo = territorio.leer_catalogo()

    def tabla(codigo: str, ruta: str | None = None) -> pd.DataFrame | None:
        if datos is not None:
            return datos.get(codigo)
        archivo = config.RAIZ / ruta if ruta else None
        if archivo is None or not archivo.exists():
            return None
        return pd.read_csv(archivo, dtype={"provincia_id": "string"})

    if datos is None:
        datos_entregas = None
    else:
        datos_entregas = {k: v for k, v in datos.items() if k.startswith("E")}

    panel, resultados = construir_panel(datos_entregas, ENTRADAS_MENSUALES, catalogo)
    panel_anual, resultados_anuales = construir_panel(
        datos_entregas, ENTRADAS_ANUALES, catalogo
    )

    complementarias: dict[str, list[str] | None] = {}
    fechas, sin_asignacion = None, None

    crudo = tabla("fechas_firms", RUTA_FECHAS_FIRMS)
    if crudo is None:
        complementarias["E1 fechas FIRMS"] = None
    else:
        fechas, complementarias["E1 fechas FIRMS"] = validar_fechas_firms(crudo, catalogo, panel)

    crudo = tabla("sin_asignacion_firms", RUTA_SIN_ASIGNACION_FIRMS)
    if crudo is None:
        complementarias["E1 sin asignación FIRMS"] = None
    else:
        sin_asignacion, complementarias["E1 sin asignación FIRMS"] = validar_sin_asignacion_firms(
            crudo
        )

    mensual = rn.resumen_mensual(panel, catalogo, fechas, sin_asignacion, umbral)
    anual = rn.resumen_anual(mensual, panel_anual, catalogo, fechas, umbral)

    productos = {
        "data/processed/panel_clima_incendios.csv": panel,
        "data/processed/panel_anual_area_unica.csv": panel_anual,
        "data/processed/resumen_nacional_mes.csv": mensual,
        "data/processed/resumen_nacional_anio.csv": anual,
        "data/metadata/diccionario_panel.csv": diccionario_panel(list(panel.columns)),
    }
    for ruta, df in productos.items():
        destino = raiz / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(destino, index=False, encoding="utf-8")

    carpeta_informe = raiz / "reports" / "integracion"
    carpeta_informe.mkdir(parents=True, exist_ok=True)
    (carpeta_informe / "calidad_panel.md").write_text(
        informe_calidad(panel, resultados + resultados_anuales, complementarias, umbral),
        encoding="utf-8",
    )
    for r in resultados + resultados_anuales:
        if r.duplicados is not None:
            carpeta = carpeta_informe / "duplicados"
            carpeta.mkdir(exist_ok=True)
            r.duplicados.to_csv(carpeta / f"{r.entrada.codigo}.csv", index=False)

    return {Path(k).stem: v for k, v in productos.items()}


# ------------------------------------------------------------------
# Plantillas y línea de comandos
# ------------------------------------------------------------------
TIPOS_PLANTILLA = {
    "entero": "Int64",
    "decimal": "float64",
    "texto": "string",
    "booleano": "boolean",
    "estado": "string",
}


def plantilla(entrada: Entrada) -> pd.DataFrame:
    """Tabla vacía con las columnas y tipos que pide el contrato."""
    columnas = {"provincia_id": pd.Series(dtype="string")}
    columnas["provincia"] = pd.Series(dtype="string")
    for c in entrada.clave[1:]:
        columnas[c] = pd.Series(dtype="Int64")
    for v in entrada.variables:
        columnas[v.nombre] = pd.Series(dtype=TIPOS_PLANTILLA[v.tipo])
    return pd.DataFrame(columnas)


def escribir_plantillas(carpeta: Path = config.RAIZ / "docs" / "plantillas") -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    for entrada in ENTRADAS:
        ruta = carpeta / Path(entrada.archivo).name
        plantilla(entrada).to_csv(ruta, index=False, encoding="utf-8")
        print("Escrita:", ruta.relative_to(config.RAIZ))


def estado_entregas() -> None:
    _, mensuales = construir_panel()
    _, anuales = construir_panel(entradas=ENTRADAS_ANUALES)
    print("Estado de las entregas (contrato docs/CONTRATO_DATOS.md)\n")
    for resultado in mensuales + anuales:
        print(resultado.resumen())
        print(f"      archivo: {resultado.entrada.archivo}")
        print(f"      responsable: {resultado.entrada.responsable}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--plantillas",
        action="store_true",
        help="Escribe CSV vacíos con el esquema de cada entrega en docs/plantillas/",
    )
    parser.add_argument(
        "--generar",
        action="store_true",
        help="Construye el panel, los resúmenes nacionales, el diccionario "
        "y el informe de calidad con las entregas disponibles",
    )
    args = parser.parse_args()
    if args.plantillas:
        escribir_plantillas()
    elif args.generar:
        productos = generar_productos()
        for nombre, df in productos.items():
            print(f"Escrito {nombre}: {len(df)} filas")
        print("Informe: reports/integracion/calidad_panel.md")
    else:
        estado_entregas()


if __name__ == "__main__":
    main()
