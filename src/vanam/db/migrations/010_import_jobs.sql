-- Card import as one resumable "prepare" job (UI design: Import a card; D-055).
--
-- 1. job.kind gains 'prepare' (the baseline CHECK did not allow it), and a prepare job links
--    the import_batch it produced. SQLite cannot alter a CHECK, so the table is rebuilt; no
--    table references job, and every existing row is copied unchanged.
-- 2. At most one queued or running prepare job per source folder (a double click or a second
--    tab never starts a second import of the same card).
-- 3. batch_event records which events a card's own grouping created, kept apart from the
--    card's import provenance (import_batch, ingest_file, capture.batch_id). fused_at marks
--    events whose fusion has committed, so a restart fuses each event exactly once.
CREATE TABLE job_new (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK(kind IN ('ingest','extract_frames','detect','classify','group',
                                    'audit_sample','export','prepare')),
  params_json TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('queued','running','done','failed','cancelled')),
  progress_json TEXT, error TEXT, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
  batch_id INTEGER REFERENCES import_batch(id),
  created_by INTEGER REFERENCES app_user(id)
);
INSERT INTO job_new(id, kind, params_json, state, progress_json, error, created_at, started_at,
                    finished_at)
  SELECT id, kind, params_json, state, progress_json, error, created_at, started_at, finished_at
  FROM job;
DROP TABLE job;
ALTER TABLE job_new RENAME TO job;
CREATE UNIQUE INDEX ux_job_prepare_active ON job(json_extract(params_json, '$.source'))
  WHERE kind = 'prepare' AND state IN ('queued', 'running');
CREATE INDEX ix_job_kind_state ON job(kind, state);

CREATE TABLE batch_event (
  event_id INTEGER PRIMARY KEY REFERENCES event(id),
  batch_id INTEGER NOT NULL REFERENCES import_batch(id),
  job_id INTEGER REFERENCES job(id),
  created_at TEXT NOT NULL,
  fused_at TEXT
);
CREATE INDEX ix_batch_event_batch ON batch_event(batch_id);
CREATE TRIGGER batch_event_no_delete BEFORE DELETE ON batch_event
  BEGIN SELECT RAISE(ABORT, 'batch_event rows are never deleted'); END;
CREATE TRIGGER batch_event_fixed BEFORE UPDATE OF event_id, batch_id, job_id ON batch_event
  BEGIN SELECT RAISE(ABORT, 'batch_event provenance is never rewritten'); END;
