from rest_framework import serializers

from .models import Location, Pallet, Shuttle

# Pallet numbers and barcodes: letters, digits, dot, underscore, hyphen.
IDENTIFIER_PATTERN = r"^[A-Za-z0-9._-]+$"
IDENTIFIER_ERROR = "Use only letters, digits, '.', '_' or '-' (no spaces)."
MAX_QUANTITY = 1_000_000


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

    pallet_number = serializers.RegexField(IDENTIFIER_PATTERN, max_length=64, error_messages={"invalid": IDENTIFIER_ERROR})
    barcode = serializers.RegexField(IDENTIFIER_PATTERN, max_length=64, error_messages={"invalid": IDENTIFIER_ERROR})
    product_name = serializers.CharField(max_length=120)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY)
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

    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "status_label", "battery_percent", "updated_at"]
        read_only_fields = fields
