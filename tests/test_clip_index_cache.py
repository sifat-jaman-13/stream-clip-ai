import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import autoclip


class ClipIndexCacheTests(unittest.TestCase):
    def test_repeat_state_reads_do_not_rescan_all_clip_files_within_cache_window(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            clip = folder / "sample_clip_01.mp4"
            clip.write_bytes(b"clip")
            with patch.object(autoclip, "_clip_directories", return_value=[("main", "", "", folder)]):
                autoclip.invalidate_clip_cache()
                first = autoclip._clip_index(force=True)
                self.assertEqual([item["name"] for item in first], [clip.name])
                with patch.object(autoclip.os, "scandir", side_effect=AssertionError("unexpected full directory scan")):
                    second = autoclip._clip_index()
                self.assertEqual(second, first)

    def test_review_marker_state_is_cached_in_index_and_invalidated_on_change(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            clip = folder / "sample_clip_02.mp4"
            clip.write_bytes(b"clip")
            with patch.object(autoclip, "_clip_directories", return_value=[("main", "", "", folder)]):
                autoclip.invalidate_clip_cache()
                self.assertFalse(autoclip._clip_index(force=True)[0]["_needs_review"])
                autoclip.set_clip_needs_review(clip, True)
                self.assertTrue(autoclip._clip_index()[0]["_needs_review"])
                autoclip.set_clip_needs_review(clip, False)
                self.assertFalse(autoclip._clip_index()[0]["_needs_review"])


if __name__ == "__main__":
    unittest.main()
