"""Simple async circuit breaker for FactoryPulse inter-service calls.

States:
  closed    — normal operation; failures are counted
  open      — calls are rejected immediately; entered when failure_threshold is reached
  half-open — one probe attempt is allowed after recovery_timeout seconds

Usage::

    _cb = CircuitBreaker(failure_threshold=5, recovery_timeout=30, name="S1_gRPC")

    async def call_remote():
        try:
            async with _cb:
                result = await some_remote_call()
        except CircuitOpenError:
            return None   # degrade gracefully
        except SomeNetworkError:
            return None   # _cb already counted the failure
        return result
"""

import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

log = logging.getLogger(__name__)

try:
    from prometheus_client import Gauge as _Gauge

    _cb_gauge: _Gauge | None = _Gauge(
        "factoryPulse_circuit_breaker_state",
        "Circuit breaker state: 0=closed 1=half-open 2=open",
        ["name"],
    )
except ImportError:
    _cb_gauge = None

_STATE_VALUES = {"closed": 0, "half-open": 1, "open": 2}


class CircuitOpenError(RuntimeError):
    """Raised when a call is attempted while the circuit is open."""


class CircuitBreaker:
    """Async context-manager circuit breaker.

    Not thread-safe across OS threads; designed for use within a single
    asyncio event loop (which is the standard FastAPI deployment model).
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 30.0,
        name: str = "",
    ) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.name = name
        self._failures = 0
        self._opened_at: float | None = None
        self._state = "closed"
        self._update_gauge()

    # ── Public API ─────────────────────────────────────────────────────────────

    @property
    def state(self) -> str:
        self._maybe_transition_to_half_open()
        return self._state

    async def __aenter__(self) -> "CircuitBreaker":
        self._maybe_transition_to_half_open()
        if self._state == "open":
            ttl = self.recovery_timeout - (time.monotonic() - (self._opened_at or 0))
            raise CircuitOpenError(
                f"Circuit '{self.name}' is open; retrying in {ttl:.0f}s"
            )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> bool:
        if exc_type is None:
            self._on_success()
        elif exc_type is not CircuitOpenError:
            self._on_failure()
        return False  # never suppress exceptions

    # ── Internal ───────────────────────────────────────────────────────────────

    def _maybe_transition_to_half_open(self) -> None:
        if (
            self._state == "open"
            and self._opened_at is not None
            and time.monotonic() - self._opened_at >= self.recovery_timeout
        ):
            self._state = "half-open"
            log.info("Circuit '%s' → half-open (probing)", self.name)
            self._update_gauge()

    def _on_success(self) -> None:
        if self._state != "closed":
            log.info("Circuit '%s' → closed (recovered)", self.name)
        self._failures = 0
        self._opened_at = None
        self._state = "closed"
        self._update_gauge()

    def _on_failure(self) -> None:
        self._failures += 1
        if self._state == "half-open" or self._failures >= self.failure_threshold:
            self._state = "open"
            self._opened_at = time.monotonic()
            log.warning(
                "Circuit '%s' → open (failures=%d)", self.name, self._failures
            )
            self._update_gauge()

    def _update_gauge(self) -> None:
        if _cb_gauge is not None:
            try:
                _cb_gauge.labels(name=self.name or "unnamed").set(
                    _STATE_VALUES.get(self._state, 0)
                )
            except Exception:
                pass
