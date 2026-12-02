from datetime import timedelta
from io import BytesIO
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from vehicles.models import Vehicle

from .forms import (
    FacilityForm,
    LocationForm,
    ParkingReferenceForm,
    ParkingSessionCreateForm,
    ParkingTimerForm,
)
from .models import (
    FacilityType,
    ParkingFacility,
    ParkingLocation,
    ParkingReference,
    ParkingSession,
    ParkingStatus,
    ParkingTimer,
)


User = get_user_model()


def make_test_image(name="car.png", size_bytes=None):
    buffer = BytesIO()
    Image.new("RGB", (10, 10), color=(18, 103, 130)).save(buffer, format="PNG")
    content = buffer.getvalue()
    if size_bytes is not None and size_bytes > len(content):
        content = content + (b"\x00" * (size_bytes - len(content)))
    return SimpleUploadedFile(name, content, content_type="image/png")


class ParkingFacilityAndLocationTests(TestCase):
    def setUp(self):
        self.driver = User.objects.create_user(
            username="driver1",
            email="driver1@example.com",
            password="Driver1-Secure-Password-481!",
        )
        self.admin = User.objects.create_superuser(
            username="admin1",
            email="admin1@example.com",
            password="Admin1-Secure-Password-481!",
        )

    def test_facility_name_is_case_insensitively_unique_br04_and_type_validated_br05(self):
        ParkingFacility.objects.create(
            name="Ayala Center Cebu",
            facility_type=FacilityType.MALL,
        )
        dup_form = FacilityForm(
            {"name": "  ayala center cebu ", "facility_type": FacilityType.MALL}
        )
        self.assertFalse(dup_form.is_valid())
        self.assertIn("name", dup_form.errors)

        invalid_type = FacilityForm(
            {"name": "New Spot", "facility_type": "AIRPORT"}
        )
        self.assertFalse(invalid_type.is_valid())
        self.assertIn("facility_type", invalid_type.errors)

    def test_location_spot_unique_per_facility_br07(self):
        mall = ParkingFacility.objects.create(
            name="SM Seaside",
            facility_type=FacilityType.MALL,
        )
        ParkingLocation.objects.create(
            facility=mall,
            floor_level="B1",
            zone="Blue",
            stall_number="A-12",
        )
        dup = LocationForm(
            {
                "facility": mall.pk,
                "floor_level": "b1",
                "zone": "BLUE",
                "stall_number": "a-12",
            }
        )
        self.assertFalse(dup.is_valid())
        self.assertIn("stall_number", dup.errors)

    def test_driver_and_admin_can_manage_facilities_and_locations(self):
        self.client.force_login(self.driver)
        resp = self.client.post(
            reverse("parking:facility_create"),
            {"name": "CIT-U Campus", "facility_type": FacilityType.SCHOOL},
        )
        facility = ParkingFacility.objects.get(name="CIT-U Campus")
        self.assertRedirects(
            resp, reverse("parking:facility_detail", kwargs={"pk": facility.pk})
        )

        self.client.force_login(self.admin)
        loc_resp = self.client.post(
            reverse("parking:location_create"),
            {
                "facility": facility.pk,
                "floor_level": "Ground",
                "zone": "East",
                "stall_number": "E-04",
            },
        )
        location = ParkingLocation.objects.get(facility=facility)
        self.assertRedirects(
            loc_resp, reverse("parking:location_detail", kwargs={"pk": location.pk})
        )

    def test_location_in_use_by_session_cannot_be_deleted_br11(self):
        vehicle = Vehicle.objects.create(owner=self.driver, plate_number="ABC-123")
        facility = ParkingFacility.objects.create(
            name="Robinsons", facility_type=FacilityType.MALL
        )
        location = ParkingLocation.objects.create(
            facility=facility, floor_level="2F", zone="North", stall_number="N-10"
        )
        ParkingSession.objects.create(vehicle=vehicle, location=location)

        self.client.force_login(self.driver)
        resp = self.client.post(
            reverse("parking:location_delete", kwargs={"pk": location.pk})
        )
        self.assertRedirects(
            resp, reverse("parking:location_detail", kwargs={"pk": location.pk})
        )
        self.assertTrue(ParkingLocation.objects.filter(pk=location.pk).exists())

        fac_resp = self.client.post(
            reverse("parking:facility_delete", kwargs={"pk": facility.pk})
        )
        self.assertRedirects(
            fac_resp, reverse("parking:facility_detail", kwargs={"pk": facility.pk})
        )
        self.assertTrue(ParkingFacility.objects.filter(pk=facility.pk).exists())


class ParkingSessionReferenceTimerTests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.driver = User.objects.create_user(
            username="driver",
            email="driver@example.com",
            password="Driver-Secure-Password-481!",
        )
        self.other_driver = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="Other-Secure-Password-481!",
        )
        self.admin = User.objects.create_superuser(
            username="parkadmin",
            email="admin@example.com",
            password="Admin-Secure-Password-481!",
        )
        self.vehicle = Vehicle.objects.create(
            owner=self.driver,
            plate_number="ABC-101",
            brand_model="Honda Civic",
            color="Silver",
        )
        self.second_vehicle = Vehicle.objects.create(
            owner=self.driver,
            plate_number="XYZ-202",
            brand_model="Toyota Vios",
            color="White",
        )
        self.other_vehicle = Vehicle.objects.create(
            owner=self.other_driver,
            plate_number="OTH-999",
        )
        self.facility = ParkingFacility.objects.create(
            name="IT Park Tower",
            facility_type=FacilityType.PARKING_BUILDING,
        )
        self.location = ParkingLocation.objects.create(
            facility=self.facility,
            floor_level="3F",
            zone="Green",
            stall_number="G-14",
        )

    def test_park_car_inline_location_timer_and_photo_reference(self):
        with override_settings(MEDIA_ROOT=self.temp_dir.name):
            self.client.force_login(self.driver)
            now = timezone.localtime()
            later = now + timedelta(hours=2)
            resp = self.client.post(
                reverse("parking:session_create"),
                {
                    "vehicle": self.vehicle.pk,
                    "parked_at": now.strftime("%Y-%m-%dT%H:%M"),
                    "status": ParkingStatus.ACTIVE,
                    "new_facility_name": "Oakridge Mall",
                    "new_facility_type": FacilityType.MALL,
                    "floor_level": "B2",
                    "zone": "Yellow",
                    "stall_number": "Y-07",
                    "timer_expiration": later.strftime("%Y-%m-%dT%H:%M"),
                    "note": "Near elevator B",
                    "photo": make_test_image(),
                },
            )
            session = ParkingSession.objects.get(vehicle=self.vehicle)
            self.assertRedirects(
                resp, reverse("parking:session_detail", kwargs={"pk": session.pk})
            )
            self.assertEqual(session.location.facility.name, "Oakridge Mall")
            self.assertEqual(session.references.count(), 1)
            ref = session.references.first()
            self.assertEqual(ref.note, "Near elevator B")
            self.assertTrue(bool(ref.photo))
            self.assertTrue(hasattr(session, "timer"))

            # Protected photo endpoint works for owner and returns 404 for other driver
            photo_resp = self.client.get(
                reverse("parking:reference_photo", kwargs={"pk": ref.pk})
            )
            self.assertEqual(photo_resp.status_code, 200)
            photo_resp.close()

            self.client.force_login(self.other_driver)
            other_photo_resp = self.client.get(
                reverse("parking:reference_photo", kwargs={"pk": ref.pk})
            )
            self.assertEqual(other_photo_resp.status_code, 404)

    def test_inline_location_reuses_existing_spot_br07(self):
        now = timezone.localtime()
        form = ParkingSessionCreateForm(
            {
                "vehicle": self.vehicle.pk,
                "parked_at": now.strftime("%Y-%m-%dT%H:%M"),
                "status": ParkingStatus.ACTIVE,
                "facility": self.facility.pk,
                "floor_level": "3f",
                "zone": "GREEN",
                "stall_number": "g-14",
            },
            owner=self.driver,
        )
        self.assertTrue(form.is_valid(), form.errors)
        session = form.save()
        self.assertEqual(session.location_id, self.location.pk)
        self.assertEqual(ParkingLocation.objects.count(), 1)

    def test_single_active_session_per_vehicle_enforced(self):
        ParkingSession.objects.create(
            vehicle=self.vehicle,
            location=self.location,
            status=ParkingStatus.ACTIVE,
        )
        now = timezone.localtime()
        form = ParkingSessionCreateForm(
            {
                "vehicle": self.vehicle.pk,
                "parked_at": now.strftime("%Y-%m-%dT%H:%M"),
                "status": ParkingStatus.ACTIVE,
                "location": self.location.pk,
            },
            owner=self.driver,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("vehicle", form.errors)

        with self.assertRaises(IntegrityError):
            ParkingSession.objects.create(
                vehicle=self.vehicle,
                location=self.location,
                status=ParkingStatus.ACTIVE,
            )

    def test_session_complete_is_post_only_and_idor_blocked_br15(self):
        other_session = ParkingSession.objects.create(
            vehicle=self.other_vehicle,
            location=self.location,
            status=ParkingStatus.ACTIVE,
        )
        self.client.force_login(self.driver)

        for url_name in (
            "parking:session_detail",
            "parking:session_update",
            "parking:session_delete",
        ):
            self.assertEqual(
                self.client.get(reverse(url_name, kwargs={"pk": other_session.pk})).status_code,
                404,
            )
        self.assertEqual(
            self.client.post(
                reverse("parking:session_complete", kwargs={"pk": other_session.pk})
            ).status_code,
            404,
        )

        own_session = ParkingSession.objects.create(
            vehicle=self.vehicle,
            location=self.location,
            status=ParkingStatus.ACTIVE,
        )
        get_complete = self.client.get(
            reverse("parking:session_complete", kwargs={"pk": own_session.pk})
        )
        self.assertEqual(get_complete.status_code, 405)

        post_complete = self.client.post(
            reverse("parking:session_complete", kwargs={"pk": own_session.pk})
        )
        self.assertRedirects(
            post_complete,
            reverse("parking:session_detail", kwargs={"pk": own_session.pk}),
        )
        own_session.refresh_from_db()
        self.assertEqual(own_session.status, ParkingStatus.COMPLETED)

    def test_admin_cannot_access_driver_only_parking_routes(self):
        self.client.force_login(self.admin)
        for url in (
            reverse("parking:session_list"),
            reverse("parking:session_create"),
            reverse("parking:reports"),
        ):
            resp = self.client.get(url)
            self.assertRedirects(resp, reverse("accounts:admin_dashboard"))

    def test_reference_validation_br12_and_size_limit(self):
        empty_form = ParkingReferenceForm({"note": "   "})
        self.assertFalse(empty_form.is_valid())

        note_form = ParkingReferenceForm({"note": "Pillar C4 near escalator"})
        self.assertTrue(note_form.is_valid())

        oversized = make_test_image(size_bytes=(5 * 1024 * 1024) + 10)
        too_big_form = ParkingReferenceForm(
            {"note": ""},
            {"photo": oversized},
        )
        self.assertFalse(too_big_form.is_valid())
        self.assertIn("photo", too_big_form.errors)

    def test_timer_validation_br13_br14_and_crud(self):
        session = ParkingSession.objects.create(
            vehicle=self.vehicle,
            location=self.location,
        )
        now = timezone.localtime()
        bad_form = ParkingTimerForm(
            {
                "start_time": now.strftime("%Y-%m-%dT%H:%M"),
                "expiration_time": (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
            }
        )
        self.assertFalse(bad_form.is_valid())
        self.assertIn("expiration_time", bad_form.errors)

        self.client.force_login(self.driver)
        later = now + timedelta(hours=3)
        resp = self.client.post(
            reverse("parking:timer_update", kwargs={"session_pk": session.pk}),
            {
                "start_time": now.strftime("%Y-%m-%dT%H:%M"),
                "expiration_time": later.strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertRedirects(
            resp, reverse("parking:session_detail", kwargs={"pk": session.pk})
        )
        timer = ParkingTimer.objects.get(session=session)
        self.assertFalse(timer.is_expired)

        # Updating existing timer keeps 1:1 relation
        even_later = now + timedelta(hours=4)
        self.client.post(
            reverse("parking:timer_update", kwargs={"session_pk": session.pk}),
            {
                "start_time": now.strftime("%Y-%m-%dT%H:%M"),
                "expiration_time": even_later.strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertEqual(ParkingTimer.objects.filter(session=session).count(), 1)

        del_resp = self.client.post(
            reverse("parking:timer_delete", kwargs={"session_pk": session.pk})
        )
        self.assertRedirects(
            del_resp, reverse("parking:session_detail", kwargs={"pk": session.pk})
        )
        self.assertFalse(ParkingTimer.objects.filter(session=session).exists())


class ParkingSearchAndReportsTests(TestCase):
    def setUp(self):
        self.driver = User.objects.create_user(
            username="driver",
            email="driver@example.com",
            password="Driver-Secure-Password-481!",
        )
        self.other_driver = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="Other-Secure-Password-481!",
        )
        self.vehicle_a = Vehicle.objects.create(
            owner=self.driver,
            plate_number="=ABC-100",
            brand_model="Mazda 3",
        )
        self.vehicle_b = Vehicle.objects.create(
            owner=self.driver,
            plate_number="DEF-200",
            brand_model="Ford Ranger",
        )
        self.other_vehicle = Vehicle.objects.create(
            owner=self.other_driver,
            plate_number="ZZZ-999",
        )
        self.mall = ParkingFacility.objects.create(
            name="Ayala Mall", facility_type=FacilityType.MALL
        )
        self.office = ParkingFacility.objects.create(
            name="Tech Hub", facility_type=FacilityType.OFFICE
        )
        self.spot_mall = ParkingLocation.objects.create(
            facility=self.mall, floor_level="B1", zone="Red", stall_number="R-01"
        )
        self.spot_office = ParkingLocation.objects.create(
            facility=self.office, floor_level="4F", zone="Blue", stall_number="B-09"
        )

        now = timezone.now()
        self.s1 = ParkingSession.objects.create(
            vehicle=self.vehicle_a,
            location=self.spot_mall,
            parked_at=now - timedelta(days=3),
            status=ParkingStatus.COMPLETED,
        )
        self.s2 = ParkingSession.objects.create(
            vehicle=self.vehicle_a,
            location=self.spot_office,
            parked_at=now,
            status=ParkingStatus.ACTIVE,
        )
        self.s3 = ParkingSession.objects.create(
            vehicle=self.vehicle_b,
            location=self.spot_mall,
            parked_at=now - timedelta(days=1),
            status=ParkingStatus.COMPLETED,
        )
        self.other_session = ParkingSession.objects.create(
            vehicle=self.other_vehicle,
            location=self.spot_mall,
            parked_at=now,
            status=ParkingStatus.ACTIVE,
        )

    def test_search_and_filtering_f08(self):
        self.client.force_login(self.driver)

        resp = self.client.get(
            reverse("parking:session_list"),
            {"status": ParkingStatus.ACTIVE, "zone": "Blue", "floor": "4F"},
        )
        items = list(resp.context["page_obj"].object_list)
        self.assertEqual(items, [self.s2])

        q_resp = self.client.get(reverse("parking:session_list"), {"q": "Ranger"})
        self.assertEqual(list(q_resp.context["page_obj"].object_list), [self.s3])

        bad_dates = self.client.get(
            reverse("parking:session_list"),
            {"date_from": "2026-12-10", "date_to": "2026-12-01"},
        )
        self.assertIn("date_to", bad_dates.context["filter_form"].errors)

    def test_reports_and_csv_export_f09_scoped_to_driver(self):
        self.client.force_login(self.driver)
        resp = self.client.get(reverse("parking:reports"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["total_sessions"], 3)
        self.assertEqual(resp.context["active_sessions"], 1)
        self.assertEqual(resp.context["vehicles_used"], 2)
        self.assertEqual(resp.context["facilities_visited"], 2)

        csv_resp = self.client.get(reverse("parking:report_csv"))
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp["Content-Type"], "text/csv")
        body = csv_resp.content.decode("utf-8")
        self.assertIn("'=ABC-100", body)
        self.assertIn("DEF-200", body)
        self.assertNotIn("ZZZ-999", body)

    def test_dashboards_include_parking_metrics(self):
        self.client.force_login(self.driver)
        driver_resp = self.client.get(reverse("accounts:driver_dashboard"))
        self.assertEqual(driver_resp.context["active_session_count"], 1)
        self.assertEqual(driver_resp.context["total_session_count"], 3)

        admin = User.objects.create_superuser(
            username="dashadmin",
            email="dashadmin@example.com",
            password="Admin-Secure-Password-481!",
        )
        self.client.force_login(admin)
        admin_resp = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertEqual(admin_resp.context["facility_count"], 2)
        self.assertEqual(admin_resp.context["location_count"], 2)
        self.assertEqual(admin_resp.context["session_count"], 4)
