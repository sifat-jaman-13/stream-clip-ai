from pathlib import Path
import unittest


class NativeQuitUIContractTests(unittest.TestCase):
    def test_quit_action_does_not_open_a_blocking_confirmation(self):
        app = Path(__file__).resolve().parents[1] / "dashboard" / "src" / "App.tsx"
        source = app.read_text(encoding="utf-8")
        start = source.index("const requestQuit = useCallback")
        end = source.index("const openBulkPublishing", start)
        handler = source[start:end]
        self.assertNotIn("window.confirm", handler)
        self.assertIn("window.pywebview?.api?.close_window", handler)


if __name__ == "__main__":
    unittest.main()
