import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import autoclip


class ThumbnailPendingTests(unittest.TestCase):
    def test_pending_thumbnail_returns_retryable_202_not_404(self):
        with tempfile.TemporaryDirectory() as temp:
            clip = Path(temp) / "sample_clip_01.mp4"
            clip.write_bytes(b"mp4")
            handler = object.__new__(autoclip.AppRoutes)
            handler.path = "/clip-thumbnails/sample_clip_01.mp4"
            handler.headers = {"Host": "127.0.0.1:5353", "X-Token": autoclip.TOKEN}
            handler._send = Mock(return_value="response")
            with patch.object(autoclip, "find_clip_path", return_value=clip), \
                 patch.object(autoclip, "cached_clip_thumbnail_path", return_value=None), \
                 patch.object(autoclip, "schedule_clip_thumbnail", return_value=False):
                self.assertEqual(handler.do_GET(), "response")
            args = handler._send.call_args.args
            kwargs = handler._send.call_args.kwargs
            self.assertEqual(args[0], 202)
            self.assertEqual(args[1], {"pending": True, "retry_after": 2})
            self.assertEqual(kwargs["extra_headers"]["Retry-After"], "2")


if __name__ == "__main__":
    unittest.main()
