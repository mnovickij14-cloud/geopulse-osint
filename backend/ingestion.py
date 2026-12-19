"""Preview-only extraction. Client confirmation consumes an opaque server-side draft."""
import base64
import binascii
import hashlib
import re

from . import ai_analyzer, demo
from .models import DocumentAnalysis
from .spatial import parse_coordinates

CATEGORY_TYPES = {'transport':'movement','infrastructure':'infrastructure','emergency':'explosion',
                  'environment':'info','monitoring':'info'}


def validate_image(body):
    if not body.image_base64:
        if body.media_type:
            raise ValueError('Тип зображення заданий без зображення.')
        return None
    if not body.media_type:
        raise ValueError('Укажіть MIME-тип зображення.')
    try:
        data = base64.b64decode(body.image_base64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError('Некоректний base64.') from None
    if not 12 <= len(data) <= 4*1024*1024:
        raise ValueError('Зображення має бути не більшим за 4 МіБ.')
    signatures = {'image/png':data.startswith(b'\x89PNG\r\n\x1a\n'),
                  'image/jpeg':data.startswith(b'\xff\xd8\xff'),
                  'image/webp':data.startswith(b'RIFF') and data[8:12]==b'WEBP'}
    if not signatures[body.media_type]:
        raise ValueError('Вміст файлу не відповідає PNG/JPEG/WebP MIME-типу.')
    # Bound PNG dimensions early. The provider performs full image decoding in LIVE.
    if body.media_type == 'image/png':
        if len(data)<24 or data[12:16]!=b'IHDR':
            raise ValueError('Некоректний PNG-заголовок.')
        width, height = int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')
        if not width or not height or width*height > 20_000_000:
            raise ValueError('PNG перевищує 20 мегапікселів або має некоректний розмір.')
    return hashlib.sha256(data).hexdigest()


def local_analysis(text, has_image):
    lowered=text.casefold()
    category='monitoring'
    for name, pattern in [('transport',r'транспорт|логіст|дорог|міст\b|поїзд'),('infrastructure',r'електр|енергі|мереж|водопостач|інфраструкт'),('environment',r'погод|повін|забруд|еколог|дощ|вітер'),('emergency',r'пожеж|аварі|надзвичай')]:
        if re.search(pattern,lowered):
            category=name;break
    # Match fixture place names only; DEMO never calls a geocoder or simulates OCR.
    places=[f for f in demo.FIXTURES if f[0] and f[0].casefold() in lowered]
    city=places[0][0] if len(places)==1 else None
    region=places[0][1] if len(places)==1 else None
    return DocumentAnalysis(summary='DEMO / неперевірений навчальний ввід: '+(text.strip()[:450] or 'Зображення прийнято. У DEMO його вміст не розпізнається.'),
        category=category,severity='low',location_name=city,region_name=region,coordinate_text=None,
        uncertainty='Локальний DEMO-розбір без Claude. Зображення не OCR-розпізнане; координати беруться лише з тексту.' if has_image else 'Локальні правила DEMO; зміст і джерело незалежно не перевірені.')


async def preview(body, geocoder):
    digest=validate_image(body)
    text=body.text.strip()
    if not text and not digest:
        raise ValueError('Вставте текст або додайте зображення.')
    if body.source_confidence != 'approximate' and not body.source_note.strip():
        raise ValueError('Для оцінки джерела «Висока/Середня» додайте обґрунтування.')
    explicit=parse_coordinates(text) if text else None
    analysis = local_analysis(text,bool(digest)) if body.mode=='demo' else await ai_analyzer.analyze_document(body)
    warnings=[analysis.uncertainty, 'Точність запису координат не підтверджує точність місця події або достовірність джерела.']
    geo=explicit
    if body.mode=='live' and analysis.coordinate_text:
        extracted=parse_coordinates(analysis.coordinate_text)
        if not extracted:
            raise ValueError('Claude повернув нерозпізнаний координатний запис. Перевірте документ.')
        if explicit:
            # Reject conflicting OCR/text locations; do not silently select one.
            parse_coordinates(text+"\n"+analysis.coordinate_text)
        else:
            geo=extracted
        if digest and not explicit:
            geo['geo_accuracy']='medium'
            warnings.append('Координати прочитані AI/OCR. Звірте кожну цифру з оригіналом.')
    if not geo and analysis.location_name:
        if body.mode=='demo':
            fixture=next((f for f in demo.FIXTURES if f[0]==analysis.location_name),None)
            if fixture:
                from .geocoder import to_mgrs
                geo={'lat':fixture[2],'lon':fixture[3],'mgrs_coords':to_mgrs(fixture[2],fixture[3]),'geocode_status':'area_centroid','geo_accuracy':'approximate'}
        else:
            import asyncio
            try:
                geo=await asyncio.to_thread(geocoder.resolve,analysis.location_name)
            except Exception:
                warnings.append('Геокодер недоступний. Запис залишиться без координат.')
    event={'source_name':body.source_name.strip() or 'Ручний звіт',
           'raw_text':text+ ('\n[image sha256:'+digest+']' if digest else ''),
           'summary':analysis.summary,'event_type':CATEGORY_TYPES[analysis.category],
           'category':analysis.category,'severity':analysis.severity,'location_name':analysis.location_name,
           'region_name':analysis.region_name,'source_url':None,'published_at':None,'is_demo':int(body.mode=='demo'),
           'lat':None,'lon':None,'mgrs_coords':None,'coordinate_resolution_m':None,'coordinate_format':None,
           'geocode_status':'unresolved','geo_accuracy':'approximate',
           'source_confidence':body.source_confidence,'source_note':body.source_note.strip() or 'Незалежна перевірка відсутня.'}
    if geo:
        event.update({k:v for k,v in geo.items() if k!='region_name' or v is not None})
    if not geo:
        warnings.append('Місце не визначено. Підтвердження збереже запис у стрічці без маркера.')
    return event,warnings
