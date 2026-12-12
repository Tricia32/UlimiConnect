"""Operations workspace tests: /api/v1/operations/.

Covers access control, request creation (admin and officer with consent), marketplace
linking, driver assignment, the status timeline, POD/PRCN documents, cold-chain
alerts, SMS status links, the dashboard and audit history.
"""
from __future__ import annotations

import io
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.authentication.models import User
from apps.farmers.models import Farmer
from apps.marketplace.models import BuyerProfile, ListingInquiry, ProduceListing
from apps.notifications.models import NotificationLog

from . import services
from .models import Delivery, DeliveryDocument, DeliveryEvent, DriverProfile, FarmerConsent, Transporter
from .permissions import OPERATIONS_OFFICER_GROUP

BASE = "/api/v1/operations"


def png_bytes() -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (2, 2)).save(data, format="PNG")
    return data.getvalue()


class OperationsFixture(TestCase):
    _n = 0

    @classmethod
    def _next(cls):
        OperationsFixture._n += 1
        return OperationsFixture._n

    def make_user(self, role, **extra):
        n = self._next()
        return User.objects.create_user(
            email=f"ops{n}@example.com", password="Passw0rd!x", phone_number=f"+26095{n:07d}",
            full_name=extra.pop("full_name", f"{role} {n}"), role=role, **extra,
        )

    def make_farmer(self, district="Chongwe", verified=True):
        n = self._next()
        user = self.make_user("farmer", full_name=f"Mary Banda {n}")
        return Farmer.objects.create(
            user=user, first_name="Mary", last_name=f"Banda{n}", gender="F", nrc_number=f"{n:06d}/11/1",
            phone_number=user.phone_number, province="Lusaka", district_text=district, village="Kanakantapa",
            is_verified=verified,
        )

    def make_buyer(self):
        user = self.make_user("buyer", full_name="Chipo Phiri")
        BuyerProfile.objects.create(
            user=user, buyer_type=BuyerProfile.BuyerType.RESTAURANT, organisation_name="Chipo's Kitchen",
            province="Lusaka", district_text="Lusaka", terms_accepted_at=timezone.now(), contact_consent_at=timezone.now(),
        )
        return user

    def make_driver(self, refrigerated=False):
        driver = self.make_user("driver", full_name="Joseph Mwale")
        DriverProfile.objects.create(user=driver, vehicle_registration="ABC 1234", has_refrigeration=refrigerated)
        return driver

    def make_officer(self, district="Chongwe", authorised=True):
        officer = self.make_user("camp_extension_officer", district=district, province="Lusaka")
        if authorised:
            officer.groups.add(Group.objects.get_or_create(name=OPERATIONS_OFFICER_GROUP)[0])
        return officer

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        storage_patch = patch.object(
            DeliveryDocument._meta.get_field("file"), "storage",
            __import__("django.core.files.storage", fromlist=["FileSystemStorage"]).FileSystemStorage(location=self.media),
        )
        storage_patch.start()
        self.addCleanup(storage_patch.stop)
        sms = patch("apps.notifications.services.SMSService.send", side_effect=self._fake_sms)
        self.sms = sms.start()
        self.addCleanup(sms.stop)

        self.admin = self.make_user("system_admin")
        self.farmer = self.make_farmer()
        self.buyer = self.make_buyer()
        self.driver = self.make_driver()
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def _fake_sms(self, phone, body):
        return NotificationLog.objects.create(
            recipient_phone=phone, channel=NotificationLog.Channel.SMS, body=body,
            status=NotificationLog.Status.SKIPPED, provider_response={"reason": "SMS_GATEWAY_NOT_CONFIGURED"},
        )

    def payload(self, **extra):
        data = {
            "farmer": str(self.farmer.id), "buyer": str(self.buyer.id), "produce": "Tomatoes", "quantity": "500",
            "unit": "kg", "pickup": "Kanakantapa farm gate", "destination": "Soweto Market, Lusaka",
            "delivery_district": "Lusaka", "preferred_date": str(timezone.localdate() + timedelta(days=3)),
            "transport_cost_zmw": "450.00", "cost_payer": "BUYER",
        }
        data.update(extra)
        return data

    def create(self, **extra):
        response = self.client.post(f"{BASE}/deliveries/", self.payload(**extra), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data


class AccessTests(OperationsFixture):
    def test_roles_without_operations_access_are_refused(self):
        for user in (self.make_user("moderator"), self.buyer, self.driver, self.farmer.user, self.make_officer(authorised=False)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(f"{BASE}/dashboard/").status_code, 403, user.role)
            self.assertEqual(self.client.get(f"{BASE}/me/").data["access"], None)

    def test_unauthenticated_is_refused(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f"{BASE}/deliveries/").status_code, 401)

    def test_admin_grants_officer_access(self):
        officer = self.make_officer(authorised=False)
        response = self.client.post(f"{BASE}/officers/", {"user_id": str(officer.id), "grant": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(officer)
        self.assertEqual(self.client.get(f"{BASE}/me/").data["access"], "officer")
        self.assertEqual(self.client.post(f"{BASE}/officers/", {"user_id": str(officer.id), "grant": True}, format="json").status_code, 403)

    def test_officer_is_scoped_to_district(self):
        own = self.create()
        far_farmer = self.make_farmer(district="Kasama")
        other = self.create(farmer=str(far_farmer.id))
        self.client.force_authenticate(self.make_officer(district="Chongwe"))
        ids = {row["id"] for row in self.client.get(f"{BASE}/deliveries/").data["results"]}
        self.assertIn(own["id"], ids)
        self.assertNotIn(other["id"], ids)
        self.assertEqual(self.client.get(f"{BASE}/deliveries/{other['id']}/").status_code, 404)
        farmers = {row["id"] for row in self.client.get(f"{BASE}/farmers/").data["results"]}
        self.assertNotIn(str(far_farmer.id), farmers)

    def test_officer_cannot_write_directory_or_assign(self):
        delivery = self.create()
        self.client.force_authenticate(self.make_officer())
        self.assertEqual(self.client.get(f"{BASE}/transporters/").status_code, 200)
        self.assertEqual(self.client.post(f"{BASE}/transporters/", {"name": "X", "phone_number": "+260971"}, format="json").status_code, 403)
        response = self.client.post(f"{BASE}/deliveries/{delivery['id']}/assign/", {"driver": str(self.driver.id)}, format="json")
        self.assertEqual(response.status_code, 403)


class CreateTests(OperationsFixture):
    def test_admin_creates_request_with_cost_and_timeline(self):
        data = self.create()
        self.assertTrue(data["reference_code"].startswith("DL-"))
        self.assertEqual(data["status"], "REQUESTED")
        self.assertEqual(data["collection_district"], "Chongwe")
        self.assertEqual(data["cost_payer"], "BUYER")
        self.assertEqual(Decimal(data["transport_cost_zmw"]), Decimal("450.00"))
        self.assertEqual(data["channel"], "ADMIN_WEB")
        self.assertEqual([e["to_status"] for e in data["events"]], ["REQUESTED"])

    def test_collection_point_defaults_to_farmer_location(self):
        data = self.payload()
        del data["pickup"]
        response = self.client.post(f"{BASE}/deliveries/", data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["pickup"], "Kanakantapa, Chongwe")

    def test_unverified_farmer_rejected(self):
        farmer = self.make_farmer(verified=False)
        response = self.client.post(f"{BASE}/deliveries/", self.payload(farmer=str(farmer.id)), format="json")
        self.assertEqual(response.status_code, 400)

    def test_delivery_date_before_collection_rejected(self):
        response = self.client.post(
            f"{BASE}/deliveries/",
            self.payload(requested_delivery_date=str(timezone.localdate())), format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("delivery date", response.data["error"]["message"])

    def test_officer_must_record_consent(self):
        officer = self.make_officer()
        self.client.force_authenticate(officer)
        response = self.client.post(f"{BASE}/deliveries/", self.payload(), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("consent", response.data["error"]["message"])

        consent = {
            "method": "IN_PERSON_VERBAL", "scopes": ["CREATE_REQUEST", "SHARE_CONTACT"],
            "statement_read": "Ulimi Connect will arrange transport for your tomatoes and share your number with the driver.",
            "consent_given_at": timezone.now().isoformat(), "language": "nya",
        }
        response = self.client.post(f"{BASE}/deliveries/", self.payload(consent=consent), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["channel"], "OFFICER")
        self.assertTrue(response.data["events"][0]["on_behalf_of_farmer"])
        record = FarmerConsent.objects.get(delivery_id=response.data["id"])
        self.assertEqual(record.officer, officer)
        self.assertEqual(record.sms_confirmation.status, NotificationLog.Status.SKIPPED)
        self.assertEqual(response.data["consents"][0]["sms_status"], "SKIPPED")

    def test_links_marketplace_deal(self):
        listing = ProduceListing.objects.create(
            farmer=self.farmer, produce_name="Rape", quantity=Decimal("20"), unit=ProduceListing.Unit.BUNCH,
            price_zmw=Decimal("5"), contact_consent_at=timezone.now(),
        )
        inquiry = ListingInquiry.objects.create(listing=listing, buyer=self.buyer, status=ListingInquiry.Status.COMPLETED)
        data = self.create(inquiry=str(inquiry.id), buyer=None, produce="", unit="")
        self.assertEqual(data["produce"], "Rape")
        self.assertEqual(data["inquiry_summary"]["listing_reference"], listing.reference_code)
        self.assertEqual(str(data["buyer"]), str(self.buyer.id))

        open_inquiry = ListingInquiry.objects.create(listing=listing, buyer=self.make_buyer())
        response = self.client.post(f"{BASE}/deliveries/", self.payload(inquiry=str(open_inquiry.id)), format="json")
        self.assertEqual(response.status_code, 400)

    def test_marketplace_behaviour_unchanged(self):
        """Creating deliveries does not touch listings or inquiries."""
        listing = ProduceListing.objects.create(
            farmer=self.farmer, produce_name="Maize", quantity=Decimal("10"), price_zmw=Decimal("300"),
            unit=ProduceListing.Unit.BAG_50KG, contact_consent_at=timezone.now(),
        )
        inquiry = ListingInquiry.objects.create(listing=listing, buyer=self.buyer, status=ListingInquiry.Status.RESPONDED)
        self.create(inquiry=str(inquiry.id))
        listing.refresh_from_db()
        inquiry.refresh_from_db()
        self.assertEqual(listing.status, ProduceListing.Status.ACTIVE)
        self.assertEqual(inquiry.status, ListingInquiry.Status.RESPONDED)


class WorkflowTests(OperationsFixture):
    def assign(self, delivery_id, driver=None, **extra):
        return self.client.post(
            f"{BASE}/deliveries/{delivery_id}/assign/", {"driver": str((driver or self.driver).id), **extra}, format="json"
        )

    def move(self, delivery_id, to_status, **extra):
        return self.client.post(f"{BASE}/deliveries/{delivery_id}/transition/", {"to_status": to_status, **extra}, format="json")

    def test_full_lifecycle_with_timeline_and_sms(self):
        delivery = self.create()
        response = self.assign(delivery["id"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "ASSIGNED")
        self.assertEqual(response.data["vehicle"]["registration"], "ABC 1234")
        self.assertEqual(response.data["allowed_transitions"], ["REQUESTED", "COLLECTED", "CANCELLED"])
        for status_value in ("COLLECTED", "IN_TRANSIT", "DELIVERED"):
            response = self.move(delivery["id"], status_value)
            self.assertEqual(response.status_code, 200, response.data)
        data = response.data
        self.assertEqual(data["status"], "DELIVERED")
        self.assertEqual(
            [e["to_status"] for e in data["events"] if e["kind"] == "STATUS"],
            ["REQUESTED", "ASSIGNED", "COLLECTED", "IN_TRANSIT", "DELIVERED"],
        )
        for field in ("assigned_at", "collected_at", "in_transit_at", "delivered_at"):
            self.assertIsNotNone(data[field])
        self.assertEqual(data["allowed_transitions"], [])
        roles = sorted({n["recipient_role"] for n in data["notifications"]})
        self.assertEqual(roles, ["buyer", "driver", "farmer"])
        self.assertTrue(all(n["status"] == "SKIPPED" for n in data["notifications"]))
        driver_sms = next(n for n in data["notifications"] if n["recipient_role"] == "driver")
        self.assertNotIn(self.farmer.phone_number, driver_sms["body"])
        self.assertIn("missing_pod", [a["code"] for a in data["alerts"]])

    def test_illegal_transitions_rejected(self):
        delivery = self.create()
        self.assertEqual(self.move(delivery["id"], "DELIVERED").status_code, 409)
        self.assertEqual(self.move(delivery["id"], "ASSIGNED").status_code, 400)
        self.assertEqual(self.move(delivery["id"], "CANCELLED").status_code, 400)  # reason required
        response = self.move(delivery["id"], "CANCELLED", reason="Buyer no longer needs it")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["cancellation_reason"], "Buyer no longer needs it")
        self.assertEqual(self.move(delivery["id"], "REQUESTED").status_code, 409)
        self.assertEqual(self.assign(delivery["id"]).status_code, 409)

    def test_future_event_time_rejected(self):
        delivery = self.create()
        self.assign(delivery["id"])
        later = (timezone.now() + timedelta(hours=2)).isoformat()
        self.assertEqual(self.move(delivery["id"], "COLLECTED", occurred_at=later).status_code, 400)

    def test_unassign_returns_to_requested(self):
        delivery = self.create()
        self.assign(delivery["id"])
        response = self.move(delivery["id"], "REQUESTED", note="Truck broke down")
        self.assertEqual(response.data["status"], "REQUESTED")
        self.assertIsNone(response.data["driver"])

    def test_reassign_driver_mid_route(self):
        delivery = self.create()
        self.assign(delivery["id"])
        self.move(delivery["id"], "COLLECTED")
        replacement = self.make_driver()
        response = self.assign(delivery["id"], driver=replacement)
        self.assertEqual(response.data["status"], "COLLECTED")
        self.assertIn("Driver changed", response.data["events"][-1]["message"])

    def test_unavailable_or_non_driver_cannot_be_assigned(self):
        delivery = self.create()
        busy = self.make_driver()
        busy.driver_profile.is_available = False
        busy.driver_profile.save()
        self.assertEqual(self.assign(delivery["id"], driver=busy).status_code, 400)
        self.assertEqual(self.assign(delivery["id"], driver=self.buyer).status_code, 400)

    def test_officer_records_collection_on_behalf_of_farmer(self):
        delivery = self.create()
        self.assign(delivery["id"])
        self.client.force_authenticate(self.make_officer())
        detail = self.client.get(f"{BASE}/deliveries/{delivery['id']}/").data
        self.assertNotIn("CANCELLED", detail["allowed_transitions"])  # not their request
        response = self.move(delivery["id"], "COLLECTED")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["events"][-1]["on_behalf_of_farmer"])

    def test_mobile_driver_updates_appear_on_timeline(self):
        """Status changes the driver makes in the app (/api/v1/deliveries/) land on the same timeline."""
        delivery = self.create()
        self.assign(delivery["id"])
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.post(f"/api/v1/deliveries/{delivery['id']}/status/", {"status": "COLLECTED"}, format="json").status_code, 200)
        event = DeliveryEvent.objects.filter(delivery_id=delivery["id"], to_status="COLLECTED").get()
        self.assertIsNotNone(Delivery.objects.get(pk=delivery["id"]).collected_at)
        self.assertEqual(event.from_status, "ASSIGNED")

    def test_cold_chain_requires_refrigeration_or_provider(self):
        delivery = self.create(cold_chain_required=True, min_temperature="2", max_temperature="8")
        self.assertEqual(self.assign(delivery["id"]).status_code, 400)
        self.assertEqual(self.assign(delivery["id"], driver=self.make_driver(refrigerated=True)).status_code, 200)


class DocumentTests(OperationsFixture):
    def upload(self, delivery_id, kind="POD", content=None, name="pod.png", **extra):
        data = {"kind": kind, "reference": extra.pop("reference", "POD-001"),
                "file": SimpleUploadedFile(name, content if content is not None else png_bytes()), **extra}
        return self.client.post(f"{BASE}/deliveries/{delivery_id}/documents/", data, format="multipart")

    def collected_delivery(self):
        delivery = self.create()
        self.client.post(f"{BASE}/deliveries/{delivery['id']}/assign/", {"driver": str(self.driver.id)}, format="json")
        self.client.post(f"{BASE}/deliveries/{delivery['id']}/transition/", {"to_status": "COLLECTED"}, format="json")
        return delivery

    def test_pod_upload_preview_and_download(self):
        delivery = self.collected_delivery()
        response = self.upload(delivery["id"], issued_by="Chipo's Kitchen")
        self.assertEqual(response.status_code, 201, response.data)
        doc = response.data
        self.assertEqual(doc["content_type"], "image/png")
        self.assertEqual(doc["uploaded_by_name"], self.admin.full_name)
        self.assertEqual(len(doc["sha256"]), 64)
        preview = self.client.get(doc["download_url"] + "?disposition=inline")
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview["Content-Disposition"].startswith("inline"))
        self.assertEqual(preview["Content-Type"], "image/png")
        preview.close()
        download = self.client.get(doc["download_url"])
        self.assertTrue(download["Content-Disposition"].startswith("attachment"))
        self.assertEqual(download["Cache-Control"], "private, no-store")
        download.close()

    def test_pdf_accepted_and_other_types_rejected(self):
        delivery = self.collected_delivery()
        self.assertEqual(self.upload(delivery["id"], content=b"%PDF-1.4\n...", name="pod.pdf").status_code, 201)
        response = self.upload(delivery["id"], content=b"<html>not a document</html>", name="pod.pdf", reference="POD-2")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.upload(delivery["id"], content=b"", reference="POD-3").status_code, 400)

    def test_duplicate_reference_rejected(self):
        delivery = self.collected_delivery()
        self.assertEqual(self.upload(delivery["id"]).status_code, 201)
        self.assertEqual(self.upload(delivery["id"]).status_code, 400)

    def test_pod_needs_collection_first(self):
        delivery = self.create()
        self.assertEqual(self.upload(delivery["id"]).status_code, 409)

    def test_prcn_copy_requires_acknowledgement_and_carries_notice(self):
        delivery = self.create()
        self.assertEqual(self.upload(delivery["id"], kind="PRCN", reference="PRCN-77").status_code, 400)
        response = self.upload(delivery["id"], kind="PRCN", reference="PRCN-77", acknowledge_copy_only="true")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIn("does not issue a PRCN", response.data["notice"])
        self.assertIn("approve any payment", response.data["notice"])
        self.assertEqual(Delivery.objects.get(pk=delivery["id"]).status, "REQUESTED")  # no side effects

    def test_documents_hidden_outside_officer_scope(self):
        far = self.create(farmer=str(self.make_farmer(district="Kasama").id))
        self.client.post(f"{BASE}/deliveries/{far['id']}/assign/", {"driver": str(self.driver.id)}, format="json")
        self.client.post(f"{BASE}/deliveries/{far['id']}/transition/", {"to_status": "COLLECTED"}, format="json")
        doc = self.upload(far["id"]).data
        self.client.force_authenticate(self.make_officer(district="Chongwe"))
        self.assertEqual(self.client.get(doc["download_url"]).status_code, 404)

    def test_app_uploaded_document_downloads_in_operations(self):
        delivery = self.collected_delivery()
        self.client.force_authenticate(self.driver)
        response = self.client.post(
            f"/api/v1/deliveries/{delivery['id']}/documents/",
            {"kind": "POD", "file": SimpleUploadedFile("p.png", png_bytes(), content_type="image/png")},
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.client.force_authenticate(self.admin)
        download = self.client.get(f"{BASE}/documents/{response.data['id']}/download/?disposition=inline")
        self.assertEqual(download["Content-Type"], "image/png")
        download.close()


class ColdChainTests(OperationsFixture):
    def setUp(self):
        super().setUp()
        self.fridge = self.make_driver(refrigerated=True)
        self.delivery = self.create(cold_chain_required=True)

    def test_missing_range_flagged_then_configured(self):
        codes = [a["code"] for a in self.client.get(f"{BASE}/deliveries/{self.delivery['id']}/").data["alerts"]]
        self.assertIn("cold_chain_not_configured", codes)
        provider = Transporter.objects.create(name="Lusaka Cold Stores", phone_number="+260211000000", offers_cold_chain=True)
        response = self.client.put(
            f"{BASE}/deliveries/{self.delivery['id']}/cold-chain/",
            {"min_temperature": "2", "max_temperature": "8", "cold_chain_provider": str(provider.id),
             "cold_chain_provider_role": "STORAGE", "reading_interval_minutes": 60},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["cold_chain_provider_name"], "Lusaka Cold Stores")
        self.assertNotIn("cold_chain_not_configured", [a["code"] for a in response.data["alerts"]])

    def test_readings_out_of_range_and_missing(self):
        self.client.put(f"{BASE}/deliveries/{self.delivery['id']}/cold-chain/",
                        {"min_temperature": "2", "max_temperature": "8", "reading_interval_minutes": 60}, format="json")
        self.client.post(f"{BASE}/deliveries/{self.delivery['id']}/assign/", {"driver": str(self.fridge.id)}, format="json")
        collected = timezone.now() - timedelta(hours=3)
        self.client.post(f"{BASE}/deliveries/{self.delivery['id']}/transition/",
                         {"to_status": "COLLECTED", "occurred_at": collected.isoformat()}, format="json")
        delivery = Delivery.objects.get(pk=self.delivery["id"])
        codes = [a["code"] for a in services.delivery_alerts(delivery)]
        self.assertIn("temperature_reading_missing", codes)

        response = self.client.post(
            f"{BASE}/deliveries/{self.delivery['id']}/readings/",
            {"temperature_c": "11.5", "read_at": timezone.now().isoformat(), "source": "DRIVER_REPORTED"}, format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data["in_range"])
        self.assertFalse(response.data["verified"])
        detail = self.client.get(f"{BASE}/deliveries/{self.delivery['id']}/").data
        codes = [a["code"] for a in detail["alerts"]]
        self.assertIn("temperature_out_of_range", codes)
        self.assertNotIn("temperature_reading_missing", codes)
        self.assertIn("not verified continuous monitoring", detail["notices"]["temperature"])

    def test_reading_requires_range(self):
        response = self.client.post(
            f"{BASE}/deliveries/{self.delivery['id']}/readings/",
            {"temperature_c": "4", "read_at": timezone.now().isoformat(), "source": "STAFF_OBSERVED"}, format="json",
        )
        self.assertEqual(response.status_code, 400)


class DirectoryAndDashboardTests(OperationsFixture):
    def test_directory_search_and_location_filters(self):
        Transporter.objects.create(name="Chongwe Haulage", phone_number="+260977000001", district="Chongwe", province="Lusaka")
        Transporter.objects.create(name="Northern Freight", phone_number="+260977000002", district="Kasama", province="Northern")
        names = [t["name"] for t in self.client.get(f"{BASE}/transporters/?province=Lusaka").data["results"]]
        self.assertEqual(names, ["Chongwe Haulage"])
        self.assertEqual(self.client.get(f"{BASE}/transporters/?search=freight").data["count"], 1)
        self.assertEqual(self.client.get(f"{BASE}/farmers/?district=Chongwe").data["count"], 1)
        self.assertEqual(self.client.get(f"{BASE}/farmers/?district=Kasama").data["count"], 0)
        self.assertEqual(self.client.get(f"{BASE}/buyers/?search=Chipo").data["count"], 1)
        self.assertEqual(self.client.get(f"{BASE}/drivers/?search=ABC").data["count"], 1)

    def test_driver_profile_update(self):
        transporter = Transporter.objects.create(name="Chongwe Haulage", phone_number="+260977000001")
        response = self.client.put(
            f"{BASE}/drivers/{self.driver.id}/profile/",
            {"transporter": str(transporter.id), "vehicle_registration": "BAZ 9", "has_refrigeration": True, "is_available": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["transporter_name"], "Chongwe Haulage")
        self.assertTrue(response.data["profile"]["has_refrigeration"])

    def test_dashboard_counts_and_attention(self):
        due = self.create(preferred_date=str(timezone.localdate()))
        self.create()
        done = self.create()
        self.client.post(f"{BASE}/deliveries/{done['id']}/assign/", {"driver": str(self.driver.id)}, format="json")
        data = self.client.get(f"{BASE}/dashboard/").data
        self.assertEqual(data["counts"]["requested"], 2)
        self.assertEqual(data["counts"]["assigned"], 1)
        self.assertEqual(data["counts"]["in_progress"], 1)
        self.assertEqual(data["collections_today"], 1)
        attention_ids = {item["id"] for item in data["attention"]}
        self.assertIn(due["id"], attention_ids)
        attention_list = self.client.get(f"{BASE}/deliveries/?attention=true").data
        self.assertIn(due["id"], {row["id"] for row in attention_list["results"]})

    def test_status_and_search_filters(self):
        a = self.create(produce="Onions")
        self.create(produce="Cabbage")
        rows = self.client.get(f"{BASE}/deliveries/?search=onion").data["results"]
        self.assertEqual([r["id"] for r in rows], [a["id"]])
        self.assertEqual(self.client.get(f"{BASE}/deliveries/?status=DELIVERED").data["count"], 0)

    @override_settings(AUDITLOG_DISABLE_ON_RAW_SAVE=False)
    def test_audit_history(self):
        delivery = self.create()
        self.client.patch(f"{BASE}/deliveries/{delivery['id']}/", {"cost_payer": "SHARED"}, format="json")
        entries = self.client.get(f"{BASE}/deliveries/{delivery['id']}/audit/").data
        self.assertTrue(any("cost_payer" in (e["changes"] or {}) for e in entries), entries)
