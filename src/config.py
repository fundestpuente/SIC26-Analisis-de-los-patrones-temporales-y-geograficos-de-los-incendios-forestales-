"""Configuración común del proyecto.

Todas las rutas son relativas a la raíz del repositorio, que cumple el papel
de ``incendios_ecuador/`` en las guías de responsables.
"""

from pathlib import Path

# ------------------------------------------------------------------
# Rutas
# ------------------------------------------------------------------
RAIZ = Path(__file__).resolve().parents[1]

DATA = RAIZ / "data"
DATA_RAW = DATA / "raw"
DATA_PROCESSED = DATA / "processed"
DATA_REFERENCE = DATA / "reference"
DATA_METADATA = DATA / "metadata"

REPORTS = RAIZ / "reports"
GRAPHS = RAIZ / "graphs"

# ------------------------------------------------------------------
# Período de análisis acordado (incluye ambos extremos)
# ------------------------------------------------------------------
ANIO_INICIO = 2016
ANIO_FIN = 2025
MESES_POR_ANIO = 12

# ------------------------------------------------------------------
# Territorio
# ------------------------------------------------------------------
NUMERO_PROVINCIAS = 24

# Proyección de área equivalente usada para superficies (la misma del
# notebook principal, para que las densidades sean comparables).
CRS_GEOGRAFICO = "EPSG:4326"
CRS_AREA = "EPSG:6933"

# ------------------------------------------------------------------
# Regla de cobertura (contrato, sección 6: decisión pendiente del equipo)
# ------------------------------------------------------------------
# Porcentaje mínimo de área observable para que un mes provincial entre en
# los resúmenes nacionales. None = regla todavía no acordada: se usan todos
# los meses con dato (ponderados por su área observable) y los resúmenes
# lo indican en la columna "regla_cobertura".
COBERTURA_MINIMA_PCT: float | None = None

# ------------------------------------------------------------------
# Estilo de gráficos
# ------------------------------------------------------------------
AZUL_PRINCIPAL = "#0924A5"
