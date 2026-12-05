import unittest
import tempfile
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import autoclip
import desktop_shell


class NativeHostLaunchTests(unittest.TestCase):
    def test_native_host_does_not_open_a_browser_window(self):
        with patch.dict(autoclip.os.environ, {"STREAMSNIP_NATIVE_HOST": "1"}):
            self.assertFalse(autoclip.should_open_browser_window("127.0.0.1"))
            self.assertFalse(autoclip.should_open_browser_window("localhost"))

    def test_regular_loopback_desktop_mode_keeps_browser_window(self):
        with patch.dict(autoclip.os.environ, {}, clear=False):
            autoclip.os.environ.pop("STREAMSNIP_NATIVE_HOST", None)
            self.assertTrue(autoclip.should_open_browser_window("127.0.0.1"))

    def test_non_loopback_bind_never_opens_a_browser_window(self):
        with patch.dict(autoclip.os.environ, {}, clear=False):
            autoclip.os.environ.pop("STREAMSNIP_NATIVE_HOST", None)
            self.assertFalse(autoclip.should_open_browser_window("0.0.0.0"))


    def test_native_shell_exits_if_backend_stops_and_webview_loop_would_linger(self):
        shell = desktop_shell.DesktopShell()
        process = MagicMock()
        process.poll.return_value = 0
        shell.process = process
        window = MagicMock()
        with patch.object(desktop_shell.os, "_exit") as hard_exit:
            shell._watch_backend_exit(window)
        window.destroy.assert_not_called()
        self.assertTrue(shell._closed.is_set())
        hard_exit.assert_called_once_with(0)

    def test_native_shell_requests_backend_shutdown_when_window_is_hung(self):
        shell = desktop_shell.DesktopShell()
        process = MagicMock()
        process.poll.side_effect = [None, None, 0]
        shell.process = process

        with patch.object(shell, "_native_window_is_hung", create=True, side_effect=[True, True]), \
             patch.object(shell, "_request_backend_quit") as request_quit, \
             patch.object(desktop_shell.time, "monotonic", side_effect=[10.0, 13.1]), \
             patch.object(desktop_shell.time, "sleep"), \
             patch.object(desktop_shell.os, "_exit") as hard_exit:
            shell._watch_backend_exit(MagicMock())

        request_quit.assert_called_once_with()
        self.assertTrue(shell._closed.is_set())
        hard_exit.assert_called_once_with(0)

    def test_native_shell_shutdown_bootstraps_a_same_origin_session(self):
        shell = desktop_shell.DesktopShell()
        shell.base_url = "http://127.0.0.1:8765/"

        session_response = MagicMock()
        session_response.read.return_value = b'{"token":"process-token"}'
        session_response.__enter__.return_value = session_response
        quit_response = MagicMock()
        quit_response.__enter__.return_value = quit_response

        with patch.object(desktop_shell.urllib.request, "urlopen", side_effect=[session_response, quit_response]) as urlopen:
            shell._request_backend_quit()

        session_request = urlopen.call_args_list[0].args[0]
        self.assertEqual(session_request.get_header("Sec-fetch-site"), "same-origin")
        quit_request = urlopen.call_args_list[1].args[0]
        self.assertEqual(quit_request.get_header("X-token"), "process-token")


    def test_javascript_api_uses_a_minimal_bridge_not_the_shell_object_graph(self):
        shell = desktop_shell.DesktopShell()
        bridge = desktop_shell.NativeBridge(shell)
        public_methods = [
            name for name in dir(bridge)
            if not name.startswith("_") and callable(getattr(bridge, name))
        ]
        self.assertEqual(public_methods, ["close_window", "get_session_token", "read_clipboard_text"])

    def test_windows_close_event_starts_shutdown_and_allows_close(self):
        shell = desktop_shell.DesktopShell()
        with patch.object(shell, "_request_backend_quit_async") as request_quit:
            self.assertTrue(shell._on_window_closing())
        request_quit.assert_called_once_with()

    def test_native_bridge_requests_backend_shutdown_asynchronously(self):
        shell = desktop_shell.DesktopShell()
        called = threading.Event()
        with patch.object(shell, "_request_backend_quit", side_effect=called.set):
            bridge = desktop_shell.NativeBridge(shell)
            self.assertTrue(bridge.close_window())
            self.assertTrue(called.wait(2))
        self.assertTrue(shell._quit_request_started.is_set())

    def test_backend_quit_request_is_idempotent(self):
        shell = desktop_shell.DesktopShell()
        shell.base_url = "http://127.0.0.1:5353/"
        session = MagicMock()
        session.__enter__.return_value = session
        session.read.return_value = b'{"token":"local-token"}'
        quit_response = MagicMock()
        quit_response.__enter__.return_value = quit_response
        quit_response.read.return_value = b"ok"
        with tempfile.TemporaryDirectory() as root, \
             patch.object(desktop_shell, "LOCAL_ROOT", Path(root)), \
             patch.object(shell, "_log"), \
             patch("desktop_shell.urllib.request.urlopen", side_effect=[session, quit_response]) as urlopen:
            shell._shutdown_marker = Path(root) / "shutdown.requested"
            shell._request_backend_quit()
            shell._request_backend_quit()
        self.assertEqual(urlopen.call_count, 2)
        self.assertTrue(shell._quit_request_sent.is_set())

    def test_native_quit_bridge_closes_window_without_waiting_for_engine_cleanup(self):
        shell = desktop_shell.DesktopShell()
        window = MagicMock()
        shell.window = window

        self.assertTrue(shell.close_window())

        self.assertFalse(shell._closed.is_set())
        window.destroy.assert_not_called()


    def test_duplicate_shell_launch_does_not_start_a_second_app_or_backend(self):
        shell = desktop_shell.DesktopShell()
        with patch.object(shell, "_acquire_single_instance", return_value=False):
            with patch.object(shell, "_start_backend") as start_backend:
                with patch.object(shell, "_log"), patch.object(shell, "_release_single_instance"):
                    self.assertEqual(shell.run(), 0)
        start_backend.assert_not_called()

    def test_backend_close_request_is_consumed_without_destroying_window(self):
        shell = desktop_shell.DesktopShell()
        with tempfile.TemporaryDirectory() as root:
            shell._close_request_marker = Path(root) / "desktop-shell-close.requested"
            shell._close_request_marker.write_text("request", encoding="utf-8")
            window = MagicMock()
            watcher = threading.Thread(target=shell._watch_close_request, args=(window,))
            watcher.start()
            watcher.join(timeout=2)
        self.assertFalse(watcher.is_alive())
        window.destroy.assert_not_called()
        self.assertFalse(shell._closed.is_set())

if __name__ == "__main__":
    unittest.main()
