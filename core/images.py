from io import BytesIO

from django.http import FileResponse
from PIL import Image, ImageOps


def private(response):
    response['Cache-Control'] = 'private, no-store'
    response['X-Robots-Tag'] = 'noindex, nofollow'
    response['Referrer-Policy'] = 'no-referrer'
    return response


def photo_response(field):
    """Отдать уменьшенную копию без EXIF и координат съёмки."""
    output = BytesIO()
    with field.open('rb') as source, Image.open(source) as picture:
        picture = ImageOps.exif_transpose(picture)
        picture.thumbnail((1200, 1200))
        picture.convert('RGB').save(output, format='JPEG', quality=88)
    output.seek(0)
    return private(FileResponse(output, content_type='image/jpeg'))


def file_response(field, title):
    """Отдать документ как файл для скачивания."""
    name = f"{title}.{field.name.rsplit('.', 1)[-1]}"
    return private(FileResponse(field.open('rb'), as_attachment=True, filename=name, content_type='application/octet-stream'))
