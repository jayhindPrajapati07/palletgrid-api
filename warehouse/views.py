from django.db.models import Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdmin, IsTechnicianOrAdmin

from . import services
from .models import Location, Pallet, Shuttle, ShuttleActivity
from .serializers import (
    LoadPalletSerializer,
    LocationSerializer,
    PalletSerializer,
    ShuttleActivitySerializer,
    ShuttleSerializer,
)

RECENT_ACTIVITY_LIMIT = 20
SHUTTLE_LOG_LIMIT = 30


def pallet_with_trip(pallet, trip) -> dict:
    """Load/unload response: the pallet plus the shuttle trip that carried it."""
    data = PalletSerializer(pallet).data
    data["trip"] = ShuttleActivitySerializer(trip).data if trip else None
    return data


def in_stock_pallets():
    return Pallet.objects.filter(unloaded_at__isnull=True).select_related(
        "location", "loaded_by", "unloaded_by"
    )


class LocationListView(APIView):
    """The warehouse map: all 25 locations with their current pallet. Any role."""

    def get(self, request):
        pallets_by_location = {p.location_id: p for p in in_stock_pallets()}
        serializer = LocationSerializer(
            Location.objects.all(), many=True, context={"pallets_by_location": pallets_by_location}
        )
        return Response(serializer.data)


class LoadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = LoadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pallet, trip = services.load_pallet(
            user=request.user,
            pallet_number=data["pallet_number"],
            barcode=data["barcode"],
            product_name=data["product_name"],
            quantity=data["quantity"],
            location_code=data["location"],
        )
        return Response(pallet_with_trip(pallet, trip), status=status.HTTP_201_CREATED)


class UnloadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request, code):
        pallet, trip = services.unload_pallet(user=request.user, location_code=code)
        return Response(pallet_with_trip(pallet, trip))


class ShuttleView(APIView):
    """The single shuttle's stored identifier, status and battery. Any role."""

    def get(self, request):
        shuttle = Shuttle.objects.order_by("id").first()
        if shuttle is None:
            raise NotFound("No shuttle has been configured. Run `python manage.py seed_demo`.")
        return Response(ShuttleSerializer(shuttle).data)


class ShuttleActivityView(APIView):
    """The shuttle log, newest first: trips with their route, and charges. Any role."""

    def get(self, request):
        entries = ShuttleActivity.objects.select_related("pallet", "location", "performed_by")
        return Response(ShuttleActivitySerializer(entries[:SHUTTLE_LOG_LIMIT], many=True).data)


class ShuttleChargeView(APIView):
    """Charge the shuttle to 100%. Only the roles that operate it."""

    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        return Response(ShuttleSerializer(services.charge_shuttle(user=request.user)).data)


class DashboardView(APIView):
    """Auditor dashboard: current statistics, 7-day history and inspection data."""

    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        pallets = list(in_stock_pallets().order_by("location__row", "location__column"))
        capacity = services.storage_capacity()
        occupied = len(pallets)

        return Response(
            {
                "generated_at": timezone.now(),
                "time_zone": timezone.get_current_timezone_name(),
                "current": {
                    "capacity": capacity,
                    "occupied": occupied,
                    "free": capacity - occupied,
                    "occupancy_percent": round(100 * occupied / capacity) if capacity else 0,
                    "total_quantity": sum(p.quantity for p in pallets),
                    "distinct_products": len({p.product_name for p in pallets}),
                },
                "history": services.occupancy_history(),
                "pallets": PalletSerializer(pallets, many=True).data,
                "recent_activity": self._recent_activity(),
            }
        )

    @staticmethod
    def _recent_activity():
        """Latest load and unload events, newest first, built from pallet rows."""
        related = ("location", "loaded_by", "unloaded_by")
        loads = Pallet.objects.select_related(*related).order_by("-loaded_at")[:RECENT_ACTIVITY_LIMIT]
        unloads = (
            Pallet.objects.select_related(*related)
            .filter(unloaded_at__isnull=False)
            .order_by("-unloaded_at")[:RECENT_ACTIVITY_LIMIT]
        )
        events = [
            {
                "type": "load",
                "at": p.loaded_at,
                "by": p.loaded_by.username,
                "pallet_number": p.pallet_number,
                "product_name": p.product_name,
                "location": p.location.code,
            }
            for p in loads
        ] + [
            {
                "type": "unload",
                "at": p.unloaded_at,
                "by": p.unloaded_by.username if p.unloaded_by else None,
                "pallet_number": p.pallet_number,
                "product_name": p.product_name,
                "location": p.location.code,
            }
            for p in unloads
        ]
        events.sort(key=lambda event: event["at"], reverse=True)
        return events[:RECENT_ACTIVITY_LIMIT]
