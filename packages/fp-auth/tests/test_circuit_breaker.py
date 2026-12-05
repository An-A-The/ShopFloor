"""Unit tests for fp_auth.circuit_breaker."""
import pytest

from fp_auth.circuit_breaker import CircuitBreaker, CircuitOpenError


class _Fail(Exception):
    pass


async def _ok():
    async with CircuitBreaker(failure_threshold=3, recovery_timeout=60, name="test"):
        pass


async def _fail(cb: CircuitBreaker):
    async with cb:
        raise _Fail("boom")


async def test_allows_requests_when_closed():
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60, name="t")
    assert cb.state == "closed"
    async with cb:
        pass  # no exception → still closed
    assert cb.state == "closed"


async def test_opens_after_failure_threshold():
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60, name="t")
    for _ in range(3):
        with pytest.raises(_Fail):
            await _fail(cb)
    assert cb.state == "open"


async def test_raises_circuit_open_error_when_open():
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=60, name="t")
    with pytest.raises(_Fail):
        await _fail(cb)
    assert cb.state == "open"
    with pytest.raises(CircuitOpenError):
        async with cb:
            pass


async def test_half_open_allows_probe_after_recovery(monkeypatch):
    import time
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=10, name="t")
    with pytest.raises(_Fail):
        await _fail(cb)
    assert cb.state == "open"
    # Advance virtual time past the recovery window
    monkeypatch.setattr(time, "monotonic", lambda: cb._opened_at + 11)
    assert cb.state == "half-open"


async def test_closes_on_successful_probe(monkeypatch):
    import time
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=10, name="t")
    with pytest.raises(_Fail):
        await _fail(cb)
    opened_at = cb._opened_at
    monkeypatch.setattr(time, "monotonic", lambda: opened_at + 11)
    # Probe succeeds
    async with cb:
        pass
    assert cb.state == "closed"


async def test_half_open_reopens_on_failed_probe(monkeypatch):
    import time
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=10, name="t")
    with pytest.raises(_Fail):
        await _fail(cb)
    opened_at = cb._opened_at
    monkeypatch.setattr(time, "monotonic", lambda: opened_at + 11)
    assert cb.state == "half-open"
    with pytest.raises(_Fail):
        await _fail(cb)
    assert cb.state == "open"
