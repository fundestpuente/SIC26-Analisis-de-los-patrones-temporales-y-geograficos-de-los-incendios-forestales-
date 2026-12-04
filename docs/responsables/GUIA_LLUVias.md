# Análisis de precipitación mensual en Ecuador (2016–2025)
Samsung Innovation Campus — módulo de lluvias

## Estado de entrega
Implementación preparada; resultados reales pendientes. La descarga directa desde UCSB falló por resolución DNS. Faltan el catálogo y la geometría compartidos del equipo, y las exportaciones autenticadas de Earth Engine. No se presentan mediciones ni correlaciones inventadas.

## Metodología
Se utiliza CHIRPS v2.0 Final diario (UCSB-CHG/CHIRPS/DAILY), banda precipitation, resolución 0,05°. Se suman los días por píxel para 122 meses (noviembre 2015 a diciembre 2025), conservando solo píxeles con todos los días válidos. Un mes con fechas ausentes se invalida; no se imputan datos. Se conservan píxeles nativos y NoData -9999. El promedio de provincia es la suma de precipitación mensual multiplicada por área válida de intersección, dividida por la suma de esas áreas. Las áreas se calculan en EPSG:6933. La geometría acordada debe representar tierra, sin superficies marítimas. La cobertura se expresa respecto al área provincial. Se considera completo >=99,9999%, tolerancia numérica elegida para el cálculo; confirmar con integración. Parciales conservan el promedio observable, pero no se usan como antecedentes ni en gráficos. El resumen nacional pondera por áreas válidas, no por número de provincias. Se generan rezagos de uno y dos meses calendario sin mezclar provincias; se excluye el mes actual del acumulado antecedente.

## Instrucciones de ejecución
1. Descomprime el ZIP y copia su contenido en la raíz del repositorio existente, no en otra carpeta anidada. No reemplaces requirements.txt ni README.md del equipo. Crea una rama feature/lluvias-chirps.
2. Pide al integrador data/reference/catalogo_provincias.csv y data/reference/limites_provincias.geojson. Ambos deben compartir provincia_id (texto); el catálogo también debe tener provincia. Verifica que sean las 24 provincias, con polígonos terrestres y sin solapamientos. Si los identificadores geográficos tienen ceros iniciales, deben conservarse como cadenas en GeoJSON.
3. Abre https://code.earthengine.google.com/ con tu proyecto habilitado. Sube el GeoJSON acordado como asset (si el editor no admite GeoJSON directamente, conviértelo a Shapefile sin alterar la geometría). Copia src/export_chirps.js al editor y reemplaza projects/REPLACE_ME/assets/limites_provincias por el identificador real. Ejecuta y revisa las tareas. Inicia las 122 exportaciones de imágenes y la tabla de fechas. La extensión rectangular incluye Galápagos; el procesamiento local recorta por provincia. No rellenes mar con ceros.
4. Descarga los 122 TIFF y chirps_control_diario.csv de Drive a data/raw/climate/chirps/. No cambies nombres. Registra fechas reales de descarga en el inventario generado; el código conserva las fechas por hash en ejecuciones posteriores.
5. Desde la raíz ejecuta `python -m pip install -r requirements-lluvias.txt`. Abre notebooks/lluvias.ipynb y ejecuta todas las celdas, o `python src/rainfall.py`. El notebook no requiere variables previas. El script se detiene si faltan insumos.
6. Comprueba los CSV, el informe y los gráficos. Verifica manualmente enero 2016 (diciembre 2015 y noviembre+diciembre 2015), cambios de año, Galápagos y cobertura. Registra versiones de dependencias efectivamente utilizadas. Si existen faltantes, informa a integración.
7. Entrega los dos CSV, inventario, código, notebook, README de tareas, informe y gráficos pequeños. No subas los TIFF ni credenciales; agrega a .gitignore del equipo `/data/raw/climate/chirps/*.tif` y `**/.ipynb_checkpoints/`. Si processed está ignorado, coordina excepciones específicas. Agrega dependencias al requirements.txt compartido sin sobrescribirlo.

## Interpretación para integración
Unir superficie quemada y lluvia por provincia_id, anio, mes, con validación uno a uno. La lluvia actual permite asociación contemporánea; rezagos permiten analizar condiciones previas. El integrador debe excluir observaciones insuficientes conforme a la regla acordada y distinguir ausencia de incendio de ausencia de datos. Una correlación negativa no prueba causalidad. Se recomienda controlar estacionalidad, diferencias provinciales y cobertura antes de interpretar la asociación. No se vuelve a descargar ni procesar superficie quemada.

## Fuentes
- https://developers.google.com/earth-engine/datasets/catalog/UCSB-CHG_CHIRPS_DAILY
- https://chc.ucsb.edu/data/chirps/
- https://data.chc.ucsb.edu/products/CHIRPS-2.0/
- README de tareas del equipo: docs/responsables/lluvias.md.
