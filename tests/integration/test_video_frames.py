"""Gate G3 (frames part): ffmpeg frame extraction for video captures.

Clips are generated with ffmpeg's testsrc so they are real containers, not placeholder bytes.
Skipped where ffmpeg/ffprobe are absent (e.g. a Windows dev machine without them installed).
"""
from __future__ import annotations

import shutil
import subprocess

import pytest

from vanam.config import load_config
from vanam.ingest.run import ingest
from vanam.video.frames import FrameError, extract_frames
from vanam.video.probe import probe_video

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed")


def make_clip(path, seconds: float = 3.0, rate: int = 5):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
         f"testsrc=size=128x96:rate={rate}:duration={seconds}",
         "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True)
    return path


@pytest.fixture
def video_project(project, tmp_path):
    card = tmp_path / "vcard"
    card.mkdir()
    make_clip(card / "VID_0001.mp4", seconds=3.0)
    make_clip(card / "VID_0002.mp4", seconds=1.0)
    ingest(project, card)
    toml = project.root / "vanam.toml"
    project.config = load_config(project.root)  # parse check on the default template
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "placeholder_thresholds_accepted = false",
        "placeholder_thresholds_accepted = true"), encoding="utf-8")
    project.config = load_config(project.root)
    return project


def q(project, sql, *args):
    return project.conn.execute(sql, args).fetchall()


def scalar(project, sql, *args):
    return project.conn.execute(sql, args).fetchone()[0]


def test_probe_reads_container_facts(tmp_path):
    clip = make_clip(tmp_path / "clip.mp4", seconds=2.0, rate=5)
    probe = probe_video(clip)
    assert probe is not None
    assert (probe.width, probe.height) == (128, 96)
    assert abs(probe.duration_s - 2.0) < 0.2
    assert abs(probe.fps - 5.0) < 0.1


def test_grid_frames_plus_first_and_last_are_extracted(video_project):
    result = extract_frames(video_project)
    assert result.media_processed == 2 and result.errors == []
    media_id = scalar(video_project,
                      "SELECT m.id FROM media m JOIN capture c ON c.media_id = m.id "
                      "WHERE c.original_filename = 'VID_0001.mp4'")
    frames = q(video_project,
               "SELECT * FROM frame WHERE media_id=? ORDER BY frame_index", media_id)
    assert len(frames) >= 3  # t=0,1,2 grid plus the final frame
    assert frames[0]["t_offset_s"] == 0.0                      # first frame always included
    assert frames[0]["extract_rule"] == "fps=1;first_last"
    duration = scalar(video_project, "SELECT duration_s FROM media WHERE id=?", media_id)
    assert duration and abs(duration - 3.0) < 0.2
    assert frames[-1]["t_offset_s"] >= duration - 1.0          # last frame near the end
    for row in frames:
        assert (video_project.root / row["frame_relpath"]).is_file()
        assert row["frame_relpath"].startswith(f"frames/{media_id}/")


def test_probe_fields_fill_once_from_null(video_project):
    extract_frames(video_project)
    row = q(video_project,
            "SELECT width, height, duration_s, fps FROM media m "
            "JOIN capture c ON c.media_id = m.id "
            "WHERE c.original_filename = 'VID_0001.mp4'")[0]
    assert (row["width"], row["height"]) == (128, 96)
    assert abs(row["fps"] - 5.0) < 0.1
    # A second run must not try to change them (schema trigger would refuse; COALESCE avoids it)
    extract_frames(video_project)


def test_rerun_skips_completed_media(video_project):
    extract_frames(video_project)
    before = scalar(video_project, "SELECT count(*) FROM frame")
    result = extract_frames(video_project)
    assert result.media_processed == 0 and result.media_skipped == 2
    assert scalar(video_project, "SELECT count(*) FROM frame") == before


def test_missing_frame_files_are_regenerated(video_project):
    extract_frames(video_project)
    media_id = scalar(video_project,
                      "SELECT m.id FROM media m JOIN capture c ON c.media_id = m.id "
                      "WHERE c.original_filename = 'VID_0001.mp4'")
    victim = q(video_project,
               "SELECT frame_relpath FROM frame WHERE media_id=? LIMIT 1", media_id)[0]
    (video_project.root / victim["frame_relpath"]).unlink()
    before = scalar(video_project, "SELECT count(*) FROM frame WHERE media_id=?", media_id)
    result = extract_frames(video_project)
    assert result.media_processed == 1
    assert scalar(video_project, "SELECT count(*) FROM frame WHERE media_id=?",
                  media_id) == before
    assert (video_project.root / victim["frame_relpath"]).is_file()


def test_refuses_without_frame_interval_config(video_project):
    toml = video_project.root / "vanam.toml"
    text = toml.read_text(encoding="utf-8").replace("frame_interval_seconds = 1.0",
                                                    "# frame_interval_seconds = 1.0")
    toml.write_text(text, encoding="utf-8")
    video_project.config = load_config(video_project.root)
    with pytest.raises(FrameError, match="frame_interval_seconds"):
        extract_frames(video_project)


def test_extract_refuses_when_placeholders_not_acknowledged(video_project):
    toml = video_project.root / "vanam.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        "placeholder_thresholds_accepted = true",
        "placeholder_thresholds_accepted = false"), encoding="utf-8")
    video_project.config = load_config(video_project.root)
    with pytest.raises(FrameError, match="placeholder_thresholds_accepted"):
        extract_frames(video_project)
