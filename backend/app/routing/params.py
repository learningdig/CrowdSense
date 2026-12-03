"""Configurable routing parameters (SPEC section 6)."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from app.schemas.venue import EdgeKind


def _default_flow_rates() -> dict[EdgeKind, float]:
    return {
        "corridor": 78.0,
        "door": 78.0,
        "stairs_down": 66.0,
        "stairs_up": 52.8,
    }


class RoutingParams(BaseModel):
    """Immutable routing penalties, walking speed factors, and flow rates."""

    penalty: tuple[float, float, float, float, float] = (0.0, 0.25, 0.75, 2.0, 6.0)
    fallback_level5_penalty: float = Field(default=12.0, ge=0.0)
    free_flow_speed_mps: float = Field(default=1.34, gt=0.0)
    speed_factors: tuple[float, float, float, float, float, float] = (
        1.0,
        0.9,
        0.75,
        0.5,
        0.25,
        0.1,
    )
    flow_rate_per_m_per_min: dict[EdgeKind, float] = Field(default_factory=_default_flow_rates)

    @field_validator("penalty")
    @classmethod
    def _validate_penalty(
        cls, value: tuple[float, float, float, float, float]
    ) -> tuple[float, float, float, float, float]:
        if any(item < 0.0 for item in value):
            raise ValueError("penalty values for levels 0-4 must be >= 0")
        return value

    @field_validator("speed_factors")
    @classmethod
    def _validate_speed_factors(
        cls, value: tuple[float, float, float, float, float, float]
    ) -> tuple[float, float, float, float, float, float]:
        if any(item <= 0.0 for item in value):
            raise ValueError("speed_factors for levels 0-5 must be > 0")
        return value

    @field_validator("flow_rate_per_m_per_min")
    @classmethod
    def _validate_flow_rates(cls, value: dict[EdgeKind, float]) -> dict[EdgeKind, float]:
        required: tuple[EdgeKind, ...] = ("corridor", "door", "stairs_down", "stairs_up")
        for kind in required:
            if kind not in value or value[kind] <= 0.0:
                raise ValueError(f"flow_rate_per_m_per_min[{kind!r}] must be > 0")
        return dict(value)
