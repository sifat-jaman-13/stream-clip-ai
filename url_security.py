"""DNS-aware, address-pinned HTTP transport for untrusted endpoint URLs.

Every HTTP(S) request (including redirects) resolves its target immediately before
connecting, rejects disallowed address classes, and connects to one of those
checked IPs while retaining the original hostname for TLS verification.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request


_LOCAL_HOSTS = {"localhost", "host.docker.internal"}
_LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".internal")


class SafeURLValidationError(ValueError):
    """Raised when a URL or its resolved destination violates the egress policy."""


def is_explicit_local_host(hostname: str) -> bool:
    host = str(hostname or "").strip().rstrip(".").lower()
    if host in _LOCAL_HOSTS or host.endswith(_LOCAL_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        # Single-label names are commonly Docker Compose service names.
        return bool(host) and "." not in host and ":" not in host
    return bool(address.is_private or address.is_loopback or address.is_link_local)


def _parse_http_url(value: str):
    text = str(value or "").strip()
    try:
        parsed = urllib.parse.urlsplit(text)
        hostname = (parsed.hostname or "").rstrip(".").lower()
        port = parsed.port
    except ValueError as exc:
        raise SafeURLValidationError("The endpoint URL is invalid.") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise SafeURLValidationError("The endpoint must use HTTP or HTTPS.")
    if (
        not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or "%" in hostname
    ):
        raise SafeURLValidationError("The endpoint must not contain credentials, fragments, or an invalid hostname.")
    try:
        hostname = hostname.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise SafeURLValidationError("The endpoint hostname is invalid.") from exc
    return text, parsed, hostname, port or (443 if parsed.scheme.lower() == "https" else 80)


def _resolved_addresses(hostname: str, port: int) -> tuple[str, ...]:
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return (str(literal),)
    try:
        records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SafeURLValidationError("The endpoint hostname could not be resolved.") from exc

    addresses = []
    for record in records:
        raw = str(record[4][0]).split("%", 1)[0]
        try:
            normalized = str(ipaddress.ip_address(raw))
        except ValueError:
            continue
        if normalized not in addresses:
            addresses.append(normalized)
    if not addresses:
        raise SafeURLValidationError("The endpoint hostname returned no usable IP addresses.")
    return tuple(addresses)


def resolve_url_addresses(
    value: str,
    *,
    allow_local_http: bool = False,
    allow_unresolved_local: bool = False,
) -> tuple[str, ...]:
    """Resolve and enforce public-HTTPS or explicitly-local-HTTP destination policy."""
    _text, parsed, hostname, port = _parse_http_url(value)
    scheme = parsed.scheme.lower()
    local_http = scheme == "http" and allow_local_http and is_explicit_local_host(hostname)
    if scheme == "http" and not local_http:
        raise SafeURLValidationError("Remote endpoints must use HTTPS; HTTP is allowed only for local services.")

    try:
        addresses = _resolved_addresses(hostname, port)
    except SafeURLValidationError:
        if local_http and allow_unresolved_local and not _is_ip_literal(hostname):
            return ()
        raise

    parsed_addresses = [ipaddress.ip_address(address) for address in addresses]
    if local_http:
        if any(
            not (address.is_private or address.is_loopback)
            or address.is_multicast
            or address.is_unspecified
            or address.is_reserved
            or address.is_link_local
            for address in parsed_addresses
        ):
            raise SafeURLValidationError(
                "The local provider hostname must resolve only to private or loopback addresses (link-local targets are blocked)."
            )
    elif any(not address.is_global for address in parsed_addresses):
        raise SafeURLValidationError("The endpoint must resolve exclusively to public IP addresses.")
    return addresses


def _is_ip_literal(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return False


def validate_public_https_url(value: str, *, label: str, resolve_dns: bool = True) -> str:
    """Validate an external HTTPS URL and, by default, its current DNS answers."""
    text, parsed, hostname, port = _parse_http_url(value)
    if (
        parsed.scheme.lower() != "https"
        or hostname in _LOCAL_HOSTS
        or hostname.endswith(_LOCAL_SUFFIXES)
        or port not in (None, 443)
    ):
        raise SafeURLValidationError(f"The {label} must be a public HTTPS URL.")
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        raise SafeURLValidationError(f"The {label} must not point to a local or private address.")
    if resolve_dns:
        try:
            resolve_url_addresses(text)
        except SafeURLValidationError as exc:
            raise SafeURLValidationError(
                f"The {label} must resolve exclusively to public IP addresses."
            ) from exc
    return text


def validate_provider_url(value: str) -> str:
    """Validate hosted HTTPS providers and explicitly local HTTP provider endpoints."""
    text, parsed, hostname, _port = _parse_http_url(value)
    scheme = parsed.scheme.lower()
    if scheme == "https":
        if hostname in _LOCAL_HOSTS or hostname.endswith(_LOCAL_SUFFIXES):
            raise SafeURLValidationError("Remote AI provider endpoints must resolve to public HTTPS addresses.")
        try:
            resolve_url_addresses(text)
        except SafeURLValidationError as exc:
            raise SafeURLValidationError(
                "Remote AI provider endpoints must resolve exclusively to public HTTPS addresses."
            ) from exc
        return text
    if scheme == "http":
        if not is_explicit_local_host(hostname):
            raise SafeURLValidationError(
                "Remote AI provider endpoints must use HTTPS; HTTP is allowed only for local, LAN, and Docker services."
            )
        resolve_url_addresses(
            text, allow_local_http=True, allow_unresolved_local=True
        )
        return text
    raise SafeURLValidationError("AI provider endpoint URL is invalid.")


def _connect_pinned(
    *,
    host: str,
    port: int,
    addresses: tuple[str, ...],
    timeout,
    source_address,
    ssl_context=None,
):
    """Connect only to an already-validated IP; preserve host for TLS SNI/cert checks."""
    last_error = None
    for address in addresses:
        raw_socket = None
        try:
            raw_socket = socket.create_connection((address, port), timeout, source_address)
            if ssl_context is None:
                return raw_socket
            server_hostname = host if ssl_context.check_hostname else None
            return ssl_context.wrap_socket(raw_socket, server_hostname=server_hostname)
        except OSError as exc:
            last_error = exc
            if raw_socket is not None:
                try:
                    raw_socket.close()
                except OSError:
                    pass
    if last_error is not None:
        raise last_error
    raise SafeURLValidationError("The endpoint has no validated IP addresses.")


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, *args, pinned_addresses=(), **kwargs):
        self._pinned_addresses = tuple(pinned_addresses)
        super().__init__(host, *args, **kwargs)

    def connect(self):
        if self._tunnel_host:
            raise SafeURLValidationError("Proxy tunnels are not permitted for protected requests.")
        self.sock = _connect_pinned(
            host=self.host,
            port=self.port,
            addresses=self._pinned_addresses,
            timeout=self.timeout,
            source_address=self.source_address,
        )


def _create_secure_ssl_context() -> ssl.SSLContext:
    """Create a certificate-verifying TLS context that cannot negotiate pre-TLS-1.2."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    return context


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, *args, pinned_addresses=(), **kwargs):
        self._pinned_addresses = tuple(pinned_addresses)
        super().__init__(host, *args, **kwargs)

    def connect(self):
        if self._tunnel_host:
            raise SafeURLValidationError("Proxy tunnels are not permitted for protected requests.")
        context = self._context or _create_secure_ssl_context()
        # Also harden any context injected through urllib's HTTPS handler.
        if context.minimum_version < ssl.TLSVersion.TLSv1_2:
            context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
        self.sock = _connect_pinned(
            host=self.host,
            port=self.port,
            addresses=self._pinned_addresses,
            timeout=self.timeout,
            source_address=self.source_address,
            ssl_context=context,
        )


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, *, allow_local_http: bool):
        super().__init__()
        self._allow_local_http = allow_local_http

    def http_open(self, request):
        addresses = resolve_url_addresses(
            request.full_url, allow_local_http=self._allow_local_http
        )
        connection_factory = lambda host, **kwargs: _PinnedHTTPConnection(
            host, pinned_addresses=addresses, **kwargs
        )
        return self.do_open(connection_factory, request)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        addresses = resolve_url_addresses(request.full_url)
        connection_factory = lambda host, **kwargs: _PinnedHTTPSConnection(
            host, pinned_addresses=addresses, **kwargs
        )
        return self.do_open(connection_factory, request)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        try:
            _old_text, old_parsed, old_host, old_port = _parse_http_url(request.full_url)
            _new_text, new_parsed, new_host, new_port = _parse_http_url(new_url)
        except SafeURLValidationError as exc:
            raise SafeURLValidationError("The endpoint attempted an unsafe redirect.") from exc

        old_origin = (old_parsed.scheme.lower(), old_host, old_port)
        new_origin = (new_parsed.scheme.lower(), new_host, new_port)
        if old_origin != new_origin:
            # Do not forward bearer/API credentials or uploaded video bodies to
            # a different origin, even if the redirect destination is public.
            raise SafeURLValidationError("The endpoint attempted a cross-origin redirect.")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def safe_urlopen(request, *, timeout=60, allow_local_http: bool = False):
    """Open an HTTP(S) request with DNS validation and address-pinned connections.

    Redirect destinations are passed through the same handlers and revalidated.
    Environment proxies are intentionally disabled because a proxy would resolve
    the target independently and bypass the address pinning performed here.
    """
    if isinstance(request, str):
        request = urllib.request.Request(request)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _SafeRedirectHandler(),
        _PinnedHTTPHandler(allow_local_http=allow_local_http),
        _PinnedHTTPSHandler(),
    )
    try:
        return opener.open(request, timeout=timeout)
    except SafeURLValidationError:
        raise
    except urllib.error.URLError:
        raise
