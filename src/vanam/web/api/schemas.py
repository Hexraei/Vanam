"""Response and request models of the Home, notices and import-action routes.

The web app's types are generated from these, so a changed field here is a changed contract.
Nothing here holds a project path, a stored file's path or the text of an exception. The one path
shown is SourceOut.display_path: a folder the project's own settings offer.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints


# Length limits on free text a person types (D-162): a longer value answers 422.
MAX_LABEL = 200
MAX_LABELS = 50


class Refusal(BaseModel):
    """A refused request: `detail` as on every other route, and a fixed `code` to act on."""

    detail: str
    code: str


def refuse(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail, "code": code}, status_code=status)


def refusals(*codes: int) -> dict[int | str, dict[str, Any]]:
    """The refusals of a route, for its OpenAPI description."""
    return {c: {"model": Refusal} for c in codes}


# --- notices ---------------------------------------------------------------------------------

class Notice(BaseModel):
    kind: Literal["partial_batch", "mock_run", "no_verified_copy", "verify_problems"]
    severity: Literal["warning", "info"]
    count: int


# --- Home. Every count is of detection events, never of animals. -----------------------------

class Totals(BaseModel):
    events: int | None
    events_time_unknown: int | None
    species_labels: int | None
    cameras_with_photos: int
    cameras_registered: int


class SpeciesRow(BaseModel):
    label: str
    scientific_name: str | None
    last_location: str | None
    last_seen_local: str | None
    time_quality: str
    events: int


class DayOut(BaseModel):
    date: date
    weekday: str
    events: int | None


class WeekOut(BaseModel):
    iso_week: str
    label: str
    total_events: int | None
    days: list[DayOut]


class CameraPoint(BaseModel):
    id: int
    code: str
    name: str | None
    lat: float | None
    lon: float | None
    last_photo_local: str | None
    time_quality: str | None
    band: Literal["day", "week", "older", "unknown", "none"]


class LatestPhoto(BaseModel):
    camera_code: str
    camera_name: str | None
    last_photo_local: str
    time_quality: str


class HomeOut(BaseModel):
    day: date | None
    events_available: bool
    totals: Totals
    species: list[SpeciesRow]
    week: WeekOut
    cameras: list[CameraPoint]
    latest_photos: list[LatestPhoto]


# --- one import and its actions --------------------------------------------------------------

ImportState = Literal["none", "running", "complete", "partial", "interrupted", "failed"]
ImportKind = Literal["import", "backup", "recheck"]
ImportPhase = Literal["scanning", "copying", "second_copy", "checking", "done"]
TimeQuality = Literal["exif", "container", "fs_fallback", "unknown"]
ProblemState = Literal["copy_failed", "hash_mismatch", "source_changed", "source_unreadable",
                       "skipped_type"]


class Problem(BaseModel):
    state: ProblemState
    code: str  # the state, or something more exact, for example disk_full
    relpath: str  # relative to the card, never a project path


class SecondCopy(BaseModel):
    verified: int
    total: int
    target_label: str | None
    # Why verified < total: not_requested | stopped | target_gone | target_link | target_full |
    # target_overlaps | copy_failed. Null while a copy is under way and when all are verified.
    skipped_reason: str | None


class SecondCopySummary(BaseModel):
    """One line per import in the history list: no reason, no target."""
    state: Literal["none", "partial", "complete"]
    verified: int
    total: int


class ImportListItem(BaseModel):
    """Only the fields the list adds or the History screen needs are typed; the rest of the
    job view passes through unchanged."""
    model_config = ConfigDict(extra="allow")
    id: int
    batch_id: int | None
    second_copy: SecondCopySummary


class ImportList(BaseModel):
    jobs: list[ImportListItem]


class CrossCamera(BaseModel):
    relpath: str
    camera: str  # the camera that already has the same content


class TimeQualitySummary(BaseModel):
    counts: dict[TimeQuality, int]


class RecheckSummary(BaseModel):
    checked: int
    problems: int
    at: str  # UTC ISO


class ImportStatus(BaseModel):
    batch_id: int | None
    status: ImportState
    kind: ImportKind | None
    phase: ImportPhase | None
    stopping: bool
    counts_by_state: dict[str, int]
    done: int
    total: int  # without skipped_type
    scanning: bool
    found_so_far: int
    current_file: str | None  # relative to the card
    problems: list[Problem] = Field(max_length=200)
    problems_total: int
    second_copy: SecondCopy
    cross_camera: list[CrossCamera]
    time_quality: TimeQualitySummary
    needs_acknowledgement: bool
    recheck: RecheckSummary | None
    empty: bool
    source_label: str | None
    camera: str | None
    started_at: str | None
    finished_at: str | None
    last_error_code: str | None  # stopped | server_stopped | card_removed | unexpected | null
    source_id: str | None = None  # always null: imports here are started by folder, not by id
    can_stop: bool | None = None


class StartedOut(BaseModel):
    kind: ImportKind
    batch_id: int | None
    job_id: int | None


class SourceOut(BaseModel):
    id: str
    label: str
    display_path: str
    kind: Literal["removable", "folder"]


class BackupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a `path` field is a 422

    backup_id: str = Field(min_length=1, max_length=200)


class AckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                             max_length=500)]


# --- review: history and queue counts --------------------------------------------------------

class HistoryItem(BaseModel):
    id: int
    kind: Literal["accept", "reject", "correct", "skip", "mark_empty", "restore_from_archive",
                  "undo", "second_review"]
    at: str  # UTC ISO
    by: str  # the person's name in the app, never a login id or a path
    labels: list[str]
    rejected: list[str]
    note: str | None
    undone: bool  # a later undo took this one back
    undoes_id: int | None  # for kind "undo": the action it took back
    agrees: bool | None = None  # for kind "second_review": agrees with the first reviewer


class HistoryOut(BaseModel):
    items: list[HistoryItem]


class QueueCounts(BaseModel):
    """Events by state, for this role (and camera). `restricted_waiting` is null unless the role
    may see restricted events: a number for anyone else would show what the queue hides."""

    pending: int
    skipped: int
    needs_label: int
    decided: int
    second_review: int
    restricted_waiting: int | None
