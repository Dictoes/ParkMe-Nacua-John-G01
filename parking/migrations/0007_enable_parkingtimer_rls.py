from django.db import migrations


def enable_parkingtimer_rls(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return

    quote_name = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            f"ALTER TABLE {quote_name('parking_parkingtimer')} ENABLE ROW LEVEL SECURITY"
        )


def disable_parkingtimer_rls(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return

    quote_name = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            f"ALTER TABLE {quote_name('parking_parkingtimer')} DISABLE ROW LEVEL SECURITY"
        )


class Migration(migrations.Migration):
    dependencies = [
        ("parking", "0006_repoint_session_vehicle_and_restore_timer"),
    ]

    operations = [
        migrations.RunPython(
            enable_parkingtimer_rls,
            reverse_code=disable_parkingtimer_rls,
        ),
    ]
