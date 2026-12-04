# Análisis de los patrones temporales y geográficos de los incendios forestales en el Ecuador

Exploración y visualización de datos para apoyar la planificación preventiva y la gestión territorial.

Curso: Samsung Innovation Campus – Módulo de Python (Ecuador 2026)
Sección: EC-B

---

## 👥 Integrantes del Grupo

- María Fernanda Santillán
- Marvin Francisco Jiménez
- Ivan Fierro
- Marisabel Condo
- Lizeth Guerrero

---

## 📝 Descripción del Proyecto

Este proyecto utiliza Python para analizar la distribución temporal y geográfica de los incendios forestales en Ecuador entre **2016 y 2025**, en las **24 provincias, incluida Galápagos**. Combina detecciones satelitales de focos de calor, superficie quemada, lluvia y clima con los reportes oficiales de incendios.

Se busca identificar los meses con mayor concentración de registros, comparar las provincias según su frecuencia y superficie afectada, y explorar los cambios históricos mediante gráficos y mapas. El mismo análisis funciona para todo el país o para cualquier provincia; **Loja** es el caso de demostración.

### Fuentes de datos

| Tema | Fuente | Enlace |
| --- | --- | --- |
| Detecciones de focos de calor | NASA FIRMS (VIIRS) | https://firms.modaps.eosdis.nasa.gov/ |
| Superficie quemada | MODIS MCD64A1 | https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD64A1 |
| Lluvia | CHIRPS v2.0 | https://developers.google.com/earth-engine/datasets/catalog/UCSB-CHG_CHIRPS_DAILY |
| Temperatura, humedad y viento | ERA5-Land (Copernicus/ECMWF) | https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_HOURLY |
| Registro oficial de incendios | Secretaría Nacional de Gestión de Riesgos | https://www.gestionderiesgos.gob.ec/informes-de-situacion-actual-por-eventos-adversos-ecuador/ |
| Límites provinciales | geoBoundaries ECU ADM1 (2011) | https://www.geoboundaries.org/ |

> **Cómo leer los resultados.** Una detección FIRMS es una observación satelital de calor, no un incendio confirmado. La superficie quemada no equivale necesariamente a bosque. Las relaciones con lluvia y clima son descriptivas: no demuestran causas.

---

## ⚙️ Instrucciones de Instalación y Ejecución

### Requisitos

- Python 3.13 o superior (probado con 3.14)
- Librerías: incluidas en `requirements.txt`
- Jupyter Notebook o VS Code con la extensión de Jupyter

### 🪜 Instalación

1. Clonar el repositorio y entrar en la carpeta:
   ```bash
   git clone https://github.com/fundestpuente/SIC26-Analisis-de-los-patrones-temporales-y-geograficos-de-los-incendios-forestales-.git
   cd SIC26-Analisis-de-los-patrones-temporales-y-geograficos-de-los-incendios-forestales-
   ```

2. Crear un entorno virtual e instalar las dependencias:
   ```bash
   python -m venv .venv
   source .venv/bin/activate      # En Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

### 🪜 Ejecución

Todos los comandos se ejecutan desde la raíz del repositorio.

1. **Revisar las entregas del equipo.** Indica cuáles están válidas, cuáles faltan y qué errores tienen:
   ```bash
   python -m src.pipeline_clima
   ```

2. **Construir la base nacional.** Genera el panel provincia × mes, los resúmenes nacionales, el diccionario de datos y el informe de calidad (`reports/integracion/calidad_panel.md`):
   ```bash
   python -m src.pipeline_clima --generar
   ```

3. **Generar los gráficos de un territorio.** Acepta `Ecuador`, `todas`, el nombre de una provincia o su código:
   ```bash
   python -m src.climate_analysis --territorio Loja
   python -m src.climate_analysis --territorio Ecuador --desde 2018 --hasta 2025
   python -m src.climate_analysis --territorio todas
   ```
   Los gráficos se guardan en `graphs/nacional/`, `graphs/provincias/<Provincia>/` o `graphs/provincias/comparacion/`, cada uno con una tabla CSV de sus datos. Las secciones sin datos se omiten con un mensaje.

4. **Ver el análisis en el notebook.** Abre `notebooks/analisis_nacional_territorial.ipynb` y cambia el territorio en la celda **Parámetros**:
   ```python
   TERRITORIO = "Loja"
   ```

5. **Ejecutar las pruebas** (opcional):
   ```bash
   python -m pytest
   ```

### Otros notebooks y scripts

| Archivo | Contenido | Entorno |
| --- | --- | --- |
| `main.ipynb` | Exploración de las detecciones FIRMS 2024, análisis multianual y registro SNGR 2010–2023 | Google Colab |
| `src/CalorVientosHumedad.py` | Descarga y procesamiento de temperatura, humedad y viento desde ERA5-Land | Google Colab + Earth Engine (cuenta propia) |

---

## 📂 Estructura del Código

```text
.
├── data/
│   ├── raw/                     # Datos originales (FIRMS 2024, límites provinciales)
│   ├── reference/               # Catálogo de provincias, límites y equivalencias de nombres
│   ├── metadata/                # Inventarios de descargas, metodologías y diccionarios
│   └── processed/               # Entregas de cada módulo y productos de integración
├── docs/
│   ├── CONTRATO_DATOS.md        # Formato acordado para las entregas
│   ├── plantillas/              # CSV vacíos con las columnas de cada entrega
│   └── responsables/            # Guías de trabajo de cada responsable
├── graphs/                      # Gráficos generados (clima, nacional, provincias)
├── notebooks/
│   └── analisis_nacional_territorial.ipynb
├── reports/                     # Informes de calidad y hallazgos por módulo
├── src/
│   ├── config.py                # Rutas, período y parámetros comunes
│   ├── territorio.py            # Catálogo de provincias y conversión de nombres
│   ├── pipeline_clima.py        # Validación y unión de las entregas
│   ├── resumen_nacional.py      # Reglas de agregación nacional
│   ├── climate_analysis.py      # Selector de territorio y gráficos
│   └── CalorVientosHumedad.py   # Procesamiento climático ERA5-Land
├── tests/                       # Pruebas automáticas
├── main.ipynb                   # Notebook exploratorio inicial
├── requirements.txt
└── README.md
```

---

## 🤝 Cómo entregar datos al proyecto

1. Leer [`docs/CONTRATO_DATOS.md`](docs/CONTRATO_DATOS.md) y partir de la plantilla de `docs/plantillas/`.
2. Usar `provincia_id` del catálogo (`data/reference/catalogo_provincias.csv`) como texto: `"01"`, `"11"` para Loja, `"20"` para Galápagos.
3. Guardar la tabla en la ruta indicada en el contrato y comprobarla con `python -m src.pipeline_clima`.
4. Subirla en una rama propia y avisar a integración. Si el formato es distinto, se acuerda un adaptador; no hace falta rehacer el trabajo.

---

## ✅ Herramientas Implementadas

- Lenguaje: Python 3.13+
- Librerías principales: pandas, numpy, geopandas, matplotlib, seaborn
- Datos satelitales y climáticos: Google Earth Engine
- Pruebas: pytest
- Otras herramientas: Jupyter Notebook / VS Code, Google Colab, Git + GitHub

---

## 🌱 Impacto del Proyecto

El proyecto busca generar información comprensible sobre las temporadas y los territorios con mayor concentración de incendios reportados y afectación registrada.

Sus resultados pueden apoyar a cuerpos de bomberos, gobiernos locales, administradores de áreas de conservación y empresas con actividades rurales en la planificación de campañas preventivas, la revisión de zonas prioritarias y la preparación de recursos.

El alcance es descriptivo: ofrece evidencia histórica para apoyar decisiones, pero no predice incendios ni atribuye sus causas.
