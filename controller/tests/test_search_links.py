"""Google result links: /goto stays a Google link unless the browser is asked to open it; search URLs are encoded."""
import asyncio
from urllib.parse import parse_qs, urlparse
from unittest.mock import AsyncMock, MagicMock

import pytest

from models.requests import SearchRequest
from routes import search as S


@pytest.fixture
def browser(monkeypatch):
    """Stub the browser tab that opens a /goto; call it with the target it finds (None: Google did not let go)."""
    def make(target=None):
        tab = AsyncMock(return_value=target)
        monkeypatch.setattr(S, "_goto_in_browser", tab)
        return tab
    return make


def _resolve(href, resolve=False, page=None):
    return asyncio.run(S._resolve_link(href, page or MagicMock(), resolve))


def test_absolute_link_returned_as_is(browser):
    tab = browser()
    assert _resolve("https://example.com/a", resolve=True) == "https://example.com/a"
    tab.assert_not_called()


def test_goto_link_returned_as_google_link_by_default(browser):
    tab = browser()
    assert _resolve("/goto?url=CAES123&gsessionid=x") == "https://www.google.com/goto?url=CAES123&gsessionid=x"
    tab.assert_not_called()


def test_goto_link_resolved_in_the_browser_on_request(browser):
    tab = browser(target="https://www.youtube.com/@umar_kremlev")
    page = MagicMock()
    assert _resolve("/goto?url=CAES123", resolve=True, page=page) == "https://www.youtube.com/@umar_kremlev"
    assert tab.call_args.args == (page, "/goto?url=CAES123")


def test_unresolved_goto_link_kept_as_google_link(browser):
    browser(target=None)
    assert _resolve("/goto?url=CAES123", resolve=True) == "https://www.google.com/goto?url=CAES123"


def test_url_redirect_unwrapped_from_query(browser):
    tab = browser()
    assert _resolve("/url?q=https://example.com/x&sa=U", resolve=True) == "https://example.com/x"
    tab.assert_not_called()


def test_internal_links_dropped(browser):
    tab = browser()
    for href in (None, "", "#", "/search?q=x", "/preferences"):
        assert _resolve(href, resolve=True) is None
    tab.assert_not_called()


def test_links_not_resolved_unless_asked():
    assert SearchRequest(query="x").resolve_links is False


@pytest.mark.parametrize("url,google", [
    ("https://www.google.com/sorry/index", True),
    ("https://consent.google.cz/save", True),
    ("https://google.com/", True),
    ("https://www.sports.ru/", False),
    ("https://notgoogle.com/", False),
])
def test_google_hosts(url, google):
    assert S._is_google(url) is google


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


def _page(button=None, next_href=None):
    page = MagicMock()
    link = None
    if next_href is not None:
        link = MagicMock()
        link.get_attribute = AsyncMock(return_value=next_href)

    async def query(selector):
        return button if selector == S.CONSENT_REJECT else link
    page.query_selector = AsyncMock(side_effect=query)
    page.goto = AsyncMock()
    page.wait_for_selector = AsyncMock()
    return page


def _button(visible=True, error=None):
    button = MagicMock()
    button.is_visible = AsyncMock(return_value=visible)
    button.click = AsyncMock(side_effect=error)
    return button


def test_consent_dialog_rejected_when_shown():
    button = _button()
    page = _page(button=button)
    asyncio.run(S._dismiss_consent(page))
    button.click.assert_awaited_once()
    page.wait_for_selector.assert_awaited_once()


@pytest.mark.parametrize("button", [None, _button(visible=False)])
def test_no_consent_dialog_no_click(button):
    page = _page(button=button)
    asyncio.run(S._dismiss_consent(page))
    if button:
        button.click.assert_not_called()
    page.wait_for_selector.assert_not_called()


def test_consent_click_failure_does_not_fail_the_search():
    page = _page(button=_button(error=TimeoutError("intercepted")))
    asyncio.run(S._dismiss_consent(page))


def test_next_page_opened_by_its_link():
    page = _page(next_href="/search?q=test&start=10")
    assert asyncio.run(S._goto_next_page(page)) is True
    assert page.goto.call_args.args[0] == "https://www.google.com/search?q=test&start=10"


@pytest.mark.parametrize("href", [None, ""])
def test_last_page_has_no_next(href):
    page = _page(next_href=href) if href is not None else _page()
    assert asyncio.run(S._goto_next_page(page)) is False
    page.goto.assert_not_called()
