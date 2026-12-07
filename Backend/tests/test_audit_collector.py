"""Audit collector unit tests — crawl rules and robots.txt parsing.

These are pure functions: no browser, no network, no database.
"""

from __future__ import annotations

import sys
import types

import pytest

from app.core.config import Settings
from app.services.audit_collector import (
    PlaywrightCollector,
    PlaywrightNotAvailableError,
    is_allowed_by_robots,
    is_in_scope,
    normalize_page_url,
    parse_robots_txt,
)


def test_normalize_page_url_resolves_relative_and_strips_fragment():
    assert (
        normalize_page_url("/cart?x=1#section", base="https://shop.example.com/")
        == "https://shop.example.com/cart?x=1"
    )
    assert (
        normalize_page_url("products/1", base="https://shop.example.com/shop/")
        == "https://shop.example.com/shop/products/1"
    )
    assert normalize_page_url("https://shop.example.com/about/") == "https://shop.example.com/about"
    assert normalize_page_url("https://shop.example.com/") == "https://shop.example.com/"


def test_normalize_page_url_rejects_non_pages():
    assert normalize_page_url("mailto:hello@example.com") is None
    assert normalize_page_url("tel:+84123456789") is None
    assert normalize_page_url("javascript:void(0)") is None
    assert normalize_page_url("/file.pdf") is None
    assert normalize_page_url("/image.png") is None
    assert normalize_page_url("/archive.zip") is None
    assert normalize_page_url("ftp://shop.example.com/file") is None
    assert normalize_page_url("http://localhost/admin") is None
    assert normalize_page_url("") is None
    assert normalize_page_url("   ") is None


def test_is_in_scope_same_domain_only():
    assert is_in_scope("https://shop.example.com/cart", "shop.example.com") is True
    assert is_in_scope("https://sub.shop.example.com/cart", "shop.example.com") is False
    assert is_in_scope("https://evil-shop.example.com/", "shop.example.com") is False
    assert is_in_scope("http://shop.example.com/", "shop.example.com") is True
    assert is_in_scope("https://shop.example.com.evil.com/", "shop.example.com") is False


def test_parse_robots_txt_star_group():
    disallowed = parse_robots_txt("User-agent: *\nDisallow: /admin/\nDisallow: /checkout/confirm\n")
    assert disallowed == {"/admin/", "/checkout/confirm"}
    assert is_allowed_by_robots("https://shop.example.com/admin/users", disallowed) is False
    assert is_allowed_by_robots("https://shop.example.com/shop", disallowed) is True


def test_parse_robots_txt_own_group_takes_precedence():
    content = (
        "User-agent: *\nDisallow: /everything\n\n"
        "User-agent: TrustCheckout-Audit\nDisallow: /admin/\n"
    )
    assert parse_robots_txt(content) == {"/admin/"}


def test_parse_robots_txt_allow_cancels_disallow_and_empty_allows_all():
    content = "User-agent: *\nDisallow: /private\nAllow: /private\nDisallow: /tmp\n"
    assert parse_robots_txt(content) == {"/tmp"}
    assert parse_robots_txt("") == set()
    assert parse_robots_txt("User-agent: OtherBot\nDisallow: /") == set()


async def test_collector_bare_not_implemented_start_names_the_exception(monkeypatch, tmp_path):
    """2026-12-05 (Alan's traceback): ``start()`` raises a bare
    ``NotImplementedError`` — ``str()`` of it is empty, so the
    PlaywrightNotAvailableError reason must still name the
    exception class instead of showing an empty detail."""

    class _BareNotImplementedDriver:
        async def start(self):
            raise NotImplementedError

        async def stop(self):
            pass

    fake_api = types.ModuleType("playwright.async_api")
    fake_api.async_playwright = lambda: _BareNotImplementedDriver()
    fake_pkg = types.ModuleType("playwright")
    fake_pkg.async_api = fake_api
    monkeypatch.setitem(sys.modules, "playwright", fake_pkg)
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_api)

    collector = PlaywrightCollector(Settings(storage_path=str(tmp_path)))
    with pytest.raises(PlaywrightNotAvailableError) as excinfo:
        await collector.__aenter__()
    reason = str(excinfo.value)
    # The install hint is WRONG here — nothing is missing, the
    # Windows Selector loop cannot start subprocesses — so the
    # reason must name the loop problem (and the --loop fix)
    # instead of telling Alan to install Chromium.
    assert "NotImplementedError" in reason
    assert "playwright install chromium" not in reason
    assert "Proactor" in reason
    assert "event loop" in reason


async def test_collector_missing_executable_keeps_install_hint(monkeypatch, tmp_path):
    """The ``playwright install chromium`` hint is only valid when
    the driver start actually failed because the browser
    executable is missing (Playwright's
    ``ExecutableDoesNotExistError`` / "Executable doesn't exist")."""

    class _MissingExecutableDriver:
        async def start(self):
            raise RuntimeError("Executable doesn't exist at C:\\ms-playwright\\chromium.exe")

        async def stop(self):
            pass

    fake_api = types.ModuleType("playwright.async_api")
    fake_api.async_playwright = lambda: _MissingExecutableDriver()
    fake_pkg = types.ModuleType("playwright")
    fake_pkg.async_api = fake_api
    monkeypatch.setitem(sys.modules, "playwright", fake_pkg)
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_api)

    collector = PlaywrightCollector(Settings(storage_path=str(tmp_path)))
    with pytest.raises(PlaywrightNotAvailableError, match="playwright install chromium"):
        await collector.__aenter__()


async def test_collector_generic_driver_start_failure_has_no_install_hint(monkeypatch, tmp_path):
    """2026-12-05: ``async_playwright().start()`` raising (the driver
    process itself fails) used to escape ``__aenter__`` unwrapped —
    only the import and ``chromium.launch()`` were guarded — so the
    runner left the job stuck RUNNING. It must become
    PlaywrightNotAvailableError with the failure detail — but with
    no install hint, because a generic driver failure is not
    evidence that Chromium is missing."""

    class _BrokenDriver:
        async def start(self):
            raise RuntimeError("driver process exited")

        async def stop(self):
            pass

    fake_api = types.ModuleType("playwright.async_api")
    fake_api.async_playwright = lambda: _BrokenDriver()
    fake_pkg = types.ModuleType("playwright")
    fake_pkg.async_api = fake_api
    monkeypatch.setitem(sys.modules, "playwright", fake_pkg)
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_api)

    collector = PlaywrightCollector(Settings(storage_path=str(tmp_path)))
    with pytest.raises(PlaywrightNotAvailableError) as excinfo:
        await collector.__aenter__()
    reason = str(excinfo.value)
    assert "driver process exited" in reason
    assert "playwright install chromium" not in reason
