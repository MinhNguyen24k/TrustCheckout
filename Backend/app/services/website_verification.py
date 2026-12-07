"""SSRF-safe URL fetching for website verification (Phase 2, Workflow 2).

Security (Phase 0 §G): verification must never fetch an arbitrary URL
supplied by a user without checks. Before any request we resolve the
hostname and reject private / loopback / link-local / reserved addresses
(including the cloud metadata address 169.254.169.254), require
http/https, cap redirects (re-validating each hop), cap the response
size, and cap the timeout. The same helper will be reused by the Phase 5
audit worker — with the additional crawl-scope rules from Phase 5.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx

MAX_REDIRECTS = 3
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 10.0

_META_RE = re.compile(
    r'<meta[^>]+name=["\']trustcheckout-verification["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_META_RE_ALT = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']trustcheckout-verification["\']',
    re.IGNORECASE,
)


def _validate_host(hostname: str, port: int) -> None:
    """Resolve ``hostname`` and reject any non-public address. Raises
    ValueError on anything that must not be fetched."""
    if not hostname:
        raise ValueError("URL has no hostname")
    lowered = hostname.lower()
    if lowered in {"localhost", "metadata.google.internal"}:
        raise ValueError(f"Hostname {hostname!r} is not allowed")
    try:
        infos = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ValueError(f"Cannot resolve hostname {hostname!r}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ValueError(f"Hostname {hostname!r} resolves to a non-public address")


async def fetch_url_text(url: str) -> str:
    """Fetch ``url`` with SSRF checks. Returns decoded text (max 2 MiB).
    Raises ValueError / httpx.HTTPError on failure."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        parsed = urlparse(current)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("Only http:// and https:// URLs may be fetched")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        await asyncio.to_thread(_validate_host, parsed.hostname or "", port)
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
            response = await client.get(
                current, headers={"User-Agent": "TrustCheckout-Verifier/0.2"}
            )
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location")
            if not location:
                raise ValueError("Redirect without a Location header")
            current = urljoin(current, location)
            continue
        response.raise_for_status()
        body = response.content
        if len(body) > MAX_BYTES:
            raise ValueError("Response too large")
        return body.decode(response.encoding or "utf-8", errors="replace")
    raise ValueError("Too many redirects")


def _meta_tag_contains(html: str, token: str) -> bool:
    for pattern in (_META_RE, _META_RE_ALT):
        match = pattern.search(html)
        if match and match.group(1).strip() == token:
            return True
    return False


async def verify_meta_tag(website_url: str, token: str) -> tuple[bool, str]:
    """Fetch the site homepage and look for the verification meta tag."""
    try:
        html = await fetch_url_text(website_url)
    except Exception as exc:  # noqa: BLE001 — detail is returned, not raised
        return False, f"Could not fetch homepage: {exc}"
    if _meta_tag_contains(html, token):
        return True, "Verification meta tag found on the homepage"
    return False, "Verification meta tag not found on the homepage"


async def verify_file(website_url: str, token: str) -> tuple[bool, str]:
    """Fetch /.well-known/trustcheckout-verification.txt and compare."""
    parsed = urlparse(website_url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    target = f"{base}/.well-known/trustcheckout-verification.txt"
    try:
        text = await fetch_url_text(target)
    except Exception as exc:  # noqa: BLE001
        return False, f"Could not fetch verification file: {exc}"
    if text.strip() == token:
        return True, "Verification file matches"
    return False, "Verification file content does not match the token"
