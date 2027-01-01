"""API integration tests for GET /api/shards/compare."""

import pytest
from fastapi.testclient import TestClient

from backend.db import db
from backend.seed import seed_demo_world


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WELLSPRING_DB_DIR", str(tmp_path / "data"))
    import importlib

    import backend.paths as paths_mod

    importlib.reload(paths_mod)
    importlib.reload(__import__("backend.db", fromlist=["db"]))
    app_mod = importlib.reload(__import__("backend.main", fromlist=["create_app"]))
    with TestClient(app_mod.create_app()) as c:
        with db() as con:
            seed_demo_world(con)
        yield c


def test_compare_seeded_ecologies_known_values(client):
    res = client.get("/api/shards/compare", params={"a": "emberfall", "b": "tidewall"})
    assert res.status_code == 200
    body = res.json()

    assert body["left"]["key"] == "emberfall"
    assert body["right"]["key"] == "tidewall"

    # Emberfall: faucets 42/tick × 10 + recipe outputs; sinks 11.5/tick × 10.
    # Tidewall: faucets 19/tick × 10 = 190 + 15 salt (5× dry_salt) + 4 pearl
    # (4× pearl_dive) = 209; sinks 7/tick × 10 + 14 recipe inputs = 88.
    m = body["metrics"]
    assert m["faucet_total"]["left"] == pytest.approx(430.0)
    assert m["faucet_total"]["right"] == pytest.approx(209.0)
    assert m["faucet_total"]["delta"] == pytest.approx(-221.0)
    assert m["sink_total"]["right"] == pytest.approx(88.0)
    assert m["net_total"]["delta"] == pytest.approx(
        m["net_total"]["right"] - m["net_total"]["left"]
    )
    assert m["inflation_index"]["delta"] is not None

    # Mismatched resource sets: the ecologies are disjoint in the seed.
    rows = {r["key"]: r for r in body["resources"]}
    assert rows["iron_ore"]["only_in"] == "left"
    assert rows["fish"]["only_in"] == "right"
    assert body["mismatch"]["shared"] == 0
    assert set(body["mismatch"]["only_left"]) == {
        "iron_ore", "copper_ore", "coal", "wheat",
        "iron_ingot", "copper_ingot", "steel_ingot", "bread",
    }
    assert set(body["mismatch"]["only_right"]) == {"fish", "kelp", "salt", "pearl"}

    # Tidewall: salt is created (seep + dry_salt) and never consumed → dead.
    assert rows["salt"]["right"]["status"] == "dead"
    assert "salt" in body["dead"]["right"]
    assert "salt" in body["dead"]["gained"]
    assert "copper_ingot" in body["dead"]["lost"]


def test_compare_rejects_missing_and_identical_keys(client):
    assert client.get("/api/shards/compare").status_code == 422
    assert client.get("/api/shards/compare", params={"a": "emberfall"}).status_code == 422
    assert client.get("/api/shards/compare", params={"b": "emberfall"}).status_code == 422
    same = client.get("/api/shards/compare", params={"a": "emberfall", "b": "emberfall"})
    assert same.status_code == 422
    assert "distinct" in same.json()["detail"]


def test_compare_unknown_shard_404(client):
    res = client.get("/api/shards/compare", params={"a": "emberfall", "b": "nowhere"})
    assert res.status_code == 404
    assert "nowhere" in res.json()["detail"]
    res = client.get("/api/shards/compare", params={"a": "nowhere", "b": "emberfall"})
    assert res.status_code == 404


def test_compare_handles_no_data_shard(client):
    # A shard with its events wiped still compares: model-only flows remain,
    # and the comparison renders without error (explicit, never a crash).
    with db() as con:
        con.execute("DELETE FROM events WHERE shard_id = (SELECT id FROM shards WHERE key = 'tidewall')")
    body = client.get("/api/shards/compare", params={"a": "emberfall", "b": "tidewall"})
    assert body.status_code == 200
    out = body.json()
    assert out["metrics"]["faucet_total"]["left"] == pytest.approx(430.0)
    # Tidewall without events keeps model faucets as flows? No — dashboard
    # accumulates events only; faucet_total falls to 0 → no-data ratios.
    assert out["metrics"]["faucet_total"]["right"] == pytest.approx(0.0)
    assert out["metrics"]["inflation_index"]["right"] is None
    assert out["metrics"]["inflation_index"]["delta"] is None
    assert out["resources"]  # union rows still present


def test_compare_direction_is_signed(client):
    a2b = client.get("/api/shards/compare", params={"a": "emberfall", "b": "tidewall"}).json()
    b2a = client.get("/api/shards/compare", params={"a": "tidewall", "b": "emberfall"}).json()
    assert b2a["metrics"]["faucet_total"]["delta"] == pytest.approx(
        -a2b["metrics"]["faucet_total"]["delta"]
    )
    left_row = next(r for r in a2b["resources"] if r["key"] == "iron_ore")
    right_row = next(r for r in b2a["resources"] if r["key"] == "iron_ore")
    assert left_row["only_in"] == "left"
    assert right_row["only_in"] == "right"