-- Per-frame analysis status (DECISIONS.md D-026): records frames analysed with no detections and
-- per-file model errors, which detection rows alone cannot, so analysis can resume safely.
CREATE TABLE frame_analysis (
  id INTEGER PRIMARY KEY,
  frame_id INTEGER NOT NULL REFERENCES frame(id),
  model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  stage TEXT NOT NULL CHECK(stage IN ('detect','classify')),
  state TEXT NOT NULL CHECK(state IN ('done','error')),
  error TEXT,
  at TEXT NOT NULL,
  UNIQUE(frame_id, model_run_id, stage)
);
CREATE INDEX ix_frame_analysis_run ON frame_analysis(model_run_id, stage, state);
CREATE INDEX ix_det_run ON detection(model_run_id, frame_id);
CREATE INDEX ix_cls_det ON classification(detection_id);

-- Stills have frame_index NULL; NULLs are distinct in UNIQUE, so enforce one still per media.
CREATE UNIQUE INDEX ux_frame_still ON frame(media_id) WHERE frame_index IS NULL;

-- Machine outputs are history: never deleted; detections and classifications never edited.
CREATE TRIGGER model_run_no_delete BEFORE DELETE ON model_run BEGIN SELECT RAISE(ABORT, 'model_run rows are never deleted'); END;
CREATE TRIGGER frame_no_delete BEFORE DELETE ON frame BEGIN SELECT RAISE(ABORT, 'frame rows are never deleted'); END;
CREATE TRIGGER frame_analysis_no_delete BEFORE DELETE ON frame_analysis BEGIN SELECT RAISE(ABORT, 'frame_analysis rows are never deleted'); END;
CREATE TRIGGER detection_no_delete BEFORE DELETE ON detection BEGIN SELECT RAISE(ABORT, 'detection rows are never deleted'); END;
CREATE TRIGGER detection_no_update BEFORE UPDATE ON detection BEGIN SELECT RAISE(ABORT, 'detection rows are immutable'); END;
CREATE TRIGGER classification_no_delete BEFORE DELETE ON classification BEGIN SELECT RAISE(ABORT, 'classification rows are never deleted'); END;
CREATE TRIGGER classification_no_update BEFORE UPDATE ON classification BEGIN SELECT RAISE(ABORT, 'classification rows are immutable'); END;
