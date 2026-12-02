from django.contrib import admin

from .models import (
    ParkingFacility,
    ParkingLocation,
    ParkingReference,
    ParkingSession,
    ParkingTimer,
)


class ParkingLocationInline(admin.TabularInline):
    model = ParkingLocation
    extra = 0


@admin.register(ParkingFacility)
class ParkingFacilityAdmin(admin.ModelAdmin):
    list_display = ("name", "facility_type", "created_at")
    list_filter = ("facility_type",)
    search_fields = ("name",)
    inlines = [ParkingLocationInline]


@admin.register(ParkingLocation)
class ParkingLocationAdmin(admin.ModelAdmin):
    list_display = ("facility", "floor_level", "zone", "stall_number")
    list_filter = ("facility",)
    search_fields = ("facility__name", "floor_level", "zone", "stall_number")


@admin.register(ParkingSession)
class ParkingSessionAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "location", "parked_at", "status")
    list_filter = ("status", "location__facility")
    search_fields = (
        "vehicle__plate_number",
        "location__facility__name",
        "location__zone",
        "location__stall_number",
    )


@admin.register(ParkingReference)
class ParkingReferenceAdmin(admin.ModelAdmin):
    list_display = ("session", "photo", "created_at")
    search_fields = ("session__vehicle__plate_number", "note")


@admin.register(ParkingTimer)
class ParkingTimerAdmin(admin.ModelAdmin):
    list_display = ("session", "start_time", "expiration_time")
    search_fields = ("session__vehicle__plate_number",)
