"""Warehouse business rules: loading, unloading and occupancy history.

Views stay thin and call these functions, so every rule lives in one place.
"""

from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound, ValidationError

from . import routing
from .models import Location, Pallet, Shuttle, ShuttleActivity

HISTORY_DAYS = 7
# Shuttle battery model: every load or unload trip uses a fixed share of the
# battery. Below the threshold the UI asks the user to charge the shuttle; at
# 0% the shuttle cannot move, so load and unload are refused until it is charged.
BATTERY_DRAIN_PER_TRIP = 5
LOW_BATTERY_THRESHOLD = 10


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


def _require_battery() -> None:
    """Refuse the operation when the shuttle battery is empty.

    Called first in load/unload. It also locks the shuttle row, so two
    operations cannot both spend the last of the battery.
    """
    shuttle = Shuttle.objects.select_for_update().order_by("id").first()
    if shuttle is not None and shuttle.battery_percent == 0:
        raise Conflict(
            "The shuttle battery is empty. Charge the shuttle before loading or unloading.",
            code="shuttle_battery_empty",
        )


def _record_trip(*, kind, pallet, user) -> ShuttleActivity | None:
    """Drain the battery for one trip and log it with the route the shuttle took.

    Called inside the load/unload transaction, so the stock change, the battery
    change and the log line are saved together or not at all.
    """
    shuttle = Shuttle.objects.select_for_update().order_by("id").first()
    if shuttle is None:  # no shuttle configured: stock still works, nothing to log
        return None

    occupied = Pallet.objects.filter(unloaded_at__isnull=True).values_list("location__code", flat=True)
    route = routing.shortest_route(pallet.location.code, occupied)
    # A load travels A1 -> location; an unload brings the pallet back the same way.
    path = route.path if kind == ShuttleActivity.Kind.LOAD else route.path[::-1]

    battery_before = shuttle.battery_percent
    shuttle.battery_percent = max(0, battery_before - BATTERY_DRAIN_PER_TRIP)
    shuttle.save(update_fields=["battery_percent", "updated_at"])

    return ShuttleActivity.objects.create(
        shuttle=shuttle,
        kind=kind,
        pallet=pallet,
        location=pallet.location,
        route=path,
        through_occupied=route.through_occupied,
        battery_before=battery_before,
        battery_after=shuttle.battery_percent,
        performed_by=user,
    )


@transaction.atomic
def charge_shuttle(*, user) -> Shuttle:
    """Charge the shuttle to 100% (instant, like every operation here) and log it."""
    shuttle = Shuttle.objects.select_for_update().order_by("id").first()
    if shuttle is None:
        raise NotFound("No shuttle has been configured. Run `python manage.py seed_demo`.")
    if shuttle.battery_percent < 100:
        battery_before = shuttle.battery_percent
        shuttle.battery_percent = 100
        shuttle.save(update_fields=["battery_percent", "updated_at"])
        ShuttleActivity.objects.create(
            shuttle=shuttle,
            kind=ShuttleActivity.Kind.CHARGE,
            battery_before=battery_before,
            battery_after=100,
            performed_by=user,
        )
    return shuttle


@transaction.atomic
def load_pallet(
    *, user, pallet_number, barcode, product_name, quantity, location_code
) -> tuple[Pallet, ShuttleActivity | None]:
    """Palletise at A1 and move the pallet to a free storage location.

    Returns the new pallet and the shuttle trip that carried it.
    """
    _require_battery()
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
            pallet = Pallet.objects.create(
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
    return pallet, _record_trip(kind=ShuttleActivity.Kind.LOAD, pallet=pallet, user=user)


@transaction.atomic
def unload_pallet(*, user, location_code) -> tuple[Pallet, ShuttleActivity | None]:
    """Return the pallet at a location to A1; it leaves warehouse stock.

    Returns the pallet and the shuttle trip that carried it.
    """
    _require_battery()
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
    return pallet, _record_trip(kind=ShuttleActivity.Kind.UNLOAD, pallet=pallet, user=user)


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
