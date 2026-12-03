"""Catálogo territorial compartido: provincias, límites y nombres.

Uso desde la raíz del repositorio::

    python -m src.territorio

Genera:

- data/reference/catalogo_provincias.csv
- data/reference/limites_provincias.geojson
- data/reference/equivalencias_nombres.csv
- data/metadata/fuentes_limites.csv

Desde otros módulos se usa principalmente ``asignar_provincia_id`` para
convertir nombres escritos de cualquier forma al identificador común.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd

from src import config

# ------------------------------------------------------------------
# Fuente de límites (versión fijada)
# ------------------------------------------------------------------
GEOBOUNDARIES = {
    "fuente": "geoBoundaries gbOpen",
    "boundary_id": "ECU-ADM1-780006",
    "anio_representado": "2011",
    "fecha_construccion": "2026-11-02",
    "licencia": "CC0 1.0",
    "url_api": "https://www.geoboundaries.org/api/current/gbOpen/ECU/ADM1/",
    "url_archivo": (
        "https://www.geoboundaries.org/data/snapshots/"
        "1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/"
        "gbOpen/ECU/ADM1/geoBoundaries-ECU-ADM1.geojson"
    ),
    "sha256": "a2027fd0b56cfe45d556257b877a3a2bb7a93e4e98d8d78336134d9859d29a9b",
}

RUTA_LIMITES_ORIGINAL = (
    config.DATA_RAW / "limites" / "geoBoundaries-ECU-ADM1.geojson"
)

RUTA_CATALOGO = config.DATA_REFERENCE / "catalogo_provincias.csv"
RUTA_LIMITES = config.DATA_REFERENCE / "limites_provincias.geojson"
RUTA_EQUIVALENCIAS = config.DATA_REFERENCE / "equivalencias_nombres.csv"
RUTA_FUENTES = config.DATA_METADATA / "fuentes_limites.csv"

# ------------------------------------------------------------------
# Provincias: código DPA del INEC, nombre canónico, ISO 3166-2 y región.
# El código INEC es el identificador común (texto con dos dígitos).
# Los códigos ISO de geoBoundaries tienen errores, por eso se fijan aquí.
# ------------------------------------------------------------------
PROVINCIAS = [
    ("01", "Azuay", "EC-A", "Sierra"),
    ("02", "Bolívar", "EC-B", "Sierra"),
    ("03", "Cañar", "EC-F", "Sierra"),
    ("04", "Carchi", "EC-C", "Sierra"),
    ("05", "Cotopaxi", "EC-X", "Sierra"),
    ("06", "Chimborazo", "EC-H", "Sierra"),
    ("07", "El Oro", "EC-O", "Costa"),
    ("08", "Esmeraldas", "EC-E", "Costa"),
    ("09", "Guayas", "EC-G", "Costa"),
    ("10", "Imbabura", "EC-I", "Sierra"),
    ("11", "Loja", "EC-L", "Sierra"),
    ("12", "Los Ríos", "EC-R", "Costa"),
    ("13", "Manabí", "EC-M", "Costa"),
    ("14", "Morona Santiago", "EC-S", "Amazonía"),
    ("15", "Napo", "EC-N", "Amazonía"),
    ("16", "Pastaza", "EC-Y", "Amazonía"),
    ("17", "Pichincha", "EC-P", "Sierra"),
    ("18", "Tungurahua", "EC-T", "Sierra"),
    ("19", "Zamora Chinchipe", "EC-Z", "Amazonía"),
    ("20", "Galápagos", "EC-W", "Insular"),
    ("21", "Sucumbíos", "EC-U", "Amazonía"),
    ("22", "Orellana", "EC-D", "Amazonía"),
    ("23", "Santo Domingo de los Tsáchilas", "EC-SD", "Costa"),
    ("24", "Santa Elena", "EC-SE", "Costa"),
]

# Variantes de escritura conocidas, además del nombre canónico.
# Se comparan después de normalizar (mayúsculas, sin tildes ni signos).
# Agregar aquí cualquier variante nueva que aparezca en una entrega.
VARIANTES = {
    "13": ["Manabi"],
    "14": ["Morona", "Morona-Santiago"],
    "19": ["Zamora", "Zamora-Chinchipe"],
    "20": [
        "Galapagos",
        "Archipiélago de Colón",
        "Archipielago de Galapagos",
        "Islas Galápagos",
    ],
    "21": ["Sucumbios"],
    "23": [
        "Santo Domingo",
        "Santo Domingo de los Tsachilas",
        "Sto. Domingo de los Tsáchilas",
        "Sto Domingo de los Tsachilas",
        "Sto. Domingo",
        "Santo Domingo Tsáchilas",
    ],
    "24": ["Sta. Elena", "Sta Elena"],
}


# ------------------------------------------------------------------
# Nombres
# ------------------------------------------------------------------
def normalizar_nombre(texto: str) -> str:
    """Mayúsculas, sin tildes, sin signos y con espacios simples.

    Mantiene la Ñ como N, para que "Cañar" y "Canar" coincidan.
    """
    if texto is None or (isinstance(texto, float) and pd.isna(texto)):
        return ""
    sin_tildes = (
        unicodedata.normalize("NFKD", str(texto))
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    solo_letras = re.sub(r"[^A-Za-z0-9 ]+", " ", sin_tildes)
    return re.sub(r"\s+", " ", solo_letras).strip().upper()


def tabla_equivalencias() -> pd.DataFrame:
    """Tabla explícita nombre_variante -> provincia_id.

    Falla si una misma variante normalizada apunta a dos provincias.
    """
    filas = []
    for provincia_id, nombre, _, _ in PROVINCIAS:
        for variante in [nombre, *VARIANTES.get(provincia_id, [])]:
            filas.append(
                {
                    "nombre_variante": variante,
                    "nombre_normalizado": normalizar_nombre(variante),
                    "provincia_id": provincia_id,
                    "provincia": nombre,
                }
            )

    tabla = pd.DataFrame(filas).drop_duplicates(
        subset=["nombre_normalizado", "provincia_id"]
    )

    conflictos = tabla.groupby("nombre_normalizado")["provincia_id"].nunique()
    conflictos = conflictos[conflictos > 1]
    if not conflictos.empty:
        raise ValueError(
            "Variantes que apuntan a más de una provincia: "
            f"{conflictos.index.tolist()}"
        )

    return tabla.reset_index(drop=True)


def asignar_provincia_id(
    nombres: pd.Series,
    equivalencias: pd.DataFrame | None = None,
    permitir_desconocidos: bool = False,
) -> pd.Series:
    """Convierte nombres de provincia en ``provincia_id`` (coincidencia exacta).

    No hace coincidencias aproximadas. Si aparece un nombre que no está en la
    tabla de equivalencias, se detiene y lo informa, salvo que
    ``permitir_desconocidos=True``, en cuyo caso queda como faltante.
    """
    if equivalencias is None:
        equivalencias = tabla_equivalencias()

    mapa = dict(
        zip(equivalencias["nombre_normalizado"], equivalencias["provincia_id"])
    )
    normalizados = nombres.map(normalizar_nombre)
    ids = normalizados.map(mapa)

    desconocidos = sorted(set(nombres[ids.isna() & nombres.notna()]))
    if desconocidos and not permitir_desconocidos:
        raise ValueError(
            "Nombres de provincia no reconocidos: "
            f"{desconocidos}. Agrégalos a VARIANTES en src/territorio.py "
            "si corresponden a una provincia del catálogo."
        )

    return ids.astype("string")


# ------------------------------------------------------------------
# Construcción del catálogo y los límites
# ------------------------------------------------------------------
def sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def cargar_limites_originales(ruta: Path = RUTA_LIMITES_ORIGINAL) -> gpd.GeoDataFrame:
    if not ruta.exists():
        raise FileNotFoundError(
            f"No existe {ruta}. Descárgalo desde:\n{GEOBOUNDARIES['url_archivo']}"
        )

    huella = sha256_archivo(ruta)
    if huella != GEOBOUNDARIES["sha256"]:
        raise ValueError(
            "El archivo de límites no coincide con la versión fijada "
            f"(sha256 {huella}). Si se cambió de versión a propósito, "
            "actualiza GEOBOUNDARIES y documenta el cambio."
        )

    return gpd.read_file(ruta)


def construir_catalogo(
    limites_originales: gpd.GeoDataFrame,
) -> tuple[pd.DataFrame, gpd.GeoDataFrame]:
    """Devuelve (catalogo, limites) con provincia_id y nombres canónicos."""
    limites = limites_originales.copy()
    limites["provincia_id"] = asignar_provincia_id(limites["shapeName"])

    if limites["provincia_id"].duplicated().any():
        repetidas = limites.loc[
            limites["provincia_id"].duplicated(keep=False), "shapeName"
        ].tolist()
        raise ValueError(f"Polígonos repetidos para una provincia: {repetidas}")

    referencia = pd.DataFrame(
        PROVINCIAS, columns=["provincia_id", "provincia", "iso_3166_2", "region"]
    )

    faltantes = set(referencia["provincia_id"]) - set(limites["provincia_id"])
    if faltantes:
        raise ValueError(f"Provincias sin polígono: {sorted(faltantes)}")

    if limites.crs is None or limites.crs.to_string() != config.CRS_GEOGRAFICO:
        raise ValueError(f"CRS inesperado en los límites: {limites.crs}")

    if not limites.is_valid.all():
        raise ValueError("Hay geometrías inválidas en los límites.")

    # Superficie en km² con proyección de área equivalente.
    superficie = limites.to_crs(config.CRS_AREA).area / 1e6
    limites["superficie_km2"] = superficie.round(2)

    limites = (
        limites[["provincia_id", "shapeName", "superficie_km2", "geometry"]]
        .rename(columns={"shapeName": "nombre_fuente"})
        .merge(referencia, on="provincia_id", how="left", validate="one_to_one")
        .sort_values("provincia_id")
        .reset_index(drop=True)
    )

    catalogo = limites[
        [
            "provincia_id",
            "provincia",
            "iso_3166_2",
            "region",
            "superficie_km2",
            "nombre_fuente",
        ]
    ].copy()
    catalogo["es_insular"] = catalogo["region"].eq("Insular")
    catalogo["metodo_superficie"] = (
        f"Área planimétrica en {config.CRS_AREA} de los polígonos "
        f"{GEOBOUNDARIES['boundary_id']}; no es superficie oficial"
    )

    limites_salida = limites[
        ["provincia_id", "provincia", "region", "superficie_km2", "geometry"]
    ]

    validar_catalogo(catalogo, limites_salida)
    return catalogo, limites_salida


def validar_catalogo(catalogo: pd.DataFrame, limites: gpd.GeoDataFrame) -> None:
    """Comprobaciones de aceptación del catálogo territorial."""
    n = config.NUMERO_PROVINCIAS

    assert len(catalogo) == n, f"Se esperaban {n} provincias, hay {len(catalogo)}"
    assert catalogo["provincia_id"].is_unique
    assert catalogo["provincia"].is_unique
    assert catalogo["iso_3166_2"].is_unique
    assert catalogo["provincia_id"].str.fullmatch(r"\d{2}").all()
    assert catalogo["superficie_km2"].gt(0).all()
    assert catalogo["es_insular"].sum() == 1, "Galápagos debe estar una sola vez"
    assert (
        catalogo.loc[catalogo["provincia_id"].eq("20"), "provincia"].item()
        == "Galápagos"
    )

    # Los polígonos no deben solaparse de forma relevante (> 0,01 km²).
    proyectados = limites.to_crs(config.CRS_AREA)
    pares = gpd.sjoin(
        proyectados, proyectados, predicate="intersects", how="inner"
    )
    pares = pares[pares["provincia_id_left"] < pares["provincia_id_right"]]
    for _, fila in pares.iterrows():
        a = proyectados.loc[
            proyectados["provincia_id"].eq(fila["provincia_id_left"]), "geometry"
        ].item()
        b = proyectados.loc[
            proyectados["provincia_id"].eq(fila["provincia_id_right"]), "geometry"
        ].item()
        solape_km2 = a.intersection(b).area / 1e6
        assert solape_km2 < 0.01, (
            f"Solape de {solape_km2:.3f} km² entre "
            f"{fila['provincia_id_left']} y {fila['provincia_id_right']}"
        )


def inventario_fuentes(ruta_original: Path = RUTA_LIMITES_ORIGINAL) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                **GEOBOUNDARIES,
                "archivo_local": ruta_original.relative_to(config.RAIZ).as_posix(),
                "tamano_bytes": ruta_original.stat().st_size,
                "sha256_verificado": sha256_archivo(ruta_original),
                "fecha_generacion_catalogo": date.today().isoformat(),
                "crs": config.CRS_GEOGRAFICO,
            }
        ]
    )


def generar_productos() -> None:
    limites_originales = cargar_limites_originales()
    catalogo, limites = construir_catalogo(limites_originales)

    config.DATA_REFERENCE.mkdir(parents=True, exist_ok=True)
    config.DATA_METADATA.mkdir(parents=True, exist_ok=True)

    catalogo.to_csv(RUTA_CATALOGO, index=False, encoding="utf-8")
    limites.to_file(RUTA_LIMITES, driver="GeoJSON")
    tabla_equivalencias().to_csv(RUTA_EQUIVALENCIAS, index=False, encoding="utf-8")
    inventario_fuentes().to_csv(RUTA_FUENTES, index=False, encoding="utf-8")

    print(f"Provincias en el catálogo: {len(catalogo)}")
    print(f"Superficie total: {catalogo['superficie_km2'].sum():,.0f} km²")
    for ruta in (RUTA_CATALOGO, RUTA_LIMITES, RUTA_EQUIVALENCIAS, RUTA_FUENTES):
        print("Escrito:", ruta.relative_to(config.RAIZ))


def leer_catalogo() -> pd.DataFrame:
    """Lee el catálogo conservando provincia_id como texto ("01", ...)."""
    return pd.read_csv(RUTA_CATALOGO, dtype={"provincia_id": "string"})


def leer_limites() -> gpd.GeoDataFrame:
    limites = gpd.read_file(RUTA_LIMITES)
    limites["provincia_id"] = limites["provincia_id"].astype("string")
    return limites


if __name__ == "__main__":
    generar_productos()
