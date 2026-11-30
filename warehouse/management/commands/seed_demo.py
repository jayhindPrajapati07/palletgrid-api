"""Prepare demo accounts, the shuttle and sample pallet history.

Safe to run repeatedly: accounts are created or updated (never duplicated), and
sample pallets are only inserted into a warehouse that has no pallets at all,
so existing data is never overwritten or removed.
"""

import os
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from warehouse.models import Location, Pallet, Shuttle

# role -> (username env var, password env var, default username)
DEMO_ACCOUNTS = {
    Role.ADMIN: ("EVAL_ADMIN_USERNAME", "EVAL_ADMIN_PASSWORD", "demo_admin"),
    Role.AUDITOR: ("EVAL_AUDITOR_USERNAME", "EVAL_AUDITOR_PASSWORD", "demo_auditor"),
    Role.TECHNICIAN: ("EVAL_TECHNICIAN_USERNAME", "EVAL_TECHNICIAN_PASSWORD", "demo_technician"),
}

# Fixed sample history, expressed relative to the day the seed runs:
# (number, product, quantity, location, loaded N days ago, unloaded N days ago or None)
# Loads happen at 10:00 and unloads at 15:00 warehouse time.
# End-of-day occupancy this produces, oldest to newest: 6, 8, 6, 9, 8, 10, 10.
# The ten pallets left in stock are placed so that every free location can be
# reached from A1 without crossing an occupied one (the UI draws that route).
SAMPLE_PALLETS = [
    (1, "Copper wire spools", 40, "B1", 8, 6),
    (2, "Ceramic insulators", 120, "C1", 8, 4),
    (3, "Hydraulic hoses", 60, "D1", 8, 2),
    (4, "Steel fasteners M8", 5000, "E1", 8, None),
    (5, "Bearing assemblies", 200, "A3", 8, None),
    (6, "Packing foam sheets", 300, "B2", 6, 4),
    (7, "LED driver modules", 150, "C2", 6, None),
    (8, "Gear motors 24V", 36, "D4", 5, None),
    (9, "Aluminium brackets", 800, "E2", 5, None),
    (10, "Safety gloves (pairs)", 1000, "A4", 3, None),
    (11, "Conveyor rollers", 48, "C4", 3, None),
    (12, "Control cabinets", 6, "C1", 3, None),
    (13, "Lithium cell trays", 90, "D5", 1, None),
    (14, "Thermal paper rolls", 400, "E5", 1, None),
]


SHUTTLE_START_BATTERY = 100


class Command(BaseCommand):
    help = "Create/update demo accounts and add sample warehouse data (idempotent)."

    @transaction.atomic
    def handle(self, *args, **options):
        users = {role: self._ensure_account(role) for role in DEMO_ACCOUNTS}
        self._ensure_shuttle()
        self._ensure_sample_pallets(users[Role.TECHNICIAN])

    def _ensure_account(self, role):
        username_var, password_var, default_username = DEMO_ACCOUNTS[role]
        username = os.environ.get(username_var) or default_username
        password = os.environ.get(password_var)

        user, created = User.objects.get_or_create(username=username, defaults={"role": role})
        user.role = role
        user.is_active = True
        if role == Role.ADMIN:
            user.is_staff = True
            user.is_superuser = True

        if password:
            user.set_password(password)
            note = "password set from environment"
        elif created:
            # Never invent a default password: without one the account cannot log in.
            user.set_unusable_password()
            note = f"NO PASSWORD - set {password_var} and run seed_demo again"
        else:
            note = "password unchanged"
        user.save()

        self.stdout.write(f"{'Created' if created else 'Updated'} {role} account '{username}' ({note}).")
        return user

    def _ensure_shuttle(self):
        _, created = Shuttle.objects.get_or_create(
            identifier="SHUTTLE-01",
            defaults={"status": Shuttle.Status.IDLE, "battery_percent": SHUTTLE_START_BATTERY},
        )
        self.stdout.write("Created shuttle SHUTTLE-01." if created else "Shuttle already present.")

    def _ensure_sample_pallets(self, technician):
        if Pallet.objects.exists():
            self.stdout.write("Pallet data already present - sample history not added.")
            return

        today = timezone.localdate()
        locations = {location.code: location for location in Location.objects.all()}

        def at(days_ago, hour):
            day = today - timedelta(days=days_ago)
            return timezone.make_aware(datetime.combine(day, time(hour=hour)))

        for number, product, quantity, code, loaded_ago, unloaded_ago in SAMPLE_PALLETS:
            Pallet.objects.create(
                pallet_number=f"PAL-{number:04d}",
                barcode=f"890100000{number:04d}",
                product_name=product,
                quantity=quantity,
                location=locations[code],
                loaded_at=at(loaded_ago, 10),
                loaded_by=technician,
                unloaded_at=at(unloaded_ago, 15) if unloaded_ago is not None else None,
                unloaded_by=technician if unloaded_ago is not None else None,
            )
        self.stdout.write(f"Added {len(SAMPLE_PALLETS)} sample pallets with 7 days of history.")
