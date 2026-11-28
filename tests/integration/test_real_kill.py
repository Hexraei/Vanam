"""Kill a real ingest process mid-copy (TerminateProcess / SIGKILL) and resume it."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from vanam.ingest.run import ingest

CHILD = r"""
import os, sys, time
from pathlib import Path
from vanam.ingest import copy as copy_mod
from vanam.ingest.run import ingest
from vanam.project import open_project

root, source, marker = sys.argv[1:4]
real = copy_mod.copy_to_temp
n = {"calls": 0}
def slow(src, tmp):
    n["calls"] += 1
    if n["calls"] == 4:
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(src.read_bytes()[:7])
        Path(marker).write_text(str(os.getpid()))
        time.sleep(120)
    real(src, tmp)
copy_mod.copy_to_temp = slow
ingest(open_project(root), source)
"""


def test_killed_process_is_recovered_on_next_run(project, card, tmp_path):
    marker = tmp_path / "ready"
    proc = subprocess.Popen([sys.executable, "-c", CHILD, str(project.root), str(card.root),
                             str(marker)])
    try:
        deadline = time.monotonic() + 60
        while not (marker.exists() and marker.read_text()):
            assert proc.poll() is None, "child exited early"
            assert time.monotonic() < deadline, "child never reached the copy"
            time.sleep(0.05)
        # On Windows, a venv's python.exe is a launcher that runs the interpreter as a child
        # process; kill the interpreter that holds the lock, as a crash would.
        os.kill(int(marker.read_text()), getattr(signal, "SIGKILL", signal.SIGTERM))
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=30)

    status = project.conn.execute("SELECT status FROM import_batch").fetchone()[0]
    assert status == "running"
    assert any(p.name.endswith(".tmp") for p in Path(project.originals).rglob("*"))

    result = ingest(project, card.root)
    assert result.resumed and result.status == "complete"
    assert result.recovery.interrupted_batches == [result.batch_id]
    assert not any(p.name.endswith(".tmp") for p in Path(project.originals).rglob("*"))
    n = project.conn.execute("SELECT count(*) FROM capture").fetchone()[0]
    assert n == len(card.media_files)
