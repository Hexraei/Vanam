"""SQL seed helpers for the Home tests: any event, time or label, without running the pipeline."""

from __future__ import annotations

import sqlite3

TS = "2026-01-01T00:00:00+00:00"


class Seeder:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._n = 0
        self._batch: int | None = None
        self._run: int | None = None
        self._group: int | None = None

    def _id(self, cur: sqlite3.Cursor) -> int:
        self.conn.commit()
        assert cur.lastrowid is not None
        return cur.lastrowid

    def batch(self) -> int:
        if self._batch is None:
            self._batch = self._id(self.conn.execute(
                "INSERT INTO import_batch(started_at, status) VALUES(?, 'complete')", (TS,)))
        return self._batch

    def new_batch(self, status: str, acknowledged_at: str | None = None) -> int:
        return self._id(self.conn.execute(
            "INSERT INTO import_batch(started_at, status, acknowledged_at) VALUES(?, ?, ?)",
            (TS, status, acknowledged_at)))

    def model_run(self) -> int:
        if self._run is None:
            self._run = self._id(self.conn.execute(
                "INSERT INTO model_run(started_at, adapter, detector_json, params_json, is_mock) "
                "VALUES(?, 'stock', '{}', '{}', 0)", (TS,)))
        return self._run

    def grouping_run(self, status: str = "active") -> int:
        return self._id(self.conn.execute(
            "INSERT INTO grouping_run(created_at, gap_seconds, fusion_rule, status) "
            "VALUES(?, 60, 'max', ?)", (TS, status)))

    def add_camera(self, code: str, name: str | None = None, lat: float | None = None,
                   lon: float | None = None) -> int:
        return self._id(self.conn.execute(
            "INSERT INTO camera(code, name, lat, lon) VALUES(?, ?, ?, ?)",
            (code, name, lat, lon)))

    def add_capture(self, camera: int | None, utc: str | None, quality: str = "exif",
                    corrected_utc: str | None = None, batch: int | None = None,
                    restricted: bool = False) -> int:
        self._n += 1
        media = self._id(self.conn.execute(
            "INSERT INTO media(sha256, kind, size_bytes, stored_relpath, created_at) "
            "VALUES(?, 'image', 1, ?, ?)", (f"sha{self._n}", f"m/{self._n}.jpg", TS)))
        return self._id(self.conn.execute(
            "INSERT INTO capture(media_id, batch_id, camera_id, original_filename, "
            "timestamp_quality, captured_utc, captured_corrected_utc, was_duplicate_content, "
            "created_at, restricted) VALUES(?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (media, batch or self.batch(), camera, f"f{self._n}.jpg", quality, utc, corrected_utc,
             TS, int(restricted))))

    def add_species(self, common_en: str, scientific: str | None = None) -> int:
        return self._id(self.conn.execute(
            "INSERT INTO species(scientific_name, common_en) VALUES(?, ?)",
            (scientific, common_en)))

    def new_model_run(self) -> int:
        return self._id(self.conn.execute(
            "INSERT INTO model_run(started_at, adapter, detector_json, params_json, is_mock) "
            "VALUES(?, 'stock', '{}', '{}', 0)", (TS,)))

    def add_suggestion(self, event: int, label: str, score: float = 0.9, rank: int = 1,
                       model_run: int | None = None) -> int:
        run = model_run if model_run is not None else self.model_run()
        return self._id(self.conn.execute(
            "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
            "fused_score, rank, fusion_rule) VALUES(?, ?, ?, 'ls', ?, ?, 'max')",
            (event, run, label, score, rank)))

    def add_event(self, camera: int | None, start_utc: str | None, label: str | None,
                  score: float = 0.9, run: int | None = None, quality: str = "exif",
                  time_unknown: bool = False,
                  captures: list[tuple[str | None, str]] | None = None, batch: int | None = None,
                  person: bool = False, vehicle: bool = False, state: str = "pending") -> int:
        """An event with linked captures and (when label is given) a rank-1 suggestion."""
        run = run if run is not None else self._group_run()
        ev = self._id(self.conn.execute(
            "INSERT INTO event(grouping_run_id, camera_id, start_utc, end_utc, time_unknown, "
            "has_person, has_vehicle, review_state) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (run, camera, start_utc, start_utc, int(time_unknown), int(person), int(vehicle),
             state)))
        for utc, q in captures if captures is not None else [(start_utc, quality)]:
            cap = self.add_capture(camera, utc, q, batch=batch)
            self.conn.execute("INSERT INTO event_capture(event_id, capture_id) VALUES(?, ?)",
                              (ev, cap))
        self.conn.commit()
        if label is not None:
            self.add_suggestion(ev, label, score)
        return ev

    def _group_run(self) -> int:
        if self._group is None:
            self._group = self.grouping_run("active")
        return self._group
