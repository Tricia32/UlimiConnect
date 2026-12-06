"""
Celery application for Ulimi Connect.

Loaded automatically when Django starts via config/__init__.py.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("ulimiconnect")

# Read config from Django settings, namespace means all celery-related
# settings must be prefixed with ``CELERY_``.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Automatically discover tasks.py in every installed app.
app.autodiscover_tasks()
