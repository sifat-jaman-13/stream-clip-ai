from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_single_react_frontend_and_pywebview_host_are_the_packaged_ui():
    app = (ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
    shell = (ROOT / "desktop_shell.py").read_text(encoding="utf-8")
    installer = (ROOT / "installer" / "StreamSnipAI.iss").read_text(encoding="utf-8")
    assert 'self.base_url + "dashboard/?native=1"' in shell
    assert 'gui="edgechromium"' in shell
    assert r'Source: "..\dashboard\dist\*"' in installer
    assert r'Source: "..\dist\StreamSnipAI\*"' in installer
    assert "StreamSnip.Desktop" not in installer
    assert "odysseus-dark" in app
    assert 'label: "Bundled fonts"' in app


def test_native_shell_is_single_instance_and_uses_shell_owned_close_signal():
    shell = (ROOT / "desktop_shell.py").read_text(encoding="utf-8")
    assert "CreateMutexW" in shell
    assert "SINGLE_INSTANCE_MUTEX" in shell
    assert "STREAMSNIP_NATIVE_HOST" in shell
    assert "window.events.shown" in shell
    assert "NativeShellProfile-v2" in shell
    assert "func=self._on_webview_ready" not in shell
    assert "NativeShellProfile" in shell
    assert "desktop-shell-shutdown.requested" in shell
    assert "desktop-shell-close.requested" in shell
    assert "_watch_close_request" in shell

def test_fastapi_is_the_only_local_http_server_and_the_embedded_html_is_gone():
    app = (ROOT / "autoclip.py").read_text(encoding="utf-8")
    api = (ROOT / "api_server.py").read_text(encoding="utf-8")
    assert "uvicorn.Server" in app
    assert "create_app(" in app
    assert "http.server" not in app
    assert "BaseHTTPRequestHandler" not in app
    assert "HTML = r" not in app
    assert "class ServiceRequestAdapter" in api
    assert "FastAPI(" in api


def test_no_secondary_compiled_desktop_shell_or_facecam_sidecar_remains():
    assert not (ROOT / "desktop").exists()
    assert not (ROOT / "tools" / "FacecamInference").exists()
    build = (ROOT / "build_installer.ps1").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "build-installer.yml").read_text(encoding="utf-8")
    assert "PyInstaller" in build
    assert "dotnet publish" not in build
    assert "setup-dotnet" not in workflow

def test_fastapi_backend_script_invokes_its_main_entry_point():
    app = (ROOT / "autoclip.py").read_text(encoding="utf-8")
    assert 'if __name__ == "__main__":' in app
    assert "\n    main()" in app


def test_help_quick_start_matches_app_wide_ai_and_transcriber_settings():
    app = (ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
    help_page = app.split("function HelpPage", 1)[1].split("function AboutPage", 1)[0]
    assert "Settings &gt; AI provider" in help_page
    assert "Settings &gt; Transcriber model" in help_page
    assert "five location presets" in help_page
    assert "Top, Upper third, Middle, Lower third, and Bottom" in help_page
    assert "In the AI tab" not in help_page
    assert "four location presets" not in help_page


def test_activity_log_download_uses_authenticated_app_session():
    app = (ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
    api = (ROOT / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
    activity_page = app.split("function ActivityPage", 1)[1].split("function ActivityRow", 1)[0]
    assert 'apiDownload("/api/log/download", "streamsnip.log")' in activity_page
    assert 'href="/api/log/download"' not in activity_page
    assert 'headers: { "X-Token": sessionToken }' in api
    assert "refreshSessionToken(token)" in api
