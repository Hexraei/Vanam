"""Print the web app's OpenAPI schema as deterministic JSON on stdout.

The served app has no schema route on purpose, so this builds the app on a throwaway project.
Used by `npm --prefix web run gen:api`.
"""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path


def build_schema() -> dict:
    from vanam.project import init_project, open_project
    from vanam.web.app import create_app

    with tempfile.TemporaryDirectory(prefix="vanam-openapi-") as tmp:
        root = init_project(Path(tmp) / "project", name="OpenAPI Export", mock=True)
        project = open_project(root)
        # Any values do: they are required to build the app and do not appear in the schema.
        project.config = replace(project.config, session_idle_minutes=30, session_max_hours=12)
        app = create_app(project, port=8090, with_import_worker=False)
        try:
            return app.openapi()
        finally:
            app.state.web.conn.close()
            project.close()


def main() -> int:
    text = json.dumps(build_schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
