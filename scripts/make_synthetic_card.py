# ruff: noqa: E501  (long evidence strings)
"""Build SYNTHETIC SD-card folders (no real card needed) for the real-card checklist dry run.

Usage: python scripts/make_synthetic_card.py OUT_DIR [--seed N] [--bulk N]

*** TEST-ONLY SYNTHETIC DATA. Nothing here is a field result; a folder is not an SD card. It never
*** formats, partitions or writes outside OUT_DIR (the Windows helpers below only touch the
*** drive letter and ACLs the caller names).

Makes four folders in OUT_DIR, all deterministic for a seed:
  card-a      realistic camera-trap card: DCIM/100RECNX..102RECNX, photos with real EXIF times (some
              missing, a wrong year, year 0001), bursts, ffmpeg videos with creation_time, thumbnail
              and system files, an empty folder ``DCIM/103RECNX``, and ``--bulk N`` plain photos so that a stop can land part-way.
  card-hazard the nasty names and links ONLY: zero-byte file, lone-surrogate name, reserved and
              trailing-dot names, a very long path, a directory junction pointing outside, and the
              empty folder ``DCIM/103RECNX`` to lock with ``deny_read``.
  card-b      "another card in the same slot": the SAME file names, different content and times.
  card-clone  the same names, sizes and times as card-a with different content (a cloned card).
Also ``outside``: the folder the junction points to (a photo that must NOT be imported).
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import io
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from fixtures.make_fixtures import jpeg_bytes  # noqa: E402
from PIL import Image  # noqa: E402

WIN = sys.platform == "win32"
BASE_TIME = datetime(2026, 3, 1, 18, 0, 0)
FOLDERS = ("100RECNX", "101RECNX", "102RECNX")
LOCKED_FOLDER = "103RECNX"      # created empty: tests lock it with deny_read()
JUNCTION_NAME = "LINKOUT"       # DCIM/LINKOUT -> OUTSIDE_DIR, a Windows junction


def find_tool(name: str) -> str | None:
    """ffmpeg / ffprobe: on PATH, else the WinGet links folder (a fresh PATH may not be loaded)."""
    found = shutil.which(name)
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        for cand in (Path(local) / "Microsoft" / "WinGet" / "Links" / f"{name}.exe",
                     *sorted((Path(local) / "Microsoft" / "WinGet" / "Packages").glob(
                         f"Gyan.FFmpeg*/*/bin/{name}.exe"))):
            if cand.is_file():
                return str(cand)
    return None


def ensure_tools_on_path() -> bool:
    """Put ffmpeg's folder on PATH for this process and its children; True if both are found."""
    ok = True
    for name in ("ffmpeg", "ffprobe"):
        tool = find_tool(name)
        if tool is None:
            ok = False
            continue
        folder = str(Path(tool).parent)
        if folder not in os.environ.get("PATH", "").split(os.pathsep):
            os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")
    return ok


def make_video(path: Path, creation_time: str, seed: int) -> bool:
    """A 1 s synthetic clip with a container creation_time. False if ffmpeg is missing."""
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        return False
    rate = 8 + seed % 5
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i",
           f"testsrc2=size=160x120:rate={rate}:duration=1,hue=h={seed % 360}", "-c:v", "mpeg4", "-q:v", "8",
           "-metadata", f"creation_time={creation_time}", "-fflags", "+bitexact",
           str(path)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    return True


def _ext(p: Path) -> str:
    """Extended-length form, so odd names (reserved, trailing dot, very long) can be created."""
    s = str(p.resolve())
    return s if s.startswith("\\\\?\\") or not WIN else "\\\\?\\" + s


def write(path: Path, data: bytes, when: datetime | None = None, *, extended: bool = False) -> bool:
    """Write a file and set its modified time; False when the OS refuses the name."""
    target = _ext(path) if extended else str(path)
    try:
        if extended:
            os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(data)
        if when is not None:
            ts = when.timestamp()
            os.utime(target, (ts, ts))
        return True
    except (OSError, ValueError):
        return False


def _photo(seed: int, when: datetime | None, odd: str | None = None) -> bytes:
    return jpeg_bytes(seed, when=when, odd_exif=odd)


def build_card(root: Path, *, seed: int = 0, bulk: int = 0, variant: str = "a", hazards: bool = False,
               outside: Path | None = None, videos: bool = True) -> dict[str, list[str]]:
    """Fill ``root`` with a card. ``variant``: 'a' (the card), 'b' (same names, other content and
    times). Returns {"made": [...], "skipped": [...]} (names the OS refused go to ``skipped``).
    """
    root.mkdir(parents=True, exist_ok=True)
    dcim = root / "DCIM"
    sd = seed * 100_000 + (777 if variant == "b" else 0)       # other content for card B
    shift = timedelta(days=30) if variant == "b" else timedelta(0)
    made: list[str] = []
    skipped: list[str] = []

    def rec(ok: bool, name: str) -> None:
        (made if ok else skipped).append(name)

    for folder in FOLDERS:
        (dcim / folder).mkdir(parents=True, exist_ok=True)
    (dcim / LOCKED_FOLDER).mkdir(exist_ok=True)

    # Normal photos with real EXIF DateTimeOriginal; 3-shot bursts one second apart.
    n = 0
    for event in range(6):
        t0 = BASE_TIME + shift + timedelta(minutes=17 * event)
        for shot in range(3):
            n += 1
            rec(write(dcim / "100RECNX" / f"RCNX{n:04d}.JPG",
                      _photo(sd + n, t0 + timedelta(seconds=shot)), t0 + timedelta(seconds=shot)),
                f"100RECNX/RCNX{n:04d}.JPG")
    # EXIF problems. Files get a card file time so a fallback has something to use.
    fs_time = BASE_TIME + shift + timedelta(hours=9)
    odd = {
        "RCNX0101.JPG": ("missing", None, None),                # no EXIF at all -> fs_fallback
        "RCNX0102.JPG": ("wrong_year", None, "2001:05:05 10:00:00"),
        "RCNX0103.JPG": ("year_0001", None, "0001:01:01 00:00:00"),
        "RCNX0104.JPG": ("garbage", None, "not a date"),
        "RCNX0105.JPG": ("future", None, "2099:12:31 23:59:59"),
    }
    for i, (name, (_kind, when, text)) in enumerate(odd.items()):
        data = _photo(sd + 200 + i, when, text)
        if name == "RCNX0101.JPG":
            buf = io.BytesIO()
            Image.new("RGB", (64, 48), (sd % 251, (sd // 251) % 251, 120)).save(buf, "JPEG")
            data = buf.getvalue()
        rec(write(dcim / "101RECNX" / name, data, fs_time + timedelta(minutes=i)),
            f"101RECNX/{name}")
    # Videos with a container creation_time (ffmpeg).
    if videos and find_tool("ffmpeg") is not None:
        for i in range(2):
            vt = (BASE_TIME + shift + timedelta(hours=10 + i)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
            vp = dcim / "101RECNX" / f"RCNX{200 + i:04d}.MP4"
            make_video(vp, vt, sd + i)
            ts = (BASE_TIME + shift + timedelta(hours=10 + i)).timestamp()
            os.utime(vp, (ts, ts))
            made.append(f"101RECNX/{vp.name}")
    # Camera thumbnails and system files (not photos: skipped by type, never an error).
    write(dcim / "101RECNX" / "RCNX0200.THM", _photo(sd + 300, None), fs_time)
    write(root / "Thumbs.db", b"\xd0\xcf\x11\xe0" + bytes(64), fs_time)
    write(dcim / "100RECNX" / "Thumbs.db", b"\xd0\xcf\x11\xe0" + bytes(64), fs_time)
    (root / "MISC").mkdir(exist_ok=True)
    write(root / "MISC" / "SETUP.DAT", bytes(range(32)), fs_time)
    write(root / "MISC" / "README.TXT", b"camera trap settings\r\n", fs_time)
    if hazards:
        # Zero-byte photo.
        rec(write(dcim / "102RECNX" / "RCNX0300.JPG", b"", fs_time), "102RECNX/RCNX0300.JPG (0 bytes)")
        # Odd names, reserved names and very long paths, where the OS lets us create them.
        lone = "RCNX_odd\udc80.JPG"          # a lone surrogate, as a damaged card can carry
        rec(write(dcim / "102RECNX" / lone, _photo(sd + 400, BASE_TIME + shift), fs_time),
            "102RECNX/<lone surrogate>.JPG")
        for name in ("CON.JPG", "NUL.JPG", "aux.jpg", "trailing_dot.JPG.", "space_end.JPG "):
            rec(write(dcim / "102RECNX" / name, _photo(sd + 410 + len(name), BASE_TIME + shift),
                      fs_time, extended=WIN), f"102RECNX/{name!r}")
        deep = dcim / "102RECNX"
        for i in range(12):
            deep = deep / (f"very_long_folder_name_{i:02d}_" + "x" * 12)
        rec(write(deep / "RCNX_LONG.JPG", _photo(sd + 420, BASE_TIME + shift), fs_time, extended=WIN),
            f"very long path ({len(str(deep))} chars)")
    # Bulk plain photos (so a stop can land part-way); same names on card B.
    bulk_dir = dcim / "102RECNX"
    for i in range(bulk):
        when = BASE_TIME + shift + timedelta(days=1, seconds=40 * i)
        write(bulk_dir / f"RCNX{1000 + i:04d}.JPG", _photo(sd + 1000 + i, when), when)
    if hazards:
        # A junction (Windows) or symlink out of the card.
        if outside is not None and variant == "a":
            outside.mkdir(parents=True, exist_ok=True)
            write(outside / "OUTSIDE_SECRET.JPG", _photo(999_999, BASE_TIME), BASE_TIME)
            link = dcim / JUNCTION_NAME
            if WIN:
                res = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)],
                                     capture_output=True, text=True)
                rec(res.returncode == 0, "junction DCIM/LINKOUT")
            else:
                try:
                    os.symlink(outside, link, target_is_directory=True)
                    made.append("symlink DCIM/LINKOUT")
                except OSError:
                    skipped.append("symlink DCIM/LINKOUT")
    return {"made": made, "skipped": skipped}


def build_clone(card_a: Path, dest: Path) -> int:
    """card-a's names, sizes and file times, with one byte changed in every JPEG. Returns count.

    Junctions are not copied and the unreadable folder stays empty."""
    count = 0
    for p in sorted(card_a.rglob("*")):
        if not p.is_file() or "\\?\\" in str(p):
            continue
        try:
            if any(part == JUNCTION_NAME for part in p.relative_to(card_a).parts):
                continue
            data = bytearray(p.read_bytes())
        except OSError:
            continue
        rel = p.relative_to(card_a)
        if data and p.suffix.upper() == ".JPG" and len(data) > 200:
            data[len(data) // 2] ^= 0x01          # same size, other content
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            target.write_bytes(bytes(data))
            st = p.stat()
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
            count += 1
        except OSError:
            continue
    (dest / "DCIM" / LOCKED_FOLDER).mkdir(parents=True, exist_ok=True)
    return count


def build_all(out: Path, *, seed: int = 0, bulk: int = 0) -> dict[str, object]:
    out.mkdir(parents=True, exist_ok=True)
    outside = out / "outside"
    a = build_card(out / "card-a", seed=seed, bulk=bulk, variant="a")
    b = build_card(out / "card-b", seed=seed, bulk=bulk, variant="b")
    cloned = build_clone(out / "card-a", out / "card-clone")
    hz = build_card(out / "card-hazard", seed=seed + 1, bulk=0, variant="a", hazards=True,
                    outside=outside)
    return {"card-a": a, "card-b": b, "card-clone": cloned, "card-hazard": hz,
            "outside": str(outside)}


# --- Windows helpers: used by run_card_checks.py, never run unless called -------------------

@contextlib.contextmanager
def deny_read(folder: Path) -> Iterator[None]:
    """Deny the CURRENT user read/list access to ``folder`` (icacls), and always restore it."""
    user = os.environ.get("USERDOMAIN", "") + "\\" + getpass.getuser()
    who = user if not user.startswith("\\") else getpass.getuser()
    if not WIN:
        os.chmod(folder, 0)
        try:
            yield
        finally:
            os.chmod(folder, stat.S_IRWXU)
        return
    subprocess.run(["icacls", str(folder), "/deny", f"{who}:(OI)(CI)(RX)"], check=True,
                   capture_output=True)
    try:
        yield
    finally:
        subprocess.run(["icacls", str(folder), "/remove:d", who], capture_output=True)


def free_drive_letter() -> str | None:
    """A drive letter nobody uses (Z backwards); None off Windows."""
    if not WIN:
        return None
    for letter in "ZYXWVUTSRQPONMLKJIHGF":
        if not os.path.exists(f"{letter}:\\"):
            return letter
    return None


@contextlib.contextmanager
def subst_drive(letter: str, target: Path) -> Iterator[str]:
    """Map ``letter:`` to ``target`` with ``subst``; removes only that mapping on exit."""
    if os.path.exists(f"{letter}:\\"):
        raise RuntimeError(f"{letter}: is already in use")
    subprocess.run(["subst", f"{letter}:", str(target)], check=True, capture_output=True)
    try:
        yield f"{letter}:\\"
    finally:
        subprocess.run(["subst", f"{letter}:", "/d"], capture_output=True)


def _writable(func, path, _exc) -> None:  # type: ignore[no-untyped-def]
    with contextlib.suppress(OSError):
        os.chmod(path, stat.S_IWRITE)
        func(path)


def remove_tree(path: Path) -> None:
    """Delete a card folder: junctions removed as links (never followed), odd names via \\\\?\\."""
    if not os.path.lexists(path):
        return
    for p in path.rglob(JUNCTION_NAME) if path.exists() else []:
        with contextlib.suppress(OSError):
            os.rmdir(p)                      # a junction: removes the link only
    target = _ext(path) if WIN else str(path)
    shutil.rmtree(target, onerror=_writable)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--bulk", type=int, default=0)
    args = ap.parse_args(argv)
    ensure_tools_on_path()
    info = build_all(args.out.resolve(), seed=args.seed, bulk=args.bulk)
    for name in ("card-a", "card-b", "card-hazard"):
        d = info[name]
        print(f"{name}: {len(d['made'])} made; skipped by the OS: {d['skipped'] or 'none'}")  # type: ignore[index]
    print(f"card-clone: {info['card-clone']} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
