"""`vanam` command line. Output is plain ASCII so it renders on any Windows console."""

from __future__ import annotations

import getpass
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from vanam.analyze import AnalyzeError, AnalyzeResult, analyze
from vanam.archive.audit_sample import (
    AUDIT_RESULTS,
    AuditError,
    audit_report,
    draw_sample,
    record_result,
)
from vanam.archive.policy import ArchiveError, apply_archive, plan_archive, restore_event
from vanam.backup import BackupError, backup_media, backup_project, second_copy_status
from vanam.batches import BatchError, acknowledge_batch, list_batches
from vanam.cameras import CameraError, add_camera, assign_batch_camera, list_cameras
from vanam.config import ConfigError
from vanam.db.repo import transaction
from vanam.events.fusion import FusionError, fuse_events
from vanam.events.grouping import GroupError, group_events
from vanam.ingest.run import DONE_STATES, IngestError, ingest
from vanam.offsets import (
    OffsetError,
    OffsetPlan,
    confirm_offset,
    list_offsets,
    offset_from_clock_reading,
    plan_offset,
    plan_replacement,
    suggest_offsets,
)
from vanam.project import Project, ProjectError, init_project, open_project
from vanam.timestamps import (
    fill_missing_times,
    local_to_utc_iso,
    time_quality_summary,
    utc_iso_to_local,
)
from vanam.timeutil import now_utc
from vanam.users import (
    ROLES,
    AuthError,
    UserError,
    add_user,
    authenticate,
)
from vanam.verify import VerifyReport, record_verify_run, verify
from vanam.video.frames import ExtractResult, FrameError, extract_frames

app = typer.Typer(no_args_is_help=True, add_completion=False,
                  help="Vanam: offline camera-trap ingest and review (proposal stage).")
camera_app = typer.Typer(no_args_is_help=True, help="Manage cameras (deployments).")
user_app = typer.Typer(no_args_is_help=True, help="Manage local users.")
batch_app = typer.Typer(no_args_is_help=True, help="Act on one import batch.")
offset_app = typer.Typer(no_args_is_help=True,
                         help="Camera clock offsets: preview, confirm, replace, suggest.")
app.add_typer(camera_app, name="camera")
app.add_typer(offset_app, name="offset")
app.add_typer(user_app, name="user")
app.add_typer(batch_app, name="batch")


def _os_actor() -> str:
    try:
        return f"os:{getpass.getuser()}"
    except Exception:
        return "os:unknown"


def _fail(message: str, code: int = 1) -> typer.Exit:
    typer.echo(f"ERROR: {message}", err=True)
    return typer.Exit(code)


@app.callback()
def main(ctx: typer.Context,
         project: Annotated[Path | None, typer.Option(
             "--project", "-p", envvar="VANAM_PROJECT",
             help="Project folder (default: current folder or a parent).")] = None) -> None:
    ctx.obj = project


def _open(ctx: typer.Context) -> Project:
    try:
        return open_project(ctx.obj or Path.cwd())
    except (ProjectError, ConfigError) as e:
        raise _fail(str(e)) from e


@app.command()
def init(path: Annotated[Path, typer.Argument(help="Folder to create the project in.")],
         name: Annotated[str, typer.Option(help="Division or project name.")],
         mock: Annotated[bool, typer.Option(
             "--mock", help="Use the fake test models instead of the real ones.")] = False,
         ) -> None:
    """Create a new project folder: config, database and storage folders."""
    try:
        root = init_project(path, name=name, mock=mock)
    except ProjectError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Created Vanam project at {root}")
    if mock:
        typer.echo("MOCK models selected: outputs are fake and cannot be used for reports.")
    else:
        from vanam.models.weights import FETCH_COMMAND, detector_state

        if not detector_state(verify=False).present:
            typer.echo(f"The real models are not installed yet. Run '{FETCH_COMMAND}' once "
                       "(needs internet) before 'vanam serve' or 'vanam analyze'.")
    typer.echo("Edit vanam.toml to set [UNKNOWN] values (for example the event time gap) "
               "with the division.")


@camera_app.command("add")
def camera_add(ctx: typer.Context, code: str,
               name: Annotated[str | None, typer.Option()] = None,
               lat: Annotated[float | None, typer.Option()] = None,
               lon: Annotated[float | None, typer.Option()] = None) -> None:
    """Register a camera by its code."""
    proj = _open(ctx)
    try:
        add_camera(proj, code, name=name, lat=lat, lon=lon, actor=_os_actor())
    except CameraError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Added camera {code}")


@camera_app.command("list")
def camera_list(ctx: typer.Context) -> None:
    """List cameras."""
    proj = _open(ctx)
    for c in list_cameras(proj.conn):
        typer.echo(f"{c['code']:12s} {c['name'] or ''}")


@user_app.command("add")
def user_add(ctx: typer.Context, name: str,
             role: Annotated[str, typer.Option(help=f"One of: {', '.join(ROLES)}")]) -> None:
    """Add a local user (password is prompted, stored only as a scrypt hash)."""
    proj = _open(ctx)
    password = typer.prompt("Password", hide_input=True, confirmation_prompt=True)
    try:
        add_user(proj, name, role, password, actor=_os_actor())
    except UserError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Added user {name} ({role})")


@app.command("ingest")
def ingest_cmd(
        ctx: typer.Context,
        source: Annotated[Path, typer.Option(help="Card or folder to import (never modified).")],
        camera: Annotated[str | None, typer.Option(help="Camera code for this card.")] = None,
        label: Annotated[str | None, typer.Option(help="Free-text label for this import.")] = None,
        backup_to: Annotated[Path | None, typer.Option(
            "--backup-to", help="Also write hash-verified copies to this second disk.")] = None,
) -> None:
    """Copy a card into the project with checksums. Rerun the same command to resume."""
    proj = _open(ctx)
    try:
        result = ingest(proj, source, camera=camera, label=label, actor=_os_actor())
    except IngestError as e:
        raise _fail(str(e)) from e

    r = result.recovery
    if r.interrupted_batches:
        typer.echo(f"Recovered interrupted batch(es): {r.interrupted_batches}")
    if r.temps_adopted or r.temps_deleted or r.quarantined:
        typer.echo(f"Crash leftovers: {len(r.temps_adopted)} verified temp file(s) adopted, "
                   f"{len(r.temps_deleted)} incomplete temp file(s) removed, "
                   f"{len(r.quarantined)} file(s) moved to quarantine/")

    verb = "Resumed" if result.resumed else "Imported"
    typer.echo(f"{verb} batch {result.batch_id}: {result.status}")
    for state in sorted(result.counts):
        typer.echo(f"  {state:18s} {result.counts[state]}")
    typer.echo(f"  new content files  {result.new_media}")
    typer.echo(f"  new captures       {result.new_captures}")
    _echo_time_quality(proj, result.batch_id)
    for flag in result.cross_camera:
        typer.echo(f"ATTENTION: {flag.source_relpath} has identical content to a capture from "
                   f"camera(s) {', '.join(flag.other_cameras)}. Possible mislabelled card; both "
                   "captures were kept.")

    if backup_to is not None:
        try:
            rep = backup_media(proj, backup_to, batch_id=result.batch_id, actor=_os_actor())
            for rel, err in rep.failed:
                typer.echo(f"BACKUP FAILED {rel}: {err}")
        except (BackupError, OSError) as e:
            typer.echo(f"BACKUP FAILED: {e}")
    status = second_copy_status(proj.conn, result.batch_id)
    if status.complete:
        typer.echo(f"Verified second copy: {status.verified}/{status.total} files.")
    else:
        typer.echo(f"NO VERIFIED SECOND COPY ({status.verified}/{status.total} files). "
                   "Run with --backup-to or 'vanam backup --to <disk>'.")

    if result.status != "complete":
        typer.echo("")
        typer.echo(f"PARTIAL IMPORT: {len(result.problems)} file(s) not safely imported. "
                   "This batch is excluded from reports until acknowledged.")
        for rel, state, err in result.problems:
            typer.echo(f"  {state:18s} {rel}  {err}")
        typer.echo("Fix the card and rerun the same command to resume, or acknowledge with "
                   f"'vanam batch ack {result.batch_id} --user <name>'.")
        raise typer.Exit(2)


def _echo_time_quality(proj: Project, batch_id: int | None) -> None:
    summary = time_quality_summary(proj.conn, batch_id)
    if not summary:
        return
    parts = ", ".join(f"{q} {n}" for q, n in sorted(summary.items()))
    typer.echo(f"Capture times: {parts}")
    if summary.get("fs_fallback") or summary.get("unknown"):
        typer.echo("  fs_fallback = card file time, not a camera capture time; "
                   "unknown = no time at all. Reports show this quality.")


@app.command("timestamps")
def timestamps_cmd(ctx: typer.Context,
                   batch: Annotated[int | None, typer.Option(help="Only this batch.")] = None
                   ) -> None:
    """Read capture times for captures that have never been read, then summarise quality."""
    proj = _open(ctx)
    n = fill_missing_times(proj, batch_id=batch, actor=_os_actor())
    typer.echo(f"{n} capture(s) needed reading.")
    _echo_time_quality(proj, batch)


@batch_app.command("set-camera")
def batch_set_camera(ctx: typer.Context, batch_id: int, code: str) -> None:
    """Assign a camera to a batch imported without one (never reassigns)."""
    proj = _open(ctx)
    try:
        n = assign_batch_camera(proj, batch_id, code, actor=_os_actor())
    except CameraError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Batch {batch_id}: {n} capture(s) assigned to camera {code}.")


def _fmt_offset(seconds: int) -> str:
    sign = "-" if seconds < 0 else "+"
    s = abs(seconds)
    days, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{sign}{days}d {h:02d}:{m:02d}:{s:02d}" if days else f"{sign}{h:02d}:{m:02d}:{s:02d}"


def _parse_local(text: str, option: str) -> datetime:
    try:
        value = datetime.fromisoformat(text.strip())
    except ValueError as e:
        raise _fail(f"{option} must look like 2026-03-01 18:00:00 (project local time)") from e
    if value.tzinfo is not None:
        raise _fail(f"{option} must be a local time without a timezone")
    return value


def _offset_seconds(seconds: int | None, camera_shows: str | None, actual: str | None) -> int:
    if seconds is not None and (camera_shows or actual):
        raise _fail("give either --seconds or --camera-shows/--actual, not both")
    if seconds is not None:
        return seconds
    if camera_shows and actual:
        return offset_from_clock_reading(_parse_local(camera_shows, "--camera-shows"),
                                         _parse_local(actual, "--actual"))
    raise _fail("give --seconds, or both --camera-shows and --actual")


def _preview_and_confirm(proj: Project, plan: OffsetPlan, reason: str, user: str) -> None:
    tz = proj.config.timezone
    what = f"replacing offset {plan.replaces}" if plan.replaces else "new offset"
    typer.echo(f"Offset {_fmt_offset(plan.offset_seconds)} ({plan.offset_seconds} s) for camera "
               f"{plan.camera_code} ({what}); times shown in {tz}")
    scope = []
    if plan.batch_id is not None:
        scope.append(f"batch {plan.batch_id}")
    if plan.applies_from:
        scope.append(f"from {utc_iso_to_local(plan.applies_from, tz)}")
    if plan.applies_to:
        scope.append(f"to {utc_iso_to_local(plan.applies_to, tz)}")
    if scope:
        typer.echo("Scope: " + ", ".join(scope))
    typer.echo(f"Captures that will be corrected: {len(plan.capture_ids)}")
    if plan.fallback_count:
        typer.echo(f"  {plan.fallback_count} of them only have a card file time (fs_fallback)")
    if plan.skipped_unknown:
        typer.echo(f"  {plan.skipped_unknown} capture(s) have no time at all and are not changed")
    for smp in plan.samples:
        typer.echo(f"  {smp.relpath or smp.capture_id}  {utc_iso_to_local(smp.before_utc, tz)} -> "
                   f"{utc_iso_to_local(smp.after_utc, tz)}  [{smp.quality}]")
    typer.echo("Raw camera times are kept; only the corrected time is set.")
    if plan.conflicts:
        ids = ", ".join(str(i) for i in sorted(plan.conflicts))
        raise _fail(f"some of these captures already have a confirmed offset ({ids}). Offsets "
                    "do not stack: use 'vanam offset replace <id>'. Nothing was changed.")
    if not plan.capture_ids:
        raise _fail("no captures with a known time are in scope. Nothing was changed.")
    if not typer.confirm("Apply this offset?", default=False):
        typer.echo("Nothing was changed.")
        raise typer.Exit(1)
    password = typer.prompt(f"Password for {user}", hide_input=True)
    try:
        u = authenticate(proj, user, password)
        oid = confirm_offset(proj, plan, reason=reason, user_id=u.id, actor=f"user:{u.name}")
    except (AuthError, OffsetError) as e:
        raise _fail(f"{e}. Nothing was changed.") from e
    typer.echo(f"Applied offset {oid} to {len(plan.capture_ids)} capture(s), confirmed by "
               f"{u.name}.")


@offset_app.command("set")
def offset_set(
        ctx: typer.Context,
        camera: Annotated[str, typer.Option(help="Camera code.")],
        reason: Annotated[str, typer.Option(help="How the real time was established.")],
        user: Annotated[str, typer.Option(help="User confirming the offset.")],
        seconds: Annotated[int | None, typer.Option(
            help="Seconds to add to the camera clock (negative if it ran fast).")] = None,
        camera_shows: Annotated[str | None, typer.Option(
            help="What the camera clock showed, e.g. '2026-03-05 09:00:00'.")] = None,
        actual: Annotated[str | None, typer.Option(
            help="The real local time at that moment.")] = None,
        batch: Annotated[int | None, typer.Option(help="Only captures of this batch.")] = None,
        from_: Annotated[str | None, typer.Option(
            "--from", help="Only captures at or after this camera time (local).")] = None,
        to: Annotated[str | None, typer.Option(
            help="Only captures at or before this camera time (local).")] = None) -> None:
    """Preview a clock offset for one camera, then confirm it explicitly."""
    proj = _open(ctx)
    secs = _offset_seconds(seconds, camera_shows, actual)
    tz = proj.config.timezone
    lo = local_to_utc_iso(_parse_local(from_, "--from"), tz) if from_ else None
    hi = local_to_utc_iso(_parse_local(to, "--to"), tz) if to else None
    try:
        plan = plan_offset(proj, camera, secs, batch_id=batch, applies_from=lo, applies_to=hi)
    except OffsetError as e:
        raise _fail(str(e)) from e
    _preview_and_confirm(proj, plan, reason, user)


@offset_app.command("replace")
def offset_replace(
        ctx: typer.Context, offset_id: int,
        reason: Annotated[str, typer.Option(help="Why the offset is being replaced.")],
        user: Annotated[str, typer.Option(help="User confirming the replacement.")],
        seconds: Annotated[int | None, typer.Option()] = None,
        camera_shows: Annotated[str | None, typer.Option()] = None,
        actual: Annotated[str | None, typer.Option()] = None) -> None:
    """Replace a confirmed offset (same captures, new value). The old row is kept, superseded."""
    proj = _open(ctx)
    secs = _offset_seconds(seconds, camera_shows, actual)
    try:
        plan = plan_replacement(proj, offset_id, secs)
    except OffsetError as e:
        raise _fail(str(e)) from e
    _preview_and_confirm(proj, plan, reason, user)


@offset_app.command("list")
def offset_list(ctx: typer.Context) -> None:
    """List confirmed clock offsets."""
    proj = _open(ctx)
    rows = list_offsets(proj.conn)
    if not rows:
        typer.echo("No clock offsets confirmed.")
    for o in rows:
        state = f"superseded by {o['superseded_by']}" if o["superseded_by"] else "active"
        typer.echo(f"offset {o['id']}  camera={o['camera_code']}  "
                   f"{_fmt_offset(o['offset_seconds'])}  captures={o['captures']}  {state}")
        typer.echo(f"         confirmed by {o['user_name']} at {o['confirmed_at']}: "
                   f"{o['reason']}")


@offset_app.command("suggest")
def offset_suggest(ctx: typer.Context) -> None:
    """Report cameras with implausible capture dates. Suggestions only; nothing is changed."""
    proj = _open(ctx)
    found = suggest_offsets(proj)
    if not found:
        typer.echo("No implausible capture dates found.")
    for s in found:
        typer.echo(f"{s.camera}: {s.reason}")


MOCK_BANNER = "MOCK MODEL: outputs are fake. Do not use them for any decision or report."


def _echo_analysis(result: AnalyzeResult) -> None:
    d, c = result.detector, result.classifier
    assert d is not None and c is not None
    how = "resumed" if result.resumed else "new"
    typer.echo(f"Model run {result.run_id} ({how}): detector {d.name} {d.version}; "
               f"classifier {c.name} {c.version} (labels {c.label_set_id})")
    typer.echo(f"  frames analysed    {result.frames_todo}")
    typer.echo(f"  detect errors      {result.detect_errors}")
    typer.echo(f"  classify errors    {result.classify_errors}")
    if result.reuse_rule is not None:
        typer.echo(f"  detector frames    {result.detector_frames}")
        typer.echo(f"  frames reused      {result.frames_reused}  (burst reuse gate "
                   f"{result.reuse_rule}; placeholder settings, not validated)")
    dets = ", ".join(f"{k} {v}" for k, v in sorted(result.detections.items())) or "none"
    typer.echo(f"  detections (run)   {dets}")
    typer.echo("  Scores are model scores, not probabilities of being correct.")
    for stage, name, err in result.errors:
        typer.echo(f"  {stage} error  {name}  {err}")


@app.command("analyze")
def analyze_cmd(ctx: typer.Context,
                retry_errors: Annotated[bool, typer.Option(
                    "--retry-errors", help="Re-attempt frames that failed before.")] = False,
                batch_size: Annotated[int, typer.Option(min=1)] = 16) -> None:
    """Run the detector and classifier on frames not yet analysed. Rerun to resume."""
    proj = _open(ctx)
    try:
        result = analyze(proj, actor=_os_actor(), batch_size=batch_size,
                         retry_errors=retry_errors)
    except AnalyzeError as e:
        raise _fail(str(e)) from e
    if result.is_mock:
        typer.echo(MOCK_BANNER)
    if result.run_id is None:
        typer.echo("Nothing to analyze: every frame was already analysed with this "
                   "configuration (use --retry-errors to re-attempt failures).")
    else:
        _echo_analysis(result)
    if result.videos_without_frames:
        typer.echo(f"{result.videos_without_frames} video file(s) have no frames yet; run "
                   "'vanam extract-frames' first.")
    if result.is_mock:
        typer.echo(MOCK_BANNER)
    if result.detect_errors or result.classify_errors:
        raise typer.Exit(2)


@app.command("serve")
def serve_cmd(ctx: typer.Context,
              host: Annotated[str, typer.Option()] = "127.0.0.1",
              port: Annotated[int, typer.Option(min=1, max=65535)] = 8090) -> None:
    """Serve the local review web app (offline; log in with a 'vanam user add' account)."""
    import uvicorn

    from vanam.web.app import create_app
    from vanam.web.guards import LOOPBACK_HOSTS
    if host not in LOOPBACK_HOSTS:
        raise _fail(f"--host {host!r} is refused: the review app is only served on this "
                    "computer (127.0.0.1 or localhost), never on a network address.")
    proj = _open(ctx)
    from vanam.models.registry import models_missing_message
    problem = models_missing_message(proj)
    if problem:
        raise _fail(problem)
    try:
        web_app = create_app(proj, port=port)
    except ConfigError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Serving the review app on http://{host}:{port} (Ctrl+C to stop).")
    typer.echo("Note: anyone with OS access to the project folder can read its files "
               "directly; Vanam's role checks do not replace OS permissions.")
    uvicorn.run(web_app, host=host, port=port, log_level="warning",
                proxy_headers=False)


@app.command("group")
def group_cmd(ctx: typer.Context) -> None:
    """Group captures into events with the configured time gap, then fuse labels ([fusion] rule)."""
    proj = _open(ctx)
    try:
        result = group_events(proj, actor=_os_actor())
        fusion = fuse_events(proj, result.run_id)
    except (GroupError, FusionError) as e:
        raise _fail(str(e)) from e
    typer.echo(f"Grouping run {result.run_id}: gap {result.gap_seconds}s "
               f"(from vanam.toml), {result.events_created} event(s) from "
               f"{result.captures_grouped} capture(s); "
               f"{result.singletons_time_unknown} time-unknown singleton(s), "
               f"{result.video_captures} video capture(s) held together.")
    if result.retired_run_id is not None:
        typer.echo(f"Previous run {result.retired_run_id} retired; its "
                   f"{result.retired_events_kept} event(s) stay in the database as history.")
    typer.echo(f"Fusion {proj.config.fusion_rule}: {fusion.suggestions_written} "
               f"suggestion(s) across "
               f"{fusion.events_fused} event(s); {fusion.protection_events} protection, "
               f"{fusion.uncertain_events} uncertain"
               + (f" ({fusion.abstained_events} below fusion.abstain_below)"
                  if fusion.abstained_events else "")
               + f", {fusion.events_without_detections} without detections yet.")


@app.command("extract-frames")
def extract_frames_cmd(ctx: typer.Context,
                       batch_size: Annotated[int, typer.Option(min=1)] = 50) -> None:
    """Extract still frames from video captures with ffmpeg. Rerun to resume."""
    proj = _open(ctx)
    try:
        result: ExtractResult = extract_frames(proj, batch_size=batch_size)
    except FrameError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Frame extraction: {result.media_processed} video(s) processed, "
               f"{result.frames_written} frame(s) written, {result.media_skipped} already done.")
    for err in result.errors:
        typer.echo(f"ERROR {err}")
    if result.errors:
        raise typer.Exit(2)


@app.command("runs")
def runs_cmd(ctx: typer.Context) -> None:
    """List model runs with their components and status."""
    proj = _open(ctx)
    rows = proj.conn.execute(
        "SELECT r.*, (SELECT count(*) FROM frame_analysis a WHERE a.model_run_id=r.id AND "
        "a.stage='detect' AND a.state='done') AS done, (SELECT count(*) FROM frame_analysis a "
        "WHERE a.model_run_id=r.id AND a.state='error') AS errors FROM model_run r "
        "ORDER BY r.id").fetchall()
    if not rows:
        typer.echo("No model runs yet.")
    for r in rows:
        det = json.loads(r["detector_json"])
        cls = json.loads(r["classifier_json"]) if r["classifier_json"] else None
        flag = "MOCK (fake outputs)" if r["is_mock"] else r["adapter"]
        state = "finished" if r["finished_at"] else "UNFINISHED (rerun analyze to resume)"
        typer.echo(f"run {r['id']}  {flag}  {state}  started={r['started_at']}")
        typer.echo(f"        detector {det['name']} {det['version']}"
                   + (f"; classifier {cls['name']} {cls['version']}" if cls else "")
                   + f"; frames done {r['done']}, errors {r['errors']}")


export_app = typer.Typer(no_args_is_help=True, help="Export reports and datasets.")
app.add_typer(export_app, name="export")


@export_app.command("report")
def export_report_cmd(ctx: typer.Context,
                      out: Annotated[Path | None, typer.Option(
                          help="Output folder (default exports/<date>/report).")] = None
                      ) -> None:
    """Range report (CSV + HTML). Refuses mock analysis; person/vehicle events counted,
    never imaged."""
    from vanam.export.report import ExportError, export_report

    proj = _open(ctx)
    out_dir = out or (proj.root / "exports" / now_utc()[:10] / "report")
    try:
        res = export_report(proj, out_dir)
    except ExportError as e:
        raise _fail(str(e), code=2) from e
    typer.echo(f"Wrote {res.csv_path}")
    typer.echo(f"Wrote {res.html_path}")
    for item in res.checklist:
        typer.echo(f"checklist: {item}")


@export_app.command("camtrap-dp")
def export_camtrap_cmd(ctx: typer.Context,
                       out: Annotated[Path | None, typer.Option(
                           help="Output folder (default exports/<date>/camtrap-dp).")
                       ] = None) -> None:
    """Camtrap DP 1.0.2 export (datapackage.json + CSVs), validated with frictionless.
    Restricted media are excluded; missing required fields are reported, not guessed."""
    from vanam.export.camtrap_dp import export_camtrap_dp
    from vanam.export.report import ExportError

    proj = _open(ctx)
    out_dir = out or (proj.root / "exports" / now_utc()[:10] / "camtrap-dp")
    try:
        res = export_camtrap_dp(proj, out_dir)
    except ExportError as e:
        raise _fail(str(e), code=2) from e
    typer.echo(f"Wrote {res.package_path}")
    for item in res.checklist:
        typer.echo(f"checklist: {item}")
    if res.validation_errors:
        for err in res.validation_errors[:20]:
            typer.echo(f"validation: {err}")
        raise _fail("export written but does NOT validate against Camtrap DP 1.0.2; "
                    "fix the checklist items and re-export", code=2)
    typer.echo("Validates against Camtrap DP 1.0.2 (frictionless, vendored schemas).")


@app.command("batches")
def batches_cmd(ctx: typer.Context) -> None:
    """List import batches with status, problems and second-copy state."""
    proj = _open(ctx)
    rows = list_batches(proj.conn)
    if not rows:
        typer.echo("No import batches yet.")
    for b in rows:
        problems = sum(n for s, n in b.counts.items() if s not in DONE_STATES)
        copy = "yes" if b.second_copy.complete else \
            f"NO ({b.second_copy.verified}/{b.second_copy.total})"
        typer.echo(f"batch {b.id}  {b.status:11s} camera={b.camera or '-'}  "
                   f"label={b.source_label or '-'}  started={b.started_at}")
        typer.echo(f"         files: {sum(b.counts.values())}, problems: {problems}, "
                   f"second copy: {copy}")
        if b.needs_acknowledgement:
            typer.echo("         NEEDS ACKNOWLEDGEMENT: partial data, excluded from reports")
        elif b.acknowledged_by:
            typer.echo(f"         partial, acknowledged by {b.acknowledged_by}")


@batch_app.command("ack")
def batch_ack(ctx: typer.Context, batch_id: int,
              user: Annotated[str, typer.Option(help="range_officer or admin user name")],
              note: Annotated[str | None, typer.Option()] = None) -> None:
    """Acknowledge a partial or interrupted batch (audited)."""
    proj = _open(ctx)
    password = typer.prompt("Password", hide_input=True)
    try:
        u = authenticate(proj, user, password)
        acknowledge_batch(proj, batch_id, user_id=u.id, actor=f"user:{u.name}", note=note)
    except (AuthError, BatchError) as e:
        raise _fail(str(e)) from e
    typer.echo(f"Batch {batch_id} acknowledged by {u.name}.")


@app.command("verify")
def verify_cmd(ctx: typer.Context,
               batch: Annotated[list[int] | None, typer.Option(
                   help="Only check files from these batch ids.")] = None) -> None:
    """Re-hash originals against the database. Problems are reported, never repaired."""
    proj = _open(ctx)
    started = now_utc()
    report = verify(proj, batch_ids=batch)
    try:
        _record_verify(proj, batch, report, started)
    except sqlite3.Error as e:      # the report itself must still be printed
        typer.echo(f"WARNING: verification result could not be saved: {e}", err=True)
    for label, items in (("MISSING", report.missing), ("CHANGED", report.changed),
                         ("UNREADABLE", report.unreadable), ("ORPHAN", report.orphans),
                         ("TEMP", report.temps)):
        for rel in items:
            typer.echo(f"{label:10s} {rel}")
    if report.ok:
        typer.echo(f"OK: {report.checked} original(s) match their checksums.")
        return
    typer.echo(f"PROBLEMS FOUND in {proj.root}. Nothing was changed. Restore affected files "
               "from a verified second copy.")
    raise typer.Exit(1)


def _record_verify(proj: Project, batch: list[int] | None, report: VerifyReport,
                   started: str) -> None:
    """Save the result: one row for the whole project, or one per known batch with its counts."""
    actor = _os_actor()
    if batch is None:
        record_verify_run(proj, report, None, started, actor)
        return
    known = {r[0] for r in proj.conn.execute("SELECT id FROM import_batch")}
    for bid in dict.fromkeys(batch):
        if bid in known:
            part = report if len(set(batch)) == 1 else verify(proj, batch_ids=[bid])
            record_verify_run(proj, part, bid, started, actor)


@app.command("backup")
def backup_cmd(ctx: typer.Context,
               to: Annotated[Path, typer.Option("--to", help="Second disk folder.")]) -> None:
    """Hash-verified copy of all originals plus a database snapshot to a second disk."""
    proj = _open(ctx)
    try:
        rep = backup_project(proj, to, actor=_os_actor())
    except (BackupError, OSError) as e:
        raise _fail(f"the second copy was not made: {e}") from e
    typer.echo(f"Backup to {rep.target}: {rep.verified} copied and verified, "
               f"{rep.already_verified} already verified, {len(rep.failed)} failed.")
    typer.echo(f"Database snapshot: {rep.db_snapshot}")
    for rel, err in rep.failed:
        typer.echo(f"FAILED {rel}: {err}")
    if rep.failed:
        raise typer.Exit(1)


def _officer_auth(proj: Project, user: str | None) -> tuple[int, str]:
    """Authenticate a range officer / admin for a state-changing archive command.

    Returns (user_id, actor). Refuses wrong passwords, unknown users and other roles."""
    if not user:
        raise _fail("this command changes state: pass --user and enter the password")
    password = getpass.getpass(f"Password for {user}: ")
    try:
        account = authenticate(proj, user, password)
    except AuthError as e:
        raise _fail(str(e)) from e
    if account.role not in ("range_officer", "admin"):
        raise _fail(f"role {account.role} may not run archive operations; "
                    "a range officer or admin must authenticate")
    return account.id, f"user:{account.name}"


@app.command("archive")
def archive_cmd(ctx: typer.Context,
                apply: Annotated[bool, typer.Option("--apply",
                    help="Archive qualifying events. Refuses unless archive.enabled=true "
                         "and a validated calibration file exists. Requires --user.")] = False,
                user: Annotated[str | None, typer.Option(
                    help="Range officer / admin account (asked for the password)")] = None) -> None:
    """Show which events would auto-archive; with --apply, archive them.

    Auto-archive only marks events archived_auto in the database (files stay where they
    are); it never touches reviewed events or events with partial analysis coverage.
    """
    proj = _open(ctx)
    actor = _os_actor()
    if apply:
        _uid, actor = _officer_auth(proj, user)
    try:
        if apply:
            plan = apply_archive(proj, actor=actor)
        else:
            plan = plan_archive(proj)
    except ArchiveError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Archive rule: no detection above {plan.threshold} "
               f"(calibration {plan.calibration.calibration_id}, approved by "
               f"{plan.calibration.approved_by} on {plan.calibration.approved_at}, "
               f"for {plan.calibration.model_name} {plan.calibration.model_version})")
    if plan.skipped_stale_run:
        typer.echo(f"{plan.skipped_stale_run} event(s) skipped: covered by an older run "
                   "than the newest finished run")
    if plan.skipped_model_mismatch:
        typer.echo(f"{plan.skipped_model_mismatch} event(s) skipped: covering run is not "
                   f"{plan.calibration.model_name} {plan.calibration.model_version}")
    typer.echo(f"{len(plan.events)} event(s) qualify: "
               + (", ".join(str(e) for e in plan.events) if plan.events else "none"))
    if plan.skipped_partial_coverage:
        typer.echo(f"{plan.skipped_partial_coverage} event(s) skipped: analysis coverage "
                   "not complete (never archive an event the model only partly saw)")
    if plan.skipped_reviewed:
        typer.echo(f"{plan.skipped_reviewed} event(s) skipped: already reviewed")
    if apply:
        typer.echo(f"Applied: {len(plan.events)} event(s) now archived_auto, "
                   f"{len(plan.frames)} archive_decision row(s) written. "
                   "Restore any event with 'vanam archive-restore <event_id> <user>'.")
    else:
        typer.echo("Preview only; rerun with --apply to archive.")


@app.command("archive-restore")
def archive_restore_cmd(ctx: typer.Context, event_id: int, user: str) -> None:
    """Restore one archived event to the pending queue (one logged action).

    USER is a range officer / admin account; the password is asked for."""
    proj = _open(ctx)
    uid, actor = _officer_auth(proj, user)
    try:
        restore_event(proj, event_id, user_id=uid, actor=actor)
    except ArchiveError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Event {event_id} restored to pending.")


@app.command("audit-sample")
def audit_sample_cmd(ctx: typer.Context,
                     size: Annotated[int | None, typer.Option(min=1)] = None,
                     seed: Annotated[int | None, typer.Option()] = None) -> None:
    """Draw a random audit sample of archived frames (default size from vanam.toml)."""
    proj = _open(ctx)
    sample = draw_sample(proj, size=size, seed=seed, actor=_os_actor())
    typer.echo(f"Drew {len(sample.decision_ids)} archived frame(s) for audit: "
               + (", ".join(str(d) for d in sample.decision_ids) if sample.decision_ids
                  else "none"))
    typer.echo("Record each check with 'vanam audit-record <id> <result> <user>'.")


@app.command("audit-record")
def audit_record_cmd(ctx: typer.Context, decision_id: int, result: str, user: str) -> None:
    """Record what a sampled archived frame actually contains.

    Result is one of: empty_confirmed, animal_found, person_found, vehicle_found.
    USER is a range officer / admin account; the password is asked for."""
    proj = _open(ctx)
    uid, actor = _officer_auth(proj, user)
    try:
        record_result(proj, decision_id, result, user_id=uid, actor=actor)
    except AuditError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Audit result recorded for archived frame {decision_id}: {result}")


@app.command("audit-report")
def audit_report_cmd(ctx: typer.Context) -> None:
    """Report audit-sample results WITH uncertainty.

    The miss estimate covers ONLY the archived set; it says nothing about the overall miss
    rate across all animals, and nothing about grouping errors."""
    proj = _open(ctx)
    rep = audit_report(proj.conn)
    typer.echo(f"Audited frames: {rep['sampled']}")
    for result in AUDIT_RESULTS:
        if rep["counts"].get(result):
            typer.echo(f"  {result}: {rep['counts'][result]}")
    if rep["miss_rate_estimate"] is not None:
        lo, hi = rep["miss_rate_ci95"]
        typer.echo(f"Misses in archived set: {rep['misses']} "
                   f"(estimate {rep['miss_rate_estimate']:.1%}, "
                   f"95% CI {lo:.1%}-{hi:.1%})")
    else:
        typer.echo("No audit results recorded yet.")
    typer.echo("This estimates misses WITHIN THE ARCHIVED SET ONLY - it does not measure the "
               "overall miss rate across all animals, and it does not measure grouping errors.")


@export_app.command("dataset")
def export_dataset_cmd(ctx: typer.Context, out: Path) -> None:
    """Export consent-gated label manifests; frozen test labels stay local."""
    from vanam.datasets import DatasetError, export_dataset

    try:
        path = export_dataset(_open(ctx), out)
    except DatasetError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Dataset written to {path}; read README.md before using it.")


@app.command("dataset-invalidations")
def dataset_invalidations_cmd(ctx: typer.Context) -> None:
    """List invalidated items and the immutable versions that contain them."""
    p = _open(ctx)
    from vanam.datasets import reconcile_invalidations
    reconcile_invalidations(p)
    for row in p.conn.execute(
        "SELECT dv.name, di.id, inv.reason, inv.invalidated_at FROM dataset_item_invalidation inv "
        "JOIN dataset_item di ON di.id=inv.dataset_item_id "
        "JOIN dataset_version dv ON dv.id=di.dataset_id ORDER BY inv.id"):
        typer.echo(f"{row['name']} item {row['id']}: {row['reason']} at {row['invalidated_at']}")


@app.command("calibrate")
def calibrate_cmd(ctx: typer.Context, labels: Path, run_id: int,
                  miss_upper_limit: float, out: Path, user: str) -> None:
    """Fit an archive threshold on frame labels from calibration only, never frozen test.

    LABELS is JSON [{"frame_id":1,"has_animal":false},...], checked by a human.
    MISS_UPPER_LIMIT is an explicit operating target, not a shipped safety claim.
    """
    from vanam.calibration import CalibrationError, calibrate

    p = _open(ctx)
    uid, _actor = _officer_auth(p, user)
    try:
        data = json.loads(labels.read_text(encoding="utf-8"))
        if not isinstance(data, list) or any(not isinstance(r, dict) for r in data):
            raise CalibrationError("labels must be a JSON list of frame labels")
        path = calibrate(p, data, run_id=run_id, miss_upper_limit=miss_upper_limit,
                         approved_by=uid, out=out)
    except (CalibrationError, OSError, ValueError) as e:
        raise _fail(str(e)) from e
    typer.echo(f"Calibration written to {path}. This is NOT field validation.")


@app.command("compare-models")
def compare_models_cmd(ctx: typer.Context,
                       a: Annotated[int, typer.Option("--a")],
                       b: Annotated[int, typer.Option("--b")],
                       predictions_a: Annotated[Path | None,
                                                typer.Option("--predictions-a")] = None,
                       predictions_b: Annotated[Path | None,
                                                typer.Option("--predictions-b")] = None,
                       min_accuracy: Annotated[float, typer.Option("--min-accuracy")] = 0.0,
                       max_regression: Annotated[float, typer.Option("--max-regression")] = 0.0,
                       test: str = "frozen",
                       set_a: Annotated[int | None, typer.Option("--set-a")] = None,
                       set_b: Annotated[int | None, typer.Option("--set-b")] = None) -> None:
    """Compare registered classifiers on all labelled frozen events, no fitting.

    Prediction JSON maps event ids to lists of predicted labels. Keep these local.
    """
    from vanam.model_control import ControlError, compare_models
    from vanam.predictions import PredictError

    if test != "frozen":
        raise _fail("only --test frozen is allowed")
    p = _open(ctx)
    try:
        if (set_a is None) != (set_b is None):
            raise ControlError("pass both --set-a and --set-b, or neither")
        if set_a is None and (predictions_a is None or predictions_b is None):
            raise ControlError("pass --predictions-a/--predictions-b JSON files, or "
                               "trusted --set-a/--set-b ids from vanam model predict")
        pa: dict[int, list] = {}
        pb: dict[int, list] = {}
        if predictions_a is not None:
            pa = {int(k): v for k, v in json.loads(predictions_a.read_text()).items()}
        if predictions_b is not None:
            pb = {int(k): v for k, v in json.loads(predictions_b.read_text()).items()}
        sets = (set_a, set_b) if set_a is not None and set_b is not None else None
        eid = compare_models(p, a=a, b=b, predictions_a=pa, predictions_b=pb,
                             min_accuracy=min_accuracy, max_regression=max_regression,
                             user_id=None, prediction_sets=sets)
    except (ControlError, PredictError, OSError, ValueError, AttributeError) as e:
        raise _fail(str(e)) from e
    row = p.conn.execute("SELECT passed,metrics_json FROM evaluation_result WHERE id=?",
                         (eid,)).fetchone()
    typer.echo(f"Evaluation {eid}: {'PASS' if row['passed'] else 'FAIL'}")
    typer.echo(row['metrics_json'])


model_app = typer.Typer(no_args_is_help=True, help="Manual candidate registry and rollback.")
app.add_typer(model_app, name="model")
models_app = typer.Typer(no_args_is_help=True, help="Get and check the real model weights.")
app.add_typer(models_app, name="models")
sample_app = typer.Typer(no_args_is_help=True, help="Optional demo photos with cached results.")
app.add_typer(sample_app, name="sample-data")


@sample_app.command("load")
def sample_load_cmd(
        ctx: typer.Context,
        demo_data: Annotated[Path | None, typer.Option(
            "--demo-data", help="The demo-data folder (default: the one in the Vanam source).",
        )] = None,
        accept_placeholders: Annotated[bool, typer.Option(
            "--accept-placeholders", help="Write demo placeholder settings into vanam.toml.",
        )] = False) -> None:
    """Import demo cards A-C and load cached results of the real models (no model run)."""
    from vanam.sample_data import SampleDataError, default_demo_dir, load_sample

    proj = _open(ctx)
    try:
        proj, result = load_sample(proj, demo_data or default_demo_dir(), actor=_os_actor(),
                                   accept_placeholders=accept_placeholders)
    except (SampleDataError, AnalyzeError, IngestError, ConfigError) as e:
        raise _fail(str(e)) from e
    typer.echo(f"Loaded sample data: {result.frames_todo} photos with cached results from "
               f"{result.detector.name if result.detector else '?'} and "
               f"{result.classifier.name if result.classifier else '?'}; no model was run.")
    typer.echo("These are cached sample results, not live analysis. Card D of demo-data is "
               "left for a live import.")


@models_app.command("status")
def models_status_cmd() -> None:
    """Show which real model weights are present and match their pinned sha256."""
    from vanam.models.weights import FETCH_COMMAND, classifier_state, detector_state, weights_dir

    typer.echo(f"Weights folder: {weights_dir()}")
    states = (detector_state(), classifier_state())
    for st in states:
        typer.echo(f"  {st.name:34s} {'OK' if st.verified else 'NOT READY':9s} {st.detail}")
    if not all(st.verified for st in states):
        typer.echo(f"Run '{FETCH_COMMAND}' to download what is missing.", err=True)
        raise typer.Exit(1)


@models_app.command("fetch")
def models_fetch_cmd(
        only: Annotated[str | None, typer.Option(
            help="detector or classifier (default: both)")] = None,
        to: Annotated[Path | None, typer.Option(
            "--to", help="Weights folder (default: the per-user folder).")] = None) -> None:
    """Download the real models once (needs internet), verify their sha256, then work offline."""
    from vanam.models import weights as w

    if only not in (None, "detector", "classifier"):
        raise _fail("--only must be detector or classifier")
    dest = to or w.weights_dir()
    last = [-1]

    def progress(done: int, total: int) -> None:
        pct = done * 100 // total
        if pct // 5 != last[0]:
            last[0] = pct // 5
            typer.echo(f"  detector {pct}% ({done >> 20} of {total >> 20} MB)")

    try:
        if only in (None, "detector"):
            typer.echo(f"Detector (about 1.2 GB) to {dest}")
            w.fetch_detector(dest, progress=progress)
        if only in (None, "classifier"):
            typer.echo(f"Species classifier (about 0.5 GB) to {dest}")
            w.fetch_classifier(dest)
    except (w.WeightsError, OSError) as e:
        raise _fail(f"{e} (rerun the same command to resume)") from e
    typer.echo("Done. Check with: vanam models status")


@model_app.command("scaffold")
def model_scaffold_cmd(directory: Path,
                       role: Annotated[str, typer.Option(help="detector or classifier")]) -> None:
    """Write a fill-in model package skeleton (docs/CONTEXT.md 7.3). No project needed."""
    from vanam.models.package import scaffold_package
    from vanam.models.registry import ModelUnavailable

    try:
        root = scaffold_package(directory, role)
    except ModelUnavailable as e:
        raise _fail(str(e)) from e
    typer.echo(f"Package skeleton written to {root}")
    typer.echo("Fill every TO_FILL, add weights, then run: vanam model preflight "
               f"{root}")


@model_app.command("preflight")
def model_preflight_cmd(package: Path,
                        role: Annotated[str | None, typer.Option(
                            help="expected role: detector or classifier")] = None) -> None:
    """Validate a model package before register; no project or database touched."""
    from vanam.models.package import preflight_report

    report = preflight_report(package, role)
    for problem in report['problems']:
        typer.echo(f"FAIL {problem}")
    for warning in report['warnings']:
        typer.echo(f"warn {warning}")
    if not report['ok']:
        raise _fail("preflight failed; fix the FAIL lines before vanam model register")
    data = report['manifest']
    typer.echo(f"preflight ok: {data['role']} {data['name']} {data['version']}; "
               f"{len(data['weights'])} weight file(s) hash-verified")
    typer.echo("next: vanam model register PACKAGE inside a project, then the "
               "evaluate/activate flow (officer auth + licence attestation).")


@model_app.command("register")
def model_register_cmd(ctx: typer.Context, package: Path) -> None:
    """Validate manifest/hashes, then register. Licence chain stays unapproved."""
    import hashlib

    from vanam.model_control import register_candidate
    from vanam.models.package import inspect_package
    from vanam.models.registry import ModelUnavailable

    p = _open(ctx)
    try:
        data = inspect_package(package)
    except ModelUnavailable as e:
        raise _fail(str(e)) from e
    candidate = register_candidate(p, name=data['name'], version=data['version'], role=data['role'],
                                   weights_sha256=data['weights'][0]['sha256'])
    with transaction(p.conn):
        p.conn.execute("INSERT INTO app_setting(key,value) VALUES (?,?)",
                       (f"candidate_path:{candidate}", str(package.resolve())))
        p.conn.execute("INSERT INTO app_setting(key,value) VALUES (?,?)",
                       (f"candidate_manifest_sha256:{candidate}", hashlib.sha256(
                           (package / "manifest.json").read_bytes()).hexdigest()))
    typer.echo(f"Candidate {candidate} registered; licence approval required before activation.")


@model_app.command("predict")
def model_predict_cmd(ctx: typer.Context, candidate: int, user: str) -> None:
    """Generate trusted frozen predictions for a registered package (authenticated)."""
    from vanam.predictions import PredictError, generate_predictions

    p = _open(ctx)
    uid, _actor = _officer_auth(p, user)
    try:
        set_id = generate_predictions(p, candidate, user_id=uid)
    except PredictError as e:
        raise _fail(str(e)) from e
    typer.echo(f"prediction_set {set_id} generated and recorded (append-only).")


@model_app.command("licence-approve")
def model_licence_cmd(ctx: typer.Context, candidate: int, user: str) -> None:
    """Officer attests reviewed weight/training licence chain; no automatic legal finding."""
    from vanam.db.repo import audit

    p = _open(ctx)
    uid, actor = _officer_auth(p, user)
    if not p.conn.execute("SELECT 1 FROM candidate_model WHERE id=?", (candidate,)).fetchone():
        raise _fail("candidate not found")
    with transaction(p.conn):
        p.conn.execute("UPDATE candidate_model SET licence_chain_ok=1 WHERE id=?", (candidate,))
        audit(p.conn, actor, "licence_chain_approved", "candidate_model", candidate,
              after={"approved_by": uid})
    typer.echo("Licence-chain attestation recorded.")


@model_app.command("activate")
def model_activate_cmd(ctx: typer.Context, candidate: int, user: str) -> None:
    from vanam.model_control import ControlError, activate
    from vanam.models.package import load_package
    from vanam.models.registry import ModelUnavailable

    p = _open(ctx)
    uid, _actor = _officer_auth(p, user)
    try:
        package = p.conn.execute("SELECT value FROM app_setting WHERE key=?",
                                 (f"candidate_path:{candidate}",)).fetchone()
        model = p.conn.execute("SELECT role FROM candidate_model WHERE id=?",
                               (candidate,)).fetchone()
        if package is None or model is None:
            raise ControlError("register a verified runnable package before activation")
        load_package(Path(package['value']), model['role'])
        activate(p, candidate, user_id=uid)
    except (ControlError, ModelUnavailable) as e:
        raise _fail(str(e)) from e
    typer.echo(f"Candidate {candidate} activated in the registry.")


@model_app.command("rollback")
def model_rollback_cmd(ctx: typer.Context, role: str, user: str) -> None:
    from vanam.model_control import ControlError, rollback

    p = _open(ctx)
    uid, _actor = _officer_auth(p, user)
    try:
        previous = rollback(p, role, user_id=uid)
    except ControlError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Restored candidate {previous} in the registry.")


@app.command("benchmark")
def benchmark_cmd(ctx: typer.Context,
                  folder: Annotated[Path, typer.Option("--folder")], limit: int = 50) -> None:
    """Measure this machine on a representative folder, not a field performance claim."""
    from vanam.benchmark import benchmark
    from vanam.models.registry import ModelUnavailable

    try:
        result = benchmark(_open(ctx), folder, limit=limit)
    except (ValueError, OSError, ModelUnavailable) as e:
        raise _fail(str(e)) from e
    typer.echo(json.dumps(result, sort_keys=True, indent=2))


@app.command("eval")
def eval_cmd(out: Annotated[Path, typer.Option("--out", help="Result folder (resumable).")],
             labels: Annotated[Path | None, typer.Option("--labels", help="eval/MANIFEST.csv")
                               ] = None,
             images_root: Annotated[Path | None, typer.Option("--images-root")] = None,
             exclude: Annotated[Path | None, typer.Option(
                 "--exclude", help="eval/EXCLUDED.csv: drop these rows (never applied by default)")
                 ] = None,
             rescore: Annotated[Path | None, typer.Option(
                 "--rescore", help="Rebuild the report from an existing results.csv; no models")
                 ] = None,
             split: Annotated[str, typer.Option("--split", help="tune, test or all")] = "all",
             variant: Annotated[str, typer.Option(
                 "--variant", help="baseline (crops, no country filter) or fixed")] = "fixed",
             device: Annotated[str, typer.Option("--device", help="cuda, cpu or auto")] = "auto",
             limit_per_species: Annotated[int | None, typer.Option("--limit-per-species")] = None,
             country: Annotated[str, typer.Option("--country")] = "IND",
             classify_min_conf: Annotated[float, typer.Option("--classify-min-conf")] = 0.1,
             alarm_conf: Annotated[float | None, typer.Option(
                 "--alarm-conf", help="Empty-frame rule: animal box score that counts (D-190).")
             ] = None,
             blank_empty_score: Annotated[float | None, typer.Option(
                 "--blank-empty-score", help="Empty-frame rule: frame blank score that clears a "
                 "weak box. Off when absent.")] = None,
             blank_empty_max_conf: Annotated[float, typer.Option(
                 "--blank-empty-max-conf", help="Empty-frame rule: ... when the best box is "
                 "below this.")] = 0.7,
             local_species: Annotated[str, typer.Option(
                 "--local-species", help="off, or suggest: also score the local species "
                 "suggestions (D-200) in a separate report section.")] = "off",
             ) -> None:
    """Score the stock detector and classifier on a labelled photo set (a public proxy set)."""
    from vanam.empty_rule import EmptyRule
    from vanam.evaluate import (
        VARIANTS,
        EvalError,
        apply_exclusions,
        load_species_map,
        read_exclusions,
        read_manifest,
        run_eval,
        run_suggestion_pass,
        select_rows,
        write_report,
        write_suggestion_section,
    )
    from vanam.evaluate import rescore as rescore_report
    from vanam.models.registry import ModelUnavailable
    from vanam.models.stock import StockClassifier, StockDetector, stock_weights_from_env

    if rescore is not None:
        try:
            report = rescore_report(rescore, out, exclude)
        except EvalError as e:
            raise _fail(str(e), 2) from e
        typer.echo(f"rescored {rescore}; report: {report}")
        return
    try:
        if labels is None or images_root is None:
            raise EvalError("--labels and --images-root are required unless --rescore is given")
        if variant not in VARIANTS:
            raise EvalError(f"unknown variant {variant!r}; use baseline or fixed")
        if device not in ("cuda", "cpu", "auto"):
            raise EvalError(f"unknown device {device!r}; use cuda, cpu or auto")
        if local_species not in ("off", "suggest"):
            raise EvalError(f"unknown --local-species {local_species!r}; use off or suggest")
        if not images_root.is_dir():
            raise EvalError(f"images folder not found: {images_root}")
        rule = None
        if alarm_conf is not None or blank_empty_score is not None:
            try:
                rule = EmptyRule(alarm_conf=0.5 if alarm_conf is None else alarm_conf,
                                 blank_score=blank_empty_score, blank_max_conf=blank_empty_max_conf)
            except ValueError as e:
                raise EvalError(str(e)) from e
        rows = select_rows(read_manifest(labels), split=split, limit_per_species=limit_per_species)
        if exclude is not None:
            rows, _ = apply_exclusions(rows, read_exclusions(exclude))
        if not rows:
            raise EvalError("no photos match this split")
    except EvalError as e:
        raise _fail(str(e), 2) from e
    try:
        det_w, cls_dir = stock_weights_from_env()
        if det_w is None or cls_dir is None:
            raise ModelUnavailable("set VANAM_STOCK_DETECTOR_WEIGHTS and "
                                   "VANAM_STOCK_CLASSIFIER_DIR to the stock weights")
        det = StockDetector(det_w, device=device)
        cls = StockClassifier(cls_dir, device=device,
                              classify_input="frame" if variant == "fixed" else "crop",
                              local_species=local_species)
        summary = run_eval(rows, images_root=images_root, det=det, cls=cls, variant=variant,
                           out_dir=out, country=country, floor=classify_min_conf, split=split,
                           species=load_species_map(), empty_rule=rule,
                           progress=lambda m: typer.echo(f"progress {m}"))
        report = write_report(out, exclude=exclude)
        if local_species == "suggest":
            run_suggestion_pass(rows, images_root=images_root, det=det, cls=cls, out_dir=out,
                                country=country, floor=classify_min_conf,
                                progress=lambda m: typer.echo(f"progress {m}"))
            report = write_suggestion_section(out, exclude=exclude)
    except EvalError as e:
        raise _fail(str(e), 2) from e
    except (ModelUnavailable, OSError, RuntimeError) as e:
        raise _fail(str(e)) from e
    typer.echo(f"done {summary.done} photos ({summary.skipped} already done); report: {report}")


@app.command("second-review-sample")
def second_review_sample_cmd(ctx: typer.Context, size: int, seed: int) -> None:
    """Draw and persist a seeded second-review sample (already-assigned events excluded)."""
    from vanam.review import ReviewError
    from vanam.second_review import draw_sample
    try:
        drawn = draw_sample(_open(ctx), size=size, seed=seed, user_id=None)
    except ReviewError as e:
        raise _fail(str(e)) from e
    typer.echo(json.dumps(drawn))


@app.command("second-review")
def second_review_cmd(ctx: typer.Context, event_id: int, labels: str, user: str) -> None:
    """Record independent labels (comma-separated); same reviewer refuses."""
    from vanam.review import ReviewError
    from vanam.second_review import record_second_review

    p = _open(ctx)
    password = getpass.getpass(f"Password for {user}: ")
    try:
        account = authenticate(p, user, password)
        agrees = record_second_review(p, event_id, user_id=account.id,
                                      labels=[s.strip() for s in labels.split(',') if s.strip()])
    except (AuthError, ReviewError) as e:
        raise _fail(str(e)) from e
    typer.echo("Agreement recorded." if agrees else "Disagreement recorded; datasets invalidated.")


splits_app = typer.Typer(no_args_is_help=True, help="Persist leakage-safe dataset splits.")
app.add_typer(splits_app, name="splits")


@splits_app.command("assign")
def splits_assign_cmd(ctx: typer.Context) -> None:
    """Assign configured connected groups once; reuse persisted splits thereafter."""
    from vanam.splits import SplitError, assign_splits

    try:
        result = assign_splits(_open(ctx), actor=_os_actor())
    except SplitError as e:
        raise _fail(str(e)) from e
    typer.echo(f"{result.groups_total} groups, {result.groups_new} new; "
               f"{result.events_assigned} events assigned.")
    for message in result.merges_logged:
        typer.echo(message)


if __name__ == "__main__":  # pragma: no cover
    app()
