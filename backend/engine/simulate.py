"""Simulation runner: execute the engine over a shard model in a time range.

A simulation combines two flow sources inside ``[start, end)``:

- **model flows** — every faucet contributes ``+rate`` and every sink
  ``-rate`` per second across the whole range (time-weighted accumulation,
  identical to :mod:`backend.engine.flows`).
- **ingested events** — each event with a parseable timestamp inside the
  range contributes its signed ``delta`` to the bucket containing that
  timestamp. Events without a timestamp (seed rows are tick-driven) and
  events outside the range are counted as skipped, never silently dropped.

The runner is pure: plain lists in, a :class:`SimulationResult` out (an
:class:`~backend.engine.flows.Accumulation` plus the balance metric set and
the conservation check). Buckets align to multiples of ``bucket_size`` from
epoch zero, resources are sorted by key, and output ordering is
deterministic for a fixed input.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .flows import ROUND_DIGITS, Accumulation, Bucket, ResourceTotals, _to_epoch, conservation_check
from .metrics import BalanceMetrics, balance_metrics


@dataclass
class SimulationResult:
    """Full simulation output: accumulation, metrics, and event accounting."""

    accumulation: Accumulation
    metrics: BalanceMetrics
    conservation: bool  # per-resource bucket nets sum to totals
    events_applied: int
    events_skipped: int
    notes: list[str] = field(default_factory=list)


def _check_range(start: object, end: object, bucket_size: object) -> tuple[float, float, float]:
    if isinstance(start, bool) or not isinstance(start, (int, float)):
        raise ValueError("start must be epoch seconds (number)")
    if isinstance(end, bool) or not isinstance(end, (int, float)):
        raise ValueError("end must be epoch seconds (number)")
    if isinstance(bucket_size, bool) or not isinstance(bucket_size, (int, float)) or bucket_size <= 0:
        raise ValueError("bucket_size must be a positive number of seconds")
    start, end, bucket_size = float(start), float(end), float(bucket_size)
    if end <= start:
        raise ValueError("end must be after start")
    return start, end, bucket_size


def _flow_resource(spec: object, label: str) -> str:
    if not isinstance(spec, dict):
        raise ValueError(f"{label} must be an object with resource and rate")
    resource = spec.get("resource")
    if not isinstance(resource, str) or not resource.strip():
        raise ValueError(f"{label}.resource is required")
    rate = spec.get("rate")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)):
        raise ValueError(f"{label}.rate must be a number")
    return resource.strip(), float(rate)  # type: ignore[return-value]


def run_simulation(
    resources,
    faucets,
    sinks,
    events,
    start: float,
    end: float,
    bucket_size: float,
) -> SimulationResult:
    """Run the engine over a shard model in ``[start, end)``.

    ``resources`` lists resource keys that appear even with no flows
    (zero-volume case). ``faucets``/``sinks`` are dicts with
    ``resource``/``rate``. ``events`` are dicts with ``resource``, ``delta``,
    and ``timestamp`` (ISO-8601 or epoch seconds); events without a usable
    timestamp or outside the range are skipped and counted.
    """
    start, end, bucket_size = _check_range(start, end, bucket_size)

    known = {str(r).strip() for r in (resources or []) if isinstance(r, str) and r.strip()}

    # Model flows span the whole range; sinks are negative rates.
    flow_specs: list[tuple[str, float, float, float]] = []
    for item in faucets or []:
        resource, rate = _flow_resource(item, "faucet")
        known.add(resource)
        flow_specs.append((resource, rate, start, end))
    for item in sinks or []:
        resource, rate = _flow_resource(item, "sink")
        known.add(resource)
        flow_specs.append((resource, -rate, start, end))

    # Events: bucket by timestamp; count applied vs skipped.
    applied: dict[str, list[tuple[int, float]]] = {}
    events_applied = 0
    events_skipped = 0
    for item in events or []:
        if not isinstance(item, dict):
            events_skipped += 1
            continue
        resource = item.get("resource")
        delta = item.get("delta")
        timestamp = item.get("timestamp")
        if (
            not isinstance(resource, str)
            or not resource.strip()
            or isinstance(delta, bool)
            or not isinstance(delta, (int, float))
            or isinstance(timestamp, bool)
            or not isinstance(timestamp, (int, float, str))
        ):
            events_skipped += 1
            continue
        if isinstance(timestamp, str) and not timestamp.strip():
            events_skipped += 1  # seed rows are tick-driven, not timestamped
            continue
        try:
            ts = _to_epoch(timestamp, "event.timestamp")
        except ValueError:
            events_skipped += 1
            continue
        if ts < start or ts >= end:
            events_skipped += 1
            continue
        idx = int(ts // bucket_size)
        applied.setdefault(resource.strip(), []).append((idx, float(delta)))
        known.add(resource.strip())
        events_applied += 1

    # Bucket grid aligned to bucket_size boundaries, covering [start, end).
    first = int(start // bucket_size)
    last = int(-(-end // bucket_size))  # ceil
    edges = [first * bucket_size + i * bucket_size for i in range(last - first + 1)]

    buckets: dict[str, list[Bucket]] = {
        name: [Bucket(start=b0, end=b1, inflow=0.0, outflow=0.0, net=0.0)
               for b0, b1 in zip(edges, edges[1:])]
        for name in sorted(known)
    }

    for resource, rate, f_start, f_end in flow_specs:
        for i, (b0, b1) in enumerate(zip(edges, edges[1:])):
            overlap = min(f_end, b1) - max(f_start, b0)
            if overlap <= 0:
                continue
            volume = rate * overlap
            bucket = buckets[resource][i]
            buckets[resource][i] = Bucket(
                start=b0, end=b1,
                inflow=round(bucket.inflow + (volume if volume > 0 else 0.0), ROUND_DIGITS),
                outflow=round(bucket.outflow + (-volume if volume < 0 else 0.0), ROUND_DIGITS),
                net=round(bucket.net + volume, ROUND_DIGITS),
            )

    for resource, hits in applied.items():
        for idx, delta in hits:
            bucket = buckets[resource][idx - first]
            buckets[resource][idx - first] = Bucket(
                start=bucket.start, end=bucket.end,
                inflow=round(bucket.inflow + (delta if delta > 0 else 0.0), ROUND_DIGITS),
                outflow=round(bucket.outflow + (-delta if delta < 0 else 0.0), ROUND_DIGITS),
                net=round(bucket.net + delta, ROUND_DIGITS),
            )

    totals: dict[str, ResourceTotals] = {}
    for name, series in buckets.items():
        inflow = round(sum(b.inflow for b in series), ROUND_DIGITS)
        outflow = round(sum(b.outflow for b in series), ROUND_DIGITS)
        totals[name] = ResourceTotals(resource=name, inflow=inflow, outflow=outflow,
                                      net=round(inflow - outflow, ROUND_DIGITS))

    accumulation = Accumulation(bucket_size=bucket_size, buckets=buckets, totals=totals)
    metrics = balance_metrics(accumulation)
    return SimulationResult(
        accumulation=accumulation,
        metrics=metrics,
        conservation=conservation_check(accumulation),
        events_applied=events_applied,
        events_skipped=events_skipped,
    )