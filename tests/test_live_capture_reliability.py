import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import autoclip


class LiveWaitDiagnosticsTests(unittest.TestCase):
    def make_engine(self):
        engine = object.__new__(autoclip.Engine)
        engine.stop_flag = False
        engine.log = Mock()
        engine.status = Mock()
        return engine

    def test_wait_live_repeats_diagnostics_every_five_failed_checks(self):
        engine = self.make_engine()
        failures = [SimpleNamespace(returncode=1, stderr="HTTP 403 access denied") for _ in range(5)]
        failures.append(SimpleNamespace(returncode=0, stderr=""))
        with patch.object(autoclip, "run", side_effect=failures), \
             patch.object(autoclip.time, "sleep", return_value=None):
            self.assertTrue(engine.wait_live("https://example.invalid/channel"))
        self.assertGreaterEqual(engine.log.call_count, 2)
        self.assertIn("check 5", engine.log.call_args_list[-1].args[0])

    def test_wait_live_reports_definitively_invalid_url_instead_of_silent_loop(self):
        engine = self.make_engine()
        with patch.object(autoclip, "run", return_value=SimpleNamespace(returncode=1, stderr="No plugin can handle URL")):
            with self.assertRaisesRegex(RuntimeError, "check the creator link"):
                engine.wait_live("https://invalid.example/not-a-stream")


if __name__ == "__main__":
    unittest.main()
