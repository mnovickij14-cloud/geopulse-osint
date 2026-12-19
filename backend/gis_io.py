"""Small, non-fetching GeoJSON/KML interchange. Imports never create event rows."""
import json
import math
import re
import xml.etree.ElementTree as ET

from .geometry import position,validate_polygon

NS='http://www.opengis.net/kml/2.2'
MAX_FEATURES=500
MAX_POSITIONS=10000


def properties(source):
    if source is None:return {}
    if not isinstance(source,dict) or len(source)>40:raise ValueError('Некоректні властивості об’єкта (максимум 40).')
    result={}
    for key,value in source.items():
        if not isinstance(key,str) or len(key)>120:raise ValueError('Завелике ім’я властивості.')
        if value is not None and (isinstance(value,(list,dict)) or not isinstance(value,(str,int,float,bool))):
            raise ValueError('Підтримуються лише прості текстові та числові властивості.')
        if isinstance(value,str) and len(value)>6000:raise ValueError('Завелике значення властивості.')
        if isinstance(value,float) and not math.isfinite(value):raise ValueError('Властивості не можуть містити NaN/Infinity.')
        result[key]=value
    return result


def normalize(data):
    if not isinstance(data,dict) or data.get('crs') is not None:
        raise ValueError('Потрібен GeoJSON WGS84 без нестандартного CRS.')
    if data.get('type')=='FeatureCollection':items=data.get('features')
    elif data.get('type')=='Feature':items=[data]
    else:items=[{'type':'Feature','geometry':data,'properties':{}}]
    if not isinstance(items,list) or not items or len(items)>MAX_FEATURES:
        raise ValueError('Потрібно 1–500 геооб’єктів.')
    features=[];count=0
    def points(seq,min_count):
        nonlocal count
        if not isinstance(seq,list) or not min_count<=len(seq)<=2000:raise ValueError('Некоректна кількість вершин.')
        value=[position(p) for p in seq];count+=len(value)
        if count>MAX_POSITIONS:raise ValueError('Максимум 10000 координат на файл.')
        return value
    def geometry(value,depth=0):
        nonlocal count
        if not isinstance(value,dict) or depth>1:raise ValueError('Некоректна геометрія.')
        kind=value.get('type');coords=value.get('coordinates')
        if kind=='Point':
            p=position(coords);count+=1;return [{'type':kind,'coordinates':p}]
        if kind=='LineString':return [{'type':kind,'coordinates':points(coords,2)}]
        if kind=='Polygon':
            if not isinstance(coords,list) or len(coords)>8:raise ValueError('Некоректні кільця полігону.')
            rings=validate_polygon(coords);count+=sum(map(len,rings))
            return [{'type':kind,'coordinates':rings}]
        mapping={'MultiPoint':'Point','MultiLineString':'LineString','MultiPolygon':'Polygon'}
        if kind in mapping and isinstance(coords,list) and 1<=len(coords)<=MAX_FEATURES:
            return [g for c in coords for g in geometry({'type':mapping[kind],'coordinates':c},depth+1)]
        raise ValueError('Підтримуються Point, LineString, Polygon та їхні Multi-варіанти.')
    for feature in items:
        if not isinstance(feature,dict) or feature.get('type')!='Feature':raise ValueError('Некоректний GeoJSON Feature.')
        props=properties(feature.get('properties'))
        for geo in geometry(feature.get('geometry')):
            features.append({'type':'Feature','geometry':geo,'properties':dict(props)})
            if len(features)>MAX_FEATURES or count>MAX_POSITIONS:raise ValueError('Перевищено ліміт геометрій або координат.')
    return {'type':'FeatureCollection','features':features}


def local(tag):return tag.rsplit('}',1)[-1]


def parse_coordinates(text):
    result=[]
    for token in (text or '').split():
        values=token.split(',')
        if not 2<=len(values)<=3:raise ValueError('Некоректний KML coordinate tuple.')
        try:result.append(position([float(v) for v in values]))
        except (ValueError,OverflowError):raise ValueError('Некоректні координати KML.') from None
        if len(result)>MAX_POSITIONS:raise ValueError('Завеликий KML.')
    return result


def import_kml(content):
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)',content,re.I):raise ValueError('DTD та XML entities заборонені.')
    try:root=ET.fromstring(content)
    except (ET.ParseError,ValueError):raise ValueError('Некоректний XML/KML.') from None
    if root.tag!=f'{{{NS}}}kml':raise ValueError('Потрібен KML 2.2 у стандартному просторі імен.')
    nodes=list(root.iter())
    if len(nodes)>30000:raise ValueError('Забагато XML-елементів.')
    if any(local(node.tag) in {'NetworkLink','NetworkLinkControl','Model','Track','Update'} for node in nodes):
        raise ValueError('Мережеві посилання, моделі й динамічні KML-треки не підтримуються; нічого не завантажено.')
    features=[]
    def parse_geo(node):
        kind=local(node.tag)
        if kind in {'Point','LineString'}:
            coords=node.find(f'{{{NS}}}coordinates')
            points=parse_coordinates(coords.text if coords is not None else '')
            if kind=='Point':
                if len(points)!=1:raise ValueError('KML Point має містити одну координату.')
                return [{'type':'Point','coordinates':points[0]}]
            return [{'type':'LineString','coordinates':points}]
        if kind=='Polygon':
            rings=[]
            outer=node.find(f'{{{NS}}}outerBoundaryIs')
            if outer is None:raise ValueError('Немає зовнішнього кільця KML Polygon.')
            for boundary in [outer,*node.findall(f'{{{NS}}}innerBoundaryIs')]:
                coord=boundary.find(f'{{{NS}}}LinearRing/{{{NS}}}coordinates')
                rings.append(parse_coordinates(coord.text if coord is not None else ''))
            return [{'type':'Polygon','coordinates':rings}]
        if kind=='MultiGeometry':
            return [g for child in node for g in parse_geo(child)]
        raise ValueError('Непідтримувана геометрія KML.')
    for mark in root.iter(f'{{{NS}}}Placemark'):
        props={}
        for name in ('name','description'):
            elem=mark.find(f'{{{NS}}}{name}')
            if elem is not None:props[name]=''.join(elem.itertext())[:6000]
        for item in mark.findall(f'{{{NS}}}ExtendedData/{{{NS}}}Data'):
            name=item.get('name');value=item.find(f'{{{NS}}}value')
            if name and value is not None and name not in props:props[name]=value.text or ''
        geos=[node for node in mark if local(node.tag) in {'Point','LineString','Polygon','MultiGeometry'}]
        if len(geos)!=1:raise ValueError('Placemark має містити одну підтримувану геометрію.')
        for geo in parse_geo(geos[0]):features.append({'type':'Feature','properties':props,'geometry':geo})
        if len(features)>MAX_FEATURES:raise ValueError('Максимум 500 геооб’єктів.')
    return normalize({'type':'FeatureCollection','features':features})


def import_file(format,content):
    if len(content.encode('utf-8'))>1_000_000:raise ValueError('Максимальний розмір файлу — 1 МБ UTF-8.')
    if format=='kml':return import_kml(content)
    try:data=json.loads(content)
    except (ValueError,RecursionError):raise ValueError('Некоректний JSON.') from None
    return normalize(data)


def export_kml(data):
    data=normalize(data)
    ET.register_namespace('',NS)
    def child(parent,name,text=None):
        node=ET.SubElement(parent,f'{{{NS}}}{name}')
        if text is not None:node.text=str(text)
        return node
    root=ET.Element(f'{{{NS}}}kml');document=child(root,'Document')
    child(document,'name','GeoPulse 3.0 — civil GIS export')
    for feature in data['features']:
        props=feature['properties'];mark=child(document,'Placemark')
        child(mark,'name',props.get('name') or props.get('location_name') or f"Запис {props.get('id','')}")
        child(mark,'description',props.get('description') or props.get('summary') or 'Геометричний шар GeoPulse; перевірте походження даних.')
        extended=child(mark,'ExtendedData')
        for key,value in props.items():
            elem=child(extended,'Data');elem.set('name',key);child(elem,'value',json.dumps(value,ensure_ascii=False) if not isinstance(value,str) else value)
        geo=feature['geometry'];node=child(mark,geo['type'])
        def coords(parent,points):child(parent,'coordinates',' '.join(','.join(str(v) for v in p) for p in points))
        if geo['type']=='Point':coords(node,[geo['coordinates']])
        elif geo['type']=='LineString':coords(node,geo['coordinates'])
        else:
            for i,ring in enumerate(geo['coordinates']):
                boundary=child(node,'outerBoundaryIs' if i==0 else 'innerBoundaryIs');coords(child(boundary,'LinearRing'),ring)
    return ET.tostring(root,encoding='unicode',xml_declaration=True)
