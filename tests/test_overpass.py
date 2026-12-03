"""
Tests for the Overpass client: retries, backoff, endpoint rotation, and identifying the client.

`time.sleep` and the request itself are replaced, so these run instantly with no network.
"""

from types import SimpleNamespace

import osmnx as ox
import pytest
import requests

from capital_ring import overpass


@pytest.fixture
def sleeps(monkeypatch):
    """
    Stop `time.sleep` from waiting and pin the jitter to 1.0, returning the list of requested delays.
    """

    delays = []
    monkeypatch.setattr(overpass.time, "sleep", delays.append)
    monkeypatch.setattr(overpass.random, "uniform", lambda low, high: 1.0)

    return delays


def _failing(failures, error=requests.exceptions.ConnectionError, message="refused"):
    """
    A call that raises `error` `failures` times and then returns "ok", recording the endpoint each time.
    """

    endpoints = []

    def call():
        """
        Record the endpoint osmnx is pointed at, then fail or succeed.
        """

        endpoints.append(ox.settings.overpass_url)
        if len(endpoints) <= failures:
            raise error(message)

        return "ok"

    return call, endpoints


def test_connection_errors_are_retried_with_growing_backoff(sleeps):
    """
    Two failures, two waits of 20s and 40s, then the answer.
    """

    call, endpoints = _failing(2)

    assert overpass.with_retries(call, "test") == "ok"
    assert len(endpoints) == 3
    assert sleeps == [20, 40]


def test_each_retry_moves_to_the_next_endpoint(sleeps):
    """
    Attempts step through the endpoints in order and wrap round, rather than hammering one.
    """

    call, endpoints = _failing(99)

    with pytest.raises(requests.exceptions.ConnectionError):
        overpass.with_retries(call, "test", max_retries=4)

    configured = list(overpass.DEFAULT_OVERPASS_ENDPOINTS)
    assert endpoints == [configured[i % len(configured)] for i in range(4)]


def test_backoff_is_capped(sleeps):
    """
    Exponential growth stops at `max_backoff_seconds`.
    """

    call, _ = _failing(99)

    with pytest.raises(requests.exceptions.ConnectionError):
        overpass.with_retries(call, "test", max_retries=6, max_backoff_seconds=100)

    assert sleeps == [20, 40, 80, 100, 100]


def test_other_errors_are_not_retried(sleeps):
    """
    A bug in the caller propagates on the first attempt.
    """

    call, endpoints = _failing(99, error=ValueError)

    with pytest.raises(ValueError):
        overpass.with_retries(call, "test")

    assert len(endpoints) == 1
    assert sleeps == []


def test_an_html_error_page_is_retried_but_a_rejected_query_is_not(sleeps):
    """
    Osmnx raises one class for a mirror's 500 page and for a 413; only the first is worth retrying.
    """

    error = ox._errors.ResponseStatusCodeError
    busy, busy_calls = _failing(1, error=error, message="'kumi' responded: 500 Internal Server Error <html>")
    rejected, rejected_calls = _failing(99, error=error, message="'kumi' responded: 413 Request Entity Too Large")

    assert overpass.with_retries(busy, "test") == "ok"
    with pytest.raises(error):
        overpass.with_retries(rejected, "test")

    assert len(busy_calls) == 2
    assert len(rejected_calls) == 1


def test_the_retry_message_names_the_status_without_the_html(sleeps, capsys):
    """
    A retry logs "ResponseStatusCodeError 500", not the server's whole error page.
    """

    call, _ = _failing(1, error=ox._errors.ResponseStatusCodeError, message="'x' responded: 500 <!DOCTYPE HTML>")
    overpass.with_retries(call, "test")
    printed = capsys.readouterr().out

    assert "ResponseStatusCodeError 500" in printed
    assert "DOCTYPE" not in printed


def test_raw_queries_retry_a_busy_server_on_another_endpoint(monkeypatch, sleeps):
    """
    `overpass_query` builds its own request, so it recognises "not now" statuses itself.
    """

    posts = []

    def fake_post(url, data, headers, timeout):
        """
        Stand-in for `requests.post`: a 504 first, then an answer.
        """

        posts.append((url, headers["User-Agent"]))
        status = 504 if len(posts) == 1 else 200

        return SimpleNamespace(status_code=status, json=lambda: {"elements": []}, raise_for_status=lambda: None)

    monkeypatch.setattr(overpass.requests, "post", fake_post)

    assert overpass.overpass_query("out count;") == {"elements": []}
    assert len(posts) == 2
    assert posts[1][0] != posts[0][0]
    assert posts[0][1].startswith("capital-ring")


def test_default_endpoints_are_whole_planet_and_separate_instances():
    """
    No regional extract (it answers London with an empty result), and no host listed under two names.
    """

    endpoints = " ".join(overpass.DEFAULT_OVERPASS_ENDPOINTS)

    assert "overpass.osm.ch" not in endpoints
    assert not ("kumi.systems" in endpoints and "private.coffee" in endpoints)
    assert len(set(overpass.DEFAULT_OVERPASS_ENDPOINTS)) == len(overpass.DEFAULT_OVERPASS_ENDPOINTS) >= 2


def test_endpoints_and_contact_are_overridable_by_environment(monkeypatch):
    """
    CAPITAL_RING_OVERPASS_URL replaces the list; CAPITAL_RING_CONTACT is added to the User-Agent.
    """

    monkeypatch.setenv("CAPITAL_RING_OVERPASS_URL", " https://a.example/api/ , https://b.example/api ")
    monkeypatch.setenv("CAPITAL_RING_CONTACT", "someone@example.org")

    assert overpass.overpass_endpoints() == ["https://a.example/api", "https://b.example/api"]
    assert overpass.user_agent() == "capital-ring/0.1 (+someone@example.org)"

    monkeypatch.delenv("CAPITAL_RING_CONTACT")

    assert overpass.user_agent() == "capital-ring/0.1"


def test_osmnx_is_configured_to_identify_this_project_and_not_poll():
    """
    Both headers name this project (OSM-FR 403s osmnx's own Referer), and the rate-limit polling is off.
    """

    assert ox.settings.http_user_agent.startswith("capital-ring")
    assert ox.settings.http_referer.startswith("capital-ring")
    assert ox.settings.overpass_rate_limit is False
