"""Edge flow capacity and congestion-adjusted walking speed calculations."""

from __future__ import annotations

from app.routing.params import RoutingParams
from app.schemas.venue import EdgeKind


def edge_capacity_per_min(
    kind_effective: EdgeKind,
    width_m: float,
    params: RoutingParams | None = None,
) -> float:
    """Compute edge flow capacity (persons/min) = rate[kind_effective] * width_m."""
    if width_m <= 0.0:
        raise ValueError(f"width_m must be > 0, got {width_m}")
    cfg = params or RoutingParams()
    if kind_effective not in cfg.flow_rate_per_m_per_min:
        raise ValueError(f"Unknown edge kind {kind_effective!r}")
    return cfg.flow_rate_per_m_per_min[kind_effective] * float(width_m)


def walking_time_s(
    length_m: float,
    level: int,
    params: RoutingParams | None = None,
) -> float:
    """Compute walking time in seconds on an edge at risk level 0..5."""
    if length_m <= 0.0:
        raise ValueError(f"length_m must be > 0, got {length_m}")
    cfg = params or RoutingParams()
    if not 0 <= level < len(cfg.speed_factors):
        raise ValueError(f"level must be between 0 and {len(cfg.speed_factors) - 1}, got {level}")
    speed_mps = cfg.free_flow_speed_mps * cfg.speed_factors[level]
    return float(length_m) / speed_mps
