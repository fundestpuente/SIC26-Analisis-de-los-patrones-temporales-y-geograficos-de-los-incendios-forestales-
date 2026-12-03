# Responsable de integración: base nacional y selección territorial

## 1. Tu encargo

Debes unir las entregas del equipo en una **base analítica nacional de Ecuador para enero de 2016 a diciembre de 2025**, crear los resúmenes del país por año y mes, y permitir que el mismo análisis funcione al seleccionar cualquier provincia. **Loja será el caso de demostración**, obtenido mediante un filtro de la base nacional, sin duplicar el proyecto ni construir un análisis exclusivo para esa provincia.

Este trabajo no implica volver a descargar FIRMS ni reprocesar superficie quemada por tu cuenta. Debes acordar sus interfaces con quienes ya los están trabajando. María Fernanda entregará temperatura, humedad y viento; otra persona entregará lluvia y otra el contraste oficial. Cobertura del suelo se conectará únicamente si existe una entrega compatible; su ausencia no debe impedir el análisis central ni hacer que se clasifique automáticamente todo fuego como forestal.

El resultado debe mostrar qué información aportan los datos para orientar vigilancia, preparación de recursos y revisión de zonas recurrentes, sin prometer predicción de incendios ni atribuir causas que el análisis no demuestra.

## 2. Qué significa «base nacional» en este proyecto

Son dos capas relacionadas, no una tabla con todas las escalas mezcladas:

1. **Panel provincial mensual:** `data/processed/panel_clima_incendios.csv`, con una fila por provincia, año y mes: 24 provincias × 120 meses = **2.880 claves esperadas**. Incluye Galápagos. Los faltantes permanecen identificados; no se exige inventar datos válidos para todas las filas.
2. **Resúmenes nacionales:** `data/processed/resumen_nacional_mes.csv` y `data/processed/resumen_nacional_anio.csv`, con 120 meses y 10 años respectivamente. Las variables se agregan con reglas adecuadas a sus unidades y cobertura.

La **base oficial de referencia SNGR** permanece separada porque puede tener períodos anuales, temporadas o cortes parciales. Solo se une a un resumen con el mismo territorio y período cuando existe correspondencia válida. No copies un total anual en los doce meses del panel.

## 3. Paso 1: revisar lo existente y fijar un contrato común

1. Revisa el repositorio compartido, su README, `src/config.py`, `src/pipeline.py`, `src/demo_cliente.py` si está presente, `src/official.py` y los notebooks antes de crear rutas nuevas.
2. En la copia anterior revisada para preparar esta guía, el módulo de demostración ya trabajaba con 2016–2025, mientras que `config.py` conservaba 2013 como año inicial. Comprueba la versión actual y unifica la configuración de esta ampliación en 2016–2025, sin borrar resultados históricos de otros períodos.
3. Revisa también la restricción territorial anterior a Ecuador continental. El nuevo flujo debe conservar Galápagos, documentar los registros fuera de los límites y dejar explícito cuándo un gráfico representa solo el continente.
4. Formaliza el contrato de entrada en `docs/CONTRATO_DATOS.md`: claves, columnas, unidades, cobertura, nombres de archivo, definición del cero, faltantes y responsable de cada entrega. Los archivos de este README son nombres de integración acordados por implementar; verifica cuáles ya existen.
5. No renombres archivos de otras personas sin coordinarlo. Si su entrega tiene otro esquema, crea un adaptador documentado y conserva el original.

## 4. Paso 2: crear el catálogo territorial compartido

Entrega `data/reference/catalogo_provincias.csv` y `data/reference/limites_provincias.geojson` a todos los responsables. El catálogo tendrá `provincia_id`, `provincia` y superficie provincial de referencia con su unidad y método. El identificador será texto y conservará ceros iniciales cuando los tenga. No lo derives del orden de filas. Registra fuente, fecha, versión, sistema de coordenadas y correspondencia con los límites usados por las entregas existentes.

Prioriza los límites que ya se usaron en el proyecto y verifica que tengan 24 provincias sin solapamientos relevantes. El proyecto anterior utilizaba geoBoundaries; si necesitas recuperar esa fuente, su página pública es https://www.geoboundaries.org/ y su documentación de acceso está en https://www.geoboundaries.org/api.html. Recupera el recurso de Ecuador ADM1 y fija la versión exacta en el inventario; no dejes una descarga cambiante sin identificar.

Normaliza las variantes de nombres con una tabla explícita, por ejemplo cuando una entrega abrevie Santo Domingo de los Tsáchilas. No hagas coincidencias aproximadas silenciosas. Comprueba Galápagos, geometrías inválidas y provincias sin datos. Todas las rutas se interpretan desde `incendios_ecuador/`.

## 5. Paso 3: recibir y validar cada entrega

| Entrada | Responsable | Uso y condición |
| --- | --- | --- |
| `data/processed/firms_provincia_mes.csv` o adaptador de la tabla existente | Equipo FIRMS | Detecciones y días con detección, sin reinterpretarlos como eventos. Conservar sensor y filtros del equipo. |
| `data/processed/area_quemada_provincia_mes.csv` | Equipo de superficie quemada | Hectáreas mensuales y observabilidad, con definición de calidad y período. |
| Resumen provincial anual de superficie única, nombre a registrar en el contrato | Equipo de superficie quemada | Área distinta quemada al menos una vez en el año; necesaria para esa métrica anual. |
| `data/processed/clima_provincia_mes.csv` | María Fernanda | Temperatura, humedad y viento provinciales mensuales con unidades y cobertura. |
| `data/processed/lluvia_provincia_mes.csv` | Responsable de lluvias | Lluvia actual y antecedentes, incluyendo controles de cobertura. |
| `data/reference/sngr_serie_canonica.csv` y `sngr_cobertura.csv` | Responsable de contraste | Referencia independiente a la escala real de cada reporte. |
| `data/processed/cobertura_quemada_provincia_mes.csv`, si se entrega | Responsable de cobertura que asigne el equipo | Desagregación por cobertura previa, sin impedir el flujo si aún no está lista. |

Para cada entrada, revisa fechas, duplicados de claves, nombres territoriales, valores imposibles y unidades antes de unir. No aceptes que se repitan filas porque una tabla tiene varios documentos o categorías de cobertura. Estas categorías necesitan una tabla separada o una agregación explícita antes de la unión.

En temperatura, humedad y viento fija en el contrato si la temperatura está en °C, humedad en porcentaje y viento en m/s. Confirma que el viento se calculó desde sus componentes antes del promedio, y que los resúmenes representan territorio provincial y no un solo punto. No cambies la metodología de María Fernanda sin registrarlo y coordinarlo.

Los archivos MODIS anuales multibanda son insumos del equipo de superficie, no una razón para que tú vuelvas a calcular su producto. Recibe su tabla validada y metadatos; informa faltantes de interfaz de manera concreta.

## 6. Paso 4: construir el panel sin perder meses

1. Crea primero la malla de 24 provincias y los 120 meses; esa será la estructura maestra.
2. Une cada entrada con cardinalidad uno a uno por `provincia_id`, `anio` y `mes`; conserva `provincia` desde el catálogo. Si una entrada trae solo nombres, usa la correspondencia validada.
3. Una clave repetida debe detener esa unión y producir un informe de duplicados. No elimines arbitrariamente la primera o última fila.
4. Mantén columnas de calidad por fuente. Antes de unir, asigna prefijos claros para no confundir observabilidad de lluvia con la de MODIS.
5. Conserva filas con datos incompletos. Un mes sin archivo o sin observación válida es faltante; un cero exige evidencia de observación válida sin el fenómeno registrado.
6. Guarda el panel, el diccionario `data/metadata/diccionario_panel.csv` y el informe `reports/integracion/calidad_panel.md`, con completitud por fuente, provincia y año y claves no reconocidas.
7. Define y registra una regla explícita de cobertura aceptable para cada análisis antes de calcular asociaciones. No basta con que haya un número. Si no se ha acordado la regla, conserva los datos y marca el análisis como pendiente; no elijas silenciosamente un umbral para mejorar el resultado.

El diccionario debe registrar campo, definición, unidad, fuente, método de agregación, significado del faltante y transformaciones. El panel debe permitir rastrear qué archivos y versión produjeron cada variable mediante sus inventarios.

## 7. Paso 5: construir los resultados nacionales correctamente

| Variable | Regla de agregación |
| --- | --- |
| Detecciones FIRMS | Sumar las provincias con el mismo sensor y filtro. Conciliar con el equipo los registros fuera de límites o sin asignación; no eliminarlos sin informe. |
| Días con detección | Unir fechas y contar días únicos para el país. No sumar días provinciales, porque un día puede repetirse en varias provincias. Si solo existe el conteo provincial, no calcular el nacional hasta recibir las fechas necesarias. |
| Hectáreas quemadas mensuales | Sumar áreas provinciales sin solapamiento, conservando cobertura y posibles faltantes. Si hay provincias sin observación, mostrar un total observado parcial y su alcance, no un total nacional completo. |
| Área única anual | Utilizar el producto anual que cuenta cada superficie una sola vez. No deducirla sumando los doce meses si existe la posibilidad de quemas repetidas. |
| Suma anual de hectáreas mensuales | Puede calcularse como una métrica distinta, etiquetada «suma de áreas mensuales»; no llamarla superficie única anual. |
| Lluvia, temperatura, humedad y viento | Promedio espacial ponderado por áreas válidas bajo la misma definición de cada producto. No sumar milímetros ni promediar las 24 provincias sin pesos. |
| Cobertura nacional | Calcular desde superficies observables y de referencia; no promediar porcentajes provinciales sin ponderación. |

En `resumen_nacional_mes.csv`, conserva año, mes, variables, provincias con información válida, áreas observables y estado de completitud. No uses una suma que transforme automáticamente todos los faltantes en cero. Si la cobertura cambia entre años, adviértelo en el gráfico y revisa la comparabilidad antes de interpretar cambios.

Para lluvia anual suma acumulados mensuales completos, identificando cualquier año incompleto. Para promedios climáticos anuales utiliza duraciones y coberturas coherentes; un promedio simple de doce medias puede dar el mismo peso a febrero y a un mes de 31 días. Documenta qué definición se usa.

## 8. Paso 6: habilitar selección de territorio y período

Crea o amplía `src/pipeline_clima.py` para coordinar las entradas, `src/climate_analysis.py` para los análisis y `notebooks/analisis_nacional_territorial.ipynb` para la ejecución y presentación. Reutiliza funciones existentes en lugar de copiarlas. Se trata de tareas por implementar, no de comandos que ya funcionan.

El punto de entrada debe ofrecer parámetros para territorio, año inicial y año final, y para un año o mes de detalle. Como mínimo deben existir estas opciones: **Ecuador**, una provincia por su identificador o nombre canónico y **todas las provincias** para compararlas. Loja será la selección inicial de demostración, pero cambiarla no debe exigir editar varias celdas internas ni sustituir archivos.

Una función común debe filtrar y producir tablas y gráficos para cualquier selección. Incluye el territorio y período en los nombres de salida para no sobrescribir resultados: `graphs/nacional/`, `graphs/provincias/Loja/` y la carpeta equivalente de cada provincia. Si se selecciona un período sin datos, muestra un mensaje claro y el motivo; no generes una curva con ceros inventados.

## 9. Paso 7: crear el recorrido visual del análisis

Entrega, como mínimo:

1. **Evolución nacional anual 2016–2025:** superficie quemada con su definición y cobertura; detecciones en otro gráfico o panel claramente identificado. No sumarlas ni equipararlas.
2. **Evolución mensual nacional:** estacionalidad y cambios por año, con lluvia y clima en paneles alineados y unidades legibles.
3. **Mapa provincial seleccionable por año y por indicador:** hectáreas, porcentaje de superficie provincial quemada o detecciones. La leyenda debe distinguirlos. Conserva un recuadro o vista que haga visible Galápagos.
4. **Comparación provincial:** ranking y mapa con totales y una métrica normalizada por superficie cuando corresponda; explicar el denominador.
5. **Recorrido de Loja:** serie anual, identificación del año máximo de superficie según la métrica elegida, detalle mensual de ese año y contraste oficial disponible.
6. **Clima y superficie quemada:** gráficos de asociaciones con lluvia actual y previa, temperatura, humedad y viento, mostrando el tamaño de muestra y exclusiones.
7. **Recurrencia espacial:** conectar la entrega existente del equipo de incendios, si contiene celdas georreferenciadas y método definido. El panel mensual provincial no permite por sí solo detectar qué sitio concreto se incendió repetidamente.

El año de máximo número de detecciones puede diferir del máximo de hectáreas. Calcula el máximo con el indicador elegido y documenta empates. Usa la paleta `#0924a5` para series principales; en mapas, una escala secuencial legible y consistente entre años cuando se comparan magnitudes. Incluye fuente, período y unidad sin saturar los gráficos de texto.

## 10. Paso 8: analizar asociaciones y traducirlas a decisiones

No bases la conclusión en una correlación bruta entre lluvia y hectáreas: ambas variables pueden compartir estacionalidad. Comienza con descriptivos, valores atípicos y comparaciones del mismo mes entre años. En análisis nacional con provincias, considera diferencias territoriales y efectos del mes calendario; evita tratar las 2.880 filas como observaciones independientes idénticas.

Define la técnica y sus supuestos antes de ejecutarla. Si estimas asociaciones estadísticas, registra transformaciones, ceros, faltantes, número de observaciones, incertidumbre y dependencia temporal. Los antecedentes de lluvia ya deben venir correctamente desplazados. Si comparas múltiples variables o rezagos, informa esa exploración y no selecciones solo los resultados favorables. Un posible análisis predictivo requeriría una evaluación temporal separada; no forma parte del compromiso actual.

En `reports/integracion/hallazgos_y_decisiones.md`, relaciona cada hallazgo con una acción candidata: revisar recursos antes de los meses históricamente más afectados, priorizar verificación de zonas recurrentes o reforzar seguimiento durante condiciones históricamente asociadas a mayor afectación. Para cada propuesta incluye evidencia, territorio, período, limitación y qué validación local hace falta. No inventes umbrales operativos de alerta ni prometas evitar pérdidas cuantificadas sin evaluación.

## 11. Paso 9: validaciones de aceptación

- [ ] Panel con 2.880 claves únicas, 24 provincias y 120 meses; faltantes visibles.
- [ ] Resúmenes nacionales con 120 meses y 10 años, con estado de cobertura.
- [ ] Uniones sin multiplicación de filas, con nombres territoriales auditados.
- [ ] Ecuador completo, Loja y otra provincia producen resultados desde el mismo flujo.
- [ ] Galápagos permanece en la base y en el alcance declarado del mapa nacional.
- [ ] No se sumaron promedios climáticos, porcentajes ni días provinciales incorrectamente.
- [ ] Las hectáreas únicas anuales y las acumuladas mensuales se distinguen.
- [ ] Los datos oficiales solo aparecen en períodos compatibles y con su fuente.
- [ ] El notebook corre de principio a fin con las rutas relativas del repositorio.
- [ ] Existen comprobaciones significativas de claves, faltantes, ponderación y selección territorial; no pruebas que solo repitan el código.
- [ ] Los resultados se regeneran con la misma configuración y versiones de entrada.

## 12. Paso 10: organización y entrega al repositorio

Trabaja en una rama, por ejemplo `feature/integracion-nacional`. Empieza por el catálogo y el contrato de datos para desbloquear a los demás. Mientras llegan los insumos, puedes validar la estructura y los selectores con tablas vacías con esquema, pero no publiques valores simulados como resultados del país.

Sube este README a `docs/responsables/`, módulos, notebooks, catálogo, contrato, diccionario, inventarios, informe de calidad y gráficos finales pequeños. Actualiza el README principal con los pasos de ejecución realmente implementados y la configuración nacional por defecto. Anota dependencias y versiones probadas; no documentes una opción de selección como funcional antes de verificarla.

No subas rásteres pesados ni credenciales. Conserva `.gitignore` y define con el equipo qué CSV pequeños se versionan. Si `data/processed/` está excluida, configura excepciones específicas acordadas o entrega generación reproducible y ubicación compartida de las bases; no fuerces todos los resultados. No subas cachés ni entornos virtuales. Conserva rutas relativas y evita rutas personales de Windows o Drive en el flujo común.

La solicitud de incorporación debe explicar qué archivos de entrada se recibieron, cuáles faltan, qué análisis quedan habilitados, las verificaciones ejecutadas y cómo obtener Ecuador y Loja. Está terminado cuando otra persona puede reconstruir la base nacional y cambiar de territorio sin rehacer el análisis ni alterar manualmente tablas.

## Fuentes y documentación de referencia

- Lluvia CHIRPS: https://developers.google.com/earth-engine/datasets/catalog/UCSB-CHG_CHIRPS_DAILY
- Superficie quemada MODIS: https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD64A1
- Clima ERA5-Land: https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land?tab=overview
- Contraste SNGR: https://www.gestionderiesgos.gob.ec/informes-de-situacion-actual-por-eventos-adversos-ecuador/
- Límites geoBoundaries y acceso: https://www.geoboundaries.org/ y https://www.geoboundaries.org/api.html

Las fuentes externas proporcionan insumos; **la base nacional analítica la construye este equipo**. No hay en estos enlaces una tabla ya publicada que contenga todas las variables unidas. Los nombres de productos y reglas de integración de esta guía son el contrato propuesto para la entrega y deben quedar sincronizados con los tres responsables.
