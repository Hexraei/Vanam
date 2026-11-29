-- UI plan Task 10: the drawn second-review sample is persisted so the queue and Home can show
-- what awaits an independent review. Append-only like other human-process records.
CREATE TABLE second_review_assignment (
  id INTEGER PRIMARY KEY,
  event_id INTEGER NOT NULL REFERENCES event(id),
  drawn_by INTEGER REFERENCES app_user(id),
  drawn_at TEXT NOT NULL,
  seed INTEGER NOT NULL,
  UNIQUE(event_id)
);
CREATE TRIGGER second_review_assignment_no_update BEFORE UPDATE ON second_review_assignment
BEGIN SELECT RAISE(ABORT, 'second_review_assignment is append-only'); END;
CREATE TRIGGER second_review_assignment_no_delete BEFORE DELETE ON second_review_assignment
BEGIN SELECT RAISE(ABORT, 'second_review_assignment is append-only'); END;
