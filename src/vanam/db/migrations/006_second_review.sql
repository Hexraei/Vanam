
CREATE TABLE second_review (
  id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES event(id),
  primary_action_id INTEGER NOT NULL REFERENCES review_action(id),
  reviewer_id INTEGER NOT NULL REFERENCES app_user(id), labels_json TEXT NOT NULL,
  agrees INTEGER NOT NULL, at TEXT NOT NULL
);
CREATE TRIGGER second_review_no_update BEFORE UPDATE ON second_review
BEGIN SELECT RAISE(ABORT, 'second_review is append-only'); END;
CREATE TRIGGER second_review_no_delete BEFORE DELETE ON second_review
BEGIN SELECT RAISE(ABORT, 'second_review is append-only'); END;
