"""Balance metrics derived from accumulated flows.

Given an :class:`~backend.engine.flows.Accumulation` (per-resource bucket
series plus totals), this module computes the world-balance instrument set:

- ``inflation_index`` — net stock created divided by total creation:
  ``(inflow - outflow) / inflow``. ``0`` means perfectly balanced, positive
  means stock inflates (sinks destroy less than faucets create), negative
  means deflation. ``None`` when nothing is created (no baseline).
- ``sink_to_faucet_ratio`` — ``outflow / inflow``. ``1.0`` is balanced,
  ``< 1`` inflationary, ``> 1`` deflationary. ``None`` without creation.
- Per-resource ``velocity`` — net volume per second over the observed span
  (``net / duration``); ``0.0`` when there is no time span.
- ``dead`` — resources that are created (positive inflow) but never destroyed
  (zero outflow): they accumulate without bound because nothing consumes them.
  Resources with no flows at all are *idle*, not dead — they are not part of
  the economy yet.

The module is pure: an ``Accumulation`` in, deterministic dataclasses out.
Resources are always sorted by key, so a fixed input always yields the same
result. ``epsilon`` guards float noise when classifying near-zero totals.
"""

from __future__ import annotations

from dataclasses import dataclass

from .flows import ROUND_DIGITS, Accumulation

DEFAULT_EPSILON = 1e-9

#: Per-resource health classification.
STATUS_DEAD = "dead"        # created, never destroyed — stock grows forever
STATUS_GROWING = "growing"  # net positive, has at least one sink
STATUS_SHRINKING = "shrinking"  # net negative — stock is draining
STATUS_STABLE = "stable"    # creation matches destruction
STATUS_IDLE = "idle"        # no flows at all


@dataclass(frozen=True)
class ResourceMetric:
    """One resource's balance row: totals, velocity, and status."""

    resource: str
    inflow: float
    outflow: float
    net: float
    velocity: float  # net per second over the observed span
    status: str


@dataclass(frozen=True)
class BalanceMetrics:
    """World-level balance snapshot plus per-resource rows."""

    faucet_total: float
    sink_total: float
    net_total: float
    inflation_index: float | None  # None when nothing is created
    sink_to_faucet_ratio: float | None  # None when nothing is created
    duration: float | None  # observed span in seconds, None if no buckets
    resources: tuple[ResourceMetric, ...]  # sorted by resource key
    dead: tuple[str, ...]  # sorted resource keys with creation but no sink


def _status(inflow: float, outflow: float, net: float, epsilon: float) -> str:
    if inflow <= epsilon and outflow <= epsilon:
        return STATUS_IDLE
    if outflow <= epsilon and inflow > epsilon:
        return STATUS_DEAD
    if net > epsilon:
        return STATUS_GROWING
    if net < -epsilon:
        return STATUS_SHRINKING
    return STATUS_STABLE


def balance_metrics(accumulation: Accumulation, epsilon: float = DEFAULT_EPSILON) -> BalanceMetrics:
    """Compute the balance metric set from an accumulation.

    Raises ``ValueError`` if ``accumulation`` is not an ``Accumulation`` or
    ``epsilon`` is not a non-negative number.
    """
    if not isinstance(accumulation, Accumulation):
        raise ValueError("accumulation must be a flows.Accumulation")
    if isinstance(epsilon, bool) or not isinstance(epsilon, (int, float)) or epsilon < 0:
        raise ValueError("epsilon must be a non-negative number")
    epsilon = float(epsilon)

    faucet_total = round(sum(t.inflow for t in accumulation.totals.values()), ROUND_DIGITS)
    sink_total = round(sum(t.outflow for t in accumulation.totals.values()), ROUND_DIGITS)
    net_total = round(faucet_total - sink_total, ROUND_DIGITS)

    span = accumulation.span()
    duration = round(span[1] - span[0], ROUND_DIGITS) if span else None

    if faucet_total > epsilon:
        inflation_index = round(net_total / faucet_total, ROUND_DIGITS)
        sink_ratio = round(sink_total / faucet_total, ROUND_DIGITS)
    else:
        # No creation: ratios have no baseline — explicit no-data, never a crash.
        inflation_index = None
        sink_ratio = None

    resources: list[ResourceMetric] = []
    dead: list[str] = []
    for name in sorted(accumulation.totals):
        totals = accumulation.totals[name]
        velocity = round(totals.net / duration, ROUND_DIGITS) if duration else 0.0
        status = _status(totals.inflow, totals.outflow, totals.net, epsilon)
        resources.append(
            ResourceMetric(
                resource=name,
                inflow=totals.inflow,
                outflow=totals.outflow,
                net=totals.net,
                velocity=velocity,
                status=status,
            )
        )
        if status == STATUS_DEAD:
            dead.append(name)

    return BalanceMetrics(
        faucet_total=faucet_total,
        sink_total=sink_total,
        net_total=net_total,
        inflation_index=inflation_index,
        sink_to_faucet_ratio=sink_ratio,
        duration=duration,
        resources=tuple(resources),
        dead=tuple(dead),
    )