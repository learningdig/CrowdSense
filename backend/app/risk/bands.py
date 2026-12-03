"""Fruin LoS density bands, safety overrides, and piecewise-linear risk score."""

from __future__ import annotations

LEVEL_NAMES: tuple[str, ...] = (
    "LOW",
    "MODERATE",
    "ELEVATED",
    "HIGH",
    "CRITICAL",
    "SEVERE",
)

# Lower-bound inclusive density thresholds (persons/m^2) for levels 1..5.
# Levels 0-3 follow Fruin walkway LoS A-E; levels 4-5 apply crowd-disaster overrides.
LEVEL_THRESHOLDS: tuple[float, ...] = (0.43, 0.72, 1.08, 2.17, 4.0)

SCORE_BREAKPOINTS: tuple[tuple[float, float], ...] = (
    (0.0, 0.0),
    (0.43, 20.0),
    (0.72, 35.0),
    (1.08, 50.0),
    (2.17, 75.0),
    (4.0, 90.0),
    (5.0, 100.0),
)


def density(count: float, area_m2: float) -> float:
    """Compute crowd density D = count / area_m2 in persons/m^2."""
    if area_m2 <= 0:
        raise ValueError(f"area_m2 must be > 0, got {area_m2}")
    if count < 0:
        raise ValueError(f"count must be >= 0, got {count}")
    return float(count) / float(area_m2)


def level_from_density(density_pm2: float) -> int:
    """Map density (persons/m^2) to risk level 0..5 with inclusive lower bounds."""
    if density_pm2 < 0:
        raise ValueError(f"density_pm2 must be >= 0, got {density_pm2}")
    level = 0
    for threshold in LEVEL_THRESHOLDS:
        if density_pm2 >= threshold:
            level += 1
        else:
            break
    return level


def level_name(level: int) -> str:
    """Return the canonical name for a risk level 0..5."""
    if not 0 <= level < len(LEVEL_NAMES):
        raise ValueError(f"level must be between 0 and {len(LEVEL_NAMES) - 1}, got {level}")
    return LEVEL_NAMES[level]


def next_level_threshold(level: int) -> float | None:
    """Return the density threshold required to reach level + 1, or None at level 5."""
    if not 0 <= level < len(LEVEL_NAMES):
        raise ValueError(f"level must be between 0 and {len(LEVEL_NAMES) - 1}, got {level}")
    if level >= len(LEVEL_THRESHOLDS):
        return None
    return LEVEL_THRESHOLDS[level]


def score_from_density(density_pm2: float) -> float:
    """Compute continuous 0-100 risk score via piecewise-linear interpolation."""
    if density_pm2 <= SCORE_BREAKPOINTS[0][0]:
        return 0.0
    if density_pm2 >= SCORE_BREAKPOINTS[-1][0]:
        return 100.0

    for (d0, s0), (d1, s1) in zip(SCORE_BREAKPOINTS, SCORE_BREAKPOINTS[1:]):
        if density_pm2 <= d1:
            ratio = (density_pm2 - d0) / (d1 - d0)
            return s0 + ratio * (s1 - s0)
    return 100.0
