import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import autoclip


class CreatorDatabaseTests(unittest.TestCase):
    def test_creator_profiles_and_live_settings_persist_and_cascade_delete(self):
        persisted = {"min_score": 81}

        def load_shared_settings():
            return autoclip.clean_cfg(persisted)

        def save_shared_settings(values):
            persisted.clear()
            persisted.update(values)

        with tempfile.TemporaryDirectory() as folder, patch.multiple(
            autoclip, _data_root=Path(folder),
            load_settings=MagicMock(side_effect=load_shared_settings),
            save_settings=MagicMock(side_effect=save_shared_settings),
            apply_storage_paths=MagicMock(), streamlink_available=MagicMock(return_value=True),
        ):
            core = autoclip.Core()
            core.push = MagicMock()
            first = core.add_creator({"name": "Creator One", "target": "https://twitch.tv/one"})["creator"]["id"]
            second = core.add_creator({"name": "Creator Two", "target": "https://twitch.tv/two"})["creator"]["id"]
            core.save_creator_settings(first, {
                "min_score": 93,
                "color": "Pink",
                "layout": "Fill (crop center)",
                "output_format": "16:9",
                "framing_configured": True,
                "captions_configured": True,
            })
            reloaded = autoclip.Core()
            first_settings = reloaded.get_creator_settings(first)
            second_settings = reloaded.get_creator_settings(second)
            self.assertEqual(reloaded.creators[first]["name"], "Creator One")
            self.assertEqual(first_settings["min_score"], 93)
            self.assertEqual(first_settings["color"], "Pink")
            self.assertEqual(first_settings["layout"], "Fill (crop center)")
            self.assertEqual(first_settings["output_format"], "16:9")
            self.assertEqual(second_settings["layout"], autoclip.DEFAULTS["layout"])
            self.assertEqual(second_settings["output_format"], autoclip.DEFAULTS["output_format"])
            self.assertTrue(first_settings["framing_configured"])
            self.assertTrue(first_settings["captions_configured"])
            self.assertFalse(second_settings["framing_configured"])
            self.assertFalse(second_settings["captions_configured"])
            self.assertEqual(second_settings["min_score"], 93)
            reloaded.push = MagicMock()
            reloaded.remove_creator(first)
            db = sqlite3.connect(Path(folder) / "streamsnip.db")
            try:
                self.assertIsNone(db.execute("SELECT id FROM creators WHERE id=?", (first,)).fetchone())
                self.assertIsNone(db.execute("SELECT creator_id FROM creator_settings WHERE creator_id=?", (first,)).fetchone())
                self.assertIsNotNone(db.execute("SELECT creator_id FROM creator_settings WHERE creator_id=?", (second,)).fetchone())
            finally:
                db.close()

    def test_creator_capture_requires_both_framing_and_caption_setup(self):
        self.assertFalse(autoclip.creator_setup_complete({}))
        self.assertFalse(autoclip.creator_setup_complete({"framing_configured": True}))
        self.assertFalse(autoclip.creator_setup_complete({"captions_configured": True}))
        self.assertTrue(autoclip.creator_setup_complete({
            "framing_configured": True,
            "captions_configured": True,
        }))

    def test_live_capture_is_rejected_until_both_creator_sections_are_saved(self):
        with tempfile.TemporaryDirectory() as folder, patch.multiple(
            autoclip, _data_root=Path(folder),
            load_settings=MagicMock(return_value=autoclip.clean_cfg({})),
            save_settings=MagicMock(), apply_storage_paths=MagicMock(),
            streamlink_available=MagicMock(return_value=True),
        ):
            core = autoclip.Core()
            core.push = MagicMock()
            creator_id = core.add_creator({"name": "Creator", "target": "https://twitch.tv/creator"})["creator"]["id"]
            settings = core.get_creator_settings(creator_id)
            with patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg.exe"):
                with self.assertRaisesRegex(ValueError, "Save framing and captions"):
                    core.start(settings)
            self.assertFalse(core.running)

    def test_open_shared_clips_folder_opens_shared_clip_output(self):
        with tempfile.TemporaryDirectory() as folder:
            expected = Path(folder) / "out"
            with patch.object(autoclip, "_data_root", Path(folder)), \
                 patch.object(autoclip, "OUT", expected), \
                 patch.object(autoclip, "open_folder") as open_folder:
                core = object.__new__(autoclip.Core)
                result = core.open_shared_clips_folder()
                self.assertTrue(expected.is_dir())
                self.assertEqual(result, {"ok": True})
                open_folder.assert_called_once_with(expected)

    def test_legacy_creator_json_is_migrated_and_removed(self):
        with tempfile.TemporaryDirectory() as folder, patch.multiple(
            autoclip, _data_root=Path(folder),
            load_settings=MagicMock(return_value=autoclip.clean_cfg({})),
            apply_storage_paths=MagicMock(),
        ):
            legacy = Path(folder) / "creators.json"
            legacy.write_text(json.dumps([{"id": "old1", "name": "Legacy", "target": "https://twitch.tv/legacy"}]), encoding="utf-8")
            core = autoclip.Core()
            self.assertIn("old1", core.creators)
            self.assertFalse(legacy.exists())
            self.assertTrue((Path(folder) / "streamsnip.db").is_file())


if __name__ == "__main__":
    unittest.main()
