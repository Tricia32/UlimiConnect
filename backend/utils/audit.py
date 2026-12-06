from __future__ import annotations

import json
import logging
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

logger = logging.getLogger("apps.audit")


def _json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    return repr(value)


def log_audit_event(event: str, **payload) -> None:
    logger.info(json.dumps({"event": event, **payload}, default=_json_default, sort_keys=True))