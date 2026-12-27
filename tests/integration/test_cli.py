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
    r = run("init", proj, "--name", "Demo Division", "--mock")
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
    assert run("init", proj, "--name", "A", "--mock").exit_code == 0
    r = run("init", proj, "--name", "B", "--mock")
    assert r.exit_code != 0
    assert "already" in r.output


def test_ingest_with_backup_reports_verified_second_copy(tmp_path, card):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo", "--mock")
    r = run("--project", proj, "ingest", "--source", card.root,
            "--backup-to", tmp_path / "disk2")
    assert r.exit_code == 0, r.output
    assert "Verified second copy" in r.output
    r = run("--project", proj, "batches")
    assert "second copy: yes" in r.output


def test_verify_exits_nonzero_and_names_the_changed_file(tmp_path, card):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo", "--mock")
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
    run("init", proj, "--name", "Demo", "--mock")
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


def _project_with_card(tmp_path, card, camera="CAM-01"):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo", "--mock")
    run("--project", proj, "camera", "add", camera)
    run("--project", proj, "ingest", "--source", card.root, "--camera", camera)
    pw = "correct horse battery\ncorrect horse battery\n"
    run("--project", proj, "user", "add", "ravi", "--role", "range_officer", input=pw)
    return proj


def test_ingest_reports_capture_time_quality(tmp_path, card):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo", "--mock")
    r = run("--project", proj, "ingest", "--source", card.root)
    assert "Capture times:" in r.output and "exif" in r.output and "fs_fallback" in r.output


def test_offset_set_previews_and_declining_changes_nothing(tmp_path, card):
    proj = _project_with_card(tmp_path, card)
    r = run("--project", proj, "offset", "set", "--camera", "CAM-01", "--seconds", "3600",
            "--reason", "clock 1h slow", "--user", "ravi", input="n\n")
    assert r.exit_code == 1, r.output
    assert "+01:00:00" in r.output
    assert "2026-03-01 18:00:00 -> 2026-03-01 19:00:00" in r.output     # local project time
    assert "Raw camera times are kept" in r.output
    assert "Nothing was changed" in r.output
    r = run("--project", proj, "offset", "list")
    assert "No clock offsets" in r.output


def test_offset_set_with_clock_reading_applies_after_confirm_and_password(tmp_path, card):
    proj = _project_with_card(tmp_path, card)
    r = run("--project", proj, "offset", "set", "--camera", "CAM-01",
            "--camera-shows", "2026-03-05 09:00:00", "--actual", "2026-03-05 09:30:00",
            "--reason", "photographed phone clock at pickup", "--user", "ravi",
            input="y\ncorrect horse battery\n")
    assert r.exit_code == 0, r.output
    assert "+00:30:00" in r.output and "Applied offset" in r.output
    r = run("--project", proj, "offset", "list")
    assert "CAM-01" in r.output and "+00:30:00" in r.output and "ravi" in r.output


def test_offset_replace_supersedes(tmp_path, card):
    proj = _project_with_card(tmp_path, card)
    run("--project", proj, "offset", "set", "--camera", "CAM-01", "--seconds", "60",
        "--reason", "first", "--user", "ravi", input="y\ncorrect horse battery\n")
    r = run("--project", proj, "offset", "set", "--camera", "CAM-01", "--seconds", "120",
            "--reason", "second", "--user", "ravi", input="y\ncorrect horse battery\n")
    assert r.exit_code == 1 and "replace" in r.output
    r = run("--project", proj, "offset", "replace", "1", "--seconds", "120",
            "--reason", "re-checked", "--user", "ravi", input="y\ncorrect horse battery\n")
    assert r.exit_code == 0, r.output
    r = run("--project", proj, "offset", "list")
    assert "superseded by 2" in r.output


def test_offset_suggest_reports_without_changing(tmp_path, card):
    proj = _project_with_card(tmp_path, card)
    r = run("--project", proj, "offset", "suggest")
    assert r.exit_code == 0 and "No implausible" in r.output


def test_batch_set_camera_and_timestamps_backfill(tmp_path, card):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo", "--mock")
    run("--project", proj, "camera", "add", "CAM-09")
    run("--project", proj, "ingest", "--source", card.root)
    r = run("--project", proj, "batch", "set-camera", "1", "CAM-09")
    assert r.exit_code == 0, r.output
    assert "CAM-09" in r.output
    r = run("--project", proj, "timestamps")
    assert r.exit_code == 0, r.output
    assert "0 capture(s) needed reading" in r.output and "exif" in r.output


def test_analyze_with_mock_models_is_labelled_fake_everywhere(tmp_path, card):
    proj = tmp_path / "proj"
    run("init", proj, "--name", "Demo", "--mock")
    run("--project", proj, "ingest", "--source", card.root)
    r = run("--project", proj, "analyze")
    assert r.exit_code == 2, r.output                    # two unreadable images
    assert r.output.count("MOCK MODEL: outputs are fake") >= 2
    assert "detect errors" in r.output and "IMG_9001.JPG" in r.output
    r = run("--project", proj, "runs")
    assert "MOCK" in r.output and "mock-detector" in r.output
    r = run("--project", proj, "analyze")
    assert r.exit_code == 0 and "Nothing to analyze" in r.output
