"""Zone and venue risk assessment engine (SPEC section 5)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field, model_validator

from app.risk.bands import (
    density,
    level_from_density,
    level_name,
    next_level_threshold,
    score_from_density,
)
from app.schemas.venue import VenueConfig, ZoneConfig


class ForecastInput(BaseModel):
    """Near-term count forecast with conformal prediction interval."""

    point: float = Field(..., ge=0)
    lo: float = Field(..., ge=0)
    hi: float = Field(..., ge=0)
    horizon_seconds: float = Field(..., gt=0)

    @model_validator(mode="after")
    def _validate_interval(self) -> ForecastInput:
        if self.lo > self.hi:
            raise ValueError(f"Forecast interval invalid: lo ({self.lo}) > hi ({self.hi})")
        return self


class ZoneAssessment(BaseModel):
    """Risk assessment output for a single zone."""

    zone_id: str
    zone_name: str
    area_m2: float = Field(..., gt=0)
    count_now: float = Field(..., ge=0)
    density_now: float = Field(..., ge=0)
    density_forecast: float | None = Field(default=None, ge=0)
    level_now: int = Field(..., ge=0, le=5)
    level_forecast: int | None = Field(default=None, ge=0, le=5)
    level: int = Field(..., ge=0, le=5)
    score: float = Field(..., ge=0.0, le=100.0)
    growth: float | None = None
    acceleration: float | None = None
    escalation_flag: bool = False
    horizon_seconds: float = Field(..., gt=0)
    forecast: ForecastInput | None = None
    reasons: list[str] = Field(..., min_length=1)


class VenueAssessment(BaseModel):
    """Venue-wide risk summary preserving worst-zone risk without averaging."""

    venue_id: str
    zone_assessments: list[ZoneAssessment] = Field(..., min_length=1)
    venue_level: int = Field(..., ge=0, le=5)
    venue_level_name: str
    high_risk_zone_count: int = Field(..., ge=0)
    reasons: list[str] = Field(..., min_length=1)

    def by_zone_id(self) -> dict[str, ZoneAssessment]:
        """Return a mapping of zone_id to ZoneAssessment."""
        return {assessment.zone_id: assessment for assessment in self.zone_assessments}


def _compute_dynamics(
    count_now: float,
    recent_counts: Sequence[float] | None,
    dt_seconds: float,
) -> tuple[float | None, float | None]:
    """Compute growth G (persons/s) and acceleration A (persons/s^2)."""
    if dt_seconds <= 0:
        raise ValueError(f"dt_seconds must be > 0, got {dt_seconds}")
    if not recent_counts:
        return None, None
    for val in recent_counts:
        if val < 0:
            raise ValueError(f"recent_counts entries must be >= 0, got {val}")

    prev_1 = float(recent_counts[-1])
    growth = (float(count_now) - prev_1) / float(dt_seconds)
    if len(recent_counts) < 2:
        return growth, None

    prev_2 = float(recent_counts[-2])
    prev_growth = (prev_1 - prev_2) / float(dt_seconds)
    acceleration = (growth - prev_growth) / float(dt_seconds)
    return growth, acceleration


def _check_escalation(
    count_now: float,
    area_m2: float,
    level_now: int,
    growth: float | None,
    horizon_seconds: float,
) -> tuple[bool, float | None]:
    """Return (escalation_flag, projected_density) for positive linear growth."""
    if growth is None or growth <= 0.0:
        return False, None
    threshold = next_level_threshold(level_now)
    if threshold is None:
        return False, None

    projected_count = float(count_now) + growth * float(horizon_seconds)
    projected_density = density(projected_count, area_m2)
    return projected_density >= threshold, projected_density


def _format_horizon(horizon_seconds: float) -> str:
    """Format horizon duration cleanly for plain-language reasons."""
    if horizon_seconds >= 60.0 and horizon_seconds % 60.0 == 0:
        return f"{int(horizon_seconds // 60)} min"
    if horizon_seconds >= 60.0:
        return f"{horizon_seconds / 60.0:.1f} min"
    return f"{horizon_seconds:.0f} s"


def _build_zone_reasons(
    zone: ZoneConfig,
    density_now: float,
    level_now: int,
    forecast: ForecastInput | None,
    density_forecast: float | None,
    level_forecast: int | None,
    growth: float | None,
    escalation_flag: bool,
    projected_density: float | None,
    horizon_seconds: float,
) -> list[str]:
    """Construct non-empty plain-language reasons for a zone assessment."""
    reasons = [f"Zone {zone.id} ({zone.name}) at {density_now:.2f} p/m2 ({level_name(level_now)})"]
    horizon_label = _format_horizon(horizon_seconds)

    if forecast is not None and density_forecast is not None and level_forecast is not None:
        hi_density = density(forecast.hi, zone.area_m2)
        reasons.append(
            f"Point forecast {density_forecast:.2f} p/m2 ({level_name(level_forecast)}) in "
            f"{horizon_label}; interval upper bound {hi_density:.2f} p/m2 ({forecast.hi:.1f} persons)"
        )

    if growth is not None:
        reasons.append(f"Growth {growth * 60.0:+.2f} persons/min")

    if escalation_flag and projected_density is not None:
        next_name = level_name(level_now + 1)
        reasons.append(
            f"Escalation flag: linear projection reaches {projected_density:.2f} p/m2 within "
            f"{horizon_label}, crossing {next_name}"
        )

    return reasons


def assess_zone(
    zone: ZoneConfig,
    count_now: float,
    forecast: ForecastInput | None = None,
    recent_counts: Sequence[float] | None = None,
    dt_seconds: float = 60.0,
    horizon_seconds: float = 300.0,
) -> ZoneAssessment:
    """Assess current and near-future crowd risk for a single zone."""
    effective_horizon = forecast.horizon_seconds if forecast is not None else horizon_seconds
    if effective_horizon <= 0:
        raise ValueError(f"horizon_seconds must be > 0, got {effective_horizon}")

    d_now = density(count_now, zone.area_m2)
    lvl_now = level_from_density(d_now)

    d_fc: float | None = None
    lvl_fc: int | None = None
    if forecast is not None:
        d_fc = density(forecast.point, zone.area_m2)
        lvl_fc = level_from_density(d_fc)

    zone_level = max(lvl_now, lvl_fc) if lvl_fc is not None else lvl_now
    effective_density = max(d_now, d_fc) if d_fc is not None else d_now
    risk_score = score_from_density(effective_density)

    growth, acceleration = _compute_dynamics(count_now, recent_counts, dt_seconds)
    escalation_flag, projected_density = _check_escalation(
        count_now=count_now,
        area_m2=zone.area_m2,
        level_now=lvl_now,
        growth=growth,
        horizon_seconds=effective_horizon,
    )
    reasons = _build_zone_reasons(
        zone=zone,
        density_now=d_now,
        level_now=lvl_now,
        forecast=forecast,
        density_forecast=d_fc,
        level_forecast=lvl_fc,
        growth=growth,
        escalation_flag=escalation_flag,
        projected_density=projected_density,
        horizon_seconds=effective_horizon,
    )

    return ZoneAssessment(
        zone_id=zone.id,
        zone_name=zone.name,
        area_m2=zone.area_m2,
        count_now=float(count_now),
        density_now=d_now,
        density_forecast=d_fc,
        level_now=lvl_now,
        level_forecast=lvl_fc,
        level=zone_level,
        score=risk_score,
        growth=growth,
        acceleration=acceleration,
        escalation_flag=escalation_flag,
        horizon_seconds=effective_horizon,
        forecast=forecast,
        reasons=reasons,
    )


def assess_venue(
    venue: VenueConfig,
    counts_now: Mapping[str, float],
    forecasts: Mapping[str, ForecastInput] | None = None,
    recent_counts: Mapping[str, Sequence[float]] | None = None,
    dt_seconds: float = 60.0,
    horizon_seconds: float = 300.0,
) -> VenueAssessment:
    """Assess all zones in a venue and summarize worst-case venue risk."""
    forecasts_map = forecasts or {}
    history_map = recent_counts or {}
    assessments: list[ZoneAssessment] = []

    for zone in venue.zones:
        if zone.id not in counts_now:
            raise ValueError(f"Missing current count for zone {zone.id!r}")
        assessments.append(
            assess_zone(
                zone=zone,
                count_now=counts_now[zone.id],
                forecast=forecasts_map.get(zone.id),
                recent_counts=history_map.get(zone.id),
                dt_seconds=dt_seconds,
                horizon_seconds=horizon_seconds,
            )
        )

    venue_level = max(item.level for item in assessments)
    high_risk_count = sum(1 for item in assessments if item.level >= 3)
    worst_zones = [item.zone_id for item in assessments if item.level == venue_level]
    reasons = [
        f"Venue risk {level_name(venue_level)} (level {venue_level}) driven by zone(s) "
        f"{', '.join(worst_zones)}; {high_risk_count} zone(s) at level >= 3"
    ]

    return VenueAssessment(
        venue_id=venue.venue_id,
        zone_assessments=assessments,
        venue_level=venue_level,
        venue_level_name=level_name(venue_level),
        high_risk_zone_count=high_risk_count,
        reasons=reasons,
    )
