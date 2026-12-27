"""A Vanam project root on disk (one per division): config, database and file folders."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from vanam.config import CONFIG_FILE, Config, load_config, render_default_config
from vanam.db.repo import connect, migrate
from vanam.species import ensure_seeded

DB_FILE = "vanam.sqlite"
FOLDERS = ("originals", "frames", "exports", "calibration", "logs", "backups", "quarantine")


class ProjectError(Exception):
    pass


@dataclass
class Project:
    root: Path
    config: Config
    conn: sqlite3.Connection

    @property
    def originals(self) -> Path:
        return self.root / "originals"

    @property
    def quarantine(self) -> Path:
        return self.root / "quarantine"

    def close(self) -> None:
        self.conn.close()


def init_project(root: str | Path, name: str, *, mock: bool = False) -> Path:
    root = Path(root)
    if (root / CONFIG_FILE).exists() or (root / DB_FILE).exists():
        raise ProjectError(f"{root} is already a Vanam project; nothing was changed")
    root.mkdir(parents=True, exist_ok=True)
    for folder in FOLDERS:
        (root / folder).mkdir(exist_ok=True)
    (root / CONFIG_FILE).write_text(render_default_config(name, mock=mock), encoding="utf-8")
    conn = connect(root / DB_FILE)
    try:
        migrate(conn)
    finally:
        conn.close()
    return root.resolve()


def find_project_root(start: str | Path) -> Path:
    here = Path(start).resolve()
    for candidate in (here, *here.parents):
        if (candidate / CONFIG_FILE).is_file() and (candidate / DB_FILE).is_file():
            return candidate
    raise ProjectError(f"no Vanam project found at or above {here}; run 'vanam init' first")


def open_project(root: str | Path) -> Project:
    root = find_project_root(root)
    config = load_config(root)
    conn = connect(root / DB_FILE)
    migrate(conn)
    ensure_seeded(conn)
    for folder in FOLDERS:
        (root / folder).mkdir(exist_ok=True)
    return Project(root=root, config=config, conn=conn)
