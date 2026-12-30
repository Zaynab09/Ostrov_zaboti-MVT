import hashlib
import math
import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

DISTRICTS = ("Исмоили Сомони", "Сино", "Фирдавси", "Шохмансур", "Шохин")
EARTH_M = 6371008.8


class Located(models.Model):
    latitude = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)])
    longitude = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-180), MaxValueValidator(180)])
    district = models.CharField(max_length=60, blank=True, choices=[(d, d) for d in DISTRICTS], db_index=True)

    class Meta:
        abstract = True


def public_center(lat, lng, seed: uuid.UUID):
    if lat is None or lng is None:
        return None, None
    # A per-notice secret keeps the displacement stable across reads and edits.
    digest = hashlib.sha256(seed.bytes).digest()
    distance = (150 + 150 * int.from_bytes(digest[:8], "big") / 2**64) / EARTH_M
    bearing = 2 * math.pi * int.from_bytes(digest[8:16], "big") / 2**64
    phi = math.radians(lat)
    dest = math.asin(math.sin(phi)*math.cos(distance) + math.cos(phi)*math.sin(distance)*math.cos(bearing))
    delta = math.atan2(math.sin(bearing)*math.sin(distance)*math.cos(phi), math.cos(distance)-math.sin(phi)*math.sin(dest))
    return math.degrees(dest), (lng + math.degrees(delta) + 180) % 360 - 180


def distance_km(lat, lng, other_lat, other_lng):
    a = math.sin(math.radians(other_lat-lat)/2)**2 + math.cos(math.radians(lat))*math.cos(math.radians(other_lat))*math.sin(math.radians(other_lng-lng)/2)**2
    return 2 * EARTH_M / 1000 * math.asin(math.sqrt(min(1, a)))


def nearby(rows, center, private=False):
    lat, lng = ("public_latitude", "public_longitude") if private else ("latitude", "longitude")
    rows = rows.exclude(**{lat: None}).exclude(**{lng: None})
    if not center:
        return rows
    y, x, km = center
    return [item for item in rows if distance_km(y, x, getattr(item, lat), getattr(item, lng)) <= km]


def osm_link(latitude, longitude):
    """Ссылка на точку на карте OpenStreetMap."""
    return f'https://www.openstreetmap.org/?mlat={latitude:.6f}&mlon={longitude:.6f}#map=17/{latitude:.6f}/{longitude:.6f}'
