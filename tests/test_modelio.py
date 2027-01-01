"""Model export/import unit tests: round-trips, validation, collisions.

The committed fixtures (``tests/fixtures/emberfall_model.{json,yaml}``) are
the export of the seeded Emberfall Reach world. Every test asserts the
round-trip is byte-equivalent at the model level: parse → validate → export
again yields a dict equal to the fixture, and the rendered text matches the
fixture file exactly.
"""

from pathlib import Path

import pytest

from backend.db import db, init_db
from backend.modelio import (
    ModelError,
    export_model,
    import_model,
    parse_model,
    render_json,
    render_yaml,
    validate_model,
)
from backend.seed import seed_demo_world

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE_MODEL = (FIXTURES / "emberfall_model.json").read_text(encoding="utf-8")
FIXTURE_YAML = (FIXTURES / "emberfall_model.yaml").read_text(encoding="utf-8")
FIXTURE_DOC = parse_model(FIXTURE_MODEL, "json")


@pytest.fixture()
def seeded(tmp_path):
    """A fresh DB with both demo worlds seeded."""
    path = tmp_path / "ws.db"
    init_db(path)
    with db(path) as con:
        seed_demo_world(con)
    return path


# --- round-trips ----------------------------------------------------------------


def test_fixture_json_round_trips_byte_equivalent(seeded):
    with db(seeded) as con:
        exported = export_model(con, "emberfall")
    assert exported == FIXTURE_DOC
    assert render_json(exported) == FIXTURE_MODEL  # byte-equivalent text


def test_fixture_yaml_round_trips_byte_equivalent(seeded):
    with db(seeded) as con:
        exported = export_model(con, "emberfall")
    doc = parse_model(FIXTURE_YAML, "yaml")
    assert doc == FIXTURE_DOC
    assert render_yaml(doc) == FIXTURE_YAML


def test_json_and_yaml_renderings_agree(seeded):
    with db(seeded) as con:
        exported = export_model(con, "emberfall")
    assert parse_model(render_yaml(exported), "yaml") == parse_model(render_json(exported), "json")


def test_import_fixture_into_fresh_shard_then_export_matches(seeded, tmp_path):
    fresh = tmp_path / "fresh.db"
    init_db(fresh)
    with db(fresh) as con:
        summary = import_model(con, FIXTURE_DOC)
        assert summary["counts"] == {"resources": 8, "faucets": 4, "sinks": 3, "recipes": 4}
        assert summary["shard"]["key"] == "emberfall"
        reexported = export_model(con, "emberfall")
    assert reexported == FIXTURE_DOC
    assert render_json(reexported) == FIXTURE_MODEL


def test_import_target_key_override(seeded, tmp_path):
    fresh = tmp_path / "override.db"
    init_db(fresh)
    with db(fresh) as con:
        summary = import_model(con, FIXTURE_DOC, target_key="emberfall_copy")
        assert summary["shard"]["key"] == "emberfall_copy"
    with db(fresh) as con:
        rows = con.execute("SELECT COUNT(*) FROM resources WHERE shard_id = (SELECT id FROM shards WHERE key = 'emberfall_copy')").fetchone()[0]
    assert rows == 8


def test_import_collision_is_rejected(seeded):
    with db(seeded) as con:
        with pytest.raises(ModelError) as exc_info:
            import_model(con, FIXTURE_DOC)
        assert exc_info.value.status == 409


def test_export_unknown_shard_is_404(seeded):
    with db(seeded) as con:
        with pytest.raises(ModelError) as exc_info:
            export_model(con, "nowhere")
        assert exc_info.value.status == 404


# --- malformed documents ---------------------------------------------------------


def test_malformed_json_is_a_clear_error():
    with pytest.raises(ModelError) as exc_info:
        parse_model('{"format": "wellspring.model', "json")
    assert exc_info.value.status == 422
    assert "invalid JSON" in str(exc_info.value)


def test_malformed_yaml_is_a_clear_error():
    with pytest.raises(ModelError) as exc_info:
        parse_model("shard: [unclosed\n\tbroken: : :", "yaml")
    assert exc_info.value.status == 422
    assert "invalid YAML" in str(exc_info.value)


def test_empty_document_is_rejected():
    with pytest.raises(ModelError) as exc_info:
        parse_model("", "yaml")
    assert "empty" in str(exc_info.value)


def test_wrong_format_and_version_rejected():
    doc = dict(FIXTURE_DOC, format="wrong", version=0)
    with pytest.raises(ModelError) as exc_info:
        validate_model(doc)
    assert any("format must be" in e for e in exc_info.value.errors)
    assert any("version must be" in e for e in exc_info.value.errors)


def test_bad_rate_values_rejected():
    for bad in (0, -3, "fast", True):
        doc = {
            "format": "wellspring.model",
            "version": 1,
            "shard": {"key": "s", "name": "S", "description": ""},
            "resources": [{"key": "ore", "name": "Ore", "category": "raw", "unit": "kg"}],
            "faucets": [{"key": "mine", "name": "Mine", "resource": "ore", "rate": bad}],
            "sinks": [],
            "recipes": [{"key": "smelt", "name": "Smelt",
                        "inputs": [{"resource": "ore", "quantity": 2}],
                        "outputs": [{"resource": "ore", "quantity": 1}]}],
        }
        with pytest.raises(ModelError) as exc_info:
            validate_model(doc)
        assert any("rate" in e for e in exc_info.value.errors)


def test_unknown_resource_reference_rejected():
    doc = {
        "format": "wellspring.model",
        "version": 1,
        "shard": {"key": "s", "name": "S", "description": ""},
        "resources": [{"key": "ore", "name": "Ore", "category": "raw", "unit": "kg"}],
        "faucets": [{"key": "mine", "name": "Mine", "resource": "ghost", "rate": 1}],
        "sinks": [],
        "recipes": [],
    }
    with pytest.raises(ModelError) as exc_info:
        validate_model(doc)
    assert any("does not exist in resources" in e for e in exc_info.value.errors)


def test_duplicate_keys_rejected():
    doc = {
        "format": "wellspring.model",
        "version": 1,
        "shard": {"key": "s", "name": "S", "description": ""},
        "resources": [
            {"key": "ore", "name": "Ore", "category": "raw", "unit": "kg"},
            {"key": "ore", "name": "Ore II", "category": "raw", "unit": "kg"},
        ],
        "faucets": [],
        "sinks": [],
        "recipes": [],
    }
    with pytest.raises(ModelError) as exc_info:
        validate_model(doc)
    assert any("duplicated" in e for e in exc_info.value.errors)


def test_bad_category_and_empty_recipe_side_rejected():
    doc = {
        "format": "wellspring.model",
        "version": 1,
        "shard": {"key": "s", "name": "S", "description": ""},
        "resources": [{"key": "ore", "name": "Ore", "category": "mystic", "unit": "kg"}],
        "faucets": [],
        "sinks": [],
        "recipes": [{"key": "smelt", "name": "Smelt", "inputs": [], "outputs": []}],
    }
    with pytest.raises(ModelError) as exc_info:
        validate_model(doc)
    messages = " ".join(exc_info.value.errors)
    assert "category must be one of" in messages
    assert "inputs must be a non-empty list" in messages


def test_model_must_be_an_object():
    with pytest.raises(ModelError):
        validate_model(["not", "a", "model"])