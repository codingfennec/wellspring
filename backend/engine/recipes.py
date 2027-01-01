"""Recipe graph expansion: effective demand, supply, and per-edge throughput.

Crafting recipes turn inputs into outputs. Given a demand for finished goods,
``expand`` walks the recipe graph backwards, converting each demanded resource
into the inputs its producing recipes consume, recursively, until only raw
resources remain. The result is:

- ``effective_demand`` — the raw resource quantities the graph ultimately
  needs (leaf resources with no producing recipe).
- ``edges`` — per-edge throughput: for every recipe run implied by the demand,
  how many units of each input flow into that recipe's output. The flow view
  renders one edge per (from, to, recipe) triple.
- ``cycles`` — resource paths that revisit a resource, meaning the expansion
  would recurse forever; those branches are flagged and stopped.
- ``truncated`` — branches stopped only because the recursion depth cap was
  hit (distinct from a true cycle).

The module is pure: plain dicts in, deterministic dataclasses out. Ordering is
stable (edges sorted by (from, to, recipe), demand keys sorted) so a fixed
input always yields a byte-identical result. All quantities must be positive;
a resource demanded at rate 0 contributes nothing and is skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

# Same rounding convention as the flow engine so numbers never drift.
ROUND_DIGITS = 9
DEFAULT_MAX_DEPTH = 8


@dataclass(frozen=True)
class Recipe:
    """One crafting conversion: ``inputs`` consumed, ``outputs`` produced."""

    name: str
    inputs: dict[str, float]
    outputs: dict[str, float]


@dataclass(frozen=True)
class Edge:
    """Throughput on one graph edge: ``from`` resource flows into ``to`` via
    ``recipe``. ``throughput`` is in demand units per tick."""

    source: str
    target: str
    recipe: str
    throughput: float


@dataclass
class Expansion:
    """Full expansion result for one demand vector."""

    effective_demand: dict[str, float] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    cycles: list[list[str]] = field(default_factory=list)
    truncated: list[dict] = field(default_factory=list)


def _coerce_recipe(recipe: object, index: int) -> Recipe:
    if isinstance(recipe, Recipe):
        if not recipe.name.strip():
            raise ValueError(f"recipe #{index}.name is required")
        _coerce_quantities(recipe.inputs, f"recipe '{recipe.name}'.inputs")
        _coerce_quantities(recipe.outputs, f"recipe '{recipe.name}'.outputs")
        if not recipe.outputs:
            raise ValueError(f"recipe '{recipe.name}' must produce at least one resource")
        return Recipe(name=recipe.name.strip(), inputs=dict(recipe.inputs), outputs=dict(recipe.outputs))
    if not isinstance(recipe, dict):
        raise ValueError(f"recipe #{index} must be an object with name/inputs/outputs")
    name = recipe.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"recipe #{index}.name is required")
    name = name.strip()
    inputs = _coerce_quantities(recipe.get("inputs"), f"recipe '{name}'.inputs")
    outputs = _coerce_quantities(recipe.get("outputs"), f"recipe '{name}'.outputs")
    if not outputs:
        raise ValueError(f"recipe '{name}' must produce at least one resource")
    return Recipe(name=name, inputs=inputs, outputs=outputs)


def _coerce_quantities(value: object, label: str) -> dict[str, float]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object of resource -> quantity")
    out: dict[str, float] = {}
    for key, qty in value.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"{label} has an empty resource key")
        if isinstance(qty, bool) or not isinstance(qty, (int, float)):
            raise ValueError(f"{label}['{key}'] must be a number")
        if qty <= 0:
            raise ValueError(f"{label}['{key}'] must be positive")
        out[key.strip()] = float(qty)
    return out


def _coerce_demand(demand: object) -> dict[str, float]:
    if not isinstance(demand, dict):
        raise ValueError("demand must be an object of resource -> rate")
    out: dict[str, float] = {}
    for key, rate in demand.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("demand has an empty resource key")
        if isinstance(rate, bool) or not isinstance(rate, (int, float)):
            raise ValueError(f"demand['{key}'] must be a number")
        if rate < 0:
            raise ValueError(f"demand['{key}'] must be zero or positive")
        if rate > 0:
            out[key.strip()] = float(rate)
    return out


def expand(
    recipes: Iterable[Recipe | dict],
    demand: dict[str, float],
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> Expansion:
    """Expand ``demand`` backwards through ``recipes`` into raw resources.

    Each demanded resource is converted by every recipe that produces it
    (scaled by ``rate / output_qty``), which pushes its inputs back into
    demand one level deeper. Branches stop when a resource has no producing
    recipe (a leaf, added to ``effective_demand``), when the branch revisits a
    resource already on its path (a cycle, recorded and stopped), or when the
    depth cap is reached (recorded in ``truncated`` and stopped).

    Raises ``ValueError`` on malformed names, non-positive quantities,
    duplicate recipe names, or a non-positive ``max_depth``.
    """
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth <= 0:
        raise ValueError("max_depth must be a positive integer")

    recipe_list: list[Recipe] = []
    seen_names: set[str] = set()
    for i, raw in enumerate(recipes):
        recipe = _coerce_recipe(raw, i)
        if recipe.name in seen_names:
            raise ValueError(f"duplicate recipe name '{recipe.name}'")
        seen_names.add(recipe.name)
        recipe_list.append(recipe)

    demand = _coerce_demand(demand)

    # producers[resource] = [(recipe, output_qty), ...] — a resource may be
    # produced by several recipes (splitting branches), all explored.
    producers: dict[str, list[tuple[Recipe, float]]] = {}
    for recipe in recipe_list:
        for resource, qty in recipe.outputs.items():
            producers.setdefault(resource, []).append((recipe, qty))

    result = Expansion()
    edge_totals: dict[tuple[str, str, str], float] = {}

    # Worklist entries: (resource, rate, depth, path). Depth 0 is the original
    # demand; expanding one recipe level increments depth.
    worklist: list[tuple[str, float, int, tuple[str, ...]]] = [
        (resource, rate, 0, ()) for resource, rate in demand.items()
    ]

    while worklist:
        resource, rate, depth, path = worklist.pop()
        if resource in path:
            # Cycle: this resource already appears on the current branch, so
            # recursing further would loop forever. Flag and stop the branch.
            result.cycles.append([*path, resource])
            continue
        branch = producers.get(resource)
        if not branch:
            # Leaf: no recipe produces it, so it must be sourced raw.
            result.effective_demand[resource] = round(
                result.effective_demand.get(resource, 0.0) + rate, ROUND_DIGITS
            )
            continue
        if depth >= max_depth:
            result.truncated.append({"resource": resource, "depth": depth})
            continue
        new_path = (*path, resource)
        for recipe, out_qty in branch:
            scale = rate / out_qty
            for source, qty in recipe.inputs.items():
                key = (source, resource, recipe.name)
                edge_totals[key] = round(edge_totals.get(key, 0.0) + qty * scale, ROUND_DIGITS)
                worklist.append((source, qty * scale, depth + 1, new_path))

    result.edges = sorted(
        (Edge(source=s, target=t, recipe=r, throughput=v) for (s, t, r), v in edge_totals.items()),
        key=lambda e: (e.source, e.target, e.recipe),
    )
    result.effective_demand = dict(sorted(result.effective_demand.items()))
    return result