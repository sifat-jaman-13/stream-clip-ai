import asyncio
import re
import threading
from unittest.mock import patch

import pytest

import ai_highlights
import autoclip
import zernio_poster
from api_server import create_app
from url_security import _connect_pinned, safe_urlopen


class _LegacyHandler:
    def _host_ok(self):
        return True

    def _send(self, code, body):
        import json
        payload = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        return self._send(200, {"legacy": "get"})


async def _request(app, path, headers=None, method="GET"):
    messages = []
    raw_headers = [(b"host", b"127.0.0.1:8765")]
    raw_headers.extend(
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    )
    received = False

    async def receive():
        nonlocal received
        if not received:
            received = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()

    async def send(message):
        messages.append(message)

    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "root_path": "",
            "headers": raw_headers,
            "client": ("127.0.0.1", 50000),
            "server": ("127.0.0.1", 8765),
        },
        receive,
        send,
    )
    start = next(item for item in messages if item["type"] == "http.response.start")
    body = b"".join(
        item.get("body", b"")
        for item in messages
        if item["type"] == "http.response.body"
    )
    response_headers = {
        key.decode("latin-1").lower(): value.decode("latin-1")
        for key, value in start.get("headers", [])
    }
    return start["status"], response_headers, body


def _make_app(clip_path, *, native=True):
    return create_app(
        _LegacyHandler,
        token="test-session-token",
        quit_event=threading.Event(),
        begin_window_lease=lambda *_args: object(),
        end_window_lease=lambda _lease: None,
        find_clip_path=lambda _name: clip_path,
        clip_regex=re.compile(r"[A-Za-z0-9_-]+\.mp4"),
        product_name="StreamSnip Test",
        version="test",
        native_host=native,
        session_bootstrap_secret="native-bootstrap-secret",
    )


def _dns_info(address):
    family = 2 if ":" not in address else 23
    sockaddr = (address, 443) if family == 2 else (address, 443, 0, 0)
    return [(family, 1, 6, "", sockaddr)]


def test_clip_and_thumbnail_routes_require_the_app_session(tmp_path):
    clip = tmp_path / "known_clip.mp4"
    clip.write_bytes(b"video bytes")
    app = _make_app(clip)

    for path in ("/clips/known_clip.mp4", "/clip-thumbnails/known_clip.mp4"):
        status, _headers, _body = asyncio.run(_request(app, path))
        assert status == 403

        status, _headers, _body = asyncio.run(
            _request(app, path, {"X-Token": "test-session-token"})
        )
        assert status == 200


def test_native_session_bootstrap_sets_http_only_cookie_for_media_elements(tmp_path):
    clip = tmp_path / "known_clip.mp4"
    clip.write_bytes(b"video bytes")
    app = _make_app(clip)

    status, headers, _body = asyncio.run(
        _request(app, "/api/session", {"X-StreamSnip-Bootstrap": "native-bootstrap-secret"})
    )

    assert status == 200
    cookie = headers["set-cookie"]
    assert cookie.startswith("streamsnip_session=test-session-token;")
    assert "httponly" in cookie.lower()
    assert "samesite=strict" in cookie.lower()
    assert "path=/" in cookie.lower()

    # A cookie by itself is not enough: same-host, different-port pages
    # produce "same-site", not "same-origin", in browser Fetch Metadata.
    status, _headers, _body = asyncio.run(
        _request(app, "/clips/known_clip.mp4", {"Cookie": cookie.split(";", 1)[0]})
    )
    assert status == 403

    status, _headers, _body = asyncio.run(
        _request(app, "/clips/known_clip.mp4", {
            "Cookie": cookie.split(";", 1)[0], "Sec-Fetch-Site": "same-site"
        })
    )
    assert status == 403

    status, _headers, body = asyncio.run(
        _request(app, "/clips/known_clip.mp4", {
            "Cookie": cookie.split(";", 1)[0], "Sec-Fetch-Site": "same-origin"
        })
    )
    assert status == 200
    assert body == b"video bytes"


def test_zernio_upload_url_rejects_public_looking_hostname_resolving_to_loopback():
    with patch("url_security.socket.getaddrinfo", return_value=_dns_info("127.0.0.1")):
        with pytest.raises(ValueError, match="public"):
            zernio_poster._validated_https_url(
                "https://127.0.0.1.nip.io/upload", label="upload URL"
            )


def test_provider_url_rejects_public_looking_hostname_resolving_to_private_address():
    with patch("url_security.socket.getaddrinfo", return_value=_dns_info("10.0.0.8")):
        with pytest.raises(ai_highlights.AIProviderError, match="public"):
            ai_highlights._validated_provider_url("https://provider.attacker.example/v1")


def test_safe_transport_rejects_private_dns_answer_before_opening_a_socket():
    request = __import__("urllib.request", fromlist=["Request"]).Request(
        "https://provider.attacker.example/v1"
    )
    with (
        patch("url_security.socket.getaddrinfo", return_value=_dns_info("169.254.169.254")),
        patch("url_security.socket.create_connection") as connect,
    ):
        with pytest.raises(ValueError, match="public"):
            safe_urlopen(request, timeout=1)
    connect.assert_not_called()


def test_pinned_transport_connects_to_the_validated_ip_not_the_hostname():
    sentinel = object()
    with patch("url_security.socket.create_connection", return_value=sentinel) as connect:
        result = _connect_pinned(
            host="public.example",
            port=443,
            addresses=("8.8.8.8",),
            timeout=3,
            source_address=None,
        )
    assert result is sentinel
    connect.assert_called_once_with(("8.8.8.8", 443), 3, None)


def test_provider_http_remains_available_for_explicit_local_ollama_hosts():
    assert ai_highlights._validated_provider_url("http://127.0.0.1:11434") == "http://127.0.0.1:11434"
    assert ai_highlights._validated_provider_url("http://ollama:11434") == "http://ollama:11434"


def test_public_https_rejects_mixed_public_and_private_dns_answers():
    with patch(
        "url_security.socket.getaddrinfo",
        return_value=[
            (2, 1, 6, "", ("8.8.8.8", 443)),
            (2, 1, 6, "", ("10.1.2.3", 443)),
        ],
    ):
        with pytest.raises(ValueError, match="public"):
            zernio_poster._validated_https_url(
                "https://mixed.example/upload", label="upload URL"
            )


def test_safe_transport_performs_real_loopback_ollama_http_request():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = b'{"models":["local-model"]}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/api/tags"
        with safe_urlopen(url, timeout=2, allow_local_http=True) as response:
            assert response.read() == b'{"models":["local-model"]}'
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_legacy_route_adapter_requires_session_for_media_and_accepts_cookie():
    unauthorized = object.__new__(autoclip.AppRoutes)
    unauthorized.headers = {"Host": "127.0.0.1:8765"}
    unauthorized.path = "/clips/private_clip.mp4"
    unauthorized.close_connection = False
    unauthorized._send = lambda code, body: (code, body)
    unauthorized._serve_clip = lambda _name: pytest.fail("unauthenticated media must not be served")

    assert unauthorized.do_GET() == (403, {"error": "forbidden"})
    assert unauthorized.close_connection is True

    authorized = object.__new__(autoclip.AppRoutes)
    authorized.headers = {
        "Host": "127.0.0.1:8765",
        "Cookie": "other=value; streamsnip_session=" + autoclip.TOKEN,
        "Sec-Fetch-Site": "same-origin",
    }
    authorized.path = "/clips/private_clip.mp4"
    authorized.close_connection = False
    served = []
    authorized._serve_clip = lambda name: served.append(name) or "served"
    authorized._send = lambda code, body: pytest.fail("authenticated media should reach its handler")

    assert authorized.do_GET() == "served"
    assert served == ["private_clip.mp4"]


def test_dns_rebinding_between_preflight_and_request_is_blocked():
    answers = [
        _dns_info("8.8.8.8"),
        _dns_info("127.0.0.1"),
    ]
    with (
        patch("url_security.socket.getaddrinfo", side_effect=answers),
        patch("url_security.socket.create_connection") as connect,
    ):
        checked = zernio_poster._validated_https_url(
            "https://rebind.example/upload", label="upload URL"
        )
        assert checked == "https://rebind.example/upload"
        with pytest.raises(ValueError, match="public"):
            safe_urlopen(checked, timeout=1)

    connect.assert_not_called()


def test_native_webview_can_exchange_its_bridge_token_for_browser_cookie():
    app = _make_app(None, native=True)
    status, headers, body = asyncio.run(
        _request(app, "/api/session", {"X-Token": "test-session-token"})
    )

    assert status == 200
    cookie = headers["set-cookie"]
    assert cookie.startswith("streamsnip_session=test-session-token;")
    assert "httponly" in cookie.lower()
    assert "samesite=strict" in cookie.lower()


def test_legacy_session_route_sets_cookie_after_token_exchange():
    handler = object.__new__(autoclip.AppRoutes)
    handler.headers = {
        "Host": "127.0.0.1:8765",
        "X-Token": autoclip.TOKEN,
    }
    handler.path = "/api/session"
    handler.close_connection = False
    captured = {}
    handler._send = lambda code, body, **kwargs: captured.update(
        {"code": code, "body": body, **kwargs}
    ) or "sent"

    assert handler.do_GET() == "sent"
    assert captured["code"] == 200
    cookie = captured["extra_headers"]["Set-Cookie"]
    assert cookie.startswith(f"streamsnip_session={autoclip.TOKEN};")
    assert "HttpOnly" in cookie
    assert "SameSite=Strict" in cookie


def test_media_head_requests_are_authenticated_before_route_dispatch(tmp_path):
    clip = tmp_path / "known_clip.mp4"
    clip.write_bytes(b"video bytes")
    app = _make_app(clip)

    status, _headers, _body = asyncio.run(
        _request(app, "/clips/known_clip.mp4", method="HEAD")
    )

    assert status == 403


def test_local_provider_dns_cannot_target_link_local_metadata_addresses():
    with patch("url_security.socket.getaddrinfo", return_value=_dns_info("169.254.169.254")):
        with pytest.raises(ai_highlights.AIProviderError, match="private"):
            ai_highlights._validated_provider_url("http://ollama.local:11434")


def test_safe_transport_rejects_cross_origin_redirects_before_forwarding_credentials():
    import urllib.request
    from url_security import SafeURLValidationError, _SafeRedirectHandler

    request = urllib.request.Request(
        "https://api.example.test/v1/accounts",
        headers={"Authorization": "Bearer test-secret"},
        method="GET",
    )
    handler = _SafeRedirectHandler()

    with pytest.raises(SafeURLValidationError, match="origin"):
        handler.redirect_request(
            request,
            None,
            302,
            "Found",
            {"Location": "https://attacker.example.test/collect"},
            "https://attacker.example.test/collect",
        )


def test_clip_responses_are_never_shared_or_cached(tmp_path):
    clip = tmp_path / "known_clip.mp4"
    clip.write_bytes(b"video bytes")
    app = _make_app(clip)

    status, headers, _body = asyncio.run(
        _request(app, "/clips/known_clip.mp4", {"X-Token": "test-session-token"})
    )

    assert status == 200
    assert headers["cache-control"] == "private, no-store"


def test_thumbnail_responses_are_private_and_not_cached(tmp_path, monkeypatch):
    clip = tmp_path / "known_clip.mp4"
    thumbnail = tmp_path / "known_clip.jpg"
    clip.write_bytes(b"video bytes")
    thumbnail.write_bytes(b"jpeg bytes")

    handler = object.__new__(autoclip.AppRoutes)
    handler.headers = {"Host": "127.0.0.1:8765", "X-Token": autoclip.TOKEN}
    handler.path = "/clip-thumbnails/known_clip.mp4"
    handler.close_connection = False
    captured = {}
    handler._send = lambda code, body, ctype="application/json; charset=utf-8", extra_headers=None: (
        captured.update({"code": code, "body": body, "ctype": ctype, "headers": extra_headers or {}})
        or "sent"
    )
    monkeypatch.setattr(autoclip, "find_clip_path", lambda _name: clip)
    monkeypatch.setattr(autoclip, "cached_clip_thumbnail_path", lambda _clip: thumbnail)

    assert handler.do_GET() == "sent"
    assert captured["code"] == 200
    assert captured["headers"]["Cache-Control"] == "private, no-store"


def test_pinned_https_context_requires_tls_12_and_certificate_validation():
    import ssl
    from url_security import _create_secure_ssl_context

    context = _create_secure_ssl_context()

    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
