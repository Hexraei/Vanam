"""Immutable, consent-gated learning manifests. Frozen labels stay in the local DB.

Exports are label/reference manifests, not a copy of department media. Crop labels need
an explicit detection link, never an event-level inference. No training occurs here.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.review import _latest_action
from vanam.splits import event_split
from vanam.timeutil import now_utc


class DatasetError(Exception):
    pass


def invalidate_action(conn: Any, action_id: int, *, reason: str,
                      user_id: int, marker_id: int | None = None) -> None:
    conn.execute(
        "INSERT INTO dataset_item_invalidation(dataset_item_id, review_action_id, reason, "
        "invalidated_by, invalidated_at) SELECT di.id, ?, ?, ?, ? FROM dataset_item di "
        "WHERE di.review_action_id=? AND NOT EXISTS (SELECT 1 FROM "
        "dataset_item_invalidation inv WHERE inv.dataset_item_id=di.id)",
        (marker_id, reason, user_id, now_utc(), action_id))


def reconcile_invalidations(p: Project) -> int:
    """Append current permission/privacy invalidations. Old files stay immutable."""
    count = 0
    with transaction(p.conn):
        for item in p.conn.execute(
            "SELECT di.id, di.event_id FROM dataset_item di WHERE NOT EXISTS "
            "(SELECT 1 FROM dataset_item_invalidation inv WHERE inv.dataset_item_id=di.id)"
        ).fetchall():
            rows = p.conn.execute(
                "SELECT c.restricted, b.training_use FROM event_capture ec "
                "JOIN capture c ON c.id=ec.capture_id JOIN import_batch b ON b.id=c.batch_id "
                "WHERE ec.event_id=?", (item["event_id"],)).fetchall()
            reason = None
            if any(r["training_use"] != "allowed" for r in rows):
                reason = "permission_revoked"
            if any(r["restricted"] for r in rows):
                reason = "restricted"
            if reason:
                p.conn.execute(
                    "INSERT INTO dataset_item_invalidation(dataset_item_id, reason, "
                    "invalidated_at) VALUES (?, ?, ?)", (item["id"], reason, now_utc()))
                count += 1
    return count


def export_dataset(p: Project, out: Path, *, user_id: int | None = None) -> Path:
    if out.exists():
        raise DatasetError("output already exists; immutable exports need a new folder")
    reconcile_invalidations(p)
    events = p.conn.execute(
        "SELECT e.* FROM event e JOIN grouping_run g ON g.id=e.grouping_run_id "
        "WHERE g.status='active' ORDER BY e.id").fetchall()
    items: list[dict[str, Any]] = []
    blocked = 0
    for event in events:
        action = _latest_action(p.conn, event["id"])
        if action is None or action["action"] not in ("accept", "correct", "reject", "mark_empty"):
            continue
        captures = p.conn.execute(
            "SELECT c.*, b.training_use, m.sha256, m.stored_relpath FROM event_capture ec "
            "JOIN capture c ON c.id=ec.capture_id JOIN import_batch b ON b.id=c.batch_id "
            "JOIN media m ON m.id=c.media_id WHERE ec.event_id=? ORDER BY c.id",
            (event["id"],)).fetchall()
        if not captures or any(c["training_use"] != "allowed" for c in captures):
            blocked += 1
            continue
        if event["has_person"] or event["has_vehicle"] or any(c["restricted"] for c in captures):
            continue
        split = event_split(p.conn, event["id"])
        if split is None:
            raise DatasetError("missing split assignment; run vanam splits assign first")
        invalid = p.conn.execute(
            "SELECT 1 FROM dataset_item di JOIN dataset_item_invalidation inv ON "
            "inv.dataset_item_id=di.id WHERE di.review_action_id=? LIMIT 1",
            (action["id"],)).fetchone()
        disagreed = p.conn.execute(
            "SELECT 1 FROM second_review WHERE primary_action_id=? AND agrees=0",
            (action["id"],)).fetchone()
        if invalid or disagreed:
            continue
        reviewer = p.conn.execute("SELECT name, role FROM app_user WHERE id=?",
                                  (action["user_id"],)).fetchone()
        observations = p.conn.execute(
            "SELECT eo.*, COALESCE(s.scientific_name, eo.free_text_label) label "
            "FROM event_observation eo LEFT JOIN species s ON s.id=eo.species_id "
            "WHERE eo.review_action_id=? ORDER BY eo.id", (action["id"],)).fetchall()
        suggestions = [dict(r) for r in p.conn.execute(
            "SELECT s.label, s.fused_score, s.model_run_id, mr.detector_json, "
            "mr.classifier_json, mr.is_mock FROM event_suggestion s JOIN model_run mr "
            "ON mr.id=s.model_run_id WHERE s.event_id=? ORDER BY s.rank", (event["id"],))]
        base = {"event_id": event["id"], "split": split, "review_action_id": action["id"],
                "reviewer_id": action["user_id"], "reviewer_role": reviewer["role"],
                "reviewed_at": action["at"], "action": action["action"],
                "grouping_run_id": event["grouping_run_id"], "camera_id": event["camera_id"],
                "media": [{"sha256": c["sha256"], "stored_relpath": c["stored_relpath"],
                           "timestamp_quality": c["timestamp_quality"]} for c in captures],
                "suggestions": suggestions}
        if action["action"] == "reject":
            items.append(dict(base, detection_id=None, labels=[], quality_tier="unlabelled_reject"))
            continue
        if action["action"] == "mark_empty":
            items.append(dict(base, detection_id=None, labels=[], quality_tier="weak"))
            continue
        for obs in observations:
            did = obs["detection_id"]
            if did is not None:
                valid = p.conn.execute(
                    "SELECT 1 FROM detection d JOIN frame f ON f.id=d.frame_id "
                    "JOIN capture c ON c.media_id=f.media_id JOIN event_capture ec ON "
                    "ec.capture_id=c.id WHERE d.id=? AND ec.event_id=?",
                    (did, event["id"])).fetchone()
                if not valid:
                    raise DatasetError("crop label refers to detection outside the event")
            agreement = p.conn.execute(
                "SELECT 1 FROM second_review WHERE primary_action_id=? AND agrees=1",
                (action["id"],)).fetchone()
            tier = "weak" if did is None else (
                "gold" if agreement or reviewer["role"] in ("range_officer", "admin")
                else "confirmed")
            extra: dict[str, Any] = {}
            if did is not None and p.conn.execute(
                    "SELECT 1 FROM detection_copy WHERE detection_id=?", (did,)).fetchone():
                # A box copied by the burst reuse gate (D-056) can lag a moving animal: the
                # label stays in the manifest as weak, never as a training crop.
                tier = "weak"
                extra["box_copied"] = True
            items.append(dict(base, detection_id=did, labels=[obs["label"]], quality_tier=tier,
                              **extra))
    if not items:
        if blocked:
            raise DatasetError(f"consent blocks {blocked} event(s); training_use must be allowed")
        raise DatasetError("no eligible labelled events")
    rules = {"schema": 1, "consent": "allowed", "restricted": "excluded",
             "crop_tiers": ["gold", "confirmed"], "test_frozen": "local DB only",
             "event_labels": "weak, never copied to crops", "excluded_consent_events": blocked,
             "copied_boxes": "burst-reuse copied detections are weak, never crops"}
    # Frozen content never leaves the database in any export file.
    portable = [r for r in items if r["split"] != "test_frozen"]
    payload = json.dumps({"rules": rules, "items": portable}, sort_keys=True, indent=2) + "\n"
    digest = hashlib.sha256(payload.encode()).hexdigest()
    name = "ds-" + now_utc().replace(":", "").replace(".", "") + "-" + digest[:8]
    out.mkdir(parents=True)
    try:
        (out / "manifest.json").write_text(payload, encoding="utf-8")
        for filename, selected in (
            ("crop_labels.jsonl", [r for r in portable if r["split"] in ("train", "val")
                                   and r["detection_id"] is not None
                                   and r["quality_tier"] in ("gold", "confirmed")]),
            ("event_labels.jsonl", [r for r in portable if r["split"] in ("train", "val")
                                    and r["detection_id"] is None and r["labels"]]),
            ("calibration_labels.jsonl", [r for r in portable if r["split"] == "calibration"]),
            ("relabel_queue.jsonl", [r for r in portable
                                     if r["quality_tier"] == "unlabelled_reject"]),
        ):
            (out / filename).write_text(
                "".join(json.dumps(r, sort_keys=True) + "\n" for r in selected), encoding="utf-8")
        (out / "README.md").write_text(
            f"# {name}\n\nLabel/reference manifest only, not copied media.\n"
            "Human-confirmed is not guaranteed ground truth. Event labels are weak.\n"
            "Calibration labels must never train weights. Frozen test labels remain local.\n"
            "Source media licences and department authority are NOT verified by consent flags.\n"
            "Get department permission before transferring these references or source images.\n"
            "Run vanam dataset-invalidations before using an older version. Nothing auto-deletes.\n"
            f"\nManifest SHA256: {digest}\n", encoding="utf-8")
        with transaction(p.conn):
            cur = p.conn.execute(
                "INSERT INTO dataset_version(name, created_at, created_by, rules_json, "
                "counts_json, manifest_sha256) VALUES (?, ?, ?, ?, ?, ?)",
                (name, now_utc(), user_id, json.dumps(rules, sort_keys=True),
                 json.dumps({"items": len(items), "portable": len(portable)}), digest))
            for item in items:
                p.conn.execute(
                    "INSERT INTO dataset_item(dataset_id,event_id,detection_id,label_json,split,"
                    "quality_tier,review_action_id) VALUES (?,?,?,?,?,?,?)",
                    (cur.lastrowid, item["event_id"], item["detection_id"],
                     json.dumps(item, sort_keys=True), item["split"], item["quality_tier"],
                     item["review_action_id"]))
            audit(p.conn, "cli" if user_id is None else f"user:{user_id}",
                  "dataset_export", "dataset_version", cur.lastrowid,
                  after={"name": name, "sha256": digest})
    except BaseException:
        # Keep partial output for diagnosis rather than silently deleting files.
        (out / "INCOMPLETE").write_text("Export failed. Do not use this folder.\n")
        raise
    return out
