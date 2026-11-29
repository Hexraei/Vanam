-- M4 follow-up (D-037): per-event detection-coverage marking so partial or zero analysis is
-- never presented as a complete event or an archive recommendation.
ALTER TABLE event ADD COLUMN analysis_coverage TEXT NOT NULL DEFAULT 'complete'
  CHECK(analysis_coverage IN ('complete','partial','none'));
