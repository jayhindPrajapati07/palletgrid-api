"""Warehouse business rules: loading, unloading and occupancy history.

Views stay thin and call these functions, so every rule lives in one place.
"""

from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound, ValidationError

from .models import Location, Pallet

HISTORY_DAYS = 7


class Conflict(APIException):
    """The request is valid but clashes with the current warehouse state."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


def storage_capacity() -> int:
    return Location.objects.filter(is_transfer_point=False).count()


def _get_storage_location(code: str) -> Location:
    try:
        # select_for_update locks the row on PostgreSQL so concurrent requests
        # for the same location queue up. SQLite ignores it (it serialises
        # writers anyway); the unique constraints cover both databases.
        location = Location.objects.select_for_update().get(code=code.upper())
    except Location.DoesNotExist:
        raise NotFound(f"Location {code} does not exist.")
    if location.is_transfer_point:
        raise ValidationError(
            {"location": f"{location.code} is the transfer point and cannot store a pallet."}
        )
    return location


@transaction.atomic
def load_pallet(*, user, pallet_number, barcode, product_name, quantity, location_code) -> Pallet:
    """Palletise at A1 and move the pallet to a free storage location."""
    location = _get_storage_location(location_code)
    in_stock = Pallet.objects.filter(unloaded_at__isnull=True)

    if in_stock.filter(location=location).exists():
        raise Conflict(f"Location {location.code} is already occupied.", code="location_occupied")
    if in_stock.filter(pallet_number=pallet_number).exists():
        raise Conflict(
            f"Pallet {pallet_number} is already in the warehouse.", code="duplicate_pallet_number"
        )
    if in_stock.filter(barcode=barcode).exists():
        raise Conflict(
            f"Barcode {barcode} is already on a pallet in the warehouse.", code="duplicate_barcode"
        )

    try:
        # The nested atomic block is a savepoint: if a concurrent request won
        # the race, the constraint error is contained and reported as a 409.
        with transaction.atomic():
            return Pallet.objects.create(
                pallet_number=pallet_number,
                barcode=barcode,
                product_name=product_name,
                quantity=quantity,
                location=location,
                loaded_by=user,
            )
    except IntegrityError:
        raise Conflict(
            "The warehouse changed while this load was being processed. Refresh and try again.",
            code="concurrent_change",
        )


@transaction.atomic
def unload_pallet(*, user, location_code) -> Pallet:
    """Return the pallet at a location to A1; it leaves warehouse stock."""
    location = _get_storage_location(location_code)
    pallet = (
        Pallet.objects.select_for_update()
        .filter(location=location, unloaded_at__isnull=True)
        .first()
    )
    if pallet is None:
        raise Conflict(f"Location {location.code} has no pallet to unload.", code="location_empty")
    pallet.unloaded_at = timezone.now()
    pallet.unloaded_by = user
    pallet.save(update_fields=["unloaded_at", "unloaded_by"])
    return pallet


def occupied_count_at(moment: datetime) -> int:
    """Number of pallets that were in stock at a given instant."""
    return (
        Pallet.objects.filter(loaded_at__lte=moment)
        .exclude(unloaded_at__lte=moment)
        .count()
    )


def occupancy_history(days: int = HISTORY_DAYS) -> list[dict]:
    """Occupied/free storage locations for each of the last `days` calendar days.

    A day's value is the state at the END of that day (midnight starting the
    next day) in the warehouse time zone. Today is still in progress, so its
    value is the state right now. Values are derived from pallet load/unload
    timestamps, so history always agrees with the live map.
    """
    capacity = storage_capacity()
    now = timezone.now()
    today = timezone.localdate()
    history = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        end_of_day = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min))
        occupied = occupied_count_at(min(end_of_day, now))
        history.append({"date": day.isoformat(), "occupied": occupied, "free": capacity - occupied})
    return history
