-- Queue and standing-action lookups at card scale (20k events): top suggestion per event,
-- "is this action undone?" (supersedes_id), and "already second-reviewed?".
CREATE INDEX IF NOT EXISTS ix_suggestion_event_rank ON event_suggestion(event_id, rank);
CREATE INDEX IF NOT EXISTS ix_review_supersedes ON review_action(supersedes_id);
CREATE INDEX IF NOT EXISTS ix_second_review_event ON second_review(event_id);
CREATE INDEX IF NOT EXISTS ix_event_run_state ON event(grouping_run_id, review_state);
