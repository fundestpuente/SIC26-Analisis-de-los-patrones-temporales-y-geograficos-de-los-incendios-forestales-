
# Metodología de procesamiento climático

## Identificador

ERA5LAND_V1

## Fuente de datos

ERA5-Land horario de Copernicus/ECMWF,
accedido mediante Google Earth Engine.

Colección: ECMWF/ERA5_LAND/HOURLY.

## Período de estudio

1 de enero de 2016 al 31 de diciembre de 2025.
Calendario UTC.

## Cobertura geográfica

24 provincias de Ecuador, incluyendo Galápagos.
Límites administrativos obtenidos de geoBoundaries ADM1.

## Variables originales

- Temperatura del aire a 2 m.
- Temperatura del punto de rocío a 2 m.
- Componente zonal del viento a 10 m.
- Componente meridional del viento a 10 m.

## Transformaciones

Temperatura:

T_C = T_K - 273.15

Presión de vapor de saturación respecto al agua líquida:

es(x) = 611.21 * exp(17.502*x/(240.97+x))

Humedad relativa:

HR = 100 * es(Td) / es(T)

Velocidad del viento:

V = sqrt(u² + v²)

## Procesamiento

Las transformaciones se realizan por píxel y hora
antes de calcular los promedios mensuales.

Se excluyen los valores horarios de humedad relativa
fuera del intervalo de 0 a 100%.

Se conserva únicamente la superficie con todas las
horas válidas del mes en las variables analizadas.

Los promedios provinciales se ponderan por área
observable. Earth Engine aproxima la fracción de
intersección de los píxeles de borde.

Los promedios anuales y nacionales se ponderan
por superficie observable y horas.

## Limitaciones

ERA5-Land es un producto de reanálisis climático
y no corresponde directamente a mediciones de
estaciones meteorológicas.

Su resolución limita la representación de islas
pequeñas y variaciones climáticas locales.

Los archivos locales son exportaciones derivadas,
no archivos meteorológicos horarios originales.

## Validaciones pendientes

- Cuantificación de exclusiones horarias de humedad.
- Validación independiente de áreas de borde.
- Comparación con agregación nacional directa.
- Confirmación de límites compartidos por el equipo.

Estado: producto preliminar sujeto a validación.
