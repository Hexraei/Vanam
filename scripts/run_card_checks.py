# ruff: noqa: E501  (long evidence strings)
"""Dry-run the RUNBOOK real-card checklist against SYNTHETIC cards, through the real web API.

Usage: uv run --python 3.11 python scripts/run_card_checks.py [--bulk N] [--markdown FILE]

Starts a throwaway project and a real ``vanam serve`` on a random loopback port (as
web/e2e/global-setup.ts does), signs in, and drives the checklist over HTTP with the same
headers as the page (X-Vanam-Request, Origin, X-Vanam-Token). Cards are folders made by
scripts/make_synthetic_card.py; a ``subst`` drive letter holds card A, then card B, so the same
drive letter carries different cards. Everything lives under a temp folder, and only the server
process tree, the drive letter and the folder ACL this script created are stopped or restored.

*** This is NOT a real-card test: no USB / SD controller, no removable-drive detection, no real
*** read errors, no eject. Each row below says what was and was not exercised.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tests"))

import make_synthetic_card as msc  # noqa: E402

PASSWORD = "synthetic-card-run-password-1"
SETTINGS = {
    "# event_gap_seconds = 300": "event_gap_seconds = 30",
    "placeholder_thresholds_accepted = false": "placeholder_thresholds_accepted = true",
    "# session_idle_minutes = 30": "session_idle_minutes = 30",
    "# session_max_hours = 12": "session_max_hours = 12",
}


@dataclass
class Row:
    item: str
    result: str          # PASS | FAIL | SKIPPED
    evidence: str


@dataclass
class Run:
    rows: list[Row] = field(default_factory=list)

    def add(self, item: str, result: str, evidence: str) -> None:
        self.rows.append(Row(item, result, evidence))
        print(f"[{result}] {item}\n        {evidence}", flush=True)


# --- the server and the API ---------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Api:
    def __init__(self, port: int) -> None:
        self.port = port
        self.cookie = ""
        self.token = ""

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 30,
             ) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        headers = {"Origin": f"http://127.0.0.1:{self.port}"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        data = None
        if method != "GET":
            headers.update({"X-Vanam-Request": "1", "X-Vanam-Token": self.token,
                            "Content-Type": "application/json"})
            data = json.dumps(body or {})
        try:
            conn.request(method, path, data, headers)
            resp = conn.getresponse()
            raw = resp.read()
            cookie = resp.getheader("Set-Cookie")
            if cookie:
                self.cookie = cookie.split(";", 1)[0]
            try:
                return resp.status, json.loads(raw or b"{}")
            except ValueError:
                return resp.status, {"raw": raw[:200].decode("utf-8", "replace")}
        finally:
            conn.close()

    def login(self, name: str = "admin") -> None:
        self.cookie = ""
        status, js = self.call("POST", "/api/login", {"name": name, "password": PASSWORD})
        assert status == 200, f"login failed {status} {js}"
        self.token = js["token"]


class Server:
    def __init__(self, project: Path, log: Path) -> None:
        self.project, self.log_path = project, log
        self.proc: subprocess.Popen | None = None
        self.api: Api | None = None
        self.starts = 0

    def start(self) -> Api:
        port = free_port()
        code = "import sys; from vanam.cli import app; sys.argv[0]='vanam'; app()"
        self.starts += 1
        log = open(self.log_path.with_suffix(f".{self.starts}.log"), "wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-c", code, "-p", str(self.project), "serve", "--port", str(port)],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        log.close()
        api = Api(port)
        until = time.time() + 90
        while time.time() < until:
            if self.proc.poll() is not None:
                raise RuntimeError(f"vanam serve exited early, see {log.name}")
            try:
                if api.call("GET", "/api/session", timeout=3)[0] == 401:
                    break
            except OSError:
                pass
            time.sleep(0.25)
        else:
            raise RuntimeError("vanam serve did not become ready")
        api.login()
        self.api = api
        return api

    def kill(self) -> None:
        """Stops only the process tree this script started (a hard kill, like a power cut)."""
        if self.proc is not None and self.proc.poll() is None:
            subprocess.run(["taskkill", "/pid", str(self.proc.pid), "/T", "/F"],
                           capture_output=True)
            self.proc.wait(timeout=30)
        self.proc = None


# --- helpers --------------------------------------------------------------------------------

def hash_tree(root: Path) -> str:
    """One hash over every file name, size, time and content under root (links not followed)."""
    h = hashlib.sha256()
    for dirpath, dirs, files in os.walk(msc._ext(root) if msc.WIN else root):
        dirs.sort()
        for name in sorted(files):
            p = Path(dirpath) / name
            try:
                st = os.lstat(p)
                h.update(f"{dirpath}|{name}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8",
                                                                                 "surrogatepass"))
                if not (st.st_file_attributes & 0x400 if msc.WIN else False):
                    h.update(p.read_bytes())
            except OSError:
                h.update(b"unreadable")
    return h.hexdigest()


def place(slot: Path, card: Path) -> None:
    """Make ``slot`` hold exactly ``card`` (the 'swap the card' step; the drive letter stays)."""
    for child in list(slot.iterdir()):
        if child.is_dir() and not child.is_symlink():
            msc.remove_tree(child)
        else:
            child.unlink()
    shutil.copytree(card, slot, dirs_exist_ok=True, copy_function=shutil.copy2,
                    ignore=shutil.ignore_patterns(msc.JUNCTION_NAME))


def wait_job(api: Api, job_id: int, timeout: float = 240) -> dict:
    until = time.time() + timeout
    job: dict = {}
    while time.time() < until:
        status, job = api.call("GET", f"/api/imports/{job_id}")
        if status == 200 and job["state"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.3)
    raise TimeoutError(f"job {job_id} still {job.get('state')} after {timeout}s")


def wait_copying(api: Api, job_id: int, min_done: int, timeout: float = 120) -> int | None:
    """The batch id once at least ``min_done`` files are copied and the copy is still running."""
    until = time.time() + timeout
    while time.time() < until:
        _, job = api.call("GET", f"/api/imports/{job_id}")
        if job.get("state") in ("done", "failed", "cancelled"):
            return None
        bid = job.get("batch_id")
        if bid:
            _, st = api.call("GET", f"/api/import/batches/{bid}")
            if st.get("phase") == "copying" and st.get("done", 0) >= min_done:
                return int(bid)
        time.sleep(0.02)
    return None


def start_import(api: Api, source: str, camera: str | None = None) -> int:
    status, js = api.call("POST", "/api/imports", {"source": source, "camera": camera})
    assert status == 201, f"start import {status} {js}"
    return int(js["job"]["id"])


def batch(api: Api, bid: int) -> dict:
    return api.call("GET", f"/api/import/batches/{bid}")[1]


def db(project: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{project / 'vanam.sqlite'}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def summarise(st: dict) -> str:
    return (f"batch {st.get('batch_id')} status={st.get('status')} done={st.get('done')}/"
            f"{st.get('total')} states={st.get('counts_by_state')}")


# --- the checklist --------------------------------------------------------------------------

class Checks:
    def __init__(self, base: Path, bulk: int, run: Run) -> None:
        self.base, self.bulk, self.run = base, bulk, run
        self.cards = base / "cards"          # import_roots[1]: cards imported by folder
        self.src = base / "src"              # generated cards, copied into the slot
        self.slot = base / "slot"            # the folder the drive letter points to
        self.letter = ""
        self.root = ""                       # e.g. Z:\
        self.project = base / "project"
        self.server = Server(self.project, base / "server")
        self.api: Api = None  # type: ignore[assignment]
        self.mapped = False

    def setup(self, letter: str) -> None:
        from vanam.cameras import add_camera
        from vanam.project import init_project, open_project
        from vanam.users import add_user

        self.letter, self.root = letter, f"{letter}:\\"
        self.mapped = False
        for d in (self.cards, self.src, self.slot):
            d.mkdir(parents=True)
        init_project(self.project, name="Synthetic card run")
        toml = self.project / "vanam.toml"
        text = toml.read_text(encoding="utf-8")
        for old, new in SETTINGS.items():
            assert old in text, old
            text = text.replace(old, new, 1)
        text = text.replace("[app]\n", f"[app]\nimport_roots = [{json.dumps(self.root)}, "
                            f"{json.dumps(str(self.cards))}]\n", 1)
        toml.write_text(text, encoding="utf-8")
        p = open_project(self.project)
        try:
            add_user(p, "admin", "admin", PASSWORD, actor="synthetic")
            add_camera(p, "CAM-01", "Synthetic crossing", actor="synthetic")
        finally:
            p.close()
        msc.build_all(self.src / "s0", seed=0, bulk=self.bulk)
        for seed in (2, 3, 4, 6):
            msc.build_card(self.src / f"s{seed}-a", seed=seed, bulk=self.bulk, variant="a")
            msc.build_card(self.src / f"s{seed}-b", seed=seed, bulk=self.bulk, variant="b")
        msc.build_clone(self.src / "s6-a", self.src / "s6-clone")
        subprocess.run(["subst", f"{letter}:", str(self.slot)], check=True, capture_output=True)
        self.mapped = True
        self.api = self.server.start()

    # 1 ------------------------------------------------------------------------------------
    def detect(self) -> None:
        place(self.slot, self.src / "s0" / "card-a")
        _, js = self.api.call("GET", "/api/imports/cards")
        paths = [c["path"] for c in js.get("cards", [])]
        ok = js.get("import_enabled") and any(p.upper().startswith(self.root.upper()) for p in paths)
        self.run.add("Card at drive letter is detected (import_roots includes the letter's root)",
                     "PASS" if ok else "FAIL", f"cards listed: {paths}")

    # 2 ------------------------------------------------------------------------------------
    def swap_same_letter(self) -> None:
        item = "Swap a second card at the same drive letter after a stopped import (API)"
        api = self.api
        place(self.slot, self.src / "s0" / "card-a")
        serial_a = _serial(self.root)
        job1 = start_import(api, self.root, camera="CAM-01")
        b1 = wait_copying(api, job1, 20)
        if b1 is None:
            self.run.add(item, "FAIL", "could not stop part-way: the copy ended first "
                         "(raise --bulk); no verdict")
            return
        st, js = api.call("POST", "/api/import/stop")
        if st != 202:
            self.run.add(item, "FAIL", f"stop refused {st} {js}")
            return
        j1 = wait_job(api, job1)
        s1 = batch(api, b1)
        stopped_ok = j1["state"] == "cancelled" and s1["status"] == "interrupted"
        # Card B in the same slot, imported WITHOUT --camera.
        place(self.slot, self.src / "s0" / "card-b")
        job2 = start_import(api, self.root)
        j2 = wait_job(api, job2)
        b2 = j2["batch_id"]
        s2 = batch(api, b2)
        b_files = _count_media(self.src / "s0" / "card-b")
        new_batch = b2 != b1 and s2["camera"] is None
        all_b = s2["status"] == "complete" and s2["done"] == s2["total"] and s2["done"] >= b_files
        # Card A back, import again: its own batch resumes and completes.
        place(self.slot, self.src / "s0" / "card-a")
        job3 = start_import(api, self.root, camera="CAM-01")
        j3 = wait_job(api, job3)
        s3 = batch(api, j3["batch_id"])
        resumed = j3["batch_id"] == b1 and s3["status"] == "complete"
        ev = (f"stop->{j1['state']}/{s1['status']} at {s1['done']}/{s1['total']}; "
              f"card B: batch {b2} camera={s2['camera']} {s2['status']} {s2['done']}/{s2['total']} "
              f"(B has {b_files} media files); card A back: batch {j3['batch_id']} "
              f"{'resumed batch ' + str(b1) if resumed else 'NOT the first batch'} {s3['status']} "
              f"{s3['done']}/{s3['total']}; volume serial before/after swaps: "
              f"{serial_a}/{_serial(self.root)} (a subst drive reports no volume serial: volume_identity is None, so only the file listing tells the cards apart)")
        self.run.add(item, "PASS" if stopped_ok and new_batch and all_b and resumed else "FAIL", ev)

    # 3 ------------------------------------------------------------------------------------
    def swap_server_closed(self) -> None:
        item = "Same swap in the web app: close the server during an import, swap, start server"
        api = self.api
        place(self.slot, self.src / "s2-a")
        job = start_import(api, self.root, camera="CAM-01")
        bid = wait_copying(api, job, 20)
        if bid is None:
            self.run.add(item, "FAIL", "copy ended before the server could be killed (raise --bulk)")
            return
        self.server.kill()
        place(self.slot, self.src / "s2-b")
        self.api = self.server.start()
        j = wait_job(self.api, job)
        msg = j.get("error") or ""
        st = batch(self.api, bid)
        refused = j["state"] == "failed" and "not the one this import started with" in json.dumps(j)
        ev = (f"after restart with card B in the slot: job {j['state']}, error={msg!r}, "
              f"batch {bid} status={st['status']}, last_error_code={st.get('last_error_code')}")
        # Card A back, Retry.
        place(self.slot, self.src / "s2-a")
        st2, rj = self.api.call("POST", f"/api/imports/{job}/retry")
        j2 = wait_job(self.api, job) if st2 == 200 else rj
        s2 = batch(self.api, bid)
        again = st2 == 200 and j2.get("state") == "done" and s2["status"] == "complete"
        ev += f"; card A back + Retry({st2}): {j2.get('state')}, {summarise(s2)}"
        self.run.add(item, "PASS" if refused and again else "FAIL", ev)

    # 4 ------------------------------------------------------------------------------------
    def cloned_card(self) -> None:
        item = "Swap with two cards of the same names, sizes and times (cloned card, other serial)"
        api = self.api
        place(self.slot, self.src / "s6-a")
        job = start_import(api, self.root, camera="CAM-01")
        b1 = wait_copying(api, job, 20)
        if b1 is None:
            self.run.add(item, "SKIPPED", "could not stop part-way; and see below")
            return
        api.call("POST", "/api/import/stop")
        wait_job(api, job)
        place(self.slot, self.src / "s6-clone")
        j2 = wait_job(api, start_import(api, self.root))
        s2 = batch(api, j2["batch_id"])
        same = j2["batch_id"] == b1
        self.run.add(item, "SKIPPED",
                     "needs a card with a DIFFERENT volume serial; a subst drive has no serial at "
                     "all (volume_identity=None), so the 'other serial' half is not testable here "
                     "(the serial rule is only simulated in tests/integration/"
                     "test_ingest_bad_cards.py). Observed with NO serial and identical names, "
                     "sizes and times: the byte-different clone "
                     f"{'RESUMED the first batch (' + str(b1) + ')' if same else 'got a new batch'}"
                     f" -> {summarise(s2)}. Without a serial nothing can tell such a clone apart; "
                     "a real clone with another serial must be tried on hardware")

    # 5 ------------------------------------------------------------------------------------
    def unreadable_folder(self) -> None:
        item = "Unreadable folder on a card (read access denied): import ends PARTIAL, folder listed"
        card = self.cards / "card-locked"
        msc.build_card(card, seed=5, bulk=0, variant="a")
        inner = card / "DCIM" / msc.LOCKED_FOLDER
        msc.write(inner / "RCNX0900.JPG", msc.jpeg_bytes(900, msc.BASE_TIME), msc.BASE_TIME)
        before = hash_tree(card)
        with msc.deny_read(inner):
            try:
                os.listdir(inner)
                denied = False
            except PermissionError:
                denied = True
            job = start_import(self.api, str(card), camera="CAM-01")
            j = wait_job(self.api, job)
            st = batch(self.api, j["batch_id"])
            listed = [p["relpath"] for p in st["problems"]]
        folder_listed = any(r.endswith("/") and msc.LOCKED_FOLDER in r for r in listed)
        partial = st["status"] == "partial"
        # Permission restored: Retry brings the folder's file in.
        rs, _ = self.api.call("POST", f"/api/imports/{job}/retry")
        j2 = wait_job(self.api, job) if rs == 200 else {"state": f"retry {rs}"}
        st2 = batch(self.api, j["batch_id"])
        after = hash_tree(card)
        ev = (f"ACL denied (listing raised PermissionError: {denied}); status={st['status']}; "
              f"problems={listed}; after restoring access + Retry: job {j2['state']}, "
              f"{summarise(st2)}; card unchanged by import: {before == after}")
        ok = denied and partial and folder_listed and before == after
        self.run.add(item, "PASS" if ok else "FAIL", ev)
        self.retry_after_unlock = (rs, st2["status"])

    # 6 + 7 + 8 + 9 -------------------------------------------------------------------------
    def hazard_card(self) -> None:
        card = self.cards / "card-hazard"
        outside = self.cards.parent / "outside"
        info = msc.build_card(card, seed=1, bulk=0, variant="a", hazards=True, outside=outside)
        # Lock nothing here: the unreadable-folder case has its own row.
        before, out_before = hash_tree(card), hash_tree(outside)
        job = start_import(self.api, str(card), camera="CAM-01")
        j = wait_job(self.api, job)
        bid = j["batch_id"]
        st = batch(self.api, bid)
        conn = db(self.project)
        rows = conn.execute("SELECT source_relpath, state, error FROM ingest_file WHERE batch_id=? "
                            "ORDER BY source_relpath", (bid,)).fetchall()
        after, out_after = hash_tree(card), hash_tree(outside)

        # 6 link / junction
        link_rows = [r for r in rows if msc.JUNCTION_NAME in r["source_relpath"]]
        leaked = [r for r in rows if "OUTSIDE_SECRET" in r["source_relpath"]]
        ok = bool(link_rows) and not leaked and link_rows[0]["state"] == "skipped_type"
        ok = ok and out_before == out_after and "junction DCIM/LINKOUT" in info["made"]
        self.run.add("Link / junction on a card: not followed, listed, outside folder untouched",
                     "PASS" if ok else "FAIL",
                     f"junction created={'junction DCIM/LINKOUT' in info['made']}; rows="
                     f"{[(r['source_relpath'], r['state'], r['error']) for r in link_rows]}; "
                     f"outside file imported: {bool(leaked)}; outside unchanged: "
                     f"{out_before == out_after}")
        # 7 odd names
        interesting = ("RCNX0300", "odd", "CON", "NUL", "aux", "trailing_dot", "space_end",
                       "RCNX_LONG")
        odd = [(r["source_relpath"][-60:], r["state"], r["error"])
               for r in rows if any(k in r["source_relpath"] for k in interesting)]
        on_card = _count_files(card)
        accounted = len([r for r in rows if not r["source_relpath"].endswith("/")])
        finished = j["state"] == "done" and st["status"] in ("complete", "partial")
        self.run.add("Odd names / reserved names / very long path / zero-byte file: no crash, "
                     "each file gets an explicit state",
                     "PASS" if finished and accounted == on_card and before == after else "FAIL",
                     f"job {j['state']}, batch {st['status']}; files on card={on_card}, rows="
                     f"{accounted}; skipped by the OS when making the card={info['skipped']}; "
                     f"outcomes={odd}; card unchanged: {before == after}")
        # 8 timestamps
        caps = {r["original_relpath"].rsplit("/", 1)[-1]: r for r in conn.execute(
            "SELECT * FROM capture WHERE batch_id=?", (bid,))}
        def q(n: str) -> str:
            r = caps.get(n)
            return "absent" if r is None else (f"{r['timestamp_quality']} raw={r['captured_raw']!r} "
                                               f"utc={r['captured_utc']} note={r['time_note']!r}")
        names = ("RCNX0001.JPG", "RCNX0101.JPG", "RCNX0102.JPG", "RCNX0103.JPG", "RCNX0104.JPG",
                 "RCNX0105.JPG")
        ok = (caps.get("RCNX0001.JPG") is not None
              and caps["RCNX0001.JPG"]["timestamp_quality"] == "exif"
              and all(caps.get(n) is not None and caps[n]["timestamp_quality"] != "exif"
                      for n in ("RCNX0101.JPG", "RCNX0103.JPG", "RCNX0104.JPG")))
        self.run.add("EXIF timestamps: good -> exif; missing / year 0001 / garbage -> fallback with "
                     "a reason; odd years recorded",
                     "PASS" if ok else "FAIL", "; ".join(f"{n}: {q(n)}" for n in names))
        # 9 videos
        vids = [r for r in conn.execute("SELECT * FROM capture WHERE batch_id=? AND "
                                        "original_filename LIKE '%.MP4'", (bid,))]
        frames_state: dict = next((s for s in j["steps"] if s["name"] == "frames"), {})
        nframes = conn.execute("SELECT count(*) FROM frame f JOIN capture c ON c.media_id=f.media_id "
                               "WHERE c.batch_id=? AND c.original_filename LIKE '%.MP4'",
                               (bid,)).fetchone()[0] if _has_table(conn, "frame") else -1
        ok = (len(vids) == 2 and all(v["timestamp_quality"] == "container" for v in vids)
              and frames_state.get("state") == "done" and nframes > 0)
        self.run.add("Videos made by ffmpeg: container creation_time read, frames extracted",
                     "PASS" if ok else ("SKIPPED" if msc.find_tool("ffmpeg") is None else "FAIL"),
                     f"video captures={[(v['original_filename'], v['timestamp_quality'], v['captured_utc']) for v in vids]}; "
                     f"frames step={frames_state}; frame rows={nframes}")
        conn.close()

    # 10 -------------------------------------------------------------------------------------
    def kill_restart_retry(self) -> None:
        item = "Kill the server mid-import, restart, then Retry"
        api = self.api
        place(self.slot, self.src / "s3-a")
        job = start_import(api, self.root, camera="CAM-01")
        bid = wait_copying(api, job, 20)
        if bid is None:
            self.run.add(item, "FAIL", "copy ended before the kill (raise --bulk)")
            return
        self.server.kill()
        self.api = self.server.start()
        j = wait_job(self.api, job)
        st = batch(self.api, bid)
        auto = j["state"] == "done" and st["status"] == "complete"
        ev = f"after kill+restart the job resumed by itself: {j['state']}, {summarise(st)}"
        # Stop then Retry on another card.
        place(self.slot, self.src / "s4-a")
        job2 = start_import(self.api, self.root, camera="CAM-01")
        b2 = wait_copying(self.api, job2, 20)
        retry_ok = False
        if b2 is not None:
            self.api.call("POST", "/api/import/stop")
            wait_job(self.api, job2)
            self.server.kill()
            self.api = self.server.start()
            _, view = self.api.call("GET", f"/api/imports/{job2}")
            rs, _ = self.api.call("POST", f"/api/imports/{job2}/retry")
            j2 = wait_job(self.api, job2) if rs == 200 else {"state": f"retry {rs}"}
            s2 = batch(self.api, b2)
            retry_ok = rs == 200 and j2["state"] == "done" and s2["status"] == "complete"
            ev += (f"; stopped import, kill+restart (job {view.get('state')}, can_retry="
                   f"{view.get('can_retry')}), Retry({rs}) -> {j2['state']}, {summarise(s2)}")
        else:
            ev += "; second import ended before it could be stopped"
        self.run.add(item, "PASS" if auto and retry_ok else "FAIL", ev)

    # 11 -------------------------------------------------------------------------------------
    def card_pulled(self) -> None:
        item = "Card pulled mid-copy (EMULATED: the card folder is moved away, not a real eject)"
        card = self.cards / "card-pull"
        msc.build_card(card, seed=7, bulk=self.bulk, variant="a")
        job = start_import(self.api, str(card), camera="CAM-01")
        bid = wait_copying(self.api, job, 20)
        if bid is None:
            self.run.add(item, "FAIL", "copy ended before the card could be pulled")
            return
        gone = self.cards.parent / "card-pull-gone"
        moved = False
        for _ in range(200):               # a file is open for a moment at a time
            try:
                os.rename(card, gone)
                moved = True
                break
            except OSError:
                time.sleep(0.02)
        if not moved:
            self.run.add(item, "SKIPPED", "the folder could not be moved while the copy ran")
            return
        j = wait_job(self.api, job)
        st = batch(self.api, bid)
        ev = (f"job {j['state']}, error={j.get('error')!r}, last_error_code={st.get('last_error_code')}, "
              f"can_retry={j['can_retry']}, problems={len(st['problems'])}, {summarise(st)}")
        # Put it back and Retry: the same batch must finish.
        os.rename(gone, card)
        rs, _ = self.api.call("POST", f"/api/imports/{job}/retry")
        j2 = wait_job(self.api, job) if rs == 200 else {"state": f"retry {rs}"}
        s2 = batch(self.api, bid)
        ev += f"; card back + Retry({rs}): {j2['state']}, {summarise(s2)}"
        ok = st["status"] != "complete" and s2["status"] == "complete" and s2["done"] == s2["total"]
        self.run.add(item, "PASS" if ok else "FAIL",
                     ev + "; this does NOT prove how a real reader reports an eject")


# --- small helpers --------------------------------------------------------------------------

def _serial(root: str) -> str | None:
    from vanam.ingest.volume import volume_identity
    return volume_identity(Path(root))


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def _count_files(card: Path) -> int:
    n = 0
    for dirpath, dirs, files in os.walk(card):
        dirs[:] = [d for d in dirs if not msc.WIN or not (
            os.lstat(Path(dirpath) / d).st_file_attributes & 0x400)]
        n += len(files)
    return n


def _count_media(card: Path) -> int:
    return sum(1 for p in card.rglob("*") if p.is_file()
               and p.suffix.upper() in (".JPG", ".JPEG", ".MP4", ".AVI", ".MOV") and p.stat().st_size)


def elevated() -> bool:
    return subprocess.run(["net", "session"], capture_output=True).returncode == 0


def disk_full_simulation() -> tuple[str, str]:
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", "disk_full",
           str(ROOT / "tests" / "integration" / "test_ingest_bad_cards.py"),
           str(ROOT / "tests" / "integration" / "test_backup_safety.py")]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    tail = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
    return ("PASS" if r.returncode == 0 else "FAIL"), tail


# --- main -----------------------------------------------------------------------------------

def render(run: Run, notes: list[str]) -> str:
    out = ["| Checklist item | Result | Evidence |", "|---|---|---|"]
    for r in run.rows:
        out.append(f"| {r.item} | {r.result} | {r.evidence.replace('|', '/')} |")
    return "\n".join(out + ["", *notes])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bulk", type=int, default=600, help="plain photos per card (so stops land)")
    ap.add_argument("--markdown", type=Path, default=None)
    args = ap.parse_args(argv)
    run = Run()
    notes: list[str] = []
    if not msc.ensure_tools_on_path():
        notes.append("ffmpeg/ffprobe NOT found: video rows are skipped or limited.")
    base = Path(tempfile.mkdtemp(prefix="vanam-synthcard-"))
    letter = msc.free_drive_letter()
    checks = Checks(base, args.bulk, run)
    try:
        if letter is None:
            raise SystemExit("no free drive letter for subst")
        checks.setup(letter)
        # the subst mapping is made after setup so that setup never depends on it
        for step in (checks.detect, checks.swap_same_letter, checks.swap_server_closed,
                     checks.cloned_card, checks.unreadable_folder, checks.hazard_card,
                     checks.kill_restart_retry):
            try:
                step()
            except Exception:
                run.add(step.__name__, "FAIL", "exception: " + traceback.format_exc()[-600:]
                        .replace("\n", " "))
        # the emulated pull removes its own (second) mapping; keep it last
        try:
            checks.card_pulled()
        except Exception:
            run.add("card_pulled", "FAIL", "exception: " + traceback.format_exc()[-600:]
                    .replace("\n", " "))
        res, tail = disk_full_simulation()
        if elevated():
            run.add("Disk full on a real small volume", "SKIPPED",
                    "shell IS elevated but a VHDX was not created by this script (no real-disk "
                    "write attempted); simulated disk-full tests: " + res + " " + tail)
        else:
            run.add("Disk full on a real small volume", "SKIPPED",
                    "shell is not elevated (net session denied): no VHDX/diskpart. Covered only "
                    f"by simulation (ENOSPC injected): {res} - {tail}")
        run.add("Removable-drive detection (GetDriveType on a real removable device)", "SKIPPED",
                "no removable device; subst/folders are never removable")
        run.add("Real card read errors / eject mid-copy / USB or SD controller behaviour",
                "SKIPPED", "hardware only; the 'card pulled' row above is an emulation")
    finally:
        checks.server.kill()
        if checks.mapped:
            subprocess.run(["subst", f"{letter}:", "/d"], capture_output=True)
        msc.remove_tree(base)
        print(f"cleanup: temp folder removed={not base.exists()}, drive {letter}: "
              f"free={not os.path.exists(f'{letter}:' + chr(92)) if letter else 'n/a'}")
    table = render(run, notes)
    print("\n" + table)
    if args.markdown:
        args.markdown.write_text(table + "\n", encoding="utf-8")
    return 0 if all(r.result != "FAIL" for r in run.rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
