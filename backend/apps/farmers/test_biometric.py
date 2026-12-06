"""Tests for facial biometric crypto, service layer, serializers, and HTTP API."""

from __future__ import annotations

import importlib.util
import math
import unittest
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.farmers.biometric_serializers import (
    BiometricEnrollmentSerializer,
    BiometricVerificationSerializer,
)
from apps.farmers.biometric_service import (
    MATCH_THRESHOLD,
    cos_similarity,
    enroll_farmer,
    perform_handshake,
    verify_against_farmer,
)
from apps.farmers.models import Farmer
from apps.farmers.tests import FarmerFactoryMixin
from apps.farmers.services import FarmerService
from utils.crypto import (
    decrypt_embedding,
    embedding_from_storage,
    embedding_to_storage,
    encrypt_embedding,
)

User = get_user_model()

HAS_CRYPTOGRAPHY = importlib.util.find_spec("cryptography") is not None
requires_cryptography = unittest.skipUnless(
    HAS_CRYPTOGRAPHY,
    "cryptography package required (see requirements/base.txt)",
)


def unit_axis(dim: int, index: int = 0) -> list[float]:
    """Unit vector along dimension ``index`` (512-dim)."""
    v = [0.0] * dim
    v[index] = 1.0
    return v


def embedding_with_cosine_to_e0(target_cos: float) -> list[float]:
    """512-dim unit vector whose cosine similarity to e0 is ``target_cos``."""
    s = math.sqrt(max(0.0, 1.0 - target_cos * target_cos))
    v = [target_cos, s] + [0.0] * (512 - 2)
    return v


class TestCosineSimilarity(SimpleTestCase):
    """Pure math — no database."""

    def test_cos_similarity_identical_unit_vectors(self):
        u = unit_axis(512, 0)
        self.assertAlmostEqual(cos_similarity(u, u), 1.0, places=6)

    def test_cos_similarity_orthogonal(self):
        a = unit_axis(512, 0)
        b = unit_axis(512, 1)
        self.assertAlmostEqual(cos_similarity(a, b), 0.0, places=6)

    def test_cos_similarity_mismatched_length(self):
        self.assertEqual(cos_similarity([1.0, 0.0], [1.0]), 0.0)


class TestFacialCrypto(TestCase):
    @requires_cryptography
    def test_encrypt_decrypt_roundtrip(self):
        embedding = [0.01 * (i % 7 - 3) for i in range(512)]
        ciphertext = encrypt_embedding(embedding)
        self.assertNotEqual(ciphertext, "")
        restored = decrypt_embedding(ciphertext)
        self.assertEqual(len(restored), 512)
        for a, b in zip(embedding, restored):
            self.assertAlmostEqual(a, b, places=5)

    def test_encrypt_rejects_non_512_dimension(self):
        with self.assertRaises(ValueError):
            encrypt_embedding([0.1] * 100)

    @requires_cryptography
    def test_embedding_storage_roundtrip(self):
        embedding = [math.sin(i) * 0.01 for i in range(512)]
        stored = embedding_to_storage(embedding)
        self.assertEqual(stored.get("v"), 1)
        self.assertEqual(stored.get("dims"), 512)
        self.assertIn("payload", stored)
        out = embedding_from_storage(stored)
        self.assertIsNotNone(out)
        assert out is not None
        self.assertEqual(len(out), 512)
        for a, b in zip(embedding, out):
            self.assertAlmostEqual(a, b, places=5)

    def test_embedding_from_storage_bad_payload_returns_none(self):
        self.assertIsNone(embedding_from_storage({"payload": "not-valid-hex"}))
        self.assertIsNone(embedding_from_storage({}))
        self.assertIsNone(embedding_from_storage("not-a-dict"))


class TestBiometricService(TestCase, FarmerFactoryMixin):
    def setUp(self):
        self.location_scope = self.create_location_scope()
        self.officer = self.create_user(
            "bio-officer@ulimiconnect.local",
            "camp_extension_officer",
            "+260971000201",
        )
        self.farmer = FarmerService.register_farmer(
            self.farmer_payload(nrc="111222/33/1"),
            registered_by=self.officer,
        )

    def test_verify_not_found(self):
        emb = unit_axis(512, 0)
        result = verify_against_farmer("999999/99/9", emb)
        self.assertEqual(result["biometric_status"], "NOT_FOUND")
        self.assertFalse(result["match"])

    def test_verify_none_enrolled(self):
        emb = unit_axis(512, 0)
        result = verify_against_farmer(self.farmer.nrc_number, emb)
        self.assertEqual(result["biometric_status"], Farmer.BiometricStatus.NONE)
        self.assertFalse(result["match"])
        self.assertEqual(result["farmer_id"], str(self.farmer.id))

    def test_verify_corrupt_template(self):
        self.farmer.face_template = {
            "v": 1,
            "algo": "mobilefacenet",
            "dims": 512,
            "payload": "abcd",
        }
        self.farmer.biometric_status = Farmer.BiometricStatus.SELF_ENROLLED
        self.farmer.save(update_fields=["face_template", "biometric_status"])

        result = verify_against_farmer(self.farmer.nrc_number, unit_axis(512, 0))
        self.assertEqual(result["biometric_status"], "CORRUPT_TEMPLATE")
        self.assertFalse(result["match"])

    @requires_cryptography
    def test_enroll_and_verify_match_updates_timestamp(self):
        template = embedding_with_cosine_to_e0(0.92)
        enroll_farmer(self.farmer, template)
        self.farmer.refresh_from_db()
        self.assertEqual(self.farmer.biometric_status, Farmer.BiometricStatus.SELF_ENROLLED)
        self.assertTrue(self.farmer.face_template)
        self.assertIsNotNone(self.farmer.biometric_enrolled_at)

        probe = embedding_with_cosine_to_e0(0.92)
        before = self.farmer.biometric_last_verified_at
        result = verify_against_farmer(self.farmer.nrc_number, probe)
        self.assertTrue(result["match"])
        self.assertGreaterEqual(result["score"], MATCH_THRESHOLD)
        self.farmer.refresh_from_db()
        self.assertIsNotNone(self.farmer.biometric_last_verified_at)
        if before is not None:
            self.assertGreaterEqual(
                self.farmer.biometric_last_verified_at,
                before,
            )

    @requires_cryptography
    def test_verify_below_threshold_no_match_no_touch_timestamp(self):
        stored_emb = unit_axis(512, 0)
        enroll_farmer(self.farmer, stored_emb)
        self.farmer.refresh_from_db()

        # Same plane as e0 but cosine to e0 is 0.7 (< default threshold 0.85)
        probe = embedding_with_cosine_to_e0(0.7)

        result = verify_against_farmer(self.farmer.nrc_number, probe)
        self.assertFalse(result["match"])
        self.assertLess(result["score"], MATCH_THRESHOLD)
        self.assertAlmostEqual(result["score"], 0.7, places=5)
        self.farmer.refresh_from_db()
        self.assertIsNone(self.farmer.biometric_last_verified_at)

    @requires_cryptography
    def test_perform_handshake_verified(self):
        enroll_farmer(self.farmer, unit_axis(512, 0))
        self.farmer.refresh_from_db()
        admin = self.create_user(
            "bio-admin@ulimiconnect.local",
            "system_admin",
            "+260971000200",
        )
        perform_handshake(self.farmer, admin)
        self.farmer.refresh_from_db()
        self.assertEqual(self.farmer.biometric_status, Farmer.BiometricStatus.VERIFIED)
        self.assertEqual(self.farmer.biometric_verified_by_id, admin.id)

    def test_perform_handshake_wrong_status_raises(self):
        with self.assertRaises(ValueError):
            perform_handshake(self.farmer, self.officer)


class TestBiometricSerializers(TestCase):
    def _valid_embedding(self) -> list[float]:
        return [0.01 * (i % 5 - 2) for i in range(512)]

    def test_enrollment_accepts_512_in_range(self):
        ser = BiometricEnrollmentSerializer(data={"embedding": self._valid_embedding()})
        self.assertTrue(ser.is_valid(), ser.errors)

    def test_enrollment_rejects_wrong_length(self):
        ser = BiometricEnrollmentSerializer(data={"embedding": [0.1] * 100})
        self.assertFalse(ser.is_valid())

    def test_enrollment_rejects_out_of_range_component(self):
        emb = self._valid_embedding()
        emb[0] = 1.01
        ser = BiometricEnrollmentSerializer(data={"embedding": emb})
        self.assertFalse(ser.is_valid())

    def test_verification_requires_nrc_and_embedding(self):
        ser = BiometricVerificationSerializer(
            data={"nrc_number": "111222/33/1", "embedding": self._valid_embedding()}
        )
        self.assertTrue(ser.is_valid(), ser.errors)


@override_settings(BIOMETRIC_MATCH_THRESHOLD=0.85)
class TestBiometricAPI(TestCase, FarmerFactoryMixin):
    def setUp(self):
        self.client = APIClient()
        self.location_scope = self.create_location_scope()
        self.ceo = self.create_user(
            "bio-ceo@ulimiconnect.local",
            "camp_extension_officer",
            "+260971000301",
        )
        self.admin = self.create_user(
            "bio-sys@ulimiconnect.local",
            "system_admin",
            "+260971000302",
        )
        self.farmer_rec = FarmerService.register_farmer(
            self.farmer_payload(nrc="888777/66/1"),
            registered_by=self.ceo,
        )

    def test_biometric_verify_requires_auth(self):
        response = self.client.post(
            "/api/v1/biometric/verify/",
            {"nrc_number": "888777/66/1", "embedding": [0.01] * 512},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_biometric_verify_returns_200_with_body(self):
        embed = [0.01 * (i % 5 - 2) for i in range(512)]
        self.client.force_authenticate(self.ceo)
        response = self.client.post(
            "/api/v1/biometric/verify/",
            {"nrc_number": self.farmer_rec.nrc_number, "embedding": embed},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("match", response.data)
        self.assertIn("score", response.data)
        self.assertEqual(response.data["biometric_status"], Farmer.BiometricStatus.NONE)

    @requires_cryptography
    def test_biometric_enroll_allowed_for_system_admin(self):
        self.client.force_authenticate(self.admin)
        embed = embedding_with_cosine_to_e0(0.9)
        response = self.client.post(
            f"/api/v1/farmers/{self.farmer_rec.id}/biometric-enroll/",
            {"embedding": embed},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            response.data["biometric_status"],
            Farmer.BiometricStatus.SELF_ENROLLED,
        )
        self.farmer_rec.refresh_from_db()
        self.assertEqual(
            self.farmer_rec.biometric_status,
            Farmer.BiometricStatus.SELF_ENROLLED,
        )

    def test_biometric_enroll_forbidden_for_ceo(self):
        """Enrollment action falls through to default ViewSet permission (system admin only)."""
        self.client.force_authenticate(self.ceo)
        embed = embedding_with_cosine_to_e0(0.9)
        response = self.client.post(
            f"/api/v1/farmers/{self.farmer_rec.id}/biometric-enroll/",
            {"embedding": embed},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    @requires_cryptography
    def test_biometric_handshake_after_enroll(self):
        enroll_farmer(self.farmer_rec, embedding_with_cosine_to_e0(0.88))
        self.farmer_rec.refresh_from_db()
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            f"/api/v1/farmers/{self.farmer_rec.id}/biometric-handshake/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["biometric_status"],
            Farmer.BiometricStatus.VERIFIED,
        )

    @requires_cryptography
    def test_biometric_match_after_enroll_via_api_verify(self):
        template = embedding_with_cosine_to_e0(0.91)
        self.client.force_authenticate(self.admin)
        r_enroll = self.client.post(
            f"/api/v1/farmers/{self.farmer_rec.id}/biometric-enroll/",
            {"embedding": template},
            format="json",
        )
        self.assertEqual(r_enroll.status_code, 201)

        self.client.force_authenticate(self.ceo)
        r_verify = self.client.post(
            "/api/v1/biometric/verify/",
            {"nrc_number": self.farmer_rec.nrc_number, "embedding": template},
            format="json",
        )
        self.assertEqual(r_verify.status_code, 200)
        self.assertTrue(r_verify.data["match"])
        self.assertGreaterEqual(r_verify.data["score"], 0.85)
