"""Tests for M2 venue graph, k-shortest routing, speeds, provider, and M1 integration."""

from __future__ import annotations

import copy

import pytest

from app.config import DEFAULT_VENUE_CONFIG_PATH, load_venue_config
from app.risk.engine import ForecastInput, VenueAssessment, assess_zone
from app.risk.recommendations import generate_recommendations
from app.routing import (
    GraphRoutingProvider,
    RoutingParams,
    ZoneState,
    build_graph,
    edge_capacity_per_min,
    find_routes,
    walking_time_s,
    zone_states_from_assessments,
)
from app.schemas.venue import VenueConfig


def _demo_venue() -> VenueConfig:
    return load_venue_config(DEFAULT_VENUE_CONFIG_PATH)


def _close_edges(venue: VenueConfig, edge_ids: set[str]) -> VenueConfig:
    copied = copy.deepcopy(venue)
    for edge in copied.edges:
        if edge.id in edge_ids:
            edge.closed = True
    return copied


def test_1_closed_edge_excluded_and_reroutes() -> None:
    venue = _close_edges(_demo_venue(), {"e2"})
    result = find_routes(venue, "g1", "d1", user_class="public")

    assert result.status == "ok"
    assert ("e2", "closed") in result.excluded
    assert result.baseline is not None
    assert "e2" not in result.baseline.edges
    for cand in result.candidates:
        assert "e2" not in cand.edges
    assert result.candidates[0].edges == ["e1", "e6", "e7", "e10"]


def test_2_access_restrictions_public_accessible_and_staff() -> None:
    venue = _demo_venue()

    acc_j6_d2 = find_routes(venue, "j6", "d2", user_class="accessible")
    assert ("e13", "access:accessible") in acc_j6_d2.excluded
    assert ("e16", "access:accessible") in acc_j6_d2.excluded
    assert ("e17", "access:accessible") in acc_j6_d2.excluded
    assert acc_j6_d2.baseline is not None
    assert acc_j6_d2.baseline.edges == ["e14", "e15"]
    assert acc_j6_d2.baseline.length_m == pytest.approx(42.0)
    for cand in acc_j6_d2.candidates:
        assert "e13" not in cand.edges
        assert "e16" not in cand.edges

    pub_j6_d2 = find_routes(venue, "j6", "d2", user_class="public")
    assert ("e17", "access:public") in pub_j6_d2.excluded
    assert pub_j6_d2.baseline is not None
    assert pub_j6_d2.baseline.edges == ["e16"]
    assert pub_j6_d2.baseline.length_m == pytest.approx(21.0)
    for cand in pub_j6_d2.candidates:
        assert "e17" not in cand.edges

    staff_g3_j7 = find_routes(venue, "g3", "j7", user_class="staff")
    assert staff_g3_j7.baseline is not None
    assert staff_g3_j7.baseline.edges == ["e17"]
    assert staff_g3_j7.baseline.length_m == pytest.approx(20.0)


def test_3_one_way_edge_respected() -> None:
    venue = _demo_venue()
    graph, _ = build_graph(venue, user_class="public")

    assert graph.has_edge("j3", "j7")
    assert graph["j3"]["j7"]["edge_id"] == "e13"
    assert not graph.has_edge("j7", "j3")

    res = find_routes(venue, "j7", "g3", user_class="public")
    assert res.status == "ok"
    assert res.baseline is not None
    assert "e13" not in res.baseline.edges
    for cand in res.candidates:
        assert "e13" not in cand.edges


def test_4_threshold_behaviour_g1_to_d1_only_z2_congested() -> None:
    venue = _demo_venue()
    path_a = ["e1", "e2", "e9"]
    path_b = ["e1", "e6", "e7", "e10"]

    res_lvl1 = find_routes(
        venue,
        "g1",
        "d1",
        user_class="public",
        zone_states={"z2": ZoneState(level_now=1, density_now=0.5)},
    )
    assert res_lvl1.candidates[0].edges == path_a

    res_lvl2 = find_routes(
        venue,
        "g1",
        "d1",
        user_class="public",
        zone_states={"z2": ZoneState(level_now=2, density_now=0.8)},
    )
    assert res_lvl2.candidates[0].edges == path_b

    res_lvl4 = find_routes(
        venue,
        "g1",
        "d1",
        user_class="public",
        zone_states={"z2": ZoneState(level_now=4, density_now=2.5)},
    )
    assert res_lvl4.baseline is not None
    assert res_lvl4.baseline.edges == path_a
    assert res_lvl4.baseline.length_m == pytest.approx(60.0)
    top = res_lvl4.candidates[0]
    assert top.edges == path_b
    assert top.length_m == pytest.approx(87.0)
    assert top.delta_vs_baseline.extra_m == pytest.approx(27.0)
    assert top.delta_vs_baseline.exposure_reduction > 0.0
    assert any("z2" in reason for reason in top.reasons)


def test_5_no_safe_alternative_accessible_g3_to_d1_level4_and_level5() -> None:
    venue = _demo_venue()

    res_lvl4 = find_routes(
        venue,
        "g3",
        "d1",
        user_class="accessible",
        zone_states={"z2": ZoneState(level_now=4, density_now=2.5)},
    )
    assert res_lvl4.status == "ok"
    assert res_lvl4.candidates
    for cand in res_lvl4.candidates:
        assert "z2" in cand.bottleneck_zones
    assert any("z2" in w and "WARNING" in w for w in res_lvl4.warnings)

    res_lvl5 = find_routes(
        venue,
        "g3",
        "d1",
        user_class="accessible",
        zone_states={"z2": ZoneState(level_now=5, density_now=4.5)},
    )
    assert res_lvl5.status == "ok"
    assert res_lvl5.candidates
    for cand in res_lvl5.candidates:
        assert "z2" in cand.bottleneck_zones
    assert any("fallback" in w.lower() and "12" in w for w in res_lvl5.warnings)
    assert any("z2" in w for w in res_lvl5.warnings)

    custom_params = RoutingParams(fallback_level5_penalty=17.5)
    res_custom_fb = find_routes(
        venue,
        "g3",
        "d1",
        user_class="accessible",
        zone_states={"z2": ZoneState(level_now=5, density_now=4.5)},
        params=custom_params,
    )
    assert any("17.5" in w for w in res_custom_fb.warnings)
    assert not any("12" in w for w in res_custom_fb.warnings)


def test_6_public_g1_to_d1_z2_level5_uses_strict_mode_without_fallback() -> None:
    venue = _demo_venue()
    res = find_routes(
        venue,
        "g1",
        "d1",
        user_class="public",
        zone_states={"z2": ZoneState(level_now=5, density_now=4.5)},
    )
    assert res.status == "ok"
    assert res.candidates[0].edges == ["e1", "e6", "e7", "e10"]
    assert ("e2", "severe_congestion") in res.excluded
    assert not any("fallback" in w.lower() for w in res.warnings)
    assert res.warnings == []


def test_7_candidates_distinct_non_decreasing_cost_and_fewer_than_k() -> None:
    venue = _demo_venue()
    states = {"z2": ZoneState(level_now=2, density_now=0.8)}
    params = RoutingParams()
    graph, _ = build_graph(venue, "public", states, params=params)

    res = find_routes(venue, "g1", "d1", user_class="public", zone_states=states, k=3, params=params)
    assert 1 <= len(res.candidates) <= 3
    edge_seqs = [tuple(c.edges) for c in res.candidates]
    assert len(set(edge_seqs)) == len(edge_seqs)

    costs = [
        sum(graph[u][v]["cost"] for u, v in zip(c.nodes, c.nodes[1:]))
        for c in res.candidates
    ]
    for prev, curr in zip(costs, costs[1:]):
        assert curr >= prev - 1e-9

    # Accessible j6->d2 has only 1 simple path (e14 + e15), fewer than k=5
    res_few = find_routes(venue, "j6", "d2", user_class="accessible", k=5)
    assert res_few.status == "ok"
    assert len(res_few.candidates) == 1


def test_8_edge_capacities_direction_aware_stairs_and_corridor() -> None:
    venue = _demo_venue()
    graph, _ = build_graph(venue, user_class="public")

    assert graph["j6"]["d2"]["kind_effective"] == "stairs_down"
    assert graph["d2"]["j6"]["kind_effective"] == "stairs_up"
    assert graph["j3"]["j7"]["kind_effective"] == "stairs_up"
    assert graph["j1"]["j2"]["kind_effective"] == "corridor"

    assert edge_capacity_per_min("stairs_down", 3.0) == pytest.approx(66.0 * 3.0)
    assert edge_capacity_per_min("stairs_up", 3.0) == pytest.approx(52.8 * 3.0)
    assert edge_capacity_per_min("corridor", 4.5) == pytest.approx(78.0 * 4.5)


def test_9_est_time_s_increases_with_congestion_level() -> None:
    venue = _demo_venue()
    t0 = find_routes(
        venue, "g1", "d1", zone_states={"z2": ZoneState(level_now=0, density_now=0.1)}
    ).baseline
    t1 = find_routes(
        venue, "g1", "d1", zone_states={"z2": ZoneState(level_now=1, density_now=0.5)}
    ).baseline
    t3 = find_routes(
        venue, "g1", "d1", zone_states={"z2": ZoneState(level_now=3, density_now=1.5)}
    ).baseline

    assert t0 is not None and t1 is not None and t3 is not None
    assert t0.edges == t1.edges == t3.edges
    assert t0.est_time_s < t1.est_time_s < t3.est_time_s
    assert walking_time_s(20.0, 0) < walking_time_s(20.0, 3)


def test_10_errors_and_unreachable_destination() -> None:
    venue = _demo_venue()
    with pytest.raises(ValueError, match="Unknown origin"):
        find_routes(venue, "unknown_node", "d1")
    with pytest.raises(ValueError, match="Unknown destination"):
        find_routes(venue, "g1", "unknown_node")
    with pytest.raises(ValueError, match="must differ"):
        find_routes(venue, "g1", "g1")

    blocked_d2 = _close_edges(venue, {"e15", "e16"})
    res = find_routes(blocked_d2, "g1", "d2", user_class="public")
    assert res.status == "no_route"
    assert res.baseline is None
    assert res.candidates == []
    assert res.warnings


def test_11_graph_routing_provider_gates_crossing_and_headroom() -> None:
    venue = _demo_venue()
    provider_z2_high = GraphRoutingProvider(
        venue,
        zone_states={"z2": ZoneState(level_now=4, density_now=2.5)},
    )
    crossing = provider_z2_high.gates_crossing_zone("z2")
    assert "g1" in crossing
    assert "g3" in crossing
    assert "g2" not in crossing

    headroom = provider_z2_high.gates_with_headroom(max_zone_level=1)
    assert headroom == ["g2"]

    provider_calm = GraphRoutingProvider(venue, zone_states={})
    assert set(provider_calm.gates_with_headroom(max_zone_level=1)) == {"g1", "g2", "g3"}


def test_12_integration_with_m1_assessments_and_recommendations() -> None:
    venue = _demo_venue()
    assessments = [
        assess_zone(
            zone,
            count_now=300.0 if zone.id == "z2" else 20.0,
            forecast=ForecastInput(
                point=300.0 if zone.id == "z2" else 20.0,
                lo=260.0 if zone.id == "z2" else 10.0,
                hi=340.0 if zone.id == "z2" else 30.0,
                horizon_seconds=600.0,
            ),
        )
        for zone in venue.zones
    ]
    zone_states = zone_states_from_assessments(assessments)
    assert zone_states["z2"].level_now == 4

    route_res = find_routes(venue, "g1", "d1", user_class="public", zone_states=zone_states)
    assert route_res.status == "ok"
    assert route_res.candidates[0].edges == ["e1", "e6", "e7", "e10"]

    venue_assessment = VenueAssessment(
        venue_id=venue.venue_id,
        zone_assessments=assessments,
        venue_level=4,
        venue_level_name="CRITICAL",
        high_risk_zone_count=1,
        reasons=["Zone z2 CRITICAL"],
    )
    provider = GraphRoutingProvider(venue, zone_states=zone_states)
    recs = generate_recommendations(venue_assessment, provider)
    r1_z2 = [r for r in recs if r.type == "reroute" and r.zone_id == "z2"]
    assert len(r1_z2) == 1
    assert len(r1_z2[0].routes) >= 1
    assert r1_z2[0].status == "proposed"


def test_13_determinism_identical_outputs() -> None:
    venue = _demo_venue()
    states = {"z2": ZoneState(level_now=3, level_forecast=4, density_now=1.5, density_forecast=2.4)}

    first = find_routes(venue, "g1", "d2", user_class="public", zone_states=states, k=3)
    second = find_routes(venue, "g1", "d2", user_class="public", zone_states=states, k=3)
    assert first.model_dump() == second.model_dump()


def test_14_unknown_user_class_raises_value_error() -> None:
    venue = _demo_venue()
    with pytest.raises(ValueError, match="Unknown user_class"):
        build_graph(venue, user_class="publc")
    with pytest.raises(ValueError, match="Unknown user_class"):
        find_routes(venue, "g1", "d1", user_class="publc")


def test_15_honest_forecast_semantics_and_reason_wording() -> None:
    venue = _demo_venue()

    # No forecast anywhere -> max_level_forecast must be None, reasons never print a forecast level
    res_no_fc = find_routes(
        venue,
        "g1",
        "d1",
        user_class="public",
        zone_states={"z2": ZoneState(level_now=4, density_now=2.5)},
    )
    assert res_no_fc.baseline is not None
    assert res_no_fc.baseline.max_level_forecast is None
    top_no_fc = res_no_fc.candidates[0]
    assert top_no_fc.max_level_forecast is None
    assert any(
        "Avoids z2 Central Concourse (CRITICAL now, no forecast available); +27 m vs shortest route"
        in r
        for r in top_no_fc.reasons
    )
    assert any("length-weighted density exposure" in r for r in top_no_fc.reasons)
    assert not any("person-m/m2" in r for r in top_no_fc.reasons)

    # Forecast present -> max_level_forecast populated, reasons print forecast level
    res_with_fc = find_routes(
        venue,
        "g1",
        "d1",
        user_class="public",
        zone_states={
            "z2": ZoneState(
                level_now=3,
                level_forecast=4,
                density_now=1.5,
                density_forecast=2.4,
            )
        },
    )
    assert res_with_fc.baseline is not None
    assert res_with_fc.baseline.max_level_forecast == 4
    top_with_fc = res_with_fc.candidates[0]
    assert top_with_fc.max_level_forecast is None
    assert any(
        "Avoids z2 Central Concourse (HIGH now, CRITICAL forecast); +27 m vs shortest route" in r
        for r in top_with_fc.reasons
    )

    # Adapter preserves None when ZoneAssessment has no forecast
    no_fc_assessments = [
        assess_zone(zone, count_now=300.0 if zone.id == "z2" else 20.0, forecast=None)
        for zone in venue.zones
    ]
    adapted = zone_states_from_assessments(no_fc_assessments)
    assert adapted["z2"].level_now == 4
    assert adapted["z2"].level_forecast is None
    assert adapted["z2"].density_forecast is None


def test_16_build_graph_directionality_for_all_open_edges() -> None:
    venue = _demo_venue()
    graph, _ = build_graph(venue, user_class="staff")
    for edge in venue.edges:
        if edge.closed or "staff" not in edge.access:
            continue
        assert graph.has_edge(edge.u, edge.v)
        if edge.one_way:
            assert not graph.has_edge(edge.v, edge.u)
        else:
            assert graph.has_edge(edge.v, edge.u)
