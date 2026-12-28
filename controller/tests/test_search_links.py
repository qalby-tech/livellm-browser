"""Google result links: /goto and /url redirects unwrap to the target; search URLs are encoded."""
import asyncio
from urllib.parse import parse_qs, urlparse
from unittest.mock import AsyncMock, MagicMock

import pytest

from models.requests import SearchRequest
from routes import search as S


@pytest.fixture
def goto(monkeypatch):
    """Stub the /goto HTTP client; call it with the Location to answer (or an error to raise)."""
    def make(location=None, error=None):
        resp = MagicMock()
        resp.headers = {"location": location} if location else {}
        client = MagicMock()
        client.get = AsyncMock(return_value=resp, side_effect=error)
        monkeypatch.setattr(S, "_goto_client", lambda: client)
        return client
    return make


def _resolve(href):
    return asyncio.run(S._resolve_link(href))


def test_absolute_link_returned_without_a_request(goto):
    client = goto()
    assert _resolve("https://example.com/a") == "https://example.com/a"
    client.get.assert_not_called()


def test_goto_link_resolves_to_redirect_location(goto):
    client = goto(location="https://www.youtube.com/@umar_kremlev")
    assert _resolve("/goto?url=CAES123&gsessionid=x") == "https://www.youtube.com/@umar_kremlev"
    assert client.get.call_args.args[0] == "https://www.google.com/goto?url=CAES123&gsessionid=x"


@pytest.mark.parametrize("location,error", [
    ("/search?q=x", None),
    ("https://www.google.com/sorry/index?continue=x", None),
    (None, None),
    (None, RuntimeError("timeout")),
])
def test_goto_link_without_external_location_is_dropped(goto, location, error):
    goto(location=location, error=error)
    assert _resolve("/goto?url=CAES") is None


def test_url_redirect_unwrapped_from_query(goto):
    client = goto()
    assert _resolve("/url?q=https://example.com/x&sa=U") == "https://example.com/x"
    client.get.assert_not_called()


def test_internal_links_dropped(goto):
    client = goto()
    for href in (None, "", "#", "/search?q=x", "/preferences"):
        assert _resolve(href) is None
    client.get.assert_not_called()


def test_search_url_encodes_query_and_adds_options():
    url = S._google_search_url(
        SearchRequest(query='"Умар Кремлёв" site:tiktok.com & #1', count=10,
                      language="ru", country="ru", period="day"),
        udm="7",
    )
    q = parse_qs(urlparse(url).query)
    assert q["q"] == ['"Умар Кремлёв" site:tiktok.com & #1']
    assert q["num"] == ["10"] and q["udm"] == ["7"]
    assert q["hl"] == ["ru"] and q["gl"] == ["ru"] and q["tbs"] == ["qdr:d"]


def test_search_url_defaults_unchanged():
    q = parse_qs(urlparse(S._google_search_url(SearchRequest(query="x"))).query)
    assert set(q) == {"q", "num"}
