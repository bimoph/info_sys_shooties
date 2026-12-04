from datetime import timedelta
from django.utils import timezone


class PickupExpired(Exception):
    pass


def now():
    return timezone.localtime(timezone.now(), timezone.get_default_timezone())


def slots(current):
    end = current.replace(hour=17, minute=30, second=0, microsecond=0)
    step = timedelta(minutes=5)
    earliest = current + timedelta(minutes=10)
    slot = end - ((end - earliest) // step) * step
    while slot <= end:
        yield slot
        slot += step
