"""Location checks for trusted attendance (27 Nov 2026).

Office check-in rule: the device location must be inside an active office's circle.
A little of the device's own uncertainty is allowed (up to ACCURACY_ALLOWANCE_M), and very
imprecise locations (worse than MAX_ACCURACY_M, e.g. a desktop guessing from its internet line)
are refused with a clear message.
"""
import math
from decimal import Decimal, InvalidOperation

MAX_ACCURACY_M = 300
ACCURACY_ALLOWANCE_M = 50


def distance_m(lat1, lng1, lat2, lng2):
    """Straight-line distance in metres between two points (haversine)."""
    r = 6371000.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dp = p2 - p1
    dl = math.radians(float(lng2) - float(lng1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def read_location(data):
    """(lat, lng, accuracy) from the request, or None if not sent / not valid."""
    try:
        lat = Decimal(str(data.get('latitude'))).quantize(Decimal('0.000001'))
        lng = Decimal(str(data.get('longitude'))).quantize(Decimal('0.000001'))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    try:
        acc = max(0, int(round(float(data.get('accuracy') or 0))))
    except (TypeError, ValueError):
        acc = 0
    return lat, lng, acc


def nearest_office(lat, lng):
    """(office, distance in metres) of the closest active office, or (None, None)."""
    from .models import OfficeLocation
    best = (None, None)
    for office in OfficeLocation.objects.filter(is_active=True):
        d = distance_m(lat, lng, office.latitude, office.longitude)
        if best[1] is None or d < best[1]:
            best = (office, d)
    return best


def is_inside(office, distance, accuracy):
    return distance <= office.radius_m + min(accuracy or 0, ACCURACY_ALLOWANCE_M)
