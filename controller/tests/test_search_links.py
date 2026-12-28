"""Google result links: /goto and /url redirects unwrap to the target; search URLs are encoded."""
import asyncio
from urllib.parse import parse_qs, urlparse
from unittest.mock import AsyncMock, MagicMock

from models.requests import SearchRequest
from routes import search as S


def _page(location=None, error=None):
    resp = MagicMock()
    resp.headers = {"location": location} if location else {}
    resp.dispose = AsyncMock()
    page = MagicMock()
    page.request.get = AsyncMock(return_value=resp, side_effect=error)
    return page


def _resolve(page, href):
    return asyncio.run(S._resolve_link(page, href))


def test_absolute_link_returned_without_a_request():
    page = _page()
    assert _resolve(page, "https://example.com/a") == "https://example.com/a"
    page.request.get.assert_not_called()


def test_goto_link_resolves_to_redirect_location():
    page = _page(location="https://www.youtube.com/@umar_kremlev")
    assert _resolve(page, "/goto?url=CAES123&gsessionid=x") == "https://www.youtube.com/@umar_kremlev"
    url = page.request.get.call_args.args[0]
    assert url == "https://www.google.com/goto?url=CAES123&gsessionid=x"
    assert page.request.get.call_args.kwargs["max_redirects"] == 0


def test_goto_link_without_external_location_is_dropped():
    assert _resolve(_page(location="/search?q=x"), "/goto?url=CAES") is None
    assert _resolve(_page(), "/goto?url=CAES") is None
    assert _resolve(_page(error=RuntimeError("timeout")), "/goto?url=CAES") is None


def test_url_redirect_unwrapped_from_query():
    page = _page()
    assert _resolve(page, "/url?q=https://example.com/x&sa=U") == "https://example.com/x"
    page.request.get.assert_not_called()


def test_internal_links_dropped():
    page = _page()
    for href in (None, "", "#", "/search?q=x", "/preferences"):
        assert _resolve(page, href) is None
    page.request.get.assert_not_called()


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
