"""Application settings and venue configuration loader."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from app.schemas.venue import VenueConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VENUE_CONFIG_PATH = REPO_ROOT / "configs" / "venue_demo.json"


class AppSettings(BaseModel):
    """Immutable application settings."""

    venue_config_path: Path = DEFAULT_VENUE_CONFIG_PATH
    database_url: str = f"sqlite:///{(REPO_ROOT / 'crowdsense.db').as_posix()}"


def load_venue_config(path: Path | str = DEFAULT_VENUE_CONFIG_PATH) -> VenueConfig:
    """Load and validate a venue configuration JSON file."""
    config_path = Path(path)
    raw_text = config_path.read_text(encoding="utf-8")
    return VenueConfig.model_validate_json(raw_text)
