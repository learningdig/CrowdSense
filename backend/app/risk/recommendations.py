"""Rule-based explainable operational recommendations (SPEC section 5)."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

from app.risk.bands import level_name
from app.risk.engine import ForecastInput, VenueAssessment, ZoneAssessment

RecommendationType = Literal["reroute", "restrict_entry", "monitor"]
RecommendationStatus = Literal["proposed", "approved", "rejected"]


class RouteOption(BaseModel):
    """Minimal route summary returned by a RoutingProvider."""

    origin: str
    destination: str
    nodes: list[str]
    edges: list[str] = Field(default_factory=list)
    length_m: float = Field(..., gt=0)
    max_level: int = Field(default=0, ge=0, le=5)
    reasons: list[str] = Field(default_factory=list)


class RoutingProvider(Protocol):
    """Protocol implemented by M2 routing to supply alternatives and gate headroom."""

    def candidate_routes_avoiding(self, zone_id: str) -> list[RouteOption]:
        """Return candidate routes avoiding the specified zone."""
        ...

    def gates_crossing_zone(self, zone_id: str) -> list[str]:
        """Return gate IDs whose default shortest paths traverse the specified zone."""
        ...

    def gates_with_headroom(self, max_zone_level: int = 1) -> list[str]:
        """Return gate IDs whose route zones are all at or below max_zone_level."""
        ...


class Recommendation(BaseModel):
    """Human-approved operational recommendation with supporting rationale."""

    type: RecommendationType
    action: str
    zone_id: str
    zones: list[str] = Field(..., min_length=1)
    routes: list[RouteOption] = Field(default_factory=list)
    affected_gates: list[str] = Field(default_factory=list)
    target_gates: list[str] = Field(default_factory=list)
    rationale: list[str] = Field(..., min_length=1)
    reasons: list[str] = Field(..., min_length=1)
    forecast: ForecastInput | None = None
    horizon_seconds: float | None = Field(default=None, gt=0)
    status: RecommendationStatus = "proposed"


def _build_reroute_recommendation(
    assessment: ZoneAssessment,
    routing: RoutingProvider,
) -> Recommendation:
    """Create R1 reroute recommendation for forecast level >= 3."""
    assert assessment.level_forecast is not None
    routes = routing.candidate_routes_avoiding(assessment.zone_id)
    fc_name = level_name(assessment.level_forecast)
    if routes:
        route_note = f"Proposed {len(routes)} candidate route(s) avoiding {assessment.zone_id}"
    else:
        route_note = f"No alternative routes currently available avoiding {assessment.zone_id}"
    rationale = [
        f"R1 reroute: zone {assessment.zone_id} forecast {fc_name} "
        f"(level {assessment.level_forecast}); {route_note}",
        *assessment.reasons,
    ]
    return Recommendation(
        type="reroute",
        action=f"Reroute foot traffic to avoid zone {assessment.zone_id} ({fc_name})",
        zone_id=assessment.zone_id,
        zones=[assessment.zone_id],
        routes=routes,
        rationale=rationale,
        reasons=list(rationale),
        forecast=assessment.forecast,
        horizon_seconds=assessment.horizon_seconds,
        status="proposed",
    )


def _build_restrict_entry_recommendation(
    assessment: ZoneAssessment,
    routing: RoutingProvider,
) -> Recommendation:
    """Create R2 restrict-entry recommendation for forecast level >= 4."""
    assert assessment.level_forecast is not None
    affected = routing.gates_crossing_zone(assessment.zone_id)
    targets = [
        gate for gate in routing.gates_with_headroom(max_zone_level=1) if gate not in affected
    ]
    fc_name = level_name(assessment.level_forecast)
    affected_str = ", ".join(affected) if affected else "upstream gates"
    if targets:
        action = (
            f"Hold/divert arrivals at gate(s) {affected_str} toward gate(s) "
            f"{', '.join(targets)} (all route zones level <= 1)"
        )
    else:
        action = f"Hold arrivals at gate(s) {affected_str}; no clear alternative gate headroom"
    rationale = [
        f"R2 restrict_entry: zone {assessment.zone_id} forecast {fc_name} "
        f"(level {assessment.level_forecast}); {action}",
        *assessment.reasons,
    ]
    return Recommendation(
        type="restrict_entry",
        action=action,
        zone_id=assessment.zone_id,
        zones=[assessment.zone_id],
        affected_gates=affected,
        target_gates=targets,
        rationale=rationale,
        reasons=list(rationale),
        forecast=assessment.forecast,
        horizon_seconds=assessment.horizon_seconds,
        status="proposed",
    )


def _build_monitor_recommendation(assessment: ZoneAssessment) -> Recommendation:
    """Create R3 monitor recommendation for level_now >= 1 or escalation_flag."""
    triggers: list[str] = []
    if assessment.level_now >= 1:
        triggers.append(f"current level {level_name(assessment.level_now)} ({assessment.level_now})")
    if assessment.escalation_flag:
        triggers.append("positive growth escalation flag active")
    trigger_text = " and ".join(triggers)
    rationale = [
        f"R3 monitor: zone {assessment.zone_id} triggered by {trigger_text}",
        *assessment.reasons,
    ]
    return Recommendation(
        type="monitor",
        action=f"Closely monitor zone {assessment.zone_id} ({trigger_text})",
        zone_id=assessment.zone_id,
        zones=[assessment.zone_id],
        rationale=rationale,
        reasons=list(rationale),
        forecast=assessment.forecast,
        horizon_seconds=assessment.horizon_seconds,
        status="proposed",
    )


def recommend_for_zone(
    assessment: ZoneAssessment,
    routing: RoutingProvider,
) -> list[Recommendation]:
    """Evaluate R1, R2, and R3 rules for a single zone assessment."""
    results: list[Recommendation] = []
    if assessment.level_forecast is not None and assessment.level_forecast >= 3:
        results.append(_build_reroute_recommendation(assessment, routing))
    if assessment.level_forecast is not None and assessment.level_forecast >= 4:
        results.append(_build_restrict_entry_recommendation(assessment, routing))
    if assessment.level_now >= 1 or assessment.escalation_flag:
        results.append(_build_monitor_recommendation(assessment))
    return results


def generate_recommendations(
    venue_assessment: VenueAssessment,
    routing: RoutingProvider,
) -> list[Recommendation]:
    """Generate all rule-based recommendations across a venue assessment."""
    recommendations: list[Recommendation] = []
    for zone_assessment in venue_assessment.zone_assessments:
        recommendations.extend(recommend_for_zone(zone_assessment, routing))
    return recommendations
