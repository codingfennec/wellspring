"""Pure simulation engine for Wellspring.

No framework or database dependencies: everything here operates on plain
data structures so it is trivially unit-testable. Modules:

- ``flows`` — time-weighted faucet/sink accumulation into per-resource buckets.
"""