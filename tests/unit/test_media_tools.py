"""ffprobe and ffmpeg: never taken from the current folder, and only local files are opened
(DECISIONS D-079). The programs are faked, so this runs where they are not installed."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from vanam.ingest import exif
from vanam.video import frames, probe


def fake_tool(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / (name + (".exe" if sys.platform == "win32" else ""))
    exe.write_bytes(b"MZ")
    os.chmod(exe, 0o755)
    return exe


@pytest.fixture
def ran(monkeypatch):
    calls: list[list[str]] = []

    def run(args, **kw):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="{}", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


@pytest.mark.parametrize("entry", ["", ".", "sub", "absolute"])
def test_a_tool_in_the_current_folder_is_never_used(tmp_path, monkeypatch, ran, entry):
    card = tmp_path / "card"
    for name in ("ffprobe", "ffmpeg"):
        fake_tool(card, name)
        fake_tool(card / "sub", name)
    monkeypatch.chdir(card)
    monkeypatch.setenv("PATH", str(card) if entry == "absolute" else entry)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    assert not exif.ffprobe_available() and probe.ffprobe_path() is None
    assert exif.read_video_creation_time(card / "v.mp4") is None
    assert probe.probe_video(card / "v.mp4") is None
    with pytest.raises(frames.FrameError):
        frames._run_ffmpeg(["-i", "v.mp4", "out.jpg"])
    assert ran == []


def test_extract_frames_refuses_tools_that_are_only_in_the_current_folder(
        project, tmp_path, monkeypatch):
    for name in ("ffprobe", "ffmpeg"):
        fake_tool(tmp_path / "card", name)
    monkeypatch.chdir(tmp_path / "card")
    monkeypatch.setenv("PATH", ".")
    with pytest.raises(frames.FrameError, match="not found on PATH"):
        frames.extract_frames(project)


def test_tools_run_by_absolute_path_and_open_local_files_only(tmp_path, monkeypatch, ran):
    tools = tmp_path / "tools"
    exes = {name: os.path.normcase(fake_tool(tools, name)) for name in ("ffprobe", "ffmpeg")}
    monkeypatch.setenv("PATH", os.pathsep.join(["", str(tools)]))
    video = str(tmp_path / "v.mp4")
    exif.read_video_creation_time(video)
    probe.probe_video(video)
    frames._run_ffmpeg(["-i", video, "out.jpg"])
    assert [os.path.normcase(a[0]) for a in ran] == [
        exes["ffprobe"], exes["ffprobe"], exes["ffmpeg"]]
    for args in ran:                                 # an input option: it must precede the input
        at = args.index("-protocol_whitelist")
        assert args[at + 1] == "file" and at < args.index(video)
