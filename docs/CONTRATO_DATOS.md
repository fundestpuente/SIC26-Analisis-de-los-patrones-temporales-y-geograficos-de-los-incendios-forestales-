# Contrato de datos del proyecto

Versión 0.3 (borrador para revisión del equipo) · 2026-12-03 · Mantiene: integración

Este documento define **cómo debe venir cada entrega** para que integración
pueda unirla a la base nacional sin adivinar columnas, unidades ni
significados. Las secciones marcadas como **propuesta** todavía deben ser
confirmadas por la persona responsable de esa entrega; si su tabla ya tiene
otro esquema, se conversa y se crea un adaptador, no se renombra su archivo.

Todas las rutas son relativas a la raíz del repositorio (el equivalente a
`incendios_ecuador/` en las guías de responsables).

---

## 1. Reglas comunes para todas las entregas

### 1.1 Claves

| Columna | Tipo | Regla |
| --- | --- | --- |
| `provincia_id` | texto de 2 dígitos | Código INEC del catálogo `data/reference/catalogo_provincias.csv` (`"01"` … `"24"`). Conservar el cero inicial. |
| `provincia` | texto | Nombre canónico del catálogo. |
| `anio` | entero | 2016 a 2025. |
| `mes` | entero | 1 a 12. |

- Período común: **enero 2016 a diciembre 2025**, 120 meses.
- Panel completo: 24 provincias × 120 meses = **2.880 claves**. Galápagos
  (`"20"`) se incluye siempre.
- **Una sola fila por clave.** Si una fuente tiene varias categorías
  (documentos, coberturas, sensores), se entrega en una tabla aparte o
  agregada de forma explícita antes de entregarla.
- Las fechas de los satélites se asignan al mes según su **fecha UTC**.
- Si una tabla trae solo nombres de provincia, integración los convierte con
  `src/territorio.py` (`asignar_provincia_id`). Un nombre desconocido detiene
  el proceso; no se hacen coincidencias aproximadas.
- Límites provinciales: usar `data/reference/limites_provincias.geojson`. No
  descargar otra geometría por cuenta propia.

### 1.2 Formato

- CSV en UTF-8, separador coma, **punto decimal**, sin separador de miles.
- Fechas en formato ISO (`2024-11-03`, `2024-11-03T18:30:00Z`).
- La **unidad va en el nombre** de la columna: `_mm`, `_ha`, `_km2`, `_c`
  (°C), `_pct` (0–100), `_ms` (m/s), `_n` (conteo).
- Nombres de columnas en minúsculas, sin tildes ni espacios.

### 1.3 Cero y faltante

| Situación | Cómo se guarda |
| --- | --- |
| Se observó y el fenómeno no ocurrió | `0` |
| No hay observación válida, no hay archivo o no se pudo calcular | celda **vacía** |
| No aplica (por ejemplo, antecedente de un mes sin datos) | celda **vacía** |

**Nunca rellenar faltantes con cero.** Un cero necesita evidencia de que
hubo observación válida.

### 1.4 Columnas de calidad

Cada entrega con datos espaciales incluye su cobertura:

| Columna | Significado |
| --- | --- |
| `area_observable_km2` | Superficie de la provincia con datos válidos para el mes. |
| `porcentaje_area_observable` | 100 × área observable / `superficie_km2` del catálogo. Rango 0–100. |
| `estado_observacion` | `completo`, `parcial` o `sin_datos`, según la regla documentada en el informe de calidad de cada responsable. |

Cada responsable puede entregar estas columnas sin prefijo. **Integración
agrega el prefijo de la fuente** (`lluvia_`, `modis_`, `clima_`) al unir,
para no confundir la cobertura de una fuente con la de otra.

### 1.5 Documentación obligatoria de cada entrega

1. Inventario de descargas en `data/metadata/<fuente>_descargas.csv`:
   producto, versión, URL o colección, período, fecha de descarga, archivo,
   tamaño y SHA-256.
2. Informe de calidad en `reports/<modulo>/`: reglas, faltantes, decisiones
   y limitaciones.
3. Código que regenera la tabla (`src/<modulo>.py` y/o notebook) usando
   rutas relativas, sin rutas personales de Drive o Windows.

---

## 2. Entregas que recibe integración

### E1. Detecciones FIRMS por provincia y mes (**propuesta**)

- Archivo: `data/processed/firms_provincia_mes.csv`
- Responsable: equipo FIRMS (**por confirmar**)
- Clave: `provincia_id`, `anio`, `mes`

| Columna | Tipo | Unidad | Descripción |
| --- | --- | --- | --- |
| `firms_detecciones_n` | entero | detecciones | Detecciones que pasan el filtro acordado. |
| `firms_dias_con_deteccion_n` | entero | días | Días UTC distintos con al menos una detección en la provincia. |
| `firms_sensor` | texto | — | Ejemplo: `VIIRS S-NPP 375 m`. Un solo sensor en todo el período. |
| `firms_filtro` | texto | — | Ejemplo: `type=0; confidence in (n,h)`. |

Entregas complementarias:

- `data/processed/firms_fechas_provincia.csv` con `provincia_id`, `fecha_utc`
  (una fila por provincia y día con detección). Es **necesaria** para contar
  los días con detección a nivel nacional sin sumar días repetidos.
- `data/processed/firms_sin_asignacion_mes.csv` con `anio`, `mes`,
  `firms_detecciones_n` de los puntos que no caen en ninguna provincia. No se
  eliminan sin informe.

Notas:

- Una detección **no es un incendio**. No renombrar a «incendios».
- Cero es válido: FIRMS tiene cobertura global diaria.
- Hoy el repositorio tiene solo VIIRS S-NPP 2024 y un análisis multianual con
  NOAA-20 (J1) desde 2018. Para 2016–2025 se necesita **un sensor disponible
  en todo el período** (S-NPP está desde 2012); no mezclar sensores sin
  documentarlo.

### E2. Superficie quemada mensual por provincia (**propuesta**)

- Archivo: `data/processed/area_quemada_provincia_mes.csv`
- Responsable: equipo de superficie quemada (**por confirmar**)
- Fuente sugerida en la guía: MODIS MCD64A1 colección 6.1 (500 m)
- Clave: `provincia_id`, `anio`, `mes`

| Columna | Tipo | Unidad | Descripción |
| --- | --- | --- | --- |
| `area_quemada_ha` | decimal | ha | Superficie detectada como quemada en el mes. |
| `area_observable_km2` | decimal | km² | Ver 1.4. |
| `porcentaje_area_observable` | decimal | % | Ver 1.4. |
| `estado_observacion` | texto | — | Ver 1.4. |
| `fuente`, `version` | texto | — | Ejemplo: `MODIS MCD64A1`, `061`. |

Notas: superficie quemada no equivale a bosque quemado. Si se desagrega por
cobertura del suelo, va en la entrega E7.

### E3. Superficie quemada única anual por provincia (**propuesta**)

- Archivo: `data/processed/area_quemada_unica_anual_provincia.csv`
- Responsable: equipo de superficie quemada
- Clave: `provincia_id`, `anio`

| Columna | Tipo | Unidad | Descripción |
| --- | --- | --- | --- |
| `area_quemada_unica_ha` | decimal | ha | Área distinta quemada al menos una vez en el año (cada píxel cuenta una vez). |
| `area_observable_km2`, `porcentaje_area_observable`, `estado_observacion` | | | Ver 1.4, para el año. |

No se puede reemplazar por la suma de los 12 meses: un mismo lugar puede
quemarse más de una vez.

### E4. Temperatura, humedad y viento (**propuesta**)

- Archivo: `data/processed/clima_provincia_mes.csv`
- Responsable: María Fernanda
- Fuente sugerida en la guía: ERA5-Land
- Clave: `provincia_id`, `anio`, `mes`

| Columna | Tipo | Unidad | Descripción |
| --- | --- | --- | --- |
| `temperatura_media_c` | decimal | °C | Promedio espacial del mes. |
| `humedad_relativa_pct` | decimal | % | Promedio espacial del mes; indicar cómo se calculó (por ejemplo, desde punto de rocío). |
| `viento_velocidad_ms` | decimal | m/s | Calculado desde las componentes u y v **antes** de promediar. |
| `area_observable_km2`, `porcentaje_area_observable`, `estado_observacion` | | | Ver 1.4. |
| `fuente`, `version` | texto | — | |

Los valores representan el territorio provincial (promedio ponderado por
área), no un punto ni una estación.

**Estado (2026-12-03): recibida y válida mediante adaptador.** El archivo
original `data/processed/graphs/clima_provincia_mes.csv` (metodología
`ERA5LAND_V1`) no se modifica; `adaptar_clima_era5` en
`src/pipeline_clima.py` traduce:

| Archivo original | Contrato |
| --- | --- |
| `humedad_relativa_media_pct` | `humedad_relativa_pct` |
| `viento_velocidad_media_ms` | `viento_velocidad_ms` |
| `metodologia_id` | `version` |
| `porcentaje_area_observable` entre 100 y 100,5 | 100 (redondeo de bordes) |

Comprobación cruzada: los promedios nacionales mensuales y anuales que
calcula integración coinciden exactamente con
`data/processed/graphs/clima_nacional_mes.csv` y `clima_nacional_anio.csv`.

Observación para la responsable: Orellana (3,5–47 %), Pastaza (9–63 %) y
Sucumbíos (15–63 %) tienen cobertura muy baja. Una causa posible, no
comprobada, es la exclusión de horas con humedad relativa calculada > 100 %
en aire saturado, combinada con la exigencia de todas las horas válidas del
mes; si es así, la humedad de esas provincias estaría sesgada hacia abajo.

### E5. Lluvia y antecedentes (definida en `README_01_LLUVIAS`)

- Archivos: `data/processed/lluvia_provincia_mes.csv` (2.880 filas) y
  `data/processed/lluvia_nacional_mes.csv` (120 filas, control)
- Responsable: responsable de lluvias
- Fuente: CHIRPS v2.0 Final diario
- Clave: `provincia_id`, `anio`, `mes`

| Columna | Unidad | Descripción |
| --- | --- | --- |
| `lluvia_mes_mm` | mm | Promedio provincial del acumulado del mes. |
| `lluvia_mes_previo_mm` | mm | Mes calendario anterior. |
| `lluvia_2meses_previos_mm` | mm | Suma de los dos meses anteriores, sin el actual. |
| `dias_esperados`, `dias_disponibles` | días | Control temporal. |
| `area_observable_km2`, `porcentaje_area_observable`, `estado_observacion` | | Ver 1.4. |
| `antecedentes_completos` | `true`/`false` | Si los meses previos cumplen la regla de calidad. |
| `fuente`, `version` | | `CHIRPS`, `v2.0 Final`. |

### E6. Referencia oficial SNGR (definida en `README_02_CONTRASTE_OFICIAL`)

- Archivos: `data/reference/sngr_serie_canonica.csv`,
  `data/reference/sngr_cobertura.csv`, `data/processed/sngr_contraste.csv`
- Responsable: responsable de contraste oficial
- Formato largo: una fila por indicador, territorio y período de un documento.

Reglas para integración:

- **No se une al panel provincia × mes.** Solo se compara con un resumen
  que tenga el mismo territorio y el mismo período.
- No se copia un total anual en los 12 meses ni se reparte un total nacional
  entre provincias.
- Para observaciones nacionales, `provincia_id` y `provincia` van vacíos.

### E7. Superficie quemada por cobertura del suelo (opcional)

- Archivo: `data/processed/cobertura_quemada_provincia_mes.csv`
- Responsable: por asignar
- Clave: `provincia_id`, `anio`, `mes`, `cobertura`

Tiene una fila por cobertura, por eso **no se une directamente** al panel;
se agrega o se pivota de forma explícita. Si no llega, el análisis central
sigue funcionando y no se clasifica todo el fuego como forestal.

---

## 3. Productos que entrega integración

| Archivo | Filas esperadas | Contenido |
| --- | --- | --- |
| `data/processed/panel_clima_incendios.csv` | 2.880 | Malla maestra + E1, E2, E4, E5 unidas 1 a 1, con columnas de calidad prefijadas por fuente. |
| `data/processed/resumen_nacional_mes.csv` | 120 | Variables nacionales por mes, provincias con datos válidos, cobertura y estado. |
| `data/processed/resumen_nacional_anio.csv` | 10 | Igual, por año; incluye E3. |
| `data/metadata/diccionario_panel.csv` | — | Campo, definición, unidad, fuente, agregación, significado del faltante. |
| `reports/integracion/calidad_panel.md` | — | Completitud por fuente, provincia y año; claves no reconocidas. |

## 4. Reglas de agregación nacional

| Variable | Regla |
| --- | --- |
| Detecciones FIRMS | Suma de provincias con el mismo sensor y filtro; los puntos sin asignación se informan aparte. |
| Días con detección | Días únicos a partir de `firms_fechas_provincia.csv`. **No sumar** días provinciales. |
| Hectáreas mensuales | Suma de provincias; si falta alguna, se marca como total observado parcial. |
| Área única anual | Desde E3; no se deduce sumando meses. |
| Suma de áreas mensuales | Métrica distinta, etiquetada «suma de áreas mensuales». |
| Lluvia, temperatura, humedad, viento | Promedio ponderado por área observable. No sumar milímetros ni promediar 24 valores sin pesos. |
| Temperatura, humedad, viento anuales | Promedio de los 12 meses ponderado por días × área observable (equivale a promediar todas las horas-área). |
| Cobertura nacional | Desde superficies observables y de referencia, no promediando porcentajes. |
| Lluvia anual | Suma de acumulados mensuales completos; año incompleto identificado. |

## 5. Cómo entregar

1. Trabajar en una rama propia (`feature/lluvias-chirps`,
   `feature/contraste-oficial`, etc.) creada desde `main` actualizado.
2. Partir de la plantilla vacía de `docs/plantillas/` (mismo nombre de
   archivo que la entrega) para respetar columnas y orden.
3. Guardar la tabla en la ruta del contrato y comprobarla con:
   ```bash
   python -m src.pipeline_clima
   ```
   El comando indica si la entrega es válida o qué errores tiene.
4. Antes de abrir el Pull Request, comprobar:
   - [ ] Claves únicas y dentro del período 2016–2025.
   - [ ] Las 24 provincias presentes, con `provincia_id` como texto.
   - [ ] Unidades en el nombre de las columnas.
   - [ ] Faltantes vacíos, no ceros.
   - [ ] Inventario e informe de calidad incluidos.
   - [ ] El código regenera la tabla desde cero.
5. En el Pull Request, indicar período, provincias cubiertas, faltantes y
   comprobaciones realizadas.
6. Avisar a integración; si el esquema difiere de este contrato, se acuerda
   un adaptador en lugar de modificar la tabla original.

## 6. Decisiones pendientes del equipo

| Tema | Pregunta | Afecta a |
| --- | --- | --- |
| Responsables | ¿Quién entrega FIRMS 2016–2025 (E1) y superficie quemada MODIS (E2, E3)? | Integración |
| Sensor FIRMS | ¿VIIRS S-NPP para todo el período? | E1 |
| Regla de cobertura | ¿Desde qué `porcentaje_area_observable` un mes cuenta como `completo`? Debe fijarse **antes** de calcular asociaciones. | E2, E4, E5 |
| Datos en Git | ¿Qué CSV procesados se suben al repositorio y dónde se guardan los archivos pesados? | Todos |
| Versión anterior | ¿Existe otra copia con `src/pipeline.py`, `src/official.py`, `sngr_mensual.csv`? | Integración, contraste |

## 7. Historial

| Versión | Fecha | Cambio |
| --- | --- | --- |
| 0.1 | 2026-12-03 | Primer borrador: reglas comunes, entregas E1–E7, productos y agregación. |
| 0.2 | 2026-12-03 | Plantillas en `docs/plantillas/` y validación con `python -m src.pipeline_clima`. |
| 0.3 | 2026-12-03 | E4 recibida con adaptador; regla anual de clima ponderada por días × área observable. |
