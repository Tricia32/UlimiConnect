import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

# Import base settings first.
from .base import *  # noqa: F401, F403

# Re-import config to ensure it's available after from .base import *
from decouple import config

DEBUG = True

_configured_ngrok = config("NGROK_URL", default="").strip()
_configured_ngrok_host = (
    _configured_ngrok.replace("https://", "").replace("http://", "").strip("/")
    if _configured_ngrok
    else ""
)

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    # Android emulator's alias for the development computer.
    "10.0.2.2",
    _configured_ngrok,
    _configured_ngrok_host,
    ".ngrok-free.dev",
    ".ngrok-free.app",
    ".ngrok.app",
    ".ngrok.dev",
]
ALLOWED_HOSTS = [host for host in ALLOWED_HOSTS if host]

REDIS_URL = os.getenv("REDIS_URL", "").strip()

# ── GIS Configuration — Windows ──────────────────────────────────
# Loading GDAL/GEOS library paths from .env for Windows systems.
if os.name == "nt":
    _gdal_path = config("GDAL_LIBRARY_PATH", default="")
    _geos_path = config("GEOS_LIBRARY_PATH", default="")
    _proj_lib = config("PROJ_LIB", default="")

    if _gdal_path:
        GDAL_LIBRARY_PATH = _gdal_path
        # Adding GDAL bin directory to PATH ensures that dependent DLLs can be found
        _gdal_bin = os.path.dirname(_gdal_path)
        if _gdal_bin not in os.environ["PATH"]:
            os.environ["PATH"] = _gdal_bin + os.pathsep + os.environ["PATH"]

    if _geos_path:
        GEOS_LIBRARY_PATH = _geos_path

    if _proj_lib:
        os.environ["PROJ_LIB"] = _proj_lib

# ── Skip GIS Mocking ──────────────────────────────────────────────
# If SKIP_GIS=1 is set in .env (or pytest is running without USE_POSTGIS_DEV=1
# explicitly passed in the process environment), mock GIS components on SQLite so
# unit tests stay fast, offline, and never mutate a remote database.
_IS_PYTEST = "pytest" in sys.modules or any("pytest" in arg for arg in sys.argv)
_EXPLICIT_POSTGIS_TEST = os.getenv("USE_POSTGIS_DEV", "").lower() in {"1", "true", "yes"}
SKIP_GIS = (
    True
    if (_IS_PYTEST and not _EXPLICIT_POSTGIS_TEST)
    else config("SKIP_GIS", default="0").lower() in {"1", "true", "yes"}
)

if SKIP_GIS:
    # 1. Remove from INSTALLED_APPS
    if "django.contrib.gis" in INSTALLED_APPS:
        INSTALLED_APPS.remove("django.contrib.gis")

    # 2. MOCK django.contrib.gis for local dev without GIS libraries
    from django.db import models as django_db_models

    class MockPointField(django_db_models.JSONField):
        """Standard JSONField that swallows GIS-specific arguments."""

        def __init__(self, *args, **kwargs):
            kwargs.pop("srid", None)
            kwargs.pop("spatial_index", None)
            kwargs.pop("dim", None)
            kwargs.pop("geography", None)
            super().__init__(*args, **kwargs)

    class MockPoint(dict):
        """Minimal Point replacement that stores coordinates as JSON-serializable dict."""

        def __init__(self, x, y=None, srid=None):
            if y is None:
                x, y = x
            super().__init__(type="Point", coordinates=[x, y])
            self._x = x
            self._y = y
            self.srid = srid

        @property
        def x(self):
            return self._x

        @property
        def y(self):
            return self._y

        def __eq__(self, other):
            if isinstance(other, MockPoint):
                return self._x == other._x and self._y == other._y
            return False

        def __repr__(self):
            return f"MockPoint({self._x}, {self._y})"

        def tuple(self):
            return (self._x, self._y)

    class MockGEOSGeometry:
        """Minimal GEOSGeometry replacement for GIS mocking."""

        def __init__(self, geo_json=None):
            self.geo_json = geo_json

    # Build the mock structure
    mock_gis_db_models = MagicMock()
    for attr in dir(django_db_models):
        if not attr.startswith("__"):
            try:
                setattr(mock_gis_db_models, attr, getattr(django_db_models, attr))
            except AttributeError:
                pass

    # Overwrite GIS fields
    mock_gis_db_models.PointField = MockPointField
    mock_gis_db_models.MultiPolygonField = MockPointField
    mock_gis_db_models.PolygonField = MockPointField
    mock_gis_db_models.LineStringField = MockPointField

    mock_gis = MagicMock()
    mock_gis.db.models = mock_gis_db_models
    mock_gis.db.models.fields = mock_gis_db_models
    mock_gis.geos.GEOSGeometry = MockGEOSGeometry
    mock_gis.geos.Point = MockPoint
    mock_gis.measure = MagicMock()

    # Register mocks into sys.modules before any app imports them
    sys.modules["django.contrib.gis"] = mock_gis
    sys.modules["django.contrib.gis.db"] = mock_gis.db
    sys.modules["django.contrib.gis.db.models"] = mock_gis.db.models
    sys.modules["django.contrib.gis.db.models.fields"] = mock_gis.db.models
    sys.modules["django.contrib.gis.geos"] = mock_gis.geos
    sys.modules["django.contrib.gis.measure"] = mock_gis.measure

    # Also bind to django.contrib to satisfy absolute imports
    import django.contrib

    django.contrib.gis = mock_gis


# ── Database ────────────────────────────────────────────────────────
# GeoDjango fields require a spatial DB backend. Using plain ``sqlite3`` with
# ``django.contrib.gis`` models causes: DatabaseOperations has no attribute ``geo_db_type``.
# Options: SpatiaLite (default file DB), PostGIS (USE_POSTGIS_DEV=1, uses base config), or SKIP_GIS=1 (mock).
USE_POSTGIS_DEV = config("USE_POSTGIS_DEV", default="0").lower() in {
    "1",
    "true",
    "yes",
}

if SKIP_GIS:
    # Standard sqlite3 — GIS fields are mocked (JSON), no SpatiaLite/PostGIS needed
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
elif USE_POSTGIS_DEV:
    # Use base.py PostGIS (DB_HOST, etc.)
    pass
else:
    # Default local dev: SpatiaLite on db.sqlite3 (install libsqlite3-mod-spatialite on Debian/Ubuntu)
    DATABASES = {
        "default": {
            "ENGINE": "django.contrib.gis.db.backends.spatialite",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# ── CORS — allow all in dev ─────────────────────────────────────────
CORS_ALLOW_ALL_ORIGINS = True

# ── Email — console backend ────────────────────────────────────────
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# ── Celery — run tasks eagerly in dev ──────────────────────────────
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
ALLOW_ANY_OTP_IN_DEBUG = config("ALLOW_ANY_OTP_IN_DEBUG", default="1", cast=bool)

if not REDIS_URL:
    CELERY_BROKER_URL = "memory://"
    CELERY_RESULT_BACKEND = "cache+memory://"
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "ulimiconnect-dev",
        }
    }
