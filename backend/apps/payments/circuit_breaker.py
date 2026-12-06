"""Redis-backed circuit breaker for payment providers."""
import time
from enum import StrEnum

from django.core.cache import cache


class CircuitState(StrEnum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class ExternalServiceUnavailable(Exception):
    pass


class CircuitBreaker:
    def __init__(self, name: str, failure_threshold: int = 3, recovery_timeout: int = 30):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout

    def _key(self, suffix: str) -> str:
        return f"payments:circuit:{self.name}:{suffix}"

    @property
    def state(self) -> CircuitState:
        raw_state = cache.get(self._key("state"), CircuitState.CLOSED)
        state = CircuitState(raw_state)
        if state == CircuitState.OPEN:
            opened_at = cache.get(self._key("opened_at"), 0)
            if opened_at and (time.time() - opened_at) >= self.recovery_timeout:
                cache.set(self._key("state"), CircuitState.HALF_OPEN)
                return CircuitState.HALF_OPEN
        return state

    def allow_request(self) -> bool:
        if self.state == CircuitState.OPEN:
            raise ExternalServiceUnavailable(f"{self.name} circuit is OPEN")
        return True

    def on_success(self) -> None:
        cache.set(self._key("state"), CircuitState.CLOSED)
        cache.set(self._key("failures"), 0)

    def on_failure(self) -> None:
        current_failures = int(cache.get(self._key("failures"), 0)) + 1
        cache.set(self._key("failures"), current_failures)
        if self.state == CircuitState.HALF_OPEN or current_failures >= self.failure_threshold:
            cache.set(self._key("state"), CircuitState.OPEN)
            cache.set(self._key("opened_at"), time.time())

    def call(self, func, *args, **kwargs):
        self.allow_request()
        try:
            result = func(*args, **kwargs)
            self.on_success()
            return result
        except Exception:
            self.on_failure()
            raise

    def reset(self):
        cache.delete_many(
            [
                self._key("state"),
                self._key("failures"),
                self._key("opened_at"),
            ]
        )
