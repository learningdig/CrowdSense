"""Congestion-aware Yen k-shortest path routing (SPEC section 6)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

import networkx as nx
from pydantic import BaseModel, Field

from app.risk.bands import level_name
from app.routing.graph import ZoneState, build_graph
from app.routing.params import RoutingParams
from app.routing.speeds import walking_time_s
from app.schemas.venue import USER_CLASSES, VenueConfig


class RouteDelta(BaseModel):
    """Comparison of a candidate route against the plain shortest baseline."""

    extra_m: float
    exposure_reduction: float


class RouteCandidate(BaseModel):
    """Scored candidate route with explainable rationale."""

    rank: int = Field(..., ge=1)
    nodes: list[str]
    edges: list[str]
    length_m: float = Field(..., ge=0.0)
    est_time_s: float = Field(..., ge=0.0)
    max_level_now: int = Field(..., ge=0, le=5)
    max_level_forecast: int | None = Field(default=None, ge=0, le=5)
    bottleneck_zones: list[str] = Field(default_factory=list)
    exposure: float = Field(..., ge=0.0)
    delta_vs_baseline: RouteDelta
    reasons: list[str] = Field(..., min_length=1)


class RouteResult(BaseModel):
    """Result returned by find_routes."""

    status: Literal["ok", "no_route"]
    baseline: RouteCandidate | None = None
    candidates: list[RouteCandidate] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    excluded: list[tuple[str, str]] = Field(default_factory=list)


def _path_metrics(
    graph: nx.DiGraph,
    node_path: list[str],
    params: RoutingParams,
) -> dict[str, object]:
    """Compute edge sequence, cost, length, walking time, levels, and exposure."""
    edges: list[str] = []
    cost = 0.0
    length_m = 0.0
    est_time_s = 0.0
    exposure = 0.0
    max_now = 0
    fc_levels: list[int] = []
    zone_worst: dict[str, tuple[int, float]] = {}

    for u, v in zip(node_path, node_path[1:]):
        data = graph[u][v]
        edges.append(str(data["edge_id"]))
        cost += float(data["cost"])
        seg_len = float(data["length_m"])
        seg_level = int(data["level"])
        seg_density = float(data["density"])
        length_m += seg_len
        est_time_s += walking_time_s(seg_len, seg_level, params)
        exposure += seg_len * seg_density
        max_now = max(max_now, int(data["level_now"]))
        if data["level_forecast"] is not None:
            fc_levels.append(int(data["level_forecast"]))

        zone_id = data["zone_id"]
        if zone_id is not None and seg_level >= 3:
            prev = zone_worst.get(zone_id, (-1, -1.0))
            if (seg_level, seg_density) > prev:
                zone_worst[zone_id] = (seg_level, seg_density)

    max_fc: int | None = max(fc_levels) if fc_levels else None

    bottlenecks = [
        zid
        for zid, _ in sorted(
            zone_worst.items(), key=lambda item: (-item[1][0], -item[1][1], item[0])
        )
    ]
    return {
        "nodes": node_path,
        "edges": edges,
        "cost": cost,
        "length_m": length_m,
        "est_time_s": est_time_s,
        "max_level_now": max_now,
        "max_level_forecast": max_fc,
        "bottleneck_zones": bottlenecks,
        "exposure": exposure,
    }


def _k_shortest_paths(
    graph: nx.DiGraph,
    origin: str,
    destination: str,
    k: int,
    weight: str,
    params: RoutingParams,
) -> list[dict[str, object]]:
    """Collect up to k simple paths with deterministic tie-breaks."""
    if not nx.has_path(graph, origin, destination):
        return []

    raw_records: list[dict[str, object]] = []
    seen_edge_seqs: set[tuple[str, ...]] = set()
    kth_weight: float | None = None
    max_probe = k + 32

    for node_path in nx.shortest_simple_paths(graph, origin, destination, weight=weight):
        metrics = _path_metrics(graph, list(node_path), params)
        edge_tuple = tuple(metrics["edges"])  # type: ignore[arg-type]
        if edge_tuple in seen_edge_seqs:
            continue
        seen_edge_seqs.add(edge_tuple)

        metric_weight = float(metrics[weight])
        if len(raw_records) >= k and kth_weight is not None and metric_weight > kth_weight + 1e-9:
            break
        raw_records.append(metrics)
        if len(raw_records) == k:
            kth_weight = metric_weight
        if len(raw_records) >= max_probe:
            break

    raw_records.sort(
        key=lambda rec: (
            round(float(rec["cost"]), 9),
            round(float(rec["length_m"]), 9),
            tuple(rec["edges"]),  # type: ignore[arg-type]
        )
        if weight == "cost"
        else (
            round(float(rec["length_m"]), 9),
            tuple(rec["edges"]),  # type: ignore[arg-type]
        )
    )
    return raw_records[:k]


def _effective_state_level(st: ZoneState) -> int:
    """Return max(level_now, level_forecast) preserving optional forecast."""
    if st.level_forecast is not None:
        return max(st.level_now, st.level_forecast)
    return st.level_now


def _candidate_reasons(
    metrics: dict[str, object],
    baseline_zones: set[str],
    candidate_zones: set[str],
    extra_m: float,
    exposure_reduction: float,
    zone_names: Mapping[str, str],
    zone_states: Mapping[str, ZoneState],
) -> list[str]:
    """Generate plain-language reasons for a candidate route."""
    reasons: list[str] = []
    avoided_high = sorted(
        zid
        for zid in baseline_zones - candidate_zones
        if zid in zone_states and _effective_state_level(zone_states[zid]) >= 3
    )
    delta_label = f"+{extra_m:g} m vs shortest route" if extra_m > 1e-6 else "Matches shortest route"
    for zid in avoided_high:
        st = zone_states[zid]
        zname = zone_names.get(zid, zid)
        fc_text = (
            f"{level_name(st.level_forecast)} forecast"
            if st.level_forecast is not None
            else "no forecast available"
        )
        reasons.append(
            f"Avoids {zid} {zname} ({level_name(st.level_now)} now, {fc_text}); {delta_label}"
        )

    if not avoided_high:
        reasons.append(
            f"{delta_label} ({float(metrics['length_m']):g} m, "
            f"{float(metrics['est_time_s']):.0f} s)"
        )
    if exposure_reduction > 1e-6:
        reasons.append(
            f"Reduces congestion exposure by {exposure_reduction:.1f} length-weighted density exposure"
        )

    bottlenecks: list[str] = metrics["bottleneck_zones"]  # type: ignore[assignment]
    if bottlenecks:
        reasons.append(f"Traverses high-congestion zone(s): {', '.join(bottlenecks)}")
    return reasons


def _to_candidate(
    rank: int,
    metrics: dict[str, object],
    baseline: RouteCandidate | None,
    edge_zone_map: Mapping[str, str | None],
    zone_names: Mapping[str, str],
    zone_states: Mapping[str, ZoneState],
) -> RouteCandidate:
    """Convert raw path metrics into a RouteCandidate."""
    length_m = float(metrics["length_m"])
    exposure = float(metrics["exposure"])
    if baseline is None:
        extra_m = 0.0
        exposure_reduction = 0.0
        reasons = [
            f"Plain shortest baseline route ({length_m:g} m, {float(metrics['est_time_s']):.0f} s)"
        ]
    else:
        extra_m = length_m - baseline.length_m
        exposure_reduction = baseline.exposure - exposure
        base_zones = {
            edge_zone_map[eid]
            for eid in baseline.edges
            if edge_zone_map.get(eid) is not None
        }
        cand_zones = {
            edge_zone_map[eid]
            for eid in metrics["edges"]  # type: ignore[attr-defined]
            if edge_zone_map.get(eid) is not None
        }
        reasons = _candidate_reasons(
            metrics=metrics,
            baseline_zones={z for z in base_zones if z is not None},
            candidate_zones={z for z in cand_zones if z is not None},
            extra_m=extra_m,
            exposure_reduction=exposure_reduction,
            zone_names=zone_names,
            zone_states=zone_states,
        )

    return RouteCandidate(
        rank=rank,
        nodes=metrics["nodes"],  # type: ignore[arg-type]
        edges=metrics["edges"],  # type: ignore[arg-type]
        length_m=length_m,
        est_time_s=float(metrics["est_time_s"]),
        max_level_now=int(metrics["max_level_now"]),
        max_level_forecast=(
            int(metrics["max_level_forecast"])
            if metrics["max_level_forecast"] is not None
            else None
        ),
        bottleneck_zones=metrics["bottleneck_zones"],  # type: ignore[arg-type]
        exposure=exposure,
        delta_vs_baseline=RouteDelta(extra_m=extra_m, exposure_reduction=exposure_reduction),
        reasons=reasons,
    )


def _collect_warnings(
    candidates: list[RouteCandidate],
    used_fallback: bool,
    origin: str,
    destination: str,
    user_class: str,
    params: RoutingParams,
) -> list[str]:
    """Assemble route warnings per SPEC section 6."""
    if not candidates:
        return [
            f"WARNING: no route available from {origin} to {destination} for user class {user_class!r}."
        ]
    warnings: list[str] = []
    if used_fallback:
        warnings.append(
            "WARNING: only congested routes available; strict pass found no route and "
            f"fallback (level-5 edges allowed with penalty {params.fallback_level5_penalty:g}) was used."
        )
    best = candidates[0]
    best_max = (
        max(best.max_level_now, best.max_level_forecast)
        if best.max_level_forecast is not None
        else best.max_level_now
    )
    if best_max >= 3:
        zones_str = ", ".join(best.bottleneck_zones)
        warnings.append(
            f"WARNING: best available route traverses high-congestion zone(s) {zones_str} "
            f"(max level {level_name(best_max)})."
        )
    return warnings


def find_routes(
    venue: VenueConfig,
    origin: str,
    destination: str,
    user_class: str = "public",
    zone_states: Mapping[str, ZoneState] | None = None,
    k: int = 3,
    params: RoutingParams | None = None,
) -> RouteResult:
    """Find plain baseline and up to k congestion-aware candidate routes."""
    if user_class not in USER_CLASSES:
        raise ValueError(f"Unknown user_class {user_class!r}; allowed values are {list(USER_CLASSES)}")
    node_ids = {node.id for node in venue.nodes}
    if origin not in node_ids:
        raise ValueError(f"Unknown origin node: {origin!r}")
    if destination not in node_ids:
        raise ValueError(f"Unknown destination node: {destination!r}")
    if origin == destination:
        raise ValueError(f"origin and destination must differ, got {origin!r}")
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")

    cfg = params or RoutingParams()
    states = dict(zone_states or {})
    edge_zone_map = {edge.id: edge.zone_id for edge in venue.edges}
    zone_names = {zone.id: zone.name for zone in venue.zones}

    base_graph, _ = build_graph(venue, user_class, states, params=cfg, allow_severe=True)
    base_paths = _k_shortest_paths(
        base_graph, origin, destination, k=1, weight="length_m", params=cfg
    )
    strict_graph, strict_excluded = build_graph(
        venue, user_class, states, params=cfg, allow_severe=False
    )
    if not base_paths:
        return RouteResult(
            status="no_route",
            baseline=None,
            candidates=[],
            warnings=_collect_warnings([], False, origin, destination, user_class, cfg),
            excluded=strict_excluded,
        )

    baseline = _to_candidate(1, base_paths[0], None, edge_zone_map, zone_names, states)
    cand_paths = _k_shortest_paths(
        strict_graph, origin, destination, k=k, weight="cost", params=cfg
    )
    used_fallback = False
    excluded = strict_excluded

    if not cand_paths:
        fb_graph, fb_excluded = build_graph(
            venue, user_class, states, params=cfg, allow_severe=True
        )
        cand_paths = _k_shortest_paths(
            fb_graph, origin, destination, k=k, weight="cost", params=cfg
        )
        used_fallback = True
        excluded = fb_excluded

    candidates = [
        _to_candidate(idx, metrics, baseline, edge_zone_map, zone_names, states)
        for idx, metrics in enumerate(cand_paths, start=1)
    ]
    warnings = _collect_warnings(candidates, used_fallback, origin, destination, user_class, cfg)
    return RouteResult(
        status="ok" if candidates else "no_route",
        baseline=baseline,
        candidates=candidates,
        warnings=warnings,
        excluded=excluded,
    )
