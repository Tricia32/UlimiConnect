"""Farmer profile fields returned by the farmer detail endpoint, per role."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.farmers.models import Camp, District, Province
from apps.farmers.services import FarmerService

User = get_user_model()

# Everything the full profile serializer exposes to field staff and to the farmer.
FULL_PROFILE_FIELDS = {
    "id",
    "first_name",
    "last_name",
    "gender",
    "date_of_birth",
    "nrc_number",
    "phone_number",
    "province",
    "district",
    "camp_extension",
    "village",
    "farming_type",
    "total_land_hectares",
    "cultivated_hectares",
    "primary_crop",
    "secondary_crops",
    "crop_type_id",
    "latitude",
    "longitude",
    "is_verified",
    "verified_by_id",
    "nominee_name",
    "nominee_nrc",
    "mobile_money_number",
    "bank_name",
    "bank_account_number",
    "farmer_details_source",
    "created_at",
    "profile_photo_url",
    "cooperative_id",
    "cooperative_name",
    "ziamis_phone_verified",
    "ziamis_verified_at",
}


class FarmerProfileSerializerTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.province = Province.objects.create(name="Southern", code="10")
        self.district = District.objects.create(name="Choma", code="1001", province=self.province)
        self.camp = Camp.objects.create(name="Mapanza", camp_code="1001-01", district=self.district)

        self.officer = User.objects.create_user(
            email="officer@ulimiconnect.local",
            full_name="Camp Officer",
            phone_number="+260970000002",
            password="testpassword",
            role="camp_extension_officer",
            district_id=self.district.id,
            camp_id=self.camp.id,
        )
        self.moderator = User.objects.create_user(
            email="moderator@ulimiconnect.local",
            full_name="District Moderator",
            phone_number="+260970000001",
            password="testpassword",
            role="moderator",
            district_id=self.district.id,
        )
        self.admin = User.objects.create_user(
            email="admin@ulimiconnect.local",
            full_name="System Admin",
            phone_number="+260970000004",
            password="testpassword",
            role="system_admin",
        )
        self.farmer_user = User.objects.create_user(
            email="john.banda@ulimiconnect.local",
            full_name="John Banda",
            phone_number="+260970000003",
            password="testpassword",
            role="farmer",
        )

        self.farmer = FarmerService.register_farmer(
            {
                "user": self.farmer_user,
                "first_name": "John",
                "last_name": "Banda",
                "gender": "M",
                "date_of_birth": "1980-01-01",
                "nrc_number": "123456/10/1",
                "phone_number": "+260970000003",
                "camp": self.camp,
                "farming_type": "SUBSISTENCE",
                "total_land_hectares": 5.0,
                "cultivated_hectares": 2.0,
                "primary_crop": "MAIZE",
                "latitude": -16.0,
                "longitude": 27.0,
            },
            registered_by=self.officer,
        )

    def assert_full_profile(self, user):
        self.client.force_authenticate(user=user)

        response = self.client.get(f"/api/v1/farmers/{self.farmer.id}/")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), FULL_PROFILE_FIELDS)
        self.assertEqual(data["nrc_number"], "123456/10/1")
        self.assertEqual(data["district"], "Choma")
        self.assertEqual(data["camp_extension"], "Mapanza")
        self.assertIsNone(data["cooperative_id"])
        self.assertIsNone(data["cooperative_name"])

    def test_field_staff_roles_get_full_profile_fields(self):
        for user in (self.officer, self.moderator, self.admin):
            with self.subTest(role=user.role):
                self.assert_full_profile(user)

    def test_farmer_gets_full_profile_fields_for_own_record(self):
        self.assert_full_profile(self.farmer_user)
