"""Time-weighted faucet/sink accumulation into per-resource time buckets.

A *flow* is a signed rate (faucets positive, sinks negative) applied to one
resource over an interval ``[start, end)``. Given a bucket size, each flow is
distributed across the buckets it overlaps, weighted by the overlap duration:
a flow that fully covers a bucket contributes ``rate * bucket_size``, a flow
covering half a bucket contributes ``rate * bucket_size / 2``, and flows that
miss a bucket contribute nothing.

The module is pure (no DB, no framework): ``accumulate`` takes plain dicts or
``FlowSpec`` objects and returns a deterministic ``Accumulation``. Out-of-order
input is fine — buckets are always emitted in chronological order and resources
in sorted key order, so a fixed input set always yields a byte-identical
result regardless of input ordering.

Resources whose flows exactly cancel (zero net volume) still appear in the
output with zero-filled buckets, and a resource present in ``resources`` but
with no flows appears with explicit zero totals (the "zero-volume" case).

Timestamps accept epoch seconds (int/float) or ISO-8601 strings; both are
normalized to epoch seconds. ``bucket_size`` is in seconds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

# Round outputs to this many decimals so float noise never leaks into tests
# or UI formatting. All arithmetic here is exact enough for this precision.
ROUND_DIGITS = 9


@dataclass(frozen=True)
class FlowSpec:
    """One signed flow: ``rate`` per second on ``resource`` over ``[start, end)``."""

    resource: str
    rate: float
    start: float
    end: float


@dataclass(frozen=True)
class Bucket:
    """Accumulated volume for one resource in one fixed time window."""

    start: float
    end: float
    inflow: float
    outflow: float
    net: float


@dataclass(frozen=True)
class ResourceTotals:
    """Per-resource summary across every bucket."""

    resource: str
    inflow: float
    outflow: float
    net: float


@dataclass
class Accumulation:
    """Full result: per-resource bucket series plus per-resource totals."""

    bucket_size: float
    buckets: dict[str, list[Bucket]] = field(default_factory=dict)
    totals: dict[str, ResourceTotals] = field(default_factory=dict)

    def span(self) -> tuple[float, float] | None:
        """(first bucket start, last bucket end) across all resources, or None."""
        starts: list[float] = []
        ends: list[float] = []
        for series in self.buckets.values():
            if series:
                starts.append(series[0].start)
                ends.append(series[-1].end)
        if not starts:
            return None
        return (min(starts), max(ends))


def _to_epoch(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{label} must be epoch seconds or an ISO-8601 string")
    if isinstance(value, (int, float)):
        return float(value)
    text = value.strip()
    if not text:
        raise ValueError(f"{label} is required")
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{label} '{value}' is not a valid timestamp") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _coerce(spec: FlowSpec | dict) -> FlowSpec:
    if isinstance(spec, FlowSpec):
        return spec
    if not isinstance(spec, dict):
        raise ValueError("flow must be a FlowSpec or dict")
    resource = spec.get("resource")
    if not isinstance(resource, str) or not resource.strip():
        raise ValueError("flow.resource is required")
    rate = spec.get("rate")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)):
        raise ValueError("flow.rate must be a number")
    start = _to_epoch(spec.get("start"), "flow.start")
    end = _to_epoch(spec.get("end"), "flow.end")
    if end <= start:
        raise ValueError("flow.end must be after flow.start")
    return FlowSpec(resource=resource.strip(), rate=float(rate), start=start, end=end)


def accumulate(flows, bucket_size: float, resources=None) -> Accumulation:
    """Accumulate signed flows into fixed time buckets, weighted by overlap.

    ``flows`` is any iterable of ``FlowSpec`` or dicts with
    ``resource/rate/start/end``. ``bucket_size`` is the window length in
    seconds (must be > 0). ``resources`` optionally lists resource keys that
    should appear even with no flows (zero-volume resources).

    Buckets align to multiples of ``bucket_size`` from epoch zero, so bucket
    boundaries are stable across calls. Output ordering is deterministic:
    resources sorted by key, buckets sorted by start time.
    """
    if isinstance(bucket_size, bool) or not isinstance(bucket_size, (int, float)) or bucket_size <= 0:
        raise ValueError("bucket_size must be a positive number of seconds")
    bucket_size = float(bucket_size)

    specs = [_coerce(f) for f in flows]
    known = {s.resource for s in specs}
    if resources:
        known |= {str(r).strip() for r in resources if str(r).strip()}

    # Bucket grid: [i*b, (i+1)*b). Clip the grid to the flow span.
    grid_lo = min((s.start for s in specs), default=0.0)
    grid_hi = max((s.end for s in specs), default=0.0)
    first = int(grid_lo // bucket_size)
    last = int((grid_hi - 1e-9) // bucket_size)
    edges = [first * bucket_size + i * bucket_size for i in range(last - first + 2)] if last >= first else []

    # Pre-fill every resource with zero buckets across the whole grid so all
    # resources share identical bucket boundaries and ordering.
    buckets: dict[str, list[Bucket]] = {
        name: [Bucket(start=b0, end=b1, inflow=0.0, outflow=0.0, net=0.0)
               for b0, b1 in zip(edges, edges[1:])]
        for name in sorted(known)
    }
    for spec in specs:
        for i, (b0, b1) in enumerate(zip(edges, edges[1:])):
            overlap = min(spec.end, b1) - max(spec.start, b0)
            if overlap <= 0:
                continue
            volume = spec.rate * overlap
            bucket = buckets[spec.resource][i]
            buckets[spec.resource][i] = Bucket(
                start=b0, end=b1,
                inflow=round(bucket.inflow + (volume if volume > 0 else 0.0), ROUND_DIGITS),
                outflow=round(bucket.outflow + (-volume if volume < 0 else 0.0), ROUND_DIGITS),
                net=round(bucket.net + volume, ROUND_DIGITS),
            )

    totals: dict[str, ResourceTotals] = {}
    for name, series in buckets.items():
        inflow = round(sum(b.inflow for b in series), ROUND_DIGITS)
        outflow = round(sum(b.outflow for b in series), ROUND_DIGITS)
        totals[name] = ResourceTotals(resource=name, inflow=inflow, outflow=outflow, net=round(inflow - outflow, ROUND_DIGITS))

    return Accumulation(bucket_size=bucket_size, buckets=buckets, totals=totals)


def conservation_check(accumulation: Accumulation, epsilon: float = 1e-6) -> bool:
    """True when every resource's bucket nets sum to its totals net."""
    for name, series in accumulation.buckets.items():
        if abs(sum(b.net for b in series) - accumulation.totals[name].net) > epsilon:
            return False
    return True