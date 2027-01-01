"""Model export/import: the shard model as a portable JSON or YAML document.

The model document is the shard's full definition — resources, faucets,
sinks, and recipes (with inputs/outputs bound by resource key) — plus the
shard header. It carries no events, no snapshots, and no ids: ids are
database-local, keys are the stable identity.

- ``export_model`` reads one shard into a plain dict.
- ``render_json`` / ``render_yaml`` serialize deterministically.
- ``parse_model`` decodes text of either format and validates it strictly:
  every problem becomes a clear message (unknown shard is a 404, malformed
  documents are 422, key collisions are 409).
- ``import_model`` inserts a validated model into a **fresh** shard inside
  one transaction, so a failed import never leaves half-written rows.

Round-trip guarantee: ``parse_model(render_json(export_model(...)))`` and the
YAML equivalent both return a dict equal to the exported model (tests assert
this against committed fixtures).
"""

from __future__ import annotations

import json
import math

import yaml

MODEL_FORMAT = "wellspring.model"
MODEL_VERSION = 1

CATEGORIES = ("raw", "refined", "fuel", "food", "other")
FORMATS = ("json", "yaml")


class ModelError(Exception):
    """Document-level failure; ``status`` maps to the HTTP code."""

    def __init__(self, message: str, status: int = 422, errors: list[str] | None = None):
        super().__init__(message)
        self.status = status
        self.errors = errors or [message]


# --- export -------------------------------------------------------------------


def export_model(con, shard_key: str) -> dict:
    """Read one shard's full model as a plain dict; unknown shard → 404."""
    shard = con.execute(
        "SELECT id, key, name, description FROM shards WHERE key = ?", (shard_key,)
    ).fetchone()
    if shard is None:
        raise ModelError(f"unknown shard '{shard_key}'", status=404)

    resources = [
        {"key": r["key"], "name": r["name"], "category": r["category"], "unit": r["unit"]}
        for r in con.execute(
            "SELECT key, name, category, unit FROM resources WHERE shard_id = ? ORDER BY key",
            (shard["id"],),
        )
    ]
    def _flows(table: str) -> list[dict]:
        return [
            {"key": f["key"], "name": f["name"], "resource": f["resource"], "rate": f["rate"]}
            for f in con.execute(
                f"SELECT {table}.key, {table}.name, {table}.rate, resources.key AS resource "
                f"FROM {table} JOIN resources ON resources.id = {table}.resource_id "
                f"WHERE {table}.shard_id = ? ORDER BY {table}.key",
                (shard["id"],),
            )
        ]

    recipes: list[dict] = []
    for recipe in con.execute(
        "SELECT key, name FROM recipes WHERE shard_id = ? ORDER BY key", (shard["id"],)
    ):
        entry = {"key": recipe["key"], "name": recipe["name"], "inputs": [], "outputs": []}
        for row in con.execute(
            "SELECT resources.key AS resource, recipe_inputs.quantity FROM recipe_inputs "
            "JOIN resources ON resources.id = recipe_inputs.resource_id "
            "WHERE recipe_inputs.recipe_id = (SELECT id FROM recipes WHERE shard_id = ? AND key = ?) "
            "ORDER BY resources.key",
            (shard["id"], recipe["key"]),
        ):
            entry["inputs"].append({"resource": row["resource"], "quantity": row["quantity"]})
        for row in con.execute(
            "SELECT resources.key AS resource, recipe_outputs.quantity FROM recipe_outputs "
            "JOIN resources ON resources.id = recipe_outputs.resource_id "
            "WHERE recipe_outputs.recipe_id = (SELECT id FROM recipes WHERE shard_id = ? AND key = ?) "
            "ORDER BY resources.key",
            (shard["id"], recipe["key"]),
        ):
            entry["outputs"].append({"resource": row["resource"], "quantity": row["quantity"]})
        recipes.append(entry)

    return {
        "format": MODEL_FORMAT,
        "version": MODEL_VERSION,
        "shard": {"key": shard["key"], "name": shard["name"], "description": shard["description"]},
        "resources": resources,
        "faucets": _flows("faucets"),
        "sinks": _flows("sinks"),
        "recipes": recipes,
    }


# --- serialize ------------------------------------------------------------------


def render_json(model: dict) -> str:
    return json.dumps(model, indent=2, ensure_ascii=True) + "\n"


def render_yaml(model: dict) -> str:
    return yaml.safe_dump(model, sort_keys=False, default_flow_style=False, allow_unicode=True)


def render(model: dict, fmt: str) -> str:
    return render_json(model) if fmt == "json" else render_yaml(model)


# --- parse + validate -----------------------------------------------------------


def parse_model(text: str, fmt: str = "json") -> dict:
    """Decode ``text`` (json or yaml) and validate it; raises ModelError."""
    if fmt == "json":
        try:
            doc = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ModelError(f"invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})") from exc
    elif fmt == "yaml":
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            first = str(exc).strip().splitlines()[0] if str(exc).strip() else "cannot parse"
            raise ModelError(f"invalid YAML: {first}") from exc
    else:
        raise ModelError(f"unknown format '{fmt}' (expected json or yaml)")
    if doc is None:
        raise ModelError("document is empty — expected a model object")
    validate_model(doc)
    return doc


def _text(value: object, field: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field} is required and must be a non-empty string")
        return None
    return value.strip()


def _number(value: object, field: str, errors: list[str]) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{field} must be a number")
        return None
    number = float(value)
    if not math.isfinite(number):
        errors.append(f"{field} must be finite")
        return None
    if number <= 0:
        errors.append(f"{field} must be greater than zero")
        return None
    return number


def validate_model(doc: object) -> list[str]:
    """Raise ModelError listing every problem, or return the validated doc."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        raise ModelError("model must be an object with keys format, version, shard, resources, faucets, sinks, recipes")

    fmt = doc.get("format")
    if fmt != MODEL_FORMAT:
        errors.append(f"format must be '{MODEL_FORMAT}' (got {fmt!r})")
    version = doc.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        errors.append(f"version must be a positive integer (got {version!r})")

    shard = doc.get("shard")
    if not isinstance(shard, dict):
        errors.append("shard must be an object with key, name, description?")
    else:
        _text(shard.get("key"), "shard.key", errors)
        _text(shard.get("name"), "shard.name", errors)
        description = shard.get("description", "")
        if not isinstance(description, str):
            errors.append("shard.description must be a string")

    resources = doc.get("resources")
    if not isinstance(resources, list):
        errors.append("resources must be a list")
        resources = []
    resource_keys: set[str] = set()
    for index, resource in enumerate(resources):
        field = f"resources[{index}]"
        if not isinstance(resource, dict):
            errors.append(f"{field} must be an object")
            continue
        key = _text(resource.get("key"), f"{field}.key", errors)
        _text(resource.get("name"), f"{field}.name", errors)
        category = resource.get("category", "other")
        if category not in CATEGORIES:
            errors.append(f"{field}.category must be one of {', '.join(CATEGORIES)}")
        unit = resource.get("unit", "unit")
        if not isinstance(unit, str) or not unit.strip():
            errors.append(f"{field}.unit must be a non-empty string")
        if key is not None:
            if key in resource_keys:
                errors.append(f"{field}.key '{key}' is duplicated")
            resource_keys.add(key)

    def _check_flows(table: str) -> None:
        entries = doc.get(table)
        if not isinstance(entries, list):
            errors.append(f"{table} must be a list")
            return
        seen: set[str] = set()
        for index, entry in enumerate(entries):
            field = f"{table}[{index}]"
            if not isinstance(entry, dict):
                errors.append(f"{field} must be an object")
                continue
            key = _text(entry.get("key"), f"{field}.key", errors)
            _text(entry.get("name"), f"{field}.name", errors)
            resource = _text(entry.get("resource"), f"{field}.resource", errors)
            if resource is not None and resource not in resource_keys:
                errors.append(f"{field}.resource '{resource}' does not exist in resources")
            _number(entry.get("rate"), f"{field}.rate", errors)
            if key is not None:
                if key in seen:
                    errors.append(f"{field}.key '{key}' is duplicated")
                seen.add(key)

    _check_flows("faucets")
    _check_flows("sinks")

    recipes = doc.get("recipes")
    if not isinstance(recipes, list):
        errors.append("recipes must be a list")
        recipes = []
    seen_recipes: set[str] = set()
    for index, recipe in enumerate(recipes):
        field = f"recipes[{index}]"
        if not isinstance(recipe, dict):
            errors.append(f"{field} must be an object")
            continue
        key = _text(recipe.get("key"), f"{field}.key", errors)
        _text(recipe.get("name"), f"{field}.name", errors)
        for side in ("inputs", "outputs"):
            items = recipe.get(side)
            if not isinstance(items, list) or not items:
                errors.append(f"{field}.{side} must be a non-empty list of {{resource, quantity}}")
                continue
            used: set[str] = set()
            for item_index, item in enumerate(items):
                item_field = f"{field}.{side}[{item_index}]"
                if not isinstance(item, dict):
                    errors.append(f"{item_field} must be an object with resource and quantity")
                    continue
                resource = _text(item.get("resource"), f"{item_field}.resource", errors)
                if resource is not None and resource not in resource_keys:
                    errors.append(f"{item_field}.resource '{resource}' does not exist in resources")
                _number(item.get("quantity"), f"{item_field}.quantity", errors)
                if resource is not None:
                    if resource in used:
                        errors.append(f"{item_field}.resource '{resource}' is duplicated within {side}")
                    used.add(resource)
        if key is not None:
            if key in seen_recipes:
                errors.append(f"{field}.key '{key}' is duplicated")
            seen_recipes.add(key)

    if errors:
        raise ModelError(errors[0] + (f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""), errors=errors)
    return doc


# --- import ---------------------------------------------------------------------


def import_model(con, model: dict, target_key: str | None = None) -> dict:
    """Insert a validated model into a fresh shard; returns a summary.

    The target key defaults to the model's own shard key; an existing key is
    a 409 (import always lands in a fresh shard). All rows insert inside one
    transaction, so a mid-insert failure leaves nothing behind.
    """
    validate_model(model)
    key = (target_key or model["shard"]["key"]).strip()
    if con.execute("SELECT 1 FROM shards WHERE key = ?", (key,)).fetchone():
        raise ModelError(f"shard '{key}' already exists — import lands in a fresh shard", status=409)

    shard = model["shard"]
    con.execute("BEGIN")
    try:
        shard_id = con.execute(
            "INSERT INTO shards (key, name, description) VALUES (?, ?, ?)",
            (key, shard["name"], shard.get("description", "")),
        ).lastrowid

        resource_ids: dict[str, int] = {}
        for resource in model["resources"]:
            resource_ids[resource["key"]] = con.execute(
                "INSERT INTO resources (shard_id, key, name, category, unit) VALUES (?, ?, ?, ?, ?)",
                (shard_id, resource["key"], resource["name"], resource.get("category", "other"),
                 resource.get("unit", "unit")),
            ).lastrowid

        for table, entries in (("faucets", model["faucets"]), ("sinks", model["sinks"])):
            for entry in entries:
                con.execute(
                    f"INSERT INTO {table} (shard_id, resource_id, key, name, rate) VALUES (?, ?, ?, ?, ?)",
                    (shard_id, resource_ids[entry["resource"]], entry["key"], entry["name"], entry["rate"]),
                )

        for recipe in model["recipes"]:
            recipe_id = con.execute(
                "INSERT INTO recipes (shard_id, key, name) VALUES (?, ?, ?)",
                (shard_id, recipe["key"], recipe["name"]),
            ).lastrowid
            for side, table in (("inputs", "recipe_inputs"), ("outputs", "recipe_outputs")):
                for item in recipe[side]:
                    con.execute(
                        f"INSERT INTO {table} (recipe_id, resource_id, quantity) VALUES (?, ?, ?)",
                        (recipe_id, resource_ids[item["resource"]], item["quantity"]),
                    )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    return {
        "shard": {"key": key, "name": shard["name"]},
        "counts": {
            "resources": len(model["resources"]),
            "faucets": len(model["faucets"]),
            "sinks": len(model["sinks"]),
            "recipes": len(model["recipes"]),
        },
        "source_format": model.get("format", MODEL_FORMAT),
    }