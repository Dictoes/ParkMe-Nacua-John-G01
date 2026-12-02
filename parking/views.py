import csv
import mimetypes

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.db.models.functions import TruncMonth
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.decorators import role_required, roles_required
from accounts.models import Role

from .filters import ParkingSessionFilterForm
from .forms import (
    FacilityForm,
    LocationForm,
    ParkingReferenceForm,
    ParkingSessionCreateForm,
    ParkingSessionEditForm,
    ParkingTimerForm,
)
from .models import (
    ParkingFacility,
    ParkingLocation,
    ParkingReference,
    ParkingSession,
    ParkingStatus,
    ParkingTimer,
)


PAGE_SIZE = 10


def _owner_session(request, pk):
    return get_object_or_404(
        ParkingSession.objects.select_related(
            "vehicle", "location__facility"
        ).prefetch_related("references"),
        pk=pk,
        vehicle__owner=request.user,
    )


def _delete_photo_if_orphaned(storage, photo_name):
    if photo_name and not ParkingReference.objects.filter(photo=photo_name).exists():
        storage.delete(photo_name)


def _schedule_orphaned_photo_cleanup(storage, photo_names):
    for photo_name in photo_names:
        transaction.on_commit(
            lambda name=photo_name: _delete_photo_if_orphaned(storage, name)
        )


def _delete_record_and_photos(record, references):
    photo_names = [ref.photo.name for ref in references if ref.photo]
    storage = next((ref.photo.storage for ref in references if ref.photo), None)
    with transaction.atomic():
        record.delete()
    if storage and photo_names:
        _schedule_orphaned_photo_cleanup(storage, photo_names)


def _paginate(request, queryset):
    return Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))


def _apply_session_filters(sessions, filters):
    if filters.get("date_from"):
        sessions = sessions.filter(parked_at__date__gte=filters["date_from"])
    if filters.get("date_to"):
        sessions = sessions.filter(parked_at__date__lte=filters["date_to"])
    if filters.get("vehicle"):
        sessions = sessions.filter(vehicle=filters["vehicle"])
    if filters.get("facility"):
        sessions = sessions.filter(location__facility=filters["facility"])
    if filters.get("status"):
        sessions = sessions.filter(status=filters["status"])
    if filters.get("floor"):
        sessions = sessions.filter(
            location__floor_level__icontains=filters["floor"].strip()
        )
    if filters.get("zone"):
        sessions = sessions.filter(location__zone__icontains=filters["zone"].strip())
    query = (filters.get("q") or "").strip()
    if query:
        sessions = sessions.filter(
            Q(vehicle__plate_number__icontains=query)
            | Q(vehicle__brand_model__icontains=query)
            | Q(location__facility__name__icontains=query)
            | Q(location__floor_level__icontains=query)
            | Q(location__zone__icontains=query)
            | Q(location__stall_number__icontains=query)
        )
    return sessions


def _safe_csv_cell(value):
    text = str(value or "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


# ---------------------------------------------------------------------------
# Parking Facilities (F-03) — Drivers & Administrators
# ---------------------------------------------------------------------------


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
def facility_list(request):
    facilities = ParkingFacility.objects.annotate(
        location_count=Count("locations", distinct=True)
    )
    query = request.GET.get("q", "").strip()
    if query:
        facilities = facilities.filter(name__icontains=query)
    return render(
        request,
        "parking/facility_list.html",
        {
            "page_obj": _paginate(request, facilities),
            "query": query,
        },
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
@require_http_methods(["GET", "POST"])
def facility_create(request):
    form = FacilityForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        facility = form.save()
        messages.success(request, "Parking facility added.")
        return redirect("parking:facility_detail", pk=facility.pk)
    return render(
        request,
        "parking/facility_form.html",
        {"form": form, "title": "Add parking facility"},
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
def facility_detail(request, pk):
    facility = get_object_or_404(ParkingFacility, pk=pk)
    locations = facility.locations.all()
    return render(
        request,
        "parking/facility_detail.html",
        {"facility": facility, "locations": locations},
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
@require_http_methods(["GET", "POST"])
def facility_update(request, pk):
    facility = get_object_or_404(ParkingFacility, pk=pk)
    form = FacilityForm(request.POST or None, instance=facility)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Parking facility updated.")
        return redirect("parking:facility_detail", pk=facility.pk)
    return render(
        request,
        "parking/facility_form.html",
        {"form": form, "facility": facility, "title": "Edit parking facility"},
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
@require_http_methods(["GET", "POST"])
def facility_delete(request, pk):
    facility = get_object_or_404(ParkingFacility, pk=pk)
    if request.method == "POST":
        try:
            facility.delete()
        except ProtectedError:
            messages.error(
                request,
                "This facility has spots used by parking sessions and cannot be deleted.",
            )
            return redirect("parking:facility_detail", pk=facility.pk)
        messages.success(request, "Parking facility deleted.")
        return redirect("parking:facility_list")
    return render(
        request,
        "parking/confirm_delete.html",
        {
            "object": facility,
            "heading": f"Delete facility {facility.name}?",
            "cancel_url": facility,
            "back_url_name": "parking:facility_detail",
            "back_pk": facility.pk,
        },
    )


# ---------------------------------------------------------------------------
# Parking Locations (F-03) — Drivers & Administrators
# ---------------------------------------------------------------------------


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
def location_list(request):
    locations = ParkingLocation.objects.select_related("facility")
    facility_id = request.GET.get("facility", "").strip()
    query = request.GET.get("q", "").strip()
    if facility_id.isdigit():
        locations = locations.filter(facility_id=int(facility_id))
    if query:
        locations = locations.filter(
            Q(facility__name__icontains=query)
            | Q(floor_level__icontains=query)
            | Q(zone__icontains=query)
            | Q(stall_number__icontains=query)
        )
    return render(
        request,
        "parking/location_list.html",
        {
            "page_obj": _paginate(request, locations),
            "facilities": ParkingFacility.objects.all(),
            "selected_facility": facility_id,
            "query": query,
        },
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
@require_http_methods(["GET", "POST"])
def location_create(request):
    initial = {}
    if request.GET.get("facility", "").isdigit():
        initial["facility"] = int(request.GET["facility"])
    form = LocationForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        location = form.save()
        messages.success(request, "Parking location added.")
        return redirect("parking:location_detail", pk=location.pk)
    return render(
        request,
        "parking/location_form.html",
        {"form": form, "title": "Add parking location"},
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
def location_detail(request, pk):
    location = get_object_or_404(
        ParkingLocation.objects.select_related("facility"), pk=pk
    )
    in_use = location.parking_sessions.exists()
    return render(
        request,
        "parking/location_detail.html",
        {"location": location, "in_use": in_use},
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
@require_http_methods(["GET", "POST"])
def location_update(request, pk):
    location = get_object_or_404(ParkingLocation, pk=pk)
    form = LocationForm(request.POST or None, instance=location)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Parking location updated.")
        return redirect("parking:location_detail", pk=location.pk)
    return render(
        request,
        "parking/location_form.html",
        {"form": form, "location": location, "title": "Edit parking location"},
    )


@roles_required(Role.DRIVER, Role.ADMINISTRATOR)
@require_http_methods(["GET", "POST"])
def location_delete(request, pk):
    location = get_object_or_404(
        ParkingLocation.objects.select_related("facility"), pk=pk
    )
    if request.method == "POST":
        try:
            location.delete()
        except ProtectedError:
            messages.error(
                request,
                "This parking location is used by a parking session and cannot be deleted.",
            )
            return redirect("parking:location_detail", pk=location.pk)
        messages.success(request, "Parking location deleted.")
        return redirect("parking:location_list")
    return render(
        request,
        "parking/confirm_delete.html",
        {
            "object": location,
            "heading": f"Delete location {location}?",
            "back_url_name": "parking:location_detail",
            "back_pk": location.pk,
        },
    )


# ---------------------------------------------------------------------------
# Parking Sessions (F-04, F-08) — Drivers Only, Owned Records (BR-15)
# ---------------------------------------------------------------------------


@role_required(Role.DRIVER)
def session_list(request):
    sessions = ParkingSession.objects.filter(
        vehicle__owner=request.user
    ).select_related("vehicle", "location__facility", "timer")
    filter_form = ParkingSessionFilterForm(
        request.GET or None, owner=request.user
    )
    if filter_form.is_valid():
        sessions = _apply_session_filters(sessions, filter_form.cleaned_data)
    return render(
        request,
        "parking/session_list.html",
        {
            "page_obj": _paginate(request, sessions),
            "filter_form": filter_form,
        },
    )


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def session_create(request):
    form = ParkingSessionCreateForm(
        request.POST or None,
        request.FILES or None,
        owner=request.user,
    )
    if request.method == "POST" and form.is_valid():
        session = form.save()
        messages.success(request, "Parking session saved.")
        return redirect("parking:session_detail", pk=session.pk)
    return render(
        request,
        "parking/session_form.html",
        {
            "form": form,
            "is_create": True,
            "title": "Park car",
            "has_vehicles": request.user.vehicles.exists(),
        },
    )


@role_required(Role.DRIVER)
def session_detail(request, pk):
    session = _owner_session(request, pk)
    timer = getattr(session, "timer", None)
    return render(
        request,
        "parking/session_detail.html",
        {
            "session": session,
            "timer": timer,
            "references": session.references.all(),
        },
    )


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def session_update(request, pk):
    session = _owner_session(request, pk)
    form = ParkingSessionEditForm(
        request.POST or None,
        instance=session,
        owner=request.user,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Parking session updated.")
        return redirect("parking:session_detail", pk=session.pk)
    return render(
        request,
        "parking/session_form.html",
        {
            "form": form,
            "session": session,
            "is_create": False,
            "title": "Edit parking session",
        },
    )


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def session_delete(request, pk):
    session = _owner_session(request, pk)
    if request.method == "POST":
        references = list(session.references.all())
        _delete_record_and_photos(session, references)
        messages.success(request, "Parking session deleted.")
        return redirect("parking:session_list")
    return render(
        request,
        "parking/confirm_delete.html",
        {
            "object": session,
            "heading": f"Delete parking session for {session.vehicle.plate_number}?",
            "back_url_name": "parking:session_detail",
            "back_pk": session.pk,
        },
    )


@role_required(Role.DRIVER)
@require_POST
def session_complete(request, pk):
    session = _owner_session(request, pk)
    if session.status != ParkingStatus.COMPLETED:
        session.status = ParkingStatus.COMPLETED
        session.save(update_fields=["status"])
        messages.success(request, "Parking session marked as completed.")
    return redirect("parking:session_detail", pk=session.pk)


# ---------------------------------------------------------------------------
# Parking References & Protected Photos (F-05, F-06) — Drivers Only
# ---------------------------------------------------------------------------


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def reference_create(request, session_pk):
    session = _owner_session(request, session_pk)
    form = ParkingReferenceForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        reference = form.save(commit=False)
        reference.session = session
        reference.save()
        messages.success(request, "Parking reference added.")
        return redirect("parking:session_detail", pk=session.pk)
    return render(
        request,
        "parking/reference_form.html",
        {"form": form, "session": session, "title": "Add parking reference"},
    )


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def reference_update(request, pk):
    reference = get_object_or_404(
        ParkingReference.objects.select_related("session__vehicle"),
        pk=pk,
        session__vehicle__owner=request.user,
    )
    old_photo_name = reference.photo.name
    old_storage = reference.photo.storage if reference.photo else None
    form = ParkingReferenceForm(
        request.POST or None,
        request.FILES or None,
        instance=reference,
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            updated = form.save()
        if old_storage and old_photo_name and updated.photo.name != old_photo_name:
            _schedule_orphaned_photo_cleanup(old_storage, [old_photo_name])
        messages.success(request, "Parking reference updated.")
        return redirect("parking:session_detail", pk=reference.session_id)
    return render(
        request,
        "parking/reference_form.html",
        {
            "form": form,
            "session": reference.session,
            "reference": reference,
            "title": "Edit parking reference",
        },
    )


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def reference_delete(request, pk):
    reference = get_object_or_404(
        ParkingReference.objects.select_related("session__vehicle"),
        pk=pk,
        session__vehicle__owner=request.user,
    )
    session_pk = reference.session_id
    if request.method == "POST":
        _delete_record_and_photos(reference, [reference])
        messages.success(request, "Parking reference deleted.")
        return redirect("parking:session_detail", pk=session_pk)
    return render(
        request,
        "parking/confirm_delete.html",
        {
            "object": reference,
            "heading": "Delete this parking reference?",
            "back_url_name": "parking:session_detail",
            "back_pk": session_pk,
        },
    )


@role_required(Role.DRIVER)
def reference_photo(request, pk):
    reference = get_object_or_404(
        ParkingReference.objects.select_related("session__vehicle"),
        pk=pk,
        session__vehicle__owner=request.user,
    )
    if not reference.photo:
        raise Http404("Reference has no photo.")
    try:
        file_handle = reference.photo.open("rb")
    except FileNotFoundError as exc:
        raise Http404("Photo file not found.") from exc
    content_type, _ = mimetypes.guess_type(reference.photo.name)
    return FileResponse(
        file_handle,
        content_type=content_type or "application/octet-stream",
    )


# ---------------------------------------------------------------------------
# Parking Timer (F-07) — Drivers Only
# ---------------------------------------------------------------------------


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def timer_update(request, session_pk):
    session = _owner_session(request, session_pk)
    timer = getattr(session, "timer", None)
    initial = None
    if timer is None and not request.POST:
        start = timezone.localtime(session.parked_at)
        initial = {
            "start_time": start.strftime("%Y-%m-%dT%H:%M"),
            "expiration_time": (
                start + timezone.timedelta(hours=2)
            ).strftime("%Y-%m-%dT%H:%M"),
        }
    form = ParkingTimerForm(
        request.POST or None,
        instance=timer,
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        saved_timer = form.save(commit=False)
        saved_timer.session = session
        saved_timer.save()
        messages.success(request, "Parking timer saved.")
        return redirect("parking:session_detail", pk=session.pk)
    return render(
        request,
        "parking/timer_form.html",
        {
            "form": form,
            "session": session,
            "timer": timer,
            "title": "Update parking timer" if timer else "Set parking timer",
        },
    )


@role_required(Role.DRIVER)
@require_http_methods(["GET", "POST"])
def timer_delete(request, session_pk):
    session = _owner_session(request, session_pk)
    timer = get_object_or_404(ParkingTimer, session=session)
    if request.method == "POST":
        timer.delete()
        messages.success(request, "Parking timer removed.")
        return redirect("parking:session_detail", pk=session.pk)
    return render(
        request,
        "parking/confirm_delete.html",
        {
            "object": timer,
            "heading": f"Remove timer for {session.vehicle.plate_number}?",
            "back_url_name": "parking:session_detail",
            "back_pk": session.pk,
        },
    )


# ---------------------------------------------------------------------------
# Parking Reports (F-09) — Drivers Only
# ---------------------------------------------------------------------------


@role_required(Role.DRIVER)
def reports(request):
    sessions = ParkingSession.objects.filter(
        vehicle__owner=request.user
    ).select_related("vehicle", "location__facility")
    filter_form = ParkingSessionFilterForm(
        request.GET or None, owner=request.user
    )
    if filter_form.is_valid():
        sessions = _apply_session_filters(sessions, filter_form.cleaned_data)

    per_vehicle = (
        sessions.values("vehicle__plate_number", "vehicle__brand_model")
        .annotate(session_count=Count("id"))
        .order_by("-session_count", "vehicle__plate_number")
    )
    per_facility = (
        sessions.values("location__facility__name", "location__facility__facility_type")
        .annotate(session_count=Count("id"))
        .order_by("-session_count", "location__facility__name")
    )
    per_month = (
        sessions.annotate(month=TruncMonth("parked_at"))
        .values("month")
        .annotate(session_count=Count("id"))
        .order_by("-month")
    )

    return render(
        request,
        "parking/reports.html",
        {
            "filter_form": filter_form,
            "total_sessions": sessions.count(),
            "active_sessions": sessions.filter(status=ParkingStatus.ACTIVE).count(),
            "vehicles_used": per_vehicle.count(),
            "facilities_visited": per_facility.count(),
            "per_vehicle": per_vehicle,
            "per_facility": per_facility,
            "per_month": per_month,
        },
    )


@role_required(Role.DRIVER)
def report_csv(request):
    sessions = ParkingSession.objects.filter(
        vehicle__owner=request.user
    ).select_related("vehicle", "location__facility", "timer")
    filter_form = ParkingSessionFilterForm(
        request.GET or None, owner=request.user
    )
    if filter_form.is_valid():
        sessions = _apply_session_filters(sessions, filter_form.cleaned_data)

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="parkme-sessions.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "Plate Number",
            "Brand / Model",
            "Facility",
            "Floor / Level",
            "Zone",
            "Stall",
            "Parked At",
            "Status",
        ]
    )
    for session in sessions:
        writer.writerow(
            [
                _safe_csv_cell(session.vehicle.plate_number),
                _safe_csv_cell(session.vehicle.brand_model),
                _safe_csv_cell(session.location.facility.name),
                _safe_csv_cell(session.location.floor_level),
                _safe_csv_cell(session.location.zone),
                _safe_csv_cell(session.location.stall_number),
                timezone.localtime(session.parked_at).strftime("%Y-%m-%d %H:%M"),
                session.get_status_display(),
            ]
        )
    return response
