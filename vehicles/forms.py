from django import forms
from django.core.exceptions import ValidationError

from .models import Vehicle, canonical_plate_number, normalize_plate_number


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = ("plate_number", "brand_model", "color")
        widgets = {
            "plate_number": forms.TextInput(attrs={"autocomplete": "off"}),
        }

    def __init__(self, *args, owner, **kwargs):
        self.owner = owner
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
        self.fields["plate_number"].help_text = (
            "Enter the plate number for your vehicle."
        )

    def clean_plate_number(self):
        raw_plate = self.cleaned_data["plate_number"]
        if not all(char.isalnum() or char in " - " for char in raw_plate):
            raise ValidationError(
                "Enter a valid plate number using letters, numbers, spaces, or hyphens."
            )
        plate_number = normalize_plate_number(raw_plate)
        if not canonical_plate_number(plate_number):
            raise ValidationError("Enter a valid plate number.")
        duplicate_vehicles = Vehicle.objects.filter(owner=self.owner)
        for vehicle in duplicate_vehicles:
            if vehicle.pk != getattr(self.instance, "pk", None):
                if canonical_plate_number(vehicle.plate_number) == canonical_plate_number(plate_number):
                    raise ValidationError(
                        "You have already added a vehicle with this plate number."
                    )
        if len(plate_number) > 15:
            raise ValidationError(
                "Plate number must be 15 characters or fewer."
            )
        return plate_number
