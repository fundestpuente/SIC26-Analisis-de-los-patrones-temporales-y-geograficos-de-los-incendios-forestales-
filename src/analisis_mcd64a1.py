# Superficie quemada en Ecuador: MODIS MCD64A1, 2016–2025.

import sys
import subprocess
import importlib.util
import json
import calendar
import hashlib
import shutil
import zipfile
from pathlib import Path
from datetime import datetime, timezone

# Instalamos solo las librerías que faltan.
paquetes = {'ee': 'earthengine-api', 'pandas': 'pandas',
            'numpy': 'numpy', 'matplotlib': 'matplotlib', 'folium': 'folium'}
faltantes = []
for modulo, paquete in paquetes.items():
    if importlib.util.find_spec(modulo) is None:
        faltantes.append(paquete)
if faltantes:
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q'] + faltantes, check=True)

import ee
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import folium
from IPython.display import display

try:
    from google.colab import files
except ImportError:
    files = None

plt.rcParams['figure.figsize'] = (10, 5)
plt.rcParams['axes.spines.top'] = False
plt.rcParams['axes.spines.right'] = False
color = '#0924a5'
meses = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun',
         'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']


if files is not None:
    carpeta = Path.cwd()
    if not (carpeta / 'data/limites_provincias.geojson').exists():
        carpeta = Path('/content/MCD64A1_Ecuador_2016_2025')
    if not (carpeta / 'data/limites_provincias.geojson').exists():
        archivos = files.upload()
        for nombre in archivos:
            if nombre.endswith('.zip'):
                with zipfile.ZipFile(nombre) as comprimido:
                    # Comprobamos que los archivos queden dentro de Colab.
                    for ruta in comprimido.namelist():
                        (Path('/content') / ruta).resolve().relative_to(Path('/content'))
                    comprimido.extractall('/content')
else:
    carpeta = Path.cwd()
    if carpeta.name == 'src':
        carpeta = carpeta.parent

ruta_limites = carpeta / 'data/limites_provincias.geojson'
if not ruta_limites.exists():
    raise FileNotFoundError('No se encontró el archivo de límites del proyecto.')

salida = carpeta / 'data'
graficos = carpeta / 'graphs'
reportes = salida
metadatos = salida
for ruta in [salida, graficos, reportes, metadatos]:
    ruta.mkdir(parents=True, exist_ok=True)

print('Carpeta del proyecto:', carpeta)


proyecto_ee = 'sansumg-516500'
anio_inicio = 2016
anio_fin = 2025
provincia_elegida = 'Loja'
anio_elegido = 2024

if anio_inicio > anio_fin:
    raise ValueError('El año inicial debe ser menor o igual al final.')

ee.Authenticate()
ee.Initialize(project=proyecto_ee)
print('Conexión comprobada:', ee.Number(1).add(1).getInfo())


with open(ruta_limites, encoding='utf-8') as archivo:
    limites = json.load(archivo)

lista_provincias = []
for provincia in limites['features']:
    datos = provincia['properties']
    nombre = datos.get('provincia') or datos.get('shapeName')
    identificador = datos.get('provincia_id') or datos.get('shapeID')
    if identificador is None:
        raise ValueError('Falta un identificador provincial.')
    provincia['properties'] = {'provincia_id': str(identificador), 'provincia': nombre}
    geometria = ee.Geometry(provincia['geometry'], proj='EPSG:4326', geodesic=False)
    lista_provincias.append(ee.Feature(geometria, {
        'provincia_id': str(identificador), 'provincia': nombre,
        'area_provincia_ha': geometria.area(1).divide(10000)
    }))

regiones = ee.FeatureCollection(lista_provincias)
datos_catalogo = regiones.select(['.*'], retainGeometry=False).getInfo()['features']
filas_catalogo = []
for provincia in datos_catalogo:
    filas_catalogo.append(provincia['properties'])
catalogo = pd.DataFrame(filas_catalogo)

if len(catalogo) != 24 or catalogo['provincia_id'].duplicated().any():
    raise ValueError('Se esperan 24 provincias con identificadores únicos.')
if not catalogo['provincia'].str.contains('Gal', case=False).any():
    raise ValueError('Galápagos debe estar incluido en el análisis.')

catalogo.to_csv(carpeta / 'data/catalogo_provincias.csv', index=False)
display(catalogo.sort_values('provincia'))


coleccion = ee.ImageCollection('MODIS/061/MCD64A1').filterDate(
    f'{anio_inicio}-01-01', f'{anio_fin + 1}-01-01'
)
fechas = coleccion.aggregate_array('system:time_start').getInfo()
inventario = pd.DataFrame({'fecha': pd.to_datetime(fechas, unit='ms', utc=True)})
if inventario.empty:
    raise ValueError('No hay imágenes para el período seleccionado.')
inventario['periodo'] = inventario['fecha'].dt.strftime('%Y-%m')
if inventario['periodo'].duplicated().any():
    raise ValueError('Hay más de una imagen para el mismo mes.')

periodos_disponibles = set(inventario['periodo'])
proyeccion = ee.Image(coleccion.first()).select('BurnDate').projection().getInfo()
inventario.to_csv(metadatos / 'mcd64a1_imagenes.csv', index=False)
print('Imágenes encontradas:', len(inventario))
print('Imágenes esperadas:', (anio_fin - anio_inicio + 1) * 12)

# La carpeta de avance cambia si cambian los límites o los filtros.
configuracion = {
    'fuente': 'MODIS/061/MCD64A1', 'inicio': anio_inicio, 'fin': anio_fin,
    'limites_sha256': hashlib.sha256(ruta_limites.read_bytes()).hexdigest(),
    'filtro': 'tierra, datos suficientes, mes completo, fecha válida',
    'proyeccion': proyeccion, 'version_calculo': 'simple_1'
}
huella = hashlib.sha256(json.dumps(configuracion, sort_keys=True).encode()).hexdigest()[:12]
avance = carpeta / 'data/avance_mcd64a1' / huella
avance.mkdir(parents=True, exist_ok=True)


def seleccionar_pixeles(imagen, anio, mes):
    fecha_quema = imagen.select('BurnDate')
    calidad = imagen.select('QA')
    inicio_mes = pd.Timestamp(anio, mes, 1).dayofyear
    fin_mes = inicio_mes + calendar.monthrange(anio, mes)[1] - 1

    # BurnDate usa el día del año, no el número del mes.
    fecha_del_mes = fecha_quema.gte(inicio_mes).And(fecha_quema.lte(fin_mes))
    fecha_valida = fecha_quema.eq(0).Or(fecha_del_mes)
    tierra = calidad.bitwiseAnd(1).neq(0)
    datos_suficientes = calidad.bitwiseAnd(2).neq(0)
    mes_completo = calidad.bitwiseAnd(4).eq(0)
    qa_valido = calidad.gte(0).And(calidad.lte(255))
    observable = tierra.And(datos_suficientes).And(mes_completo).And(fecha_valida).And(qa_valido)
    quemado = observable.And(fecha_quema.gt(0))
    fecha_fuera = fecha_quema.gt(0).And(fecha_del_mes.Not()).And(qa_valido)
    codigos_especiales = calidad.rightShift(5).bitwiseAnd(7)
    return observable, quemado, fecha_fuera, codigos_especiales


def calcular_areas(mascaras, nombre):
    ruta_avance = avance / f'{nombre}.json'
    if ruta_avance.exists():
        with open(ruta_avance, encoding='utf-8') as archivo:
            return json.load(archivo)

    bandas = []
    for columna, mascara in mascaras.items():
        area = ee.Image.pixelArea().divide(10000).updateMask(mascara).rename(columna)
        bandas.append(area)

    imagen_areas = ee.Image.cat(bandas)
    resultado = imagen_areas.reduceRegions(
        collection=regiones, reducer=ee.Reducer.sum(),
        crs=proyeccion['crs'], crsTransform=proyeccion['transform'],
        tileScale=4, maxPixelsPerRegion=1000000000
    ).select(['.*'], retainGeometry=False).getInfo()

    filas = []
    for provincia in resultado['features']:
        filas.append(provincia['properties'])
    if len(filas) != 24:
        raise ValueError('La consulta no devolvió las 24 provincias.')

    # Guardamos cada consulta para poder continuar si se interrumpe.
    temporal = ruta_avance.with_suffix('.part')
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(filas, archivo, ensure_ascii=False)
    temporal.replace(ruta_avance)
    return filas


filas_mensuales = []
filas_anuales = []
quemas_por_anio = []
observacion_por_anio = []

for anio in range(anio_inicio, anio_fin + 1):
    quemas_del_anio = []
    observaciones_del_anio = []
    meses_con_imagen = 0

    for mes in range(1, 13):
        fecha = pd.Timestamp(anio, mes, 1)
        periodo = fecha.strftime('%Y-%m')
        siguiente_mes = fecha + pd.offsets.MonthBegin(1)

        if periodo in periodos_disponibles:
            imagen = ee.Image(coleccion.filterDate(
                fecha.strftime('%Y-%m-%d'), siguiente_mes.strftime('%Y-%m-%d')
            ).first())
            observable, quemado, fecha_fuera, especial = seleccionar_pixeles(imagen, anio, mes)
            mascaras = {'area_observable_ha': observable, 'area_quemada_ha': quemado,
                        'area_fecha_fuera_mes_ha': fecha_fuera}
            for numero in range(1, 8):
                mascaras[f'area_qa_especial_{numero}_ha'] = imagen.select('QA').bitwiseAnd(1).neq(0).And(
                    imagen.select('BurnDate').eq(0)).And(especial.eq(numero))

            resultados = calcular_areas(mascaras, periodo)
            meses_con_imagen += 1
            for resultado in resultados:
                fila = resultado.copy()
                area_observable = fila.get('area_observable_ha') or 0
                fila['area_observable_ha'] = area_observable
                if area_observable > 0:
                    fila['area_quemada_ha'] = fila.get('area_quemada_ha') or 0
                    fila['estado_observacion'] = 'parcial_espacial'
                    if area_observable >= fila['area_provincia_ha'] * 0.9999:
                        fila['estado_observacion'] = 'completo'
                else:
                    fila['area_quemada_ha'] = np.nan
                    fila['estado_observacion'] = 'sin_observacion'
                fila.update({'anio': anio, 'mes': mes})
                filas_mensuales.append(fila)
        else:
            # Una imagen ausente no significa que no hubo quemas.
            for resultado in filas_catalogo:
                fila = resultado.copy()
                fila.update({'anio': anio, 'mes': mes, 'area_observable_ha': np.nan,
                             'area_quemada_ha': np.nan, 'estado_observacion': 'imagen_faltante'})
                filas_mensuales.append(fila)
            observable = ee.Image.constant(0).setDefaultProjection(
                proyeccion['crs'], proyeccion['transform'])
            quemado = observable

        observaciones_del_anio.append(observable.unmask(0).rename('observable'))
        quemas_del_anio.append(quemado.unmask(0).rename('quemado'))
        print('Mes revisado:', periodo)

        # El avance permite recuperar los meses ya terminados.
        pd.DataFrame(filas_mensuales).to_csv(salida / 'avance_mcd64a1_mensual.csv', index=False)

    imagenes_observables = ee.ImageCollection.fromImages(observaciones_del_anio)
    quema_anual = ee.ImageCollection.fromImages(quemas_del_anio).max().gt(0)
    observable_alguna_vez = imagenes_observables.max().gt(0)
    observable_12_meses = imagenes_observables.sum().eq(12)
    resultados = calcular_areas({
        'area_quemada_unica_ha': quema_anual,
        'area_observable_ha': observable_alguna_vez,
        'area_observable_12_meses_ha': observable_12_meses,
        'area_quemada_soporte_12_meses_ha': quema_anual.And(observable_12_meses)
    }, f'anual_{anio}')

    for resultado in resultados:
        fila = resultado.copy()
        area_observable = fila.get('area_observable_ha') or 0
        area_completa = fila.get('area_observable_12_meses_ha') or 0
        fila['area_observable_ha'] = area_observable if meses_con_imagen else np.nan
        fila['area_observable_12_meses_ha'] = area_completa if meses_con_imagen else np.nan
        fila['area_quemada_unica_ha'] = (fila.get('area_quemada_unica_ha') or 0) if area_observable > 0 else np.nan
        fila['area_quemada_soporte_12_meses_ha'] = (fila.get('area_quemada_soporte_12_meses_ha') or 0) if area_completa > 0 else np.nan
        fila.update({'anio': anio, 'meses_con_imagen': meses_con_imagen})
        filas_anuales.append(fila)

    quemas_por_anio.append(quema_anual.rename('quemado'))
    observacion_por_anio.append(observable_12_meses.rename('observable'))

mensual = pd.DataFrame(filas_mensuales)
anual = pd.DataFrame(filas_anuales)


mensual['fecha'] = pd.to_datetime(dict(year=mensual['anio'], month=mensual['mes'], day=1))
mensual['porcentaje_area_observable'] = 100 * mensual['area_observable_ha'] / mensual['area_provincia_ha']
mensual = mensual.sort_values(['provincia_id', 'fecha']).reset_index(drop=True)
anual = anual.sort_values(['provincia_id', 'anio']).reset_index(drop=True)

suma_mensual = mensual.groupby(['provincia_id', 'anio'])['area_quemada_ha'].sum(min_count=1).reset_index()
suma_mensual = suma_mensual.rename(columns={'area_quemada_ha': 'suma_mensual_ha'})
meses_observados = mensual.groupby(['provincia_id', 'anio'])['area_quemada_ha'].count().reset_index()
meses_observados = meses_observados.rename(columns={'area_quemada_ha': 'meses_con_observacion'})
anual = anual.merge(suma_mensual, on=['provincia_id', 'anio'], validate='one_to_one')
anual = anual.merge(meses_observados, on=['provincia_id', 'anio'], validate='one_to_one')
anual['porcentaje_area_observable'] = 100 * anual['area_observable_ha'] / anual['area_provincia_ha']
anual['porcentaje_area_observable_12_meses'] = 100 * anual['area_observable_12_meses_ha'] / anual['area_provincia_ha']
anual['porcentaje_provincia_quemada'] = 100 * anual['area_quemada_unica_ha'] / anual['area_provincia_ha']

filas_esperadas = 24 * 12 * (anio_fin - anio_inicio + 1)
assert len(mensual) == filas_esperadas
assert not mensual.duplicated(['provincia_id', 'anio', 'mes']).any()
assert (mensual['area_quemada_ha'].dropna() >= 0).all()
assert (mensual['porcentaje_area_observable'].dropna() <= 100.05).all()
assert (mensual['area_quemada_ha'].fillna(0) <= mensual['area_observable_ha'].fillna(0) + 0.001).all()
assert (anual['area_quemada_unica_ha'].fillna(0) <= anual['suma_mensual_ha'].fillna(0) + 0.001).all()

for tabla in [mensual, anual]:
    tabla['fuente'] = 'MODIS MCD64A1'
    tabla['version'] = '6.1'

mensual.to_csv(salida / 'area_quemada_provincia_mes.csv', index=False)
anual.to_csv(salida / 'area_quemada_provincia_anio.csv', index=False)
display(mensual.head())
display(mensual[['area_quemada_ha', 'porcentaje_area_observable']].describe())
print('Filas por estado de observación:')
display(mensual['estado_observacion'].value_counts())


columnas_mes = ['area_quemada_ha', 'area_observable_ha', 'area_provincia_ha']
nacional_mes = mensual.groupby(['anio', 'mes'])[columnas_mes].sum(min_count=1).reset_index()
conteo = mensual.groupby(['anio', 'mes'])['area_quemada_ha'].count().reset_index()
conteo = conteo.rename(columns={'area_quemada_ha': 'provincias_con_datos'})
nacional_mes = nacional_mes.merge(conteo, on=['anio', 'mes'], validate='one_to_one')
nacional_mes['porcentaje_area_observable'] = 100 * nacional_mes['area_observable_ha'] / nacional_mes['area_provincia_ha']
nacional_mes['fecha'] = pd.to_datetime(dict(year=nacional_mes['anio'], month=nacional_mes['mes'], day=1))

columnas_anio = ['area_quemada_unica_ha', 'suma_mensual_ha', 'area_observable_ha',
                 'area_observable_12_meses_ha', 'area_provincia_ha']
nacional_anio = anual.groupby('anio')[columnas_anio].sum(min_count=1).reset_index()
nacional_anio['porcentaje_area_observable_12_meses'] = 100 * nacional_anio['area_observable_12_meses_ha'] / nacional_anio['area_provincia_ha']
conteo_anual = anual.groupby('anio')['area_quemada_unica_ha'].count().reset_index()
conteo_anual = conteo_anual.rename(columns={'area_quemada_unica_ha': 'provincias_con_datos'})
nacional_anio = nacional_anio.merge(conteo_anual, on='anio', validate='one_to_one')
imagenes_anuales = anual.groupby('anio')['meses_con_imagen'].min().reset_index()
nacional_anio = nacional_anio.merge(imagenes_anuales, on='anio', validate='one_to_one')
nacional_anio['total_nacional_completo'] = (
    (nacional_anio['provincias_con_datos'] == 24)
    & (nacional_anio['meses_con_imagen'] == 12)
    & (nacional_anio['porcentaje_area_observable_12_meses'] >= 99.99)
)

for tabla in [nacional_mes, nacional_anio]:
    tabla['territorio'] = 'Ecuador'
    tabla['fuente'] = 'MODIS MCD64A1'
    tabla['version'] = '6.1'
nacional_mes.to_csv(salida / 'area_quemada_nacional_mensual.csv', index=False)
nacional_anio.to_csv(salida / 'area_quemada_nacional_anual.csv', index=False)
display(nacional_anio)


def guardar_grafico(nombre):
    plt.figtext(0.02, 0.01, 'MODIS MCD64A1 v6.1 | Área detectada; revisar cobertura. No distingue quemas agrícolas.', fontsize=8)
    plt.tight_layout(rect=[0, 0.06, 1, 1])
    plt.savefig(graficos / nombre, dpi=180, bbox_inches='tight')
    plt.show()


fig, ejes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
ejes[0].bar(nacional_anio['anio'], nacional_anio['area_quemada_unica_ha'], color=color)
ejes[0].set_title('Ecuador: superficie distinta quemada por año')
ejes[0].set_ylabel('Hectáreas detectadas')
ejes[1].plot(nacional_anio['anio'], nacional_anio['porcentaje_area_observable_12_meses'], marker='o', color=color)
ejes[1].set_ylabel('Cobertura de 12 meses (%)')
ejes[1].set_ylim(0, 100)
ejes[1].set_xticks(nacional_anio['anio'])
guardar_grafico('mcd64a1_ecuador_anual.png')

plt.figure()
plt.plot(nacional_mes['fecha'], nacional_mes['area_quemada_ha'], color=color)
plt.title('Ecuador: superficie quemada detectada por mes')
plt.ylabel('Hectáreas detectadas')
plt.xlabel('Fecha')
guardar_grafico('mcd64a1_ecuador_mensual.png')

tabla_meses = nacional_mes.pivot(index='anio', columns='mes', values='area_quemada_ha')
colores = plt.get_cmap('Blues').copy()
colores.set_bad('#bdbdbd')
plt.figure()
plt.imshow(np.ma.masked_invalid(tabla_meses.to_numpy()), aspect='auto', cmap=colores)
plt.xticks(range(12), meses)
plt.yticks(range(len(tabla_meses)), tabla_meses.index)
plt.colorbar(label='Hectáreas detectadas')
plt.title('Ecuador: distribución por año y mes')
guardar_grafico('mcd64a1_ecuador_anio_mes.png')


ranking = anual[anual['anio'] == anio_elegido].copy()
ranking = ranking.sort_values('area_quemada_unica_ha', ascending=False)
display(ranking[['provincia', 'area_quemada_unica_ha', 'porcentaje_provincia_quemada',
                 'porcentaje_area_observable_12_meses']])
ranking.to_csv(reportes / f'mcd64a1_ranking_{anio_elegido}.csv', index=False)

orden = ranking.sort_values('area_quemada_unica_ha')
plt.figure(figsize=(10, 8))
plt.barh(orden['provincia'], orden['area_quemada_unica_ha'], color=color)
plt.title(f'Superficie distinta quemada por provincia: {anio_elegido}')
plt.xlabel('Hectáreas detectadas')
guardar_grafico(f'mcd64a1_ranking_{anio_elegido}.png')


mapa = folium.Map(location=[-1.5, -83.5], zoom_start=5, tiles='OpenStreetMap')
folium.Choropleth(
    geo_data=limites, data=ranking,
    columns=['provincia_id', 'area_quemada_unica_ha'],
    key_on='feature.properties.provincia_id',
    fill_color='Blues', fill_opacity=0.8, line_opacity=0.5,
    nan_fill_color='gray',
    legend_name=f'Superficie distinta quemada detectada en {anio_elegido} (ha)'
).add_to(mapa)
folium.GeoJson(
    limites, name='Provincias',
    style_function=lambda elemento: {'fillOpacity': 0, 'color': '#555555', 'weight': 0.5},
    tooltip=folium.GeoJsonTooltip(fields=['provincia'], aliases=['Provincia:'])
).add_to(mapa)
mapa.fit_bounds([[-5.5, -92.5], [2.0, -75.0]])
mapa.save(str(graficos / f'mcd64a1_mapa_ecuador_{anio_elegido}.html'))
display(mapa)


caso_mes = mensual[mensual['provincia'] == provincia_elegida].copy()
caso_anio = anual[anual['provincia'] == provincia_elegida].copy()
if caso_mes.empty:
    raise ValueError('La provincia no coincide con los nombres del catálogo.')

maximo = caso_anio['area_quemada_unica_ha'].max()
anios_maximos = caso_anio[caso_anio['area_quemada_unica_ha'] == maximo]
print('Años con mayor superficie detectada; revisar cobertura:')
display(anios_maximos[['anio', 'area_quemada_unica_ha', 'porcentaje_area_observable_12_meses']])

fig, ejes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
ejes[0].bar(caso_anio['anio'], caso_anio['area_quemada_unica_ha'], color=color)
ejes[0].set_title(f'{provincia_elegida}: superficie distinta quemada por año')
ejes[0].set_ylabel('Hectáreas detectadas')
ejes[1].plot(caso_anio['anio'], caso_anio['porcentaje_area_observable_12_meses'], marker='o', color=color)
ejes[1].set_ylabel('Cobertura de 12 meses (%)')
ejes[1].set_ylim(0, 100)
ejes[1].set_xticks(caso_anio['anio'])
guardar_grafico(f'mcd64a1_{provincia_elegida}_anual.png')

detalle = caso_mes[caso_mes['anio'] == anio_elegido].sort_values('mes')
if detalle.empty:
    raise ValueError('El año elegido no está dentro del período del análisis.')
fig, ejes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
ejes[0].bar(detalle['mes'], detalle['area_quemada_ha'], color=color)
ejes[0].set_title(f'{provincia_elegida}: distribución mensual de {anio_elegido}')
ejes[0].set_ylabel('Hectáreas detectadas')
ejes[1].plot(detalle['mes'], detalle['porcentaje_area_observable'], marker='o', color=color)
ejes[1].set_ylabel('Cobertura mensual (%)')
ejes[1].set_ylim(0, 100)
ejes[1].set_xticks(range(1, 13), meses)
guardar_grafico(f'mcd64a1_{provincia_elegida}_{anio_elegido}_mensual.png')
detalle.to_csv(reportes / f'mcd64a1_{provincia_elegida}_{anio_elegido}_detalle.csv', index=False)


anios_con_quema = ee.ImageCollection.fromImages(quemas_por_anio).sum()
anios_observables = ee.ImageCollection.fromImages(observacion_por_anio).sum()
total_anios = anio_fin - anio_inicio + 1
resultados = calcular_areas({
    'area_quemada_alguna_vez_ha': anios_con_quema.gte(1),
    'area_quemada_2_o_mas_anios_ha': anios_con_quema.gte(2),
    'area_observable_todos_anios_ha': anios_observables.eq(total_anios),
    'area_recurrente_soporte_completo_ha': anios_con_quema.gte(2).And(anios_observables.eq(total_anios))
}, 'recurrencia')
recurrencia = pd.DataFrame(resultados)
columnas_areas = ['area_quemada_alguna_vez_ha', 'area_quemada_2_o_mas_anios_ha',
                 'area_observable_todos_anios_ha', 'area_recurrente_soporte_completo_ha']

# Sin superficie evaluable, cero años detectados no prueba ausencia de fuego.
for columna in columnas_areas:
    recurrencia[columna] = recurrencia[columna].fillna(0)
recurrencia['porcentaje_quemada_recurrente'] = (
    100 * recurrencia['area_quemada_2_o_mas_anios_ha']
    / recurrencia['area_quemada_alguna_vez_ha'].replace(0, np.nan)
)
recurrencia['inicio'] = anio_inicio
recurrencia['fin'] = anio_fin
recurrencia.to_csv(salida / 'recurrencia_area_quemada_provincia.csv', index=False)
display(recurrencia.sort_values('area_quemada_2_o_mas_anios_ha', ascending=False))

mapa_recurrencia = folium.Map(location=[-1.5, -83.5], zoom_start=5, tiles='OpenStreetMap')
folium.Choropleth(
    geo_data=limites, data=recurrencia,
    columns=['provincia_id', 'porcentaje_quemada_recurrente'],
    key_on='feature.properties.provincia_id', fill_color='Blues',
    nan_fill_color='gray', fill_opacity=0.8,
    legend_name='Porcentaje del área detectada que se quemó en dos o más años'
).add_to(mapa_recurrencia)
mapa_recurrencia.fit_bounds([[-5.5, -92.5], [2.0, -75.0]])
mapa_recurrencia.save(str(graficos / 'mcd64a1_recurrencia_provincias.html'))
display(mapa_recurrencia)


exportar_mapa = False

if exportar_mapa:
    imagen_recurrencia = ee.Image.cat([
        anios_con_quema.rename('anios_con_quema_detectada'),
        anios_observables.rename('anios_observables_12_meses')
    ]).toInt16().clipToCollection(regiones).unmask(-9999)
    tarea = ee.batch.Export.image.toDrive(
        image=imagen_recurrencia,
        description=f'mcd64a1_ecuador_recurrencia_{anio_inicio}_{anio_fin}',
        folder='Incendios_Ecuador_MODIS_Analisis',
        region=regiones.geometry().bounds(),
        crs=proyeccion['crs'], crsTransform=proyeccion['transform'],
        maxPixels=10000000000, fileFormat='GeoTIFF',
        formatOptions={'noData': -9999}
    )
    tarea.start()
    print('Tarea enviada:', tarea.id)
else:
    print('La exportación del ráster está desactivada.')


control = mensual.groupby('provincia')['porcentaje_area_observable'].agg(['min', 'mean', 'max'])
control.to_csv(reportes / 'mcd64a1_cobertura_por_provincia.csv')
display(control)
print('Valores faltantes en las variables principales:')
display(mensual[['area_quemada_ha', 'area_observable_ha']].isnull().sum())

configuracion['fecha_ejecucion_utc'] = datetime.now(timezone.utc).isoformat()
configuracion['area'] = 'pixelArea / 10000, cuadrícula original y ponderación de bordes'
configuracion['anual'] = 'unión de máscaras; soporte de 12 meses registrado por separado'
configuracion['codigos_qa'] = 'códigos especiales auditados, sin exclusión adicional'
configuracion['recurrencia'] = 'años con quema detectada; no número de incendios'
with open(metadatos / 'mcd64a1_metodologia.json', 'w', encoding='utf-8') as archivo:
    json.dump(configuracion, archivo, ensure_ascii=False, indent=2)

mensual[['provincia_id', 'provincia', 'anio', 'mes', 'area_quemada_ha',
         'area_observable_ha', 'porcentaje_area_observable', 'estado_observacion']].to_csv(
    reportes / 'mcd64a1_tabla_para_integracion.csv', index=False
)
(salida / 'avance_mcd64a1_mensual.csv').unlink(missing_ok=True)


nombre_salida = f'Resultados_MCD64A1_{anio_inicio}_{anio_fin}'
carpeta_resultados = carpeta.parent / nombre_salida
# Copiamos solo los resultados de este análisis.
archivos_datos = [
    'area_quemada_provincia_mes.csv', 'area_quemada_provincia_anio.csv',
    'area_quemada_nacional_mensual.csv', 'area_quemada_nacional_anual.csv',
    'recurrencia_area_quemada_provincia.csv', 'catalogo_provincias.csv',
    'mcd64a1_imagenes.csv', 'mcd64a1_metodologia.json',
    'mcd64a1_cobertura_por_provincia.csv', 'mcd64a1_tabla_para_integracion.csv',
    f'mcd64a1_ranking_{anio_elegido}.csv',
    f'mcd64a1_{provincia_elegida}_{anio_elegido}_detalle.csv'
]
(carpeta_resultados / 'data').mkdir(parents=True, exist_ok=True)
(carpeta_resultados / 'graphs').mkdir(parents=True, exist_ok=True)
for nombre in archivos_datos:
    if (salida / nombre).exists():
        shutil.copy2(salida / nombre, carpeta_resultados / 'data' / nombre)
for archivo in graficos.glob('mcd64a1_*'):
    if archivo.is_file():
        shutil.copy2(archivo, carpeta_resultados / 'graphs' / archivo.name)
archivo_resultados = shutil.make_archive(str(carpeta_resultados), 'zip', carpeta_resultados)
print('Resultados guardados:', archivo_resultados)
if files is not None:
    files.download(archivo_resultados)

archivo_avance = shutil.make_archive(str(carpeta.parent / 'Avance_MCD64A1'), 'zip', carpeta, 'data/avance_mcd64a1')
print('Respaldo de consultas:', archivo_avance)
# El respaldo se restaura dentro de la carpeta del proyecto.
if files is not None:
    files.download(archivo_avance)

