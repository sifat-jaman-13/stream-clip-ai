import unittest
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
        window.destroy.assert_called_once_with()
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


    def test_native_quit_bridge_closes_window_without_waiting_for_engine_cleanup(self):
        shell = desktop_shell.DesktopShell()
        window = MagicMock()
        shell.window = window

        self.assertTrue(shell.close_window())

        window.destroy.assert_called_once_with()
        self.assertTrue(shell._closed.is_set())


if __name__ == "__main__":
    unittest.main()
