from __future__ import annotations

from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient


class TestRequestObservabilityMiddleware(TestCase):
    def setUp(self):
        self.client = APIClient()

    @patch("utils.observability.logger.info")
    def test_request_observability_adds_latency_header_and_logs_metric(self, mock_logger):
        response = self.client.get("/api/v1/farmers/")

        self.assertEqual(response.status_code, 401)
        self.assertIn("X-Request-ID", response)
        self.assertIn("X-Response-Time-ms", response)
        self.assertGreaterEqual(float(response["X-Response-Time-ms"]), 0.0)
        mock_logger.assert_called()