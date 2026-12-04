"""CHIRPS v2 Final: monthly provincial rainfall, no imputation."""
from pathlib import Path
import hashlib, calendar, unicodedata
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.windows import from_bounds
from shapely.geometry import box
from pyproj import Geod
import matplotlib.pyplot as plt

MONTHS = pd.period_range('2015-11', '2025-12', freq='M')
GEOD = Geod(ellps='WGS84')
COLLECTION = 'UCSB-CHG/CHIRPS/DAILY'

def area(g):
    # Equal-area projection is used below for intersections and denominator.
    return g.area / 1e6

def weights_for_grid(src, provinces):
    """Exact planar intersections in equal-area EPSG:6933; native raster grid retained."""
    if src.crs.to_epsg() != 4326 or not np.allclose([src.transform.a,src.transform.e],[.05,-.05]):
        raise ValueError('Expected original CHIRPS WGS84 0.05 degree grid')
    projected = provinces.to_crs(6933)
    result = []
    for idx, p in provinces.iterrows():
        w = from_bounds(*p.geometry.bounds, transform=src.transform)
        r0=max(0,int(np.floor(w.row_off))); r1=min(src.height,int(np.ceil(w.row_off+w.height)))
        c0=max(0,int(np.floor(w.col_off))); c1=min(src.width,int(np.ceil(w.col_off+w.width)))
        cells=[]; positions=[]
        for r in range(r0,r1):
            for c in range(c0,c1):
                x,y=src.transform*(c,r); x2,y2=src.transform*(c+1,r+1)
                cell=box(x,y2,x2,y)
                if p.geometry.intersects(cell):
                    cells.append(cell); positions.append((r,c))
        if cells:
            geom=gpd.GeoSeries(cells,crs=4326).to_crs(6933)
            a=geom.intersection(projected.geometry.iloc[idx]).area.to_numpy()/1e6
            rc=np.asarray(positions); keep=a>0
            result.append((rc[keep,0],rc[keep,1],a[keep],area(projected.geometry.iloc[idx])))
        else: result.append((np.array([],int),np.array([],int),np.array([]),area(projected.geometry.iloc[idx])))
    return result

def state(coverage):
    return 'sin_datos' if coverage<=0 else ('completo' if coverage>=99.9999 else 'parcial')

def antecedents(df):
    df=df.sort_values(['provincia_id','anio','mes']).copy()
    good=df.lluvia_mes_mm.where(df.estado_observacion.eq('completo'))
    groups=good.groupby(df.provincia_id)
    df['lluvia_mes_previo_mm']=groups.shift(1)
    df['lluvia_2meses_previos_mm']=groups.shift(1)+groups.shift(2)
    df['antecedentes_completos']=df.lluvia_2meses_previos_mm.notna()
    return df[df.anio>=2016].copy()

def run(root):
    root=Path(root); raw=root/'data/raw/climate/chirps'; ref=root/'data/reference'
    out=root/'data/processed'; meta=root/'data/metadata'; graphs=root/'graphs/lluvias'; report=root/'reports/lluvias'
    for p in (out,meta,graphs,report): p.mkdir(parents=True,exist_ok=True)
    required=[ref/'catalogo_provincias.csv',ref/'limites_provincias.geojson',raw/'chirps_control_diario.csv']
    missing=[str(p) for p in required if not p.exists()]
    if missing: raise FileNotFoundError('Faltan insumos acordados: '+', '.join(missing))
    cat=pd.read_csv(required[0],dtype={'provincia_id':str})[['provincia_id','provincia']]
    geo=gpd.read_file(required[1]); geo['provincia_id']=geo.provincia_id.astype(str)
    assert len(cat)==24 and cat.provincia_id.is_unique and cat.notna().all().all()
    assert set(geo.provincia_id)==set(cat.provincia_id)
    norm=lambda s: ''.join(c for c in unicodedata.normalize('NFD',s.lower()) if not unicodedata.combining(c))
    assert 'galapagos' in set(cat.provincia.map(norm))
    geo=geo[['provincia_id','geometry']].to_crs(4326).dissolve(by='provincia_id').reset_index()
    assert geo.geometry.is_valid.all() and not geo.geometry.is_empty.any()
    provinces=geo.merge(cat,on='provincia_id',validate='one_to_one').reset_index(drop=True)
    control=pd.read_csv(required[2],dtype={'ym':str}).set_index('ym')
    assert control.index.is_unique and set(control.index)=={m.strftime('%Y%m') for m in MONTHS}
    rows=[]; inventory=[]; cache={}
    for m in MONTHS:
        ym=m.strftime('%Y%m'); expected=calendar.monthrange(m.year,m.month)[1]; ctrl=control.loc[ym]
        dates=set(str(ctrl.fechas).split(';')) if pd.notna(ctrl.fechas) else set()
        actual={d.strftime('%Y-%m-%d') for d in pd.date_range(m.start_time,m.end_time.normalize())}
        assert dates<=actual and int(ctrl.dias_esperados)==expected and int(ctrl.dias_disponibles)==len(dates)
        file=raw/f'chirps_v2_final_ecuador_{ym}.tif'
        if not file.exists(): raise FileNotFoundError(file)
        with rasterio.open(file) as src:
            key=(src.crs.to_string(),tuple(src.transform),src.height,src.width)
            if key not in cache: cache[key]=weights_for_grid(src,provinces)
            arr=src.read(1,masked=True).astype(float).filled(np.nan)
            if np.any(arr[np.isfinite(arr)]<0): raise ValueError(f'Negative valid rainfall: {file}')
            for (_,p),(r,c,w,total) in zip(provinces.iterrows(),cache[key]):
                v=arr[r,c]; valid=np.isfinite(v)&(len(dates)==expected)
                observed=w[valid].sum(); coverage=100*observed/total
                if coverage>100.0001: raise ValueError('Coverage exceeds 100%')
                coverage=min(100.,coverage)
                rows.append(dict(provincia_id=p.provincia_id,provincia=p.provincia,anio=m.year,mes=m.month,lluvia_mes_mm=np.average(v[valid],weights=w[valid]) if observed else np.nan,dias_esperados=expected,dias_disponibles=len(dates),area_observable_km2=observed,porcentaje_area_observable=coverage,estado_observacion=state(coverage),area_referencia_km2=total,fuente='CHIRPS',version='v2.0 Final'))
        inventory.append(dict(periodo=str(m),producto='daily aggregated monthly',version='v2.0 Final',banda='precipitation',unidad='mm/mes',coleccion=COLLECTION,fecha_descarga='',fecha_inventario=datetime.now(timezone.utc).date().isoformat(),archivo=file.name,tamano_bytes=file.stat().st_size,sha256=hashlib.sha256(file.read_bytes()).hexdigest()))
    df=antecedents(pd.DataFrame(rows)); keys=['provincia_id','anio','mes']
    assert len(df)==2880 and not df.duplicated(keys).any()
    assert df.porcentaje_area_observable.between(0,100).all()
    for col in ['lluvia_mes_mm','lluvia_mes_previo_mm','lluvia_2meses_previos_mm']:
        assert (df[col].dropna()>=0).all() and np.isfinite(df[col].dropna()).all()
    national=[]
    for (y,m),g in df.groupby(['anio','mes']):
        obs=g.area_observable_km2.sum(); total=g.area_referencia_km2.sum(); cov=100*obs/total
        valid=g.lluvia_mes_mm.notna() & g.area_observable_km2.gt(0)
        national.append(dict(anio=y,mes=m,lluvia_mes_mm=np.average(g.loc[valid,'lluvia_mes_mm'],weights=g.loc[valid,'area_observable_km2']) if obs else np.nan,area_observable_km2=obs,porcentaje_area_observable=min(100,cov),estado_observacion=state(cov),fuente='CHIRPS',version='v2.0 Final'))
    nat=pd.DataFrame(national); assert len(nat)==120
    df.to_csv(out/'lluvia_provincia_mes.csv',index=False); nat.to_csv(out/'lluvia_nacional_mes.csv',index=False)
    inv=pd.DataFrame(inventory); inventory_path=meta/'chirps_descargas.csv'
    if inventory_path.exists():
        old=pd.read_csv(inventory_path,dtype=str); dates=old.set_index('sha256').fecha_descarga.to_dict(); inv['fecha_descarga']=inv.sha256.map(dates).fillna('')
    inv.to_csv(inventory_path,index=False)
    loja=df[df.provincia.map(norm).eq('loja')]; assert len(loja)==120
    for label,g,name in [('Ecuador',nat,'nacional'),('Loja',loja,'loja')]:
        fig,ax=plt.subplots(figsize=(11,4)); ax.plot(pd.to_datetime(dict(year=g.anio,month=g.mes,day=1)),g.lluvia_mes_mm.where(g.estado_observacion.eq('completo')),color='#0924a5'); ax.set(title=f'Precipitación mensual — {label}, 2016–2025',ylabel='Precipitación (mm)',xlabel='Fecha'); fig.tight_layout(); fig.savefig(graphs/f'lluvia_{name}.png',dpi=160); plt.close(fig)
    fig,ax=plt.subplots(figsize=(8,4))
    for label,g,style in [('Ecuador',nat,'-'),('Loja',loja,'--')]:
        g[g.estado_observacion.eq('completo')].groupby('mes').lluvia_mes_mm.mean().reindex(range(1,13)).plot(ax=ax,color='#0924a5',linestyle=style,marker='o',label=label)
    ax.set(title='Ciclo mensual de precipitación, 2016–2025',xlabel='Mes',ylabel='Precipitación (mm)',xticks=range(1,13)); ax.legend(); fig.tight_layout(); fig.savefig(graphs/'ciclo_mensual.png',dpi=160); plt.close(fig)
    counts=df.estado_observacion.value_counts().to_string(); gal=df[df.provincia.map(norm).eq('galapagos')].estado_observacion.value_counts().to_string()
    (report/'calidad_lluvias.md').write_text(f'# Control de calidad CHIRPS\n\nFilas provinciales: {len(df)}; nacionales: {len(nat)}.\n\nEstados provinciales:\n```\n{counts}\n```\nGalápagos:\n```\n{gal}\n```\nSe utilizaron intersecciones en EPSG:6933 y ponderación por área válida. Completo: cobertura >=99.9999%; parcial: cobertura positiva inferior. Antecedentes solo de meses completos; gráficos excluyen parciales. No se imputaron faltantes. Fechas de descarga deben registrarse manualmente en inventario. Revisar manualmente enero 2016 y cambios de año antes de entregar. No se evaluó causalidad ni asociación con incendios.\n',encoding='utf-8')
    return df,nat

if __name__=='__main__':
    run(Path(__file__).resolve().parents[1])
