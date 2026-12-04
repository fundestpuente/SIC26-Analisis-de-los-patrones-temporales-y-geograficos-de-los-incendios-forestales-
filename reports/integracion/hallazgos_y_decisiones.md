# Hallazgos y decisiones

Estado: **pendiente de datos reales.** Este documento se completa cuando las
entregas estén validadas (`python -m src.pipeline_clima`) y se haya ejecutado
`notebooks/analisis_nacional_territorial.ipynb`.

## Antes de escribir un hallazgo

- [ ] La regla de cobertura está acordada (`COBERTURA_MINIMA_PCT` en
      `src/config.py`) y se fijó **antes** de mirar las asociaciones.
- [ ] Cada cifra viene de un archivo generado por el pipeline (indicar cuál).
- [ ] Se indica si la cifra es de detecciones, de superficie mensual, de
      superficie única anual o del registro oficial; no se mezclan.
- [ ] Se exploraron todas las variables y rezagos indicados, no solo los que
      muestran relación.

## Hallazgos

Una fila por hallazgo. La acción es una **propuesta para validar con actores
locales**, no un umbral operativo ni una predicción.

| # | Hallazgo | Evidencia (gráfico o tabla) | Territorio | Período | Acción candidata | Limitación | Validación local necesaria |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | | | | | | | |

Tipos de acción previstos en la guía:

- revisar recursos antes de los meses históricamente más afectados;
- priorizar la verificación de zonas recurrentes;
- reforzar el seguimiento durante condiciones históricamente asociadas a
  mayor afectación.

## Caso Loja

| Pregunta | Respuesta | Fuente |
| --- | --- | --- |
| Año de mayor superficie quemada (indicar métrica) | | `graphs/provincias/Loja/detalle_*` |
| ¿Coincide con el año de más detecciones? | | `evolucion_anual_Loja_*` |
| Meses de mayor afectación en ese año | | |
| ¿Qué dice el registro oficial para ese año? | | `contraste_oficial_Loja_*.csv` |

## Lo que este análisis no permite afirmar

- Que la lluvia o el clima **causen** los incendios: comparten estacionalidad.
- Cuántos **incendios** hubo a partir de detecciones FIRMS.
- Qué **sitios concretos** se queman repetidamente: el panel es provincial.
- Pérdidas económicas a partir de hectáreas.
