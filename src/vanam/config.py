"""Per-project configuration (vanam.toml). Thresholds and gaps live here, never in code."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date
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

[timestamps]
# How to read a video's container creation_time: "utc" (what the MP4 format specifies) or
# "local" (some cameras write local wall time). [RECOMMENDED] "utc"; check per camera model.
video_container_time = "utc"
# Capture dates before this are reported as implausible by 'vanam offset suggest' (a likely
# clock reset). Suggestions only; nothing is changed automatically. Placeholder value.
earliest_plausible = "2015-01-01"

[events]
# [UNKNOWN] Split rules for the learning loop (7A.5). Required before 'vanam splits',
# calibrate or dataset export. buffer_hours: events of one camera closer than this chain
# into one leakage group (set generously for bursts). seed: any fixed string, set once and
# never changed, or old groups can never be reproduced. The four fractions must sum to 1.
# [split]
# buffer_hours = 48
# seed = ""
# train = 0.6
# val = 0.15
# calibration = 0.15
# test_frozen = 0.1

# [UNKNOWN] Time gap (seconds) that separates detection events. Required before grouping.
# For development only, 300 is a placeholder; it is not a validated value.
# event_gap_seconds = 300

[acceptance]
# All thresholds and the frame interval in this file are DEVELOPMENT PLACEHOLDERS, not
# validated values. The pipeline commands that use them refuse to run until you explicitly
# acknowledge that by setting this to true (fine for demos and tests). Real use must wait for
# Phase 0 calibration to replace the placeholder values.
placeholder_thresholds_accepted = false

[fusion]
# Confidence at which a person/vehicle detection flags an event for protection review.
# Development placeholder, not validated: set from Phase 0 calibration on real footage.
protection_conf = 0.2
# Minimum score-weighted evidence for a label to be written as an event suggestion.
# Development placeholder, not validated: set from Phase 0 calibration on real footage.
suggest_min_score = 0.2
# Fusion rule: "fuse_v1" (default: summed detector x classifier score) or "fuse_v2" (mean
# log-probability over the event's crops, D-058). temperature and abstain_below work with
# fuse_v2 only; fit them with scripts/research_eval.py on labelled bursts, never guess.
# rule = "fuse_v1"
# temperature = 1.0
# abstain_below = 0.6

[review]
# A suggestion shows the "confident" band when its label is a species (not a family, order or
# blank) and its model score and its lead over the runner-up both reach these limits; otherwise
# it shows "needs a careful look". Only a presentation hint: every event still goes to a
# person. Development placeholders chosen on a public proxy set, not validated for your cameras.
confident_score = 0.60
confident_margin = 0.60

[archive]
# Frames whose detector finds nothing above this confidence are archivable.
# Development placeholder, not validated: calibrate per division in Phase 0 (vanam calibrate).
empty_max_conf = 0.1
# Auto-archive stays DISABLED until a local calibration file exists in calibration/ AND a
# range officer sets this true. Safety default from the spec: never enable on a guess.
enabled = false
# Frames per audit sample (vanam audit-sample).
audit_sample_size = 30

[video]
# Seconds between extracted frames; the first and last frame are always included.
# Development placeholder, not validated: set from Phase 0 tests on real clips.
frame_interval_seconds = 1.0

[model]
# "stock" (default: the real MegaDetector + SpeciesNet) | "package:<path>" | "mock" (fake
# outputs for tests; cannot be exported). Weights come from 'vanam models fetch'.
detector = "stock"
classifier = "stock"
# Geographic filter applied to the species result (SpeciesNet's geofence): ISO 3166-1
# alpha-3 country code; admin1 is optional and must be exactly 2 characters (US state code).
country = "IND"
# admin1 = "CA"
# What the species model sees: "frame" classifies the whole photo once and gives that label
# to the photo's animal detections (what the published model was trained on, D-180); "crop"
# classifies each detector box (the earlier behaviour). Results of the two are kept apart.
classify_input = "frame"
# Optional: when the species answer is a coarse taxon (a family such as "cervidae family"), also
# offer the local species it contains as suggestions for the reviewer. "off" (default) or
# "suggest". Never changes the model's own label or score (D-200).
# local_species = "off"
# Detections below this score are not sent to the classifier. Development placeholder, not
# validated: set from Phase 0 calibration data.
classify_min_conf = 0.1
# Empty-frame rule (D-190, D-220): "off" (default) or "on". On, a photo whose animal boxes are all
# weak (below empty_alarm_conf), or whose best box is below empty_blank_max_conf while the whole-
# frame classifier says blank at empty_blank_score or more, is marked "model says empty": it
# leaves the default review queue and the animal-event counts, and stays one click away under
# "Model says empty". Photos with a person or vehicle are never marked. Needs classify_input =
# "frame" and real (non-mock) models. Chosen on a public proxy set, not validated on your cameras.
empty_rule = "off"
# empty_alarm_conf = 0.4
# empty_blank_score = 0.9
# empty_blank_max_conf = 0.7
# Stock model weights. Absent means the per-user folder that 'vanam models fetch' fills
# (set VANAM_WEIGHTS_DIR to move it). Set these only to use files from somewhere else;
# project-relative. A missing file stops analysis; it never swaps in another model.
# stock_detector_weights = "weights/MDV6-apa-rtdetr-e.pth"
# stock_classifier_dir = "weights/speciesnet"
# Where the stock models run: "cpu" (default), "cuda" (an NVIDIA GPU; refused if absent) or
# "auto" (cuda when available, else cpu). Results match across devices; only speed changes.
# device = "cpu"
# Optional speedup: send at most this many animal boxes per frame (highest detector score
# first) to the classifier. Absent means every box at or above classify_min_conf. Not
# validated for accuracy; see docs/MEASURE.md before turning it on.
# max_crops_per_frame = 2
# Optional speedup: classify only the best N animal boxes of each burst (stills from one
# camera within crop_burst_window_seconds of each other, or the frames of one video), highest
# detector score first. Other boxes keep their detections but get no species. Measured on
# 150 Caltech bursts (US data): best 2 per burst was about 9x faster with no species accuracy
# lost. Not validated on your own cameras; see docs/MEASURE.md before turning it on.
# max_crops_per_burst = 2
# crop_burst_window_seconds = 10

[analysis]
# Detect once per static burst: a follow-up frame in the same burst that is nearly
# identical to the last frame sent to the detector reuses that frame's detections (and
# classifications) instead of running the models again. Off by default.
# Development placeholder values, not validated: confirm with scripts/burst_gate_eval.py on
# your own footage before turning it on.
reuse_gate = false
reuse_tile_z = 1.0
reuse_max_change = 0.02
reuse_window_seconds = 10

[app]
# [UNKNOWN] When 'vanam serve' ends a session: after this many minutes without activity, and
# this many hours after sign-in even if it is in use. Both are required before 'vanam serve'
# starts. For development only, 30 and 12 are placeholders; they are not validated values.
# session_idle_minutes = 30
# session_max_hours = 12
# Folders the web app may import cards from: absolute paths, subfolders included. Absent or
# empty means importing a folder from the web app is off. List a card reader's drive to import
# straight from cards. The line below is an EXAMPLE, not a default.
# import_roots = ["E:\\\\", "D:\\\\CameraCards"]
# Folders the web app may write a second copy of the photos to: absolute paths, on another disk
# than the project. Each folder and its direct child folders are offered. Absent or empty means
# no second copy from the web app. The line below is an EXAMPLE, not a default.
# backup_roots = ["F:\\\\VanamBackup"]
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
    frame_interval_seconds: float | None
    placeholder_thresholds_accepted: bool
    archive_empty_max_conf: float | None
    archive_enabled: bool
    audit_sample_size: int
    protection_conf: float | None
    suggest_min_score: float | None
    video_container_time: str
    earliest_plausible: date
    detector: str
    classifier: str
    country: str
    admin1: str | None
    classify_min_conf: float | None
    stock_detector_weights: str | None
    stock_classifier_dir: str | None
    device: str
    max_crops_per_frame: int | None
    max_crops_per_burst: int | None
    crop_burst_window_seconds: float | None
    split_buffer_hours: float | None
    split_seed: str | None
    split_train: float | None
    split_val: float | None
    split_calibration: float | None
    split_test_frozen: float | None
    reuse_gate: bool = False
    reuse_tile_z: float | None = None
    reuse_max_change: float | None = None
    reuse_window_seconds: float | None = None
    fusion_rule: str = "fuse_v1"
    fusion_temperature: float | None = None
    fusion_abstain_below: float | None = None
    session_idle_minutes: int | None = None
    session_max_hours: int | None = None
    import_roots: tuple[Path, ...] = ()
    backup_roots: tuple[Path, ...] = ()
    classify_input: str = "crop"
    local_species: str = "off"
    confident_score: float = 0.60
    confident_margin: float = 0.60
    empty_rule: str = "off"
    empty_alarm_conf: float = 0.4
    empty_blank_score: float = 0.9
    empty_blank_max_conf: float = 0.7

    def kind_for(self, path: str | Path) -> str | None:
        """'image', 'video', or None for unsupported file types."""
        ext = Path(path).suffix.lower()
        if ext in self.image_extensions:
            return "image"
        if ext in self.video_extensions:
            return "video"
        return None


def render_default_config(name: str, *, mock: bool = False) -> str:
    safe = name.replace("\\", "\\\\").replace('"', '\\"')
    text = DEFAULT_CONFIG_TEMPLATE.format(name=safe)
    if mock:
        text = text.replace('detector = "stock"', 'detector = "mock"', 1)
        text = text.replace('classifier = "stock"', 'classifier = "mock"', 1)
    return text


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
    times = data.get("timestamps", {})
    model = data.get("model", {})

    tz = project.get("timezone", "Asia/Kolkata")
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ConfigError(f"unknown timezone {tz!r} in {path}") from e

    video = data.get("video", {})
    interval = video.get("frame_interval_seconds")
    if interval is not None and (not isinstance(interval, int | float)
                                 or not 0 < float(interval) <= 60):
        raise ConfigError("video.frame_interval_seconds must be a number in (0, 60]")

    gap = events.get("event_gap_seconds")
    if gap is not None and (not isinstance(gap, int) or gap <= 0):
        raise ConfigError("events.event_gap_seconds must be a positive integer")

    container = times.get("video_container_time", "utc")
    if container not in ("utc", "local"):
        raise ConfigError('timestamps.video_container_time must be "utc" or "local"')
    try:
        earliest = date.fromisoformat(str(times.get("earliest_plausible", "2015-01-01")))
    except ValueError as e:
        raise ConfigError("timestamps.earliest_plausible must be a YYYY-MM-DD date") from e

    archive = data.get("archive", {})
    empty_max = archive.get("empty_max_conf")
    if empty_max is not None and (not isinstance(empty_max, int | float)
                                  or not 0.0 <= float(empty_max) <= 1.0):
        raise ConfigError("archive.empty_max_conf must be a number between 0 and 1")
    arch_enabled = archive.get("enabled", False)
    if not isinstance(arch_enabled, bool):
        raise ConfigError("archive.enabled must be true or false")
    sample_size = archive.get("audit_sample_size", 30)
    if not isinstance(sample_size, int) or not 1 <= sample_size <= 10000:
        raise ConfigError("archive.audit_sample_size must be an integer in [1, 10000]")

    acceptance = data.get("acceptance", {})
    accepted = acceptance.get("placeholder_thresholds_accepted", False)
    if not isinstance(accepted, bool):
        raise ConfigError("acceptance.placeholder_thresholds_accepted must be true or false")

    fusion = data.get("fusion", {})
    for key in ("protection_conf", "suggest_min_score"):
        val = fusion.get(key)
        if val is not None and (not isinstance(val, int | float)
                                or not 0.0 <= float(val) <= 1.0):
            raise ConfigError(f"fusion.{key} must be a number between 0 and 1")
    fusion_rule = fusion.get("rule", "fuse_v1")
    if fusion_rule not in ("fuse_v1", "fuse_v2"):
        raise ConfigError('fusion.rule must be "fuse_v1" or "fuse_v2"')
    temperature = fusion.get("temperature")
    if temperature is not None and (isinstance(temperature, bool)
                                    or not isinstance(temperature, int | float)
                                    or not 0.05 <= float(temperature) <= 20.0):
        raise ConfigError("fusion.temperature must be a number between 0.05 and 20")
    abstain_below = fusion.get("abstain_below")
    if abstain_below is not None and (isinstance(abstain_below, bool)
                                      or not isinstance(abstain_below, int | float)
                                      or not 0.0 < float(abstain_below) <= 1.0):
        raise ConfigError("fusion.abstain_below must be a number greater than 0, at most 1")
    if fusion_rule == "fuse_v1" and (temperature is not None or abstain_below is not None):
        raise ConfigError('fusion.temperature and fusion.abstain_below need fusion.rule = '
                          '"fuse_v2"; fuse_v1 would silently ignore them')

    review = data.get("review", {})
    band_limits: dict[str, float] = {}
    for key, default in (("confident_score", 0.60), ("confident_margin", 0.60)):
        val = review.get(key, default)
        if (isinstance(val, bool) or not isinstance(val, int | float)
                or not 0.0 <= float(val) <= 1.0):
            raise ConfigError(f"review.{key} must be a number between 0 and 1")
        band_limits[key] = float(val)

    split = data.get("split", {})
    split_fractions: dict[str, float | None] = {}
    for key in ("train", "val", "calibration", "test_frozen"):
        val = split.get(key)
        if val is not None and (not isinstance(val, int | float)
                                or not 0.0 <= float(val) <= 1.0):
            raise ConfigError(f"split.{key} must be a number between 0 and 1")
        split_fractions[key] = None if val is None else float(val)
    buffer_hours = split.get("buffer_hours")
    if buffer_hours is not None and (not isinstance(buffer_hours, int | float)
                                     or float(buffer_hours) <= 0):
        raise ConfigError("split.buffer_hours must be a positive number")
    seed = split.get("seed")
    if seed is not None and not isinstance(seed, str):
        raise ConfigError("split.seed must be a string")

    min_conf = model.get("classify_min_conf")
    if min_conf is not None and (not isinstance(min_conf, int | float)
                                 or not 0.0 <= float(min_conf) <= 1.0):
        raise ConfigError("model.classify_min_conf must be a number between 0 and 1")
    for key in ("stock_detector_weights", "stock_classifier_dir"):
        val = model.get(key)
        if val is not None and not isinstance(val, str):
            raise ConfigError(f"model.{key} must be a path string")
    device = model.get("device", "cpu")
    if device not in ("cpu", "cuda", "auto"):
        raise ConfigError('model.device must be "cpu", "cuda" or "auto"')
    classify_input = model.get("classify_input", "crop")
    if classify_input not in ("frame", "crop"):
        raise ConfigError('model.classify_input must be "frame" or "crop"')
    local_species = model.get("local_species", "off")
    if local_species not in ("off", "suggest"):
        raise ConfigError('model.local_species must be "off" or "suggest"')
    empty_rule = model.get("empty_rule", "off")
    if empty_rule not in ("off", "on"):
        raise ConfigError('model.empty_rule must be "off" or "on"')
    empty_vals: dict[str, float] = {}
    for key, default in (("empty_alarm_conf", 0.4), ("empty_blank_score", 0.9),
                         ("empty_blank_max_conf", 0.7)):
        val = model.get(key, default)
        if isinstance(val, bool) or not isinstance(val, int | float) or not 0.0 <= val <= 1.0:
            raise ConfigError(f"model.{key} must be a number between 0 and 1")
        empty_vals[key] = float(val)
    if empty_rule == "on" and classify_input != "frame":
        raise ConfigError('model.empty_rule = "on" needs model.classify_input = "frame" '
                          "(the rule reads the whole-frame classifier answer)")
    admin1 = model.get("admin1")
    if admin1 is not None and (not isinstance(admin1, str) or len(admin1) != 2):
        raise ConfigError(
            "model.admin1 must be exactly 2 characters (for example a US state code such as "
            f'"CA"), got {admin1!r}; remove it to filter by country only')
    max_crops = model.get("max_crops_per_frame")
    if max_crops is not None and (isinstance(max_crops, bool) or not isinstance(max_crops, int)
                                  or max_crops < 1):
        raise ConfigError("model.max_crops_per_frame must be a whole number of 1 or more")
    burst_cap = model.get("max_crops_per_burst")
    if burst_cap is not None and (isinstance(burst_cap, bool) or not isinstance(burst_cap, int)
                                  or burst_cap < 1):
        raise ConfigError("model.max_crops_per_burst must be a whole number of 1 or more")
    burst_win = model.get("crop_burst_window_seconds")
    if burst_win is not None and (isinstance(burst_win, bool)
                                  or not isinstance(burst_win, int | float)
                                  or not float(burst_win) > 0):
        raise ConfigError("model.crop_burst_window_seconds must be a number greater than 0")
    if burst_cap is not None and burst_win is None:
        burst_win = 10.0

    analysis = data.get("analysis", {})
    reuse_gate = analysis.get("reuse_gate", False)
    if not isinstance(reuse_gate, bool):
        raise ConfigError("analysis.reuse_gate must be true or false")
    tile_z = analysis.get("reuse_tile_z")
    if tile_z is not None and (isinstance(tile_z, bool) or not isinstance(tile_z, int | float)
                               or not float(tile_z) > 0):
        raise ConfigError("analysis.reuse_tile_z must be a number greater than 0")
    max_change = analysis.get("reuse_max_change")
    if max_change is not None and (isinstance(max_change, bool)
                                   or not isinstance(max_change, int | float)
                                   or not 0.0 <= float(max_change) <= 1.0):
        raise ConfigError("analysis.reuse_max_change must be a number between 0 and 1")
    window = analysis.get("reuse_window_seconds")
    if window is not None and (isinstance(window, bool) or not isinstance(window, int | float)
                               or not float(window) > 0):
        raise ConfigError("analysis.reuse_window_seconds must be a number greater than 0")
    if reuse_gate:
        missing = [k for k, v in (("reuse_tile_z", tile_z), ("reuse_max_change", max_change),
                                  ("reuse_window_seconds", window)) if v is None]
        if missing:
            raise ConfigError("analysis.reuse_gate = true needs " + ", ".join(
                f"analysis.{k}" for k in missing) + " (no silent default; see the template)")

    web = data.get("app", {})

    def _positive(key: str) -> int | None:
        value = web.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)
                                  or value <= 0):
            raise ConfigError(f"app.{key} must be a whole number of 1 or more")
        return value

    def _roots(key: str) -> tuple[Path, ...]:
        roots = web.get(key, [])
        if not isinstance(roots, list) or not all(
                isinstance(r, str) and "\0" not in r and Path(r).is_absolute() for r in roots):
            raise ConfigError(f"app.{key} must be a list of absolute folder paths")
        return tuple(Path(r) for r in roots)

    def _exts(key: str) -> frozenset[str]:
        values = ingest.get(key, [])
        return frozenset(v.lower() if v.startswith(".") else "." + v.lower() for v in values)

    return Config(
        name=str(project.get("name", "")),
        timezone=tz,
        image_extensions=_exts("image_extensions"),
        video_extensions=_exts("video_extensions"),
        event_gap_seconds=gap,
        frame_interval_seconds=None if interval is None else float(interval),
        placeholder_thresholds_accepted=accepted,
        archive_empty_max_conf=None if empty_max is None else float(empty_max),
        archive_enabled=arch_enabled,
        audit_sample_size=sample_size,
        protection_conf=None if fusion.get("protection_conf") is None
        else float(fusion.get("protection_conf")),
        suggest_min_score=None if fusion.get("suggest_min_score") is None
        else float(fusion.get("suggest_min_score")),
        video_container_time=container,
        earliest_plausible=earliest,
        detector=str(model.get("detector", "stock")),
        classifier=str(model.get("classifier", "stock")),
        country=str(model.get("country", "IND")),
        split_buffer_hours=None if buffer_hours is None else float(buffer_hours),
        split_seed=seed,
        split_train=split_fractions["train"],
        split_val=split_fractions["val"],
        split_calibration=split_fractions["calibration"],
        split_test_frozen=split_fractions["test_frozen"],
        admin1=admin1,
        classify_min_conf=None if min_conf is None else float(min_conf),
        stock_detector_weights=model.get("stock_detector_weights"),
        stock_classifier_dir=model.get("stock_classifier_dir"),
        device=device,
        classify_input=classify_input,
        local_species=local_species,
        confident_score=band_limits["confident_score"],
        confident_margin=band_limits["confident_margin"],
        empty_rule=str(empty_rule),
        empty_alarm_conf=empty_vals["empty_alarm_conf"],
        empty_blank_score=empty_vals["empty_blank_score"],
        empty_blank_max_conf=empty_vals["empty_blank_max_conf"],
        max_crops_per_frame=max_crops,
        max_crops_per_burst=burst_cap,
        crop_burst_window_seconds=None if burst_win is None else float(burst_win),
        reuse_gate=reuse_gate,
        reuse_tile_z=None if tile_z is None else float(tile_z),
        reuse_max_change=None if max_change is None else float(max_change),
        reuse_window_seconds=None if window is None else window,
        fusion_rule=fusion_rule,
        fusion_temperature=None if temperature is None else float(temperature),
        fusion_abstain_below=None if abstain_below is None else float(abstain_below),
        session_idle_minutes=_positive("session_idle_minutes"),
        session_max_hours=_positive("session_max_hours"),
        import_roots=_roots("import_roots"),
        backup_roots=_roots("backup_roots"),
    )
