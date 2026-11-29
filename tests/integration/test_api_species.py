"""Species search for the picker: project-local species first (plan Task 13)."""
from __future__ import annotations

AXIS_SPECIESNET = "5c7ce479-x;mammalia;cetartiodactyla;cervidae;axis;axis;chital"


def login(client, name="rani"):
    client.post("/api/login", json={"name": name, "password": f"{name}-password-1"})


def test_species_requires_login(webenv):
    _, client = webenv
    assert client.get("/api/species?q=deer").status_code == 401


def test_species_search_local_first(webenv):
    project, client = webenv
    login(client)
    plain = client.get("/api/species?q=a&limit=5").json()
    assert plain and all(set(r) == {"key", "common", "scientific", "raw"} for r in plain)
    assert plain[0]["key"] != "axis axis"
    # A suggestion in this project (SpeciesNet format) makes its species sort first.
    eid = project.conn.execute("SELECT id FROM event WHERE priority_class='normal'").fetchone()[0]
    run = project.conn.execute(
        "SELECT model_run_id FROM event_suggestion WHERE event_id=?", (eid,)).fetchone()[0]
    with project.conn:
        project.conn.execute(
            "INSERT INTO event_suggestion(event_id, model_run_id, label, label_set_id, "
            "fused_score, rank, fusion_rule) VALUES (?, ?, ?, 'x', 0.3, 2, 'fuse_v1')",
            (eid, run, AXIS_SPECIESNET))
    local = client.get("/api/species?q=a&limit=5").json()
    assert local[0]["key"] == "axis axis" and local[0]["common"] == "chital"


def test_species_limit_bounds(webenv):
    _, client = webenv
    login(client)
    assert len(client.get("/api/species?q=a&limit=3").json()) == 3
    assert client.get("/api/species?q=a&limit=0").status_code == 422
    assert client.get("/api/species?q=a&limit=500").status_code == 422
