"""Create the fixed 5x5 floor: A1 (transfer point) plus 24 storage locations.

The floor layout is part of the system's structure rather than demo data, so it
lives in a migration: every database has the grid as soon as it is migrated.
"""

from django.db import migrations

COLUMNS = "ABCDE"
ROWS = (1, 2, 3, 4, 5)
TRANSFER_POINT_CODE = "A1"


def create_locations(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    for row in ROWS:
        for column in COLUMNS:
            code = f"{column}{row}"
            Location.objects.get_or_create(
                code=code,
                defaults={
                    "column": column,
                    "row": row,
                    "is_transfer_point": code == TRANSFER_POINT_CODE,
                },
            )


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]

    operations = [migrations.RunPython(create_locations, migrations.RunPython.noop)]
