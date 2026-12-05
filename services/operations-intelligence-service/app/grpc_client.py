"""gRPC client for S3 → S1 machine config queries.

Provides async helpers that gracefully degrade to returning None when
the gRPC call fails so callers can fall back to caller-supplied values.

Circuit-breaker: after 5 consecutive gRPC failures the circuit opens and
calls return None/empty immediately for 30 s, then probe once (half-open).
Retries: up to 2 total attempts on UNAVAILABLE errors with exponential backoff.
"""
import logging

import grpc
import grpc.aio
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.config import settings
from app.proto import machine_service_pb2, machine_service_pb2_grpc
from fp_auth.circuit_breaker import CircuitBreaker, CircuitOpenError

log = logging.getLogger(__name__)

_grpc_cb = CircuitBreaker(failure_threshold=5, recovery_timeout=30, name="S1_gRPC")


def _is_unavailable(exc: BaseException) -> bool:
    return isinstance(exc, grpc.aio.AioRpcError) and exc.code() == grpc.StatusCode.UNAVAILABLE


@retry(
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=5),
    retry=retry_if_exception(_is_unavailable),
    reraise=True,
)
async def _do_get_machine_config(machine_id: str):
    async with grpc.aio.insecure_channel(settings.production_service_grpc_url) as channel:
        stub = machine_service_pb2_grpc.MachineQueryServiceStub(channel)
        return await stub.GetMachineConfig(
            machine_service_pb2.MachineConfigRequest(machine_id=machine_id),
            timeout=5.0,
        )


@retry(
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=5),
    retry=retry_if_exception(_is_unavailable),
    reraise=True,
)
async def _do_list_machine_configs(line_id: str):
    async with grpc.aio.insecure_channel(settings.production_service_grpc_url) as channel:
        stub = machine_service_pb2_grpc.MachineQueryServiceStub(channel)
        return await stub.ListMachineConfigs(
            machine_service_pb2.ListMachineConfigsRequest(line_id=line_id),
            timeout=5.0,
        )


async def get_machine_ideal_cycle_time(machine_id: str) -> float | None:
    """Return ideal_cycle_time_seconds for a machine, or None on error/circuit-open."""
    try:
        async with _grpc_cb:
            response = await _do_get_machine_config(machine_id)
            ict = response.ideal_cycle_time_seconds
            return float(ict) if ict and ict > 0 else None
    except CircuitOpenError:
        log.warning("S1 gRPC circuit open — returning None for machine %s", machine_id)
        return None
    except grpc.aio.AioRpcError as exc:
        log.warning("gRPC GetMachineConfig failed for %s: %s", machine_id, exc.details())
        return None
    except Exception as exc:
        log.warning("gRPC error for machine %s: %s", machine_id, exc)
        return None


async def list_machine_ideal_cycle_times(line_id: str) -> dict[str, float | None]:
    """Return {machine_id: ideal_cycle_time_seconds | None} for a line.

    Returns an empty dict on any gRPC error or when the circuit is open.
    """
    try:
        async with _grpc_cb:
            response = await _do_list_machine_configs(line_id)
            return {
                m.machine_id: float(m.ideal_cycle_time_seconds) if m.ideal_cycle_time_seconds > 0 else None
                for m in response.machines
            }
    except CircuitOpenError:
        log.warning("S1 gRPC circuit open — returning empty map for line %s", line_id)
        return {}
    except grpc.aio.AioRpcError as exc:
        log.warning("gRPC ListMachineConfigs failed for line %s: %s", line_id, exc.details())
        return {}
    except Exception as exc:
        log.warning("gRPC error for line %s: %s", line_id, exc)
        return {}
