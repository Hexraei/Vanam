-- Import actions in the web app: stop, second copy, re-check (D-080, D-081).
--
-- 1. job gains the kinds 'backup' and 'recheck', and a record of who asked for a running import to
--    stop. SQLite cannot alter a CHECK, so the table is rebuilt. batch_event points at job, so the
--    old rows go back into a table of the same name, and foreign keys are checked at COMMIT.
-- 2. verify_run stores the result of each check of the originals. Rows are history: counts are
--    exact; details_json is capped (64 KiB) with "truncated": true.
-- 3. Indexes for the Home overview: events of a capture, and restricted captures.
PRAGMA defer_foreign_keys = ON;
CREATE TABLE job_old AS SELECT * FROM job;
DROP TABLE job;
CREATE TABLE job (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK(kind IN ('ingest','extract_frames','detect','classify','group',
                                    'audit_sample','export','prepare','backup','recheck')),
  params_json TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('queued','running','done','failed','cancelled')),
  progress_json TEXT, error TEXT, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
  batch_id INTEGER REFERENCES import_batch(id),
  created_by INTEGER REFERENCES app_user(id),
  stop_requested_at TEXT,
  stop_requested_by INTEGER REFERENCES app_user(id)
);
INSERT INTO job(id, kind, params_json, state, progress_json, error, created_at, started_at,
                finished_at, batch_id, created_by)
  SELECT id, kind, params_json, state, progress_json, error, created_at, started_at,
         finished_at, batch_id, created_by
  FROM job_old;
DROP TABLE job_old;
CREATE UNIQUE INDEX ux_job_prepare_active ON job(json_extract(params_json, '$.source'))
  WHERE kind = 'prepare' AND state IN ('queued', 'running');
CREATE INDEX ix_job_kind_state ON job(kind, state);
CREATE INDEX ix_job_batch ON job(batch_id, kind);

CREATE TABLE verify_run (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER REFERENCES import_batch(id),   -- NULL: the whole project was checked
  started_at TEXT NOT NULL,
  finished_at TEXT NOT NULL,
  checked INTEGER NOT NULL,
  missing INTEGER NOT NULL,
  changed INTEGER NOT NULL,
  unreadable INTEGER NOT NULL,
  orphans INTEGER NOT NULL,
  temps INTEGER NOT NULL,
  details_json TEXT NOT NULL,
  actor TEXT NOT NULL
);
CREATE INDEX ix_verify_run_batch ON verify_run(batch_id, id);
CREATE TRIGGER verify_run_no_update BEFORE UPDATE ON verify_run BEGIN SELECT RAISE(ABORT, 'verify_run is append-only'); END;
CREATE TRIGGER verify_run_no_delete BEFORE DELETE ON verify_run BEGIN SELECT RAISE(ABORT, 'verify_run is append-only'); END;

CREATE INDEX ix_event_capture_capture ON event_capture(capture_id);
CREATE INDEX ix_capture_restricted ON capture(id) WHERE restricted = 1;
