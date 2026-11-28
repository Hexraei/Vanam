"""`vanam` command line. Output is plain ASCII so it renders on any Windows console."""

from __future__ import annotations

import getpass
from pathlib import Path
from typing import Annotated

import typer

from vanam.backup import backup_media, backup_project, second_copy_status
from vanam.batches import BatchError, acknowledge_batch, list_batches
from vanam.cameras import CameraError, add_camera, list_cameras
from vanam.ingest.run import DONE_STATES, IngestError, ingest
from vanam.project import Project, ProjectError, init_project, open_project
from vanam.users import ROLES, AuthError, UserError, add_user, authenticate
from vanam.verify import verify

app = typer.Typer(no_args_is_help=True, add_completion=False,
                  help="Vanam: offline camera-trap ingest and review (proposal stage).")
camera_app = typer.Typer(no_args_is_help=True, help="Manage cameras (deployments).")
user_app = typer.Typer(no_args_is_help=True, help="Manage local users.")
batch_app = typer.Typer(no_args_is_help=True, help="Act on one import batch.")
app.add_typer(camera_app, name="camera")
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
    except ProjectError as e:
        raise _fail(str(e)) from e


@app.command()
def init(path: Annotated[Path, typer.Argument(help="Folder to create the project in.")],
         name: Annotated[str, typer.Option(help="Division or project name.")]) -> None:
    """Create a new project folder: config, database and storage folders."""
    try:
        root = init_project(path, name=name)
    except ProjectError as e:
        raise _fail(str(e)) from e
    typer.echo(f"Created Vanam project at {root}")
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
    for flag in result.cross_camera:
        typer.echo(f"ATTENTION: {flag.source_relpath} has identical content to a capture from "
                   f"camera(s) {', '.join(flag.other_cameras)}. Possible mislabelled card; both "
                   "captures were kept.")

    if backup_to is not None:
        rep = backup_media(proj, backup_to, batch_id=result.batch_id, actor=_os_actor())
        for rel, err in rep.failed:
            typer.echo(f"BACKUP FAILED {rel}: {err}")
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
    report = verify(proj, batch_ids=batch)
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


@app.command("backup")
def backup_cmd(ctx: typer.Context,
               to: Annotated[Path, typer.Option("--to", help="Second disk folder.")]) -> None:
    """Hash-verified copy of all originals plus a database snapshot to a second disk."""
    proj = _open(ctx)
    rep = backup_project(proj, to, actor=_os_actor())
    typer.echo(f"Backup to {rep.target}: {rep.verified} copied and verified, "
               f"{rep.already_verified} already verified, {len(rep.failed)} failed.")
    typer.echo(f"Database snapshot: {rep.db_snapshot}")
    for rel, err in rep.failed:
        typer.echo(f"FAILED {rel}: {err}")
    if rep.failed:
        raise typer.Exit(1)


if __name__ == "__main__":  # pragma: no cover
    app()
