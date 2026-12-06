# Ulimi Connect config package
# Import celery app so that shared_task uses this app.
from .celery import app as celery_app

__all__ = ("celery_app",)
