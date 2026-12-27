"""The empty-frame rule in the app (D-220): which photos "the model says are empty".

`[model] empty_rule = "on"` makes `vanam analyze` apply EmptyRule (src/vanam/empty_rule.py, the
same function `vanam eval` uses) to each analysed photo, after detection and classification, and
store the verdict in frame_empty_rule. Nothing is deleted or edited: detections and
classifications stay as the models wrote them, and the verdict is a new row.

An event is "model says empty" when it has photos, every one of them has a current verdict of 1,
nobody has acted on it (any review action, or a ranger's "there is an animal"), it shows no person
or vehicle and none of its captures is restricted. Such events leave the default review queue and
the animal-event counts and are listed under "Model says empty" instead. With the rule off the
SQL below is the constant 0, so nothing changes for projects that do not turn it on.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence

from vanam.config import Config
from vanam.db.repo import audit, transaction
from vanam.empty_rule import EmptyRule
from vanam.project import Project
from vanam.timeutil import now_utc

RULE_VERSION = "empty-v1"

# An event (`e`) the rule marks empty and nobody has acted on.
_MODEL_EMPTY_ON = """(e.has_person = 0 AND e.has_vehicle = 0
  AND NOT EXISTS (SELECT 1 FROM review_action ra WHERE ra.event_id = e.id)
  AND COALESCE((SELECT d.action FROM empty_decision d WHERE d.event_id = e.id
                ORDER BY d.id DESC LIMIT 1), '') != 'not_empty'
  AND EXISTS (SELECT 1 FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
              JOIN frame f ON f.media_id = c.media_id WHERE ec.event_id = e.id)
  AND NOT EXISTS (SELECT 1 FROM event_capture ec JOIN capture c ON c.id = ec.capture_id
                  JOIN frame f ON f.media_id = c.media_id
                  WHERE ec.event_id = e.id AND (c.restricted = 1 OR COALESCE(
                    (SELECT r.empty_by_rule FROM frame_empty_rule r WHERE r.frame_id = f.id
                     ORDER BY r.id DESC LIMIT 1), 0) = 0)))"""


def rule_of(cfg: Config) -> EmptyRule:
    return EmptyRule(alarm_conf=cfg.empty_alarm_conf, blank_score=cfg.empty_blank_score,
                     blank_max_conf=cfg.empty_blank_max_conf)


def rule_json(cfg: Config) -> str:
    """The rule and its version as stored with each verdict."""
    return json.dumps({"version": RULE_VERSION, **rule_of(cfg).as_meta()}, sort_keys=True,
                      separators=(",", ":"))


def model_empty_sql(cfg: Config) -> str:
    """SQL condition on event alias `e`: the rule marks it empty. Constant 0 when off."""
    return _MODEL_EMPTY_ON if cfg.empty_rule == "on" else "0"


def apply_rule(project: Project, run_id: int, *, actor: str) -> int:
    """Give every analysed photo of the run a verdict under the configured rule. Returns the
    number of new verdict rows. Runs again harmlessly: a photo that already has a verdict under
    the same rule is left alone. Mock runs get none (their blank label is invented)."""
    cfg = project.config
    if cfg.empty_rule != "on":
        return 0
    conn = project.conn
    run = conn.execute("SELECT is_mock FROM model_run WHERE id=?", (run_id,)).fetchone()
    if run is None or run["is_mock"]:
        return 0
    assert cfg.classify_min_conf is not None
    floor = cfg.protection_conf if cfg.protection_conf is not None else cfg.classify_min_conf
    rule, key = rule_of(cfg), rule_json(cfg)
    frames = [r[0] for r in conn.execute(
        "SELECT a.frame_id FROM frame_analysis a JOIN frame_analysis b ON b.frame_id=a.frame_id "
        "AND b.model_run_id=a.model_run_id AND b.stage='classify' AND b.state='done' "
        "WHERE a.model_run_id=? AND a.stage='detect' AND a.state='done' AND NOT EXISTS ("
        "SELECT 1 FROM frame_empty_rule r WHERE r.frame_id=a.frame_id AND r.model_run_id=? "
        "AND r.rule_json=?) ORDER BY a.frame_id", (run_id, run_id, key))]
    written = flagged = 0
    for i in range(0, len(frames), 500):
        part: Sequence[int] = frames[i:i + 500]
        with transaction(conn):
            for fid in part:
                verdict = _verdict(conn, fid, run_id, rule, floor)
                conn.execute(
                    "INSERT OR IGNORE INTO frame_empty_rule(frame_id, model_run_id, "
                    "empty_by_rule, rule_json, at) VALUES (?, ?, ?, ?, ?)",
                    (fid, run_id, int(verdict), key, now_utc()))
                written += 1
                flagged += int(verdict)
    if written:
        with transaction(conn):
            audit(conn, actor, "empty_rule_applied", "model_run", run_id,
                  after={"rule": json.loads(key), "photos": written, "model_says_empty": flagged})
    return written


def _verdict(conn: sqlite3.Connection, frame_id: int, run_id: int, rule: EmptyRule,
             floor: float) -> bool:
    best = conn.execute(
        "SELECT COALESCE(max(CASE WHEN category='animal' THEN conf END), 0.0) AS animal, "
        "COALESCE(max(CASE WHEN category IN ('person','vehicle') THEN conf END), 0.0) AS prot "
        "FROM detection WHERE frame_id=? AND model_run_id=?", (frame_id, run_id)).fetchone()
    restricted = conn.execute(
        "SELECT 1 FROM frame f JOIN capture c ON c.media_id=f.media_id "
        "WHERE f.id=? AND c.restricted=1 LIMIT 1", (frame_id,)).fetchone()
    top = conn.execute(
        "SELECT k.label, k.score FROM classification k JOIN detection d ON d.id=k.detection_id "
        "WHERE d.frame_id=? AND d.model_run_id=? AND k.rank=1 AND d.category='animal' "
        "ORDER BY d.conf DESC, d.id LIMIT 1", (frame_id, run_id)).fetchone()
    label, score = (top["label"], top["score"]) if top else ("", 0.0)
    protected = best["prot"] >= floor or restricted is not None
    return rule.says_empty(best["animal"], label, score, protected=protected)


class RestoreError(Exception):
    pass


def is_model_empty(conn: sqlite3.Connection, cfg: Config, event_id: int) -> bool:
    row = conn.execute(f"SELECT {model_empty_sql(cfg)} FROM event e WHERE e.id=?",
                       (event_id,)).fetchone()
    return bool(row and row[0])


def put_back(project: Project, event_id: int, *, user_id: int, actor: str) -> None:
    """A ranger says there is an animal: the event returns to the queue (appends a decision)."""
    conn = project.conn
    with transaction(conn):
        if not is_model_empty(conn, project.config, event_id):
            raise RestoreError("this event is not marked 'Model says empty'")
        conn.execute("INSERT INTO empty_decision(event_id, action, user_id, at) "
                     "VALUES (?, 'not_empty', ?, ?)", (event_id, user_id, now_utc()))
        audit(conn, actor, "empty_put_back", "event", event_id)


def undo_put_back(project: Project, event_id: int, *, user_id: int, actor: str) -> None:
    """Take back 'there is an animal': the event is 'Model says empty' again."""
    conn = project.conn
    with transaction(conn):
        last = conn.execute("SELECT action FROM empty_decision WHERE event_id=? "
                            "ORDER BY id DESC LIMIT 1", (event_id,)).fetchone()
        if last is None or last["action"] != "not_empty":
            raise RestoreError("nothing to undo for this event")
        conn.execute("INSERT INTO empty_decision(event_id, action, user_id, at) "
                     "VALUES (?, 'undo_not_empty', ?, ?)", (event_id, user_id, now_utc()))
        audit(conn, actor, "empty_put_back_undone", "event", event_id)


def count_model_empty(project: Project, *, camera: str | None = None) -> int:
    """Pending events marked 'Model says empty' in the active grouping run, never restricted."""
    from vanam.review import active_run_id
    row = project.conn.execute(
        f"SELECT count(*) FROM event e LEFT JOIN camera c ON c.id=e.camera_id "
        f"WHERE e.grouping_run_id=? AND e.review_state='pending' "
        f"AND {model_empty_sql(project.config)} AND (? IS NULL OR c.code=?)",
        (active_run_id(project.conn) or -1, camera, camera)).fetchone()
    return int(row[0])
