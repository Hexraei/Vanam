"""The `vanam` command line for M0/M1."""

from __future__ import annotations

import os
import stat

from typer.testing import CliRunner

from vanam.cli import app

runner = CliRunner()


def run(*args, input=None):
    result = runner.invoke(app, [str(a) for a in args], input=input)
    return result


def test_init_then_ingest_then_verify(tmp_path, card):
    proj = tmp_path / "proj"
    r = run("init", proj, "--name", "Demo Division")
    assert r.exit_code == 0, r.output
    assert "Created Vanam project" in r.output

    r = run("--project", proj, "camera", "add", "CAM-01", "--name", "Nullah crossing")
    assert r.exit_code == 0, r.output

    r = run("--project", proj, "ingest", "--source", card.root, "--camera", "CAM-01",
            "--label", "card A")
    assert r.exit_code == 0, r.output
    assert "complete" in r.output
    assert "copied_verified" in r.output
    assert "NO VERIFIED SECOND COPY" in r.output

    r = run("--project", proj, "verify")
    assert r.exit_code == 0, r.output
    assert "OK" in r.output


def test_init_twice_fails_without_changing_anything(tmp_path):
    proj = tmp_path / "proj"
    assert run("init", proj, "--name", "A").exit_code == 0
    r = run("init", proj, "--name", "B")
    assert r.exit_code != 0
    assert "already" in r.output


def test_ingest_with_backup_reports_verified_second_copy(tmp_path, card):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo")
    r = run("--project", proj, "ingest", "--source", card.root,
            "--backup-to", tmp_path / "disk2")
    assert r.exit_code == 0, r.output
    assert "Verified second copy" in r.output
    r = run("--project", proj, "batches")
    assert "second copy: yes" in r.output


def test_verify_exits_nonzero_and_names_the_changed_file(tmp_path, card):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo")
    run("--project", proj, "ingest", "--source", card.root)
    victim = next(p for p in (proj / "originals").rglob("*") if p.is_file())
    os.chmod(victim, stat.S_IWRITE | stat.S_IREAD)
    victim.write_bytes(b"changed")
    r = run("--project", proj, "verify")
    assert r.exit_code == 1
    assert "CHANGED" in r.output and victim.name in r.output


def test_partial_batch_banner_and_acknowledgement(tmp_path, card, monkeypatch):
    from vanam.ingest import run as run_mod
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo")
    target = card.images[0]
    real = run_mod.sha256_file
    monkeypatch.setattr(run_mod, "sha256_file",
                        lambda p: (_ for _ in ()).throw(OSError("bad")) if p == target
                        else real(p))
    r = run("--project", proj, "ingest", "--source", card.root)
    monkeypatch.undo()
    assert r.exit_code == 2, r.output                 # partial is not success
    assert "PARTIAL" in r.output and "IMG_0001.JPG" in r.output

    r = run("--project", proj, "batches")
    assert "NEEDS ACKNOWLEDGEMENT" in r.output

    pw = "correct horse battery\ncorrect horse battery\n"
    assert run("--project", proj, "user", "add", "ravi", "--role", "range_officer",
               input=pw).exit_code == 0
    r = run("--project", proj, "batch", "ack", "1", "--user", "ravi",
            input="correct horse battery\n")
    assert r.exit_code == 0, r.output
    r = run("--project", proj, "batches")
    assert "NEEDS ACKNOWLEDGEMENT" not in r.output and "acknowledged by ravi" in r.output


def test_commands_outside_a_project_explain_how_to_start(tmp_path):
    r = run("--project", tmp_path, "batches")
    assert r.exit_code != 0
    assert "vanam init" in r.output
