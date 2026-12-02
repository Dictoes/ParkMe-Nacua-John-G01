from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import transaction
from django.utils import timezone

from vehicles.models import Vehicle

from .models import (
    FacilityType,
    ParkingFacility,
    ParkingLocation,
    ParkingReference,
    ParkingSession,
    ParkingStatus,
    ParkingTimer,
)


DATETIME_INPUT_FORMATS = [
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S",
]


class BootstrapFormMixin:
    def style_fields(self):
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.setdefault("class", "form-select")
            else:
                field.widget.attrs.setdefault("class", "form-control")


class FacilityForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ParkingFacility
        fields = ("name", "facility_type")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_fields()

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        existing = ParkingFacility.objects.filter(name__iexact=name)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise ValidationError("A facility with this name already exists.")
        return name


class LocationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ParkingLocation
        fields = ("facility", "floor_level", "zone", "stall_number")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_fields()

    def clean(self):
        cleaned_data = super().clean()
        facility = cleaned_data.get("facility")
        floor = cleaned_data.get("floor_level")
        zone = cleaned_data.get("zone")
        stall = cleaned_data.get("stall_number")
        if facility and floor and zone and stall:
            duplicate = ParkingLocation.objects.filter(
                facility=facility,
                floor_level__iexact=floor.strip(),
                zone__iexact=zone.strip(),
                stall_number__iexact=stall.strip(),
            )
            if self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error(
                    "stall_number",
                    "This spot is already listed for this facility.",
                )
        return cleaned_data


class ParkingSessionCreateForm(BootstrapFormMixin, forms.Form):
    vehicle = forms.ModelChoiceField(
        queryset=Vehicle.objects.none(),
        empty_label="Select your vehicle",
    )
    parked_at = forms.DateTimeField(
        input_formats=DATETIME_INPUT_FORMATS,
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local"},
        ),
    )
    status = forms.ChoiceField(
        choices=ParkingStatus.choices,
        initial=ParkingStatus.ACTIVE,
    )

    # Saved location OR inline facility + spot fields
    location = forms.ModelChoiceField(
        queryset=ParkingLocation.objects.none(),
        required=False,
        empty_label="— Or enter facility & spot details below —",
        label="Saved parking location",
    )
    facility = forms.ModelChoiceField(
        queryset=ParkingFacility.objects.none(),
        required=False,
        empty_label="— Select existing facility (or add new below) —",
        label="Existing facility",
    )
    new_facility_name = forms.CharField(
        required=False,
        max_length=150,
        label="New facility name",
    )
    new_facility_type = forms.ChoiceField(
        required=False,
        choices=[("", "Select facility type"), *FacilityType.choices],
        label="New facility type",
    )
    floor_level = forms.CharField(
        required=False,
        max_length=20,
        label="Floor / level",
    )
    zone = forms.CharField(
        required=False,
        max_length=30,
        label="Zone / color",
    )
    stall_number = forms.CharField(
        required=False,
        max_length=20,
        label="Stall number",
    )

    # Optional inline timer
    timer_start = forms.DateTimeField(
        required=False,
        input_formats=DATETIME_INPUT_FORMATS,
        label="Timer start (optional)",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local"},
        ),
    )
    timer_expiration = forms.DateTimeField(
        required=False,
        input_formats=DATETIME_INPUT_FORMATS,
        label="Expected expiration (optional)",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local"},
        ),
    )

    # Optional inline reference (photo + note)
    photo = forms.ImageField(
        required=False,
        label="Parked-car or landmark photo (optional)",
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"])
        ],
        widget=forms.ClearableFileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp", "capture": "environment"}
        ),
    )
    note = forms.CharField(
        required=False,
        max_length=1000,
        label="Parking note / landmark (optional)",
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 1000}),
    )

    def __init__(self, *args, owner, **kwargs):
        self.owner = owner
        super().__init__(*args, **kwargs)
        self.fields["vehicle"].queryset = Vehicle.objects.filter(owner=owner)
        self.fields["location"].queryset = ParkingLocation.objects.select_related(
            "facility"
        )
        self.fields["facility"].queryset = ParkingFacility.objects.all()
        if not self.is_bound and "parked_at" not in self.initial:
            self.initial["parked_at"] = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        self.style_fields()
        self.fields["photo"].widget.attrs["class"] = "form-control"

    def clean(self):
        cleaned_data = super().clean()
        vehicle = cleaned_data.get("vehicle")
        status = cleaned_data.get("status")
        parked_at = cleaned_data.get("parked_at")

        if vehicle and vehicle.owner_id != self.owner.pk:
            self.add_error("vehicle", "Choose one of your own vehicles.")
        if (
            vehicle
            and status == ParkingStatus.ACTIVE
            and ParkingSession.objects.filter(
                vehicle=vehicle, status=ParkingStatus.ACTIVE
            ).exists()
        ):
            self.add_error(
                "vehicle", "This vehicle already has an active parking session."
            )

        location = cleaned_data.get("location")
        facility = cleaned_data.get("facility")
        new_facility_name = (cleaned_data.get("new_facility_name") or "").strip()
        new_facility_type = cleaned_data.get("new_facility_type") or ""
        floor_level = (cleaned_data.get("floor_level") or "").strip()
        zone = (cleaned_data.get("zone") or "").strip()
        stall_number = (cleaned_data.get("stall_number") or "").strip()

        cleaned_data["new_facility_name"] = new_facility_name
        cleaned_data["floor_level"] = floor_level
        cleaned_data["zone"] = zone
        cleaned_data["stall_number"] = stall_number

        if not location:
            if not facility and not new_facility_name:
                self.add_error(
                    "location",
                    "Select a saved location or provide a facility and spot details.",
                )
            elif not facility and new_facility_name:
                existing_facility = ParkingFacility.objects.filter(
                    name__iexact=new_facility_name
                ).first()
                if not existing_facility and not new_facility_type:
                    self.add_error(
                        "new_facility_type",
                        "Select a type for the new parking facility.",
                    )
            if not floor_level:
                self.add_error("floor_level", "Enter the floor or level.")
            if not zone:
                self.add_error("zone", "Enter the parking zone or color.")
            if not stall_number:
                self.add_error("stall_number", "Enter the stall number.")

        timer_start = cleaned_data.get("timer_start")
        timer_expiration = cleaned_data.get("timer_expiration")
        if timer_start and not timer_expiration:
            self.add_error(
                "timer_expiration",
                "Enter an expiration time or clear the timer start time.",
            )
        elif timer_expiration:
            effective_start = timer_start or parked_at
            if effective_start and timer_expiration <= effective_start:
                self.add_error(
                    "timer_expiration",
                    "Expiration must be later than the start time.",
                )

        photo = cleaned_data.get("photo")
        if photo and photo.size > 5 * 1024 * 1024:
            self.add_error("photo", "Image files must be 5 MB or smaller.")

        return cleaned_data

    def resolve_location(self):
        location = self.cleaned_data.get("location")
        if location:
            return location

        facility = self.cleaned_data.get("facility")
        if not facility:
            facility_name = self.cleaned_data["new_facility_name"]
            facility = ParkingFacility.objects.filter(
                name__iexact=facility_name
            ).first()
            if not facility:
                facility = ParkingFacility.objects.create(
                    name=facility_name,
                    facility_type=self.cleaned_data["new_facility_type"],
                )

        floor_level = self.cleaned_data["floor_level"]
        zone = self.cleaned_data["zone"]
        stall_number = self.cleaned_data["stall_number"]
        existing_location = ParkingLocation.objects.filter(
            facility=facility,
            floor_level__iexact=floor_level,
            zone__iexact=zone,
            stall_number__iexact=stall_number,
        ).first()
        if existing_location:
            return existing_location

        return ParkingLocation.objects.create(
            facility=facility,
            floor_level=floor_level,
            zone=zone,
            stall_number=stall_number,
        )

    def save(self):
        with transaction.atomic():
            location = self.resolve_location()
            session = ParkingSession.objects.create(
                vehicle=self.cleaned_data["vehicle"],
                location=location,
                parked_at=self.cleaned_data["parked_at"],
                status=self.cleaned_data["status"],
            )

            timer_expiration = self.cleaned_data.get("timer_expiration")
            if timer_expiration:
                timer_start = (
                    self.cleaned_data.get("timer_start")
                    or self.cleaned_data["parked_at"]
                )
                ParkingTimer.objects.create(
                    session=session,
                    start_time=timer_start,
                    expiration_time=timer_expiration,
                )

            photo = self.cleaned_data.get("photo")
            note = (self.cleaned_data.get("note") or "").strip()
            if photo or note:
                ParkingReference.objects.create(
                    session=session,
                    photo=photo or "",
                    note=note,
                )

            return session


class ParkingSessionEditForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ParkingSession
        fields = ("vehicle", "location", "parked_at", "status")
        widgets = {
            "parked_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
        }

    def __init__(self, *args, owner, **kwargs):
        self.owner = owner
        super().__init__(*args, **kwargs)
        self.fields["vehicle"].queryset = Vehicle.objects.filter(owner=owner)
        self.fields["location"].queryset = ParkingLocation.objects.select_related(
            "facility"
        )
        self.fields["parked_at"].input_formats = DATETIME_INPUT_FORMATS
        self.style_fields()

    def clean(self):
        cleaned_data = super().clean()
        vehicle = cleaned_data.get("vehicle")
        status = cleaned_data.get("status")
        if vehicle and vehicle.owner_id != self.owner.pk:
            self.add_error("vehicle", "Choose one of your own vehicles.")
        if vehicle and status == ParkingStatus.ACTIVE:
            active_elsewhere = ParkingSession.objects.filter(
                vehicle=vehicle,
                status=ParkingStatus.ACTIVE,
            )
            if self.instance.pk:
                active_elsewhere = active_elsewhere.exclude(pk=self.instance.pk)
            if active_elsewhere.exists():
                self.add_error(
                    "vehicle",
                    "This vehicle already has an active parking session.",
                )
        return cleaned_data


class ParkingReferenceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ParkingReference
        fields = ("photo", "note")
        widgets = {
            "photo": forms.ClearableFileInput(
                attrs={
                    "accept": "image/jpeg,image/png,image/webp",
                    "capture": "environment",
                }
            ),
            "note": forms.Textarea(attrs={"rows": 3, "maxlength": 1000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_fields()
        self.fields["photo"].widget.attrs["class"] = "form-control"

    def clean(self):
        cleaned_data = super().clean()
        photo = cleaned_data.get("photo")
        note = (cleaned_data.get("note") or "").strip()
        if not photo and not note:
            raise ValidationError("Add a photo, a note, or both for this reference.")
        if photo and getattr(photo, "size", 0) > 5 * 1024 * 1024:
            self.add_error("photo", "Image files must be 5 MB or smaller.")
        cleaned_data["note"] = note
        return cleaned_data


class ParkingTimerForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ParkingTimer
        fields = ("start_time", "expiration_time")
        widgets = {
            "start_time": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
            "expiration_time": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            field.input_formats = DATETIME_INPUT_FORMATS

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get("start_time")
        expiration = cleaned_data.get("expiration_time")
        if start and expiration and expiration <= start:
            self.add_error(
                "expiration_time",
                "Expiration must be later than the start time.",
            )
        return cleaned_data
