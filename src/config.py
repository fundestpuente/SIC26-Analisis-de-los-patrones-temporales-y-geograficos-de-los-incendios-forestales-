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
# Estilo de gráficos
# ------------------------------------------------------------------
AZUL_PRINCIPAL = "#0924A5"
