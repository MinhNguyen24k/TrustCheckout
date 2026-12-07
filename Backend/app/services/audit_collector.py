"""Page collection for website audits (Phase 5, Workflow 3).

Two parts:

1. **Crawl rules** (pure, unit-tested, no browser needed):
   ``normalize_page_url`` / ``is_in_scope`` decide which links the
   crawl may follow — same domain as the website, http/https only,
   no fragments, no non-HTML targets — and ``parse_robots_txt``
   honours the site's robots.txt for the TrustCheckout crawler.
2. **PlaywrightCollector**: the real browser adapter. It loads one
   page, measures load time, returns the title, HTTP status, HTML and
   the page's links. If the ``playwright`` package or the Chromium
   browser binaries are missing, it raises
   :class:`PlaywrightNotAvailableError` with the exact install
   command — the audit job then fails loudly instead of pretending
   the crawl succeeded.

The collector never submits forms, never places orders, never logs
in and never follows links off the website's own domain. Every URL
is SSRF-checked (``assert_public_url``) before the browser is asked
to load it, and every redirect is re-validated by Playwright's own
navigation because the final URL is checked again in the runner.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import Settings
from app.services.website_verification import _validate_host

PLAYWRIGHT_USER_AGENT = "TrustCheckout-Audit/0.5 (+https://trustcheckout.local)"

# File extensions the crawl never follows (not pages).
NON_PAGE_EXTENSIONS = frozenset(
    {
        ".pdf",
        ".zip",
        ".gz",
        ".tar",
        ".rar",
        ".7z",
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".webp",
        ".svg",
        ".ico",
        ".mp3",
        ".mp4",
        ".webm",
        ".avi",
        ".mov",
        ".css",
        ".js",
        ".map",
        ".json",
        ".xml",
        ".csv",
        ".xls",
        ".xlsx",
        ".doc",
        ".docx",
        ".ppt",
        ".pptx",
        ".exe",
        ".dmg",
    }
)


class PlaywrightNotAvailableError(RuntimeError):
    """The Playwright library or its Chromium binaries are missing."""


@dataclass
class PageResult:
    url: str
    title: str | None
    status_code: int | None
    load_time_ms: int
    html: str | None = None
    screenshot: bytes | None = None
    # Absolute URLs found on the page (already normalized).
    links: list[str] = field(default_factory=list)


def normalize_page_url(raw: str, base: str | None = None) -> str | None:
    """Resolve ``raw`` against ``base`` and normalize it for the crawl.

    Returns None for anything that is not a crawlable http(s) page
    URL: fragments, mailto:/tel:/javascript: links, non-page file
    extensions. The returned URL has no fragment and no trailing
    slash on the bare path.
    """
    if not raw or not raw.strip():
        return None
    joined = urljoin(base, raw.strip()) if base else raw.strip()
    parsed = urlparse(joined)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.hostname.lower() in {"localhost"}:
        return None
    path = parsed.path or "/"
    lowered = path.lower()
    if any(lowered.endswith(ext) for ext in NON_PAGE_EXTENSIONS):
        return None
    host = parsed.hostname.lower()
    normalized = f"{parsed.scheme}://{host}"
    if parsed.port and parsed.port not in {80, 443}:
        normalized += f":{parsed.port}"
    normalized += path if path != "/" else "/"
    if normalized.endswith("/") and len(normalized) > len(f"{parsed.scheme}://{host}/"):
        normalized = normalized.rstrip("/")
    if parsed.query:
        normalized += f"?{parsed.query}"
    return normalized


def is_in_scope(url: str, domain: str) -> bool:
    """True when ``url`` is an http(s) URL on the website's own domain."""
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() == domain.lower()


def assert_public_url(url: str) -> None:
    """SSRF guard for the crawl: the URL's hostname must resolve to a
    public address. Raises ValueError otherwise."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only http:// and https:// URLs may be audited")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    _validate_host(parsed.hostname, port)


def parse_robots_txt(content: str, user_agent: str = "TrustCheckout-Audit") -> set[str]:
    """Return the set of disallowed path prefixes for our crawler.

    Only the rules that apply to us are returned: the group for our
    user-agent, or the ``*`` group when there is no group for us.
    ``Allow`` lines narrow a ``Disallow`` for the same prefix. Lines
    outside any group and unknown directives are ignored. An empty
    robots.txt (or one with no applicable group) allows everything.
    """
    groups: list[tuple[list[str], list[str], list[str]]] = []
    current_agents: list[str] = []
    current_disallow: list[str] = []
    current_allow: list[str] = []

    def flush() -> None:
        if current_agents:
            groups.append((list(current_agents), list(current_disallow), list(current_allow)))

    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            if value and current_agents and (current_disallow or current_allow):
                # A new group starts when agents were already collected
                # and rules were already seen for them.
                flush()
                current_agents, current_disallow, current_allow = [], [], []
            if value:
                current_agents.append(value.lower())
        elif key == "disallow" and current_agents:
            if value:
                current_disallow.append(value)
        elif key == "allow" and current_agents:
            if value:
                current_allow.append(value)
    flush()

    # A group that names our user-agent beats the "*" group; the "*"
    # group only applies when no group names us. (robots.txt spec:
    # the most specific matching group wins.)
    exact: list[str] | None = None
    star: list[str] | None = None
    for agents, disallow, allow in groups:
        rules = [d for d in disallow if d not in allow]
        if user_agent.lower() in agents:
            exact = rules
        elif "*" in agents:
            star = rules
    return set(exact if exact is not None else (star or []))


def is_allowed_by_robots(url: str, disallowed: set[str]) -> bool:
    path = urlparse(url).path or "/"
    return not any(path == prefix or path.startswith(prefix) for prefix in disallowed)


async def fetch_robots_txt(base_url: str) -> set[str]:
    """Fetch and parse the site's robots.txt. Any failure (network,
    SSRF rejection, bad status) means "no rules known": the crawl
    proceeds, because a site that cannot serve robots.txt has not
    told us not to crawl it. The failure is logged by the caller."""
    parsed = urlparse(base_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        assert_public_url(robots_url)
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            response = await client.get(robots_url, headers={"User-Agent": PLAYWRIGHT_USER_AGENT})
        if response.status_code != 200:
            return set()
        return parse_robots_txt(response.text)
    except Exception:
        return set()


#: Shared wording for the Windows Selector-loop failure (used by
#: the collector's driver-start error and by the runner's safety
#: net, so a ``NotImplementedError`` names the loop problem
#: wherever it surfaces instead of pointing at an install).
WINDOWS_LOOP_FAILURE_HINT = (
    "the Windows event loop (SelectorEventLoop) does not support "
    "subprocesses. Start the backend with the Proactor loop: "
    "uvicorn app.main:app --reload --port 8000 --loop "
    "app.core.event_loop:windows_proactor_loop_factory"
)


def _driver_start_error(exc: Exception) -> PlaywrightNotAvailableError:
    """Build the failure for a Playwright driver-start error.

    The ``playwright install chromium`` hint is only valid when the
    driver actually failed because the browser executable is
    missing (Playwright's ``ExecutableDoesNotExistError`` /
    "Executable doesn't exist"). A ``NotImplementedError`` means
    the Windows Selector event loop cannot start subprocesses at
    all — the fix is the Proactor loop, not an install — so the
    reason names the loop problem and the ``--loop`` flag instead
    of the install command. Any other start failure keeps its
    detail with no (possibly wrong) install hint.
    """
    detail = str(exc) or type(exc).__name__
    if isinstance(exc, NotImplementedError):
        return PlaywrightNotAvailableError(
            f"Playwright driver failed to start: NotImplementedError — {WINDOWS_LOOP_FAILURE_HINT}"
        )
    if "Executable doesn't exist" in detail or type(exc).__name__ == "ExecutableDoesNotExistError":
        return PlaywrightNotAvailableError(
            f"Playwright driver failed to start: {detail}. Run: playwright install chromium"
        )
    return PlaywrightNotAvailableError(f"Playwright driver failed to start: {detail}")


class PlaywrightCollector:
    """Collects one page at a time with a real Chromium browser.

    Used as an async context manager: ``async with
    PlaywrightCollector(settings) as collector: await
    collector.fetch(url)``. The browser is launched once and reused
    for the whole audit.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self._playwright = None
        self._browser = None

    async def __aenter__(self) -> PlaywrightCollector:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise PlaywrightNotAvailableError(
                "Playwright is not installed. Run: pip install playwright "
                "&& playwright install chromium"
            ) from exc
        playwright = async_playwright()
        try:
            self._playwright = await playwright.start()
        except Exception as exc:
            # The driver process itself failed to start (not just a
            # missing browser binary): fail loudly with a reason
            # instead of leaving the caller hanging. A bare
            # NotImplementedError (the Windows Selector-loop
            # failure) has an empty str() — keep the class name so
            # the reason still says what happened.
            try:
                await playwright.stop()
            except Exception:
                pass
            raise _driver_start_error(exc) from exc
        try:
            self._browser = await self._playwright.chromium.launch()
        except Exception as exc:
            await self._playwright.stop()
            self._playwright = None
            raise PlaywrightNotAvailableError(
                "Playwright Chromium browser is not installed. Run: playwright install chromium"
            ) from exc
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    async def fetch(self, url: str, capture_screenshot: bool = False) -> PageResult:
        """Load ``url`` and return its title, status, HTML and links."""
        assert self._browser is not None, "collector is not open"
        assert_public_url(url)
        page = await self._browser.new_page(user_agent=PLAYWRIGHT_USER_AGENT)
        try:
            started = time.monotonic()
            response = await page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=self.settings.audit_page_timeout_seconds * 1000,
            )
            load_time_ms = int((time.monotonic() - started) * 1000)
            final_url = page.url
            title = await page.title()
            html = await page.content()
            if len(html.encode("utf-8")) > self.settings.audit_max_html_bytes:
                html = html[: self.settings.audit_max_html_bytes]
            hrefs = await page.eval_on_selector_all(
                "a[href]", "els => els.map(e => e.getAttribute('href'))"
            )
            links: list[str] = []
            for href in hrefs or []:
                normalized = normalize_page_url(href, base=final_url)
                if normalized is not None:
                    links.append(normalized)
            screenshot = None
            if capture_screenshot:
                screenshot = await page.screenshot(type="png")
            return PageResult(
                url=final_url,
                title=title or None,
                status_code=response.status if response is not None else None,
                load_time_ms=load_time_ms,
                html=html,
                screenshot=screenshot,
                links=links,
            )
        finally:
            await page.close()


def build_collector(settings: Settings) -> PlaywrightCollector:
    """Factory the runner calls for the real browser collector.
    Tests monkeypatch this to return a fake collector."""
    return PlaywrightCollector(settings)


async def check_playwright_available() -> tuple[bool, str]:
    """True when the library imports and Chromium launches. Used by
    the worker at startup so a missing browser is reported up front
    instead of after the first job is dequeued."""
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return False, "Playwright is not installed (pip install playwright)"
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            await browser.close()
        return True, "Playwright Chromium is available"
    except Exception as exc:
        return False, (
            f"Playwright Chromium browser is not installed or cannot launch: {exc}. "
            "Run: playwright install chromium"
        )
