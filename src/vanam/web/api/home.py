"""GET /api/home: the overview on the Home screen (read-only, D-122).

What is counted: detection events of the active grouping run whose photos all come from finished
or acknowledged imports (D-075). The latest human decision comes before the model's label (D-074);
an event marked empty, or archived as empty, is not a detection event. Counts are of detection
events, never of animals.

A ranger's answer holds nothing from events with people or vehicles: no count, no row, and no
photo time, because the time of a hidden photo would point at it (D-065, D-066).
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vanam.batches import EVENT_REPORTABLE_SQL
from vanam.empty_frames import model_empty_sql
from vanam.review import LATEST_DECISION_ID_SQL, RESTRICTED_SQL, may_view_restricted
from vanam.species import canonical_key, label_view
from vanam.web.api.deps import require_user, web_of
from vanam.web.api.schemas import (
    CameraPoint,
    DayOut,
    HomeOut,
    LatestPhoto,
    SpeciesRow,
    Totals,
    WeekOut,
    refusals,
    refuse,
)

router = APIRouter()

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_WEEK_RE = re.compile(r"\d{4}-W\d{2}", re.ASCII)
_QUALITY = ("exif", "container", "fs_fallback", "unknown")  # best to worst
_FUTURE_SLACK = timedelta(minutes=5)
_TIME = "COALESCE(c.captured_corrected_utc, c.captured_utc)"
_NO_SPECIES = {"blank"}
# An event can be known to show a person or vehicle by its label alone: the detector missed them,
# and a reviewer (or the classifier) named them.
_RESTRICTED_LABELS = {"homo sapiens", "homo", "human", "person", "vehicle"}


@dataclass(frozen=True)
class Event:
    id: int
    start: datetime
    local: datetime
    location: str | None
    labels: tuple[str, ...]


def clock() -> datetime:
    """Current time; replaced in tests."""
    return datetime.now(UTC)


def parse_utc(text: str | None) -> datetime | None:
    """Stored UTC ISO text as an aware datetime; None when absent or unusable."""
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except (ValueError, TypeError, OverflowError):
        return None


def to_local(dt: datetime, tz: ZoneInfo) -> datetime | None:
    try:
        return dt.astimezone(tz)
    except (ValueError, OverflowError):
        return None


def usable(text: str | None, tz: ZoneInfo, now: datetime) -> tuple[datetime, datetime] | None:
    """(UTC, local) of a stored time. A time in the future is a wrong camera clock, so it counts
    as no usable time."""
    when = parse_utc(text)
    if when is None or when - now > _FUTURE_SLACK:
        return None
    local = to_local(when, tz)
    return None if local is None else (when, local)


def parse_week(value: str) -> date | None:
    """Monday of the ISO week 'YYYY-Www', or None when malformed or out of range."""
    try:
        if not _WEEK_RE.fullmatch(value):
            return None
        monday = datetime.strptime(f"{value}-1", "%G-W%V-%u").date()
        monday + timedelta(days=6)  # noqa: B018 - overflow check
        return monday
    except (ValueError, OverflowError):
        return None


def hidden_captures(conn: sqlite3.Connection) -> set[int]:
    """Photos a ranger is not told about: restricted ones, and all photos of an event with a
    person or vehicle, in any grouping run."""
    return {r[0] for r in conn.execute(
        "SELECT id FROM capture WHERE restricted = 1 UNION "
        "SELECT ec.capture_id FROM event_capture ec JOIN event e ON e.id = ec.event_id "
        "WHERE e.has_person OR e.has_vehicle UNION "
        "SELECT mate.capture_id FROM capture c JOIN event_capture ec ON ec.capture_id = c.id "
        "JOIN event_capture mate ON mate.event_id = ec.event_id WHERE c.restricted = 1")}


def pick_day(conn: sqlite3.Connection, tz: ZoneInfo, now: datetime,
             hidden: set[int]) -> date | None:
    """Local date of the newest photo whose own clock gave a usable time. One sorted cursor read
    lazily, so many future or unreadable times stay cheap."""
    for r in conn.execute(
            f"SELECT c.id, {_TIME} AS t FROM capture c WHERE c.timestamp_quality IN "
            f"('exif','container') AND {_TIME} IS NOT NULL ORDER BY t DESC"):
        found = None if r[0] in hidden else usable(r[1], tz, now)
        if found is not None:
            return found[1].date()
    return None


def read_events(conn: sqlite3.Connection, tz: ZoneInfo, now: datetime,
                show_restricted: bool, empty_sql: str = "0") -> tuple[list[Event], int]:
    """(events with a usable time, number without one). A fixed number of statements.
    empty_sql: events the empty-frame rule marked empty are not detection events here; they
    are counted on their own (D-220)."""
    hide = "" if show_restricted else f"AND NOT {RESTRICTED_SQL}"
    hide += f" AND NOT {empty_sql}"
    rows = conn.execute(
        f"""SELECT e.id, e.start_utc, e.time_unknown, COALESCE(cam.name, cam.code) AS location,
              {LATEST_DECISION_ID_SQL} AS decision_id,
              (SELECT s.label FROM event_suggestion s WHERE s.event_id = e.id AND s.rank = 1
               ORDER BY s.model_run_id DESC, s.fused_score DESC, s.id LIMIT 1) AS suggested
            FROM event e JOIN grouping_run g ON g.id = e.grouping_run_id AND g.status = 'active'
            LEFT JOIN camera cam ON cam.id = e.camera_id
            WHERE e.review_state <> 'archived_auto' AND {EVENT_REPORTABLE_SQL} {hide}""").fetchall()
    actions = dict(conn.execute(
        "SELECT id, action FROM review_action WHERE action IN ('reject', 'mark_empty')").fetchall())
    named: dict[int, list[str]] = {}
    for action_id, label in conn.execute(
            "SELECT eo.review_action_id, COALESCE(sp.scientific_name, sp.common_en, "
            "eo.free_text_label) FROM event_observation eo "
            "LEFT JOIN species sp ON sp.id = eo.species_id ORDER BY eo.id"):
        if label:
            named.setdefault(action_id, []).append(label)

    events, undated = [], 0
    for r in rows:
        decision = r["decision_id"]
        if decision is None:
            labels = [r["suggested"]] if r["suggested"] else []
        elif actions.get(decision) == "mark_empty":
            continue
        else:
            labels = [] if actions.get(decision) == "reject" else named.get(decision, [])
        by_key = {canonical_key(label): label for label in reversed(labels)}
        if not show_restricted and _RESTRICTED_LABELS & set(by_key):
            continue
        times = None if r["time_unknown"] else usable(r["start_utc"], tz, now)
        if times is None:
            undated += 1
            continue
        events.append(Event(r["id"], *times, r["location"], tuple(
            label for key, label in by_key.items() if key not in _NO_SPECIES)))
    return events, undated


def model_empty_events(conn: sqlite3.Connection, empty_sql: str) -> int:
    """Events of the active run the empty-frame rule marks empty (never restricted ones)."""
    if empty_sql == "0":
        return 0
    return int(conn.execute(
        f"""SELECT count(*) FROM event e JOIN grouping_run g ON g.id = e.grouping_run_id
              AND g.status = 'active'
            WHERE e.review_state <> 'archived_auto' AND {EVENT_REPORTABLE_SQL}
              AND {empty_sql}""").fetchone()[0])


def species_rows(conn: sqlite3.Connection, events: list[Event]) -> list[SpeciesRow]:
    """One row per species label; an event with two species counts once for each."""
    by_key: dict[str, list[tuple[Event, str]]] = {}
    for ev in events:
        for label in ev.labels:
            by_key.setdefault(canonical_key(label), []).append((ev, label))
    last = {key: max(found, key=lambda pair: pair[0].start) for key, found in by_key.items()}
    # The time quality shown is that of the worst photo in the event.
    worst = dict(conn.execute(
        "SELECT ec.event_id, max(CASE c.timestamp_quality WHEN 'exif' THEN 0 WHEN 'container' "
        "THEN 1 WHEN 'fs_fallback' THEN 2 ELSE 3 END) FROM event_capture ec "
        "JOIN capture c ON c.id = ec.capture_id WHERE ec.event_id IN "
        "(SELECT value FROM json_each(?)) GROUP BY ec.event_id",
        (json.dumps([ev.id for ev, _ in last.values()]),)).fetchall())
    rows = []
    for key, (ev, label) in last.items():
        view = label_view(conn, label, "en")
        rows.append(SpeciesRow(
            label=view.common or (key if ";" in label else label),
            scientific_name=view.scientific, last_location=ev.location,
            last_seen_local=ev.local.isoformat(timespec="seconds"),
            time_quality=_QUALITY[worst.get(ev.id, 3)], events=len(by_key[key])))
    return sorted(rows, key=lambda r: (-r.events, r.label))


def camera_points(conn: sqlite3.Connection, tz: ZoneInfo, now: datetime,
                  hidden: set[int]) -> tuple[list[CameraPoint], int]:
    """Camera map points, and the number of cameras with any photo.

    Each camera's newest usable photo is read in batches over the covering index
    ix_capture_cam_time, so a camera's whole history is never fetched.
    """
    has_photos = {r[0] for r in conn.execute(
        "SELECT DISTINCT camera_id FROM capture WHERE camera_id IS NOT NULL")}

    def newest_usable(camera_id: int) -> tuple[datetime, datetime, str] | None:
        offset, size = 0, 16
        while True:
            rows = conn.execute(
                f"SELECT c.id, {_TIME} AS t FROM capture c WHERE c.camera_id = ? "
                "ORDER BY t IS NULL, t DESC, c.id LIMIT ? OFFSET ?",
                (camera_id, size, offset)).fetchall()
            for r in rows:
                found = None if r[0] in hidden else usable(r[1], tz, now)
                if found is not None:
                    quality = conn.execute("SELECT timestamp_quality FROM capture WHERE id = ?",
                                           (r[0],)).fetchone()[0]
                    return (*found, quality)
            if len(rows) < size:
                return None
            offset += size
            size = min(size * 4, 4096)

    out = []
    for cam in conn.execute("SELECT id, code, name, lat, lon FROM camera ORDER BY id").fetchall():
        band = "unknown" if cam["id"] in has_photos else "none"
        local = quality = None
        found = newest_usable(cam["id"]) if cam["id"] in has_photos else None
        if found is not None:
            when, local_time, quality = found
            age = now - when
            band = ("day" if age <= timedelta(hours=24)
                    else "week" if age <= timedelta(days=7) else "older")
            local = local_time.isoformat(timespec="seconds")
        out.append(CameraPoint(
            id=cam["id"], code=cam["code"], name=cam["name"], lat=cam["lat"], lon=cam["lon"],
            last_photo_local=local, time_quality=quality, band=band))  # type: ignore[arg-type]
    return out, sum(c.id in has_photos for c in out)


def week_series(events: list[Event] | None, monday: date) -> WeekOut:
    days = [monday + timedelta(days=i) for i in range(7)]
    counts = None
    if events is not None:
        counts = dict.fromkeys(days, 0)
        for ev in events:
            if ev.local.date() in counts:
                counts[ev.local.date()] += 1
    iso = monday.isocalendar()
    return WeekOut(
        iso_week=f"{iso.year}-W{iso.week:02d}",
        label=f"{days[0].isoformat()} to {days[6].isoformat()}",
        total_events=None if counts is None else sum(counts.values()),
        days=[DayOut(date=d, weekday=WEEKDAYS[i], events=None if counts is None else counts[d])
              for i, d in enumerate(days)])


def build_home(conn: sqlite3.Connection, tz: ZoneInfo, now: datetime, monday: date | None, *,
               show_restricted: bool, empty_sql: str = "0") -> HomeOut:
    """``monday``: the week to chart; None for the week of the newest photo."""
    hidden = set() if show_restricted else hidden_captures(conn)
    day = pick_day(conn, tz, now, hidden)
    if monday is None:
        anchor = day or now.astimezone(tz).date()
        monday = anchor - timedelta(days=anchor.weekday())
    available = conn.execute(
        "SELECT 1 FROM grouping_run WHERE status='active' LIMIT 1").fetchone() is not None
    events: list[Event] | None = None
    undated: int | None = None
    today: list[Event] = []
    species: list[SpeciesRow] = []
    if available:
        events, undated = read_events(conn, tz, now, show_restricted, empty_sql)
        today = [e for e in events if e.local.date() == day]
        species = species_rows(conn, today)
    cameras, with_photos = camera_points(conn, tz, now, hidden)
    newest = sorted((c for c in cameras if c.last_photo_local is not None), reverse=True,
                    key=lambda c: datetime.fromisoformat(c.last_photo_local or ""))
    return HomeOut(
        day=day, events_available=available,
        totals=Totals(events=len(today) if available else None, events_time_unknown=undated,
                      species_labels=len(species) if available else None,
                      cameras_with_photos=with_photos, cameras_registered=len(cameras),
                      model_empty_events=model_empty_events(conn, empty_sql) if available
                      else 0),
        species=species, week=week_series(events, monday), cameras=cameras,
        latest_photos=[LatestPhoto(camera_code=c.code, camera_name=c.name,
                                   last_photo_local=c.last_photo_local or "",
                                   time_quality=c.time_quality or "unknown")
                       for c in newest[:4]])


@router.get("/home", response_model=HomeOut, responses=refusals(422))
def home(request: Request, week: str | None = None,
         user: sqlite3.Row = Depends(require_user)) -> HomeOut | JSONResponse:  # noqa: B008
    monday = None if week is None else parse_week(week)
    if week is not None and monday is None:
        return refuse(422, "invalid_request", "week must be an ISO week like 2026-W51")
    web = web_of(request)
    return build_home(web.conn, ZoneInfo(web.project.config.timezone), clock(), monday,
                      show_restricted=may_view_restricted(user["role"]),
                      empty_sql=model_empty_sql(web.project.config))
