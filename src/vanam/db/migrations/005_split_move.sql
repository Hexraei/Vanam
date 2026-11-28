-- Migration 005: allow a group's split to move (spec 7A.5: "moving a group between
-- splits is a logged exception"). The baseline trigger forbade every UPDATE on
-- split_assignment; replace it with a limited-update trigger (clock_offset pattern):
-- only the split column may change, identity columns stay immutable, and every move
-- must be recorded in audit_log by the caller (assign_splits does so).
DROP TRIGGER split_assignment_no_update;
CREATE TRIGGER split_assignment_limited_update BEFORE UPDATE ON split_assignment
WHEN NEW.group_key IS NOT OLD.group_key OR NEW.seed IS NOT OLD.seed
  OR NEW.camera_id IS NOT OLD.camera_id OR NEW.start_utc IS NOT OLD.start_utc
  OR NEW.end_utc IS NOT OLD.end_utc OR NEW.created_at IS NOT OLD.created_at
BEGIN SELECT RAISE(ABORT, 'split_assignment rows are immutable except the split column (7A.5 logged move)'); END;

CREATE TABLE evaluation_invalidation (
  id INTEGER PRIMARY KEY, evaluation_id INTEGER NOT NULL REFERENCES evaluation_result(id),
  reason TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TRIGGER evaluation_invalidation_no_update BEFORE UPDATE ON evaluation_invalidation
BEGIN SELECT RAISE(ABORT, 'evaluation_invalidation is append-only'); END;
CREATE TRIGGER evaluation_invalidation_no_delete BEFORE DELETE ON evaluation_invalidation
BEGIN SELECT RAISE(ABORT, 'evaluation_invalidation is append-only'); END;
