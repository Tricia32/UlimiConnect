from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.conf import settings
from django.contrib.gis.geos import Point
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.farmers.models import Camp, Cooperative, District, Province
from apps.authentication.services import OTPService
from apps.farmers.services import (  # type: ignore
    DuplicateActiveFarmerError,
    FarmerRestorableError,
    FarmerService,
    InvalidNRCError,
)
from apps.market_prices.models import MarketPrice, ZamaceQuote
from apps.marketplace.models import ListingInquiry, ProduceListing
from apps.payments.models import PaymentRecord

User = get_user_model()


class FarmerFactoryMixin:
    def create_user(self, email: str, role: str, phone: str, **extra):
        return User.objects.create_user(
            email=email,
            full_name="Test User",
            phone_number=phone,
            role=role,
            password="Str0ng!Pass123",
            **extra,
        )

    def create_listing(self, farmer, **overrides):
        params = {
            "produce_name": "Maize",
            "quantity": Decimal("40.00"),
            "unit": ProduceListing.Unit.BAG_50KG,
            "price_zmw": Decimal("320.00"),
            "contact_consent_at": timezone.now(),
        }
        params.update(overrides)
        return ProduceListing.objects.create(farmer=farmer, **params)

    def create_location_scope(self):
        province = Province.objects.create(name="Lusaka", code="LS")
        district = District.objects.create(name="Lusaka", province=province, code="LS-LSK")
        camp = Camp.objects.create(
            name="Lusaka East",
            district=district,
            camp_code="LSK-EAST",
            approximate_centroid_lat=Decimal("-15.416700"),
            approximate_centroid_lng=Decimal("28.283300"),
        )
        kafue_district = District.objects.create(name="Kafue", province=province, code="LS-KAF")
        kafue_camp = Camp.objects.create(
            name="Kafue Central",
            district=kafue_district,
            camp_code="KAF-CENTRAL",
            approximate_centroid_lat=Decimal("-15.760000"),
            approximate_centroid_lng=Decimal("28.180000"),
        )
        return {
            "province": province,
            "district": district,
            "camp": camp,
            "kafue_district": kafue_district,
            "kafue_camp": kafue_camp,
        }

    def farmer_payload(self, nrc: str = "123456/12/1"):
        scope = getattr(self, "location_scope", None)
        return {
            "first_name": "Mary",
            "last_name": "Banda",
            "gender": "F",
            "nrc_number": nrc,
            "phone_number": "+260971234560",
            "province": "Lusaka",
            "district": "Lusaka",
            "camp_extension": "Lusaka East",
            "province_id": getattr(scope.get("province"), "id", None) if scope else None,
            "district_id": getattr(scope.get("district"), "id", None) if scope else None,
            "camp_id": getattr(scope.get("camp"), "id", None) if scope else None,
            "gps_lat": "-15.416700",
            "gps_lng": "28.283300",
        }


class TestFarmerRegistration(TestCase, FarmerFactoryMixin):
    def setUp(self):
        self.location_scope = self.create_location_scope()
        self.ceo = self.create_user("ceo@ulimiconnect.local", "camp_extension_officer", "+260971000001")

    def test_register_creates_db_record(self):
        farmer = FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)
        self.assertIsNotNone(farmer.id)
        self.assertEqual(farmer.registered_by, self.ceo)

    def test_register_assigns_sequential_uc_farmer_id(self):
        first = FarmerService.register_farmer(self.farmer_payload(nrc="123456/12/6"), registered_by=self.ceo)
        second = FarmerService.register_farmer(self.farmer_payload(nrc="123456/12/7"), registered_by=self.ceo)

        district_code = self.location_scope["district"].code[:3]
        prefix = f"UC-{district_code}-{first.created_at.year}-"
        self.assertEqual(first.farmer_id_display, f"{prefix}00001")
        self.assertEqual(second.farmer_id_display, f"{prefix}00002")

    def test_register_duplicate_active_nrc_raises_error(self):
        FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)
        with self.assertRaises(DuplicateActiveFarmerError):
            FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)

    def test_register_soft_deleted_nrc_raises_farmer_restorable_error(self):
        farmer = FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)
        farmer.is_deleted = True
        farmer.save(update_fields=["is_deleted"])

        with self.assertRaises(FarmerRestorableError):
            FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)

    def test_nrc_regex_rejects_invalid_format(self):
        payload = self.farmer_payload(nrc="INVALID-NRC")
        with self.assertRaises(InvalidNRCError):
            FarmerService.register_farmer(payload, registered_by=self.ceo)

    def test_register_rejects_underage_farmer(self):
        payload = self.farmer_payload(nrc="123456/12/3")
        payload["date_of_birth"] = date.today() - timedelta(days=365 * 17)
        with self.assertRaises(ValueError):
            FarmerService.register_farmer(payload, registered_by=self.ceo)

    def test_register_normalizes_local_zambian_phone_number(self):
        payload = self.farmer_payload(nrc="123456/12/4")
        payload["phone_number"] = "0971234560"
        farmer = FarmerService.register_farmer(payload, registered_by=self.ceo)
        self.assertEqual(farmer.phone_number, "+260971234560")

    def test_register_rejects_non_zambian_phone_number(self):
        payload = self.farmer_payload(nrc="123456/12/5")
        payload["phone_number"] = "+255971234560"
        with self.assertRaises(ValueError):
            FarmerService.register_farmer(payload, registered_by=self.ceo)

    def test_gps_saved_as_postgis_point(self):
        farmer = FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)
        gps = farmer.gps_location
        # With SKIP_GIS=1 development settings, gps is mocked as JSON-compatible data
        # (dict or MockPoint-like) rather than GEOSgeometry.
        if not getattr(settings, "SKIP_GIS", False):
            self.assertIsInstance(gps, Point)
        if hasattr(gps, "x"):
            lng, lat = float(gps.x), float(gps.y)
        elif isinstance(gps, dict):
            coords = gps.get("coordinates") or []
            self.assertGreaterEqual(len(coords), 2)
            lng, lat = float(coords[0]), float(coords[1])
        else:
            self.fail(f"unexpected gps_location type: {type(gps)!r}")

        self.assertAlmostEqual(lng, 28.2833, places=4)
        self.assertAlmostEqual(lat, -15.4167, places=4)

    def test_gps_saved_to_scalar_lat_long_fields(self):
        farmer = FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)
        self.assertAlmostEqual(float(farmer.latitude), -15.4167, places=4)
        self.assertAlmostEqual(float(farmer.longitude), 28.2833, places=4)

    @patch("apps.farmers.services.log_audit_event")
    def test_register_emits_audit_log(self, mock_audit):
        FarmerService.register_farmer(self.farmer_payload(nrc="999999/12/1"), registered_by=self.ceo)
        mock_audit.assert_called()

    def test_register_syncs_scope_from_selected_camp(self):
        farmer = FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)
        self.assertEqual(farmer.camp_id, self.location_scope["camp"].id)
        self.assertEqual(farmer.district, "Lusaka")
        self.assertEqual(farmer.province, "Lusaka")

    def test_register_attaches_warning_for_far_gps(self):
        payload = self.farmer_payload(nrc="123456/12/9")
        payload["gps_lat"] = "-16.900000"
        payload["gps_lng"] = "27.000000"
        farmer = FarmerService.register_farmer(payload, registered_by=self.ceo)
        self.assertTrue(getattr(farmer, "_registration_warnings", []))
        self.assertEqual(getattr(farmer, "_gps_validation", {}).get("status"), "warning")


class TestFarmerPhotoUpload(TestCase, FarmerFactoryMixin):
    def setUp(self):
        self.location_scope = self.create_location_scope()
        self.ceo = self.create_user("ceo2@ulimiconnect.local", "camp_extension_officer", "+260971000002")
        self.farmer = FarmerService.register_farmer(self.farmer_payload(), registered_by=self.ceo)

    def test_get_presigned_url_returns_r2_put_url(self):
        with patch("config.storage.r2_storage.generate_presigned_upload_url", return_value={
            "url": "https://r2-upload-url",
            "key": f"farmers/photos/{self.farmer.id}.jpg",
            "expires_in": 300,
        }):
            payload = FarmerService.get_presigned_photo_upload_url(self.farmer.id)
        self.assertIn("upload_url", payload)
        self.assertEqual(payload["upload_url"], "https://r2-upload-url")

    def test_presigned_url_has_correct_key_format(self):
        with patch("config.storage.r2_storage.generate_presigned_upload_url", return_value={
            "url": "https://r2-upload-url",
            "key": f"farmers/photos/{self.farmer.id}.jpg",
            "expires_in": 300,
        }):
            payload = FarmerService.get_presigned_photo_upload_url(self.farmer.id)
        self.assertEqual(payload["key"], f"farmers/photos/{self.farmer.id}.jpg")

    def test_confirm_photo_upload_sets_photo_url_on_farmer(self):
        with patch("config.storage.r2_storage.get_public_url", return_value="https://assets/farmers/photos/x.jpg"):
            farmer = FarmerService.confirm_photo_upload(self.farmer.id)
        self.assertEqual(farmer.photo_url, "https://assets/farmers/photos/x.jpg")

    def test_confirm_photo_upload_sets_photo_r2_key(self):
        with patch("config.storage.r2_storage.get_public_url", return_value="https://assets/farmers/photos/x.jpg"):
            farmer = FarmerService.confirm_photo_upload(self.farmer.id)
        self.assertEqual(farmer.photo_r2_key, f"farmers/photos/{self.farmer.id}.jpg")

    @patch("config.storage.r2_storage.generate_presigned_upload_url")
    def test_presigned_url_generation_calls_r2_storage(self, mock_r2):
        mock_r2.return_value = {
            "url": "https://r2-upload-url",
            "key": f"farmers/photos/{self.farmer.id}.jpg",
            "expires_in": 300,
        }
        FarmerService.get_presigned_photo_upload_url(self.farmer.id)
        mock_r2.assert_called_once()

    @patch("apps.farmers.services.log_audit_event")
    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/farmers/photos/x.jpg")
    def test_confirm_photo_emits_audit_log(self, mock_url, mock_audit):
        FarmerService.confirm_photo_upload(self.farmer.id)
        mock_audit.assert_called()


class TestFarmerAPI(TestCase, FarmerFactoryMixin):
    def setUp(self):
        self.location_scope = self.create_location_scope()
        self.client = APIClient()
        self.ceo = self.create_user("ceo3@ulimiconnect.local", "camp_extension_officer", "+260971000003")
        self.farmer_user = self.create_user("farmer@ulimiconnect.local", "farmer", "+260971000004")
        self.admin = self.create_user("admin@ulimiconnect.local", "system_admin", "+260971000005")
        self.moderator = self.create_user(
            "moderator@ulimiconnect.local",
            "moderator",
            "+260971000006",
            province="Lusaka",
            district="Lusaka",
            district_id=self.location_scope["district"].id,
        )
        self.farmer = FarmerService.register_farmer(
            self.farmer_payload() | {"first_name": "John"},
            registered_by=self.ceo,
        )
        self.own_profile = FarmerService.register_farmer(
            self.farmer_payload(nrc="555555/12/1")
            | {
                "phone_number": "+260971000004",
                "district_id": self.location_scope["kafue_district"].id,
                "camp_id": self.location_scope["kafue_camp"].id,
                "district": "Kafue",
                "camp_extension": "Kafue Central",
            },
            registered_by=self.ceo,
        )
        self.own_profile.user = self.farmer_user
        self.own_profile.is_verified = True
        self.own_profile.verified_by = self.ceo
        self.own_profile.save(
            update_fields=["user", "is_verified", "verified_by", "verified_at", "updated_at"]
        )

    def test_list_farmers_requires_auth(self):
        response = self.client.get("/api/v1/farmers/")
        self.assertEqual(response.status_code, 401)

    def test_filter_by_district(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.get("/api/v1/farmers/?district=Lusaka")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)

    def test_filter_by_camp(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.get("/api/v1/farmers/?camp=Lusaka East")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)

    def test_search_by_name(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.get("/api/v1/farmers/?search=John")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["first_name"], "John")

    def test_search_by_nrc(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.get("/api/v1/farmers/?search=555555/12/1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIn("555555/12/1", response.data["results"][0]["nrc_number"])

    def test_district_dashboard_returns_listing_rows(self):
        listing = self.create_listing(self.farmer)

        self.client.force_authenticate(self.admin)
        response = self.client.get("/api/v1/farmers/district/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["activeListings"], 1)
        self.assertEqual(response.data["listingBreakdown"], [{"status": "ACTIVE", "value": 1}])
        self.assertEqual(len(response.data["listings"]), 1)
        row = response.data["listings"][0]
        self.assertEqual(row["reference"], listing.reference_code)
        self.assertEqual(row["farmerId"], str(self.farmer.id))
        self.assertEqual(row["produce"], "Maize")
        self.assertEqual(row["quantity"], 40.0)
        self.assertEqual(row["unit"], "BAG_50KG")
        self.assertEqual(row["priceZmw"], 320.0)
        self.assertEqual(row["status"], "ACTIVE")

    def test_moderator_can_open_district_dashboard_scoped_to_district(self):
        self.create_listing(self.farmer)
        self.create_listing(self.own_profile, produce_name="Groundnuts")

        self.client.force_authenticate(self.moderator)
        response = self.client.get("/api/v1/farmers/district/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["totalFarmers"], 1)
        self.assertEqual(response.data["farmers"][0]["district"], "Lusaka")
        self.assertEqual([row["produce"] for row in response.data["listings"]], ["Maize"])

    def test_register_as_ceo_succeeds_201(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/1")
        response = self.client.post("/api/v1/farmers/", payload, format="json")
        self.assertEqual(response.status_code, 201)

    def test_register_rejects_future_date_of_birth(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/2")
        payload["date_of_birth"] = date.today() + timedelta(days=1)

        response = self.client.post("/api/v1/farmers/", payload, format="json")

        self.assertEqual(response.status_code, 400)

    def test_register_rejects_underage_date_of_birth(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/4")
        payload["date_of_birth"] = date.today() - timedelta(days=365 * 17)

        response = self.client.post("/api/v1/farmers/", payload, format="json")

        self.assertEqual(response.status_code, 400)

    def test_register_rejects_invalid_zambian_phone(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/5")
        payload["phone_number"] = "+255971234560"

        response = self.client.post("/api/v1/farmers/", payload, format="json")

        self.assertEqual(response.status_code, 400)

    def test_register_rejects_cultivated_land_greater_than_total(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/3")
        payload["total_land_hectares"] = "2.00"
        payload["cultivated_hectares"] = "3.00"

        response = self.client.post("/api/v1/farmers/", payload, format="json")

        self.assertEqual(response.status_code, 400)

    def test_register_rejects_gps_outside_zambia(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/6")
        payload["gps_lat"] = "1.000000"
        payload["gps_lng"] = "28.283300"

        response = self.client.post("/api/v1/farmers/", payload, format="json")

        self.assertEqual(response.status_code, 400)

    def test_register_as_farmer_returns_403(self):
        self.client.force_authenticate(self.farmer_user)
        payload = self.farmer_payload(nrc="654321/12/1")
        response = self.client.post("/api/v1/farmers/", payload, format="json")
        self.assertEqual(response.status_code, 403)

    def test_soft_delete_requires_system_admin(self):
        self.client.force_authenticate(self.ceo)
        response = self.client.post(f"/api/v1/farmers/{self.farmer.id}/soft_delete/")
        self.assertEqual(response.status_code, 403)

    def test_farmer_list_is_scoped_to_own_profile(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get("/api/v1/farmers/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["id"], str(self.own_profile.id))

    def test_farmer_cannot_retrieve_another_farmer_profile(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.get(f"/api/v1/farmers/{self.farmer.id}/")
        self.assertEqual(response.status_code, 404)

    def test_buyer_cannot_browse_the_farmer_registry(self):
        buyer = self.create_user("buyer@ulimiconnect.local", "buyer", "+260971000007")
        self.client.force_authenticate(buyer)

        list_response = self.client.get("/api/v1/farmers/")
        detail_response = self.client.get(f"/api/v1/farmers/{self.farmer.id}/")
        timeline_response = self.client.get(f"/api/v1/farmers/{self.farmer.id}/activity-timeline/")

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.data["results"], [])
        self.assertEqual(detail_response.status_code, 404)
        self.assertEqual(timeline_response.status_code, 404)

    def test_farmer_can_get_own_photo_status(self):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.get("/api/v1/farmers/me/photo/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["has_photo"])

    @patch("config.storage.r2_storage.object_exists", return_value=True)
    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/farmers/photos/self.jpg")
    def test_farmer_can_confirm_own_photo(self, _mock_public_url, _mock_exists):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.post("/api/v1/farmers/me/photo/", format="json")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["has_photo"])
        self.assertEqual(response.data["photo_url"], "https://assets/farmers/photos/self.jpg")

    @patch("config.storage.r2_storage.delete_file")
    def test_farmer_can_delete_own_photo(self, mock_delete):
        self.own_profile.photo_url = "https://assets/farmers/photos/self.jpg"
        self.own_profile.photo_r2_key = f"farmers/photos/{self.own_profile.id}.jpg"
        self.own_profile.save(update_fields=["photo_url", "photo_r2_key"])
        self.client.force_authenticate(self.farmer_user)

        response = self.client.delete("/api/v1/farmers/me/photo/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["has_photo"])
        mock_delete.assert_called_once()

    def test_farmer_presigned_upload_rejects_other_farmer_id(self):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.post(
            "/api/v1/storage/presigned/farmer-photo/",
            {"farmer_id": str(self.farmer.id), "content_type": "image/jpeg"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_error_response_includes_generated_request_id(self):
        response = self.client.get("/api/v1/farmers/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("X-Request-ID", response)
        self.assertEqual(response.data["error"]["request_id"], response["X-Request-ID"])

    def test_request_id_header_is_preserved(self):
        request_id = "test-request-id-123"
        response = self.client.get("/api/v1/farmers/", HTTP_X_REQUEST_ID=request_id)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["X-Request-ID"], request_id)
        self.assertEqual(response.data["error"]["request_id"], request_id)

    def test_invalid_latitude_rejected(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/9")
        payload["gps_lat"] = "95.0"
        response = self.client.post("/api/v1/farmers/", payload, format="json")
        self.assertEqual(response.status_code, 400)

    def test_location_endpoints_return_hierarchy_records(self):
        provinces = self.client.get("/api/v1/locations/provinces/")
        districts = self.client.get(f"/api/v1/locations/districts/?province_id={self.location_scope['province'].id}")
        camps = self.client.get(f"/api/v1/locations/camps/?district_id={self.location_scope['kafue_district'].id}")

        self.assertEqual(provinces.status_code, 200)
        self.assertEqual(districts.status_code, 200)
        self.assertEqual(camps.status_code, 200)
        self.assertEqual(provinces.data[0]["name"], "Lusaka")
        self.assertEqual(districts.data[0]["name"], "Kafue")
        self.assertEqual(camps.data[0]["name"], "Kafue Central")

    def test_create_response_includes_gps_warning(self):
        self.client.force_authenticate(self.ceo)
        payload = self.farmer_payload(nrc="654321/12/7")
        payload["gps_lat"] = "-16.900000"
        payload["gps_lng"] = "27.000000"

        response = self.client.post("/api/v1/farmers/", payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["warnings"])
        self.assertEqual(response.data["gps_validation"]["status"], "warning")


class TestFarmerUploadIntegrationFlow(TestCase, FarmerFactoryMixin):
    def setUp(self):
        self.location_scope = self.create_location_scope()
        self.client = APIClient()
        self.ceo = self.create_user("ceo-upload@ulimiconnect.local", "camp_extension_officer", "+260971000099")
        self.farmer = FarmerService.register_farmer(self.farmer_payload(nrc="333333/12/1"), registered_by=self.ceo)

    @patch("apps.authentication.views.EmailService.send", return_value=None)
    @patch("config.storage.r2_storage.get_public_url", return_value="https://assets/farmers/photos/integration.jpg")
    @patch("config.storage.r2_storage.object_exists", return_value=True)
    @patch(
        "config.storage.r2_storage.generate_presigned_upload_url",
        return_value={
            "url": "https://upload.example/farmers/photos/integration.jpg",
            "key": "farmers/photos/integration.jpg",
            "expires_in": 300,
        },
    )
    def test_login_photo_upload_url_and_confirm_photo_flow(self, mock_presigned, mock_exists, mock_public_url, _mock_email):
        self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": self.ceo.email, "password": "Str0ng!Pass123"},
            format="json",
        )
        otp = OTPService.generate_otp(self.ceo.phone_number)
        login_response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"identifier": self.ceo.email, "otp": otp},
            format="json",
        )
        self.assertEqual(login_response.status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_response.data['access']}")

        upload_response = self.client.get(f"/api/v1/farmers/{self.farmer.id}/photo-upload-url/")
        self.assertEqual(upload_response.status_code, 200)
        self.assertEqual(upload_response.data["upload_url"], "https://upload.example/farmers/photos/integration.jpg")

        confirm_response = self.client.post(f"/api/v1/farmers/{self.farmer.id}/confirm-photo/", format="json")
        self.assertEqual(confirm_response.status_code, 200)
        self.assertEqual(confirm_response.data["photo_url"], "https://assets/farmers/photos/integration.jpg")
        mock_presigned.assert_called_once()
        mock_exists.assert_called_once()
        mock_public_url.assert_called_once()


class TestFarmerVerificationAPI(TestCase, FarmerFactoryMixin):
    """Extension officers and moderators verify or reject farmers in their own district."""

    def setUp(self):
        self.location_scope = self.create_location_scope()
        self.client = APIClient()
        district = self.location_scope["district"]
        self.officer = self.create_user(
            "verify-officer@ulimiconnect.local",
            "camp_extension_officer",
            "+260971002001",
            district_id=district.id,
            camp_id=self.location_scope["camp"].id,
        )
        self.moderator = self.create_user(
            "verify-moderator@ulimiconnect.local",
            "moderator",
            "+260971002002",
            district_id=district.id,
        )
        self.admin = self.create_user("verify-admin@ulimiconnect.local", "system_admin", "+260971002003")
        self.farmer = FarmerService.register_farmer(
            self.farmer_payload(nrc="246810/12/1") | {"phone_number": "+260971002010"},
            registered_by=self.officer,
        )
        self.kafue_farmer = FarmerService.register_farmer(
            self.farmer_payload(nrc="246810/12/2")
            | {
                "phone_number": "+260971002011",
                "district_id": self.location_scope["kafue_district"].id,
                "camp_id": self.location_scope["kafue_camp"].id,
                "district": "Kafue",
                "camp_extension": "Kafue Central",
            },
            registered_by=self.admin,
        )

    def test_extension_officer_verifies_farmer_in_own_district(self):
        self.client.force_authenticate(self.officer)

        response = self.client.post(f"/api/v1/farmers/{self.farmer.id}/verify/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_verified"])
        self.assertTrue(response.data["user_account_created"])
        self.farmer.refresh_from_db()
        self.assertTrue(self.farmer.is_verified)
        self.assertEqual(self.farmer.verification_status, "VERIFIED")
        self.assertEqual(self.farmer.verified_by, self.officer)
        self.assertEqual(self.farmer.user.role, "farmer")
        self.assertEqual(self.farmer.user.email, "260971002010@farmer.ulimiconnect.internal")

    def test_extension_officer_cannot_verify_farmer_in_another_district(self):
        self.client.force_authenticate(self.officer)

        response = self.client.post(f"/api/v1/farmers/{self.kafue_farmer.id}/verify/")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.data["error"]["message"],
            "You can only verify farmers in your own district.",
        )
        self.kafue_farmer.refresh_from_db()
        self.assertFalse(self.kafue_farmer.is_verified)
        self.assertIsNone(self.kafue_farmer.user)

    def test_moderator_rejects_farmers_in_own_district_only(self):
        self.client.force_authenticate(self.moderator)
        payload = {"reason": "NRC photo is unreadable"}

        own_response = self.client.post(f"/api/v1/farmers/{self.farmer.id}/reject/", payload, format="json")
        other_response = self.client.post(
            f"/api/v1/farmers/{self.kafue_farmer.id}/reject/", payload, format="json"
        )

        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(own_response.data["verification_status"], "REJECTED")
        self.assertEqual(own_response.data["rejection_reason"], "NRC photo is unreadable")
        self.farmer.refresh_from_db()
        self.assertEqual(self.farmer.rejected_by, self.moderator)
        self.assertEqual(other_response.status_code, 403)
        self.assertEqual(
            other_response.data["error"]["message"],
            "You can only reject farmers in your own district.",
        )
        self.kafue_farmer.refresh_from_db()
        self.assertEqual(self.kafue_farmer.verification_status, "PENDING")

    def test_moderator_bulk_rejects_farmers_through_bulk_operations(self):
        self.client.force_authenticate(self.moderator)

        response = self.client.post(
            "/api/v1/farmers/bulk-operations/",
            {
                "operation": "reject",
                "ids": [str(self.farmer.id), str(self.kafue_farmer.id)],
                "reason": "Duplicate registration",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["operation"], "reject")
        self.assertEqual(
            response.data["results"],
            [
                {"farmer_id": str(self.farmer.id), "status": "rejected"},
                {
                    "farmer_id": str(self.kafue_farmer.id),
                    "status": "error",
                    "detail": "You can only reject farmers in your own district.",
                },
            ],
        )
        self.farmer.refresh_from_db()
        self.kafue_farmer.refresh_from_db()
        self.assertEqual(self.farmer.verification_status, "REJECTED")
        self.assertEqual(self.kafue_farmer.verification_status, "PENDING")

    def test_system_admin_verifies_farmer_in_any_district(self):
        self.client.force_authenticate(self.admin)

        response = self.client.post(f"/api/v1/farmers/{self.kafue_farmer.id}/verify/")

        self.assertEqual(response.status_code, 200)
        self.kafue_farmer.refresh_from_db()
        self.assertTrue(self.kafue_farmer.is_verified)
        self.assertEqual(self.kafue_farmer.verified_by, self.admin)

    def test_officer_without_district_assignment_cannot_verify(self):
        unassigned_officer = self.create_user(
            "verify-unassigned@ulimiconnect.local",
            "camp_extension_officer",
            "+260971002005",
        )
        self.client.force_authenticate(unassigned_officer)

        response = self.client.post(f"/api/v1/farmers/{self.farmer.id}/verify/")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.data["error"]["message"],
            "Your account is missing a district assignment.",
        )
        self.farmer.refresh_from_db()
        self.assertFalse(self.farmer.is_verified)

    def test_buyers_and_farmers_cannot_verify_or_reject_farmers(self):
        for index, role in enumerate(("buyer", "farmer")):
            with self.subTest(role=role):
                user = self.create_user(f"verify-{role}@ulimiconnect.local", role, f"+26097100202{index}")
                self.client.force_authenticate(user)

                verify_response = self.client.post(f"/api/v1/farmers/{self.farmer.id}/verify/")
                reject_response = self.client.post(
                    f"/api/v1/farmers/{self.farmer.id}/reject/",
                    {"reason": "Not a farmer"},
                    format="json",
                )
                bulk_response = self.client.post(
                    "/api/v1/farmers/bulk-operations/",
                    {"operation": "reject", "ids": [str(self.farmer.id)], "reason": "Not a farmer"},
                    format="json",
                )

                self.assertEqual(verify_response.status_code, 403)
                self.assertEqual(reject_response.status_code, 403)
                self.assertEqual(bulk_response.status_code, 403)

        self.farmer.refresh_from_db()
        self.assertEqual(self.farmer.verification_status, "PENDING")


class TestFarmerDashboardAPI(TestCase, FarmerFactoryMixin):
    def setUp(self):
        self.location_scope = self.create_location_scope()
        self.client = APIClient()
        self.ceo = self.create_user("ceo-dashboard@ulimiconnect.local", "camp_extension_officer", "+260971001001")
        self.farmer_user = self.create_user("dashboard-farmer@ulimiconnect.local", "farmer", "+260971001002")
        self.farmer = FarmerService.register_farmer(
            self.farmer_payload(nrc="444444/12/1")
            | {
                "phone_number": self.farmer_user.phone_number,
                "district_id": self.location_scope["district"].id,
                "camp_id": self.location_scope["camp"].id,
                "district": "Chongwe",
                "camp_extension": "Kasisi Camp",
                "primary_crop": "Maize",
                "mobile_money_number": self.farmer_user.phone_number,
            },
            registered_by=self.ceo,
        )
        self.farmer.user = self.farmer_user
        self.farmer.is_verified = True
        self.farmer.verified_by = self.ceo
        self.farmer.save(update_fields=["user", "is_verified", "verified_by", "updated_at"])

        self.payment = PaymentRecord.objects.create(
            idempotency_key="payment-dashboard-1",
            farmer=self.farmer,
            amount=Decimal("8945.89"),
            currency="ZMW",
            provider=PaymentRecord.Provider.LIPILA,
            status=PaymentRecord.Status.COMPLETED,
            description="Produce settlement",
            metadata={"wallet_provider": "mtn", "wallet_expiry": "12/26"},
            initiated_by=self.ceo,
        )

        self.listing = self.create_listing(self.farmer, created_by=self.farmer_user)
        self.buyer = self.create_user("dashboard-buyer@ulimiconnect.local", "buyer", "+260971001003")
        ListingInquiry.objects.create(
            listing=self.listing,
            buyer=self.buyer,
            message="Is the maize still available?",
        )

        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.ZNFU_MARKET,
            province="Lusaka",
            season="2025/26",
            price_zmw=Decimal("5.20"),
            unit=MarketPrice.Unit.PER_KG,
        )
        MarketPrice.objects.create(
            commodity=MarketPrice.Commodity.MAIZE,
            source=MarketPrice.Source.ZNFU_MARKET,
            province="Lusaka",
            season="2025/26",
            price_zmw=Decimal("5.75"),
            unit=MarketPrice.Unit.PER_KG,
        )

    def test_farmer_dashboard_returns_aggregated_payload(self):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.get("/api/v1/farmers/me/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["id"], str(self.farmer_user.id))
        self.assertEqual(response.data["farmer"]["id"], str(self.farmer.id))
        self.assertEqual(response.data["farmer"]["farmerId"], self.farmer.farmer_id_display)
        self.assertTrue(response.data["farmer"]["farmerId"].startswith("UC-"))
        self.assertEqual(response.data["farmer"]["verifiedLabel"], "Verified Farmer")
        dashboard = response.data["dashboard"]
        self.assertEqual(
            set(dashboard),
            {
                "listings",
                "latestPayment",
                "score",
                "market",
                "notifications",
                "activity",
                "unread_notification_count",
            },
        )
        self.assertEqual(
            dashboard["listings"],
            {
                "activeCount": 1,
                "openInquiryCount": 1,
                "latest": {
                    "id": str(self.listing.id),
                    "reference": self.listing.reference_code,
                    "produce": "Maize",
                    "quantity": "40.00 50 kg bag",
                    "price": "ZMW 320.00",
                    "status": "Active",
                    "dateLabel": self.listing.created_at.strftime("%d %b %Y"),
                },
            },
        )
        self.assertEqual(dashboard["latestPayment"]["status"], "Completed")
        self.assertEqual(dashboard["market"]["crop"], "Maize")
        self.assertEqual(
            {item["title"] for item in dashboard["notifications"]},
            {"Listing update", "Payment update"},
        )
        self.assertEqual(
            {item["type"] for item in dashboard["activity"]},
            {"Listing", "Payment"},
        )

    def test_dashboard_listing_summary_follows_listing_status(self):
        self.client.force_authenticate(self.farmer_user)

        ProduceListing.objects.filter(pk=self.listing.pk).update(status=ProduceListing.Status.SOLD)
        sold_response = self.client.get("/api/v1/farmers/me/dashboard/")

        self.assertEqual(sold_response.status_code, 200)
        sold_listings = sold_response.data["dashboard"]["listings"]
        self.assertEqual(sold_listings["activeCount"], 0)
        self.assertEqual(sold_listings["latest"]["status"], "Sold")

        ProduceListing.objects.filter(farmer=self.farmer).delete()
        empty_response = self.client.get("/api/v1/farmers/me/dashboard/")

        self.assertEqual(empty_response.status_code, 200)
        self.assertEqual(
            empty_response.data["dashboard"]["listings"],
            {"activeCount": 0, "openInquiryCount": 0, "latest": None},
        )
        self.assertEqual(
            [item["type"] for item in empty_response.data["dashboard"]["activity"]],
            ["Payment"],
        )

    def test_dashboard_includes_signed_qr_id_token(self):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.get("/api/v1/farmers/me/dashboard/")

        self.assertEqual(response.status_code, 200)
        qr_payload = response.data["farmer"].get("qrIdCard", {})
        self.assertIn("token", qr_payload)
        self.assertIn("expiresAt", qr_payload)
        self.assertEqual(qr_payload.get("schema"), "signed-v1")

    def test_dashboard_returns_404_without_farmer_profile(self):
        other_user = self.create_user("nofarmer@ulimiconnect.local", "farmer", "+260971001099")
        self.client.force_authenticate(other_user)

        response = self.client.get("/api/v1/farmers/me/dashboard/")

        self.assertEqual(response.status_code, 404)

    def test_profile_endpoint_returns_profile_payload(self):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.get("/api/v1/farmers/me/profile/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["farmer"]["id"], str(self.farmer.id))
        self.assertIn("activity", response.data)
        self.assertEqual(response.data["account"]["activeListings"], 1)

    def test_verify_qr_endpoint_returns_farmer_data(self):
        qr_data = FarmerService._serialize_qr_payload(FarmerService._build_qr_payload(self.farmer))
        self.client.force_authenticate(self.ceo)

        response = self.client.post("/api/v1/farmers/verify-qr/", {"qr_data": qr_data}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["valid"])
        self.assertEqual(response.data["farmer"]["id"], str(self.farmer.id))

    def test_verify_qr_endpoint_rejects_invalid_token(self):
        self.client.force_authenticate(self.ceo)

        response = self.client.post("/api/v1/farmers/verify-qr/", {"qr_data": "bad-token"}, format="json")

        self.assertEqual(response.status_code, 400)

    def test_profile_patch_updates_farmer_profile(self):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.patch(
            "/api/v1/farmers/me/profile/",
            {
                "fullName": "Mary Zulu",
                "nrc": "777777/12/1",
                "primaryCrop": "Soybeans",
                "district_id": str(self.location_scope["kafue_district"].id),
                "mobileMoneyNumber": "+260977123456",
                "bankName": "Zanaco",
                "bankAccountNumber": "1234567890",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.farmer.refresh_from_db()
        self.farmer_user.refresh_from_db()
        self.assertEqual(self.farmer.full_name, "Mary Zulu")
        self.assertEqual(self.farmer.nrc_number, "777777/12/1")
        self.assertEqual(self.farmer.primary_crop, "Soybeans")
        self.assertEqual(self.farmer.province, "Lusaka")
        self.assertEqual(self.farmer.district, "Kafue")
        self.assertEqual(self.farmer.district_ref_id, self.location_scope["kafue_district"].id)
        self.assertEqual(self.farmer.camp_id, None)
        self.assertEqual(self.farmer.camp_extension, "")
        self.assertEqual(self.farmer.mobile_money_number, "+260977123456")
        self.assertEqual(self.farmer.bank_name, "Zanaco")
        self.assertEqual(self.farmer.bank_account_number, "1234567890")
        self.assertEqual(self.farmer_user.full_name, "Mary Zulu")
        self.assertEqual(response.data["farmer"]["districtId"], str(self.location_scope["kafue_district"].id))

    def test_payments_endpoint_returns_payment_history(self):
        self.client.force_authenticate(self.farmer_user)

        response = self.client.get("/api/v1/farmers/me/payments/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["history"][0]["status"], "Completed")
        self.assertEqual(response.data["history"][0]["reference"], "payment-dashboard-1")
        self.assertEqual(response.data["latestPayment"]["provider"], "Lipila")

    def test_cooperative_payment_report_counts_member_listings(self):
        cooperative = Cooperative.objects.create(
            name="Lusaka East Growers",
            registration_number="COOP-001",
            district=self.location_scope["district"],
            leader=self.farmer,
            leader_user=self.farmer_user,
        )
        self.farmer.cooperative = cooperative
        self.farmer.save(update_fields=["cooperative", "updated_at"])
        self.client.force_authenticate(self.farmer_user)

        response = self.client.get("/api/v1/farmers/me/cooperative/payment-report/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["stats"],
            {"members": 1, "totalListings": 1, "totalPaymentsZmw": "ZMW 8,946"},
        )
        self.assertEqual(
            response.data["payments"],
            [
                {
                    "name": "Mary Banda",
                    "listings": 1,
                    "amountZmw": "8,946",
                    "method": "Lipila",
                    "status": "Paid",
                }
            ],
        )

    def test_market_prices_endpoint_returns_crop_cards(self):
        ZamaceQuote.objects.create(
            id=uuid4(), commodity="maize", location="Kabwe", grade="A",
            observed_on=timezone.localdate(), zmw_per_tonne=5000,
            quantity_tonnes=200, in_spot_feed=True,
        )
        self.client.force_authenticate(self.farmer_user)

        response = self.client.get("/api/v1/farmers/me/market-prices/")

        self.assertEqual(response.status_code, 200)
        exchange = response.data["exchange_prices"]
        self.assertEqual(len(exchange), 1)
        self.assertEqual(exchange[0]["zmw_per_50kg"], "250.00")
        self.assertEqual(exchange[0]["source"], "ZAMACE")
        self.assertNotIn("open_market_price", exchange[0])
        self.assertGreaterEqual(len(response.data["crops"]), 1)
        self.assertEqual(response.data["selectedCrop"], "Maize")
