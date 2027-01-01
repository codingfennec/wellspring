"""Outbound adapter plumbing for external event sources.

Every outbound fetch used by adapters goes through :func:`fetch_json`, which
carries an explicit timeout — no adapter may open an unbounded connection.
Callers pass ``timeout`` explicitly when they need a different budget; the
default is :data:`FETCH_TIMEOUT_SECONDS`.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

FETCH_TIMEOUT_SECONDS = 10.0


class AdapterTimeout(Exception):
    """Raised when an outbound fetch exceeds its timeout budget."""


class AdapterError(Exception):
    """Raised when an outbound fetch fails for a non-timeout reason."""


def fetch_json(url: str, *, timeout: float = FETCH_TIMEOUT_SECONDS) -> object:
    """GET ``url`` and decode JSON, bounded by ``timeout`` seconds.

    Raises AdapterTimeout on expiry, AdapterError on any other failure.
    """
    request = urllib.request.Request(
        url, headers={"accept": "application/json", "user-agent": "wellspring-ingest"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except TimeoutError as exc:
        raise AdapterTimeout(f"fetch of {url} exceeded {timeout}s") from exc
    except urllib.error.HTTPError as exc:
        raise AdapterError(f"fetch of {url} failed: HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise AdapterError(f"fetch of {url} failed: {exc}") from exc