from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.farmers.models import Camp, FarmerNominee, Province, District
from apps.farmers.services import FarmerService


User = get_user_model()


class NomineeTeamAccessTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.province = Province.objects.create(name="Lusaka", code="LS")
        self.district = District.objects.create(name="Lusaka", province=self.province, code="LS-LSK")
        self.camp = Camp.objects.create(name="Lusaka East", district=self.district, camp_code="LSK-EAST")
        self.officer = User.objects.create_user(
            email="officer-nominees@ulimiconnect.local",
            full_name="Extension Officer",
            phone_number="+260977910001",
            role="camp_extension_officer",
            password="Str0ng!Pass123",
        )
        self.farmer_user = User.objects.create_user(
            email="farmer-nominees@ulimiconnect.local",
            full_name="Mary Banda",
            phone_number="+260977910002",
            role="farmer",
            password="Str0ng!Pass123",
        )
        self.farmer = FarmerService.register_farmer(
            {
                "first_name": "Mary",
                "last_name": "Banda",
                "gender": "F",
                "nrc_number": "121212/12/1",
                "phone_number": self.farmer_user.phone_number,
                "province": "Lusaka",
                "district": "Lusaka",
                "camp_extension": "Lusaka East",
                "province_id": self.province.id,
                "district_id": self.district.id,
                "camp_id": self.camp.id,
                "gps_lat": "-15.416700",
                "gps_lng": "28.283300",
            },
            registered_by=self.officer,
        )
        self.farmer.user = self.farmer_user
        self.farmer.save(update_fields=["user", "updated_at"])

    def nominee_payload(self, suffix="1", **overrides):
        payload = {
            "farmer": str(self.farmer.id),
            "full_name": f"Nominee {suffix}",
            "nrc_number": f"88888{suffix}/12/1",
            "phone_number": f"+26097792000{suffix}",
            "relationship": "Family",
            "can_deliver_crop": True,
            "can_receive_payment": False,
        }
        payload.update(overrides)
        return payload

    def test_farmer_can_hold_only_two_non_revoked_nominee_slots(self):
        self.client.force_authenticate(self.farmer_user)

        r1 = self.client.post("/api/v1/nominees/", self.nominee_payload("1"), format="json")
        r2 = self.client.post("/api/v1/nominees/", self.nominee_payload("2"), format="json")
        r3 = self.client.post("/api/v1/nominees/", self.nominee_payload("3"), format="json")

        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r3.status_code, 400)
        self.assertIn("maximum of 2", str(r3.data))

    def test_nominee_slots_are_counted_per_season_code(self):
        self.client.force_authenticate(self.farmer_user)

        current_season = [
            self.client.post(
                "/api/v1/nominees/",
                self.nominee_payload(suffix, season_code="2026/27"),
                format="json",
            )
            for suffix in ("1", "2", "3")
        ]
        next_season = self.client.post(
            "/api/v1/nominees/",
            self.nominee_payload("4", season_code="2027/28"),
            format="json",
        )

        self.assertEqual([response.status_code for response in current_season], [201, 201, 400])
        self.assertEqual(current_season[0].data["season_code"], "2026/27")
        self.assertIn("maximum of 2", str(current_season[2].data))
        self.assertEqual(next_season.status_code, 201)
        self.assertEqual(FarmerNominee.count_non_revoked(self.farmer, "2026/27"), 2)
        self.assertEqual(FarmerNominee.count_non_revoked(self.farmer, "2027/28"), 1)

    def test_nominee_requires_permission_and_both_consents_before_activation(self):
        self.client.force_authenticate(self.officer)

        invalid = self.client.post(
            "/api/v1/nominees/",
            self.nominee_payload("4", can_deliver_crop=False, can_receive_payment=False),
            format="json",
        )
        self.assertEqual(invalid.status_code, 400)

        created = self.client.post("/api/v1/nominees/", self.nominee_payload("5"), format="json")
        self.assertEqual(created.status_code, 201)
        nominee_id = created.data["id"]

        activate_before_consent = self.client.post(f"/api/v1/nominees/{nominee_id}/activate/")
        self.assertEqual(activate_before_consent.status_code, 400)

        self.client.post(f"/api/v1/nominees/{nominee_id}/record-farmer-authorization/")
        self.client.post(f"/api/v1/nominees/{nominee_id}/record-witnessed-terms/", {"terms_version": "nominee-v1"}, format="json")
        activated = self.client.post(f"/api/v1/nominees/{nominee_id}/activate/")

        self.assertEqual(activated.status_code, 200)
        self.assertEqual(activated.data["status"], FarmerNominee.Status.ACTIVE)
        self.assertTrue(activated.data["farmer_authorized_at"])
        self.assertTrue(activated.data["nominee_terms_accepted_at"])
        self.assertEqual(activated.data["terms_acceptance_method"], "officer_witnessed")
        self.assertEqual(activated.data["permission_summary"], ["hand_over_produce"])

    def test_nominee_me_returns_only_active_assignments(self):
        self.client.force_authenticate(self.officer)
        created = self.client.post("/api/v1/nominees/", self.nominee_payload("6"), format="json")
        self.assertEqual(created.data["temporary_password"], "UlimiConnect@123")
        nominee = FarmerNominee.objects.get(pk=created.data["id"])
        self.assertEqual(nominee.user.email, "nominee-260977920006@ulimiconnect.local")
        self.client.post(f"/api/v1/nominees/{nominee.id}/record-farmer-authorization/")
        self.client.post(f"/api/v1/nominees/{nominee.id}/record-witnessed-terms/", {"terms_version": "nominee-v1"}, format="json")
        self.client.post(f"/api/v1/nominees/{nominee.id}/activate/")
        nominee.refresh_from_db()

        self.client.force_authenticate(nominee.user)
        response = self.client.get("/api/v1/nominees/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], str(nominee.id))

    def test_payment_only_nominee_is_not_granted_produce_handover(self):
        nominee = FarmerNominee.objects.create(
            farmer=self.farmer,
            full_name="Payment Nominee",
            nrc_number="999991/12/1",
            phone_number="+260977930001",
            can_deliver_crop=False,
            can_receive_payment=True,
            status=FarmerNominee.Status.ACTIVE,
            farmer_authorized_by=self.farmer_user,
            farmer_authorized_at=timezone.now(),
            nominee_terms_accepted_by=self.officer,
            nominee_terms_accepted_at=timezone.now(),
            terms_version="nominee-v1",
            terms_acceptance_method=FarmerNominee.TERMS_ACCEPTANCE_METHOD_OFFICER_WITNESSED,
        )
        self.client.force_authenticate(self.officer)

        response = self.client.get(f"/api/v1/nominees/{nominee.id}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["permission_summary"], ["collect_payments"])
        self.assertEqual(response.data["terms_acceptance_method"], "officer_witnessed")
        self.assertEqual(response.data["consent_status"], "ready")

    def test_revoked_nominee_history_can_be_deleted(self):
        self.client.force_authenticate(self.farmer_user)
        created = self.client.post("/api/v1/nominees/", self.nominee_payload("7"), format="json")
        nominee = FarmerNominee.objects.get(pk=created.data["id"])

        revoked = self.client.post(f"/api/v1/nominees/{nominee.id}/revoke/")
        self.assertEqual(revoked.status_code, 200)

        deleted = self.client.delete(f"/api/v1/nominees/{nominee.id}/")
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(FarmerNominee.objects.filter(pk=nominee.id).exists())

    def test_active_nominee_history_cannot_be_deleted(self):
        self.client.force_authenticate(self.farmer_user)
        created = self.client.post("/api/v1/nominees/", self.nominee_payload("8"), format="json")
        nominee = FarmerNominee.objects.get(pk=created.data["id"])

        response = self.client.delete(f"/api/v1/nominees/{nominee.id}/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Only revoked nominees can be deleted", str(response.data))
