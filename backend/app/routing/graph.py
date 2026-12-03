"""Venue directed graph builder and M1-to-M2 state adapter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import networkx as nx
from pydantic import BaseModel, Field

from app.risk.engine import ZoneAssessment
from app.routing.params import RoutingParams
from app.schemas.venue import USER_CLASSES, EdgeConfig, EdgeKind, VenueConfig


class ZoneState(BaseModel):
    """Per-zone current and optional forecast congestion state consumed by routing."""

    level_now: int = Field(default=0, ge=0, le=5)
    level_forecast: int | None = Field(default=None, ge=0, le=5)
    density_now: float = Field(default=0.0, ge=0.0)
    density_forecast: float | None = Field(default=None, ge=0.0)


def zone_states_from_assessments(
    assessments: Sequence[ZoneAssessment],
) -> dict[str, ZoneState]:
    """Convert M1 ZoneAssessment objects into routing ZoneState mapping."""
    return {
        item.zone_id: ZoneState(
            level_now=item.level_now,
            level_forecast=item.level_forecast,
            density_now=item.density_now,
            density_forecast=item.density_forecast,
        )
        for item in assessments
    }


def _reverse_kind(kind: EdgeKind) -> EdgeKind:
    """Return effective edge kind when traversing v -> u."""
    if kind == "stairs_down":
        return "stairs_up"
    if kind == "stairs_up":
        return "stairs_down"
    return kind


def _resolve_zone_metrics(
    zone_id: str | None,
    states: Mapping[str, ZoneState],
) -> tuple[int, int | None, int, float]:
    """Return (level_now, level_forecast, level, density) for an edge's zone."""
    if zone_id is None or zone_id not in states:
        return 0, None, 0, 0.0
    st = states[zone_id]
    level = max(st.level_now, st.level_forecast) if st.level_forecast is not None else st.level_now
    density = (
        max(st.density_now, st.density_forecast)
        if st.density_forecast is not None
        else st.density_now
    )
    return st.level_now, st.level_forecast, level, density


def _edge_attrs(
    edge: EdgeConfig,
    kind_effective: EdgeKind,
    level_now: int,
    level_forecast: int | None,
    level: int,
    density: float,
    cost: float,
) -> dict[str, object]:
    """Build directed edge attribute dictionary."""
    return {
        "edge_id": edge.id,
        "length_m": edge.length_m,
        "width_m": edge.width_m,
        "kind_effective": kind_effective,
        "zone_id": edge.zone_id,
        "level": level,
        "level_now": level_now,
        "level_forecast": level_forecast,
        "density": density,
        "cost": cost,
    }


def build_graph(
    venue: VenueConfig,
    user_class: str,
    zone_states: Mapping[str, ZoneState] | None = None,
    params: RoutingParams | None = None,
    allow_severe: bool = False,
) -> tuple[nx.DiGraph, list[tuple[str, str]]]:
    """Build a directed routing graph and return (graph, excluded_edges)."""
    if user_class not in USER_CLASSES:
        raise ValueError(f"Unknown user_class {user_class!r}; allowed values are {list(USER_CLASSES)}")
    cfg = params or RoutingParams()
    states = zone_states or {}
    graph = nx.DiGraph()
    excluded: list[tuple[str, str]] = []

    for node in venue.nodes:
        graph.add_node(node.id, type=node.type, label=node.label, x=node.x, y=node.y)

    for edge in venue.edges:
        if edge.closed:
            excluded.append((edge.id, "closed"))
            continue
        if user_class not in edge.access:
            excluded.append((edge.id, f"access:{user_class}"))
            continue

        lvl_now, lvl_fc, level, density = _resolve_zone_metrics(edge.zone_id, states)
        if level == 5 and not allow_severe:
            excluded.append((edge.id, "severe_congestion"))
            continue

        penalty = cfg.fallback_level5_penalty if level == 5 else cfg.penalty[level]
        cost = edge.length_m * (1.0 + penalty)
        graph.add_edge(
            edge.u,
            edge.v,
            **_edge_attrs(edge, edge.kind, lvl_now, lvl_fc, level, density, cost),
        )
        if not edge.one_way:
            graph.add_edge(
                edge.v,
                edge.u,
                **_edge_attrs(edge, _reverse_kind(edge.kind), lvl_now, lvl_fc, level, density, cost),
            )

    return graph, excluded
