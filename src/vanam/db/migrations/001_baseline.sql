-- Vanam baseline schema (docs/CONTEXT.md section 6).
-- Principles: content (media) is separate from occurrence (capture); originals immutable;
-- human decisions append-only; no hard deletes of media or decisions; times are UTC ISO-8601.
-- Deviations from CONTEXT.md section 6 are recorded in docs/DECISIONS.md.

CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);

CREATE TABLE app_user (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('ranger','range_officer','protection','admin')),
  password_hash TEXT NOT NULL,            -- scrypt, never plain, never PIN-only
  failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until TEXT, created_at TEXT NOT NULL
);

CREATE TABLE camera (
  id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT, lat REAL, lon REAL, notes TEXT
);

CREATE TABLE import_batch (
  id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
  source_label TEXT, source_path TEXT, operator_id INTEGER REFERENCES app_user(id),
  camera_id INTEGER REFERENCES camera(id),
  status TEXT NOT NULL CHECK(status IN ('running','complete','interrupted','partial','failed')),
  acknowledged_partial_by INTEGER REFERENCES app_user(id), acknowledged_at TEXT,
  training_use TEXT NOT NULL DEFAULT 'unknown' CHECK(training_use IN ('unknown','allowed','denied')),
  notes TEXT
);

-- Ledger of every directory entry seen, including ones that could not be hashed or copied.
CREATE TABLE ingest_file (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER NOT NULL REFERENCES import_batch(id),
  source_relpath TEXT NOT NULL,
  src_size INTEGER, src_mtime_ns INTEGER,
  src_sha256 TEXT,
  state TEXT NOT NULL CHECK(state IN ('seen','hashed','copied_verified','duplicate','skipped_type','source_unreadable','source_changed','copy_failed','hash_mismatch')),
  error TEXT, media_id INTEGER REFERENCES media(id), capture_id INTEGER REFERENCES capture(id),
  UNIQUE(batch_id, source_relpath)
);

CREATE TABLE media (
  id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL CHECK(kind IN ('image','video')), size_bytes INTEGER NOT NULL,
  stored_relpath TEXT NOT NULL,
  width INTEGER, height INTEGER, duration_s REAL, fps REAL,
  created_at TEXT NOT NULL
);

CREATE TABLE capture (
  id INTEGER PRIMARY KEY,
  media_id INTEGER NOT NULL REFERENCES media(id),
  batch_id INTEGER NOT NULL REFERENCES import_batch(id),
  camera_id INTEGER REFERENCES camera(id),
  original_filename TEXT NOT NULL, original_relpath TEXT,
  captured_raw TEXT, captured_source TEXT CHECK(captured_source IN ('exif','container','filesystem','none')),
  timestamp_quality TEXT NOT NULL CHECK(timestamp_quality IN ('exif','container','fs_fallback','unknown')),
  captured_utc TEXT,
  clock_offset_id INTEGER REFERENCES clock_offset(id),
  captured_corrected_utc TEXT,
  was_duplicate_content INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'imported' CHECK(state IN ('imported','analyzed','quarantined')),
  restricted INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE(batch_id, original_relpath)
);

CREATE TABLE clock_offset (
  id INTEGER PRIMARY KEY, camera_id INTEGER NOT NULL REFERENCES camera(id),
  batch_id INTEGER REFERENCES import_batch(id), offset_seconds INTEGER NOT NULL,
  reason TEXT NOT NULL, confirmed_by INTEGER NOT NULL REFERENCES app_user(id), confirmed_at TEXT NOT NULL,
  applies_from TEXT, applies_to TEXT, superseded_by INTEGER REFERENCES clock_offset(id)
);

CREATE TABLE job (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('ingest','extract_frames','detect','classify','group','audit_sample','export')),
  params_json TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('queued','running','done','failed','cancelled')),
  progress_json TEXT, error TEXT, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT
);

CREATE TABLE frame (
  id INTEGER PRIMARY KEY, media_id INTEGER NOT NULL REFERENCES media(id),
  frame_index INTEGER, t_offset_s REAL,
  extract_rule TEXT,
  frame_relpath TEXT,
  UNIQUE(media_id, frame_index, extract_rule)
);

CREATE TABLE model_run (
  id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
  adapter TEXT NOT NULL CHECK(adapter IN ('mock','stock','package')),
  detector_json TEXT NOT NULL,
  classifier_json TEXT,
  params_json TEXT NOT NULL, hardware_json TEXT, is_mock INTEGER NOT NULL
);

CREATE TABLE detection (
  id INTEGER PRIMARY KEY, frame_id INTEGER NOT NULL REFERENCES frame(id),
  model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  category TEXT NOT NULL CHECK(category IN ('animal','person','vehicle')),
  conf REAL NOT NULL, bbox_json TEXT NOT NULL
);

CREATE TABLE classification (
  id INTEGER PRIMARY KEY, detection_id INTEGER NOT NULL REFERENCES detection(id),
  rank INTEGER NOT NULL, label TEXT NOT NULL, score REAL NOT NULL, label_set_id TEXT NOT NULL
);

CREATE TABLE species (
  id INTEGER PRIMARY KEY, scientific_name TEXT UNIQUE, rank TEXT,
  common_en TEXT, common_ta TEXT, ta_verified INTEGER NOT NULL DEFAULT 0, is_other INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE label_map (
  label_set_id TEXT NOT NULL, model_label TEXT NOT NULL, species_id INTEGER REFERENCES species(id),
  needs_review INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(label_set_id, model_label)
);

CREATE TABLE grouping_run (
  id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, created_by INTEGER REFERENCES app_user(id),
  scope_batch_id INTEGER REFERENCES import_batch(id), gap_seconds INTEGER NOT NULL,
  fusion_rule TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('active','retired')),
  has_reviews INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE event (
  id INTEGER PRIMARY KEY, grouping_run_id INTEGER NOT NULL REFERENCES grouping_run(id),
  camera_id INTEGER REFERENCES camera(id), start_utc TEXT, end_utc TEXT,
  time_unknown INTEGER NOT NULL DEFAULT 0,
  priority_class TEXT NOT NULL DEFAULT 'normal' CHECK(priority_class IN ('protection','uncertain','normal','low')),
  review_state TEXT NOT NULL DEFAULT 'pending' CHECK(review_state IN ('pending','accepted','corrected','skipped','archived_auto')),
  has_person INTEGER NOT NULL DEFAULT 0, has_vehicle INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE event_capture (event_id INTEGER REFERENCES event(id), capture_id INTEGER REFERENCES capture(id), PRIMARY KEY(event_id,capture_id));

CREATE TABLE event_suggestion (
  id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES event(id), model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  label TEXT NOT NULL, label_set_id TEXT NOT NULL, fused_score REAL NOT NULL, rank INTEGER NOT NULL,
  fusion_rule TEXT NOT NULL
);
CREATE TABLE event_suggestion_evidence (suggestion_id INTEGER REFERENCES event_suggestion(id), detection_id INTEGER REFERENCES detection(id), PRIMARY KEY(suggestion_id,detection_id));

CREATE TABLE review_action (
  id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES event(id),
  action TEXT NOT NULL CHECK(action IN ('accept','reject','correct','skip','mark_empty','restore_from_archive')),
  user_id INTEGER NOT NULL REFERENCES app_user(id), at TEXT NOT NULL,
  note TEXT, supersedes_id INTEGER REFERENCES review_action(id)
);
CREATE TABLE event_observation (
  id INTEGER PRIMARY KEY, review_action_id INTEGER NOT NULL REFERENCES review_action(id),
  species_id INTEGER REFERENCES species(id), free_text_label TEXT,
  count_note INTEGER,
  detection_id INTEGER REFERENCES detection(id),
  CHECK((species_id IS NOT NULL) <> (free_text_label IS NOT NULL))
);
CREATE TABLE event_rejection (
  id INTEGER PRIMARY KEY, review_action_id INTEGER NOT NULL REFERENCES review_action(id),
  species_id INTEGER REFERENCES species(id), free_text_label TEXT, suggestion_id INTEGER REFERENCES event_suggestion(id),
  CHECK((species_id IS NOT NULL) <> (free_text_label IS NOT NULL))
);

CREATE TABLE dataset_version (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL, created_by INTEGER REFERENCES app_user(id),
  rules_json TEXT NOT NULL, counts_json TEXT NOT NULL, manifest_sha256 TEXT NOT NULL
);
CREATE TABLE dataset_item (
  id INTEGER PRIMARY KEY, dataset_id INTEGER NOT NULL REFERENCES dataset_version(id),
  event_id INTEGER NOT NULL REFERENCES event(id), detection_id INTEGER REFERENCES detection(id),
  label_json TEXT NOT NULL, split TEXT NOT NULL CHECK(split IN ('train','val','calibration','test_frozen')),
  quality_tier TEXT NOT NULL CHECK(quality_tier IN ('gold','confirmed','weak','unlabelled_reject')),
  review_action_id INTEGER NOT NULL REFERENCES review_action(id)
);
CREATE TABLE dataset_item_invalidation (
  id INTEGER PRIMARY KEY, dataset_item_id INTEGER NOT NULL REFERENCES dataset_item(id), review_action_id INTEGER REFERENCES review_action(id),
  reason TEXT NOT NULL CHECK(reason IN ('undo','label_corrected','second_reviewer_disagrees','permission_revoked','restricted','other')),
  detail TEXT, invalidated_by INTEGER REFERENCES app_user(id), invalidated_at TEXT NOT NULL
);
CREATE TABLE split_assignment (
  group_key TEXT PRIMARY KEY, split TEXT NOT NULL CHECK(split IN ('train','val','calibration','test_frozen')),
  seed TEXT NOT NULL, created_at TEXT NOT NULL, camera_id INTEGER REFERENCES camera(id), start_utc TEXT, end_utc TEXT
);
CREATE TABLE split_group_member (event_id INTEGER NOT NULL REFERENCES event(id), group_key TEXT NOT NULL REFERENCES split_assignment(group_key), PRIMARY KEY(event_id));
CREATE TABLE candidate_model (
  id INTEGER PRIMARY KEY, package_name TEXT NOT NULL, package_version TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('detector','classifier')),
  weights_sha256 TEXT NOT NULL, dataset_id INTEGER REFERENCES dataset_version(id), licence_chain_ok INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK(status IN ('proposed','evaluating','passed','failed','active','retired')), created_at TEXT NOT NULL
);
CREATE TABLE evaluation_result (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL REFERENCES candidate_model(id), compared_to_candidate_id INTEGER REFERENCES candidate_model(id),
  test_set TEXT NOT NULL, metrics_json TEXT NOT NULL, passed INTEGER, evaluated_at TEXT NOT NULL, evaluated_by INTEGER REFERENCES app_user(id)
);
CREATE TABLE model_activation (
  id INTEGER PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('detector','classifier')), candidate_id INTEGER NOT NULL REFERENCES candidate_model(id),
  previous_candidate_id INTEGER REFERENCES candidate_model(id), activated_by INTEGER NOT NULL REFERENCES app_user(id), activated_at TEXT NOT NULL, reason TEXT
);

CREATE TABLE archive_decision (
  id INTEGER PRIMARY KEY, capture_id INTEGER NOT NULL REFERENCES capture(id),
  frame_id INTEGER NOT NULL REFERENCES frame(id), model_run_id INTEGER NOT NULL REFERENCES model_run(id),
  calibration_id TEXT NOT NULL, threshold REAL NOT NULL, decided_at TEXT NOT NULL,
  audit_sampled INTEGER NOT NULL DEFAULT 0,
  audit_result TEXT CHECK(audit_result IN ('empty_confirmed','animal_found','person_found','vehicle_found')),
  audited_by INTEGER REFERENCES app_user(id), restored_at TEXT
);

CREATE TABLE audit_log (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER, before_json TEXT, after_json TEXT
);
CREATE TABLE app_setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- Addition (DECISIONS.md D-004): per-file record of verified second copies (ingest --backup-to, vanam backup).
CREATE TABLE backup_copy (
  id INTEGER PRIMARY KEY, media_id INTEGER NOT NULL REFERENCES media(id),
  target_root TEXT NOT NULL, target_relpath TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('verified','failed')),
  error TEXT, at TEXT NOT NULL
);

CREATE INDEX ix_media_sha ON media(sha256);
CREATE INDEX ix_capture_media ON capture(media_id);
CREATE INDEX ix_capture_cam_time ON capture(camera_id, captured_corrected_utc, captured_utc);
CREATE INDEX ix_frame_media ON frame(media_id);
CREATE INDEX ix_det_frame ON detection(frame_id);
CREATE INDEX ix_event_run ON event(grouping_run_id, priority_class, review_state);
CREATE INDEX ix_review_event ON review_action(event_id);
CREATE INDEX ix_ingest_file_batch_state ON ingest_file(batch_id, state);
CREATE INDEX ix_backup_media ON backup_copy(media_id, target_root);
CREATE INDEX ix_import_batch_source ON import_batch(source_path, status);

-- ---------------------------------------------------------------------------
-- Append-only enforcement
-- ---------------------------------------------------------------------------
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER review_action_no_update BEFORE UPDATE ON review_action BEGIN SELECT RAISE(ABORT, 'review_action is append-only'); END;
CREATE TRIGGER review_action_no_delete BEFORE DELETE ON review_action BEGIN SELECT RAISE(ABORT, 'review_action is append-only'); END;
CREATE TRIGGER event_observation_no_update BEFORE UPDATE ON event_observation BEGIN SELECT RAISE(ABORT, 'event_observation is append-only'); END;
CREATE TRIGGER event_observation_no_delete BEFORE DELETE ON event_observation BEGIN SELECT RAISE(ABORT, 'event_observation is append-only'); END;
CREATE TRIGGER event_rejection_no_update BEFORE UPDATE ON event_rejection BEGIN SELECT RAISE(ABORT, 'event_rejection is append-only'); END;
CREATE TRIGGER event_rejection_no_delete BEFORE DELETE ON event_rejection BEGIN SELECT RAISE(ABORT, 'event_rejection is append-only'); END;
CREATE TRIGGER dataset_version_no_update BEFORE UPDATE ON dataset_version BEGIN SELECT RAISE(ABORT, 'dataset_version is append-only'); END;
CREATE TRIGGER dataset_version_no_delete BEFORE DELETE ON dataset_version BEGIN SELECT RAISE(ABORT, 'dataset_version is append-only'); END;
CREATE TRIGGER dataset_item_no_update BEFORE UPDATE ON dataset_item BEGIN SELECT RAISE(ABORT, 'dataset_item is append-only'); END;
CREATE TRIGGER dataset_item_no_delete BEFORE DELETE ON dataset_item BEGIN SELECT RAISE(ABORT, 'dataset_item is append-only'); END;
CREATE TRIGGER dataset_item_invalidation_no_update BEFORE UPDATE ON dataset_item_invalidation BEGIN SELECT RAISE(ABORT, 'dataset_item_invalidation is append-only'); END;
CREATE TRIGGER dataset_item_invalidation_no_delete BEFORE DELETE ON dataset_item_invalidation BEGIN SELECT RAISE(ABORT, 'dataset_item_invalidation is append-only'); END;
CREATE TRIGGER split_assignment_no_update BEFORE UPDATE ON split_assignment BEGIN SELECT RAISE(ABORT, 'split_assignment is append-only'); END;
CREATE TRIGGER split_assignment_no_delete BEFORE DELETE ON split_assignment BEGIN SELECT RAISE(ABORT, 'split_assignment is append-only'); END;

-- clock_offset: only superseded_by may be set, and only once (NULL -> value).
CREATE TRIGGER clock_offset_limited_update BEFORE UPDATE ON clock_offset
WHEN NEW.id IS NOT OLD.id OR NEW.camera_id IS NOT OLD.camera_id OR NEW.batch_id IS NOT OLD.batch_id
  OR NEW.offset_seconds IS NOT OLD.offset_seconds OR NEW.reason IS NOT OLD.reason
  OR NEW.confirmed_by IS NOT OLD.confirmed_by OR NEW.confirmed_at IS NOT OLD.confirmed_at
  OR NEW.applies_from IS NOT OLD.applies_from OR NEW.applies_to IS NOT OLD.applies_to
  OR OLD.superseded_by IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'clock_offset rows are immutable except setting superseded_by once'); END;
CREATE TRIGGER clock_offset_no_delete BEFORE DELETE ON clock_offset BEGIN SELECT RAISE(ABORT, 'clock_offset is append-only'); END;

-- media: identity columns immutable; probe fields (width/height/duration_s/fps) may be filled once.
CREATE TRIGGER media_limited_update BEFORE UPDATE ON media
WHEN NEW.id IS NOT OLD.id OR NEW.sha256 IS NOT OLD.sha256 OR NEW.kind IS NOT OLD.kind
  OR NEW.size_bytes IS NOT OLD.size_bytes OR NEW.stored_relpath IS NOT OLD.stored_relpath
  OR NEW.created_at IS NOT OLD.created_at
  OR (OLD.width IS NOT NULL AND NEW.width IS NOT OLD.width)
  OR (OLD.height IS NOT NULL AND NEW.height IS NOT OLD.height)
  OR (OLD.duration_s IS NOT NULL AND NEW.duration_s IS NOT OLD.duration_s)
  OR (OLD.fps IS NOT NULL AND NEW.fps IS NOT OLD.fps)
BEGIN SELECT RAISE(ABORT, 'media identity is immutable; probe fields may only be filled once'); END;
CREATE TRIGGER media_no_delete BEFORE DELETE ON media BEGIN SELECT RAISE(ABORT, 'media is append-only'); END;

-- Occurrences and ingest ledger may change state but are never deleted.
CREATE TRIGGER capture_no_delete BEFORE DELETE ON capture BEGIN SELECT RAISE(ABORT, 'capture rows are never deleted'); END;
CREATE TRIGGER import_batch_no_delete BEFORE DELETE ON import_batch BEGIN SELECT RAISE(ABORT, 'import_batch rows are never deleted'); END;
CREATE TRIGGER ingest_file_no_delete BEFORE DELETE ON ingest_file BEGIN SELECT RAISE(ABORT, 'ingest_file rows are never deleted'); END;
CREATE TRIGGER backup_copy_no_delete BEFORE DELETE ON backup_copy BEGIN SELECT RAISE(ABORT, 'backup_copy rows are never deleted'); END;
