"""
Talking to Overpass: raw queries and the path network, retried across endpoints.

Carried over from Urban_Green_Spaces' `data/fetch.py`, cut down to the two calls a route needs —
a raw Overpass QL query for the relation, and osmnx's network graph for bridging a gap in it.
The hard-won parts came across unchanged: which endpoints to use and why, rotating between them
on failure, exponential backoff, telling "not now" from "not ever", and identifying the client
in both headers osmnx sends. See the decisions log for the reasoning behind each.
"""

import os
import random
import re
import tempfile
import time

import osmnx as ox
import requests

# osmnx's raw HTTP response cache goes to a temporary folder deleted when the interpreter exits,
# so nothing accumulates in the project. The durable copy is the route's own file under
# `data/raw/routes/`.
_OSMNX_CACHE_DIR = tempfile.TemporaryDirectory(prefix="capital_ring_osmnx_")
ox.settings.cache_folder = _OSMNX_CACHE_DIR.name

# Tried in order and rotated through on repeated failure. Every one must serve the whole planet
# (a regional extract answers a London query with a well-formed *empty* result, which turns a
# transient failure into silently missing data), and every one must be a separate instance
# (`overpass.kumi.systems` and `overpass.private.coffee` are one machine under two names).
# Override with CAPITAL_RING_OVERPASS_URL, comma-separated for a list.
DEFAULT_OVERPASS_ENDPOINTS = (
    "https://overpass.kumi.systems/api",
    "https://overpass-api.de/api",
    "https://overpass.openstreetmap.fr/api",
)

# OSM's usage policy expects a User-Agent that identifies the client; osmnx's default is shared
# by every osmnx user, and operators deprioritise it. The same string is sent as the `Referer`,
# which `overpass.openstreetmap.fr` filters on — osmnx's own earns a hard 403 there. Set
# CAPITAL_RING_CONTACT to an email or URL to give an operator a way to reach you.
USER_AGENT = "capital-ring/0.1"


class OverpassUnavailableError(requests.exceptions.RequestException):
    """
    Raised when an Overpass endpoint answers with a status meaning "busy, try again".
    """


# Failures worth another attempt on another endpoint. osmnx's `ResponseStatusCodeError` is how a
# mirror answering with an HTML error page reaches us, and needs its status read before it is
# retried (`_is_retryable`).
_RETRYABLE_ERRORS = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ChunkedEncodingError,
    OverpassUnavailableError,
    ox._errors.ResponseStatusCodeError,
)

# "Not now" rather than "not ever": rate limited, timed out, or the instance falling over.
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

# osmnx puts the status code in the *message* of a `ResponseStatusCodeError` and nowhere else.
_STATUS_IN_MESSAGE = re.compile(r"responded:?\s+(\d{3})\b")

# Backoff is multiplied by a random factor in this range, so retries don't fall into lockstep.
_JITTER_RANGE = (0.8, 1.2)


def overpass_endpoints():
    """
    The Overpass endpoints to try, from CAPITAL_RING_OVERPASS_URL or the built-in defaults.
    """

    override = os.environ.get("CAPITAL_RING_OVERPASS_URL", "").strip()
    if override:
        return [url.strip().rstrip("/") for url in override.split(",") if url.strip()]

    return list(DEFAULT_OVERPASS_ENDPOINTS)


def user_agent():
    """
    The User-Agent (and Referer) sent with every request, with a contact if one is configured.
    """

    contact = os.environ.get("CAPITAL_RING_CONTACT", "").strip()

    return f"{USER_AGENT} (+{contact})" if contact else USER_AGENT


def _configure_osmnx():
    """
    Point osmnx at the first endpoint, identify this project, and turn off osmnx's rate-limit polling.

    The polling has to go: osmnx's `_get_overpass_pause` reads a fixed line of `/api/status`, and
    against a mirror with no rate limit (Kumi) that line says something else, so it sleeps and
    re-polls until Python's recursion limit — about an hour and a half of hanging.
    """

    ox.settings.http_user_agent = user_agent()
    ox.settings.http_referer = ox.settings.http_user_agent
    ox.settings.overpass_url = overpass_endpoints()[0]
    ox.settings.overpass_rate_limit = False


_configure_osmnx()


def _is_retryable(error):
    """
    Whether a caught failure is worth another attempt on another endpoint.

    Network-level failures always are. An osmnx `ResponseStatusCodeError` depends on its status,
    since osmnx raises that one class both for a mirror having a bad minute (5xx) and for a query
    it will never accept (413). A message with no readable status counts as retryable.
    """

    if not isinstance(error, ox._errors.ResponseStatusCodeError):
        return True

    status = _STATUS_IN_MESSAGE.search(str(error))

    return status is None or int(status.group(1)) in _RETRYABLE_STATUS_CODES


def _failure_reason(error):
    """
    A short label for one failed attempt: the exception's name, plus its status code if it has one.
    """

    status = _STATUS_IN_MESSAGE.search(str(error))
    if status is None:
        return type(error).__name__

    return f"{type(error).__name__} {status.group(1)}"


def with_retries(call, description, max_retries=6, backoff_seconds=20, max_backoff_seconds=600):
    """
    Run `call`, retrying with exponential backoff and rotating Overpass endpoints on failure.

    Each attempt points `ox.settings.overpass_url` at the next endpoint, so a rate-limited or
    broken instance is stepped past rather than hammered. Waits grow 20s, 40s, 80s... capped at
    `max_backoff_seconds`. Anything `_is_retryable` rejects propagates on the first attempt.
    """

    endpoints = overpass_endpoints()

    for attempt in range(1, max_retries + 1):
        endpoint = endpoints[(attempt - 1) % len(endpoints)]
        ox.settings.overpass_url = endpoint
        try:
            return call()
        except _RETRYABLE_ERRORS as error:
            if attempt == max_retries or not _is_retryable(error):
                raise
            wait = min(backoff_seconds * 2 ** (attempt - 1), max_backoff_seconds)
            wait = round(wait * random.uniform(*_JITTER_RANGE))
            print(
                f"{description} failed on {endpoint} (attempt {attempt}/{max_retries}: "
                f"{_failure_reason(error)}) — retrying in {wait}s..."
            )
            time.sleep(wait)


def overpass_query(query, description="Overpass query", timeout=180):
    """
    Run a raw Overpass QL `query` and return the parsed JSON, retried across endpoints.

    A "busy" status is raised as `OverpassUnavailableError`, which `with_retries` retries; any
    other bad status raises straight out, since retrying a malformed query wastes someone else's
    server.
    """

    def request():
        """
        POST the query to whichever endpoint `with_retries` has currently selected.
        """

        response = requests.post(
            f"{ox.settings.overpass_url.rstrip('/')}/interpreter",
            data={"data": query},
            headers={"User-Agent": ox.settings.http_user_agent},
            timeout=timeout,
        )
        if response.status_code in _RETRYABLE_STATUS_CODES:
            raise OverpassUnavailableError(f"{response.status_code} from {ox.settings.overpass_url}")
        response.raise_for_status()

        return response.json()

    return with_retries(request, description)


def fetch_network(bbox, network_type="all"):
    """
    Fetch OSM's routable network inside a bounding box as a networkx graph, retried.

    `bbox` is (left, bottom, right, top) in lat/lon degrees. `network_type="all"` is deliberate:
    osmnx's "walk" filter drops `access=no` ways, and a path that is mapped but currently shut is
    exactly what bridging a route's gap needs (see `routes.bridge_route_gap`). `retain_all=True`
    keeps every connected component, since a short bridging path near the edge of a small bbox
    may not be part of the largest.
    """

    return with_retries(
        lambda: ox.graph.graph_from_bbox(bbox, network_type=network_type, retain_all=True),
        f"Overpass {network_type!r} network query",
    )
