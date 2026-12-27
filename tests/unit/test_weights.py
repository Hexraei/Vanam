from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

from vanam.models import weights as w


class FakeTransport:
    def __init__(self, data: bytes, ranges: bool = True):
        self.data, self.ranges, self.reads = data, ranges, []

    def size(self, url):
        return len(self.data) if self.ranges else None

    def read(self, url, start, end):
        self.reads.append(start)
        return self.data[start:end + 1]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def test_weights_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("VANAM_WEIGHTS_DIR", str(tmp_path / "x"))
    assert w.weights_dir() == tmp_path / "x"


def test_weights_dir_default_is_per_user(monkeypatch, tmp_path):
    monkeypatch.delenv("VANAM_WEIGHTS_DIR", raising=False)
    if sys.platform == "win32":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        assert w.weights_dir() == tmp_path / "vanam" / "weights"
    else:
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        assert w.weights_dir() == tmp_path / "vanam" / "weights"


def test_ranged_download_verifies_and_installs(tmp_path):
    data = bytes(range(256)) * 40
    t = FakeTransport(data)
    dest = tmp_path / "m.pth"
    seen = []
    w.download_ranged("u", dest, sha(data), transport=t, chunk=1000, workers=3,
                      progress=lambda d, n: seen.append(d))
    assert dest.read_bytes() == data
    assert not dest.with_name("m.pth.part").exists()
    assert seen and seen[-1] == len(data)


def test_ranged_download_resumes_without_refetching(tmp_path):
    data = bytes(range(256)) * 40
    dest = tmp_path / "m.pth"
    part = dest.with_name("m.pth.part")
    part.write_bytes(data[:3000] + bytes(len(data) - 3000))
    dest.with_name("m.pth.part.json").write_text(
        f'{{"size": {len(data)}, "chunk": 1000, "done": [0, 1, 2]}}')
    t = FakeTransport(data)
    w.download_ranged("u", dest, sha(data), transport=t, chunk=1000, workers=1)
    assert dest.read_bytes() == data
    assert min(t.reads) >= 3000


def test_wrong_hash_is_deleted_not_kept(tmp_path):
    dest = tmp_path / "m.pth"
    with pytest.raises(w.WeightsError, match="sha256"):
        w.download_ranged("u", dest, sha(b"other"), transport=FakeTransport(b"abc" * 500),
                          chunk=500)
    assert not dest.exists()
    assert not dest.with_name("m.pth.part").exists()


def test_server_without_ranges_is_refused(tmp_path):
    with pytest.raises(w.WeightsError, match="range"):
        w.download_ranged("u", tmp_path / "m", "0", transport=FakeTransport(b"x", ranges=False))


def _fake_classifier(src: Path) -> bytes:
    src.mkdir(parents=True)
    blob = b"classifier-weights"
    (src / w.CLASSIFIER_FILE).write_bytes(blob)
    for name in w.CLASSIFIER_SIDE_FILES:
        (src / name).write_text("x")
    (src / "md_v5a.pt").write_text("unneeded")
    return blob


def test_fetch_classifier_copies_only_what_is_needed(tmp_path, monkeypatch):
    blob = _fake_classifier(tmp_path / "kaggle")
    monkeypatch.setattr(w, "CLASSIFIER_SHA256", sha(blob))
    dest = tmp_path / "weights"
    target = w.fetch_classifier(dest, downloader=lambda handle: tmp_path / "kaggle")
    assert w.classifier_state(target).verified
    assert not (target / "md_v5a.pt").exists()


def test_fetch_classifier_refuses_wrong_hash(tmp_path):
    _fake_classifier(tmp_path / "kaggle")
    with pytest.raises(w.WeightsError, match="pinned"):
        w.fetch_classifier(tmp_path / "weights", downloader=lambda h: tmp_path / "kaggle")
    assert not (tmp_path / "weights" / w.CLASSIFIER_DIR).exists()


def test_fetch_detector_skips_a_verified_file(tmp_path, monkeypatch):
    blob = b"detector"
    monkeypatch.setattr(w, "DETECTOR_SHA256", sha(blob))
    (tmp_path / w.DETECTOR_FILE).write_bytes(blob)
    t = FakeTransport(b"never read")
    w.fetch_detector(tmp_path, transport=t)
    assert t.reads == []


def test_states_report_missing_and_mismatch(tmp_path):
    assert w.detector_state(tmp_path / "nope").detail == "missing"
    (tmp_path / "d.pth").write_bytes(b"wrong")
    st = w.detector_state(tmp_path / "d.pth")
    assert st.present and not st.verified
    assert w.classifier_state(tmp_path / "nope").present is False
    (tmp_path / "c").mkdir()
    assert "incomplete" in w.classifier_state(tmp_path / "c").detail


def test_missing_message_names_file_and_command(tmp_path):
    msg = w.missing_message(tmp_path / "d.pth", tmp_path / "c")
    assert "vanam models fetch" in msg and "d.pth" in msg
    assert msg.isascii()
    assert w.missing_message(tmp_path / "d.pth", tmp_path / "c", need_detector=False,
                             need_classifier=False) is None
