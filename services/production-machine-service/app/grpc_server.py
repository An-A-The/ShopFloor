"""gRPC MachineQueryService — S1 server implementation.

Exposes three RPCs:
  GetMachineConfig      — unary, used by S3 to auto-fetch ideal_cycle_time_seconds
  ListMachineConfigs    — unary batch, used by S3 fleet OEE endpoint
  StreamMachineStatus   — server-streaming, pushes live state-change events to any subscriber
"""
import asyncio
import logging
import uuid

import grpc
import grpc.aio
from sqlalchemy import select

from app.broadcast_hub import BroadcastHub, MachineStateUpdate
from app.database import async_session_factory
from app.models.production import Machine, ProductionLine
from app.proto import machine_service_pb2, machine_service_pb2_grpc

log = logging.getLogger(__name__)


def _machine_to_response(machine: Machine, ict: float) -> machine_service_pb2.MachineConfigResponse:
    return machine_service_pb2.MachineConfigResponse(
        machine_id=str(machine.id),
        name=machine.name,
        machine_type=machine.machine_type or "",
        status=machine.status,
        line_id=str(machine.line_id),
        plant_id=str(machine.plant_id),
        ideal_cycle_time_seconds=float(ict),
    )


class MachineQueryServicer(machine_service_pb2_grpc.MachineQueryServiceServicer):

    def __init__(self, hub: BroadcastHub) -> None:
        self._hub = hub

    # ── Unary: single machine config ─────────────────────────────────────────

    async def GetMachineConfig(self, request, context):
        try:
            mid = uuid.UUID(request.machine_id)
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "machine_id is not a valid UUID")
            return

        async with async_session_factory() as db:
            machine = await db.get(Machine, mid)
            if not machine:
                await context.abort(grpc.StatusCode.NOT_FOUND, f"machine {request.machine_id} not found")
                return

            # Machine-level ICT takes precedence; fall back to line-level
            ict = machine.ideal_cycle_time_seconds
            if ict is None:
                line = await db.get(ProductionLine, machine.line_id)
                ict = line.ideal_cycle_time_seconds if line else None

        return _machine_to_response(machine, float(ict) if ict else 0.0)

    # ── Unary: batch configs for a production line ────────────────────────────

    async def ListMachineConfigs(self, request, context):
        try:
            lid = uuid.UUID(request.line_id)
        except ValueError:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "line_id is not a valid UUID")
            return

        async with async_session_factory() as db:
            line = await db.get(ProductionLine, lid)
            line_ict = line.ideal_cycle_time_seconds if line else None

            machines = (
                await db.execute(select(Machine).where(Machine.line_id == lid))
            ).scalars().all()

            configs = []
            for m in machines:
                ict = m.ideal_cycle_time_seconds if m.ideal_cycle_time_seconds is not None else line_ict
                configs.append(_machine_to_response(m, float(ict) if ict else 0.0))

        return machine_service_pb2.ListMachineConfigsResponse(machines=configs)

    # ── Server-streaming: live machine state events ───────────────────────────

    async def StreamMachineStatus(self, request, context):
        filter_ids = set(request.machine_ids) if request.machine_ids else None
        q = self._hub.subscribe()
        log.info(
            "gRPC stream subscriber connected (filter=%s, total=%d)",
            filter_ids, self._hub.subscriber_count,
        )
        try:
            while not context.cancelled():
                try:
                    event: MachineStateUpdate = await asyncio.wait_for(q.get(), timeout=30.0)
                except asyncio.TimeoutError:
                    # Send a keepalive heartbeat using an empty machine_id sentinel
                    continue

                if filter_ids and event.machine_id not in filter_ids:
                    continue

                yield machine_service_pb2.MachineStatusEvent(
                    machine_id=event.machine_id,
                    line_id=event.line_id,
                    plant_id=event.plant_id,
                    new_state=event.new_state,
                    previous_state=event.previous_state,
                    occurred_at=event.occurred_at,
                )
        finally:
            self._hub.unsubscribe(q)
            log.info("gRPC stream subscriber disconnected (remaining=%d)", self._hub.subscriber_count)


async def serve_grpc(hub: BroadcastHub, port: int = 50051) -> grpc.aio.Server:
    server = grpc.aio.server()
    machine_service_pb2_grpc.add_MachineQueryServiceServicer_to_server(
        MachineQueryServicer(hub), server
    )
    listen_addr = f"[::]:{port}"
    server.add_insecure_port(listen_addr)
    await server.start()
    log.info("gRPC MachineQueryService listening on %s", listen_addr)
    return server
