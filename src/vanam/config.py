"""Per-project configuration (vanam.toml). Thresholds and gaps live here, never in code."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CONFIG_FILE = "vanam.toml"

DEFAULT_CONFIG_TEMPLATE = """\
# Vanam project configuration. Values marked [UNKNOWN] must be set with the division;
# Vanam gives them no silent default.

[project]
name = "{name}"
# Camera EXIF times carry no timezone; they are interpreted in this zone and stored as UTC.
timezone = "Asia/Kolkata"

[ingest]
image_extensions = [".jpg", ".jpeg", ".png"]
video_extensions = [".mp4", ".avi", ".mov", ".mts", ".m4v"]

[events]
# [UNKNOWN] Time gap (seconds) that separates detection events. Required before grouping.
# For development only, 300 is a placeholder; it is not a validated value.
# event_gap_seconds = 300

[model]
# "mock" | "stock" | "package:<path>". Mock outputs are fake and cannot be exported.
detector = "mock"
classifier = "mock"
"""


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    name: str
    timezone: str
    image_extensions: frozenset[str]
    video_extensions: frozenset[str]
    event_gap_seconds: int | None
    detector: str
    classifier: str

    def kind_for(self, path: str | Path) -> str | None:
        """'image', 'video', or None for unsupported file types."""
        ext = Path(path).suffix.lower()
        if ext in self.image_extensions:
            return "image"
        if ext in self.video_extensions:
            return "video"
        return None


def render_default_config(name: str) -> str:
    safe = name.replace("\\", "\\\\").replace('"', '\\"')
    return DEFAULT_CONFIG_TEMPLATE.format(name=safe)


def load_config(root: str | Path) -> Config:
    path = Path(root) / CONFIG_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ConfigError(f"{path} not found") from e
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} is not valid TOML: {e}") from e

    project = data.get("project", {})
    ingest = data.get("ingest", {})
    events = data.get("events", {})
    model = data.get("model", {})

    tz = project.get("timezone", "Asia/Kolkata")
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ConfigError(f"unknown timezone {tz!r} in {path}") from e

    gap = events.get("event_gap_seconds")
    if gap is not None and (not isinstance(gap, int) or gap <= 0):
        raise ConfigError("events.event_gap_seconds must be a positive integer")

    def _exts(key: str) -> frozenset[str]:
        values = ingest.get(key, [])
        return frozenset(v.lower() if v.startswith(".") else "." + v.lower() for v in values)

    return Config(
        name=str(project.get("name", "")),
        timezone=tz,
        image_extensions=_exts("image_extensions"),
        video_extensions=_exts("video_extensions"),
        event_gap_seconds=gap,
        detector=str(model.get("detector", "mock")),
        classifier=str(model.get("classifier", "mock")),
    )
