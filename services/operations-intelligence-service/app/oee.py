"""OEE calculation engine.

OEE = Availability × Performance × Quality

Where:
  PPT        = Planned Production Time (caller-supplied scheduled_seconds − break_seconds)
  RunTime    = PPT − total_downtime_seconds
  Availability = RunTime / PPT
  Performance  = (total_pieces × ideal_cycle_time_seconds) / RunTime
  Quality      = good_pieces / total_pieces

data_quality:
  FULL        — all three components computable
  PARTIAL     — RunTime computable but Performance or Quality unavailable
  UNAVAILABLE — PPT is zero or RunTime is non-positive
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal


DataQuality = Literal["FULL", "PARTIAL", "UNAVAILABLE"]


@dataclass
class OEEResult:
    planned_production_time_seconds: float
    total_downtime_seconds: float
    run_time_seconds: float
    availability: float | None
    performance: float | None
    quality: float | None
    oee: float | None
    total_pieces: int
    good_pieces: int
    data_quality: DataQuality


def compute_oee(
    planned_production_time_seconds: float,
    total_downtime_seconds: float,
    total_pieces: int,
    good_pieces: int,
    ideal_cycle_time_seconds: float | None,
) -> OEEResult:
    ppt = planned_production_time_seconds
    run_time = max(0.0, ppt - total_downtime_seconds)

    if ppt <= 0 or run_time <= 0:
        return OEEResult(
            planned_production_time_seconds=ppt,
            total_downtime_seconds=total_downtime_seconds,
            run_time_seconds=run_time,
            availability=None,
            performance=None,
            quality=None,
            oee=None,
            total_pieces=total_pieces,
            good_pieces=good_pieces,
            data_quality="UNAVAILABLE",
        )

    availability = run_time / ppt

    performance: float | None = None
    if ideal_cycle_time_seconds and ideal_cycle_time_seconds > 0 and total_pieces > 0:
        performance = (total_pieces * ideal_cycle_time_seconds) / run_time
        # Clamp to 1.0 — performance >100% indicates an ICT misconfiguration
        performance = min(performance, 1.0)

    quality: float | None = None
    if total_pieces > 0:
        quality = good_pieces / total_pieces

    if performance is not None and quality is not None:
        oee = availability * performance * quality
        data_quality: DataQuality = "FULL"
    else:
        oee = None
        data_quality = "PARTIAL"

    return OEEResult(
        planned_production_time_seconds=ppt,
        total_downtime_seconds=total_downtime_seconds,
        run_time_seconds=run_time,
        availability=availability,
        performance=performance,
        quality=quality,
        oee=oee,
        total_pieces=total_pieces,
        good_pieces=good_pieces,
        data_quality=data_quality,
    )
