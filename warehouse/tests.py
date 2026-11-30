from datetime import timedelta

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from warehouse import services
from warehouse.models import Location, Pallet

PASSWORD = "test-Password-123"

LOAD_BODY = {
    "pallet_number": "PAL-T1",
    "barcode": "BC-T1",
    "product_name": "Test product",
    "quantity": 10,
    "location": "B2",
}


class WarehouseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin1", password=PASSWORD, role=Role.ADMIN)
        cls.auditor = User.objects.create_user("auditor1", password=PASSWORD, role=Role.AUDITOR)
        cls.technician = User.objects.create_user("tech1", password=PASSWORD, role=Role.TECHNICIAN)

    def client_for(self, user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user)
        return client


class FloorTests(WarehouseTestCase):
    def test_floor_has_one_transfer_point_and_24_storage_locations(self):
        self.assertEqual(Location.objects.count(), 25)
        self.assertEqual(list(Location.objects.filter(is_transfer_point=True).values_list("code", flat=True)), ["A1"])
        self.assertEqual(services.storage_capacity(), 24)

    def test_anonymous_requests_are_rejected(self):
        self.assertEqual(APIClient().get("/api/locations/").status_code, 401)

    def test_health_needs_no_login(self):
        self.assertEqual(APIClient().get("/health/").status_code, 200)


class PermissionTests(WarehouseTestCase):
    def test_every_role_can_view_map_and_shuttle(self):
        call_command("seed_demo", verbosity=0, stdout=open("/dev/null", "w"))
        for user in (self.admin, self.auditor, self.technician):
            client = self.client_for(user)
            self.assertEqual(client.get("/api/locations/").status_code, 200)
            self.assertEqual(client.get("/api/shuttle/").status_code, 200)

    def test_auditor_is_read_only(self):
        client = self.client_for(self.auditor)
        self.assertEqual(client.post("/api/pallets/load/", LOAD_BODY, format="json").status_code, 403)
        self.assertEqual(client.post("/api/locations/B2/unload/").status_code, 403)
        self.assertEqual(Pallet.objects.count(), 0)

    def test_dashboard_is_for_auditor_and_admin_only(self):
        self.assertEqual(self.client_for(self.auditor).get("/api/dashboard/").status_code, 200)
        self.assertEqual(self.client_for(self.admin).get("/api/dashboard/").status_code, 200)
        self.assertEqual(self.client_for(self.technician).get("/api/dashboard/").status_code, 403)

    def test_user_administration_is_admin_only(self):
        self.assertEqual(self.client_for(self.admin).get("/api/users/").status_code, 200)
        self.assertEqual(self.client_for(self.auditor).get("/api/users/").status_code, 403)
        self.assertEqual(self.client_for(self.technician).get("/api/users/").status_code, 403)


class LoadUnloadTests(WarehouseTestCase):
    def setUp(self):
        self.client = self.client_for(self.technician)

    def load(self, **overrides):
        return self.client.post("/api/pallets/load/", {**LOAD_BODY, **overrides}, format="json")

    def test_load_then_unload(self):
        response = self.load()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["location"], "B2")

        cell = next(c for c in self.client.get("/api/locations/").data if c["code"] == "B2")
        self.assertEqual(cell["pallet"]["pallet_number"], "PAL-T1")

        response = self.client.post("/api/locations/B2/unload/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["in_stock"])
        cell = next(c for c in self.client.get("/api/locations/").data if c["code"] == "B2")
        self.assertIsNone(cell["pallet"])

    def test_cannot_load_into_occupied_location(self):
        self.load()
        response = self.load(pallet_number="PAL-T2", barcode="BC-T2")
        self.assertEqual(response.status_code, 409)

    def test_cannot_load_duplicate_pallet_number_or_barcode(self):
        self.load()
        self.assertEqual(self.load(barcode="BC-OTHER", location="C3").status_code, 409)
        self.assertEqual(self.load(pallet_number="PAL-OTHER", location="C3").status_code, 409)
        # Identity is case-insensitive.
        self.assertEqual(self.load(pallet_number="pal-t1", barcode="BC-X", location="C3").status_code, 409)

    def test_pallet_number_can_return_after_unload(self):
        self.load()
        self.client.post("/api/locations/B2/unload/")
        self.assertEqual(self.load(location="C3").status_code, 201)

    def test_cannot_load_into_transfer_point(self):
        self.assertEqual(self.load(location="A1").status_code, 400)

    def test_invalid_input_is_rejected(self):
        self.assertEqual(self.load(quantity=0).status_code, 400)
        self.assertEqual(self.load(quantity="many").status_code, 400)
        self.assertEqual(self.load(pallet_number="has space").status_code, 400)
        self.assertEqual(self.load(product_name="  ").status_code, 400)
        self.assertEqual(self.load(location="Z9").status_code, 400)
        self.assertEqual(Pallet.objects.count(), 0)

    def test_unload_empty_location_and_transfer_point(self):
        self.assertEqual(self.client.post("/api/locations/B2/unload/").status_code, 409)
        self.assertEqual(self.client.post("/api/locations/A1/unload/").status_code, 400)
        self.assertEqual(self.client.post("/api/locations/Z9/unload/").status_code, 404)

    def test_database_blocks_two_pallets_in_one_location(self):
        """The constraint holds even if application checks are bypassed."""
        location = Location.objects.get(code="B2")
        common = {"product_name": "x", "quantity": 1, "location": location, "loaded_by": self.technician}
        Pallet.objects.create(pallet_number="P1", barcode="B1", **common)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Pallet.objects.create(pallet_number="P2", barcode="B2", **common)


class HistoryTests(WarehouseTestCase):
    def test_history_counts_pallets_in_stock_at_end_of_each_day(self):
        now = timezone.now()
        location = {code: Location.objects.get(code=code) for code in ("B1", "C1")}
        common = {"product_name": "x", "quantity": 1, "loaded_by": self.technician}
        # In stock from 3 days ago until now.
        Pallet.objects.create(pallet_number="P1", barcode="B1", location=location["B1"],
                              loaded_at=now - timedelta(days=3), **common)
        # In stock from 5 days ago, unloaded 2 days ago.
        Pallet.objects.create(pallet_number="P2", barcode="B2", location=location["C1"],
                              loaded_at=now - timedelta(days=5), unloaded_at=now - timedelta(days=2),
                              unloaded_by=self.technician, **common)

        history = services.occupancy_history()

        self.assertEqual(len(history), 7)
        self.assertEqual(history[-1]["date"], timezone.localdate().isoformat())
        self.assertEqual([day["occupied"] for day in history], [0, 1, 1, 2, 1, 1, 1])
        self.assertTrue(all(day["occupied"] + day["free"] == 24 for day in history))

    def test_seed_is_idempotent_and_matches_documented_history(self):
        for _ in range(2):
            call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.assertEqual(User.objects.filter(username__startswith="demo_").count(), 3)
        self.assertEqual(Pallet.objects.count(), 14)
        self.assertEqual(
            [day["occupied"] for day in services.occupancy_history()], [6, 8, 6, 9, 8, 10, 10]
        )
