from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

COLUMNS = "ABCDE"
ROWS = (1, 2, 3, 4, 5)
TRANSFER_POINT_CODE = "A1"


class Location(models.Model):
    """One cell of the 5x5 floor. The 25 rows are created by a data migration."""

    code = models.CharField(max_length=2, unique=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]

    def __str__(self):
        return self.code


class Pallet(models.Model):
    """One stay of a pallet in the warehouse, from load to unload.

    A pallet is "in stock" while `unloaded_at` is NULL. Unloading keeps the row
    (with its timestamps) so that occupancy history can be reconstructed; a
    pallet number that later returns to the warehouse gets a new row.
    """

    pallet_number = models.CharField(max_length=64)
    barcode = models.CharField(max_length=64)
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="pallets")

    loaded_at = models.DateTimeField(default=timezone.now)
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="loaded_pallets"
    )
    unloaded_at = models.DateTimeField(null=True, blank=True)
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="unloaded_pallets",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-loaded_at"]
        constraints = [
            # The database itself guarantees the core warehouse rules, so two
            # simultaneous requests cannot both succeed even if both pass the
            # application-level checks.
            models.UniqueConstraint(
                fields=["location"],
                condition=Q(unloaded_at__isnull=True),
                name="one_in_stock_pallet_per_location",
            ),
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=Q(unloaded_at__isnull=True),
                name="unique_in_stock_pallet_number",
            ),
            models.UniqueConstraint(
                fields=["barcode"],
                condition=Q(unloaded_at__isnull=True),
                name="unique_in_stock_barcode",
            ),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="pallet_quantity_at_least_one"),
        ]

    @property
    def in_stock(self) -> bool:
        return self.unloaded_at is None

    def __str__(self):
        return f"{self.pallet_number} @ {self.location_id}"


class Shuttle(models.Model):
    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        MOVING = "moving", "Moving"
        CHARGING = "charging", "Charging"
        FAULT = "fault", "Fault"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IDLE)
    battery_percent = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(battery_percent__lte=100), name="shuttle_battery_at_most_100"
            ),
        ]

    def __str__(self):
        return self.identifier


class ShuttleActivity(models.Model):
    """One line of the shuttle's log: a load trip, an unload trip or a charge."""

    class Kind(models.TextChoices):
        LOAD = "load", "Load"
        UNLOAD = "unload", "Unload"
        CHARGE = "charge", "Charge"

    shuttle = models.ForeignKey(Shuttle, on_delete=models.CASCADE, related_name="activity")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    # Empty for a charge.
    pallet = models.ForeignKey(Pallet, on_delete=models.PROTECT, null=True, blank=True)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True)
    # Cells in travel order: A1 -> location for a load, location -> A1 for an unload.
    route = models.JSONField(default=list)
    through_occupied = models.BooleanField(default=False)
    battery_before = models.PositiveSmallIntegerField()
    battery_after = models.PositiveSmallIntegerField()
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.kind} {self.created_at:%Y-%m-%d %H:%M}"
