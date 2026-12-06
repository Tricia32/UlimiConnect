"""Redis-backed USSD session state (Africa's Talking `sessionId`)."""

from __future__ import annotations

import json
from typing import Any

from django.core.cache import cache

SESSION_KEY_PREFIX = "ussd:session:"
SESSION_TTL = 300
PIN_ATTEMPTS_KEY_PREFIX = "ussd:pin_attempts:"
PIN_ATTEMPTS_TTL = 900


def _session_key(session_id: str) -> str:
    return f"{SESSION_KEY_PREFIX}{session_id}"


def _pin_key(farmer_id: str) -> str:
    return f"{PIN_ATTEMPTS_KEY_PREFIX}{farmer_id}"


def default_session() -> dict[str, Any]:
    return {
        "farmer_id": None,
        "farmer_nrc": None,
        "language": None,
        "is_authenticated": False,
        "pin_attempts": 0,
        "locked": False,
        "awaiting_new_pin": False,
        "new_pin_buffer": None,
    }


def parse_steps(text: str) -> list[str]:
    if not (text and str(text).strip()):
        return []
    return [p for p in str(text).split("*") if p != ""]


def load_state(session_id: str) -> dict[str, Any]:
    key = _session_key(session_id)
    raw = cache.get(key)
    if raw is None:
        state = default_session()
    elif isinstance(raw, str):
        try:
            state = {**default_session(), **json.loads(raw)}
        except json.JSONDecodeError:
            state = default_session()
    else:
        state = {**default_session(), **raw}
    return state


def save_state(session_id: str, state: dict[str, Any]) -> None:
    key = _session_key(session_id)
    state = {**default_session(), **state}
    cache.set(key, state, timeout=SESSION_TTL)


def delete_state(session_id: str) -> None:
    cache.delete(_session_key(session_id))


def get_server_pin_attempts(farmer_id: str) -> int:
    v = cache.get(_pin_key(str(farmer_id)))
    return int(v) if v is not None else 0


def set_server_pin_attempts(farmer_id: str, n: int) -> None:
    key = _pin_key(str(farmer_id))
    if n <= 0:
        cache.delete(key)
    else:
        cache.set(key, n, timeout=PIN_ATTEMPTS_TTL)


def incr_server_pin_attempts(farmer_id: str) -> int:
    key = _pin_key(str(farmer_id))
    cur = cache.get(key, 0)
    try:
        n = int(cur) + 1
    except (TypeError, ValueError):
        n = 1
    cache.set(key, n, timeout=PIN_ATTEMPTS_TTL)
    return n


def reset_server_pin_attempts(farmer_id: str) -> None:
    cache.delete(_pin_key(str(farmer_id)))
