"""Counterfactual simulation: perturb the model, re-run, and diff the baseline.

A counterfactual answers "what if this faucet ran slower, or this recipe
yielded less?" without touching the stored world. The model is copied and
scaled, never mutated:

- **faucet multiplier** — scale a faucet's ``rate`` by the multiplier (the
  faucet's key identifies it; the perturbation applies to that faucet's rate
  for the whole simulation range).
- **sink multiplier** — same, for a sink's drain rate.
- **recipe yield multiplier** — scale every event *attributed* to a recipe
  (``event.actor == recipe key``): its consumed inputs and produced outputs
  shrink or grow together, exactly as running the recipe fewer/more times
  would.

All multipliers must be positive finite numbers (``0.8`` = −20%). Unknown
keys are ignored — the model may have changed since the perturbation was
written.

``diff_results`` compares two stored result payloads (baseline vs
counterfactual) and produces signed deltas (``counterfactual − baseline``)
per metric and per resource, plus dead-resource gained/lost sets. Null
metrics (no-data ratios) diff to null, never to a made-up number. The module
is pure and deterministic: same inputs, byte-identical output.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .flows import ROUND_DIGITS

#: World-level metrics that appear in every stored result payload.
METRIC_KEYS = ("faucet_total", "sink_total", "net_total", "inflation_index", "sink_to_faucet_ratio")
#: Per-resource fields that get a signed delta.
RESOURCE_DELTA_KEYS = ("inflow", "outflow", "net", "velocity")


@dataclass(frozen=True)
class Perturbations:
    """Scaled model knobs: faucet key / sink key / recipe key → multiplier."""

    faucets: dict[str, float] = field(default_factory=dict)
    sinks: dict[str, float] = field(default_factory=dict)
    recipes: dict[str, float] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not (self.faucets or self.sinks or self.recipes)

    def as_dict(self) -> dict:
        out: dict = {}
        if self.faucets:
            out["faucets"] = dict(self.faucets)
        if self.sinks:
            out["sinks"] = dict(self.sinks)
        if self.recipes:
            out["recipes"] = dict(self.recipes)
        return out


def _parse_section(payload: object, label: str) -> dict[str, float]:
    if not isinstance(payload, dict):
        raise ValueError(f"perturbations.{label} must be an object of key -> multiplier")
    out: dict[str, float] = {}
    for key, multiplier in payload.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"perturbations.{label} has an empty key")
        if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
            raise ValueError(f"perturbations.{label}['{key}'] must be a number")
        value = float(multiplier)
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"perturbations.{label}['{key}'] must be a positive finite number")
        out[key.strip()] = value
    return out


def parse_perturbations(payload: object) -> Perturbations:
    """Validate a raw ``perturbations`` payload into a :class:`Perturbations`.

    Accepts ``{"faucets": {...}, "sinks": {...}, "recipes": {...}}`` with any
    subset present. Raises ``ValueError`` on malformed shapes, empty keys, or
    non-positive / non-finite multipliers.
    """
    if not isinstance(payload, dict):
        raise ValueError("perturbations must be an object with faucets/sinks/recipes maps")
    return Perturbations(
        faucets=_parse_section(payload.get("faucets", {}), "faucets"),
        sinks=_parse_section(payload.get("sinks", {}), "sinks"),
        recipes=_parse_section(payload.get("recipes", {}), "recipes"),
    )


def apply_perturbations(
    faucets: list[dict],
    sinks: list[dict],
    events: list[dict],
    perturbations: Perturbations,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Return scaled copies of the model; the inputs are never mutated.

    Faucets/sinks match by their ``key``; events match by ``actor`` (the
    recipe key). Unmatched entries pass through unchanged.
    """
    scaled_faucets = [
        dict(f, rate=round(float(f["rate"]) * perturbations.faucets[f["key"]], ROUND_DIGITS))
        if f.get("key") in perturbations.faucets else dict(f)
        for f in faucets
    ]
    scaled_sinks = [
        dict(s, rate=round(float(s["rate"]) * perturbations.sinks[s["key"]], ROUND_DIGITS))
        if s.get("key") in perturbations.sinks else dict(s)
        for s in sinks
    ]
    scaled_events = [
        dict(e, delta=round(float(e["delta"]) * perturbations.recipes[e["actor"]], ROUND_DIGITS))
        if e.get("actor") in perturbations.recipes else dict(e)
        for e in events
    ]
    return scaled_faucets, scaled_sinks, scaled_events


def _metric_delta(baseline: dict, counterfactual: dict, key: str) -> dict:
    """One world metric's triple; null when either side is no-data."""
    b, c = baseline.get(key), counterfactual.get(key)
    delta = None
    if isinstance(b, (int, float)) and isinstance(c, (int, float)):
        delta = round(float(c) - float(b), ROUND_DIGITS)
    return {"baseline": b, "counterfactual": c, "delta": delta}


def _resource_delta(baseline_row: dict | None, counterfactual_row: dict | None) -> dict | None:
    """Signed per-resource deltas; None when either side lacks the resource."""
    if baseline_row is None or counterfactual_row is None:
        return None
    out: dict = {}
    for key in RESOURCE_DELTA_KEYS:
        b, c = baseline_row.get(key), counterfactual_row.get(key)
        out[key] = round(float(c) - float(b), ROUND_DIGITS)
    return out


def diff_results(baseline: dict, counterfactual: dict) -> dict:
    """Signed diff (``counterfactual − baseline``) of two result payloads.

    ``baseline``/``counterfactual`` are the JSON payloads stored on snapshots
    (metric totals, per-resource rows, dead set). The result carries metric
    triples, one row per resource (union of both sides, sorted by key), the
    dead-resource gained/lost sets, and the counterfactual's conservation
    verdict. Missing resources diff to null; missing ratios stay null.
    """
    baseline_rows = {row["resource"]: row for row in baseline.get("resources", [])}
    counterfactual_rows = {row["resource"]: row for row in counterfactual.get("resources", [])}

    resources = []
    for name in sorted(set(baseline_rows) | set(counterfactual_rows)):
        b_row, c_row = baseline_rows.get(name), counterfactual_rows.get(name)
        resources.append({
            "resource": name,
            "baseline": b_row,
            "counterfactual": c_row,
            "delta": _resource_delta(b_row, c_row),
            "status_changed": bool(
                b_row and c_row and b_row.get("status") != c_row.get("status")
            ),
        })

    baseline_dead = set(baseline.get("dead", []))
    counterfactual_dead = set(counterfactual.get("dead", []))

    return {
        "metrics": {key: _metric_delta(baseline, counterfactual, key) for key in METRIC_KEYS},
        "resources": resources,
        "dead": {
            "baseline": sorted(baseline_dead),
            "counterfactual": sorted(counterfactual_dead),
            "gained": sorted(counterfactual_dead - baseline_dead),
            "lost": sorted(baseline_dead - counterfactual_dead),
        },
        "conservation": bool(counterfactual.get("conservation", False)),
    }