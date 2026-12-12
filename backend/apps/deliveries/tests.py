import io
import tempfile
from unittest.mock import patch
from PIL import Image
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient
from apps.authentication.models import User
from apps.farmers.models import Farmer
from .models import Delivery, DeliveryDocument

class DeliveryFlowTests(TestCase):
    def setUp(self):
        def user(number, role):
            return User.objects.create_user(email=f'{number}@example.com', password='Password123!', phone_number=f'+26097{number:07d}', full_name=role, role=role)
        self.owner = user(1, 'farmer')
        self.other = user(2, 'farmer')
        self.driver = user(3, 'driver')
        self.other_driver = user(4, 'driver')
        self.farmer = Farmer.objects.create(user=self.owner, first_name='Mary', last_name='Banda', gender='F', nrc_number='123456/11/1', phone_number=self.owner.phone_number, province='Lusaka', district_text='Chongwe', village='Village', is_verified=True)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)
        self.payload = {'produce': 'Tomatoes', 'quantity': '20', 'unit': 'kg', 'pickup': 'Farm', 'destination': 'Market', 'cold_chain_required': True, 'min_temperature': '2', 'max_temperature': '8'}

    def test_request_and_driver_access(self):
        response = self.client.post('/api/v1/deliveries/', self.payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        delivery = Delivery.objects.get(pk=response.data['id'])
        delivery.driver = self.driver
        delivery.status = Delivery.Status.ASSIGNED
        delivery.save()
        url = f'/api/v1/deliveries/{delivery.pk}/'
        self.client.force_authenticate(self.other_driver)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.post(url + 'status/', {'status': 'DELIVERED'}, format='json').status_code, 403)
        self.assertEqual(self.client.post(url + 'status/', {'status': 'COLLECTED'}, format='json').status_code, 200)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_upload_is_private_and_restricted(self):
        delivery = Delivery.objects.create(farmer=self.farmer, driver=self.driver, **self.payload)
        url = f'/api/v1/deliveries/{delivery.pk}/documents/'
        self.client.force_authenticate(self.driver)
        data = io.BytesIO()
        Image.new('RGB', (2, 2)).save(data, format='PNG')
        with tempfile.TemporaryDirectory() as directory:
            storage = FileSystemStorage(location=directory)
            with patch.object(DeliveryDocument._meta.get_field('file'), 'storage', storage):
                response = self.client.post(url, {'kind': 'PRCN', 'file': SimpleUploadedFile('note.png', data.getvalue(), content_type='image/png')})
                self.assertEqual(response.status_code, 201, response.data)
                download = url + str(response.data['id']) + '/'
                response = self.client.get(download)
                self.assertEqual(response.status_code, 200)
                response.close()
                self.client.force_authenticate(self.other)
                self.assertEqual(self.client.get(download).status_code, 404)

    def test_invalid_temperature_range_rejected(self):
        self.payload['min_temperature'], self.payload['max_temperature'] = '9', '2'
        self.assertEqual(self.client.post('/api/v1/deliveries/', self.payload, format='json').status_code, 400)

    def test_optional_map_pins(self):
        url = '/api/v1/deliveries/'
        self.payload.update(pickup_lat='-15.400000')
        self.assertEqual(self.client.post(url, self.payload, format='json').status_code, 400)
        self.payload.update(pickup_lng='181')
        self.assertEqual(self.client.post(url, self.payload, format='json').status_code, 400)
        self.payload.update(pickup_lng='28.300000', destination_lat='-15.420000', destination_lng='28.290000')
        self.assertEqual(self.client.post(url, self.payload, format='json').status_code, 201)
        row = self.client.get(url).data[0]
        self.assertEqual(row['pickup_lat'], '-15.400000')
        self.assertEqual(row['destination_lng'], '28.290000')
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).data, [])

    def test_location_only_for_assigned_moving_driver_and_owner(self):
        from datetime import timedelta
        from django.utils import timezone

        trip = Delivery.objects.create(farmer=self.farmer, driver=self.driver, **self.payload)
        url = f'/api/v1/deliveries/{trip.pk}/location/'
        now = timezone.now()
        fix = dict(lat=-15.401, lng=28.324, accuracy=12, captured_at=now.isoformat())
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.post(url, fix, format='json').status_code, 403)
        trip.status = Delivery.Status.IN_TRANSIT
        trip.save()
        for invalid in [dict(lat=91), dict(captured_at=(now - timedelta(minutes=5)).isoformat())]:
            self.assertEqual(self.client.post(url, {**fix, **invalid}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, fix, format='json').status_code, 204)
        self.client.force_authenticate(self.other_driver)
        self.assertEqual(self.client.post(url, fix, format='json').status_code, 404)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(url, fix, format='json').status_code, 403)
        self.assertEqual(self.client.get(url).data['fix']['lng'], fix['lng'])
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.post(url, {'stop': True}, format='json').status_code, 204)
        self.assertIsNone(self.client.get(url).data['fix'])
        self.assertEqual(self.client.post(url, fix, format='json').status_code, 204)
        trip.status = Delivery.Status.DELIVERED
        trip.save()
        self.assertIsNone(self.client.get(url).data['fix'])
