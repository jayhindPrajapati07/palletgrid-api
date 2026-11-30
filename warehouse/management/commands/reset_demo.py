"""DESTRUCTIVE: delete all pallet data in one named SQLite file, then re-seed.

Kept separate from `seed_demo` on purpose. It refuses to run unless the caller
names the exact SQLite file the app is configured to use, so it can never wipe
the hosted PostgreSQL database or a database chosen by accident.

    python manage.py reset_demo --sqlite-path /path/to/eval.sqlite3
"""

from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from warehouse.management.commands.seed_demo import SHUTTLE_START_BATTERY
from warehouse.models import Pallet, Shuttle, ShuttleActivity


class Command(BaseCommand):
    help = "Delete ALL pallets from the named SQLite evaluation database and re-seed demo data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--sqlite-path",
            required=True,
            help="Path of the SQLite database to reset. Must match the configured database.",
        )

    def handle(self, *args, **options):
        if connection.vendor != "sqlite":
            raise CommandError("reset_demo only works on a local SQLite database.")

        configured = Path(str(connection.settings_dict["NAME"])).resolve()
        requested = Path(options["sqlite_path"]).resolve()
        if configured != requested:
            raise CommandError(
                f"Refusing to reset: the app is configured for '{configured}', not '{requested}'."
            )

        # The shuttle log refers to pallets, so it goes first.
        ShuttleActivity.objects.all().delete()
        Shuttle.objects.update(battery_percent=SHUTTLE_START_BATTERY)
        deleted, _ = Pallet.objects.all().delete()
        self.stdout.write(f"Deleted {deleted} pallet record(s) and the shuttle log from {configured}.")
        call_command("seed_demo")
