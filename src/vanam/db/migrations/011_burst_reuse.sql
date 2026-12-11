-- Burst reuse gate provenance (D-056). Only written when [analysis] reuse_gate = true.
--
-- frame_reuse: a frame whose detector pass was skipped in a model run because it looked the
-- same as an earlier frame of its burst (source_frame_id) that the detector did see in the same
-- run. change_score is the measured change; rule names the gate version and its settings.
-- detection_copy: a detection row written for a reused frame, copied from the source frame's
-- detection. Copied boxes can lag a moving animal, so they are never used as training crops.
-- Both tables are append-only history, like the other model outputs (migration 003).
CREATE TABLE frame_reuse (
  id INTEGER PRIMARY KEY,
  frame_id INTEGER NOT NULL REFERENCES frame(id),
  model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  source_frame_id INTEGER NOT NULL REFERENCES frame(id),
  change_score REAL NOT NULL,
  rule TEXT NOT NULL,
  at TEXT NOT NULL,
  UNIQUE(frame_id, model_run_id),
  CHECK(source_frame_id != frame_id)
);
CREATE INDEX ix_frame_reuse_run ON frame_reuse(model_run_id);

CREATE TABLE detection_copy (
  detection_id INTEGER PRIMARY KEY REFERENCES detection(id),
  source_detection_id INTEGER NOT NULL REFERENCES detection(id),
  CHECK(source_detection_id != detection_id)
);
CREATE INDEX ix_detection_copy_source ON detection_copy(source_detection_id);

CREATE TRIGGER frame_reuse_no_delete BEFORE DELETE ON frame_reuse BEGIN SELECT RAISE(ABORT, 'frame_reuse rows are never deleted'); END;
CREATE TRIGGER frame_reuse_no_update BEFORE UPDATE ON frame_reuse BEGIN SELECT RAISE(ABORT, 'frame_reuse rows are immutable'); END;
CREATE TRIGGER detection_copy_no_delete BEFORE DELETE ON detection_copy BEGIN SELECT RAISE(ABORT, 'detection_copy rows are never deleted'); END;
CREATE TRIGGER detection_copy_no_update BEFORE UPDATE ON detection_copy BEGIN SELECT RAISE(ABORT, 'detection_copy rows are immutable'); END;
