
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

CREATE TABLE prediction_set (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL REFERENCES candidate_model(id),
  role TEXT NOT NULL CHECK(role IN ('detector','classifier')),
  generated_at TEXT NOT NULL, generated_by INTEGER REFERENCES app_user(id),
  generator_version TEXT NOT NULL, schema_version INTEGER NOT NULL,
  weights_sha256 TEXT NOT NULL, truth_snapshot_sha256 TEXT NOT NULL,
  predictions_json TEXT NOT NULL, predictions_sha256 TEXT NOT NULL,
  model_run_id INTEGER REFERENCES model_run(id)
);
CREATE TRIGGER prediction_set_no_update BEFORE UPDATE ON prediction_set
BEGIN SELECT RAISE(ABORT, 'prediction_set is append-only'); END;
CREATE TRIGGER prediction_set_no_delete BEFORE DELETE ON prediction_set
BEGIN SELECT RAISE(ABORT, 'prediction_set is append-only'); END;
