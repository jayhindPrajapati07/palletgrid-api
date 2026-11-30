from rest_framework import serializers

from .models import Location, Pallet, Shuttle, ShuttleActivity
from .services import LOW_BATTERY_THRESHOLD

# Pallet numbers and barcodes: letters, digits, dot, underscore, hyphen.
IDENTIFIER_PATTERN = r"^[A-Za-z0-9._-]+$"
IDENTIFIER_ERROR = "Use only letters, digits, '.', '_' or '-' (no spaces)."
MAX_QUANTITY = 1_000_000
# Longest pallet number / barcode accepted (the common barcode formats are shorter).
MAX_IDENTIFIER_LENGTH = 32
MAX_PRODUCT_NAME_LENGTH = 120


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source="location.code")
    loaded_by = serializers.CharField(source="loaded_by.username")
    unloaded_by = serializers.CharField(source="unloaded_by.username", default=None)
    in_stock = serializers.BooleanField()

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "product_name",
            "quantity",
            "location",
            "in_stock",
            "loaded_at",
            "loaded_by",
            "unloaded_at",
            "unloaded_by",
        ]
        read_only_fields = fields


class LoadPalletSerializer(serializers.Serializer):
    """Validates the Load dialog. State checks (occupied, duplicate) are in services."""

    pallet_number = serializers.RegexField(
        IDENTIFIER_PATTERN,
        max_length=MAX_IDENTIFIER_LENGTH,
        error_messages={
            "invalid": IDENTIFIER_ERROR,
            "max_length": f"Pallet number can be at most {MAX_IDENTIFIER_LENGTH} characters.",
        },
    )
    barcode = serializers.RegexField(
        IDENTIFIER_PATTERN,
        max_length=MAX_IDENTIFIER_LENGTH,
        error_messages={
            "invalid": IDENTIFIER_ERROR,
            "max_length": f"Barcode can be at most {MAX_IDENTIFIER_LENGTH} characters.",
        },
    )
    product_name = serializers.CharField(
        max_length=MAX_PRODUCT_NAME_LENGTH,
        error_messages={"max_length": f"Item name can be at most {MAX_PRODUCT_NAME_LENGTH} characters."},
    )
    quantity = serializers.IntegerField(
        min_value=1,
        max_value=MAX_QUANTITY,
        error_messages={
            "min_value": "Quantity must be a whole number of at least 1.",
            "max_value": f"Quantity can be at most {MAX_QUANTITY:,}.",
            "invalid": "Quantity must be a whole number of at least 1.",
        },
    )
    location = serializers.RegexField(
        r"^[A-Ea-e][1-5]$", error_messages={"invalid": "Choose a location from A1 to E5."}
    )

    def validate_pallet_number(self, value):
        # Case-insensitive identity: "pal-1" and "PAL-1" are the same pallet.
        return value.upper()

    def validate_barcode(self, value):
        return value.upper()

    def validate_location(self, value):
        return value.upper()


class LocationSerializer(serializers.ModelSerializer):
    """A map cell with the pallet currently stored there (or null)."""

    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "column", "row", "is_transfer_point", "pallet"]

    def get_pallet(self, location):
        pallet = self.context["pallets_by_location"].get(location.id)
        return PalletSerializer(pallet).data if pallet else None


class ShuttleSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display")
    low_battery = serializers.SerializerMethodField()
    battery_empty = serializers.SerializerMethodField()

    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "status_label", "battery_percent", "low_battery", "battery_empty", "updated_at"]
        read_only_fields = fields

    def get_low_battery(self, shuttle) -> bool:
        return shuttle.battery_percent < LOW_BATTERY_THRESHOLD

    def get_battery_empty(self, shuttle) -> bool:
        # At 0% load and unload are refused until the shuttle is charged.
        return shuttle.battery_percent == 0


class ShuttleActivitySerializer(serializers.ModelSerializer):
    """One line of the shuttle log. Pallet, location and route are empty for a charge."""

    kind_label = serializers.CharField(source="get_kind_display")
    pallet_number = serializers.CharField(source="pallet.pallet_number", default=None)
    location = serializers.CharField(source="location.code", default=None)
    steps = serializers.SerializerMethodField()
    by = serializers.CharField(source="performed_by.username")
    at = serializers.DateTimeField(source="created_at")

    class Meta:
        model = ShuttleActivity
        fields = [
            "id",
            "kind",
            "kind_label",
            "at",
            "by",
            "pallet_number",
            "location",
            "route",
            "steps",
            "through_occupied",
            "battery_before",
            "battery_after",
        ]
        read_only_fields = fields

    def get_steps(self, activity) -> int:
        return max(len(activity.route) - 1, 0)
