from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("parking", "0005_delete_parkingtimer"),
        ("vehicles", "0002_alter_vehicle_plate_number"),
    ]

    operations = [
        migrations.AlterField(
            model_name="parkingsession",
            name="vehicle",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="parking_sessions",
                to="vehicles.vehicle",
            ),
        ),
        migrations.CreateModel(
            name="ParkingTimer",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("start_time", models.DateTimeField()),
                ("expiration_time", models.DateTimeField()),
                (
                    "session",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="timer",
                        to="parking.parkingsession",
                    ),
                ),
            ],
            options={
                "ordering": ["expiration_time"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("expiration_time__gt", models.F("start_time"))
                        ),
                        name="parking_timer_expires_after_start",
                    ),
                ],
            },
        ),
        migrations.DeleteModel(
            name="Vehicle",
        ),
    ]
