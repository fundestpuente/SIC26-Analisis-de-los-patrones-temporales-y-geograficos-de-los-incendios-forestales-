# Catálogo territorial compartido

Fecha: 2026-12-03 · Responsable: integración

Este informe documenta cómo se construyeron el catálogo de provincias y los
límites que deben usar **todos** los módulos (FIRMS, superficie quemada,
clima, lluvias y contraste oficial).

## Archivos entregados

| Archivo | Contenido |
| --- | --- |
| `data/reference/catalogo_provincias.csv` | 24 provincias: `provincia_id`, `provincia`, `iso_3166_2`, `region`, `superficie_km2`, `nombre_fuente`, `es_insular`, `metodo_superficie`. |
| `data/reference/limites_provincias.geojson` | Polígonos en EPSG:4326 con `provincia_id`, `provincia`, `region`, `superficie_km2`. |
| `data/reference/equivalencias_nombres.csv` | Variantes de escritura aceptadas y su `provincia_id`. |
| `data/metadata/fuentes_limites.csv` | Fuente, versión, URL, licencia y SHA-256 del archivo original. |
| `data/raw/limites/geoBoundaries-ECU-ADM1.geojson` | Archivo original sin modificar (600 KB, licencia CC0). |

Se regeneran con:

```bash
python -m src.territorio
```

## Decisiones

1. **Identificador común: código DPA del INEC** (`"01"` Azuay … `"20"`
   Galápagos … `"24"` Santa Elena). Es texto de dos dígitos y conserva el
   cero inicial. Al leer el CSV con pandas usar
   `dtype={"provincia_id": "string"}` o la función `leer_catalogo()`.
2. **Límites: geoBoundaries gbOpen ECU ADM1** (`ECU-ADM1-780006`), la misma
   fuente que ya usaba `main.ipynb`. Se fijó el *snapshot* exacto por URL y
   SHA-256. El módulo se detiene si el archivo cambia.
3. **Superficie**: área planimétrica en EPSG:6933 (área equivalente), igual
   que en el notebook, para que las densidades sean comparables. **No es la
   superficie oficial** de cada provincia.
4. **Nombres**: coincidencia exacta después de normalizar (mayúsculas, sin
   tildes ni signos). No hay coincidencias aproximadas. Un nombre desconocido
   detiene el proceso; las variantes nuevas se agregan a `VARIANTES` en
   `src/territorio.py`.

## Comprobaciones realizadas

- 24 polígonos, uno por provincia, todos válidos; Galápagos presente una sola
  vez (`provincia_id = "20"`).
- Sin solapamientos mayores a 0,01 km² entre provincias.
- Identificadores, nombres e ISO únicos.
- Superficie total: 255.951 km².
- Prueba con `data/raw/viirs-snpp_2024_Ecuador.csv` (31.469 detecciones
  FIRMS 2024): cada punto cae en una sola provincia como máximo; 140 puntos
  (0,4 %) quedan fuera de todos los polígonos y deben reportarse como
  «sin asignación», no eliminarse.
- Variantes como `STO. DOMINGO DE LOS TSÁCHILAS`, `CANAR`, `los rios` o
  `GALÁPAGOS` se resuelven correctamente.

## Limitaciones

- La capa representa límites de **2011** y proviene de una digitalización de
  Wikimedia Commons, no de la cartografía oficial del CONALI/IGM. Es
  adecuada para resúmenes provinciales, pero no para decisiones de límites.
- Las zonas no delimitadas quedan incluidas en alguna provincia vecina según
  esta capa; no se tratan por separado.
- Los códigos ISO 3166-2 de geoBoundaries tienen errores (Cotopaxi y
  Chimborazo comparten `EC-H`; Santa Elena, Santo Domingo y Orellana llevan
  asterisco). El catálogo usa los códigos ISO correctos fijados en
  `src/territorio.py`.
- La geometría es simplificada (~550 vértices por provincia en promedio):
  puntos muy cercanos a la costa o a un límite pueden quedar fuera o en la
  provincia vecina.

## Pendiente

- Confirmar con el equipo si existe una versión anterior del proyecto
  (`src/pipeline.py`, `src/official.py`, tablas `sngr_mensual.csv`) para
  conciliar sus nombres con este catálogo.
- Entregar este catálogo a los responsables de lluvias, contraste oficial,
  clima, FIRMS y superficie quemada.
