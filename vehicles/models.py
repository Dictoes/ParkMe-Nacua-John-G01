from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
import re


plate_number_validator = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9 -]{1,14}$",
    message="Enter a valid plate number using letters, numbers, spaces, or hyphens.",
)


def normalize_plate_number(value):
    return value.strip().upper()


def canonical_plate_number(value):
    return re.sub(r"[\s-]+", "", normalize_plate_number(value))


class Vehicle(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vehicles",
    )
    plate_number = models.CharField(
        max_length=15,
        validators=[plate_number_validator],
    )
    brand_model = models.CharField(max_length=100, blank=True)
    color = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["plate_number", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "plate_number"],
                name="vehicles_owner_plate_unique",
            ),
        ]

    def save(self, *args, **kwargs):
        self.plate_number = normalize_plate_number(self.plate_number)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.plate_number} ({self.brand_model or 'Vehicle'})"
