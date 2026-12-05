from __future__ import annotations

import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

READY_URL = re.compile(r"https?://127\.0\.0\.1:(\d+)/")
APP_NAME = "StreamSnip AI"
LOCAL_ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
CONFIG_FILE = LOCAL_ROOT / "desktop-shell.json"
STARTUP_TIMEOUT = 180
SHUTDOWN_TIMEOUT = 12
SINGLE_INSTANCE_MUTEX = r"Local\StreamSnipAI.DesktopShell"


class NativeBridge:
    """Expose only deliberate, safe methods to the WebView2 document.

    Passing DesktopShell itself makes pywebview recursively inspect the shell's
    process, window and event objects while building the JS bridge.
    """

    def __init__(self, shell: "DesktopShell") -> None:
        self._shell = shell

    def get_session_token(self) -> str:
        """Return the backend session token through the private native bridge."""
        return self._shell._get_session_token()

    def read_clipboard_text(self) -> str:
        """Read plain text from the Windows clipboard for the explicit Paste action."""
        if os.name != "nt":
            raise RuntimeError("Native clipboard access is only available on Windows.")
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.OpenClipboard.restype = wintypes.BOOL
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = wintypes.BOOL
        user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
        user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
        user32.GetClipboardData.argtypes = [wintypes.UINT]
        user32.GetClipboardData.restype = wintypes.HANDLE
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalUnlock.restype = wintypes.BOOL

        if not user32.OpenClipboard(None):
            raise RuntimeError("Windows clipboard is busy. Try Paste again.")
        try:
            if not user32.IsClipboardFormatAvailable(13):  # CF_UNICODETEXT
                return ""
            handle = user32.GetClipboardData(13)
            if not handle:
                raise RuntimeError("Clipboard does not contain readable text.")
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                raise RuntimeError("Could not access clipboard text.")
            try:
                return ctypes.wstring_at(pointer)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def close_window(self) -> bool:
        # Do not destroy a WebView2 window from its own bridge callback. Ask the
        # backend to stop; the shell's process watcher owns final teardown.
        self._shell._request_backend_quit_async()
        return True


class DesktopShell:
    """Small pywebview shell for the one local FastAPI + React application."""

    def __init__(self) -> None:
        self.process: subprocess.Popen[str] | None = None
        self.base_url = ""
        self._session_bootstrap_secret = secrets.token_urlsafe(32)
        self._session_token = ""
        self._session_token_lock = threading.Lock()
        self._output: queue.Queue[str] = queue.Queue()
        self._closed = threading.Event()
        self._quit_request_started = threading.Event()
        self._quit_request_sent = threading.Event()
        self._quit_request_lock = threading.Lock()
        self.window = None
        self._mutex_handle = None
        self._shutdown_marker = LOCAL_ROOT / "desktop-shell-shutdown.requested"
        self._close_request_marker = LOCAL_ROOT / "desktop-shell-close.requested"

    @staticmethod
    def _log(message: str) -> None:
        try:
            LOCAL_ROOT.mkdir(parents=True, exist_ok=True)
            with (LOCAL_ROOT / "desktop-shell.log").open("a", encoding="utf-8") as stream:
                stream.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
        except OSError:
            pass

    @staticmethod
    def _activate_existing_window() -> bool:
        if os.name != "nt":
            return False
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            found = []
            def visit(hwnd, _):
                if not user32.IsWindowVisible(hwnd):
                    return True
                title = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, title, len(title))
                if title.value == APP_NAME:
                    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                    user32.SetForegroundWindow(hwnd)
                    found.append(True)
                    return False
                return True
            callback = callback_type(visit)
            user32.EnumWindows(callback, 0)
            return bool(found)
        except (OSError, AttributeError, TypeError, ValueError):
            return False

    def _acquire_single_instance(self) -> bool:
        if os.name != "nt":
            return True
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.CreateMutexW(None, True, SINGLE_INSTANCE_MUTEX)
        if not handle:
            raise OSError(ctypes.get_last_error(), "Could not create StreamSnip single-instance mutex")
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            self._activate_existing_window()
            return False
        self._mutex_handle = handle
        return True

    def _release_single_instance(self) -> None:
        handle, self._mutex_handle = self._mutex_handle, None
        if handle and os.name == "nt":
            try:
                import ctypes
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.ReleaseMutex.argtypes = [ctypes.c_void_p]
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                kernel32.ReleaseMutex(handle)
                kernel32.CloseHandle(handle)
            except (OSError, AttributeError, TypeError):
                pass

    def close_window(self) -> bool:
        """Acknowledge the bridge call; let backend exit own native teardown.

        Calling pywebview's destroy() from its JavaScript bridge callback can
        deadlock WebView2 while that callback is still being marshalled. The
        backend has already accepted /api/quit; its process exit watcher closes
        this shell once cleanup is complete.
        """
        return self.window is not None

    @staticmethod
    def _message(title: str, message: str, *, error: bool = True) -> None:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10 if error else 0x40)
        except Exception:
            sys.stderr.write(f"{title}: {message}\n")

    @staticmethod
    def _read_config() -> dict[str, str]:
        if not CONFIG_FILE.is_file():
            raise RuntimeError(
                "The StreamSnip processing runtime is not configured yet.\n\n"
                "Run the StreamSnip AI installer again and choose Repair."
            )
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Could not read the local engine configuration: {exc}") from exc
        if not isinstance(raw, dict):
            raise RuntimeError("The local engine configuration is invalid.")

        config = {str(key): str(value) for key, value in raw.items() if value}
        source = Path(config.get("source_root", "")).resolve()
        python = Path(config.get("python_executable", "")).resolve()
        data = Path(config.get("data_root", str(LOCAL_ROOT / "Library"))).resolve()
        if not (source / "autoclip.py").is_file():
            raise RuntimeError(f"The StreamSnip engine files are missing: {source}")
        if not python.is_file():
            raise RuntimeError(f"The configured Python runtime is missing: {python}")
        data.mkdir(parents=True, exist_ok=True)
        config["source_root"] = str(source)
        config["python_executable"] = str(python)
        config["data_root"] = str(data)
        return config

    def _start_backend(self, config: dict[str, str]) -> None:
        environment = os.environ.copy()
        environment.update({
            "STREAMSNIP_NATIVE_HOST": "1",
            "STREAMSNIP_SESSION_BOOTSTRAP_SECRET": self._session_bootstrap_secret,
            "STREAMSNIP_BIND_HOST": "127.0.0.1",
            "STREAMSNIP_PORT": "0",
            "STREAMSNIP_DATA_DIR": config["data_root"],
            "PYTHONUTF8": "1",
        })
        self._log(f"Starting backend from {config['source_root']} with data root {config['data_root']}")
        ffmpeg = config.get("ffmpeg_executable", "")
        if ffmpeg and Path(ffmpeg).is_file():
            ffmpeg = str(Path(ffmpeg).resolve())
            environment["STREAMSNIP_FFMPEG_PATH"] = ffmpeg
            environment["PATH"] = str(Path(ffmpeg).parent) + os.pathsep + environment.get("PATH", "")

        for marker in (self._shutdown_marker, self._close_request_marker):
            try:
                marker.unlink(missing_ok=True)
            except OSError:
                pass
        self.process = subprocess.Popen(
            [config["python_executable"], "-u", str(Path(config["source_root"]) / "autoclip.py")],
            cwd=config["source_root"],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        def pump_output() -> None:
            assert self.process is not None and self.process.stdout is not None
            for line in self.process.stdout:
                self._output.put(line.rstrip())

        self._log(f"Backend process started: pid={self.process.pid}; native-host=1; external-browser=disabled")
        threading.Thread(target=pump_output, name="streamsnip-engine-output", daemon=True).start()

    def _wait_for_backend(self) -> str:
        assert self.process is not None
        deadline = time.monotonic() + STARTUP_TIMEOUT
        output_tail: list[str] = []
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                while True:
                    try:
                        output_tail.append(self._output.get_nowait())
                    except queue.Empty:
                        break
                detail = "\n".join(output_tail[-16:])
                raise RuntimeError(
                    f"The StreamSnip engine exited during startup (code {self.process.returncode}).\n\n{detail}"
                )
            try:
                line = self._output.get(timeout=0.2)
            except queue.Empty:
                continue
            output_tail.append(line)
            output_tail = output_tail[-24:]
            match = READY_URL.search(line)
            if match:
                self.base_url = f"http://127.0.0.1:{match.group(1)}/"
                self._wait_for_health(deadline)
                self._log(f"Backend healthy at {self.base_url}")
                return self.base_url
        raise TimeoutError(
            f"The StreamSnip engine did not report a ready URL within {STARTUP_TIMEOUT} seconds.\n\n"
            + "\n".join(output_tail[-12:])
        )

    def _wait_for_health(self, deadline: float) -> None:
        last_error = ""
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(self.base_url + "api/health", timeout=2) as response:  # nosec B310
                    payload = json.loads(response.read().decode("utf-8"))
                if response.status == 200 and payload.get("status") == "ok":
                    return
            except (OSError, ValueError, urllib.error.URLError) as exc:
                last_error = str(exc)
            time.sleep(0.2)
        raise RuntimeError("The local FastAPI service did not become healthy. " + last_error)

    def _get_session_token(self) -> str:
        """Bootstrap the API token only through this native process's private secret."""
        if self._session_token:
            return self._session_token
        with self._session_token_lock:
            if self._session_token:
                return self._session_token
            if not self.base_url:
                raise RuntimeError("The local backend is not ready for session bootstrap.")
            request = urllib.request.Request(
                self.base_url + "api/session",
                headers={
                    "X-StreamSnip-Bootstrap": self._session_bootstrap_secret,
                    "Sec-Fetch-Site": "same-origin",
                },
            )
            with urllib.request.urlopen(request, timeout=3) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
            token = str(payload.get("token", "")).strip()
            if not token:
                raise RuntimeError("The local backend returned an empty session token.")
            self._session_token = token
            return token

    def _request_backend_quit_async(self) -> None:
        """Start graceful engine shutdown without blocking WebView2's UI thread."""
        if self._quit_request_started.is_set():
            return
        self._quit_request_started.set()
        threading.Thread(
            target=self._request_backend_quit,
            name="streamsnip-backend-quit",
            daemon=True,
        ).start()

    def _on_window_closing(self, *_args) -> bool:
        """Stop the backend immediately when the user closes the native window."""
        self._request_backend_quit_async()
        return True

    def _request_backend_quit(self) -> None:
        if not self.base_url:
            return
        with self._quit_request_lock:
            if self._quit_request_sent.is_set():
                return
            self._log("Requesting graceful backend shutdown")
            try:
                LOCAL_ROOT.mkdir(parents=True, exist_ok=True)
                self._shutdown_marker.write_text(str(os.getpid()), encoding="utf-8")
            except OSError as exc:
                self._log(f"Could not write shutdown marker: {exc}")
            try:
                # Native shell must bootstrap the same-origin API token before
                # issuing the authenticated local Quit request.
                session_request = urllib.request.Request(
                    self.base_url + "api/session",
                    headers={
                        "Sec-Fetch-Site": "same-origin",
                        "X-StreamSnip-Bootstrap": self._session_bootstrap_secret,
                    },
                )
                with urllib.request.urlopen(session_request, timeout=2) as response:  # nosec B310
                    token = json.loads(response.read().decode("utf-8")).get("token", "")
                if not token:
                    return
                request = urllib.request.Request(
                    self.base_url + "api/quit",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "X-Token": str(token)},
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=3) as response:  # nosec B310
                    response.read()
                self._quit_request_sent.set()
            except (OSError, ValueError, urllib.error.URLError) as exc:
                # React Quit may already have stopped the backend; if not, the
                # bounded stop path can safely retry once.
                self._log(f"Backend quit request ended: {exc}")

    def _stop_backend(self) -> None:
        process = self.process
        if process is None or process.poll() is not None:
            return
        self._request_backend_quit()
        try:
            process.wait(timeout=SHUTDOWN_TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    check=False,
                    capture_output=True,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._log(f"Backend process did not exit after forced tree stop: pid={process.pid}")
        self._log("Backend shutdown finished")

    def _on_webview_ready(self) -> None:
        """Run on pywebview's UI callback after the dashboard document loads."""
        self._log("WebView2 dashboard loaded")

    def _watch_close_request(self, window) -> None:
        """Destroy the pywebview window when the engine requests native close."""
        while not self._closed.wait(0.1):
            if not self._close_request_marker.is_file():
                continue
            try:
                self._close_request_marker.unlink(missing_ok=True)
            except OSError:
                pass
            self._log("Backend close request received; waiting for backend shutdown")
            return

    @staticmethod
    def _native_window_is_hung() -> bool:
        """Detect this process's visible WebView2 window without relying on its title lookup."""
        if os.name != "nt":
            return False
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
            user32.EnumWindows.restype = wintypes.BOOL
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            user32.IsHungAppWindow.argtypes = [wintypes.HWND]
            hung = []

            def visit(hwnd, _):
                if not user32.IsWindowVisible(hwnd):
                    return True
                owner = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value != os.getpid():
                    return True
                hung.append(bool(user32.IsHungAppWindow(hwnd)))
                if hung[-1]:
                    return False
                return True

            user32.EnumWindows(callback_type(visit), 0)
            return any(hung)
        except (OSError, AttributeError, TypeError, ValueError):
            return False

    def _watch_backend_exit(self, window) -> None:
        """Stop the engine if Windows reports the native UI has become unresponsive.

        WM_CLOSE can deadlock inside WebView2.  Never marshal destroy() back to
        that UI thread: detect the hung window from this watcher, request the
        backend's bounded cleanup, then let process exit tear down the shell.
        """
        assert self.process is not None
        hung_since = None
        while self.process.poll() is None:
            if self._native_window_is_hung():
                if hung_since is None:
                    hung_since = time.monotonic()
                elif time.monotonic() - hung_since >= 2.0:
                    self._log("Native window is unresponsive; requesting engine shutdown")
                    self._request_backend_quit_async()
                    try:
                        self.process.wait(timeout=SHUTDOWN_TIMEOUT)
                    except subprocess.TimeoutExpired:
                        self._log("Engine did not stop after hung-window shutdown; terminating its process tree")
                        try:
                            subprocess.run(
                                ["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                                check=False, capture_output=True, timeout=5,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                            )
                        except (OSError, subprocess.TimeoutExpired):
                            self.process.kill()
                        try:
                            self.process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            self._log("Engine process did not exit after the final process-tree stop")
                    break
            else:
                hung_since = None
            time.sleep(0.25)
        if self.process.poll() is not None:
            self._log(f"Backend exited (code={self.process.returncode}); terminating native shell")
            self._closed.set()
            for marker in (self._shutdown_marker, self._close_request_marker):
                try:
                    marker.unlink(missing_ok=True)
                except OSError:
                    pass
            os._exit(0)

    def run(self) -> int:
        try:
            if not self._acquire_single_instance():
                self._log("Duplicate launch blocked; existing StreamSnip window activated")
                return 0
            self._log("Native shell launch accepted")
            config = self._read_config()
            self._start_backend(config)
            self._wait_for_backend()

            import webview

            window = webview.create_window(
                APP_NAME,
                self.base_url + "dashboard/?native=1",
                width=1440,
                height=960,
                min_size=(980, 660),
                background_color="#0F0F0F",
                text_select=True,
                js_api=NativeBridge(self),
            )
            self.window = window
            window.events.loaded += lambda: self._log("WebView2 dashboard loaded")
            window.events.closing += self._on_window_closing
            window.events.shown += lambda: self._log("Native WebView2 window shown")
            window.events.closed += lambda: (self._closed.set(), self._log("Native window closed"))

            threading.Thread(
                target=self._watch_backend_exit,
                args=(window,),
                name="streamsnip-shell-lifecycle",
                daemon=True,
            ).start()
            threading.Thread(
                target=self._watch_close_request,
                args=(window,),
                name="streamsnip-shell-close-request",
                daemon=True,
            ).start()
            # The backend is explicitly marked native-host, so it never launches
            # a second browser window. WebView2 is the app's one native UI.
            self._log("Starting one native WebView2 window; no external browser")
            webview.start(
                gui="edgechromium",
                debug=False,
                private_mode=False,
                storage_path=str(LOCAL_ROOT / "WebView2" / "NativeShellProfile-v2"),
            )
            self._log("Native UI loop returned; requesting backend shutdown")
            self._request_backend_quit()
            return 0
        except Exception as exc:
            self._log(f"Startup/runtime failure: {type(exc).__name__}: {exc}")
            self._message(APP_NAME + " could not start", str(exc))
            return 1
        finally:
            self._stop_backend()
            self._release_single_instance()
            for marker in (self._shutdown_marker, self._close_request_marker):
                try:
                    marker.unlink(missing_ok=True)
                except OSError:
                    pass
            self._log("Native shell shutdown complete")


def main() -> int:
    return DesktopShell().run()


if __name__ == "__main__":
    raise SystemExit(main())
