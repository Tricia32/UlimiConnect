from django.contrib.auth.hashers import make_password
from django.test import TestCase

from apps.farmers.models import Farmer
from apps.ussd.services import USSDService


class PhoneSignInTests(TestCase):
    def test_registered_phone_replaces_nrc_before_pin(self):
        farmer = Farmer.objects.create(
            first_name="Test", last_name="Farmer", gender=Farmer.Gender.MALE,
            phone_number="+260971234567", nrc_number="123456/12/1",
            province="Lusaka", district="Lusaka", pin_hash=make_password("1234"),
            is_default_pin=False,
        )
        session = "phone-sign-in"
        def step(text):
            return USSDService.handle(session, farmer.phone_number, text)

        self.assertIn("registered phone number", step("1"))
        self.assertIn("Invalid phone number", step("1*123456/12/1"))
        self.assertIn("enter your PIN", step("1*0971234567"))
        self.assertTrue(step("1*0971234567*1234").startswith("CON"))
