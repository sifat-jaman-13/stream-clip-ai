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
    themes = (ROOT / "dashboard" / "src" / "theme.ts").read_text(encoding="utf-8")
    assert "resolveThemeId, themes, type ThemeId" in app
    assert 'id: "odysseus-dark"' in themes
    assert 'id: "odysseus-paper"' in themes
    assert themes.count('id: "') == 12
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


def test_ai_setup_owns_shared_ai_and_transcriber_configuration_and_help_matches():
    app = (ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
    help_page = app.split("function HelpPage", 1)[1].split("function AboutPage", 1)[0]
    live_page = app.split("function LivePage", 1)[1].split("function ToolRow", 1)[0]
    ai_setup_page = app.split("function AISetupPage", 1)[1].split("function AISettings", 1)[0]
    user_guide = (ROOT / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    for tab in (
        'id: "capture", label: "Capture"',
        'id: "framing", label: "Framing"',
        'id: "captions", label: "Captions"',
    ):
        assert tab in live_page

    assert 'id: "ai-setup", label: "AI Setup"' in app
    assert '<AISettings workspace={workspace} />' in ai_setup_page
    assert '<SpeechSettings workspace={workspace} />' in ai_setup_page
    assert '<AISettings workspace={workspace} />' not in live_page
    assert '<SpeechSettings workspace={workspace} />' not in live_page
    assert "AI Setup" in help_page
    assert "Live Studio &gt; AI provider" not in help_page
    assert "Live Studio &gt; Transcription" not in help_page
    assert "AI Setup" in user_guide
    assert "AI Setup" in readme
    assert "Live Studio > AI provider" not in user_guide
    assert "Live Studio > Transcription" not in user_guide
    assert "Live Studio > AI provider" not in readme
    assert "Live Studio > Transcription" not in readme

    assert "five location presets" in help_page
    assert "Top, Upper third, Middle, Lower third, and Bottom" in help_page
    assert "four location presets" not in help_page


def test_activity_log_download_uses_authenticated_app_session():
    app = (ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
    api = (ROOT / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
    activity_page = app.split("function ActivityPage", 1)[1].split("function ActivityRow", 1)[0]
    assert 'apiDownload("/api/log/download", "streamsnip.log")' in activity_page
    assert 'href="/api/log/download"' not in activity_page
    assert 'headers: { "X-Token": sessionToken }' in api
    assert "refreshSessionToken(token)" in api


def test_activity_log_copy_and_clear_controls_are_authenticated_and_confirmed():
    app = (ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
    api = (ROOT / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
    workspace = (ROOT / "dashboard" / "src" / "workspace.ts").read_text(encoding="utf-8")
    activity_page = app.split("function ActivityPage", 1)[1].split("function ActivityRow", 1)[0]
    assert "Copy log" in activity_page
    assert "apiGetText(\"/api/log/download\")" in activity_page
    assert "Clear logs" in activity_page
    assert "window.confirm(" in activity_page
    assert 'workspace.clearLogs()' in activity_page
    assert '"/api/log/clear"' in workspace
    assert '"/api/log/clear"' in api
    assert "navigator.clipboard.writeText(value)" in activity_page
