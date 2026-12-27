-- Empty-frame rule in the app (D-220).
--
-- frame_empty_rule: one row per (frame, model run, rule) with the rule's verdict for that photo.
--   empty_by_rule = 1: the rule says "model says empty"; 0: it does not. A photo with no row (all
--   photos of existing projects, and every photo while [model] empty_rule = "off") is not
--   suppressed. Rows are never edited or deleted; the newest row of a frame is the current one.
--   The detection and classification rows the verdict was computed from are untouched.
-- empty_decision: a ranger's answer on an event the rule marked empty. 'not_empty' (there is an
--   animal: back in the queue) and 'undo_not_empty' (take that back). The newest row of an event
--   decides. Append-only.
CREATE TABLE frame_empty_rule (
  id INTEGER PRIMARY KEY,
  frame_id INTEGER NOT NULL REFERENCES frame(id),
  model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  empty_by_rule INTEGER NOT NULL CHECK(empty_by_rule IN (0, 1)),
  rule_json TEXT NOT NULL,
  at TEXT NOT NULL,
  UNIQUE(frame_id, model_run_id, rule_json)
);
CREATE INDEX ix_frame_empty_rule_frame ON frame_empty_rule(frame_id, id);
CREATE TABLE empty_decision (
  id INTEGER PRIMARY KEY,
  event_id INTEGER NOT NULL REFERENCES event(id),
  action TEXT NOT NULL CHECK(action IN ('not_empty', 'undo_not_empty')),
  user_id INTEGER NOT NULL REFERENCES app_user(id),
  at TEXT NOT NULL
);
CREATE INDEX ix_empty_decision_event ON empty_decision(event_id, id);
CREATE TRIGGER frame_empty_rule_no_update BEFORE UPDATE ON frame_empty_rule BEGIN SELECT RAISE(ABORT, 'frame_empty_rule is append-only'); END;
CREATE TRIGGER frame_empty_rule_no_delete BEFORE DELETE ON frame_empty_rule BEGIN SELECT RAISE(ABORT, 'frame_empty_rule is append-only'); END;
CREATE TRIGGER empty_decision_no_update BEFORE UPDATE ON empty_decision BEGIN SELECT RAISE(ABORT, 'empty_decision is append-only'); END;
CREATE TRIGGER empty_decision_no_delete BEFORE DELETE ON empty_decision BEGIN SELECT RAISE(ABORT, 'empty_decision is append-only'); END;
