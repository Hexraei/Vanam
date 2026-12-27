"""GET /api/home: counts of detection events, camera map points and the species table (D-122)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fixtures.home_seed import Seeder
from fixtures.web import make_client
from test_api_sessions import sign_in

from vanam.review import record_review, undo_last
from vanam.users import add_user
from vanam.web.api import home

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(home, "clock", lambda: NOW)


@pytest.fixture
def seed(project):
    return Seeder(project.conn)


@pytest.fixture
def client(project):
    """Signed in as a range officer, who sees every event."""
    add_user(project, "oviya", "range_officer", "oviya-password-1")
    client = make_client(project)
    sign_in(client, "oviya")
    return client


def get(client, week=None):
    return client.get("/api/home", params={"week": week} if week else None)


def test_empty_project(client):
    r = get(client)
    assert r.status_code == 200
    b = r.json()
    assert b["day"] is None
    assert b["events_available"] is False
    assert b["totals"] == {"events": None, "events_time_unknown": None,
                           "species_labels": None,
                           "cameras_with_photos": 0, "cameras_registered": 0,
                           "model_empty_events": 0}
    assert b["species"] == [] and b["cameras"] == [] and b["latest_photos"] == []
    assert b["week"]["total_events"] is None
    assert len(b["week"]["days"]) == 7
    assert all(d["events"] is None for d in b["week"]["days"])


def test_cameras_without_captures(client, seed):
    seed.add_camera("C1")
    seed.add_camera("C2", "Two")
    b = get(client).json()
    assert b["totals"]["cameras_registered"] == 2
    assert b["totals"]["cameras_with_photos"] == 0
    assert [c["band"] for c in b["cameras"]] == ["none", "none"]
    assert b["latest_photos"] == []


def test_day_ignores_fallback_and_unknown(client, seed):
    c = seed.add_camera("C1")
    seed.add_capture(c, "2026-12-10T06:00:00+00:00", "exif")
    seed.add_capture(c, "2026-12-15T06:00:00+00:00", "fs_fallback")
    seed.add_capture(c, "2026-12-18T06:00:00+00:00", "unknown")
    assert get(client).json()["day"] == "2026-12-10"


def test_day_uses_project_timezone(client, seed):
    c = seed.add_camera("C1")
    seed.add_capture(c, "2026-12-10T20:00:00+00:00", "container")
    assert get(client).json()["day"] == "2026-12-11"


def test_clock_offset_applied(client, seed):
    c = seed.add_camera("C1")
    seed.add_capture(c, "2026-12-10T06:00:00+00:00", "exif",
                     corrected_utc="2026-12-12T06:00:00+00:00")
    b = get(client).json()
    assert b["day"] == "2026-12-12"
    assert b["cameras"][0]["last_photo_local"].startswith("2026-12-12T11:30:00")


def test_event_counts_hand_computed(client, seed):
    a = seed.add_camera("A", "Alpha", 10.0, 77.0)
    b = seed.add_camera("B", "Beta", 10.1, 77.1)
    c = seed.add_camera("C")
    seed.add_species("Asian Elephant", "elephas fixture")
    # Week of 2026-12-14 (Mon) .. 2026-12-20. Local = UTC + 5:30.
    seed.add_event(a, "2026-12-14T03:00:00+00:00", "elephas fixture")   # Mon
    seed.add_event(a, "2026-12-15T03:00:00+00:00", "elephas fixture")   # Tue
    seed.add_event(b, "2026-12-16T03:00:00+00:00", "sambar")    # Wed
    seed.add_event(b, "2026-12-18T03:00:00+00:00", "elephas fixture")   # Fri
    seed.add_event(c, "2026-12-18T05:00:00+00:00", "sambar")    # Fri
    seed.add_event(a, "2026-12-18T07:00:00+00:00", "elephas fixture")   # Fri, 12:30 local, last
    seed.add_event(c, "2026-12-13T03:00:00+00:00", "sambar")    # previous week (Sun)
    # Day = Fri 2026-12-18 (newest exif capture).
    j = get(client).json()
    assert j["day"] == "2026-12-18"
    assert j["events_available"] is True
    assert j["totals"]["events"] == 3
    assert j["totals"]["species_labels"] == 2
    rows = {r["label"]: r for r in j["species"]}
    assert rows["Asian Elephant"]["events"] == 2
    assert rows["Asian Elephant"]["scientific_name"] == "elephas fixture"
    assert rows["Asian Elephant"]["last_location"] == "Alpha"
    assert rows["Asian Elephant"]["last_seen_local"].startswith("2026-12-18T12:30:00")
    assert rows["Asian Elephant"]["time_quality"] == "exif"
    assert rows["sambar"]["events"] == 1
    assert rows["sambar"]["last_location"] == "C"
    assert j["week"]["iso_week"] == "2026-W51"
    assert j["week"]["label"] == "2026-12-14 to 2026-12-20"
    assert [d["events"] for d in j["week"]["days"]] == [1, 1, 1, 0, 3, 0, 0]
    assert [d["weekday"] for d in j["week"]["days"]] == [
        "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert j["week"]["total_events"] == 6
    prev = get(client, "2026-W50").json()["week"]
    assert prev["total_events"] == 1 and prev["days"][6]["events"] == 1


def test_two_active_runs_both_count(client, seed):
    a = seed.add_camera("A")
    r1, r2 = seed.grouping_run("active"), seed.grouping_run("active")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x", run=r1)
    seed.add_event(a, "2026-12-18T04:00:00+00:00", "y", run=r2)
    j = get(client).json()
    assert j["totals"]["events"] == 2
    assert {r["label"] for r in j["species"]} == {"x", "y"}


def test_retired_newest_run_ignored(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x", run=seed.grouping_run("active"))
    seed.add_event(a, "2026-12-18T04:00:00+00:00", "y", run=seed.grouping_run("retired"))
    j = get(client).json()
    assert j["totals"]["events"] == 1
    assert [r["label"] for r in j["species"]] == ["x"]


def test_retired_only_is_unavailable(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x", run=seed.grouping_run("retired"))
    j = get(client).json()
    assert j["events_available"] is False
    assert j["totals"]["events"] is None and j["totals"]["events_time_unknown"] is None
    assert j["species"] == []


def test_events_time_unknown_counted_separately(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x", time_unknown=True)
    seed.add_event(a, None, "x", captures=[(None, "unknown")])
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x", time_unknown=True,
                   run=seed.grouping_run("retired"))
    j = get(client).json()
    assert j["totals"]["events"] == 1
    assert j["totals"]["events_time_unknown"] == 2
    assert j["week"]["total_events"] == 1


def test_events_time_unknown_zero_with_run(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x")
    assert get(client).json()["totals"]["events_time_unknown"] == 0


def test_species_time_quality_is_worst_linked(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "x", captures=[
        ("2026-12-18T03:00:00+00:00", "fs_fallback"), ("2026-12-18T03:01:00+00:00", "exif")])
    seed.add_event(a, "2026-12-18T04:00:00+00:00", "y", captures=[
        ("2026-12-18T04:00:00+00:00", "exif"), ("2026-12-18T04:01:00+00:00", "unknown")])
    seed.add_event(a, "2026-12-18T05:00:00+00:00", "z", captures=[
        ("2026-12-18T05:00:00+00:00", "exif")])
    q = {r["label"]: r["time_quality"] for r in get(client).json()["species"]}
    assert q == {"x": "fs_fallback", "y": "unknown", "z": "exif"}


def test_camera_with_only_null_time_capture_is_unknown(client, seed):
    a = seed.add_camera("A")
    seed.add_camera("B")
    seed.add_capture(a, None, "unknown")
    j = get(client).json()
    assert j["totals"]["cameras_with_photos"] == 1
    assert [c["band"] for c in j["cameras"]] == ["unknown", "none"]
    assert j["cameras"][0]["last_photo_local"] is None
    assert j["latest_photos"] == []


def test_malformed_timestamps_never_500(client, seed):
    a = seed.add_camera("A")
    b = seed.add_camera("B")
    seed.add_capture(a, "2026-12-10T06:00:00+00:00", "exif")
    seed.add_capture(a, "garbage", "exif")
    seed.add_capture(b, "garbage", "exif")
    seed.add_event(a, "not-a-date", "x", captures=[("not-a-date", "exif")])
    seed.add_event(a, "2026-12-10T06:00:00+00:00", "y")
    r = get(client)
    assert r.status_code == 200
    j = r.json()
    assert j["day"] == "2026-12-10"
    assert j["totals"]["events"] == 1
    assert j["totals"]["events_time_unknown"] == 1
    assert j["cameras"][1]["band"] == "unknown"


def test_rank1_ties_are_explicit(client, seed):
    a = seed.add_camera("A")
    run1, run2 = seed.model_run(), seed.new_model_run()
    t = "2026-12-18T03:00:00+00:00"
    e1 = seed.add_event(a, t, None)
    seed.add_suggestion(e1, "old", 0.99, model_run=run1)
    seed.add_suggestion(e1, "newrun", 0.1, model_run=run2)
    e2 = seed.add_event(a, t, None)
    seed.add_suggestion(e2, "low", 0.3, model_run=run1)
    seed.add_suggestion(e2, "high", 0.7, model_run=run1)
    e3 = seed.add_event(a, t, None)
    seed.add_suggestion(e3, "first", 0.5, model_run=run1)
    seed.add_suggestion(e3, "second", 0.5, model_run=run1)
    assert {r["label"] for r in get(client).json()["species"]} == {"newrun", "high", "first"}


def test_future_capture_band_unknown(client, seed):
    c1, c2 = seed.add_camera("A"), seed.add_camera("B")
    seed.add_capture(c1, "2026-12-20T12:05:01+00:00")
    seed.add_capture(c2, "2026-12-20T12:04:59+00:00")
    assert [c["band"] for c in get(client).json()["cameras"]] == ["unknown", "day"]


def test_future_clock_never_chooses_day_week_or_latest_photos(client, seed):
    good, bad, mixed = (seed.add_camera(c) for c in ("GOOD", "BAD", "MIXED"))
    seed.add_event(good, "2026-12-18T03:00:00+00:00", "x")
    seed.add_capture(bad, "2031-05-05T06:00:00+00:00")
    seed.add_capture(mixed, "2031-05-05T06:00:00+00:00")
    seed.add_capture(mixed, "2026-12-17T06:00:00+00:00")
    j = get(client).json()
    assert j["day"] == "2026-12-18"
    assert j["totals"]["events"] == 1
    assert j["week"]["iso_week"] == "2026-W51"
    assert [p["camera_code"] for p in j["latest_photos"]] == ["GOOD", "MIXED"]
    # A future time counts as no usable time: the camera falls back to its newest usable photo.
    assert [(c["band"], c["last_photo_local"]) for c in j["cameras"]] == [
        ("week", "2026-12-18T08:30:00+05:30"), ("unknown", None),
        ("week", "2026-12-17T11:30:00+05:30")]
    assert "2031" not in str(j)


def test_only_future_captures_means_no_day(client, seed):
    seed.add_capture(seed.add_camera("BAD"), "2031-05-05T06:00:00+00:00")
    j = get(client).json()
    assert j["day"] is None and j["latest_photos"] == []
    assert j["week"]["iso_week"] == "2026-W51"  # the current week
    assert j["totals"]["cameras_with_photos"] == 1


def test_day_allows_a_slightly_fast_clock(client, seed):
    seed.add_capture(seed.add_camera("A"), "2026-12-20T12:05:00+00:00")  # exactly the slack
    assert get(client).json()["day"] == "2026-12-20"


def test_band_edges(client, seed):
    cams = [seed.add_camera(f"C{i}") for i in range(4)]
    seed.add_capture(cams[0], "2026-12-19T12:00:00+00:00")  # exactly 24 h
    seed.add_capture(cams[1], "2026-12-19T11:59:59+00:00")
    seed.add_capture(cams[2], "2026-12-13T12:00:00+00:00")  # exactly 7 d
    seed.add_capture(cams[3], "2026-12-13T11:59:59+00:00")
    assert [c["band"] for c in get(client).json()["cameras"]] == [
        "day", "week", "week", "older"]


def test_event_with_a_future_start_counts_as_unknown_time(client, seed):
    a = seed.add_camera("A")
    seed.add_capture(a, "2026-12-20T06:00:00+00:00")  # the overview day is today
    past = [("2026-12-20T06:00:00+00:00", "exif")]
    seed.add_event(a, "2026-12-20T06:00:00+00:00", "x")
    seed.add_event(a, "2026-12-20T12:05:00+00:00", "x")  # exactly the slack: still dated
    seed.add_event(a, "2026-12-20T12:05:01+00:00", "late", captures=past)  # later today
    seed.add_event(a, "2031-05-05T06:00:00+00:00", "x", captures=past)
    j = get(client).json()
    assert j["day"] == "2026-12-20"
    assert j["totals"]["events"] == 2
    assert j["totals"]["events_time_unknown"] == 2
    assert [(r["label"], r["events"]) for r in j["species"]] == [("x", 2)]
    assert j["week"]["total_events"] == 2
    assert get(client, "2031-W19").json()["week"]["total_events"] == 0


def test_local_day_boundaries_not_utc(client, seed, monkeypatch):
    # The clock is after every event here; a future start would count as unknown time.
    monkeypatch.setattr(home, "clock", lambda: datetime(2026, 12, 21, 12, 0, tzinfo=UTC))
    a = seed.add_camera("A")
    seed.add_event(a, "2026-12-14T18:29:59+00:00", "x")  # Mon 23:59:59 local
    seed.add_event(a, "2026-12-14T18:30:00+00:00", "x")  # Tue 00:00 local
    seed.add_event(a, "2026-12-20T18:29:59+00:00", "x")  # Sun 23:59:59 local
    seed.add_event(a, "2026-12-20T18:30:00+00:00", "x")  # next Mon local
    w51 = get(client, "2026-W51").json()["week"]
    assert [d["events"] for d in w51["days"]] == [1, 1, 0, 0, 0, 0, 1]
    assert get(client, "2026-W52").json()["week"]["days"][0]["events"] == 1


def test_iso_year_edge_week(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, "2025-12-31T03:00:00+00:00", "x")
    seed.add_event(a, "2026-01-02T03:00:00+00:00", "x")
    w = get(client, "2026-W01").json()["week"]
    assert w["iso_week"] == "2026-W01"
    assert w["label"] == "2025-12-29 to 2026-01-04"
    assert [d["date"] for d in w["days"]][0] == "2025-12-29"
    assert w["total_events"] == 2


def test_event_without_camera_or_suggestion(client, seed):
    a = seed.add_camera("A")
    seed.add_event(None, "2026-12-18T03:00:00+00:00", "x")
    seed.add_event(a, "2026-12-18T04:00:00+00:00", None)
    j = get(client).json()
    assert j["totals"]["events"] == 2
    assert [(r["label"], r["last_location"]) for r in j["species"]] == [("x", None)]


def test_species_without_common_name_keeps_scientific(client, seed):
    a = seed.add_camera("A")
    seed.add_species(None, "foo bar")  # type: ignore[arg-type]
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "foo bar")
    r = get(client).json()["species"][0]
    assert (r["label"], r["scientific_name"]) == ("foo bar", "foo bar")


def test_far_future_day_default_week_no_500(client, seed):
    a = seed.add_camera("A")
    seed.add_capture(a, "9999-12-31T00:00:00+00:00")
    assert get(client).status_code == 200


def test_camera_bands_and_latest_photos(client, seed):
    cams = [seed.add_camera(f"C{i}") for i in range(6)]
    seed.add_capture(cams[0], "2026-12-20T00:00:00+00:00")  # 12 h -> day
    seed.add_capture(cams[1], "2026-12-17T12:00:00+00:00")  # 3 d -> week
    seed.add_capture(cams[2], "2026-12-01T12:00:00+00:00")  # older
    seed.add_capture(cams[3], "2026-12-19T12:00:00+00:00")
    seed.add_capture(cams[4], "2026-12-18T12:00:00+00:00")
    j = get(client).json()
    assert [c["band"] for c in j["cameras"]] == ["day", "week", "older", "day", "week", "none"]
    assert j["totals"]["cameras_with_photos"] == 5
    assert [p["camera_code"] for p in j["latest_photos"]] == ["C0", "C3", "C4", "C1"]


def test_unmapped_label_shows_raw_string(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, "2026-12-18T03:00:00+00:00", "raw_label_9")
    assert get(client).json()["species"][0]["label"] == "raw_label_9"
    assert get(client).json()["species"][0]["scientific_name"] is None


def test_degenerate_coordinates(client, seed):
    seed.add_camera("N")
    seed.add_camera("S", lat=11.5, lon=76.5)
    seed.add_camera("T", lat=11.5, lon=76.5)
    j = get(client).json()
    assert [(c["lat"], c["lon"]) for c in j["cameras"]] == [
        (None, None), (11.5, 76.5), (11.5, 76.5)]


def test_invalid_week_is_422(client):
    for bad in ("2026-51", "2026-W54", "abc", "2026-W00", "", "9999-W52"):
        resp = client.get("/api/home", params={"week": bad})
        assert resp.status_code == 422 and resp.json()["code"] == "invalid_request"
        assert isinstance(resp.json()["detail"], str)


def test_requires_login(project):
    assert make_client(project).get("/api/home").status_code == 401


def test_no_animal_count_fields(client):
    schemas = client.app.openapi()["components"]["schemas"]
    for name in ("HomeOut", "Totals", "SpeciesRow", "WeekOut", "DayOut", "CameraPoint",
                 "LatestPhoto"):
        props = schemas[name]["properties"]
        assert not {"animals", "animal_count", "population"} & set(props), name


# --- human decisions come before the model (D-074) --------------------------------------------

T = "2026-12-18T03:00:00+00:00"


@pytest.fixture
def decide(project, client):
    uid = project.conn.execute("SELECT id FROM app_user WHERE name='oviya'").fetchone()[0]

    def _decide(event, action, labels=None):
        if action == "undo":
            return undo_last(project, event, user_id=uid)
        return record_review(project, event, action, user_id=uid, labels=labels)
    return _decide


def labels(client):
    return {r["label"]: r["events"] for r in get(client).json()["species"]}


def test_the_latest_human_label_replaces_the_suggestion(client, seed, decide):
    a = seed.add_camera("A")
    e = seed.add_event(a, T, "guess")
    decide(e, "correct", ["first"])
    decide(e, "correct", ["elephas maximus"])
    row = get(client).json()["species"][0]
    assert row["scientific_name"] == "elephas maximus" and row["label"] != "elephas maximus"
    decide(e, "skip")                                       # later is not an answer
    assert get(client).json()["species"] == [row]
    decide(e, "undo")
    decide(e, "undo")                                       # the last correction is gone
    assert labels(client) == {"first": 1}


def test_an_event_with_two_species_counts_once_for_each(client, seed, decide):
    e = seed.add_event(seed.add_camera("A"), T, "guess")
    decide(e, "correct", ["x", "y"])
    j = get(client).json()
    assert labels(client) == {"x": 1, "y": 1} and j["totals"]["events"] == 1


def test_a_rejected_label_is_not_replaced_by_the_next_guess(client, seed, decide):
    e = seed.add_event(seed.add_camera("A"), T, "guess")
    seed.add_suggestion(e, "second guess", 0.5, rank=2)
    decide(e, "reject")
    j = get(client).json()
    assert j["species"] == [] and j["totals"]["events"] == 1


def test_an_event_marked_empty_is_not_a_detection_event(client, seed, decide):
    a = seed.add_camera("A")
    decide(seed.add_event(a, T, "guess"), "mark_empty")
    decide(seed.add_event(a, None, "guess", captures=[(None, "unknown")]), "mark_empty")
    seed.add_event(a, T, "x")
    j = get(client).json()
    assert labels(client) == {"x": 1}
    assert (j["totals"]["events"], j["totals"]["events_time_unknown"]) == (1, 0)
    assert j["week"]["total_events"] == 1


def test_the_blank_label_is_never_a_species(client, seed):
    seed.add_event(seed.add_camera("A"), T, "f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;blank")
    j = get(client).json()
    assert j["species"] == [] and j["totals"]["species_labels"] == 0


def test_automatically_archived_events_are_left_out(client, seed):
    a = seed.add_camera("A")
    seed.add_event(a, T, "x", state="archived_auto")
    assert get(client).json()["totals"]["events"] == 0


# --- unfinished imports (D-075) ---------------------------------------------------------------

@pytest.mark.parametrize("status", ["partial", "interrupted", "running", "failed"])
def test_events_of_an_unfinished_import_wait_for_the_acknowledgement(client, seed, status):
    a = seed.add_camera("A")
    seed.add_event(a, T, "kept")
    bad = seed.new_batch(status)
    seed.add_event(a, T, "left out", batch=bad)
    seed.add_event(a, None, "left out", captures=[(None, "unknown")], batch=bad)
    j = get(client).json()
    assert labels(client) == {"kept": 1}
    assert (j["totals"]["events"], j["totals"]["events_time_unknown"]) == (1, 0)
    seed.conn.execute("UPDATE import_batch SET acknowledged_at='x' WHERE id=?", (bad,))
    assert labels(client) == {"kept": 1, "left out": 1}


# --- rangers are not told about people or vehicles (D-065, D-066) ------------------------------

@pytest.fixture
def ranger(project, client):
    add_user(project, "rani", "ranger", "rani-password-1")
    other = make_client(project)
    sign_in(other, "rani")
    return other


def add_hidden_events(seed, decide, a):
    """Every way an event can involve a person or a vehicle, all later than the visible one."""
    seed.add_event(a, "2026-12-19T03:00:00+00:00", "deer", person=True)
    seed.add_event(a, "2026-12-19T04:00:00+00:00", "deer", vehicle=True)
    seed.add_event(a, None, "deer", captures=[(None, "unknown")], person=True)
    marked = seed.add_event(a, "2026-12-19T05:00:00+00:00", "deer")
    seed.conn.execute("UPDATE capture SET restricted=1 WHERE id IN "
                      "(SELECT capture_id FROM event_capture WHERE event_id=?)", (marked,))
    seed.add_capture(a, "2026-12-19T06:00:00+00:00", restricted=True)  # not in an event yet


def test_ranger_home_is_the_same_with_and_without_hidden_events(client, ranger, seed, decide):
    a = seed.add_camera("A")
    seed.add_event(a, T, "deer")
    before = get(ranger).json()
    assert before["totals"]["events"] == 1
    add_hidden_events(seed, decide, a)
    assert get(ranger).json() == before
    assert get(client).json() != before
    officer = get(client).json()
    assert officer["day"] == "2026-12-19" and officer["week"]["total_events"] == 4


@pytest.mark.parametrize("label", ["homo sapiens", "human", "vehicle",
                                   "990ae9dd;mammalia;primates;hominidae;homo;sapiens;human"])
@pytest.mark.parametrize("by", ["model", "person"])
def test_a_person_or_vehicle_named_only_by_its_label_is_hidden_too(
        client, ranger, seed, decide, label, by):
    a = seed.add_camera("A")
    seed.add_event(a, T, "deer")
    e = seed.add_event(a, T, label if by == "model" else "deer")
    if by == "person":
        decide(e, "correct", ["deer", label])
    j = get(ranger).json()
    assert labels(ranger) == {"deer": 1} and j["totals"]["events"] == 1
    assert j["week"]["total_events"] == 1
    assert get(client).json()["totals"]["events"] == 2


def test_a_camera_with_only_hidden_photos_shows_no_time_to_a_ranger(client, ranger, seed):
    a = seed.add_camera("A")
    seed.add_event(a, T, None, person=True)
    cam = get(ranger).json()["cameras"][0]
    assert (cam["band"], cam["last_photo_local"], cam["time_quality"]) == ("unknown", None, None)
    assert get(ranger).json()["latest_photos"] == [] and get(ranger).json()["day"] is None
    assert get(client).json()["cameras"][0]["band"] == "week"


def test_a_role_change_applies_to_the_next_request(client, ranger, project, seed):
    seed.add_event(seed.add_camera("A"), T, "deer", person=True)
    assert get(ranger).json()["totals"]["events"] == 0
    project.conn.execute("UPDATE app_user SET role='protection' WHERE name='rani'")
    assert get(ranger).json()["totals"]["events"] == 1
