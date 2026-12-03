"""Tests for M1 risk bands, zone/venue risk engine, and rule-based recommendations."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.config import DEFAULT_VENUE_CONFIG_PATH, load_venue_config
from app.risk import (
    SCORE_BREAKPOINTS,
    ForecastInput,
    RouteOption,
    assess_venue,
    assess_zone,
    density,
    generate_recommendations,
    level_from_density,
    level_name,
    recommend_for_zone,
    score_from_density,
)
from app.schemas.venue import ZoneConfig


def _make_zone(zone_id: str = "z1", area_m2: float = 100.0) -> ZoneConfig:
    return ZoneConfig(
        id=zone_id,
        name=f"Zone {zone_id}",
        camera_id="camA",
        polygon_px=[(0, 0), (100, 0), (100, 100), (0, 100)],
        area_m2=area_m2,
        map_polygon=[(0, 0), (10, 0), (10, 10), (0, 10)],
    )


class _FakeRoutingProvider:
    def __init__(
        self,
        routes_by_zone: dict[str, list[RouteOption]] | None = None,
        crossing_by_zone: dict[str, list[str]] | None = None,
        headroom_gates: list[str] | None = None,
    ) -> None:
        self._routes_by_zone = routes_by_zone or {}
        self._crossing_by_zone = crossing_by_zone or {}
        self._headroom_gates = headroom_gates or []

    def candidate_routes_avoiding(self, zone_id: str) -> list[RouteOption]:
        return list(self._routes_by_zone.get(zone_id, []))

    def gates_crossing_zone(self, zone_id: str) -> list[str]:
        return list(self._crossing_by_zone.get(zone_id, []))

    def gates_with_headroom(self, max_zone_level: int = 1) -> list[str]:
        assert max_zone_level == 1
        return list(self._headroom_gates)


@pytest.mark.parametrize(
    ("density_val", "expected_level", "expected_name"),
    [
        (0.0, 0, "LOW"),
        (0.429999, 0, "LOW"),
        (0.43, 1, "MODERATE"),
        (0.719999, 1, "MODERATE"),
        (0.72, 2, "ELEVATED"),
        (1.079999, 2, "ELEVATED"),
        (1.08, 3, "HIGH"),
        (2.169999, 3, "HIGH"),
        (2.17, 4, "CRITICAL"),
        (3.999999, 4, "CRITICAL"),
        (4.0, 5, "SEVERE"),
        (6.5, 5, "SEVERE"),
    ],
)
def test_level_thresholds_exact_and_just_below(
    density_val: float,
    expected_level: int,
    expected_name: str,
) -> None:
    lvl = level_from_density(density_val)
    assert lvl == expected_level
    assert level_name(lvl) == expected_name


def test_invalid_level_and_negative_density_rejected() -> None:
    with pytest.raises(ValueError, match="density_pm2"):
        level_from_density(-0.01)
    with pytest.raises(ValueError, match="level"):
        level_name(-1)
    with pytest.raises(ValueError, match="level"):
        level_name(6)


def test_score_breakpoints_clamping_and_monotonicity() -> None:
    for d_val, expected_score in SCORE_BREAKPOINTS:
        assert score_from_density(d_val) == pytest.approx(expected_score)

    assert score_from_density(-1.5) == 0.0
    assert score_from_density(7.0) == 100.0
    assert score_from_density(0.215) == pytest.approx(10.0)
    assert score_from_density(4.5) == pytest.approx(95.0)

    grid = [i * 0.05 for i in range(0, 115)]
    scores = [score_from_density(d) for d in grid]
    for prev, curr in zip(scores, scores[1:]):
        assert curr >= prev
    for prev, curr in zip(scores[:100], scores[1:101]):
        assert curr > prev


def test_zero_or_negative_area_and_negative_count_rejected() -> None:
    with pytest.raises(ValueError, match="area_m2"):
        density(10, 0.0)
    with pytest.raises(ValueError, match="area_m2"):
        density(10, -25.0)
    with pytest.raises(ValueError, match="count"):
        density(-1, 50.0)

    bad_zone = SimpleNamespace(id="z_bad", name="Bad", area_m2=0.0)
    with pytest.raises(ValueError, match="area_m2"):
        assess_zone(bad_zone, count_now=10)  # type: ignore[arg-type]

    bad_zone_neg = SimpleNamespace(id="z_neg", name="Neg", area_m2=-10.0)
    with pytest.raises(ValueError, match="area_m2"):
        assess_zone(bad_zone_neg, count_now=10)  # type: ignore[arg-type]


def test_growth_and_acceleration_math() -> None:
    zone = _make_zone(area_m2=100.0)

    no_hist = assess_zone(zone, count_now=50, recent_counts=None, dt_seconds=10.0)
    assert no_hist.growth is None
    assert no_hist.acceleration is None
    assert no_hist.reasons

    one_hist = assess_zone(zone, count_now=50, recent_counts=[40], dt_seconds=10.0)
    assert one_hist.growth == pytest.approx(1.0)
    assert one_hist.acceleration is None

    # recent=[20, 32], now=50, dt=10 -> G_prev=1.2/s, G_now=1.8/s, A=0.06/s^2
    acc_pos = assess_zone(zone, count_now=50, recent_counts=[20, 32], dt_seconds=10.0)
    assert acc_pos.growth == pytest.approx(1.8)
    assert acc_pos.acceleration == pytest.approx(0.06)

    # negative growth & deceleration: recent=[60, 50], now=35, dt=5 -> G_prev=-2.0, G_now=-3.0, A=-0.2
    acc_neg = assess_zone(zone, count_now=35, recent_counts=[60, 50], dt_seconds=5.0)
    assert acc_neg.growth == pytest.approx(-3.0)
    assert acc_neg.acceleration == pytest.approx(-0.2)

    with pytest.raises(ValueError, match="dt_seconds"):
        assess_zone(zone, count_now=10, recent_counts=[5], dt_seconds=0.0)


def test_escalation_flag_true_and_false_cases() -> None:
    zone = _make_zone(area_m2=100.0)  # level 1 threshold = 43 persons (0.43 p/m2)

    # count_now=40 (LOW), G=0.1/s -> in 60s reaches 46 (0.46 p/m2 >= 0.43) -> True
    esc_true = assess_zone(
        zone,
        count_now=40,
        recent_counts=[39],
        dt_seconds=10.0,
        horizon_seconds=60.0,
    )
    assert esc_true.level_now == 0
    assert esc_true.escalation_flag is True
    assert any("Escalation" in r for r in esc_true.reasons)

    # count_now=40, G=0.1/s -> in 20s reaches 42 (0.42 < 0.43) -> False
    esc_short = assess_zone(
        zone,
        count_now=40,
        recent_counts=[39],
        dt_seconds=10.0,
        horizon_seconds=20.0,
    )
    assert esc_short.escalation_flag is False

    # Non-positive growth -> False
    esc_flat = assess_zone(
        zone,
        count_now=40,
        recent_counts=[40],
        dt_seconds=10.0,
        horizon_seconds=600.0,
    )
    assert esc_flat.escalation_flag is False

    # Already at max level 5 (SEVERE) -> False
    esc_max = assess_zone(
        zone,
        count_now=450,
        recent_counts=[420],
        dt_seconds=10.0,
        horizon_seconds=300.0,
    )
    assert esc_max.level_now == 5
    assert esc_max.escalation_flag is False


def test_point_forecast_drives_level_and_hi_only_in_reasons() -> None:
    zone = _make_zone(zone_id="z2", area_m2=100.0)
    # Current: 0.30 p/m2 (LOW=0). Point forecast: 0.85 p/m2 (ELEVATED=2).
    # Upper interval hi: 2.50 p/m2 (CRITICAL=4) -> must NOT drive level!
    fc = ForecastInput(point=85.0, lo=60.0, hi=250.0, horizon_seconds=900.0)

    assessment = assess_zone(zone, count_now=30.0, forecast=fc)
    assert assessment.level_now == 0
    assert assessment.level_forecast == 2
    assert assessment.level == 2
    assert assessment.density_forecast == pytest.approx(0.85)
    assert len(assessment.reasons) >= 2
    assert any("2.50 p/m2" in reason and "250.0" in reason for reason in assessment.reasons)


def test_assess_venue_uses_max_never_averages_away_critical_zone() -> None:
    venue = load_venue_config(DEFAULT_VENUE_CONFIG_PATH)
    # 5 zones low (~0.1 p/m2), 1 zone (z2, area 120) at CRITICAL (2.5 p/m2 -> 300 persons)
    counts = {z.id: z.area_m2 * 0.1 for z in venue.zones}
    counts["z2"] = 300.0

    summary = assess_venue(venue, counts_now=counts)
    assert summary.venue_level == 4
    assert summary.venue_level_name == "CRITICAL"
    assert summary.high_risk_zone_count == 1
    assert summary.reasons
    assert "z2" in summary.reasons[0]

    # Add a second high-risk zone at level 3 (z1, area 80 -> 96 persons = 1.2 p/m2)
    counts["z1"] = 96.0
    summary_two = assess_venue(venue, counts_now=counts)
    assert summary_two.venue_level == 4
    assert summary_two.high_risk_zone_count == 2


def test_recommendation_rules_r1_r2_r3_triggers_and_non_triggers() -> None:
    zone = _make_zone(zone_id="z2", area_m2=100.0)
    route = RouteOption(
        origin="g1",
        destination="d1",
        nodes=["g1", "j1", "j4", "j5", "d1"],
        edges=["e1", "e6", "e7", "e10"],
        length_m=87.0,
        max_level=1,
        reasons=["Avoids z2 via south atrium"],
    )
    fake_routing = _FakeRoutingProvider(
        routes_by_zone={"z2": [route]},
        crossing_by_zone={"z2": ["g1", "g3"]},
        headroom_gates=["g2", "g3"],  # g3 is crossing z2 so only g2 is clean target
    )

    # Case 1: Calm (level_now=0, level_forecast=2, no escalation) -> NO rules trigger
    calm = assess_zone(
        zone,
        count_now=20.0,
        forecast=ForecastInput(point=80.0, lo=60.0, hi=150.0, horizon_seconds=600.0),
    )
    assert recommend_for_zone(calm, fake_routing) == []

    # Case 2: R1 only (level_now=0, level_forecast=3, no escalation)
    r1_only = assess_zone(
        zone,
        count_now=20.0,
        forecast=ForecastInput(point=120.0, lo=95.0, hi=150.0, horizon_seconds=900.0),
    )
    recs_r1 = recommend_for_zone(r1_only, fake_routing)
    assert [r.type for r in recs_r1] == ["reroute"]
    rec1 = recs_r1[0]
    assert rec1.status == "proposed"
    assert rec1.routes == [route]
    assert rec1.horizon_seconds == 900.0
    assert rec1.forecast is not None and rec1.forecast.lo == 95.0 and rec1.forecast.hi == 150.0
    assert rec1.rationale and rec1.reasons

    # Case 3: R1 + R2 (level_now=0, level_forecast=4, no escalation)
    r1_r2 = assess_zone(
        zone,
        count_now=20.0,
        forecast=ForecastInput(point=240.0, lo=200.0, hi=290.0, horizon_seconds=900.0),
    )
    recs_r12 = recommend_for_zone(r1_r2, fake_routing)
    assert [r.type for r in recs_r12] == ["reroute", "restrict_entry"]
    rec2 = recs_r12[1]
    assert rec2.status == "proposed"
    assert rec2.affected_gates == ["g1", "g3"]
    assert rec2.target_gates == ["g2"]
    assert rec2.horizon_seconds == 900.0
    assert rec2.forecast is not None and rec2.forecast.hi == 290.0
    assert rec2.rationale and rec2.reasons

    # Case 4: R3 only via level_now >= 1 with no forecast (R1/R2 must NOT fire)
    r3_now = assess_zone(zone, count_now=50.0, forecast=None)
    recs_r3_now = recommend_for_zone(r3_now, fake_routing)
    assert [r.type for r in recs_r3_now] == ["monitor"]
    assert recs_r3_now[0].status == "proposed"
    assert recs_r3_now[0].rationale

    # Case 5: R3 via escalation_flag when level_now == 0
    r3_esc = assess_zone(
        zone,
        count_now=40.0,
        recent_counts=[39.0],
        dt_seconds=10.0,
        horizon_seconds=60.0,
    )
    assert r3_esc.level_now == 0 and r3_esc.escalation_flag is True
    recs_r3_esc = recommend_for_zone(r3_esc, fake_routing)
    assert [r.type for r in recs_r3_esc] == ["monitor"]
    assert recs_r3_esc[0].horizon_seconds == 60.0

    # Case 6: R1 does NOT trigger without forecast even when level_now >= 3
    high_now_no_fc = assess_zone(zone, count_now=150.0, forecast=None)
    assert [r.type for r in recommend_for_zone(high_now_no_fc, fake_routing)] == ["monitor"]


def test_generate_recommendations_across_venue() -> None:
    venue = load_venue_config(DEFAULT_VENUE_CONFIG_PATH)
    counts = {z.id: 10.0 for z in venue.zones}
    forecasts = {
        "z2": ForecastInput(point=300.0, lo=250.0, hi=360.0, horizon_seconds=600.0),
    }
    fake_routing = _FakeRoutingProvider(
        routes_by_zone={"z2": []},
        crossing_by_zone={"z2": ["g1"]},
        headroom_gates=["g2"],
    )
    venue_risk = assess_venue(venue, counts_now=counts, forecasts=forecasts)
    recs = generate_recommendations(venue_risk, fake_routing)
    assert [r.type for r in recs] == ["reroute", "restrict_entry"]
    assert all(r.status == "proposed" for r in recs)
    assert all(r.reasons and r.rationale for r in recs)
