"""Species search for the review picker; species already suggested in this project first."""

from __future__ import annotations

import sqlite3
from dataclasses import asdict

from fastapi import APIRouter, Depends, Query, Request

from vanam.species import canonical_key, search_species
from vanam.web.api.deps import require_user, web_of

router = APIRouter()


@router.get("/species")
def species(request: Request, q: str = "", limit: int = Query(20, ge=1, le=100),
            user: sqlite3.Row = Depends(require_user)) -> list[dict]:  # noqa: B008
    web = web_of(request)
    local = {canonical_key(r[0]) for r in web.conn.execute(
        "SELECT DISTINCT label FROM event_suggestion")}
    return [asdict(v) for v in search_species(web.conn, q, limit=limit,
                                              local_first=sorted(local))]
