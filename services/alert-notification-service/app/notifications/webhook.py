"""Outbound webhook delivery for alert notifications.

Circuit-breaker: after 3 consecutive failures the circuit opens for 60 s.
Retries: up to 3 total attempts with exponential backoff + jitter on HTTP
errors and transport failures. 429/503 responses are retried; 400/401/403/404
are not (they indicate a misconfigured webhook URL and retrying wastes resources).
"""
import logging

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
    wait_random,
)

from app.config import settings
from fp_auth.circuit_breaker import CircuitBreaker, CircuitOpenError

log = logging.getLogger(__name__)

_webhook_cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60, name="webhook")

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _should_retry(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _RETRYABLE_STATUS_CODES
    return isinstance(exc, (httpx.TransportError, httpx.TimeoutException))


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=30) + wait_random(0, 2),
    retry=retry_if_exception(_should_retry),
    reraise=True,
)
async def _post_with_retry(url: str, payload: dict) -> None:
    async with httpx.AsyncClient(timeout=settings.webhook_timeout_seconds) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()


async def deliver_webhook(url: str, payload: dict) -> tuple[bool, str | None]:
    """POST payload to url. Returns (success, error_message).

    Applies circuit breaker + bounded retries. Never raises.
    """
    try:
        async with _webhook_cb:
            await _post_with_retry(url, payload)
            return True, None
    except CircuitOpenError:
        msg = "Circuit open: webhook delivery suspended — too many recent failures"
        log.warning("Webhook %s skipped: %s", url, msg)
        return False, msg
    except httpx.HTTPStatusError as exc:
        msg = f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
        log.warning("Webhook %s returned error after retries: %s", url, msg)
        return False, msg
    except Exception as exc:
        msg = str(exc)[:300]
        log.warning("Webhook %s delivery failed after retries: %s", url, msg)
        return False, msg
