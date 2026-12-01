"""SSRF protection + URL validation for website verification (Phase 2).

Written fresh for TrustCheckout (not copied from any other codebase).
Rules, per API_CONTRACT_PHASE2.md and the Master Prompt security
section:

- Only http/https, no credentials in the URL, ports 80/443 only
  (or the scheme default).
- Hostnames are resolved with ``socket.getaddrinfo`` and EVERY
  resolved address is checked; a single bad address rejects the URL.
  Rejected: private, loopback, link-local, reserved, multicast,
  unspecified addresses, plus the cloud-metadata ranges
  169.254.0.0/16 and 100.64.0.0/10.
- ``localhost`` and ``*.local`` hostnames are rejected without DNS.
- Fetches: timeout 10 s, at most 3 redirects (each redirect URL is
  validated the same way), at most 1 MB of body. No crawling — the
  fetch retrieves exactly one URL (the homepage, or the well-known
  file) and nothing else.

Two validation levels exist on purpose:

- ``validate_website_url`` — used at website CREATION. It rejects
  localhost / private-IP literals / bad schemes WITHOUT doing a DNS
  lookup, so creating a website never depends on the resolver and
  never blocks on DNS. Full DNS-based SSRF validation happens at
  verification time, when a fetch actually occurs.
- ``validate_url_for_fetch`` — used before every fetch (including
  every redirect). It DOES resolve DNS and reject private targets.
"""

import ipaddress
import socket
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

MAX_REDIRECTS = 3
FETCH_TIMEOUT_SECONDS = 10.0
MAX_CONTENT_BYTES = 1_000_000
ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {80, 443}

BLOCKED_NETWORKS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),  # link-local + cloud metadata
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT / shared address space
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fc00::/7"),  # unique-local (IPv6 private)
]


class SSRFError(ValueError):
    """URL is not safe to fetch (blocked target)."""


class FetchError(ValueError):
    """URL passed validation but could not be fetched."""


def is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return True
    return any(ip in network for network in BLOCKED_NETWORKS)


def _reject_local_hostname(host: str) -> None:
    lowered = host.lower().rstrip(".")
    if lowered in {"localhost", "ip6-localhost", "ip6-loopback"} or lowered.endswith(".local"):
        raise SSRFError(f"Host '{host}' is not allowed")


def validate_url_for_fetch(url: str) -> str:
    """Full SSRF validation for a URL about to be fetched.

    Resolves the hostname and rejects private/loopback/link-local/
    reserved/metadata targets. Returns the URL unchanged on success.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise SSRFError("Only http and https URLs are allowed")
    if parsed.username or parsed.password:
        raise SSRFError("URLs with credentials are not allowed")
    host = parsed.hostname
    if not host:
        raise SSRFError("URL has no host")
    _reject_local_hostname(host)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise SSRFError("Only ports 80 and 443 are allowed")
    # IP literal: check directly, no DNS needed.
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if is_blocked_ip(ip):
            raise SSRFError(f"Host '{host}' resolves to a blocked address")
        return url
    # Hostname: resolve and check EVERY address.
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise FetchError(f"Could not resolve host '{host}': {exc}") from exc
    if not infos:
        raise FetchError(f"Could not resolve host '{host}'")
    for info in infos:
        addr = info[4][0]
        try:
            resolved = ipaddress.ip_address(addr)
        except ValueError as exc:
            raise SSRFError(f"Host '{host}' resolved to an invalid address") from exc
        if is_blocked_ip(resolved):
            raise SSRFError(f"Host '{host}' resolves to a blocked address ({addr})")
    return url


def validate_website_url(url: str) -> str:
    """Lightweight validation for website CREATION (no DNS lookup).

    Rejects bad schemes, credentials, localhost / ``*.local`` and
    private/loopback IP literals. DNS-based checks run at verification
    fetch time (``validate_url_for_fetch``).
    """
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise SSRFError("Only http and https URLs are allowed")
    if parsed.username or parsed.password:
        raise SSRFError("URLs with credentials are not allowed")
    host = parsed.hostname
    if not host:
        raise SSRFError("URL has no host")
    _reject_local_hostname(host)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise SSRFError("Only ports 80 and 443 are allowed")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and is_blocked_ip(ip):
        raise SSRFError(f"Host '{host}' is a private or loopback address")
    return url


def normalize_url(url: str) -> str:
    """Normalise a website URL: lowercase host, drop default port and
    fragment, strip a single trailing slash from the path."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if (parsed.scheme == "http" and port == 80) or (parsed.scheme == "https" and port == 443):
        port = None
    netloc = host if port is None else f"{host}:{port}"
    path = parsed.path.rstrip("/") or ""
    normalized = parsed._replace(netloc=netloc, path=path, fragment="").geturl()
    return normalized


def extract_domain(url: str) -> str:
    """Normalised domain (lowercase host) of a URL."""
    return (urlparse(url).hostname or "").lower()


def fetch_url_content(url: str) -> str:
    """Fetch one URL with SSRF validation on the URL and every redirect.

    Returns the response body as text. Raises SSRFError for blocked
    targets and FetchError for network / HTTP / size failures.
    """
    current = validate_url_for_fetch(url)
    with httpx.Client(timeout=FETCH_TIMEOUT_SECONDS, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                with client.stream("GET", current, headers={"User-Agent": "TrustCheckout/0.2 verification"}) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise FetchError("Redirect without a Location header")
                        # Resolve relative redirects against the current URL.
                        current = httpx.URL(current).join(location)
                        validate_url_for_fetch(str(current))
                        continue
                    if resp.status_code != 200:
                        raise FetchError(f"Unexpected HTTP status {resp.status_code}")
                    size = 0
                    chunks: list[bytes] = []
                    for chunk in resp.iter_bytes():
                        size += len(chunk)
                        if size > MAX_CONTENT_BYTES:
                            raise FetchError("Response exceeds the 1 MB limit")
                        chunks.append(chunk)
                    return b"".join(chunks).decode(resp.charset or "utf-8", errors="replace")
            except (SSRFError, FetchError):
                raise
            except httpx.HTTPError as exc:
                raise FetchError(f"Request failed: {exc}") from exc
    raise FetchError(f"Too many redirects (max {MAX_REDIRECTS})")


class _MetaTagParser(HTMLParser):
    """Finds <meta name="trustcheckout-verification" content="...">."""

    def __init__(self) -> None:
        super().__init__()
        self.token: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "meta" or self.token is not None:
            return
        data = {k.lower(): v for k, v in attrs if v is not None}
        if data.get("name") == "trustcheckout-verification" and data.get("content"):
            self.token = data["content"]


def extract_meta_verification_token(html: str) -> str | None:
    parser = _MetaTagParser()
    try:
        parser.feed(html)
    except Exception:  # noqa: BLE001 - malformed HTML must not break verification
        return None
    return parser.token


def meta_tag_matches(html: str, token: str) -> bool:
    found = extract_meta_verification_token(html)
    return found is not None and found.strip() == token.strip()


def well_known_file_matches(body: str, token: str) -> bool:
    return body.strip() == token.strip()


# Backwards-friendly alias (the contract calls the file check "well-known").
WELL_KNOWN_PATH = "/.well-known/trustcheckout-verification.txt"
META_TAG_NAME = "trustcheckout-verification"
