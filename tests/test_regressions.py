import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import autoclip
import json
import ai_highlights
import post_metadata
from zernio_poster import ZernioPublisher


class RegressionTests(unittest.TestCase):
    def test_delete_clip_batch_continues_after_a_locked_file(self):
        calls = []

        def delete_media(name, preserve_delivery_history=False, remove_delivery_history=False):
            calls.append((name, preserve_delivery_history, remove_delivery_history))
            if name == "locked.mp4":
                raise RuntimeError("file is in use")

        with patch.object(autoclip, "delete_clip_local_media", side_effect=delete_media):
            result = autoclip.delete_clip_batch(
                ["first.mp4", "locked.mp4", "last.mp4"],
                preserve_history_names={"last.mp4"},
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["deleted_names"], ["first.mp4", "last.mp4"])
        self.assertEqual(result["failed"], [{"name": "locked.mp4", "error": "file is in use"}])
        self.assertEqual(result["history_preserved_names"], ["last.mp4"])
        self.assertEqual(calls, [
            ("first.mp4", False, False),
            ("locked.mp4", False, False),
            ("last.mp4", True, False),
        ])

    def test_file_lock_activity_action_never_offers_to_stop_streamsnip_itself(self):
        with tempfile.TemporaryDirectory() as directory:
            clip = Path(directory) / "sample.mp4"
            owner = {"pid": autoclip.os.getpid(), "name": "python.exe", "path": "python.exe"}
            with patch.object(autoclip, "windows_file_lock_owners", return_value=[owner]):
                details = autoclip.describe_file_lock(clip, PermissionError("file in use"))

        self.assertEqual(details["file_lock"]["file"], "sample.mp4")
        self.assertIsNone(details["file_lock"]["pid"])
        self.assertFalse(details["file_lock"]["can_stop"])
        self.assertIn("do not stop the app process", details["message"])

    def test_file_lock_activity_action_identifies_an_external_process(self):
        with tempfile.TemporaryDirectory() as directory:
            clip = Path(directory) / "sample.mp4"
            external_pid = autoclip.os.getpid() + 1000
            owner = {"pid": external_pid, "name": "vlc.exe", "path": "vlc.exe"}
            with patch.object(autoclip, "windows_file_lock_owners", return_value=[owner]):
                details = autoclip.describe_file_lock(clip, PermissionError("file in use"))

        self.assertEqual(details["file_lock"]["file"], "sample.mp4")
        self.assertEqual(details["file_lock"]["pid"], external_pid)
        self.assertTrue(details["file_lock"]["can_stop"])
        self.assertIn("Close locking app in Activity", details["message"])

    def test_live_studio_auto_publish_resolves_creator_clip_path(self):
        with tempfile.TemporaryDirectory() as directory:
            clip = Path(directory) / "creators" / "ohnepixel" / "live" / "clips" / "creator-clip.mp4"
            clip.parent.mkdir(parents=True)
            clip.write_bytes(b"rendered creator clip")
            core = object.__new__(autoclip.Core)
            core.lock = threading.RLock()
            core.session = {"clips": 0}
            core.push = MagicMock()
            core._submit_clip_if_approved = MagicMock()
            with patch.object(autoclip, "find_clip_path", return_value=clip) as find_clip:
                core.emit("clip", clip.name)
            find_clip.assert_called_once_with(clip.name)
            core._submit_clip_if_approved.assert_called_once_with(clip)

    def test_live_studio_auto_publish_skips_unresolved_clip_path(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.session = {"clips": 0}
        core.push = MagicMock()
        core._submit_clip_if_approved = MagicMock()
        with patch.object(autoclip, "find_clip_path", return_value=None) as find_clip:
            core.emit("clip", "missing-clip.mp4")
        find_clip.assert_called_once_with("missing-clip.mp4")
        core._submit_clip_if_approved.assert_not_called()
        self.assertTrue(any(
            "could not be resolved" in call.args[0].lower()
            for call in core.push.call_args_list
        ))

    def test_clip_post_copy_splits_title_and_description(self):
        title, description = autoclip.split_clip_post_copy(
            "The clutch save surprised everyone\n\nWhat a finish!\n\n#gaming #shorts"
        )
        self.assertEqual(title, "The clutch save surprised everyone")
        self.assertEqual(description, "What a finish!\n\n#gaming #shorts")

    def test_clip_post_copy_handles_missing_description(self):
        self.assertEqual(autoclip.split_clip_post_copy("Just a title"), ("Just a title", ""))
        self.assertEqual(autoclip.split_clip_post_copy(""), ("", ""))

    def test_clip_title_normalization_preserves_letters_and_collapses_linebreaks(self):
        self.assertEqual(
            autoclip.normalize_clip_title("They Went Over!\r\nNew line"),
            "They Went Over! New line",
        )

    def test_transcript_fallback_never_publishes_long_asr_dump(self):
        transcript = (
            "Right you should and we're going oh wow Lou in you get "
            "right you should we're going oh wow Lou in you get"
        )
        result = post_metadata.build_transcript_fallback(transcript, "@behzinga")
        self.assertEqual(result["title"], "A Moment From the Stream")
        self.assertIn("too fragmented", result["description"])
        self.assertNotIn(transcript.lower(), result["description"].lower())
        self.assertTrue(result["needs_review"])

    def test_ai_description_rejects_transcript_dump_quote(self):
        description = (
            "“right you should we're going oh wow Lou in you get and then "
            "we continue walking around the entire room”\\n\\n"
            "The transcript includes several speech fragments but lacks reliable context."
        )
        with self.assertRaisesRegex(post_metadata.AIProviderError, "transcript dump"):
            post_metadata._validate_description_structure(description)

    def test_delete_live_source_after_clip_generation_defaults_to_on(self):
        self.assertTrue(autoclip.DEFAULTS["delete_rec"])
        self.assertTrue(autoclip.clean_cfg({})["delete_rec"])

    def test_live_recording_is_deleted_after_rendered_clip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rec = root / "rec"
            out = root / "out"
            rec.mkdir()
            out.mkdir()
            recording = rec / "seg_live_chunk.ts"
            recording.write_bytes(b"temporary capture")
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {"mode": "live", "min_score": 70, "pre": 2, "post": 2, "delete_rec": True}
            engine.rec_dir, engine.out_dir = rec, out
            engine.transcribe = lambda _path: [(4.0, 5.0, "hello")]
            engine.find_peaks = lambda *_args: ([(5, 90.0)], 12)
            engine.status = lambda *_args: None
            engine.log = lambda *_args: None
            engine.check = lambda: None
            def render(_source, _start, _end, _words, name, _metadata_words=None, **_metadata_context):
                (out / f"{name}.mp4").write_bytes(b"complete rendered video")
            engine.render = render
            engine.emit = lambda *_args: None
            engine._process(str(recording))
            self.assertFalse(recording.exists())
            self.assertTrue(list(out.glob("*.mp4")))

    def test_live_recording_is_deleted_when_no_moment_meets_score_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rec, out = root / "rec", root / "out"
            rec.mkdir()
            out.mkdir()
            recording = rec / "seg_no_worthy_clip.ts"
            recording.write_bytes(b"temporary capture")
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {"mode": "live", "min_score": 70, "pre": 2, "post": 2, "delete_rec": True}
            engine.rec_dir, engine.out_dir = rec, out
            engine.transcribe = lambda _path: [(1.0, 2.0, "ordinary chat")]
            engine.find_peaks = lambda *_args: ([], 12)
            engine.status = lambda *_args: None
            engine.log = lambda *_args: None
            engine.check = lambda: None
            engine.emit = lambda *_args: None
            engine._process(str(recording))
            self.assertFalse(recording.exists())
            self.assertFalse(list(out.glob("*.mp4")))

    def test_live_recording_is_kept_when_delete_recording_is_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rec, out = root / "rec", root / "out"
            rec.mkdir()
            out.mkdir()
            recording = rec / "seg_123_chunk.ts"
            recording.write_bytes(b"temporary capture")
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {"mode": "live", "min_score": 70, "pre": 2, "post": 2, "delete_rec": False}
            engine.rec_dir, engine.out_dir = rec, out
            engine.transcribe = lambda _path: [(4.0, 5.0, "hello")]
            engine.find_peaks = lambda *_args: ([(5, 90.0)], 12)
            engine.status = lambda *_args: None
            engine.log = lambda *_args: None
            engine.check = lambda: None
            def render(_source, _start, _end, _words, name, _metadata_words=None, **_metadata_context):
                (out / f"{name}.mp4").write_bytes(b"complete rendered video")
            engine.render = render
            engine.emit = lambda *_args: None
            engine._process(str(recording))
            self.assertTrue(recording.exists())

    def test_only_streamlink_ts_segments_are_auto_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rec, out = root / "rec", root / "out"
            rec.mkdir()
            out.mkdir()
            recording = rec / "uploaded_vod.ts"
            recording.write_bytes(b"user-owned VOD")
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {"mode": "live", "min_score": 70, "pre": 2, "post": 2, "delete_rec": True}
            engine.rec_dir, engine.out_dir = rec, out
            engine.transcribe = lambda _path: [(4.0, 5.0, "hello")]
            engine.find_peaks = lambda *_args: ([(5, 90.0)], 12)
            engine.status = lambda *_args: None
            engine.log = lambda *_args: None
            engine.check = lambda: None
            def render(_source, _start, _end, _words, name, _metadata_words=None, **_metadata_context):
                (out / f"{name}.mp4").write_bytes(b"complete rendered video")
            engine.render = render
            engine.emit = lambda *_args: None
            engine._process(str(recording))
            self.assertTrue(recording.exists())

    def test_live_recording_is_kept_if_every_clip_render_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rec, out = root / "rec", root / "out"
            rec.mkdir()
            out.mkdir()
            recording = rec / "seg_render_failed.ts"
            recording.write_bytes(b"temporary capture")
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {"mode": "live", "min_score": 70, "pre": 2, "post": 2, "delete_rec": True}
            engine.rec_dir, engine.out_dir = rec, out
            engine.transcribe = lambda _path: [(4.0, 5.0, "hello")]
            engine.find_peaks = lambda *_args: ([(5, 90.0)], 12)
            engine.status = lambda *_args: None
            engine.log = lambda *_args: None
            engine.check = lambda: None
            render = MagicMock(side_effect=RuntimeError("render failed"))
            engine.render = render
            engine.emit = lambda *_args: None
            engine._process(str(recording))
            self.assertEqual(render.call_count, 3)
            self.assertFalse(recording.exists())

    def test_failed_clip_retries_three_times_then_continues_to_next_moment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rec, out = root / "rec", root / "out"
            rec.mkdir()
            out.mkdir()
            recording = rec / "seg_retry_then_continue.ts"
            recording.write_bytes(b"temporary capture")
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {"mode": "live", "min_score": 70, "pre": 2, "post": 2, "delete_rec": True}
            engine.rec_dir, engine.out_dir = rec, out
            engine.transcribe = lambda _path: [(4.0, 5.0, "hello"), (8.0, 9.0, "wow")]
            engine.find_peaks = lambda *_args: ([(5, 90.0), (9, 88.0)], 12)
            engine.status = lambda *_args: None
            engine.log = lambda *_args: None
            engine.check = lambda: None
            calls = []
            def render(_source, _start, _end, _words, name, _metadata_words=None, **_metadata_context):
                calls.append(name)
                if len(calls) <= 3:
                    raise RuntimeError("temporary render failure")
                (out / f"{name}.mp4").write_bytes(b"complete rendered video")
            engine.render = render
            engine.emit = lambda *_args: None
            engine._process(str(recording))
            self.assertEqual(len(calls), 4)
            self.assertEqual(calls[0], calls[1])
            self.assertEqual(calls[1], calls[2])
            self.assertNotEqual(calls[2], calls[3])
            self.assertTrue(list(out.glob("*.mp4")))
            self.assertFalse(recording.exists())

    def test_posted_registry_moves_clips_between_tabs_and_can_be_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "finished_clip.mp4"
            clip.write_bytes(b"video")
            with patch.multiple(
                autoclip,
                _data_root=root,
                DATABASE_FILE=root / "streamsnip.db",
                OUT=output,
                POSTED_FILE=root / "posted.json",
                SCHEDULED_FILE=root / "scheduled.json",
                CORE=None,
            ):
                autoclip.invalidate_clip_cache()
                self.assertEqual(len(autoclip.list_clips(clip_tab="clips")), 1)
                autoclip.record_zernio_scheduled(clip.name, ["instagram:account"])
                self.assertEqual(autoclip.list_clips(clip_tab="clips"), [])
                scheduled = autoclip.list_clips(clip_tab="scheduled")
                self.assertEqual([item["name"] for item in scheduled], [clip.name])
                self.assertTrue(scheduled[0]["scheduled"])
                self.assertFalse(scheduled[0]["posted"])
                self.assertEqual(autoclip.load_scheduled_registry()[clip.name]["accounts"], ["instagram:account"])
                autoclip.record_zernio_posted(clip.name)
                scheduled = autoclip.list_clips(clip_tab="scheduled")
                self.assertEqual([item["name"] for item in scheduled], [clip.name])
                self.assertTrue(scheduled[0]["posted"])
                self.assertFalse(scheduled[0]["scheduled"])
                self.assertEqual(autoclip.list_clips(clip_tab="posted")[0]["name"], clip.name)
                self.assertEqual(autoclip.load_posted_registry()[clip.name]["platform"], "zernio")
                autoclip.forget_posted_clips([clip.name])
                self.assertEqual(len(autoclip.list_clips(clip_tab="clips")), 1)
                self.assertEqual(autoclip.list_clips(clip_tab="scheduled"), [])

    def test_same_remote_post_visible_through_two_api_keys_keeps_one_delivery_row(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "shared_post_clip.mp4"
            clip.write_bytes(b"rendered mp4")
            records = [{
                "account_id": "ig-1", "platform": "instagram",
                "post_id": "one-remote-post", "scheduled_for": None,
                "published_at": "2026-11-28T02:13:00Z", "status": "published",
            }]
            with patch.multiple(
                autoclip, _data_root=root, DATABASE_FILE=root / "streamsnip.db",
                OUT=output, POSTED_FILE=root / "posted.json",
                SCHEDULED_FILE=root / "scheduled.json", CORE=None,
            ):
                autoclip.invalidate_clip_cache()
                autoclip.record_zernio_posted(
                    clip.name,
                    records=[{**records[0], "connection_id": "streamsnip-zernio-slot-3"}],
                )
                autoclip.record_zernio_posted(
                    clip.name,
                    records=[{**records[0], "connection_id": "streamsnip-zernio-slot-4"}],
                )
                with autoclip._database_connection() as db:
                    rows = db.execute(
                        """SELECT connection_id,post_id,account_id,platform,state
                           FROM clip_deliveries WHERE clip_name=?""",
                        (clip.name,),
                    ).fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(
                    (rows[0]["connection_id"], rows[0]["post_id"], rows[0]["account_id"],
                     rows[0]["platform"], rows[0]["state"]),
                    ("streamsnip-zernio-slot-3", "one-remote-post", "ig-1", "instagram", "posted"),
                )

    def test_per_destination_delivery_updates_keep_other_zernio_accounts_for_same_clip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "multi_account_clip.mp4"
            clip.write_bytes(b"rendered mp4")
            with patch.multiple(
                autoclip, _data_root=root, DATABASE_FILE=root / "streamsnip.db",
                OUT=output, POSTED_FILE=root / "posted.json",
                SCHEDULED_FILE=root / "scheduled.json", CORE=None,
            ):
                autoclip.invalidate_clip_cache()
                autoclip.record_zernio_scheduled(
                    clip.name,
                    records=[{
                        "connection_id": "slot-1", "account_id": "ig-1",
                        "platform": "instagram", "post_id": "post-ig",
                        "scheduled_for": "2026-11-28T02:20:00Z",
                        "status": "pending",
                    }],
                )
                autoclip.record_zernio_posted(
                    clip.name,
                    records=[{
                        "connection_id": "slot-1", "account_id": "yt-1",
                        "platform": "youtube", "post_id": "post-yt",
                        "published_at": "2026-11-28T02:21:00Z",
                        "status": "published",
                    }],
                )
                with autoclip._database_connection() as db:
                    rows = db.execute(
                        """SELECT connection_id,account_id,platform,post_id,state,published_at
                           FROM clip_deliveries WHERE clip_name=? ORDER BY platform""",
                        (clip.name,),
                    ).fetchall()
                self.assertEqual(len(rows), 2)
                self.assertEqual(
                    [(row["platform"], row["post_id"], row["state"]) for row in rows],
                    [("instagram", "post-ig", "scheduled"), ("youtube", "post-yt", "posted")],
                )
                self.assertIsInstance(rows[1]["published_at"], float)
                item = autoclip.list_clips(clip_tab="scheduled")[0]
                self.assertTrue(item["scheduled"])
                self.assertTrue(item["posted"])

    def test_unconfirmed_zernio_callbacks_never_create_posted_or_scheduled_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "unconfirmed_clip.mp4"
            clip.write_bytes(b"rendered mp4")
            with patch.multiple(
                autoclip, _data_root=root, DATABASE_FILE=root / "streamsnip.db",
                OUT=output, POSTED_FILE=root / "posted.json",
                SCHEDULED_FILE=root / "scheduled.json", CORE=None,
            ):
                autoclip.invalidate_clip_cache()
                with self.assertRaisesRegex(ValueError, "did not confirm"):
                    autoclip.record_zernio_posted(clip.name, records=[])
                with self.assertRaisesRegex(ValueError, "did not confirm"):
                    autoclip.record_zernio_posted(
                        clip.name, records=[{"status": "missing", "platform": "youtube"}]
                    )
                with self.assertRaisesRegex(ValueError, "did not confirm"):
                    autoclip.record_zernio_scheduled(
                        clip.name, records=[{"status": "failed", "platform": "instagram"}]
                    )
                with autoclip._database_connection() as db:
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM clip_deliveries").fetchone()[0],
                        0,
                    )
                self.assertFalse(autoclip.load_posted_registry())
                self.assertFalse(autoclip.load_scheduled_registry())

    def test_scheduled_history_remains_visible_after_local_video_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "scheduled_without_media.mp4"
            clip.write_bytes(b"rendered mp4")
            when = "2026-11-28T09:45:00Z"
            with patch.multiple(
                autoclip, _data_root=root, DATABASE_FILE=root / "streamsnip.db",
                OUT=output, POSTED_FILE=root / "posted.json",
                SCHEDULED_FILE=root / "scheduled.json", CORE=None,
            ):
                autoclip.invalidate_clip_cache()
                autoclip.save_clip_metadata(
                    clip, "Scheduled archive title", "The SQL copy stays after media removal."
                )
                autoclip.record_zernio_scheduled(
                    clip.name,
                    records=[{
                        "connection_id": "slot-1",
                        "account_id": "yt-1",
                        "platform": "youtube",
                        "post_id": "scheduled-post-1",
                        "scheduled_for": when,
                        "status": "pending",
                    }],
                )
                autoclip.delete_clip_local_media(clip.name, preserve_delivery_history=True)
                self.assertFalse(clip.exists())
                self.assertFalse(clip.with_suffix(".txt").exists())
                item = autoclip.list_clips(clip_tab="scheduled")[0]
                self.assertEqual(item["name"], clip.name)
                self.assertEqual(item["title"], "Scheduled archive title")
                self.assertEqual(item["description"], "The SQL copy stays after media removal.")
                self.assertEqual(item["scheduled_for"], when)
                self.assertFalse(item["local_exists"])
                self.assertEqual(item["delivery_state"], "scheduled")
                self.assertEqual(autoclip.load_scheduled_registry()[clip.name]["accounts"], ["youtube:yt-1"])
                latest = autoclip.list_clips(clip_tab="all")
                self.assertEqual([row["name"] for row in latest], [clip.name])
                self.assertFalse(latest[0]["local_exists"])

    def test_scheduled_delete_removes_stale_archive_thumbnail_and_delivery_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "scheduled_without_media.mp4"
            clip.write_bytes(b"rendered mp4")
            frame = output / f"{clip.stem}_frame.jpg"
            frame.write_bytes(b"frame thumbnail")
            when = "2026-11-30T10:45:00Z"
            cache = root / "cache" / "clip-thumbnails"

            with patch.multiple(
                autoclip, _data_root=root, DATABASE_FILE=root / "streamsnip.db",
                OUT=output, POSTED_FILE=root / "posted.json",
                SCHEDULED_FILE=root / "scheduled.json", CORE=None,
            ):
                autoclip.invalidate_clip_cache()
                autoclip.save_clip_metadata(
                    clip, "Scheduled archive title", "This item should disappear locally."
                )
                autoclip.record_zernio_scheduled(
                    clip.name,
                    records=[{
                        "connection_id": "slot-1",
                        "account_id": "yt-1",
                        "platform": "youtube",
                        "post_id": "scheduled-post-1",
                        "scheduled_for": when,
                        "status": "pending",
                    }],
                )
                _clip_path, cached_thumbnail, _key = autoclip._clip_thumbnail_target(clip)
                cache.mkdir(parents=True)
                cached_thumbnail.write_bytes(b"cached thumbnail")
                clip.unlink()  # Reproduce a stale Scheduled card whose MP4 is already gone.

                result = autoclip.delete_clip_local_media(
                    clip.name, remove_delivery_history=True
                )

                self.assertTrue(result["ok"])
                self.assertTrue(result["history_removed"])
                self.assertFalse(frame.exists())
                self.assertFalse(cached_thumbnail.exists())
                self.assertFalse(autoclip.load_scheduled_registry())
                self.assertFalse(autoclip.load_posted_registry())
                self.assertEqual(autoclip.list_clips(clip_tab="scheduled"), [])
                with autoclip._database_connection() as db:
                    self.assertEqual(
                        db.execute(
                            "SELECT COUNT(*) FROM clip_metadata WHERE clip_name=?",
                            (clip.name,),
                        ).fetchone()[0],
                        0,
                    )
                    self.assertEqual(
                        db.execute(
                            "SELECT COUNT(*) FROM clip_deliveries WHERE clip_name=? AND state IN ('posted','scheduled')",
                            (clip.name,),
                        ).fetchone()[0],
                        0,
                    )

    def test_publishable_clip_requires_a_completed_mp4_and_nonempty_metadata_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            clip = root / "rendered.mp4"
            clip.write_bytes(b"rendered video bytes")
            self.assertFalse(autoclip.is_fully_rendered_clip(clip))
            sidecar = clip.with_suffix(".txt")
            sidecar.write_text("", encoding="utf-8")
            self.assertFalse(autoclip.is_fully_rendered_clip(clip))
            sidecar.write_text("Generated title\n\nGenerated description", encoding="utf-8")
            self.assertTrue(autoclip.is_fully_rendered_clip(clip))
            temporary_output = root / "rendered.tmp.mp4"
            temporary_output.write_bytes(b"partial video")
            temporary_output.with_suffix(".txt").write_text("copy", encoding="utf-8")
            self.assertFalse(autoclip.is_fully_rendered_clip(temporary_output))

    def test_state_totals_include_delivery_history_without_local_mp4_files(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.session = {"started": None, "ended": None, "clips": 0, "chunks": 0}
        core.engine = None
        core.running = False
        core.phase = "idle"
        core.status = "Idle"
        core.progress = 0
        core.posting = {}
        core.logs = []
        core.log_id = 0

        with patch.object(autoclip, "_clip_index", return_value=[{"name": "ready.mp4"}]):
            with patch.object(autoclip, "load_posted_registry", return_value={
                "posted_media_removed.mp4": {},
                "posted_local.mp4": {},
            }):
                with patch.object(autoclip, "load_scheduled_registry", return_value={
                    "scheduled_media_removed.mp4": {},
                    "posted_local.mp4": {},
                }):
                    state = core.state(0, clip_tab="scheduled", include_clips=False)
        self.assertEqual(state["clip_total"], 3)
        self.assertEqual(state["posted_total"], 2)
        self.assertEqual(state["scheduled_total"], 3)

    def test_state_totals_use_file_index_without_loading_all_clip_metadata(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.session = {"started": None, "ended": None, "clips": 0, "chunks": 0}
        core.engine = None
        core.running = False
        core.phase = "idle"
        core.status = "Idle"
        core.progress = 0
        core.posting = {}
        core.logs = []
        core.log_id = 0
        indexed = [
            {"name": "posted.mp4"},
            {"name": "scheduled.mp4"},
            {"name": "posted-and-scheduled.mp4"},
            {"name": "ready.mp4"},
        ]
        posted = {"posted.mp4": {}, "posted-and-scheduled.mp4": {}}
        scheduled = {"scheduled.mp4": {}, "posted-and-scheduled.mp4": {}}

        with patch.object(autoclip, "_clip_index", return_value=indexed):
            with patch.object(autoclip, "load_posted_registry", return_value=posted):
                with patch.object(autoclip, "load_scheduled_registry", return_value=scheduled):
                    with patch.object(autoclip, "list_clips") as list_clips:
                        state = core.state(0, clip_tab="scheduled", include_clips=False)
                        self.assertEqual(state["clip_total"], 3)
                        latest = core.state(0, clip_tab="all", include_clips=False)
                        self.assertEqual(latest["clip_total"], 4)
                        self.assertEqual(state["posted_total"], 2)
                        self.assertEqual(state["scheduled_total"], 3)
                        self.assertEqual(state["clips"], [])
                        list_clips.assert_not_called()


    def test_state_reuses_one_index_and_both_delivery_maps_for_visible_clip_page(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.session = {"started": None, "ended": None, "clips": 0, "chunks": 0}
        core.engine = None
        core.running = False
        core.phase = "idle"
        core.status = "Idle"
        core.progress = 0
        core.posting = {}
        core.logs = []
        core.log_id = 0
        indexed = [{"name": "ready.mp4", "_path": "C:/clips/ready.mp4"}]
        posted = {}
        scheduled = {}
        returned = [{"name": "ready.mp4", "title": "Ready"}]

        with patch.object(autoclip, "_clip_index", return_value=indexed) as index_call:
            with patch.object(autoclip, "load_posted_registry", return_value=posted) as posted_call:
                with patch.object(autoclip, "load_scheduled_registry", return_value=scheduled) as scheduled_call:
                    with patch.object(autoclip, "list_clips", return_value=returned) as list_call:
                        state = core.state(0, clip_offset=0, clip_tab="clips", include_clips=True)

        index_call.assert_called_once_with()
        posted_call.assert_called_once_with()
        scheduled_call.assert_called_once_with()
        list_call.assert_called_once()
        self.assertIs(list_call.call_args.kwargs["_indexed"], indexed)
        self.assertIs(list_call.call_args.kwargs["_posted"], posted)
        self.assertIs(list_call.call_args.kwargs["_scheduled"], scheduled)
        self.assertEqual(state["clips"], returned)


    def test_clip_metadata_page_batch_uses_one_database_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            first = output / "first.mp4"
            second = output / "second.mp4"
            first.write_bytes(b"first")
            second.write_bytes(b"second")
            with patch.multiple(
                autoclip, _data_root=root, DATABASE_FILE=root / "streamsnip.db",
                OUT=output, CORE=None,
            ):
                autoclip.save_clip_metadata(first, "First", "First description")
                autoclip.save_clip_metadata(second, "Second", "Second description")
                original = autoclip._database_connection
                with patch.object(autoclip, "_database_connection", wraps=original) as factory:
                    rows = autoclip.get_clip_metadata_many([first, second])
                self.assertEqual(factory.call_count, 1)
                self.assertEqual(rows[str(first.resolve())]["description"], "First description")
                self.assertEqual(rows[str(second.resolve())]["description"], "Second description")

    def test_clip_thumbnail_path_caches_a_real_rendered_frame(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            clip = root / "actual_clip.mp4"
            clip.write_bytes(b"rendered mp4")
            calls = []

            def fake_ffmpeg(command, **kwargs):
                calls.append(command)
                Path(command[-1]).write_bytes(b"jpeg-frame" * 300)
                return SimpleNamespace(returncode=0, stderr="")

            with patch.object(autoclip, "_data_root", root / "library"):
                with patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg-test"):
                    with patch.object(autoclip, "run", side_effect=fake_ffmpeg):
                        first = autoclip.clip_thumbnail_path(clip)
                        second = autoclip.clip_thumbnail_path(clip)
            self.assertEqual(first, second)
            self.assertTrue(first.is_file())
            self.assertGreater(first.stat().st_size, 1024)
            self.assertEqual(len(calls), 1)
            self.assertIn("-frames:v", calls[0])
            self.assertTrue(any(argument.startswith("scale=480:270:") for argument in calls[0]))

    def test_zernio_sync_matches_nested_account_ids_and_local_video_media_urls(self):
        posts = [
            {
                "_id": "post-published",
                "status": "published",
                "scheduledFor": "2026-11-28T02:12:00Z",
                "publishedAt": "2026-11-28T02:13:00Z",
                "mediaItems": [{"url": "https://media.zernio.com/multi_clip.mp4"}],
                "platforms": [{
                    "platform": "instagram",
                    "accountId": {"_id": "ig-1", "username": "creator"},
                    "status": "published",
                    "publishedAt": "2026-11-28T02:13:00Z",
                    "platformPostUrl": "https://instagram.com/reel/test",
                }],
            },
            {
                "_id": "post-scheduled",
                "status": "scheduled",
                "scheduledFor": "2026-11-28T02:20:00Z",
                "mediaItems": [{"url": "https://media.zernio.com/multi_clip.mp4"}],
                "platforms": [{
                    "platform": "youtube",
                    "accountId": {"_id": "yt-1"},
                    "status": "pending",
                }],
            },
            {
                "_id": "post-failed",
                "status": "failed",
                "mediaItems": [{"url": "https://media.zernio.com/multi_clip.mp4"}],
                "platforms": [{
                    "platform": "facebook",
                    "accountId": {"_id": "fb-1"},
                    "status": "failed",
                }],
            },
            {
                "_id": "other-video",
                "status": "published",
                "mediaItems": [{"url": "https://media.zernio.com/not-local.mp4"}],
                "platforms": [{
                    "platform": "instagram", "accountId": {"_id": "ig-2"}, "status": "published",
                }],
            },
        ]

        result = autoclip.zernio_posts_to_local_deliveries(posts, "slot-1", {"multi_clip.mp4"})

        assert set(result) == {"multi_clip.mp4"}
        assert len(result["multi_clip.mp4"]["posted"]) == 1
        assert len(result["multi_clip.mp4"]["scheduled"]) == 1
        published = result["multi_clip.mp4"]["posted"][0]
        assert (published["connection_id"], published["account_id"], published["post_id"]) == (
            "slot-1", "ig-1", "post-published",
        )
        assert published["extra"]["platform_post_url"] == "https://instagram.com/reel/test"
        scheduled = result["multi_clip.mp4"]["scheduled"][0]
        assert (scheduled["account_id"], scheduled["post_id"], scheduled["status"]) == (
            "yt-1", "post-scheduled", "pending",
        )

    def test_zernio_sync_endpoint_records_confirmed_remote_deliveries_without_reposting(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "sync_clip.mp4"
            clip.write_bytes(b"rendered mp4")
            response = {
                "posts": [{
                    "_id": "post-sync",
                    "status": "published",
                    "scheduledFor": "2026-11-28T02:12:00Z",
                    "publishedAt": "2026-11-28T02:13:00Z",
                    "mediaItems": [{"url": "https://media.zernio.com/sync_clip.mp4"}],
                    "platforms": [{
                        "platform": "youtube",
                        "accountId": {"_id": "yt-1"},
                        "status": "published",
                        "platformPostUrl": "https://youtube.com/watch?v=demo",
                    }],
                }],
                "pagination": {"pages": 1, "total": 1},
            }

            class FakeZernioPublisher:
                def __init__(self, *_args, **_kwargs):
                    pass

                def _json_request(self, method, url):
                    self_method = method
                    assert self_method == "GET"
                    assert url.startswith("https://zernio.com/api/v1/posts?")
                    assert "view=summary" not in url
                    assert "limit=100" in url
                    return response

            with patch.multiple(
                autoclip, _data_root=root, DATABASE_FILE=root / "streamsnip.db",
                OUT=output, POSTED_FILE=root / "posted.json",
                SCHEDULED_FILE=root / "scheduled.json", CORE=None,
                ZernioPublisher=FakeZernioPublisher,
            ):
                autoclip.invalidate_clip_cache()
                core = object.__new__(autoclip.Core)
                core.publishing = {"zernio": {}}
                core.push = lambda _message: None
                core._configured_zernio_connections = lambda _cfg: [{
                    "id": "slot-1", "api_key": "read-only-test-key",
                }]
                result = core.sync_zernio_posts()
                self.assertEqual(result["clips_matched"], 1)
                self.assertEqual(result["posted_destinations"], 1)
                self.assertEqual(result["scheduled_destinations"], 0)
                self.assertEqual(autoclip.list_clips(clip_tab="clips"), [])
                self.assertEqual(autoclip.list_clips(clip_tab="posted")[0]["name"], clip.name)
                with autoclip._database_connection() as db:
                    rows = db.execute(
                        "SELECT connection_id,account_id,post_id,state FROM clip_deliveries"
                    ).fetchall()
                self.assertEqual(
                    [(row["connection_id"], row["account_id"], row["post_id"], row["state"]) for row in rows],
                    [("slot-1", "yt-1", "post-sync", "posted")],
                )

    def test_publishing_connections_reject_more_than_five_slots(self):
        core = object.__new__(autoclip.Core)
        with self.assertRaisesRegex(ValueError, "up to five"):
            core.publishing_connections_save({"connections": [{"id": f"slot-{index}"} for index in range(6)]})

    def test_saving_unchanged_zernio_slots_does_not_retest_existing_keys_or_lose_accounts(self):
        core = object.__new__(autoclip.Core)
        core.push = MagicMock()
        core.publishing = {"provider": "zernio", "zernio": {
            "connections": [
                {"id": "streamsnip-zernio-slot-3", "label": "Zernio connection 3",
                 "api_key": "saved-key-3", "identity_user_id": "user-3",
                 "accounts": [{"id": "ig-3", "platform": "instagram", "posting_enabled": True}]},
                {"id": "streamsnip-zernio-slot-4", "label": "Zernio connection 4",
                 "api_key": "saved-key-4", "identity_user_id": "user-4",
                 "accounts": [{"id": "yt-4", "platform": "youtube", "posting_enabled": False}]},
            ],
            "auto_post": True, "schedule_minutes": 10, "visibility": "unlisted",
        }}
        core.zernio = core.publishing["zernio"]
        core._make_publisher = MagicMock(return_value=object())
        core.publishing_status = MagicMock(return_value={"configured": True})

        with patch.object(autoclip, "ZernioPublisher") as zernio, patch.object(
            autoclip, "save_publishing_settings"
        ):
            result = core.publishing_connections_save({
                "connections": [
                    {"id": "streamsnip-zernio-slot-3", "label": "Brand three",
                     "accounts": [{"id": "ig-3", "posting_enabled": False}]},
                    {"id": "streamsnip-zernio-slot-4", "label": "Brand four",
                     "accounts": [{"id": "yt-4", "posting_enabled": True}]},
                ],
                "auto_post": True, "schedule_minutes": 10, "visibility": "unlisted",
            })

        zernio.assert_not_called()
        saved = core.publishing["zernio"]["connections"]
        self.assertEqual([item["id"] for item in saved], [
            "streamsnip-zernio-slot-3", "streamsnip-zernio-slot-4",
        ])
        self.assertEqual([item["api_key"] for item in saved], ["saved-key-3", "saved-key-4"])
        self.assertEqual([item["identity_user_id"] for item in saved], ["user-3", "user-4"])
        self.assertEqual(saved[0]["accounts"][0]["posting_enabled"], False)
        self.assertEqual(saved[1]["accounts"][0]["posting_enabled"], True)
        self.assertEqual(result, {"configured": True})

    def test_adding_a_new_zernio_key_only_tests_the_new_slot_and_preserves_four_others(self):
        core = object.__new__(autoclip.Core)
        core.push = MagicMock()
        existing = [
            {"id": f"streamsnip-zernio-slot-{index}", "label": f"Brand {index}",
             "api_key": f"saved-key-{index}", "identity_user_id": f"user-{index}",
             "accounts": [{"id": f"ig-{index}", "platform": "instagram", "posting_enabled": index != 1}]}
            for index in range(1, 5)
        ]
        core.publishing = {"provider": "zernio", "zernio": {
            "connections": existing, "auto_post": False, "schedule_minutes": 0,
            "visibility": "public",
        }}
        core.zernio = core.publishing["zernio"]
        core._make_publisher = MagicMock(return_value=object())
        core.publishing_status = MagicMock(return_value={"configured": True})
        fake_publisher = MagicMock()
        fake_publisher.verify_identity.return_value = {"user_id": "user-5"}
        fake_publisher.accounts.return_value = [{
            "id": "fb-5", "platform": "facebook", "name": "Brand Five",
            "is_active": True, "provider_enabled": True,
        }]

        with patch.object(autoclip, "ZernioPublisher", return_value=fake_publisher) as zernio, patch.object(
            autoclip, "save_publishing_settings"
        ):
            core.publishing_connections_save({
                "connections": [
                    *[
                        {"id": item["id"], "label": item["label"],
                         "accounts": [{"id": item["accounts"][0]["id"],
                                       "posting_enabled": item["accounts"][0]["posting_enabled"]}]}
                        for item in existing
                    ],
                    {"id": "streamsnip-zernio-slot-5", "label": "Brand 5",
                     "api_key": "new-key-5", "accounts": []},
                ],
            })

        zernio.assert_called_once()
        fake_publisher.verify_identity.assert_called_once()
        fake_publisher.accounts.assert_called_once()
        saved = core.publishing["zernio"]["connections"]
        self.assertEqual(len(saved), 5)
        self.assertEqual([item["id"] for item in saved], [
            "streamsnip-zernio-slot-1", "streamsnip-zernio-slot-2",
            "streamsnip-zernio-slot-3", "streamsnip-zernio-slot-4",
            "streamsnip-zernio-slot-5",
        ])
        self.assertEqual([item["api_key"] for item in saved[:4]], [
            "saved-key-1", "saved-key-2", "saved-key-3", "saved-key-4",
        ])
        self.assertEqual(saved[4]["api_key"], "new-key-5")
        self.assertEqual(saved[4]["accounts"][0]["id"], "fb-5")

    def test_refreshing_one_zernio_slot_preserves_the_other_connections_and_preferences(self):
        core = object.__new__(autoclip.Core)
        core.push = MagicMock()
        core.publishing = {"provider": "zernio", "zernio": {
            "connections": [
                {"id": "slot-a", "label": "Brand A", "api_key": "key-a",
                 "accounts": [{"id": "old-a", "platform": "instagram", "posting_enabled": False}]},
                {"id": "slot-b", "label": "Brand B", "api_key": "key-b",
                 "accounts": [{"id": "keep-b", "platform": "youtube", "posting_enabled": True}]},
            ],
        }}
        core.zernio = core.publishing["zernio"]
        core._make_publisher = MagicMock(return_value=None)
        fake_publisher = MagicMock()
        fake_publisher.accounts.return_value = [
            {"id": "old-a", "platform": "instagram", "name": "Updated profile",
             "is_active": True, "provider_enabled": True},
        ]

        with patch.object(autoclip, "ZernioPublisher", return_value=fake_publisher) as zernio, patch.object(
            autoclip, "save_publishing_settings"
        ):
            accounts = core.publishing_accounts(connection_id="slot-a")

        zernio.assert_called_once()
        self.assertEqual(zernio.call_args.args[1]["api_key"], "key-a")
        fake_publisher.accounts.assert_called_once()
        self.assertEqual([item["id"] for item in accounts], ["old-a"])
        saved = core.publishing["zernio"]["connections"]
        self.assertEqual(saved[0]["accounts"][0]["id"], "old-a")
        self.assertEqual(saved[0]["accounts"][0]["name"], "Updated profile")
        self.assertFalse(saved[0]["accounts"][0]["posting_enabled"])
        self.assertEqual(saved[1]["accounts"][0]["id"], "keep-b")
        self.assertTrue(saved[1]["accounts"][0]["posting_enabled"])

    def test_publishing_status_is_read_only_and_does_not_request_any_zernio_key(self):
        core = object.__new__(autoclip.Core)
        core.publishing = {"zernio": {"connections": [
            {"id": "slot-a", "label": "Brand A", "api_key": "secret-a", "accounts": []},
            {"id": "slot-b", "label": "Brand B", "api_key": "secret-b", "accounts": []},
        ]}}
        core.posting = {"active": False}
        core._provider_status = MagicMock(return_value={})
        core._public_zernio_connections = MagicMock(return_value=[
            {"id": "slot-a", "api_key_set": True, "accounts": []},
            {"id": "slot-b", "api_key_set": True, "accounts": []},
        ])
        core._make_publisher = MagicMock(side_effect=AssertionError("Status should not contact Zernio"))

        status = core.publishing_status()

        core._make_publisher.assert_not_called()
        self.assertTrue(status["configured"])
        self.assertEqual([item["id"] for item in status["connections"]], ["slot-a", "slot-b"])

    def test_disconnect_removes_only_the_requested_zernio_connection_and_preserves_defaults(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.posting = {"active": False}
        core.push = MagicMock()
        core.publishing = {
            "provider": "zernio",
            "zernio": {
                "connections": [
                    {"id": "slot-a", "label": "Brand A", "api_key": "secret-a",
                     "accounts": [{"id": "ig-a", "posting_enabled": True}]},
                    {"id": "slot-b", "label": "Brand B", "api_key": "secret-b",
                     "accounts": [{"id": "yt-b", "posting_enabled": True}]},
                ],
                "auto_post": True,
                "schedule_minutes": 15,
                "visibility": "unlisted",
                "api_key": "",
                "accounts": {},
                "instagram_id": "",
                "youtube_id": "",
            },
        }
        core.zernio = core.publishing["zernio"]
        core._make_publisher = MagicMock(return_value="updated-publisher")

        with patch.object(autoclip, "save_publishing_settings") as save:
            result = core.disconnect_zernio_connection("slot-a")

        saved = core.publishing["zernio"]
        self.assertEqual([item["id"] for item in saved["connections"]], ["slot-b"])
        self.assertEqual(saved["connections"][0]["api_key"], "secret-b")
        self.assertEqual(saved["connections"][0]["accounts"][0]["id"], "yt-b")
        self.assertEqual(saved["schedule_minutes"], 15)
        self.assertEqual(saved["visibility"], "unlisted")
        self.assertTrue(saved["auto_post"])
        self.assertEqual(core.zernio, saved)
        self.assertEqual(core.publisher, "updated-publisher")
        self.assertTrue(result["configured"])
        save.assert_called_once_with(core.publishing)

    def test_disconnect_last_legacy_zernio_connection_clears_legacy_credentials(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.posting = {"active": False}
        core.push = MagicMock()
        core.publishing = {"provider": "zernio", "zernio": {
            "api_key": "legacy-secret",
            "accounts": {"instagram": "ig-legacy"},
            "instagram_id": "ig-legacy",
            "youtube_id": "yt-legacy",
            "auto_post": True,
        }}
        core.zernio = core.publishing["zernio"]
        core._make_publisher = MagicMock(return_value=None)

        with patch.object(autoclip, "save_publishing_settings"):
            result = core.disconnect_zernio_connection("legacy")

        saved = core.publishing["zernio"]
        self.assertEqual(saved["api_key"], "")
        self.assertEqual(saved["accounts"], {})
        self.assertEqual(saved["instagram_id"], "")
        self.assertEqual(saved["youtube_id"], "")
        self.assertEqual(saved["connections"], [])
        self.assertTrue(saved["auto_post"])
        self.assertFalse(result["configured"])

    def test_disconnect_rejects_unknown_connection_and_active_publish_batch(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.publishing = {"zernio": {"connections": [
            {"id": "slot-a", "api_key": "secret-a", "accounts": []}
        ]}}
        core.zernio = core.publishing["zernio"]
        core.posting = {"active": True}
        core.push = MagicMock()
        with self.assertRaisesRegex(ValueError, "publishing batch is active"):
            core.disconnect_zernio_connection("slot-a")
        core.posting = {"active": False}
        with self.assertRaisesRegex(ValueError, "not found"):
            core.disconnect_zernio_connection("missing")

    def test_custom_openai_compatible_highlight_provider_uses_chat_completions(self):
        config = {
            "custom_api_base": "https://free-provider.example/v1",
            "custom_api_model": "free-chat-model",
            "custom_api_key": "test-secret",
        }
        response = {"choices": [{"message": {"content": '{"moments":[{"time":45,"score":88,"reason":"strong payoff"}]}'}}]}
        with patch.object(ai_highlights, "_json_request", return_value=response) as request:
            result = ai_highlights._openai_compatible("transcript prompt", config)
        self.assertEqual(result["moments"][0]["score"], 88)
        self.assertEqual(request.call_args.args[0], "https://free-provider.example/v1/chat/completions")
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "Bearer test-secret")

    def test_custom_api_connection_test_returns_secret_free_success(self):
        config = {
            "custom_api_base": "https://provider.example/v1",
            "custom_api_model": "test-model",
            "custom_api_key": "private-test-key",
        }
        response = {"choices": [{"message": {"content": "STREAMSNIP_OK"}}]}
        with patch.object(ai_highlights, "_json_request", return_value=response):
            result = ai_highlights.test_provider("custom", config)
        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "custom")
        self.assertNotIn("private-test-key", str(result))

    def test_custom_ai_analysis_uses_selected_three_minute_windows(self):
        words = [(0, 1, "wow"), (180, 181, "insane"), (360, 361, "no way")]
        config = {"ai_window_minutes": 3}
        with patch.object(ai_highlights, "_openai_compatible", return_value={"moments": []}) as backend:
            result = ai_highlights.select_moments("custom", words, 400, config)
        self.assertEqual(result, [])
        self.assertEqual(backend.call_count, 3)
        self.assertNotIn("_ai_window", config)
        self.assertEqual(backend.call_args_list[-1].args[1]["_ai_window"], (330, 400.0))

    def test_openai_highlight_provider_uses_the_selected_chatgpt_model(self):
        config = {
            "openai_api_base": "https://api.openai.com/v1",
            "openai_model": "gpt-test-model",
            "openai_api_key": "openai-private-key",
        }
        response = {"choices": [{"message": {"content": json.dumps(
            {"moments": [{"time": 12, "score": 88}]}
        )}}]}
        with patch.object(ai_highlights, "_json_request", return_value=response) as request:
            result = ai_highlights._openai("transcript prompt", config)

        self.assertEqual(result["moments"][0]["time"], 12)
        self.assertEqual(request.call_args.args[0], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(request.call_args.args[1]["model"], "gpt-test-model")
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "Bearer openai-private-key")

    def test_anthropic_highlight_provider_uses_the_messages_api(self):
        config = {
            "anthropic_api_base": "https://api.anthropic.com",
            "anthropic_model": "claude-test-model",
            "anthropic_api_key": "anthropic-private-key",
        }
        response = {"content": [{"type": "text", "text": json.dumps(
            {"moments": [{"time": 14, "score": 91}]}
        )}]}
        with patch.object(ai_highlights, "_json_request", return_value=response) as request:
            result = ai_highlights._anthropic("transcript prompt", config)

        self.assertEqual(result["moments"][0]["time"], 14)
        self.assertEqual(request.call_args.args[0], "https://api.anthropic.com/v1/messages")
        self.assertEqual(request.call_args.args[1]["model"], "claude-test-model")
        self.assertEqual(request.call_args.kwargs["headers"]["x-api-key"], "anthropic-private-key")
        self.assertEqual(request.call_args.kwargs["headers"]["anthropic-version"], "2023-06-01")

    def test_ai_settings_store_provider_keys_in_dpapi_backed_store_not_json(self):
        class MemoryCredentialStore:
            values = {}

            def set(self, provider, name, value):
                self.values[(provider, name)] = value

            def get(self, provider, name):
                return self.values.get((provider, name), "")

            def delete(self, provider, name):
                return self.values.pop((provider, name), None) is not None

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            store = MemoryCredentialStore()
            with patch.object(autoclip, "AI_SETTINGS_FILE", path), \
                 patch.object(autoclip, "_credential_store_for", return_value=store):
                saved = autoclip.save_ai_settings({
                    "provider": "anthropic",
                    "openai_api_base": "https://api.openai.com/v1",
                    "openai_model": "gpt-test",
                    "openai_api_key": "openai-private-key",
                    "anthropic_api_base": "https://api.anthropic.com",
                    "anthropic_model": "claude-test",
                    "anthropic_api_key": "anthropic-private-key",
                })
                loaded = autoclip.load_ai_settings()
                stored = path.read_text(encoding="utf-8")

        self.assertTrue(saved["openai_key_set"])
        self.assertTrue(saved["anthropic_key_set"])
        self.assertEqual(saved["provider"], "anthropic")
        self.assertEqual(loaded["openai_api_key"], "openai-private-key")
        self.assertEqual(loaded["anthropic_api_key"], "anthropic-private-key")
        self.assertEqual(loaded["openai_model"], "gpt-test")
        self.assertEqual(loaded["anthropic_model"], "claude-test")
        self.assertNotIn("openai-private-key", stored)
        self.assertNotIn("anthropic-private-key", stored)
        self.assertEqual(store.get("ai", "openai_api_key"), "openai-private-key")
        self.assertEqual(store.get("ai", "anthropic_api_key"), "anthropic-private-key")

    def test_ai_settings_migrate_legacy_plaintext_keys_and_scrub_json(self):
        class MemoryCredentialStore:
            values = {}

            def set(self, provider, name, value):
                self.values[(provider, name)] = value

            def get(self, provider, name):
                return self.values.get((provider, name), "")

            def delete(self, provider, name):
                return self.values.pop((provider, name), None) is not None

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text(json.dumps({
                "provider": "gemini",
                "gemini_model": "gemini-test",
                "gemini_api_key": "legacy-gemini-secret",
                "huggingface_token": "legacy-hf-secret",
            }), encoding="utf-8")
            store = MemoryCredentialStore()
            with patch.object(autoclip, "AI_SETTINGS_FILE", path), \
                 patch.object(autoclip, "_credential_store_for", return_value=store):
                loaded = autoclip.load_ai_settings()
                stored = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(loaded["gemini_api_key"], "legacy-gemini-secret")
        self.assertEqual(loaded["huggingface_token"], "legacy-hf-secret")
        self.assertEqual(loaded["gemini_model"], "gemini-test")
        self.assertNotIn("gemini_api_key", stored)
        self.assertNotIn("huggingface_token", stored)
        self.assertEqual(store.get("ai", "gemini_api_key"), "legacy-gemini-secret")
        self.assertEqual(store.get("ai", "huggingface_token"), "legacy-hf-secret")

    def test_runtime_log_redacts_credential_values_and_token_shapes(self):
        secret = "arbitrary-private-provider-key"
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "streamsnip.log"
            with patch.object(autoclip, "RUNTIME_LOG", log_path), \
                 patch.object(autoclip, "_RUNTIME_LOG_SECRET_VALUES", {secret}):
                autoclip.append_runtime_log(
                    "12:34:56",
                    f"request failed api_key={secret}; Authorization: Bearer ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890",
                )
            stored = log_path.read_text(encoding="utf-8")

        self.assertNotIn(secret, stored)
        self.assertNotIn("ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890", stored)
        self.assertIn("[diagnostic event]", stored)
        self.assertNotIn("request failed", stored)

        engine = object.__new__(autoclip.Core)
        engine.lock = threading.RLock()
        engine.logs = []
        engine.log_id = 0
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(autoclip, "RUNTIME_LOG", Path(directory) / "streamsnip.log"), \
                 patch.object(autoclip, "_RUNTIME_LOG_SECRET_VALUES", {secret}):
                engine.push(f"publisher failure: {secret}")
                self.assertNotIn(secret, engine.logs[0][2])
                self.assertNotIn(secret, autoclip.RUNTIME_LOG.read_text(encoding="utf-8"))

    def test_activity_clear_logs_resets_memory_and_truncates_runtime_log(self):
        engine = object.__new__(autoclip.Core)
        engine.lock = threading.RLock()
        engine.logs = [(7, "12:34:56", "old activity", None)]
        engine.log_id = 7
        self.assertIn("old activity", engine.export_logs())
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "streamsnip.log"
            log_path.write_text("old diagnostic line\\n", encoding="utf-8")
            with patch.object(autoclip, "RUNTIME_LOG", log_path):
                result = engine.clear_logs()
                self.assertEqual(result, {"ok": True, "last_id": 0})
                self.assertEqual(engine.logs, [])
                self.assertEqual(engine.log_id, 0)
                self.assertEqual(log_path.read_text(encoding="utf-8"), "")

    def test_gemini_cache_identifier_is_random_and_not_derived_from_the_api_key(self):
        secret = "gemini-provider-private-key"
        with patch.dict(ai_highlights._GEMINI_CACHE_IDS, clear=True):
            first = ai_highlights._gemini_cache_id(secret)
            second = ai_highlights._gemini_cache_id(secret)
            self.assertEqual(first, second)
            self.assertEqual(len(first), 64)
            self.assertTrue(all(char in "0123456789abcdef" for char in first))
            ai_highlights._GEMINI_CACHE_IDS.clear()
            rotated = ai_highlights._gemini_cache_id(secret)
        self.assertNotEqual(first, rotated)
        self.assertNotIn(secret, first)

    def test_ai_settings_preserve_builtin_hook_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text(json.dumps({"provider": "hooks"}), encoding="utf-8")
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                settings = autoclip.load_ai_settings()
        self.assertEqual(settings["provider"], "hooks")

    def test_ai_settings_store_openai_and_anthropic_keys_as_private_credentials(self):
        class MemoryCredentialStore:
            def __init__(self):
                self.values = {}
            def set(self, provider, name, value):
                self.values[(provider, name)] = value
            def get(self, provider, name):
                return self.values.get((provider, name), "")
            def delete(self, provider, name):
                return self.values.pop((provider, name), None) is not None

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            store = MemoryCredentialStore()
            with patch.object(autoclip, "AI_SETTINGS_FILE", path), \
                 patch.object(autoclip, "_credential_store_for", return_value=store):
                saved = autoclip.save_ai_settings({
                    "provider": "anthropic",
                    "openai_api_base": "https://api.openai.com/v1",
                    "openai_model": "gpt-test",
                    "openai_api_key": "openai-private-key",
                    "anthropic_api_base": "https://api.anthropic.com",
                    "anthropic_model": "claude-test",
                    "anthropic_api_key": "anthropic-private-key",
                })
                loaded = autoclip.load_ai_settings()
                stored = path.read_text(encoding="utf-8")
        self.assertTrue(saved["openai_key_set"])
        self.assertTrue(saved["anthropic_key_set"])
        self.assertEqual(saved["provider"], "anthropic")
        self.assertEqual(loaded["openai_model"], "gpt-test")
        self.assertEqual(loaded["anthropic_model"], "claude-test")
        self.assertNotIn("openai-private-key", str(saved))
        self.assertNotIn("anthropic-private-key", str(saved))
        self.assertNotIn("openai-private-key", stored)
        self.assertNotIn("anthropic-private-key", stored)
        self.assertEqual(store.get("ai", "openai_api_key"), "openai-private-key")
        self.assertEqual(store.get("ai", "anthropic_api_key"), "anthropic-private-key")

    def test_metadata_retry_reuses_cached_speech_model_and_disables_optional_vad_when_unavailable(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = autoclip.clean_cfg({"transcriber_language": "auto"})
        engine.load_audio = MagicMock(return_value=autoclip.np.ones(32000, dtype=autoclip.np.float32))
        engine.log = MagicMock()
        model = MagicMock()
        model.transcribe.return_value = (
            iter([types.SimpleNamespace(text="I'll spare you. Psych! Get that thought out of your head.")]),
            None,
        )
        engine.get_model = MagicMock(return_value=model)

        with patch.dict(sys.modules, {"onnxruntime": None}):
            transcript = engine.transcribe_metadata_clip("rendered.mp4")

        self.assertEqual(
            transcript,
            "I'll spare you. Psych! Get that thought out of your head.",
        )
        engine.get_model.assert_called_once_with("distil-large-v3")
        self.assertFalse(model.transcribe.call_args.kwargs["vad_filter"])
        self.assertFalse(model.transcribe.call_args.kwargs["condition_on_previous_text"])
        self.assertEqual(model.transcribe.call_args.kwargs["beam_size"], 5)

    def test_creator_target_identity_normalizes_twitch_and_youtube_variants(self):
        self.assertEqual(
            autoclip.creator_target_identity("https://www.twitch.tv/Test_Channel/?ref=sidebar"),
            autoclip.creator_target_identity("http://twitch.tv/test_channel"),
        )
        self.assertEqual(
            autoclip.creator_target_identity("https://youtu.be/AbCdEf12345?t=38"),
            autoclip.creator_target_identity("https://www.youtube.com/watch?v=AbCdEf12345&si=tracking"),
        )
        self.assertEqual(
            autoclip.creator_target_identity("https://www.youtube.com/@Creator/live"),
            autoclip.creator_target_identity("https://m.youtube.com/@creator/"),
        )

    def test_creator_target_identity_keeps_different_platforms_and_channels_distinct(self):
        self.assertNotEqual(
            autoclip.creator_target_identity("https://twitch.tv/same_name"),
            autoclip.creator_target_identity("https://youtube.com/@same_name"),
        )
        self.assertNotEqual(
            autoclip.creator_target_identity("https://twitch.tv/channel_one"),
            autoclip.creator_target_identity("https://twitch.tv/channel_two"),
        )

    def test_creator_add_rejects_duplicate_youtube_video_aliases(self):
        core = object.__new__(autoclip.Core)
        core.lock = autoclip.threading.RLock()
        core.creators = {}
        core.creator_status = {}
        core.creator_workers = {}
        core.creator_engines = {}
        core.push = MagicMock()
        core._save_creator_profiles = MagicMock()
        with patch.object(autoclip, "streamlink_available", return_value=True):
            core.add_creator({
                "name": "First YouTube source",
                "target": "https://www.youtube.com/watch?v=AbCdEf12345&utm_source=homepage",
            })
            with self.assertRaisesRegex(ValueError, "already added"):
                core.add_creator({
                    "name": "Same video short link",
                    "target": "https://youtu.be/AbCdEf12345?t=90",
                })
        self.assertEqual(len(core.creators), 1)
        self.assertEqual(core._save_creator_profiles.call_count, 1)

    def test_creator_add_rejects_duplicate_normalized_link_without_mutating_list(self):
        core = object.__new__(autoclip.Core)
        core.lock = autoclip.threading.RLock()
        core.creators = {}
        core.creator_status = {}
        core.creator_workers = {}
        core.creator_engines = {}
        core.push = MagicMock()
        core._save_creator_profiles = MagicMock()
        with patch.object(autoclip, "streamlink_available", return_value=True):
            core.add_creator({"name": "First", "target": "https://twitch.tv/duplicate_channel"})
            with self.assertRaisesRegex(ValueError, "already added"):
                core.add_creator({
                    "name": "Duplicate alias",
                    "target": "https://www.twitch.tv/Duplicate_Channel/?ref=profile",
                })
        self.assertEqual(len(core.creators), 1)
        self.assertEqual(core._save_creator_profiles.call_count, 1)

    def test_creator_monitor_accepts_twitch_and_youtube_but_rejects_lookalike_hosts(self):
        core = object.__new__(autoclip.Core)
        core.lock = autoclip.threading.RLock()
        core.creators = {}
        core.creator_status = {}
        core.creator_workers = {}
        core.creator_engines = {}
        core.push = MagicMock()
        core._save_creator_profiles = MagicMock()
        with patch.object(autoclip, "streamlink_available", return_value=True):
            added = core.add_creator({"name": "Test creator", "target": "https://www.twitch.tv/test_channel"})
            self.assertEqual(added["creator"]["name"], "Test creator")
            with self.assertRaisesRegex(ValueError, "Twitch or YouTube"):
                core.add_creator({"name": "Impostor", "target": "https://twitch.tv.evil.example/live"})

    def test_live_studio_capture_for_saved_creator_uses_shared_media_folders(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {"creator_a": {
            "id": "creator_a", "name": "angryginge13",
            "target": "https://www.twitch.tv/angryginge13",
        }}
        core.creator_workers = {}
        core.creator_engines = {}
        core.creator_status = {}
        core.engine = None
        core.running = False
        core.settings = autoclip.clean_cfg({})
        core.default_settings = autoclip.clean_cfg({})
        core.get_creator_settings = MagicMock(return_value=autoclip.clean_cfg({
            "framing_configured": True, "captions_configured": True,
        }))
        core.push = MagicMock()
        fake_engine = types.SimpleNamespace(cfg=None, stop=MagicMock(), run=MagicMock())
        fake_worker = MagicMock()
        fake_worker.is_alive.return_value = False
        with (
            patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg.exe"),
            patch.object(autoclip, "streamlink_available", return_value=True),
            patch.object(autoclip, "apply_storage_paths"),
            patch.object(autoclip, "save_settings"),
            patch.object(autoclip, "Engine", return_value=fake_engine) as engine_factory,
            patch.object(autoclip.threading, "Thread", return_value=fake_worker),
        ):
            core.start({
                "mode": "live",
                "target": "https://www.twitch.tv/angryginge13",
                "creator_id": "creator_a",
            })
        engine_cfg = engine_factory.call_args.args[0]
        self.assertEqual(engine_cfg["creator_id"], "creator_a")
        self.assertNotIn("creator_out_dir", engine_cfg)
        self.assertNotIn("creator_rec_dir", engine_cfg)
        fake_worker.start.assert_called_once()

    def test_live_studio_capture_blocks_duplicate_background_monitor_for_same_creator(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {
                "id": "creator_a",
                "name": "angryginge13",
                "target": "https://www.twitch.tv/angryginge13",
            }
        }
        core.creator_workers = {}
        core.creator_engines = {}
        core.creator_status = {}
        core.engine = types.SimpleNamespace(cfg={
            "mode": "live",
            "target": "https://www.twitch.tv/angryginge13",
        })
        core.running = True

        with self.assertRaisesRegex(ValueError, "already being captured in Live Studio"):
            core.start_creator("creator_a")

    def test_background_monitor_blocks_duplicate_live_studio_capture_for_same_creator(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {
                "id": "creator_a",
                "name": "angryginge13",
                "target": "https://www.twitch.tv/angryginge13",
            }
        }
        core.creator_workers = {
            "creator_a": types.SimpleNamespace(is_alive=lambda: True)
        }
        core.running = False

        with patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg.exe"):
            with patch.object(autoclip, "streamlink_available", return_value=True):
                with self.assertRaisesRegex(ValueError, "already has a background monitor"):
                    core.start({
                        "mode": "live",
                        "target": "https://www.twitch.tv/angryginge13",
                        "creator_id": "creator_a",
                    })

    def test_live_capture_stop_is_idempotent_while_finishing(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        engine = MagicMock()
        engine.cfg = {"mode": "live"}
        engine.stop_flag = False
        engine.stop_calls = []

        def stop_once(force=False):
            engine.stop_flag = True
            engine.stop_calls.append(force)

        engine.stop.side_effect = stop_once
        core.engine = engine
        core.running = True
        core.push = MagicMock()

        self.assertEqual(core.stop(False), {"ok": True, "stopping": True})
        self.assertEqual(core.stop(False), {"ok": True, "stopping": True})
        self.assertEqual(engine.stop_calls, [False])
        core.push.assert_called_once()

    def test_cached_successful_gemini_model_precedes_selected_model(self):
        selected = "gemini-3.1-flash-lite"
        alternate = "gemini-3.8-flash"
        key = "selected-model-order-test"
        cache_id = ai_highlights._gemini_cache_id(key)
        calls = []

        def fake_request(url, payload=None, headers=None, timeout=90):
            calls.append(url)
            return {"candidates": [{"content": {"parts": [{"text": '{"moments": []}'}]}}]}

        with patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE,
                        {cache_id: (selected, alternate)}, clear=True), \
             patch.object(ai_highlights, "_gemini_available_models", return_value=[alternate, selected]), \
             patch.object(ai_highlights, "_json_request", side_effect=fake_request):
            result = ai_highlights._gemini("transcript", {
                "gemini_api_key": key,
                "gemini_model": selected,
                "_gemini_active_model": alternate,
            })

        self.assertEqual(result, {"moments": []})
        self.assertEqual(len(calls), 1)
        self.assertIn("/" + alternate + ":generateContent", calls[0])
        self.assertNotIn("/" + selected + ":generateContent", calls[0])

    def test_creator_capture_can_be_stopped_without_stopping_another_creator(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {"id": "creator_a", "name": "Creator A", "target": "https://twitch.tv/creator_a"},
            "creator_b": {"id": "creator_b", "name": "Creator B", "target": "https://twitch.tv/creator_b"},
        }
        engine = MagicMock()
        engine.cfg = {"mode": "live", "creator_id": "creator_a", "target": "https://twitch.tv/creator_a"}
        engine.stop_flag = False
        engine.stop.side_effect = lambda force=False: setattr(engine, "stop_flag", True)
        core.engine = engine
        core.running = True
        core.push = MagicMock()

        self.assertEqual(core.stop_creator_capture("creator_a"), {"ok": True, "stopping": True})
        self.assertEqual(core.stop_creator_capture("creator_a"), {"ok": True, "stopping": True})
        engine.stop.assert_called_once_with(force=False)
        self.assertTrue(any("Creator A" in str(call) for call in core.push.call_args_list))
        with self.assertRaisesRegex(ValueError, "not the active Live Studio capture"):
            core.stop_creator_capture("creator_b")
        engine.stop.assert_called_once_with(force=False)

    def test_creator_capture_stop_matches_legacy_sessions_by_stream_target(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {"id": "creator_a", "name": "Creator A", "target": "https://www.twitch.tv/creator_a"},
        }
        engine = MagicMock()
        engine.cfg = {"mode": "live", "target": "https://twitch.tv/creator_a"}
        engine.stop_flag = False
        engine.stop.side_effect = lambda force=False: setattr(engine, "stop_flag", True)
        core.engine = engine
        core.running = True
        core.push = MagicMock()

        self.assertEqual(core.stop_creator_capture("creator_a"), {"ok": True, "stopping": True})
        engine.stop.assert_called_once_with(force=False)

    def test_creator_capture_stop_endpoint_and_ui_are_exposed_per_creator(self):
        root = Path(__file__).resolve().parents[1]
        api_source = (root / "autoclip.py").read_text(encoding="utf-8")
        app_source = (root / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        client_source = (root / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
        self.assertIn('path == "/api/creators/stop-capture"', api_source)
        self.assertIn('"/api/creators/stop-capture"', client_source)
        self.assertIn("Stop capture", app_source)
        self.assertIn('"/api/creators/stop-capture"', app_source)

    def test_creator_list_marks_matching_live_studio_capture_without_claiming_monitor_is_running(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(autoclip, "_data_root", Path(directory)):
            core = object.__new__(autoclip.Core)
            core.lock = threading.RLock()
            core.creators = {
                "creator_a": {
                    "id": "creator_a",
                    "name": "angryginge13",
                    "target": "https://www.twitch.tv/angryginge13",
                }
            }
            core.creator_status = {"creator_a": {"phase": "offline", "status": "Monitor stopped."}}
            core.creator_workers = {}
            core.engine = types.SimpleNamespace(cfg={
                "mode": "live",
                "target": "https://www.twitch.tv/angryginge13",
            })
            core.running = True

            creator = core.list_creators()[0]

            self.assertFalse(creator["running"], "A Live Studio capture is not a background monitor.")
            self.assertTrue(creator["capture_active"])
            self.assertEqual(creator["status"], "Monitor stopped.")

    def test_creator_list_does_not_hold_creator_lock_while_reading_clip_index(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {"creator_a": {"id": "creator_a", "name": "Creator A", "target": "https://www.twitch.tv/creator_a"}}
        core.creator_status = {"creator_a": {"phase": "offline", "status": "Monitor stopped."}}
        core.creator_workers = {}
        core.engine = None
        core.running = False

        def clip_index_checks_lock_order():
            acquired = []
            def probe_creator_lock():
                got_lock = core.lock.acquire(timeout=0.5)
                acquired.append(got_lock)
                if got_lock:
                    core.lock.release()
            thread = threading.Thread(target=probe_creator_lock)
            thread.start()
            thread.join(timeout=1)
            self.assertFalse(thread.is_alive(), "Clip indexing must not wait on the creator lock held by its caller.")
            self.assertEqual(acquired, [True], "Clip indexing ran while list_creators held the creator lock.")
            return []

        with patch.object(autoclip, "_clip_index", side_effect=clip_index_checks_lock_order):
            creators = core.list_creators()

        self.assertEqual([creator["id"] for creator in creators], ["creator_a"])

    def test_metadata_retry_engine_adapts_engine_events_to_core_log_callback(self):
        with patch.object(autoclip, "clean_cfg", return_value={}), patch.object(autoclip, "load_settings", return_value={}), patch.object(autoclip, "Engine") as engine_factory, patch.object(autoclip.CORE, "push") as core_push:
            autoclip._make_metadata_retry_engine()
            emit = engine_factory.call_args.args[1]
            emit("log", "retry transcript recovered")
            emit("status", ["working", "transcribing"])

        core_push.assert_called_once_with("retry transcript recovered")

    def test_creator_worker_completion_clears_capture_start_timestamp(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {"creator_a": {"id": "creator_a", "name": "Creator A"}}
        core.creator_status = {
            "creator_a": {"phase": "recording", "status": "Recording", "capture_started_at": 1234.5}
        }
        core.push = MagicMock()

        core.emit_creator("creator_a", "done", None)

        self.assertEqual(core.creator_status["creator_a"]["phase"], "offline")
        self.assertNotIn("capture_started_at", core.creator_status["creator_a"])

    def test_quit_stops_all_active_creator_engines(self):
        core = object.__new__(autoclip.Core)
        core.lock = autoclip.threading.RLock()
        engine = MagicMock()
        core.creator_engines = {"creator_a": engine}
        core.creator_workers = {"creator_a": types.SimpleNamespace(is_alive=lambda: True)}
        core.creator_status = {"creator_a": {"phase": "recording", "clips": 2}}
        self.assertEqual(core.stop_all_creators(), 1)
        engine.stop.assert_called_once_with(force=True)
        self.assertEqual(core.creator_status["creator_a"]["phase"], "stopping")

    def test_engine_uses_shared_library_output_and_source_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out_dir, src_dir = root / "out", root / "src"
            with patch.object(autoclip, "OUT", out_dir), patch.object(autoclip, "SRC", src_dir):
                cfg = autoclip.clean_cfg({
                    "creator_id": "creator_one",
                    "creator_out_dir": str(root / "per-creator-out"),
                    "creator_rec_dir": str(root / "per-creator-src"),
                })
                engine = autoclip.Engine(cfg, lambda *_: None)
                self.assertEqual(engine.out_dir, out_dir.resolve())
                self.assertEqual(engine.rec_dir, src_dir.resolve())
                self.assertTrue(engine.out_dir.is_dir())
                self.assertTrue(engine.rec_dir.is_dir())
                self.assertFalse((root / "per-creator-out").exists())
                self.assertFalse((root / "per-creator-src").exists())

    def test_creator_profiles_isolate_visual_settings_and_cannot_override_app_wide_transcriber(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.multiple(
                autoclip, _data_root=Path(directory),
                load_settings=MagicMock(return_value=autoclip.clean_cfg({})),
                apply_storage_paths=MagicMock(),
                streamlink_available=MagicMock(return_value=True),
            ):
                core = autoclip.Core()
                core.push = MagicMock()
                first = core.add_creator({"name": "Creator One", "target": "https://twitch.tv/creatorone"})["creator"]["id"]
                second = core.add_creator({"name": "Creator Two", "target": "https://twitch.tv/creatortwo"})["creator"]["id"]

                core.save_creator_settings(first, {
                    "cam_x": 14, "cam_y": 9, "cam_w": 31, "cam_h": 44,
                    "game_area_x": 4, "game_area_y": 8, "game_area_w": 80, "game_area_h": 90,
                    "crop_x": 7, "crop_y": 2, "crop_w": 60, "crop_h": 95,
                    "subtitle_style": "Neon", "subtitle_animation": "pop_in",
                    "subtitle_custom": True, "subtitle_text_color": "#00FF00",
                    "caption_size": 111, "font": "Poppins", "streamer_tag": "@creatorone",
                    "transcriber_provider": "custom-command", "transcriber_command": "caption-engine",
                    "transcriber_language": "en", "model": "medium",
                    "clips_per_chunk": 5, "chunk_min": 12, "clip_duration": 45, "pre": 31, "post": 22,
                    "min_score": 91, "capture_bitrate_kbps": 12000,
                    "layout": "Blur background", "output_format": "16:9", "delete_rec": True,
                    "profanity_filter_enabled": False, "profanity_audio_mode": "mute",
                })

                one = core.get_creator_settings(first)
                two = core.get_creator_settings(second)
                self.assertEqual((one["cam_x"], one["cam_y"], one["subtitle_style"], one["caption_size"]),
                                 (14, 9, "Neon", 111))
                self.assertEqual((two["cam_x"], two["cam_y"], two["subtitle_style"], two["caption_size"]),
                                 (autoclip.DEFAULTS["cam_x"], autoclip.DEFAULTS["cam_y"],
                                  autoclip.DEFAULTS["subtitle_style"], autoclip.DEFAULTS["caption_size"]))
                default_transcriber = tuple(autoclip.DEFAULTS[key] for key in (
                    "transcriber_provider", "transcriber_command", "transcriber_language", "model",
                ))
                self.assertEqual(tuple(one[key] for key in (
                    "transcriber_provider", "transcriber_command", "transcriber_language", "model",
                )), default_transcriber)
                self.assertEqual(tuple(two[key] for key in (
                    "transcriber_provider", "transcriber_command", "transcriber_language", "model",
                )), default_transcriber)

                core.save_transcriber_settings({
                    "transcriber_provider": "custom-command",
                    "transcriber_command": "caption-engine",
                    "transcriber_language": "en",
                    "model": "medium",
                })
                one = core.get_creator_settings(first)
                two = core.get_creator_settings(second)
                for creator_settings in (one, two):
                    self.assertEqual(tuple(creator_settings[key] for key in (
                        "transcriber_provider", "transcriber_command", "transcriber_language", "model",
                    )), ("custom-command", "caption-engine", "en", "medium"))
                self.assertEqual((one["layout"], one["output_format"]), ("Blur background", "16:9"))
                self.assertEqual((two["layout"], two["output_format"]),
                                 (autoclip.DEFAULTS["layout"], autoclip.DEFAULTS["output_format"]))
                self.assertEqual(
                    (two["clips_per_chunk"], two["chunk_min"], two["clip_duration"],
                     two["pre"], two["post"], two["min_score"],
                     two["capture_bitrate_kbps"], two["delete_rec"]),
                    (5, 12, 45, autoclip.DEFAULTS["pre"], autoclip.DEFAULTS["post"], 91, 12000, True),
                )
                self.assertEqual((one["profanity_filter_enabled"], one["profanity_audio_mode"]), (False, "mute"))
                self.assertEqual((two["profanity_filter_enabled"], two["profanity_audio_mode"]),
                                 (autoclip.DEFAULTS["profanity_filter_enabled"], autoclip.DEFAULTS["profanity_audio_mode"]))
                self.assertEqual(two["streamer_tag"], autoclip.DEFAULTS["streamer_tag"])

                with core._creator_db() as db:
                    stored = json.loads(db.execute(
                        "SELECT settings_json FROM creator_settings WHERE creator_id=?", (first,)
                    ).fetchone()["settings_json"])
                for shared_key in ("transcriber_provider", "transcriber_command", "transcriber_language",
                                   "model", "clips_per_chunk", "chunk_min", "clip_duration",
                                   "min_score", "capture_bitrate_kbps", "delete_rec", "cpu_threads", "language"):
                    self.assertNotIn(shared_key, stored)
                for profile_key in ("profanity_filter_enabled", "profanity_filter_words", "profanity_audio_mode"):
                    self.assertIn(profile_key, stored)
                self.assertEqual(stored["cam_x"], 14)
                self.assertEqual(stored["subtitle_style"], "Neon")
                self.assertEqual(core.default_settings["transcriber_provider"], "custom-command")

    def test_legacy_full_creator_rows_keep_visual_preferences_but_ignore_duplicated_shared_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            shared = autoclip.clean_cfg({
                "min_score": 73, "transcriber_provider": "faster-whisper",
                "transcriber_language": "en", "model": "medium",
                "clips_per_chunk": 1, "chunk_min": 6,
                "layout": "Fill (crop center)", "output_format": "4:5",
            })
            with patch.multiple(
                autoclip, _data_root=Path(directory),
                load_settings=MagicMock(return_value=shared),
                save_settings=MagicMock(), apply_storage_paths=MagicMock(),
                streamlink_available=MagicMock(return_value=True),
            ):
                core = autoclip.Core()
                core.push = MagicMock()
                creator_id = core.add_creator({"name": "Legacy creator", "target": "https://twitch.tv/legacy"})["creator"]["id"]
                legacy = autoclip.clean_cfg({
                    "cam_x": 17, "subtitle_style": "Neon", "subtitle_animation": "pop_in",
                    "transcriber_provider": "custom-command", "transcriber_command": "old-command",
                    "transcriber_language": "fr", "model": "small", "min_score": 99,
                    "clips_per_chunk": 8, "chunk_min": 15,
                    "layout": "Blur background", "output_format": "16:9",
                })
                with core._creator_db() as db:
                    db.execute("UPDATE creator_settings SET settings_json=? WHERE creator_id=?",
                               (json.dumps(legacy), creator_id))

                # Startup migration compacts old full-config rows without losing
                # creator-specific framing/subtitle values.
                core._init_creator_database()
                with core._creator_db() as db:
                    migrated = json.loads(db.execute(
                        "SELECT settings_json FROM creator_settings WHERE creator_id=?", (creator_id,)
                    ).fetchone()["settings_json"])
                for shared_key in ("transcriber_provider", "transcriber_command", "transcriber_language",
                                   "model", "min_score", "clips_per_chunk", "chunk_min"):
                    self.assertNotIn(shared_key, migrated)
                self.assertEqual(migrated["cam_x"], 17)
                self.assertEqual(migrated["subtitle_style"], "Neon")
                self.assertEqual(migrated["subtitle_animation"], "pop_in")
                self.assertEqual((migrated["layout"], migrated["output_format"]), ("Blur background", "16:9"))
                self.assertIn("profanity_filter_enabled", migrated)

                effective = core.get_creator_settings(creator_id)
                self.assertEqual((effective["cam_x"], effective["subtitle_style"], effective["subtitle_animation"]),
                                 (17, "Neon", "pop_in"))
                self.assertEqual((effective["transcriber_provider"], effective["transcriber_language"], effective["model"]),
                                 ("faster-whisper", "en", "medium"))
                self.assertEqual((effective["min_score"], effective["clips_per_chunk"], effective["chunk_min"]),
                                 (73, 1, 6))
                self.assertEqual((effective["layout"], effective["output_format"]), ("Blur background", "16:9"))

                core.save_creator_settings(creator_id, effective)
                with core._creator_db() as db:
                    compacted = json.loads(db.execute(
                        "SELECT settings_json FROM creator_settings WHERE creator_id=?", (creator_id,)
                    ).fetchone()["settings_json"])
                for shared_key in ("transcriber_provider", "transcriber_command", "transcriber_language",
                                   "model", "min_score", "clips_per_chunk", "chunk_min"):
                    self.assertNotIn(shared_key, compacted)
                for profile_key in ("profanity_filter_enabled", "profanity_filter_words", "profanity_audio_mode"):
                    self.assertIn(profile_key, compacted)
                self.assertEqual(compacted["cam_x"], 17)
                self.assertEqual(compacted["subtitle_style"], "Neon")

    def test_new_creator_uses_fresh_profile_defaults_not_previous_creator_framing_or_caption_style(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.multiple(
                autoclip, _data_root=Path(directory),
                load_settings=MagicMock(return_value=autoclip.clean_cfg({"layout": "Fill (crop center)", "output_format": "4:5"})),
                apply_storage_paths=MagicMock(),
                streamlink_available=MagicMock(return_value=True),
            ):
                core = autoclip.Core()
                core.push = MagicMock()
                first = core.add_creator({"name": "Creator One", "target": "https://twitch.tv/creatorone"})["creator"]["id"]
                second = core.add_creator({"name": "Creator Two", "target": "https://twitch.tv/creatortwo"})["creator"]["id"]
                core.save_creator_settings(first, {"cam_x": 11, "subtitle_style": "MrBeast", "font": "Lato",
                                                   "layout": "Blur background", "output_format": "9:16"})
                first_profile = core.get_creator_settings(first)
                new_profile = core.get_creator_settings(second)
                self.assertEqual(new_profile["cam_x"], autoclip.DEFAULTS["cam_x"])
                self.assertEqual(new_profile["subtitle_style"], autoclip.DEFAULTS["subtitle_style"])
                self.assertEqual(new_profile["font"], autoclip.DEFAULTS["font"])
                self.assertEqual((first_profile["layout"], first_profile["output_format"]),
                                 ("Blur background", "9:16"))
                self.assertEqual((new_profile["layout"], new_profile["output_format"]), ("Fill (crop center)", "4:5"))

    def test_delete_all_names_are_scoped_to_ready_or_manual_review_tab(self):
        with tempfile.TemporaryDirectory() as directory:
            ready = Path(directory) / "ready.mp4"
            review = Path(directory) / "review.mp4"
            posted = Path(directory) / "posted.mp4"
            for path in (ready, review, posted):
                path.write_bytes(b"video")
            autoclip.set_clip_needs_review(review, True)
            indexed = [
                {"name": path.name, "_path": str(path)}
                for path in (ready, review, posted)
            ]
            self.assertEqual(
                autoclip.delete_all_clip_names("clips", indexed=indexed,
                    posted={"posted.mp4": {}}, scheduled={}),
                ["ready.mp4"],
            )
            self.assertEqual(
                autoclip.delete_all_clip_names("review", indexed=indexed,
                    posted={}, scheduled={}),
                ["review.mp4"],
            )
            self.assertEqual(
                autoclip.delete_all_clip_names("scheduled", indexed=indexed,
                    posted={"posted.mp4": {}}, scheduled={"pending.mp4": {}}),
                ["pending.mp4", "posted.mp4"],
            )

    def test_creator_profile_cannot_be_removed_during_its_live_studio_capture(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {"creator_a": {
            "id": "creator_a", "name": "Creator A",
            "target": "https://www.twitch.tv/creator_a",
        }}
        core.creator_workers = {}
        core.creator_status = {}
        core.creator_engines = {}
        core.engine = types.SimpleNamespace(cfg={
            "mode": "live", "creator_id": "creator_a",
            "target": "https://www.twitch.tv/creator_a",
        })
        core.running = True
        core._save_creator_profiles = MagicMock()
        core.push = MagicMock()
        with self.assertRaisesRegex(ValueError, "Stop this creator's Live Studio capture"):
            core.remove_creator("creator_a")
        self.assertIn("creator_a", core.creators)
        core._save_creator_profiles.assert_not_called()

    def test_creator_profiles_are_validated_and_persisted_locally(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.multiple(
                autoclip, _data_root=Path(directory),
                load_settings=MagicMock(return_value=autoclip.clean_cfg({})),
                apply_storage_paths=MagicMock(),
                streamlink_available=MagicMock(return_value=True),
            ):
                core = autoclip.Core()
                core.push = MagicMock()
                result = core.add_creator({"name": "Creator One\n", "target": "https://twitch.tv/example"})
                creator_id = result["creator"]["id"]
                self.assertEqual(result["creator"]["name"], "Creator One")
                self.assertEqual(result["creator"]["phase"], "offline")
                reloaded = autoclip.Core()
                self.assertIn(creator_id, reloaded.creators)
                self.assertEqual(reloaded.creators[creator_id]["target"], "https://twitch.tv/example")
                with self.assertRaisesRegex(ValueError, "Stop this creator's live monitor"):
                    core.creator_workers[creator_id] = types.SimpleNamespace(is_alive=lambda: True)
                    core.remove_creator(creator_id)

    def test_creator_monitor_rejects_non_stream_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.multiple(
                autoclip, _data_root=Path(directory),
                load_settings=MagicMock(return_value=autoclip.clean_cfg({})),
                apply_storage_paths=MagicMock(),
                streamlink_available=MagicMock(return_value=True),
            ):
                core = autoclip.Core()
                with self.assertRaisesRegex(ValueError, "Twitch or YouTube"):
                    core.add_creator({"name": "Invalid", "target": "https://example.com/live"})

    def test_live_studio_can_start_multiple_selected_creators_as_independent_captures(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {"id": "creator_a", "name": "Creator A", "target": "https://twitch.tv/creator_a"},
            "creator_b": {"id": "creator_b", "name": "Creator B", "target": "https://twitch.tv/creator_b"},
        }
        core.creator_status = {}
        core.creator_workers = {}
        core.creator_engines = {}
        core.engine = None
        core.running = False
        saved_profiles = {
            "creator_a": {
                "framing_configured": True, "captions_configured": True,
                "cam_x": 71, "subtitle_position": "Center", "subtitle_style": "Neon",
            },
            "creator_b": {
                "framing_configured": True, "captions_configured": True,
                "cam_x": 28, "subtitle_position": "Top", "subtitle_style": "MrBeast",
            },
        }
        core.get_creator_settings = MagicMock(
            side_effect=lambda creator_id: autoclip.clean_cfg(saved_profiles[creator_id])
        )
        core.push = MagicMock()

        class FakeEngine:
            def __init__(self, cfg, emit):
                self.cfg = cfg
                self.emit = emit
                self.done = threading.Event()
                self.stop_flag = False
            def run(self):
                self.done.wait(3)
            def stop(self, force=False):
                self.stop_flag = True
                self.done.set()

        with patch.object(autoclip, "Engine", FakeEngine):
            try:
                result = core.start_creators(["creator_a", "creator_b", "creator_a"])
                self.assertEqual(result["started"], ["creator_a", "creator_b"])
                self.assertEqual(result["already_running"], [])
                creator_a_cfg = core.creator_engines["creator_a"].cfg
                creator_b_cfg = core.creator_engines["creator_b"].cfg
                self.assertEqual(creator_a_cfg["creator_id"], "creator_a")
                self.assertEqual(creator_b_cfg["creator_id"], "creator_b")
                self.assertEqual((creator_a_cfg["cam_x"], creator_a_cfg["subtitle_position"], creator_a_cfg["subtitle_style"]),
                                 (71, "Center", "Neon"))
                self.assertEqual((creator_b_cfg["cam_x"], creator_b_cfg["subtitle_position"], creator_b_cfg["subtitle_style"]),
                                 (28, "Top", "MrBeast"))
                self.assertEqual(core.get_creator_settings.call_args_list[0].args, ("creator_a",))
                self.assertEqual(core.get_creator_settings.call_args_list[1].args, ("creator_b",))
                self.assertEqual(sum(worker.is_alive() for worker in core.creator_workers.values()), 2)
                for creator_id in ("creator_a", "creator_b"):
                    started_at = core.creator_status[creator_id]["capture_started_at"]
                    self.assertGreater(started_at, 0)
                with patch.object(autoclip, "_clip_index", return_value=[]):
                    live_creators = {item["id"]: item for item in core.list_creators()}
                self.assertEqual(live_creators["creator_a"]["capture_started_at"],
                                 core.creator_status["creator_a"]["capture_started_at"])
                self.assertEqual(live_creators["creator_b"]["capture_started_at"],
                                 core.creator_status["creator_b"]["capture_started_at"])
            finally:
                core.stop_creators(["creator_a", "creator_b"], force=True)
                for worker in core.creator_workers.values():
                    worker.join(timeout=1)

    def test_live_studio_batch_capture_uses_creator_defaults_without_manual_visual_setup(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {"id": "creator_a", "name": "Creator A", "target": "https://twitch.tv/creator_a"},
            "creator_b": {"id": "creator_b", "name": "Creator B", "target": "https://twitch.tv/creator_b"},
        }
        core.creator_status = {}
        core.creator_workers = {}
        core.creator_engines = {}
        core.engine = None
        core.running = False
        # New profiles intentionally have not saved custom framing or captions.
        core.get_creator_settings = MagicMock(return_value=autoclip.clean_cfg({}))
        core.push = MagicMock()

        class FakeEngine:
            def __init__(self, cfg, emit):
                self.cfg = cfg
                self.emit = emit
                self.done = threading.Event()
                self.stop_flag = False
            def run(self):
                self.done.wait(3)
            def stop(self, force=False):
                self.stop_flag = True
                self.done.set()

        ids = ["creator_a", "creator_b"]
        with patch.object(autoclip, "Engine", FakeEngine):
            try:
                result = core.start_creators(ids)
                self.assertEqual(result["started"], ids)
                for creator_id in ids:
                    cfg = core.creator_engines[creator_id].cfg
                    self.assertFalse(cfg["framing_configured"])
                    self.assertFalse(cfg["captions_configured"])
                    self.assertIn("layout", cfg)
                    self.assertIn("subtitle_position", cfg)
            finally:
                core.stop_creators(ids, force=True)
                for worker in core.creator_workers.values():
                    worker.join(timeout=1)

    def test_live_studio_batch_capture_rejects_missing_creator_before_starting_any(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {"id": "creator_a", "name": "Creator A", "target": "https://twitch.tv/creator_a"},
        }
        core.creator_status = {}
        core.creator_workers = {}
        core.creator_engines = {}
        core.engine = None
        core.running = False
        core.get_creator_settings = MagicMock(return_value=autoclip.clean_cfg({}))
        core.push = MagicMock()

        with patch.object(autoclip, "Engine") as engine_factory:
            with self.assertRaisesRegex(ValueError, "no longer configured"):
                core.start_creators(["creator_a", "removed_creator"])
        self.assertEqual(core.creator_workers, {})
        engine_factory.assert_not_called()

    def test_live_studio_batch_capture_prechecks_capacity_without_partial_start(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            f"creator_{i}": {"id": f"creator_{i}", "name": f"Creator {i}", "target": f"https://twitch.tv/channel{i}"}
            for i in range(autoclip.MAX_ACTIVE_CREATOR_MONITORS + 1)
        }
        core.creator_status = {}
        core.creator_engines = {}
        core.creator_workers = {
            f"active_{i}": types.SimpleNamespace(is_alive=lambda: True)
            for i in range(autoclip.MAX_ACTIVE_CREATOR_MONITORS - 1)
        }
        core.engine = None
        core.running = False
        core.get_creator_settings = MagicMock(return_value=autoclip.clean_cfg({
            "framing_configured": True, "captions_configured": True,
        }))
        core.push = MagicMock()

        with patch.object(autoclip, "Engine") as engine_factory:
            with self.assertRaisesRegex(ValueError, "live capture slots"):
                core.start_creators(["creator_0", "creator_1"])
        engine_factory.assert_not_called()
        self.assertEqual(len(core.creator_workers), autoclip.MAX_ACTIVE_CREATOR_MONITORS - 1)

    def test_live_studio_batch_can_stop_only_the_selected_creator_captures(self):
        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {
            "creator_a": {"id": "creator_a", "name": "Creator A", "target": "https://twitch.tv/creator_a"},
            "creator_b": {"id": "creator_b", "name": "Creator B", "target": "https://twitch.tv/creator_b"},
        }
        engines = {}
        workers = {}
        for creator_id in ("creator_a", "creator_b"):
            engine = MagicMock()
            engine.stop_flag = False
            engine.stop.side_effect = lambda force=False, e=engine: setattr(e, "stop_flag", True)
            engines[creator_id] = engine
            workers[creator_id] = types.SimpleNamespace(is_alive=lambda: True)
        core.creator_engines = engines
        core.creator_workers = workers
        core.creator_status = {
            creator_id: {"phase": "recording", "clips": 0, "chunks": 2, "capture_started_at": 1234.5}
            for creator_id in engines
        }

        result = core.stop_creators(["creator_a"], force=False)
        self.assertEqual(result["stopping"], ["creator_a"])
        engines["creator_a"].stop.assert_called_once_with(force=False)
        engines["creator_b"].stop.assert_not_called()
        self.assertEqual(core.creator_status["creator_a"]["capture_started_at"], 1234.5)
        self.assertEqual(core.creator_status["creator_a"]["chunks"], 2)

    def test_live_studio_keeps_valid_focused_creator_and_rejects_stale_pins(self):
        root = Path(__file__).resolve().parents[1]
        app_source = (root / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        focus_source = (root / "dashboard" / "src" / "liveStudioState.ts").read_text(encoding="utf-8")
        self.assertIn("resolveFocusedCreatorId(workspace.creators", app_source)
        self.assertIn("pinnedId: pinnedCreatorId", app_source)
        self.assertIn("activeId: activeCaptureCreatorId", app_source)
        self.assertIn("const validIds = new Set(creators.map((creator) => creator.id));", focus_source)
        self.assertIn("hints.pinnedId", focus_source)
        self.assertIn("hints.activeId", focus_source)
        self.assertIn("if (id && validIds.has(id)) return id;", focus_source)
        self.assertIn("hints.settingsTarget", focus_source)

    def test_live_studio_exposes_multi_creator_capture_controls(self):
        root = Path(__file__).resolve().parents[1]
        api_source = (root / "autoclip.py").read_text(encoding="utf-8")
        app_source = (root / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        client_source = (root / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
        self.assertIn('path == "/api/creators/start-many"', api_source)
        self.assertIn('path == "/api/creators/stop-many"', api_source)
        self.assertIn('"/api/creators/start-many"', app_source)
        self.assertIn('"/api/creators/stop-many"', app_source)
        self.assertIn('"/api/creators/start-many"', client_source)
        self.assertIn('"/api/creators/stop-many"', client_source)
        self.assertIn("Start selected", app_source)
        self.assertIn("Select sources to capture", app_source)
        self.assertIn("Default framing and captions will be used", app_source)
        self.assertNotIn("creatorSetupReady", app_source)
        self.assertNotIn("Save framing and captions for this creator before starting capture.", app_source)

    def test_creator_monitors_share_media_folders_and_limit_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out_dir, src_dir = root / "out", root / "src"
            with patch.multiple(
                autoclip, _data_root=root, OUT=out_dir, SRC=src_dir, REC=src_dir,
                load_settings=MagicMock(return_value=autoclip.clean_cfg({})),
                save_settings=MagicMock(), apply_storage_paths=MagicMock(),
                streamlink_available=MagicMock(return_value=True),
            ):
                class FakeEngine:
                    def __init__(self, cfg, emit):
                        self.cfg = cfg
                        self.done = threading.Event()
                    def run(self):
                        # Keep the fake monitor alive until the test explicitly stops it.
                        self.done.wait()
                    def stop(self, force=False):
                        self.done.set()

                core = autoclip.Core()
                core.push = MagicMock()
                ids = [
                    core.add_creator({"name": f"Creator {i}", "target": f"https://twitch.tv/channel{i}"})["creator"]["id"]
                    for i in range(autoclip.MAX_ACTIVE_CREATOR_MONITORS + 1)
                ]
                with patch.object(autoclip, "Engine", FakeEngine):
                    try:
                        for creator_id in ids[:-1]:
                            core.start_creator(creator_id)
                        first = core.creator_engines[ids[0]].cfg
                        second = core.creator_engines[ids[1]].cfg
                        self.assertEqual(core.creator_engines[ids[0]].cfg.get("creator_id"), ids[0])
                        self.assertEqual(core.creator_engines[ids[1]].cfg.get("creator_id"), ids[1])
                        self.assertNotIn("creator_out_dir", first)
                        self.assertNotIn("creator_rec_dir", first)
                        self.assertNotIn("creator_out_dir", second)
                        self.assertNotIn("creator_rec_dir", second)
                        self.assertFalse((root / "creators").exists())
                        self.assertTrue(out_dir.is_dir())
                        self.assertTrue(src_dir.is_dir())
                        self.assertEqual(
                            sum(worker.is_alive() for worker in core.creator_workers.values()),
                            autoclip.MAX_ACTIVE_CREATOR_MONITORS,
                        )
                        with self.assertRaisesRegex(
                            ValueError, "live capture slots"
                        ):
                            core.start_creator(ids[-1])
                    finally:
                        for creator_id in ids:
                            if creator_id in core.creator_engines:
                                core.stop_creator(creator_id, force=True)
                        for worker in core.creator_workers.values():
                            worker.join(timeout=1)

    def test_legacy_creator_media_migrates_to_shared_out_and_src_without_touching_profile_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "Library"
            creator = root / "creators" / "ohnepixel_test" / "live"
            old_clip = creator / "clips" / "abcdef12_live_test_clip1.mp4"
            old_recording = creator / "recordings" / "source.ts"
            old_clip.parent.mkdir(parents=True)
            old_recording.parent.mkdir(parents=True)
            old_clip.write_bytes(b"rendered clip")
            old_clip.with_suffix(".txt").write_text("Title\n\nDescription", encoding="utf-8")
            old_recording.write_bytes(b"source recording")
            old_recording.with_suffix(".txt").write_text("source transcript", encoding="utf-8")
            legacy_rec = root / "rec" / "legacy_source.ts"
            legacy_rec.parent.mkdir(parents=True, exist_ok=True)
            legacy_rec.write_bytes(b"legacy default recording")
            legacy_vod_clip = root / "recorded-vods" / "clips" / "abcdef12_vod_old_clip1.mp4"
            legacy_vod_source = root / "recorded-vods" / "watch" / "source_vod.mp4"
            legacy_vod_clip.parent.mkdir(parents=True, exist_ok=True)
            legacy_vod_source.parent.mkdir(parents=True, exist_ok=True)
            legacy_vod_clip.write_bytes(b"old rendered VOD clip")
            legacy_vod_clip.with_suffix(".txt").write_text("Old VOD title\n\nOld VOD description", encoding="utf-8")
            legacy_vod_source.write_bytes(b"old VOD source")
            profile = root / "creators" / "creator_profiles.json"
            profile.parent.mkdir(parents=True, exist_ok=True)
            profile.write_text("[]", encoding="utf-8")

            core = object.__new__(autoclip.Core)
            core.push = MagicMock()
            out_dir, src_dir = root / "out", root / "src"
            with patch.multiple(
                autoclip, _data_root=root, OUT=out_dir, SRC=src_dir, REC=src_dir,
                DATABASE_FILE=root / "streamsnip.db",
            ), patch.object(autoclip, "_database_path", return_value=root / "streamsnip.db"):
                autoclip.save_clip_metadata(old_clip, "Migrated title", "Migrated description")
                result = core._migrate_shared_media()
                moved_clip = out_dir / old_clip.name
                moved_source = src_dir / old_recording.name
                moved_legacy_source = src_dir / legacy_rec.name
                moved_vod_clip = out_dir / legacy_vod_clip.name
                moved_vod_source = src_dir / legacy_vod_source.name
                self.assertEqual(result["errors"], 0)
                self.assertTrue(moved_clip.is_file())
                self.assertEqual(moved_clip.with_suffix(".txt").read_text(encoding="utf-8"), "Migrated title\n\nMigrated description")
                self.assertTrue(moved_source.is_file())
                self.assertTrue(moved_source.with_suffix(".txt").is_file())
                self.assertFalse(old_recording.with_suffix(".txt").exists())
                self.assertTrue(moved_legacy_source.is_file())
                self.assertTrue(moved_vod_clip.is_file())
                self.assertTrue(moved_vod_clip.with_suffix(".txt").is_file())
                self.assertTrue(moved_vod_source.is_file())
                self.assertFalse((root / "rec").exists())
                self.assertFalse((root / "recorded-vods").exists())
                self.assertFalse(old_clip.exists())
                self.assertFalse(old_recording.exists())
                self.assertTrue(profile.is_file(), "creator profile/config files must not be moved")
                self.assertFalse((root / "creators" / "ohnepixel_test").exists())
                with autoclip._database_connection() as db:
                    row = db.execute("SELECT clip_path,clip_name,title FROM clip_metadata WHERE clip_path=?", (str(moved_clip.resolve()),)).fetchone()
                self.assertEqual(row["clip_path"], str(moved_clip.resolve()))
                self.assertEqual(row["clip_name"], moved_clip.name)
                self.assertEqual(row["title"], "Migrated title")

    def test_main_clip_gallery_indexes_only_shared_output_and_keeps_creator_attribution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            core = object.__new__(autoclip.Core)
            core.lock = threading.RLock()
            core.creators = {"abcdef123456": {"id": "abcdef123456", "name": "Gallery Creator"}}
            with patch.object(autoclip, "_data_root", root / "data"), patch.object(autoclip, "OUT", root / "out"), patch.object(autoclip, "CORE", core):
                autoclip.OUT.mkdir(parents=True)
                files = [
                    (autoclip.OUT / "local_clip.mp4", "Local title"),
                    (autoclip.OUT / "abcdef12_live_stream_clip1.mp4", "Live title"),
                    (autoclip.OUT / "abcdef12_vod_recorded_clip1.mp4", "VOD title"),
                ]
                for video, title in files:
                    video.write_bytes(b"clip")
                    video.with_suffix(".txt").write_text(title + "\n\nCaption", encoding="utf-8")
                legacy = root / "data" / "creators" / "abcdef123456" / "live" / "clips"
                legacy.mkdir(parents=True)
                (legacy / "old_nested_clip.mp4").write_bytes(b"not indexed")
                autoclip.invalidate_clip_cache()
                items = autoclip.list_clips(limit=10)
                self.assertEqual(len(items), 3)
                live = next(item for item in items if item["name"] == files[1][0].name)
                vod = next(item for item in items if item["name"] == files[2][0].name)
                self.assertEqual(live["source"], "live")
                self.assertEqual(vod["source"], "vod")
                self.assertEqual(live["creator_name"], "Gallery Creator")
                self.assertEqual(vod["title"], "VOD title")
                self.assertEqual(autoclip.find_clip_path(live["name"]), files[1][0].resolve())
                self.assertEqual(autoclip.find_clip_path(vod["name"]), files[2][0].resolve())

    def test_custom_transcriber_config_defaults_to_local_and_accepts_cli_provider(self):
        defaults = autoclip.clean_cfg({})
        self.assertEqual(defaults["transcriber_provider"], "faster-whisper")
        custom = autoclip.clean_cfg({
            "transcriber_provider": "custom-command",
            "transcriber_command": "whisper-cli -f {input} -oj -of {output}",
            "transcriber_language": "en-US",
        })
        self.assertEqual(custom["transcriber_provider"], "custom-command")
        self.assertEqual(custom["transcriber_language"], "en-US")

    def test_custom_transcriber_parses_word_and_segment_json(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"transcriber_provider": "custom-command"}), lambda *_: None)
        word_result = engine._custom_transcript_words({
            "words": [{"start": 0.1, "end": 0.5, "word": "hello"}]
        })
        self.assertEqual(word_result, [(0.1, 0.5, "hello")])
        segment_result = engine._custom_transcript_words({
            "transcription": [{"from": 1000, "to": 3000, "text": "hello there"}]
        })
        self.assertEqual(segment_result, [(1.0, 2.0, "hello"), (2.0, 3.0, "there")])
        whisper_cpp_result = engine._custom_transcript_words({
            "transcription": [{"offsets": {"from": 2000, "to": 4000}, "text": "nested offsets"}]
        })
        self.assertEqual(whisper_cpp_result, [(2.0, 3.0, "nested"), (3.0, 4.0, "offsets")])

    def test_custom_transcriber_cli_runs_without_streamsnip_api_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.mp4"
            source.write_bytes(b"placeholder")
            script = root / "transcribe.py"
            script.write_text(
                "import json,sys\n"
                "json.dump({'words':[{'start':0.2,'end':0.7,'word':'custom'}]},"
                "open(sys.argv[2]+'.json','w',encoding='utf-8'))\n",
                encoding="utf-8",
            )
            command = f'"{sys.executable}" "{script}" "{{input}}" "{{output}}" "{{language}}"'
            cfg = autoclip.clean_cfg({
                "transcriber_provider": "custom-command",
                "transcriber_command": command,
                "transcriber_language": "en",
            })
            engine = autoclip.Engine(cfg, lambda *_: None)
            result = engine.transcribe(str(source))
        self.assertEqual(result, [(0.2, 0.7, "custom")])

    def test_profanity_normalizes_exclamation_obfuscation(self):
        self.assertEqual(autoclip._profanity_tokens("sh!t"), ["shit"])
        censored = autoclip.censor_transcript_words(
            [(1.0, 1.4, "sh!t")], enabled=True
        )
        self.assertEqual(censored[0][2], autoclip.PROFANITY_FILTER_MASK)

    def test_profanity_censor_does_not_hide_words_from_viral_scoring(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.ts"
            raw_words = [(1.0, 1.4, "that"), (1.5, 1.9, "was"), (2.0, 2.4, "damn")]
            engine = autoclip.Engine(autoclip.clean_cfg({"profanity_filter_enabled": True}), lambda *_: None)
            engine.transcribe = MagicMock(return_value=raw_words)
            engine.find_peaks = MagicMock(return_value=([], 10))
            engine.check = MagicMock()
            engine._process(str(source))
            self.assertEqual(engine.find_peaks.call_args.args[1], raw_words)
            censored = autoclip.censor_transcript_words(raw_words, enabled=True)
            self.assertEqual(censored[-1][2], autoclip.PROFANITY_FILTER_MASK)

    def test_creator_processing_waits_for_shared_transcription_slot(self):
        engine = autoclip.Engine(autoclip.clean_cfg({}), lambda *_: None)
        entered = threading.Event()
        engine._process = lambda _path: entered.set()
        autoclip.PROCESSING_LOCK.acquire()
        worker = threading.Thread(target=engine.process, args=("queued-segment.ts",))
        try:
            worker.start()
            self.assertFalse(entered.wait(0.1))
        finally:
            autoclip.PROCESSING_LOCK.release()
        self.assertTrue(entered.wait(1))
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())

    def test_analysis_window_has_five_minute_minimum_and_fifteen_minute_maximum(self):
        self.assertEqual(autoclip.DEFAULTS["chunk_min"], 5)
        self.assertEqual(autoclip.clean_cfg({})["chunk_min"], 5)
        self.assertEqual(autoclip.clean_cfg({"chunk_min": 1})["chunk_min"], 5)
        self.assertEqual(autoclip.clean_cfg({"chunk_min": 3})["chunk_min"], 5)
        self.assertEqual(autoclip.clean_cfg({"chunk_min": 7})["chunk_min"], 7)
        self.assertEqual(autoclip.clean_cfg({"chunk_min": 15})["chunk_min"], 15)
        self.assertEqual(autoclip.clean_cfg({"chunk_min": 30})["chunk_min"], 15)

    def test_streamsnip_terminal_warns_about_safe_shutdown(self):
        source = Path(__file__).resolve().parents[1] / "autoclip.py"
        content = source.read_text(encoding="utf-8")
        self.assertIn("Keep this terminal window OPEN while StreamSnip AI is running.", content)
        self.assertIn("click Quit inside StreamSnip AI and wait for it to shut down.", content)
        self.assertIn("Do NOT close this terminal directly.", content)
        self.assertIn("active recording, clip processing, or uploads.", content)

    def test_render_creates_matching_title_description_txt_and_combined_index(self):
        cfg = autoclip.clean_cfg({
            "compute_device": "cpu",
        })
        engine = autoclip.Engine(cfg, lambda *_: None)
        engine.ai_cfg_for_render = {"provider": "gemini", "gemini_api_key": "test-key", "gemini_model": "gemini-3.1-flash-lite", "metadata_copy_enabled": "false"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)

            def fake_run(command, cwd, **_kwargs):
                (Path(cwd) / command[-1]).write_bytes(b"test video")
                return types.SimpleNamespace(returncode=0, stderr="")

            with patch.object(autoclip, "OUT", output), \
                 patch.object(autoclip, "make_ass") as make_ass_mock, \
                 patch.object(autoclip, "run", side_effect=fake_run) as render_run, \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"),  \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]),  \
                 patch.object(autoclip, "load_ai_settings", return_value={
                     "provider": "gemini", "metadata_copy_enabled": "false"
                 }), \
                 patch.object(autoclip, "generate_social_copy", return_value={
                     "title": "The chat could not believe what happened",
                     "description": "A sudden turn leaves the streamer stunned and the chat reacting.",
                     "hashtags": ["#Shorts", "#Gaming"],
                 }) as copy:
                engine.out_dir = output
                caption_words = [
                    (10.1, 10.5, autoclip.PROFANITY_FILTER_MASK),
                    (10.5, 11.0, "was"),
                    (11.0, 11.5, "unbelievable!"),
                ]
                raw_words = [
                    (10.1, 10.5, "That"), (10.5, 11.0, "was"),
                    (11.0, 11.5, "unbelievable!"),
                ]
                engine.render(
                    "source_recording.mp4", 10, 18, caption_words,
                    "rendered_clip", metadata_words=raw_words
                )

            self.assertTrue((output / "rendered_clip.mp4").is_file())
            self.assertEqual(render_run.call_count, 1, "Rendering must not run a separate CTA audio-mix pass.")
            self.assertFalse((output / "rendered_clip.cta.wav").exists())
            self.assertEqual(copy.call_args.args[2]["provider"], "gemini")
            self.assertEqual(copy.call_args.args[0], "That was unbelievable!")
            self.assertEqual(make_ass_mock.call_args.args[0], caption_words)
            sidecar = (output / "rendered_clip.txt").read_text(encoding="utf-8")
            manifest = (output / "clips_metadata.txt").read_text(encoding="utf-8")
            self.assertEqual(sidecar.splitlines()[0], "The chat could not believe what happened")
            self.assertIn("A sudden turn leaves the streamer stunned", sidecar)
            self.assertIn("#Shorts #Gaming", sidecar)
            self.assertNotIn("Source: source_recording.mp4", sidecar)
            self.assertNotIn("Timestamp:", sidecar)
            self.assertIn("Clip: rendered_clip.mp4", manifest)
            self.assertIn("Source: source_recording.mp4", manifest)
            self.assertIn("Timestamp: 00:00:10 - 00:00:18", manifest)

    def test_find_peaks_snapshots_the_selected_highlight_provider_for_clip_copy(self):
        cfg = autoclip.clean_cfg({"compute_device": "cpu", "clips_per_chunk": 1})
        selected = {"provider": "gemini", "gemini_api_key": "test-key"}
        engine = autoclip.Engine(cfg, lambda *_: None)
        with patch.object(engine, "rms_per_second", return_value=autoclip.np.ones(12)), \
             patch.object(autoclip, "load_ai_settings", return_value=selected), \
             patch.object(autoclip, "select_moments", return_value=[]):
            picks, duration = engine.find_peaks("source.mp4", [])
        self.assertEqual((picks, duration), ([], 12))
        self.assertEqual(engine.ai_cfg_for_render["provider"], "gemini")
        self.assertEqual(engine.ai_cfg_for_render["gemini_api_key"], "test-key")
        with patch.object(engine, "rms_per_second", return_value=autoclip.np.ones(12)), \
             patch.object(autoclip, "load_ai_settings", return_value={"provider": "ollama"}) as reload_settings, \
             patch.object(autoclip, "select_moments", return_value=[]):
            engine.find_peaks("second-source.mp4", [])
        reload_settings.assert_not_called()

    def test_renderer_keeps_clip_with_review_copy_when_ai_metadata_generation_fails(self):
        cfg = autoclip.clean_cfg({"compute_device": "cpu", "profanity_filter_enabled": False})
        logs = []
        engine = autoclip.Engine(cfg, lambda kind, value: logs.append((kind, value)))
        engine.ai_cfg_for_render = {
            "provider": "gemini", "gemini_api_key": "test-key",
            "gemini_model": "gemini-3.1-flash-lite",
        }
        words = [(10.1+i*.1,10.2+i*.1,w) for i,w in enumerate(
            "The player rolls the car down the hill and everyone laughs after".split()
        )]
        fallback_copy = {
            "title": "The Car Rolls Downhill",
            "description": "The player rolls the car down the hill and everyone laughs after the sudden reversal.",
            "hashtags": ["#gaming"],
            "provider": "transcript fallback",
            "needs_review": True,
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            engine.out_dir = output
            def fake_run(command, cwd, **_kwargs):
                (Path(cwd) / command[-1]).write_bytes(b"test video")
                return types.SimpleNamespace(returncode=0, stderr="")
            with patch.object(autoclip, "OUT", output), \
                 patch.object(autoclip, "make_ass") as make_ass, \
                 patch.object(autoclip, "run", side_effect=fake_run) as ffmpeg, \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "generate_social_copy", side_effect=RuntimeError("Gemini timeout")) as copy, \
                 patch.object(autoclip, "build_transcript_fallback", return_value=fallback_copy) as fallback:
                engine.render("source_recording.mp4", 10, 18, words, "fallback_clip",
                              viral_score=92.4,
                              highlight_reason="A sudden reversal makes the selected beat unusually funny.")
            clip = output / "fallback_clip.mp4"
            self.assertTrue(clip.exists())
            self.assertTrue(clip.with_suffix(".txt").exists())
            self.assertTrue(autoclip.clip_needs_review(clip))
            self.assertFalse(autoclip.is_post_ready_clip(clip))
            make_ass.assert_called_once()
            ffmpeg.assert_called_once()
            copy.assert_called_once()
            self.assertEqual(copy.call_args.kwargs["viral_score"], 92.4)
            self.assertIn("sudden reversal", copy.call_args.kwargs["highlight_reason"])
            self.assertTrue(any("manual review" in str(value).lower() for _kind,value in logs))
            fallback.assert_called_once()
            self.assertIn("sudden reversal", fallback.call_args.args[2])

    def test_legacy_cta_settings_are_ignored_and_no_cta_overlay_is_written(self):
        cfg = autoclip.clean_cfg({
            "cta_enabled": True,
            "cta_text": "Subscribe for more clips",
            "cta_voice_enabled": True,
        })
        self.assertNotIn("cta_enabled", cfg)
        self.assertNotIn("cta_text", cfg)
        self.assertNotIn("cta_voice_enabled", cfg)
        with tempfile.TemporaryDirectory() as directory:
            ass_file = Path(directory) / "no-cta.ass"
            autoclip.make_ass([(0.0, 1.0, "Keep the original clip clean")], 0, 2,
                              ass_file, cfg)
            self.assertNotIn("Subscribe for more clips", ass_file.read_text(encoding="utf-8"))

    def test_clip_metadata_sidecar_and_combined_index(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            sidecar, manifest = autoclip.write_clip_metadata_files(
                output, "stream_clip1.mp4", "stream_recording.mp4", 12.8, 47.2,
                "That was unbelievable! The whole chat went crazy.",
                "@streamer"
            )
            self.assertEqual(sidecar, output / "stream_clip1.txt")
            self.assertEqual(manifest, output / "clips_metadata.txt")
            metadata = sidecar.read_text(encoding="utf-8")
            self.assertEqual(metadata.splitlines()[0], "That was unbelievable!")
            self.assertIn("\n\nThat was unbelievable! The whole chat went crazy.", metadata)
            self.assertIn("Clip from @streamer", metadata)
            self.assertIn("#shorts", metadata)
            self.assertNotIn("Clip: stream_clip1.mp4", metadata)
            self.assertNotIn("Source: stream_recording.mp4", metadata)
            self.assertNotIn("Timestamp:", metadata)
            index_before = manifest.read_text(encoding="utf-8")
            self.assertIn("Clip: stream_clip1.mp4", index_before)
            self.assertIn("Source: stream_recording.mp4", index_before)
            self.assertIn("Timestamp: 00:00:12 - 00:00:47", index_before)
            autoclip.write_clip_metadata_files(
                output, "stream_clip2.mp4", "stream_recording.mp4", 65, 91,
                "Another great moment.", "@streamer"
            )
            index = manifest.read_text(encoding="utf-8")
            self.assertIn("Clip: stream_clip1.mp4", index)
            self.assertIn("Clip: stream_clip2.mp4", index)

    def test_clip_metadata_fallback_when_no_speech_is_detected(self):
        metadata = autoclip.build_clip_metadata_text(
            "gameplay_clip1.mp4", "my_gameplay_recording.mp4", 0, 8, ""
        )
        self.assertEqual(metadata.splitlines()[0], "Highlight from my gameplay recording")
        self.assertIn("No speech transcript was detected.", metadata)


    def test_zernio_failed_upload_stays_in_library_and_confirmed_schedule_moves_view(self):
        with tempfile.TemporaryDirectory() as directory:
            library = Path(directory) / "Library"
            out, src = library / "out", library / "src"
            out.mkdir(parents=True)
            clip = out / "abcdef12_live_zernio_flow_clip1.mp4"
            clip.write_bytes(b"rendered video")
            clip.with_suffix(".txt").write_text("Specific title\n\nSpecific description.", encoding="utf-8")
            config = {
                "schedule_minutes": 5,
                "connections": [{"id": "sim-connection", "api_key": "not-used",
                    "accounts": [{"id": "sim-account", "platform": "instagram",
                        "is_active": True, "provider_enabled": True, "posting_enabled": True}]}],
            }
            logs = []
            state = {"success": False}

            class FakeMultiPublisher:
                def __init__(self, success, on_scheduled):
                    self.success, self.on_scheduled = success, on_scheduled
                def refresh_expired(self):
                    return None
                def publish_one(self, path, schedule_minutes=None, accounts=None, caption_override=None):
                    if not self.success:
                        raise RuntimeError("simulated Zernio rejection")
                    record = {"connection_id": "sim-connection", "account_id": "sim-account",
                        "platform": "instagram", "post_id": "sim-post",
                        "scheduled_for": "2026-12-01T10:00:00Z", "status": "scheduled"}
                    self.on_scheduled(Path(path).name, ["instagram:sim-account"], [record])
                    return {"succeeded": ["sim-connection:sim-account"], "failed": [],
                            "scheduled_records": [record]}

            with patch.multiple(autoclip, _data_root=library, OUT=out, SRC=src, REC=src,
                    DATABASE_FILE=library / "streamsnip.db",
                    ZERNIO_IDEMPOTENCY_FILE=library / "zernio_idempotency.json"), \
                 patch.object(autoclip, "ZernioMultiPublisher", FakeMultiPublisher), \
                 patch.object(autoclip, "ZERNIO_AVAILABLE", True), \
                 patch.object(autoclip, "is_post_ready_clip", side_effect=lambda path: Path(path).is_file()):
                autoclip.invalidate_clip_cache()
                core = object.__new__(autoclip.Core)
                core.lock = threading.RLock()
                core.push = logs.append
                core.posting = {"active": False, "total": 0, "completed": 0, "current": "",
                    "started": None, "done": 0, "last_name": "", "errors": 0}
                core._config_for = lambda: config
                core._configured_zernio_connections = lambda cfg: cfg["connections"]
                core._make_publisher = lambda *_args, **_kwargs: FakeMultiPublisher(
                    state["success"],
                    lambda name, destinations, records=None: autoclip.record_zernio_scheduled(name, destinations, records),
                )
                core.publish_clips([clip.name],
                    account_ids=[{"connection_id": "sim-connection", "account_id": "sim-account"}],
                    auto_schedule=True)
                for thread in threading.enumerate():
                    if thread.name == "zernio-batch":
                        thread.join(timeout=10)
                self.assertIn(clip.name, [item["name"] for item in autoclip.list_clips(clip_tab="clips")])
                self.assertNotIn(clip.name, [item["name"] for item in autoclip.list_clips(clip_tab="scheduled")])
                self.assertEqual(core.posting["errors"], 1)

                state["success"] = True
                core.publish_clips([clip.name],
                    account_ids=[{"connection_id": "sim-connection", "account_id": "sim-account"}],
                    auto_schedule=True)
                for thread in threading.enumerate():
                    if thread.name == "zernio-batch":
                        thread.join(timeout=10)
                self.assertNotIn(clip.name, [item["name"] for item in autoclip.list_clips(clip_tab="clips")])
                self.assertIn(clip.name, [item["name"] for item in autoclip.list_clips(clip_tab="scheduled")])
                self.assertTrue(clip.is_file(), "the scheduled MP4 remains in shared Library/out")
                self.assertEqual(core.posting["completed"], 1)

    def test_review_clips_are_only_listed_in_review_tab_not_ready_clips(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "Library"
            out = root / "out"
            out.mkdir(parents=True)
            ready = out / "abcdef12_live_ready_clip1.mp4"
            review = out / "abcdef12_live_review_clip1.mp4"
            ready.write_bytes(b"rendered ready clip")
            review.write_bytes(b"rendered review clip")
            autoclip.set_clip_needs_review(review, True)
            with patch.multiple(
                autoclip, _data_root=root, OUT=out, SRC=root / "src", REC=root / "src",
                DATABASE_FILE=root / "streamsnip.db",
                ZERNIO_IDEMPOTENCY_FILE=root / "zernio_idempotency.json",
            ):
                autoclip.invalidate_clip_cache()
                clips = autoclip.list_clips(clip_tab="clips")
                review_clips = autoclip.list_clips(clip_tab="review")
                self.assertEqual([item["name"] for item in clips], [ready.name])
                self.assertEqual([item["name"] for item in review_clips], [review.name])
            autoclip.invalidate_clip_cache()

    def test_review_marker_blocks_manual_zernio_batch_until_copy_is_approved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "Library"
            out = root / "out"
            out.mkdir(parents=True)
            clip = out / "abcdef12_live_review_clip1.mp4"
            clip.write_bytes(b"rendered video")
            clip.with_suffix(".txt").write_text("Specific title\n\nSpecific description.", encoding="utf-8")
            with patch.multiple(autoclip, _data_root=root, OUT=out, SRC=root / "src", REC=root / "src"):
                autoclip.set_clip_needs_review(clip, True)
                self.assertTrue(autoclip.is_fully_rendered_clip(clip))
                self.assertFalse(autoclip.is_post_ready_clip(clip))
                core = object.__new__(autoclip.Core)
                core.lock = threading.RLock()
                core.push = MagicMock()
                core.posting = {"active": False, "total": 0, "completed": 0, "current": ""}
                core._config_for = lambda: {
                    "connections": [{"id": "connection-1", "accounts": [
                        {"id": "ig-1", "platform": "instagram", "is_active": True,
                         "provider_enabled": True, "posting_enabled": True}
                    ]}],
                    "schedule_minutes": 5,
                }
                core._configured_zernio_connections = lambda cfg: cfg["connections"]
                core._make_publisher = lambda *_args, **_kwargs: object()
                with patch.object(autoclip, "ZERNIO_AVAILABLE", True):
                    with self.assertRaisesRegex(ValueError, "No fully rendered clips are ready to publish"):
                        core.publish_clips(
                            [clip.name],
                            account_ids=[{"connection_id": "connection-1", "account_id": "ig-1"}],
                            auto_schedule=True,
                        )
                self.assertFalse(core.posting["active"])

    def test_publishing_auto_post_defaults_to_off_and_submit_obeys_toggle(self):
        core = object.__new__(autoclip.Core)
        core.publishing = {
            "provider": "zernio",
            "zernio": {"api_key": "secret", "instagram_id": "account"},
        }
        publisher = core._make_publisher("zernio")
        self.assertFalse(publisher.enabled)
        with patch("zernio_poster.threading.Thread") as thread:
            publisher.submit("clip.mp4")
            thread.assert_not_called()

        core.publishing["zernio"]["auto_post"] = True
        publisher = core._make_publisher("zernio")
        self.assertTrue(publisher.enabled)
        with patch("zernio_poster.threading.Thread") as thread:
            publisher.submit("clip.mp4")
            thread.assert_called_once()

    def test_zernio_manual_publish_propagates_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            video.write_bytes(b"video")
            logs = []
            publisher = ZernioPublisher(logs.append, {"instagram_id": "account"})
            publisher._upload = MagicMock(side_effect=RuntimeError("upload failed"))
            with self.assertRaisesRegex(RuntimeError, "upload failed"):
                publisher.publish_one(video)
            self.assertTrue(any("Zernio error" in line for line in logs))

    def test_publish_queue_accepts_creator_live_and_vod_clip_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            core = object.__new__(autoclip.Core)
            core.lock = threading.RLock()
            core.creators = {"creator_publish": {"id": "creator_publish", "name": "Publish Creator"}}
            core.publishing = {"zernio": {"api_key": "test-key", "accounts": {"instagram": "ig-account"}}}
            core.posting = {"active": False, "total": 0, "completed": 0, "current": "", "started": 0,
                            "done": 0, "last_name": "", "errors": 0}
            core.push = MagicMock()
            publisher = MagicMock()
            core._make_publisher = MagicMock(return_value=publisher)

            class InlineThread:
                def __init__(self, target, **_kwargs):
                    self.target = target
                def start(self):
                    self.target()

            with patch.object(autoclip, "_data_root", root / "data"), patch.object(autoclip, "OUT", root / "main"), patch.object(autoclip, "CORE", core), patch.object(autoclip.threading, "Thread", InlineThread):
                autoclip.OUT.mkdir(parents=True, exist_ok=True)
                clip = autoclip.OUT / "creator_p_live_clip1.mp4"
                clip.write_bytes(b"video")
                with self.assertRaisesRegex(ValueError, "fully rendered"):
                    core.publish_clips(
                        [clip.name], account_ids={"instagram": "ig-account"}
                    )
                publisher.publish_one.assert_not_called()
                clip.with_suffix(".txt").write_text("Completed title\n\nCompleted description", encoding="utf-8")
                autoclip.invalidate_clip_cache()
                result = core.publish_clips(
                    [clip.name],
                    caption_overrides={clip.name: "Edited title\n\nEdited description"},
                    account_ids={"instagram": "ig-account"},
                )
            self.assertEqual(result["queued"], 1)
            self.assertEqual(publisher.publish_one.call_args.args[0], clip.resolve())
            self.assertEqual(publisher.publish_one.call_args.kwargs["caption_override"], "Edited title\n\nEdited description")
            self.assertEqual(publisher.publish_one.call_args.kwargs["accounts"], {"instagram": "ig-account"})
            self.assertEqual(core.posting["completed"], 1)

    def test_zernio_direct_publish_supports_multiple_platforms_and_keeps_profanity_postable(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            video.write_bytes(b"video")
            publisher = ZernioPublisher(lambda _: None, {"api_key": "test-key"})
            publisher._upload = MagicMock(return_value="https://media.example/clip.mp4")
            publisher._json_request = MagicMock(return_value={"data": {"post": {
                "status": "published",
                "platforms": [
                    {"platform": "instagram", "accountId": "ig-account", "status": "published"},
                    {"platform": "facebook", "accountId": "fb-account", "status": "published"},
                ],
            }}})
            publisher.publish_one(
                video,
                accounts={"instagram": "ig-account", "facebook": "fb-account"},
                caption_override="That was damn wild!\n\nThe streamer could not believe it.",
            )
            body = publisher._json_request.call_args.args[2]
            self.assertEqual(body["content"], "That was damn wild!\n\nThe streamer could not believe it.")
            self.assertEqual({item["platform"] for item in body["platforms"]}, {"instagram", "facebook"})
            facebook = next(item for item in body["platforms"] if item["platform"] == "facebook")
            self.assertEqual(facebook["platformSpecificData"]["contentType"], "reel")

    def test_zernio_accounts_returns_supported_video_social_platforms(self):
        publisher = ZernioPublisher(lambda _: None)
        publisher._json_request = MagicMock(return_value={"data": {"accounts": [
            {"platform": "tiktok", "accountId": "tt1", "username": "creator"},
            {"platform": "facebook", "accountId": "fb1", "displayName": "Page"},
            {"platform": "whatsapp", "accountId": "wa1"},
            {"platform": "youtube", "accountId": "yt1"},
        ]}})
        accounts = publisher.accounts()
        self.assertEqual({item["platform"] for item in accounts}, {"facebook", "youtube"})

    def test_zernio_empty_success_response_is_valid(self):
        publisher = ZernioPublisher(lambda _: None)
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b""
        with patch("zernio_poster.safe_urlopen", return_value=response):
            result = publisher._json_request("POST", "https://zernio.com/api/v1/posts")
        self.assertEqual(result, {})

    def test_zernio_transient_dns_failure_is_retried(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data": []}'
        dns_error = __import__("urllib.error").error.URLError(
            __import__("socket").gaierror(11001, "getaddrinfo failed")
        )
        publisher = ZernioPublisher(lambda _: None)
        with patch("zernio_poster.safe_urlopen", side_effect=[dns_error, response]) as urlopen, \
             patch("zernio_poster.time.sleep") as sleep:
            result = publisher._json_request("GET", "https://zernio.com/api/v1/accounts")
        self.assertEqual(result, {"data": []})
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once()

    def test_zernio_persistent_dns_failure_is_actionable(self):
        dns_error = __import__("urllib.error").error.URLError(
            __import__("socket").gaierror(11001, "getaddrinfo failed")
        )
        publisher = ZernioPublisher(lambda _: None)
        with patch("zernio_poster.safe_urlopen", side_effect=dns_error), \
             patch("zernio_poster.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "DNS lookup failed after 3 attempts"):
                publisher._json_request("GET", "https://zernio.com/api/v1/accounts")

    def test_gemini_model_discovery_includes_every_api_model_advertising_generate_content(self):
        response = {
            "models": [
                {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-robotics-er-1.5-preview", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-image-preview", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
            ]
        }
        with patch.object(ai_highlights, "_json_request", return_value=response):
            models = ai_highlights._gemini_available_models("key")
        self.assertIn("gemini-3.8-flash", models)
        self.assertIn("gemini-2.5-pro", models)
        self.assertIn("gemini-2.5-flash", models)
        self.assertIn("gemini-image-preview", models)
        self.assertIn("gemini-robotics-er-1.5-preview", models)
        self.assertNotIn("gemini-embedding-001", models)

    def test_gemini_model_discovery_does_not_truncate_usable_models(self):
        response = {"models": [
            {"name": f"models/gemini-test-{index}-flash",
             "supportedGenerationMethods": ["generateContent"]}
            for index in range(12)
        ]}
        with patch.object(ai_highlights, "_json_request", return_value=response):
            models = ai_highlights._gemini_available_models("key")
        self.assertEqual(len(models), 12)

    def test_gemini_model_discovery_follows_api_pagination(self):
        requests = []

        def fake_request(url, payload=None, headers=None, timeout=90):
            requests.append(url)
            if len(requests) == 1:
                return {
                    "models": [{
                        "name": "models/gemini-page-one",
                        "supportedGenerationMethods": ["generateContent"],
                    }],
                    "nextPageToken": "page-two-token",
                }
            return {
                "models": [{
                    "name": "models/gemini-page-two",
                    "supportedGenerationMethods": ["generateContent"],
                }],
            }

        with patch.object(ai_highlights, "_json_request", side_effect=fake_request):
            models = ai_highlights._gemini_available_models("key")
        self.assertEqual(set(models), {"gemini-page-one", "gemini-page-two"})
        self.assertEqual(len(requests), 2)
        self.assertIn("pageToken=page-two-token", requests[1])

    def test_gemini_connection_test_checks_generation(self):
        response = {"candidates": [{"content": {"parts": [{"text": "STREAMSNIP_OK"}]}}]}
        with patch.object(ai_highlights, "_gemini_available_models", return_value=["gemini-2.5-flash"]), \
             patch.object(ai_highlights, "_json_request", return_value=response) as request:
            result = ai_highlights.test_provider("gemini", {
                "gemini_api_key": "secret", "gemini_model": "gemini-3.8-flash",
            })
        self.assertTrue(result["ok"])
        self.assertEqual(result["model"], "gemini-2.5-flash")
        self.assertIn("generateContent", request.call_args.args[0])
        self.assertIn("gemini-2.5-flash", request.call_args.args[0])
        self.assertNotIn("secret", str(result))

    def test_gemini_connection_test_retries_each_model_three_times(self):
        failure = ai_highlights.AIProviderError("HTTP 404: retired", retryable=True)
        success = {"candidates": [{"content": {"parts": [{"text": "STREAMSNIP_OK"}]}}]}
        with patch.object(ai_highlights, "_gemini_available_models",
                          return_value=["gemini-3.8-flash", "gemini-backup-flash"]), \
             patch.object(ai_highlights, "_json_request",
                          side_effect=[failure, failure, failure, success]) as request, \
             patch.object(ai_highlights.time, "sleep"):
            result = ai_highlights.test_provider("gemini", {
                "gemini_api_key": "secret", "gemini_model": "gemini-3.8-flash",
            })
        self.assertEqual(result["model"], "gemini-backup-flash")
        self.assertEqual(request.call_count, 4)
        first_urls = [call.args[0] for call in request.call_args_list[:3]]
        self.assertTrue(all("gemini-3.8-flash" in url for url in first_urls))

    def test_huggingface_connection_test_checks_auth_and_inference(self):
        responses = [
            {"type": "user"},
            {"choices": [{"message": {"content": "STREAMSNIP_OK"}}]},
        ]
        with patch.object(ai_highlights, "_json_request", side_effect=responses) as request:
            result = ai_highlights.test_provider("huggingface", {
                "huggingface_token": "hf_secret",
                "huggingface_model": ai_highlights.DEFAULT_HUGGINGFACE_MODEL,
            })
        self.assertTrue(result["ok"])
        self.assertEqual(request.call_count, 2)
        self.assertIn("whoami-v2", request.call_args_list[0].args[0])
        self.assertIn("chat/completions", request.call_args_list[1].args[0])
        self.assertNotIn("hf_secret", str(result))

    def test_huggingface_connection_test_explains_rejected_token(self):
        with patch.object(ai_highlights, "_json_request",
                          side_effect=ai_highlights.AIProviderError("HTTP 401: invalid token")):
            with self.assertRaisesRegex(ai_highlights.AIProviderError, "Create a new token"):
                ai_highlights.test_provider("huggingface", {
                    "huggingface_token": "hf_invalid",
                    "huggingface_model": ai_highlights.DEFAULT_HUGGINGFACE_MODEL,
                })

    def test_gemini_connection_test_explains_rejected_key(self):
        with patch.object(ai_highlights, "_gemini_available_models",
                          side_effect=ai_highlights.AIProviderError("HTTP 403: forbidden")):
            with self.assertRaisesRegex(ai_highlights.AIProviderError, "Gemini rejected this API key"):
                ai_highlights.test_provider("gemini", {
                    "gemini_api_key": "invalid", "gemini_model": "gemini-3.8-flash",
                })

    def test_retired_huggingface_default_is_migrated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text(__import__("json").dumps({
                "huggingface_model": "Qwen/Qwen2.5-7B-Instruct-1M",
            }), encoding="utf-8")
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                settings = autoclip.load_ai_settings()
        self.assertEqual(settings["huggingface_model"], ai_highlights.DEFAULT_HUGGINGFACE_MODEL)

    def test_legacy_gemini_model_id_is_preserved_until_the_api_catalog_is_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text(__import__("json").dumps({
                "gemini_model": "gemini-2.5-flash",
            }), encoding="utf-8")
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                settings = autoclip.load_ai_settings()
        self.assertEqual(settings["gemini_model"], "gemini-2.5-flash")

    def test_ai_settings_default_to_free_gemini_flash_lite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                settings = autoclip.load_ai_settings()
        self.assertEqual(settings["provider"], "gemini")
        self.assertEqual(settings["gemini_model"], "gemini-3.1-flash-lite")

    def test_ai_settings_preserve_an_explicit_saved_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text('{"provider": "openai"}', encoding="utf-8")
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                settings = autoclip.load_ai_settings()
        self.assertEqual(settings["provider"], "openai")

    def test_streamer_credit_infers_supported_channel_handles(self):
        for target, expected in (
            ("https://www.twitch.tv/Ninja/live", "@Ninja"),
            ("https://www.youtube.com/@MrBeast/streams", "@MrBeast"),
            ("https://youtube.com/c/CreatorName", "@CreatorName"),
            ("https://m.youtube.com/user/LegacyCreator", "@LegacyCreator"),
        ):
            with self.subTest(target=target):
                self.assertEqual(
                    autoclip.streamer_credit({"target": target, "streamer_tag": ""}),
                    expected,
                )
        self.assertEqual(
            autoclip.streamer_credit({"target": "https://twitch.tv/Ninja", "streamer_tag": "My channel"}),
            "My channel",
        )
        self.assertEqual(
            autoclip.streamer_credit({"target": "https://twitch.tv/Ninja", "streamer_tag": "#clips"}),
            "@Ninja",
        )

    def test_ai_settings_preserve_explicit_gemini_31_flash_lite_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text(__import__("json").dumps({
                "provider": "gemini",
                "gemini_model": "gemini-3.1-flash-lite",
            }), encoding="utf-8")
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                settings = autoclip.load_ai_settings()
        self.assertEqual(settings["gemini_model"], "gemini-3.1-flash-lite")

    def test_common_hype_words_are_not_scored(self):
        for word in ("what", "actually", "literally", "hello", "stop", "mad", "gas", "clean", "peak", "send"):
            self.assertNotIn(word, autoclip.HYPE_WORDS)

    def test_graceful_live_stop_keeps_producers_running_until_close(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"mode": "live"}
        engine.stop_flag = False
        engine.abort = False
        engine.ai_cancel = __import__("threading").Event()
        process = MagicMock()
        process.poll.return_value = None
        process.pid = None
        process.wait.return_value = 0
        engine.procs = [process]

        engine.stop(force=False)

        process.terminate.assert_not_called()
        self.assertTrue(engine.stop_flag)
        self.assertFalse(engine.abort)

    def test_graceful_live_stop_force_terminates_producers(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"mode": "live"}
        engine.stop_flag = False
        engine.abort = False
        engine.ai_cancel = __import__("threading").Event()
        process = MagicMock()
        process.poll.return_value = None
        process.pid = None
        process.wait.return_value = 0
        engine.procs = [process]

        engine.stop(force=True)

        process.terminate.assert_called_once_with()
        self.assertTrue(engine.abort)

    def test_force_shutdown_escalates_a_stuck_child(self):
        process = MagicMock()
        process.poll.return_value = None
        process.pid = None
        process.wait.side_effect = [__import__("subprocess").TimeoutExpired("child", 1), 0]

        autoclip.terminate_process_tree(process, force=True, timeout=0.01)

        process.terminate.assert_called_once_with()
        process.kill.assert_called_once_with()

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows native shell shutdown")
    def test_native_close_request_writes_shell_signal_without_window_handle(self):
        with tempfile.TemporaryDirectory() as root:
            environment = {"STREAMSNIP_NATIVE_HOST": "1", "LOCALAPPDATA": root}
            with patch.dict(autoclip.os.environ, environment):
                with patch.object(autoclip, "find_native_shell_ancestor_pid", return_value=0):
                    self.assertTrue(autoclip.close_native_shell_window())
            marker = Path(root) / "StreamSnip AI" / "desktop-shell-close.requested"
            self.assertTrue(marker.is_file())

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows native shell shutdown")
    def test_native_backend_shutdown_requests_graceful_parent_window_close(self):
        with tempfile.TemporaryDirectory() as root:
            environment = {"STREAMSNIP_NATIVE_HOST": "1", "LOCALAPPDATA": root}
            with patch.dict(autoclip.os.environ, environment):
                with patch.object(autoclip, "find_native_shell_ancestor_pid", return_value=4321):
                    with patch.object(autoclip, "close_native_shell_window", return_value=True) as close_shell:
                        with patch.object(autoclip, "_native_shell_process_alive", return_value=False):
                            with patch.object(autoclip.subprocess, "run") as run:
                                self.assertTrue(autoclip.terminate_native_shell_parent())
            close_shell.assert_called_once_with()
            run.assert_not_called()

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows native shell shutdown")
    def test_native_backend_respects_shell_owned_shutdown_marker(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / "StreamSnip AI" / "desktop-shell-shutdown.requested"
            marker.parent.mkdir(parents=True)
            marker.write_text("test", encoding="utf-8")
            environment = {"STREAMSNIP_NATIVE_HOST": "1", "LOCALAPPDATA": root}
            with patch.dict(autoclip.os.environ, environment):
                with patch.object(autoclip, "find_native_shell_ancestor_pid", return_value=4321):
                    with patch.object(autoclip, "close_native_shell_window") as close_shell:
                        self.assertFalse(autoclip.terminate_native_shell_parent())
            close_shell.assert_not_called()

    def test_core_shutdown_stops_engine_children_before_waiting(self):
        core = object.__new__(autoclip.Core)
        core.lock = __import__("threading").RLock()
        core.engine = MagicMock()
        core.worker = MagicMock()
        core.worker.is_alive.return_value = True
        core.running = True
        core.phase = "recording"
        core.status = "Recording"
        core.progress = 50

        with patch.object(autoclip, "shutdown_child_processes") as shutdown_children:
            core.shutdown()

        core.engine.stop.assert_called_once_with(force=True)
        core.worker.join.assert_called_once_with(timeout=6)
        self.assertEqual(shutdown_children.call_count, 2)
        self.assertFalse(core.running)

    def test_zernio_immediate_success_moves_clip_to_posted_callback(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            video.write_bytes(b"video")
            callback = MagicMock()
            publisher = ZernioPublisher(lambda *_: None, {"api_key": "test", "enabled": True},
                                        on_success=callback)
            publisher.accounts_map = {"instagram": "account"}
            publisher._upload = MagicMock(return_value="https://cdn.invalid/clip.mp4")
            publisher._json_request = MagicMock(return_value={"data": {"post": {
                "status": "published",
                "platforms": [
                    {"platform": "instagram", "accountId": "account", "status": "published"}
                ],
            }}})
            publisher._publish(video, raise_errors=True)
            callback.assert_called_once_with(video, ["instagram:account"], [{
                "account_id": "account", "platform": "instagram", "post_id": "",
                "scheduled_for": None, "published_at": None, "status": "published",
            }])

    def test_zernio_scheduled_post_does_not_claim_it_is_already_posted(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            video.write_bytes(b"video")
            callback = MagicMock()
            scheduled_callback = MagicMock()
            publisher = ZernioPublisher(lambda *_: None, {"api_key": "test", "enabled": True},
                                        on_success=callback, on_scheduled=scheduled_callback)
            publisher.accounts_map = {"instagram": "account"}
            publisher.schedule_minutes = 10
            publisher._upload = MagicMock(return_value="https://cdn.invalid/clip.mp4")
            publisher._json_request = MagicMock(return_value={"data": {"post": {
                "status": "scheduled",
                "platforms": [
                    {"platform": "instagram", "accountId": "account", "status": "scheduled"}
                ],
            }}})
            publisher._publish(video, raise_errors=True)
            callback.assert_not_called()
            scheduled_callback.assert_called_once_with(video, ["instagram:account"], [{
                "account_id": "account", "platform": "instagram", "post_id": "",
                "scheduled_for": None, "published_at": None, "status": "scheduled",
            }])

    def test_zernio_upload_streams_file_instead_of_reading_all_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            video.write_bytes(b"video-data")
            publisher = ZernioPublisher(lambda _: None)
            publisher._json_request = MagicMock(side_effect=[
                {"uploadUrl": "https://upload.invalid/video", "publicUrl": "https://cdn.invalid/video.mp4"}
            ])
            uploaded = {}
            def fake_urlopen(request, timeout):
                uploaded["header"] = request.get_header("Content-length")
                uploaded["reader"] = request.data.read()
                return __import__("contextlib").nullcontext(MagicMock())

            with patch.object(autoclip.urllib.request, "urlopen", side_effect=fake_urlopen):
                with patch.object(__import__("zernio_poster"), "safe_urlopen", side_effect=fake_urlopen):
                    with patch("url_security.socket.getaddrinfo", side_effect=lambda hostname, port, **_kwargs: [
                        (2, 1, 6, "", ("8.8.8.8", port))
                    ]):
                        public_url = publisher._upload(video)

            self.assertEqual(public_url, "https://cdn.invalid/video.mp4")
            self.assertEqual(uploaded["header"], "10")
            self.assertEqual(uploaded["reader"], b"video-data")

    def test_cuda_model_failure_retries_on_cpu_int8(self):
        attempts = []

        def fake_model(name, device, compute_type):
            attempts.append((name, device, compute_type))
            if device == "cuda":
                raise RuntimeError("CUDA unavailable")
            return object()

        old_model, old_key = autoclip._model, autoclip._model_key
        autoclip._model = autoclip._model_key = None
        try:
            engine = autoclip.Engine(autoclip.clean_cfg({}), lambda *_: None)
            with patch.object(autoclip, "preferred_speech_device", return_value="cuda"), \
                 patch.object(autoclip, "download_whisper_model", return_value="C:/models/distil-large-v3"), \
                 patch.dict(sys.modules, {"faster_whisper": types.SimpleNamespace(WhisperModel=fake_model)}):
                model = engine.get_model("distil-large-v3")
            self.assertIsNotNone(model)
            self.assertEqual([device for _, device, _ in attempts], ["cuda", "cuda", "cpu"])
            self.assertEqual(attempts[-1][2], "int8")
            self.assertEqual(autoclip._model_key, ("distil-large-v3", "cpu"))
        finally:
            autoclip._model, autoclip._model_key = old_model, old_key

    def test_transcriber_disables_vad_when_onnxruntime_is_not_installed(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"model": "distil-large-v3"}), lambda *_: None)
        engine.load_audio = lambda _path: autoclip.np.zeros(32000, dtype=autoclip.np.float32)
        word = types.SimpleNamespace(start=0.2, end=0.8, word=" hello")
        segment = types.SimpleNamespace(words=[word], start=0.0, end=1.0)
        model = MagicMock()
        model.transcribe.return_value = (iter([segment]), None)
        engine.get_model = MagicMock(return_value=model)
        with patch.dict(sys.modules, {"onnxruntime": None}):
            result = engine.transcribe("synthetic.wav")
        self.assertEqual(result, [(0.2, 0.8, "hello")])
        self.assertFalse(model.transcribe.call_args.kwargs["vad_filter"])
        self.assertFalse(model.transcribe.call_args.kwargs["condition_on_previous_text"])

    def test_clip_duration_is_capped_at_sixty_seconds(self):
        engine = autoclip.Engine(
            autoclip.clean_cfg({"mode": "file", "pre": 90, "post": 90}),
            lambda *_: None,
        )
        engine.transcribe = lambda _: [(0.0, 1.0, "hello"), (60.0, 61.0, "again")]
        engine.find_peaks = lambda *_: ([(90, 99.0)], 180)
        engine.ai_highlight_reasons = {90: "The high-speed turn creates a sudden surprise payoff."}
        rendered = []
        metadata_contexts = []
        def render(_src, start, end, *args, **metadata_context):
            rendered.append((start, end))
            metadata_contexts.append(metadata_context)
            (engine.out_dir / f"{args[1]}.mp4").write_bytes(b"complete test clip")
        engine.render = render
        engine.process("long-video.mp4")
        self.assertEqual(len(rendered), 1)
        self.assertEqual(metadata_contexts[0]["viral_score"], 99.0)
        self.assertEqual(
            metadata_contexts[0]["highlight_reason"],
            "The high-speed turn creates a sudden surprise payoff.",
        )
        self.assertLessEqual(rendered[0][1] - rendered[0][0], 60)
        self.assertLessEqual(rendered[0][0], 90)
        self.assertGreaterEqual(rendered[0][1], 90)

    def test_peak_centered_window_keeps_peak_and_duration_under_cap(self):
        for peak, duration, before, after in ((90, 180, 90, 90), (5, 120, 90, 90), (175, 180, 90, 90)):
            start, end = autoclip.clip_bounds(peak, duration, before, after, [])
            self.assertLessEqual(start, peak)
            self.assertGreaterEqual(end, peak)
            self.assertLessEqual(end - start, 60)

    def test_clip_bounds_preserves_requested_duration_when_peak_near_segment_end(self):
        start, end = autoclip.clip_bounds(
            peak=177, duration=179, before=2, after=28,
            words=[], limit=30, align_to_speech=False,
        )
        self.assertEqual((start, end), (149, 179))
        self.assertEqual(end - start, 30)
        self.assertLessEqual(start, 177)
        self.assertGreaterEqual(end, 177)

    def test_clip_bounds_preserves_requested_duration_when_peak_near_segment_start(self):
        start, end = autoclip.clip_bounds(
            peak=1, duration=179, before=2, after=28,
            words=[], limit=30, align_to_speech=False,
        )
        self.assertEqual((start, end), (0, 30))
        self.assertEqual(end - start, 30)
        self.assertLessEqual(start, 1)
        self.assertGreaterEqual(end, 1)

    def test_capture_clip_bounds_use_saved_pre_and_post_highlight_settings(self):
        cfg = autoclip.clean_cfg({
            "mode": "file", "clip_duration": 30, "pre": 20, "post": 15,
        })
        self.assertEqual((cfg["pre"], cfg["post"]), (20, 15))
        engine = autoclip.Engine(cfg, lambda *_: None)
        engine.transcribe = MagicMock(return_value=[])
        engine.find_peaks = MagicMock(return_value=([(50, 90.0)], 100))
        engine.check = MagicMock()
        engine.render = MagicMock()
        engine._process("synthetic-source.mp4")
        self.assertEqual(engine.render.call_args.args[1:3], (30, 65))

    def test_clip_bounds_puts_hook_after_fixed_two_second_lead_in(self):
        start, end = autoclip.clip_bounds(
            peak=25, duration=120, before=2, after=28,
            words=[(20.0, 22.0, "context"), (25.0, 27.0, "hook")],
            limit=30, align_to_speech=False,
        )
        self.assertEqual(start, 23)
        self.assertEqual(end, 53)
        self.assertEqual(end - start, 30)
        self.assertEqual(25 - start, 2)

    def test_clip_bounds_do_not_extend_to_unrelated_later_speech(self):
        words = [(33.8, 36.0, "nearby"), (75.0, 76.0, "unrelated")]
        start, end = autoclip.clip_bounds(30, 180, 10, 5, words)
        self.assertEqual(start, 20)
        self.assertLessEqual(end, 36.5)

    def test_quiet_top_ai_candidate_does_not_cancel_lower_candidates(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"min_score": 70, "clips_per_chunk": 0, "chunk_min": 3}
        engine.ai_cancel = __import__("threading").Event()
        engine.log = MagicMock()
        engine.status = MagicMock()
        engine.rms_per_second = lambda _path: __import__("numpy").ones(201) * 0.01

        def picks(*_args, **_kwargs):
            return [(100, 100), (20, 90), (160, 80)]

        engine.rms_per_second = lambda _path: __import__("numpy").where(
            __import__("numpy").arange(201) == 100,
            0.001,
            0.01,
        )
        with patch.object(autoclip, "load_custom", return_value=[]), \
             patch.object(autoclip, "load_ai_settings", return_value={"provider": "gemini"}), \
             patch.object(autoclip, "select_moments", side_effect=picks):
            found, _duration = engine.find_peaks("clip.mp4", [])

        self.assertIn(20, [p for p, _score in found])
        self.assertIn(160, [p for p, _score in found])

    def test_settings_version_migrates_low_score_only_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            with patch.object(autoclip, "SETTINGS_FILE", path):
                path.write_text(__import__("json").dumps({"min_score": 3}), encoding="utf-8")
                migrated = autoclip.load_settings()
                autoclip.save_settings(migrated)
                reloaded = autoclip.load_settings()

        self.assertEqual(migrated["min_score"], 100.0)
        self.assertEqual(reloaded["min_score"], 100.0)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            with patch.object(autoclip, "SETTINGS_FILE", path):
                path.write_text(__import__("json").dumps({"min_score": 3, "_settings_version": 2}), encoding="utf-8")
                unchanged = autoclip.load_settings()
        self.assertEqual(unchanged["min_score"], 3.0)

    def test_clip_bounds_random_windows_always_contain_peak(self):
        random = __import__("random")
        for _ in range(20000):
            duration = random.uniform(60, 500)
            peak = random.uniform(0, duration)
            before = random.uniform(3, 90)
            after = random.uniform(3, 90)
            words = [(s, s + 1, "word") for s in (random.uniform(0, duration),)]
            start, end = autoclip.clip_bounds(peak, duration, before, after, words)
            self.assertLessEqual(start, peak)
            self.assertGreaterEqual(end, peak)
            self.assertLessEqual(end - start, 60.000001)

    def test_ass_keeps_overlapping_first_word_and_highlight_contrast(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.ass"
            cfg = autoclip.clean_cfg({"show_tag_video": True, "target": "https://twitch.tv/channel"})
            autoclip.make_ass([(4.9, 5.5, "first"), (6.0, 6.5, "second")], 5, 10, path, cfg)
            subtitles = path.read_text(encoding="utf-8")
        self.assertIn("FIRST", subtitles)
        self.assertIn("Style: Default,Impact,82,&H0043FFEF", subtitles)
        self.assertIn(r"{\1c&HA845FF&", subtitles)
        self.assertIn("Clip from @channel", subtitles)

    def test_capture_bitrate_defaults_to_eight_megabits_and_clamps_below_it(self):
        self.assertEqual(autoclip.clean_cfg({})["capture_bitrate_kbps"], 8000)
        self.assertEqual(autoclip.clean_cfg({"capture_bitrate_kbps": 6000})["capture_bitrate_kbps"], 8000)
        self.assertEqual(autoclip.clean_cfg({"capture_bitrate_kbps": 12000})["capture_bitrate_kbps"], 12000)

    def test_middle_caption_location_preset_is_centered_in_rendered_ass(self):
        cfg = autoclip.clean_cfg({"position": "Middle"})
        self.assertEqual(cfg["position"], "Middle")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "middle.ass"
            autoclip.make_ass([(0.1, 0.5, "CENTERED"), (0.6, 1.0, "CAPTION")], 0, 2, path, cfg)
            script = path.read_text(encoding="utf-8")
        self.assertIn("Style: Default,Impact,82,&H0043FFEF", script)
        self.assertIn(",5,70,70,0,1", script)

    def test_gta_neon_is_a_real_caption_preset_with_distinct_brand_colors(self):
        self.assertIn("GTA Neon", autoclip.SUBTITLE_STYLES)
        cfg = autoclip.clean_cfg({"subtitle_style": "GTA Neon"})
        self.assertEqual(cfg["subtitle_style"], "GTA Neon")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gta-neon.ass"
            autoclip.make_ass([(0.1, 0.5, "no"), (0.6, 1.0, "way")], 0, 2, path, cfg)
            script = path.read_text(encoding="utf-8")
        self.assertIn("Style: Default,Impact,82,&H0043FFEF", script)
        self.assertIn(r"{\1c&HA845FF&", script)
        self.assertIn("&H00451030", script)

    def test_caption_animation_presets_change_word_reveal_behavior(self):
        expected = {"highlight", "pop_in", "pop_in_line", "one_by_one", "build_up", "full_line"}
        self.assertEqual(set(autoclip.SUBTITLE_ANIMATIONS), expected)
        words = [(0.1, 0.4, "NO"), (0.5, 0.8, "WAY"), (0.9, 1.2, "THAT"), (1.3, 1.6, "WAS")]
        scripts = {}
        with tempfile.TemporaryDirectory() as directory:
            for animation in sorted(expected):
                cfg = autoclip.clean_cfg({"subtitle_style": "GTA Neon", "subtitle_animation": animation,
                                          "words_per_line": 4})
                path = Path(directory) / (animation + ".ass")
                autoclip.make_ass(words, 0, 2, path, cfg)
                scripts[animation] = path.read_text(encoding="utf-8")
        self.assertEqual(scripts["full_line"].count("Dialogue:"), 1)
        self.assertIn("NO", scripts["pop_in"])
        self.assertIn("WAS", scripts["pop_in"])
        self.assertIn(r"\1c&H43FFEF&", scripts["build_up"])
        self.assertNotIn(r"\fscx118", scripts["build_up"])
        self.assertEqual(scripts["one_by_one"].count("}NO{"), 1)
        self.assertIn(r"\fscx82\fscy82", scripts["pop_in_line"])

    def test_windows_reveal_opens_clip_parent_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            clip_folder = Path(directory) / "Library" / "out"
            clip_folder.mkdir(parents=True)
            clip = clip_folder / "clip.mp4"
            clip.touch()
            with patch.object(autoclip, "open_folder") as open_folder:
                autoclip.reveal(clip)
            open_folder.assert_called_once_with(clip_folder.resolve())

    def test_publishing_save_without_account_fields_preserves_channel_ids(self):
        core = object.__new__(autoclip.Core)
        core.publishing = {"provider": "zernio", "zernio": {
            "api_key": "secret",
            "instagram_id": "ig-saved", "youtube_id": "yt-saved",
        }}
        core._make_publisher = MagicMock(return_value=object())
        with patch.object(autoclip, "save_publishing_settings"):
            core.publishing_save({"provider": "zernio", "api_key": "", "auto_post": True})
        self.assertEqual(core.publishing["zernio"]["instagram_id"], "ig-saved")
        self.assertEqual(core.publishing["zernio"]["youtube_id"], "yt-saved")

    def test_publishing_save_persists_multi_platform_account_selection(self):
        core = object.__new__(autoclip.Core)
        core.publishing = {"provider": "zernio", "zernio": {"api_key": "secret"}}
        core._make_publisher = MagicMock(return_value=object())
        with patch.object(autoclip, "save_publishing_settings"):
            result = core.publishing_save({
                "provider": "zernio", "api_key": "", "account_ids": {
                    "tiktok": "tt-account", "instagram": "ig-account", "facebook": "fb-account"
                }
            })
        self.assertEqual(core.publishing["zernio"]["accounts"], {
            "instagram": "ig-account", "facebook": "fb-account"
        })
        self.assertEqual(result["providers"]["zernio"]["accounts"], {
            "instagram": "ig-account", "facebook": "fb-account"
        })

    def test_render_retries_video_only_when_aac_has_no_packets(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"compute_device": "cpu"}), lambda *_: None)
        engine.ai_cfg_for_render = {"provider": "gemini", "gemini_api_key": "test", "gemini_model": "gemini-3.1-flash-lite"}
        metadata_words = [(5.1+i*.1,5.2+i*.1,w) for i,w in enumerate(
            "The player drives the car down the hill and everyone starts laughing".split()
        )]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            source.write_bytes(b"test source")
            output = root / "out"
            output.mkdir()
            commands = []

            ass_path = output / "audio-empty-fallback.ass"

            def write_ass(_words, _start, _end, path, _cfg):
                Path(path).write_text("[Script Info]\\n", encoding="utf-8")

            def fake_run(command, cwd, **_kwargs):
                commands.append(command)
                if len(commands) == 1:
                    return types.SimpleNamespace(
                        returncode=1,
                        stderr="[aac] Could not open encoder before EOF; Nothing was written into output file, because at least one of its streams received no packets.",
                    )
                self.assertTrue(ass_path.is_file(), "The subtitle sidecar must remain available for the retry.")
                (Path(cwd) / command[-1]).write_bytes(b"video")
                return types.SimpleNamespace(returncode=0, stderr="")

            with patch.object(autoclip, "OUT", output), patch.object(autoclip, "make_ass", side_effect=write_ass), \
                 patch.object(autoclip, "run", side_effect=fake_run), \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "generate_social_copy", return_value={
                     "title": "The Car Rolls Downhill",
                     "description": "A drive turns into an unexpected downhill roll as everyone starts laughing.",
                     "hashtags": ["#gaming"],
                 }):
                engine.render(source, 5, 8, [], "audio-empty-fallback", metadata_words=metadata_words)

            self.assertFalse(ass_path.exists())
            self.assertEqual(len(commands), 2)
            self.assertIn("0:a?", commands[0])
            self.assertIn("0:a?", commands[1])
            self.assertNotIn("-an", commands[1])
            self.assertLess(commands[1].index("-i"), commands[1].index("-ss"))
            self.assertTrue((output / "audio-empty-fallback.mp4").is_file())

    def test_render_uses_frame_accurate_input_seeking_for_captions(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"compute_device": "cpu"}), lambda *_: None)
        engine.ai_cfg_for_render = {"provider": "gemini", "gemini_api_key": "test", "gemini_model": "gemini-3.1-flash-lite"}
        metadata_words = [(5.1+i*.1,5.2+i*.1,w) for i,w in enumerate(
            "The player drives the car down the hill and everyone starts laughing".split()
        )]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            commands = []
            def fake_run(command, cwd, **_kwargs):
                commands.append(command)
                (Path(cwd) / command[-1]).write_bytes(b"video")
                return types.SimpleNamespace(returncode=0)
            with patch.object(autoclip, "OUT", output), patch.object(autoclip, "make_ass"), \
                 patch.object(autoclip, "run", side_effect=fake_run) as run_mock, \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "generate_social_copy", return_value={
                     "title": "The Car Rolls Downhill",
                     "description": "A drive turns into an unexpected downhill roll as everyone starts laughing.",
                     "hashtags": ["#gaming"],
                 }):
                engine.render("input.mp4", 4, 12, [], "clip", metadata_words=metadata_words)
            command = commands[0]
            self.assertLess(command.index("-ss"), command.index("-i"))
            self.assertIn("-accurate_seek", command)
            self.assertEqual(command[command.index("-ss") + 1], "4.00")
            self.assertIn("+genpts", command)
            filter_graph = command[command.index("-filter_complex") + 1]
            self.assertNotIn("setpts=PTS-STARTPTS", filter_graph)
            audio_filter = command[command.index("-af") + 1]
            self.assertIn("loudnorm=I=-14:TP=-1.5:LRA=11", audio_filter)
            self.assertNotIn("asetpts=PTS-STARTPTS", audio_filter)
            self.assertNotIn("-r", command)
            self.assertEqual(command[command.index("-ac") + 1], "2")
            self.assertEqual(command[command.index("-ar") + 1], "48000")

    def test_live_capture_bitrate_defaults_and_clamps_to_8000_kbps(self):
        self.assertEqual(autoclip.clean_cfg({})["capture_bitrate_kbps"], 8000)
        self.assertEqual(autoclip.clean_cfg({"capture_bitrate_kbps": 6000})["capture_bitrate_kbps"], 8000)

    def test_gemini_keeps_last_successful_model_first_until_it_fails(self):
        cache_id = ai_highlights._gemini_cache_id("sticky-key")
        calls = []

        def fake_request(url, payload=None, headers=None, timeout=90):
            calls.append(url)
            if "/models?" in url:
                return {"models": [
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-backup-flash", "supportedGenerationMethods": ["generateContent"]},
                ]}
            if "gemini-backup-flash" in url:
                return {"candidates": [{"content": {"parts": [{"text": '{"moments":[]}'}]}}]}
            raise ai_highlights.AIProviderError("HTTP 503 unavailable", retryable=True)

        with patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE, {
            cache_id: ("gemini-3.8-flash", "gemini-backup-flash")
        }, clear=True), patch.dict(ai_highlights._GEMINI_MODEL_CACHE, {}, clear=True), \
             patch.object(ai_highlights, "_json_request", side_effect=fake_request), \
             patch.object(ai_highlights.time, "sleep"):
            result = ai_highlights._gemini("transcript", {
                "gemini_api_key": "sticky-key", "gemini_model": "gemini-3.8-flash",
            })

        self.assertEqual(result, {"moments": []})
        generation_calls = [url for url in calls if ":generateContent" in url]
        self.assertIn("gemini-backup-flash", generation_calls[0])
        self.assertEqual(len(generation_calls), 1)
    def test_gemini_moves_off_sticky_model_only_after_it_becomes_unavailable(self):
        key = "sticky-model-outage-key"
        cache_id = ai_highlights._gemini_cache_id(key)
        calls = []

        def fake_request(url, payload=None, headers=None, timeout=90):
            if "/models?" in url:
                return {"models": [
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-backup-flash", "supportedGenerationMethods": ["generateContent"]},
                ]}
            calls.append(url)
            if "gemini-backup-flash" in url:
                raise ai_highlights.AIProviderError("HTTP 404: model unavailable", retryable=True)
            return {"candidates": [{"content": {"parts": [{"text": '{"moments":[]}'}]}}]}

        with patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE, {
            cache_id: ("gemini-3.8-flash", "gemini-backup-flash")
        }, clear=True), patch.dict(ai_highlights._GEMINI_MODEL_CACHE, {}, clear=True), \
             patch.object(ai_highlights, "_json_request", side_effect=fake_request), \
             patch.object(ai_highlights.time, "sleep"):
            result = ai_highlights._gemini("transcript", {
                "gemini_api_key": key, "gemini_model": "gemini-3.8-flash",
            })

        self.assertEqual(result, {"moments": []})
        self.assertEqual(len(calls), 2)
        self.assertIn("gemini-backup-flash", calls[0])
        self.assertIn("gemini-3.8-flash", calls[1])

    def test_gemini_skips_unavailable_model_without_wasting_retries(self):
        calls = []

        def fake_request(url, payload=None, headers=None, timeout=90):
            if "/models?" in url:
                return {"models": [
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-backup-flash", "supportedGenerationMethods": ["generateContent"]},
                ]}
            calls.append(url)
            if "gemini-3.8-flash" in url:
                raise ai_highlights.AIProviderError("HTTP 404: model not found", retryable=True)
            return {"candidates": [{"content": {"parts": [{"text": '{"moments":[]}'}]}}]}

        with patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE, {}, clear=True), \
             patch.dict(ai_highlights._GEMINI_MODEL_CACHE, {}, clear=True), \
             patch.object(ai_highlights, "_json_request", side_effect=fake_request), \
             patch.object(ai_highlights.time, "sleep"):
            result = ai_highlights._gemini("transcript", {
                "gemini_api_key": "missing-model-key", "gemini_model": "gemini-3.8-flash",
            })

        self.assertEqual(result, {"moments": []})
        self.assertEqual(len(calls), 2)
        self.assertIn("gemini-backup-flash", calls[1])
    def test_gemini_tries_other_available_models_after_temporary_failure(self):
        calls = []
        def fake_request(url, payload=None, headers=None, timeout=90):
            calls.append(url)
            if url.endswith("/models?" + "pageSize=1000"):
                return {"models": [
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-backup-flash", "supportedGenerationMethods": ["generateContent"]},
                ]}
            if "/gemini-3.8-flash:generateContent" in url:
                raise ai_highlights.AIProviderError("HTTP 503 busy", retryable=True)
            return {"candidates": [{"content": {"parts": [{"text": '{"moments":[]}'}]}}]}

        with patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE, {}, clear=True), \
             patch.object(ai_highlights, "_json_request", side_effect=fake_request), \
             patch.object(ai_highlights.time, "sleep"):
            result = ai_highlights._gemini("transcript", {"gemini_api_key": "test-key",
                                                           "gemini_model": "gemini-3.8-flash"})
        self.assertEqual(result, {"moments": []})
        self.assertTrue(any("gemini-backup-flash:generateContent" in url for url in calls))
        self.assertEqual(sum("gemini-3.8-flash:generateContent" in url for url in calls), 3)

    def test_gemini_quota_error_advances_through_every_available_model(self):
        calls = []
        def fake_request(url, payload=None, headers=None, timeout=90):
            if "/models?" in url:
                return {"models": [
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-backup-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-3.1-pro-preview", "supportedGenerationMethods": ["generateContent"]},
                ]}
            calls.append(url)
            raise ai_highlights.AIProviderError("HTTP 429 quota", quota=True, retryable=True)

        with patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE, {}, clear=True), \
             patch.dict(ai_highlights._GEMINI_MODEL_CACHE, {}, clear=True), \
             patch.object(ai_highlights, "_json_request", side_effect=fake_request):
            with self.assertRaisesRegex(ai_highlights.AIProviderError, "all 3 API-listed"):
                ai_highlights._gemini("transcript", {
                    "gemini_api_key": "test-key", "gemini_model": "gemini-3.8-flash",
                })
        self.assertEqual(len(calls), 3)
        self.assertTrue(any("gemini-3.8-flash:generateContent" in url for url in calls))
        self.assertTrue(any("gemini-backup-flash:generateContent" in url for url in calls))
        self.assertTrue(any("gemini-3.1-pro-preview:generateContent" in url for url in calls))

    def test_gemini_model_order_uses_only_current_api_catalog_models(self):
        self.assertEqual(
            ai_highlights._gemini_model_order(
                "gemini-not-returned-by-api",
                ["gemini-a", "gemini-b"],
            ),
            ["gemini-a", "gemini-b"],
        )

    def test_gemini_exhausts_three_attempts_for_every_model_before_fallback(self):
        generation_urls = []

        def fake_request(url, payload=None, headers=None, timeout=90):
            if "/models?" in url:
                return {"models": [
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-backup-flash", "supportedGenerationMethods": ["generateContent"]},
                ]}
            generation_urls.append(url)
            raise ai_highlights.AIProviderError("HTTP 503 busy", retryable=True)

        with patch.object(ai_highlights, "_json_request", side_effect=fake_request), \
             patch.object(ai_highlights.time, "sleep"):
            with self.assertRaisesRegex(ai_highlights.AIProviderError, "all 2 API-listed"):
                ai_highlights._gemini("transcript", {
                    "gemini_api_key": "test-key", "gemini_model": "gemini-3.8-flash",
                })
        self.assertEqual(len(generation_urls), 6)
        self.assertEqual(sum("gemini-3.8-flash" in url for url in generation_urls), 3)
        self.assertEqual(sum("gemini-backup-flash" in url for url in generation_urls), 3)

    @unittest.skipUnless(autoclip.shutil.which("ffmpeg") or autoclip.ffmpeg_exe() != "ffmpeg", "FFmpeg is not installed")
    def test_render_burns_relative_captions_after_input_seek(self):
        ffmpeg = autoclip.ffmpeg_exe()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            output = root / "out"
            output.mkdir()
            created = autoclip.run([
                ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i",
                "color=c=black:s=320x240:r=25:d=8", "-an", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", str(source),
            ], capture_output=True, text=True)
            self.assertEqual(created.returncode, 0, created.stderr)
            cfg = autoclip.clean_cfg({"layout": "Fill (crop center)", "output_format": "16:9",
                                     "compute_device": "cpu", "caption_size": 150,
                                     })
            engine = autoclip.Engine(cfg, lambda *_: None)
            engine.ai_cfg_for_render = {"provider": "gemini", "gemini_api_key": "test", "gemini_model": "gemini-3.1-flash-lite"}
            metadata_words = [(5.1+i*.1,5.2+i*.1,w) for i,w in enumerate(
                "The player drives the car down the hill and everyone starts laughing".split()
            )]
            with patch.object(autoclip, "OUT", output), patch.dict(autoclip.OUTPUT_FORMATS, {"16:9": (320, 240)}), \
                 patch.object(autoclip, "generate_social_copy", return_value={
                     "title": "The Car Rolls Downhill",
                     "description": "A drive turns into an unexpected downhill roll as everyone starts laughing.",
                     "hashtags": ["#gaming"],
                 }):
                engine.render(source, 5, 8, [(5.1, 6.8, "CAPTION VISIBLE")], "caption-test",
                              metadata_words=metadata_words)
            visible = autoclip.run([ffmpeg, "-v", "error", "-ss", "0.5", "-i",
                                    str(output / "caption-test.mp4"), "-vf", "format=gray",
                                    "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True)
            absent = autoclip.run([ffmpeg, "-v", "error", "-ss", "2.5", "-i",
                                   str(output / "caption-test.mp4"), "-vf", "format=gray",
                                   "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True)
            self.assertGreater(sum(value > 60 for value in visible.stdout), 1000)
            self.assertLess(sum(value > 220 for value in absent.stdout), 100)

    @unittest.skipUnless(autoclip.shutil.which("ffmpeg") or autoclip.ffmpeg_exe() != "ffmpeg", "FFmpeg is not installed")
    def test_render_audio_eof_does_not_emit_silent_clip_when_audio_is_missing(self):
        ffmpeg = autoclip.ffmpeg_exe()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "video-with-short-audio.mp4"
            output = root / "out"
            output.mkdir()
            created = autoclip.run([
                ffmpeg, "-y", "-v", "error",
                "-f", "lavfi", "-i", "color=c=black:s=320x240:r=25:d=8",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
                "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-t", "8", str(source),
            ], capture_output=True, text=True)
            self.assertEqual(created.returncode, 0, created.stderr)

            logs = []
            attempts = []
            cfg = autoclip.clean_cfg({
                "compute_device": "cpu", "layout": "Fill (crop center)",
                "output_format": "16:9", "caption_size": 150,
            })
            with patch.object(autoclip, "OUT", output), \
                 patch.dict(autoclip.OUTPUT_FORMATS, {"16:9": (320, 240)}):
                engine = autoclip.Engine(cfg, lambda kind, payload: logs.append((kind, payload)))
                engine.ai_cfg_for_render = {"provider": "gemini", "gemini_api_key": "test", "gemini_model": "gemini-3.1-flash-lite"}
                metadata_words = [(5.1+i*.1,5.2+i*.1,w) for i,w in enumerate(
                    "The player drives the car down the hill and everyone starts laughing".split()
                )]
                real_run = autoclip.run

                def fail_audio_attempts(command, **kwargs):
                    # Let has_nvenc() run its independent FFmpeg probe normally.
                    if "cwd" not in kwargs:
                        return real_run(command, **kwargs)
                    attempts.append(command)
                    self.assertTrue((output / "audio-eof-recovery.ass").is_file())
                    return types.SimpleNamespace(
                        returncode=1,
                        stderr="[aac] Could not open encoder before EOF; Nothing was written into output file, because at least one of its streams received no packets.",
                    )

                with patch.object(autoclip, "run", side_effect=fail_audio_attempts), \
                     patch.object(autoclip, "generate_social_copy", return_value={
                         "title": "The Car Rolls Downhill",
                         "description": "A drive turns into an unexpected downhill roll as everyone starts laughing.",
                         "hashtags": ["#gaming"],
                     }):
                    with self.assertRaisesRegex(RuntimeError, "No audio packets were available"):
                        engine.render(source, 5, 8, [(5.1, 6.8, "CAPTION VISIBLE")], "audio-eof-recovery",
                                      metadata_words=metadata_words)

            rendered = output / "audio-eof-recovery.mp4"
            self.assertFalse(rendered.exists(), "Do not save a silent clip when the source has an audio stream.")
            self.assertFalse((output / "audio-eof-recovery.tmp.mp4").exists())
            self.assertFalse((output / "audio-eof-recovery.ass").exists())
            self.assertEqual(len(attempts), 2)
            self.assertIn("0:a?", attempts[0])
            self.assertIn("0:a?", attempts[1])
            self.assertNotIn("-an", attempts[1])
            self.assertLess(attempts[1].index("-i"), attempts[1].index("-ss"))
            self.assertTrue(any("Retrying audio with accurate output seeking" in str(payload)
                                for _kind, payload in logs))

    def test_gemini_quota_exhaustion_falls_back_to_ollama(self):
        logs = []
        with patch.object(ai_highlights, "_gemini", side_effect=ai_highlights.AIProviderError("quota", quota=True)), \
             patch.object(ai_highlights, "_ollama", return_value={"moments": [{"time": 24, "score": 92}]}):
            moments = ai_highlights.select_moments("gemini", [(24, 25, "wow")], 60, {}, logs.append)
        self.assertEqual(moments, [(24, 92.0)])
        self.assertTrue(any("quota/rate limit" in line for line in logs))

    def test_gemini_and_all_fallbacks_failing_raises_actionable_error(self):
        logs = []
        with patch.object(
            ai_highlights, "_gemini",
            side_effect=ai_highlights.AIProviderError("Gemini exhausted all API-listed models", quota=True, retryable=True),
        ), patch.object(
            ai_highlights, "_ollama",
            side_effect=ai_highlights.AIProviderError("Ollama connection refused"),
        ):
            with self.assertRaisesRegex(ai_highlights.AIProviderError, "Open Ollama or run"):
                ai_highlights.select_moments(
                    "gemini", [(24, 25, "wow")], 60, {}, logs.append,
                )
        self.assertTrue(any("source recording has been preserved" in line.lower() for line in logs))

    def test_gemini_completes_full_retry_rotation_before_ollama(self):
        generation_urls = []
        logs = []

        def fake_request(url, payload=None, headers=None, timeout=90):
            if "/models?" in url:
                return {"models": [
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-backup-flash", "supportedGenerationMethods": ["generateContent"]},
                ]}
            generation_urls.append(url)
            raise ai_highlights.AIProviderError("HTTP 503 busy", retryable=True)

        with patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE, {}, clear=True), \
             patch.object(ai_highlights, "_json_request", side_effect=fake_request), \
             patch.object(ai_highlights.time, "sleep"), \
             patch.object(ai_highlights, "_ollama",
                          return_value={"moments": [{"time": 24, "score": 92}]}) as ollama:
            moments = ai_highlights.select_moments(
                "gemini", [(24, 25, "wow")], 60,
                {"gemini_api_key": "test-key", "gemini_model": "gemini-3.8-flash"},
                logs.append,
            )
        self.assertEqual(moments, [(24, 92.0)])
        self.assertEqual(len(generation_urls), 6)
        self.assertEqual(sum("gemini-3.8-flash" in url for url in generation_urls), 3)
        self.assertEqual(sum("gemini-backup-flash" in url for url in generation_urls), 3)
        ollama.assert_called_once()
        self.assertTrue(any("Remaining transcript windows were analyzed with Ollama" in line for line in logs))

    def test_gemini_permanent_key_error_stops_with_actionable_message_without_fallback(self):
        logs = []
        with patch.object(ai_highlights, "_gemini", side_effect=ai_highlights.AIProviderError("bad key")), \
             patch.object(ai_highlights, "_ollama") as ollama:
            with self.assertRaisesRegex(ai_highlights.AIProviderError, "saved Gemini API key"):
                ai_highlights.select_moments("gemini", [(1, 2, "hello")], 60, {}, logs.append)
        ollama.assert_not_called()
        self.assertTrue(any("source recording has been preserved" in line.lower() for line in logs))

    def test_ai_analysis_visits_every_transcript_window_and_offsets_results(self):
        prompts = []
        def fake_ollama(prompt, _config):
            prompts.append(prompt)
            return {"moments": [{"time": 10, "score": 80}]}
        words = [(time, time + 1, "highlight") for time in (10, 305, 610)]
        with patch.object(ai_highlights, "_ollama", side_effect=fake_ollama):
            moments = ai_highlights.select_moments("ollama", words, 611, {})
        self.assertEqual(moments, [(10, 80.0), (295, 80.0), (580, 80.0)])
        self.assertEqual(len(prompts), 3)

    def test_zero_score_threshold_does_not_turn_empty_ai_seconds_into_clips(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"clips_per_chunk": 0, "min_score": 0}), lambda *_: None)
        engine.rms_per_second = lambda _path: autoclip.np.ones(120)
        with patch.object(autoclip, "load_ai_settings", return_value={"provider": "ollama"}), \
             patch.object(autoclip, "select_moments", return_value=[(35, 80.0)]):
            picks, duration = engine.find_peaks("clip.mp4", [])
        self.assertEqual(duration, 120)
        self.assertEqual(picks, [(35, 80.0)])

    def test_ai_provider_empty_result_does_not_fallback_to_local_peaks(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"min_score": 70, "clips_per_chunk": 0, "chunk_min": 3}
        engine.ai_cancel = __import__("threading").Event()
        engine.log = MagicMock()
        engine.status = MagicMock()
        engine.rms_per_second = lambda _path: autoclip.np.ones(120)
        with patch.object(autoclip, "load_custom", return_value=[]), \
             patch.object(autoclip, "load_ai_settings", return_value={"provider": "gemini"}), \
             patch.object(autoclip, "select_moments", return_value=[]):
            picks, duration = engine.find_peaks("clip.mp4", [])
        self.assertEqual(duration, 120)
        self.assertEqual(picks, [])
        self.assertTrue(engine.ai_strict_no_clip)

    def test_process_logs_transcribed_words(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"min_score": 70, "pre": 20, "post": 15, "delete_rec": False}
        engine.log = MagicMock()
        engine.status = MagicMock()
        engine.check = MagicMock()
        engine.transcribe = lambda _path: [(0.0, 0.5, "Hello"), (0.6, 1.0, "world!")]
        engine.find_peaks = lambda _path, _words: ([], 10)
        engine.emit = MagicMock()
        engine.process("clip.ts")
        engine.log.assert_any_call("Transcript words (2): HELLO WORLD!")
        engine.log.assert_any_call(
            "No clips selected: no moment met the AI score/selection requirements for this segment."
        )
        self.assertFalse(any("too short or silent" in str(call).lower() for call in engine.log.call_args_list))

    def test_recording_chunk_without_a_successful_clip_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            recording = Path(directory).resolve() / "segment.ts"
            recording.touch()
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {"min_score": 70, "pre": 20, "post": 15, "delete_rec": False}
            engine.log = MagicMock()
            engine.status = MagicMock()
            engine.check = MagicMock()
            engine.transcribe = lambda _path: []
            engine.find_peaks = lambda _path, _words: ([], 10)
            engine.emit = MagicMock()
            with patch.object(autoclip, "REC", Path(directory)):
                engine.process(recording)
            self.assertTrue(recording.exists())

    def test_runtime_log_is_persisted_for_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "streamsnip.log"
            with patch.object(autoclip, "RUNTIME_LOG", log_path):
                autoclip.append_runtime_log("12:34:56", "GPU load failed")
            stored_log = log_path.read_text(encoding="utf-8")
            self.assertEqual(stored_log, "12:34:56 [diagnostic event]\n")
            self.assertNotIn("GPU load failed", stored_log)

    def test_ai_moment_without_explicit_score_is_rejected(self):
        self.assertEqual(ai_highlights._parse_moments(
            {"moments": [{"time": 10, "reason": "ordinary chat"}]}, 60), [])

    def test_ai_prompt_uses_human_viral_scoring_rubric(self):
        prompt = ai_highlights._prompt([(10, 11, "oh my god this is insane")], 60)
        self.assertIn("emotion", prompt)
        self.assertIn("absurdity", prompt)
        self.assertIn("80 = strong clip candidate", prompt)
        self.assertIn("Return promising candidates even below 80", prompt)

    def test_ai_prompt_scores_cold_viewer_hook_clarity_and_payoff_without_rewarding_noise(self):
        prompt = ai_highlights._prompt(
            [(10, 11, "that was the wildest comeback I have ever seen")], 60
        ).lower()
        self.assertIn("cold viewer", prompt)
        self.assertIn("clear payoff", prompt)
        self.assertIn("context", prompt)
        self.assertIn("loudness", prompt)
        self.assertIn("visual evidence", prompt)
        self.assertIn("80 = strong clip candidate", prompt)

    def test_ai_viral_score_is_used_directly_without_local_reweighting(self):
        # The chosen AI model is responsible for its explicit 0-100 viral score.
        with patch.object(ai_highlights, "_ollama",
                          return_value={"moments": [{"time": 10, "score": 80}]}):
            moments = ai_highlights.select_moments(
                "ollama", [(10, 11, "just walking to the next room")], 60, {})
        self.assertEqual(moments, [(10, 80.0)])

    def test_malformed_moments_string_becomes_provider_error(self):
        with self.assertRaisesRegex(ai_highlights.AIProviderError, "invalid moments JSON"):
            ai_highlights._parse_moments({"moments": "not json"}, 100)

    def test_extract_json_accepts_a_top_level_array(self):
        self.assertEqual(ai_highlights._extract_json('[{"time": 10, "score": 90}]'),
                         [{"time": 10, "score": 90}])

    def test_ollama_requests_receive_a_context_window(self):
        with patch.object(ai_highlights, "ollama_models", return_value=["test-model"]), \
             patch.object(ai_highlights, "_json_request", return_value={"response": '{"moments":[]}'}) as request:
            ai_highlights._ollama("prompt", {"ollama_model": "test-model"})
        self.assertEqual(request.call_args.args[1]["options"]["num_ctx"], 8192)

    def test_ai_backend_calls_can_be_cancelled(self):
        cancel = __import__("threading").Event()
        timer = __import__("threading").Timer(0.05, cancel.set)
        timer.start()
        try:
            with patch.object(ai_highlights, "_ollama", side_effect=lambda *_: __import__("time").sleep(2)):
                with self.assertRaises(ai_highlights.AIAnalysisCancelled):
                    ai_highlights.select_moments("ollama", [(1, 2, "hello")], 60, {}, cancelled=cancel.is_set)
        finally:
            timer.cancel()

    def test_ollama_detection_rejects_public_plain_http_hosts(self):
        with self.assertRaisesRegex(ai_highlights.AIProviderError, "HTTPS"):
            ai_highlights.ollama_models("http://example.com:11434")

    def test_ai_provider_json_requests_send_json_content_type(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"models": []}'
        with patch.object(ai_highlights, "safe_urlopen", return_value=response) as urlopen:
            ai_highlights._json_request("http://127.0.0.1:11434/api/tags", {"ok": True})
        self.assertEqual(urlopen.call_args.args[0].get_header("Content-type"), "application/json")

    def test_ai_settings_keep_api_keys_out_of_public_status(self):
        class MemoryCredentialStore:
            values = {}
            def set(self, provider, name, value): self.values[(provider, name)] = value
            def get(self, provider, name): return self.values.get((provider, name), "")
            def delete(self, provider, name): return self.values.pop((provider, name), None) is not None

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            store = MemoryCredentialStore()
            with patch.object(autoclip, "AI_SETTINGS_FILE", path), \
                 patch.object(autoclip, "_credential_store_for", return_value=store):
                saved = autoclip.save_ai_settings({
                    "provider": "gemini", "gemini_api_key": "secret",
                    "custom_api_base": "https://free-provider.example/v1",
                    "custom_api_model": "free-model", "custom_api_key": "custom-secret",
                    "metadata_copy_enabled": False,
                })
                stored = path.read_text(encoding="utf-8")
                self.assertTrue(saved["metadata_copy_enabled"])
                self.assertEqual(autoclip.load_ai_settings()["metadata_copy_enabled"], "true")
                disabled = autoclip.save_ai_settings({"metadata_copy_enabled": False})
                self.assertTrue(disabled["metadata_copy_enabled"])
                self.assertEqual(autoclip.load_ai_settings()["metadata_copy_enabled"], "true")
            self.assertTrue(saved["gemini_key_set"])
            self.assertTrue(saved["custom_api_key_set"])
            self.assertEqual(saved["custom_api_base"], "https://free-provider.example/v1")
            self.assertEqual(saved["custom_api_model"], "free-model")
            self.assertNotIn("secret", str(saved))
            self.assertNotIn("secret", stored)
            self.assertNotIn("custom-secret", stored)
            self.assertEqual(store.get("ai", "gemini_api_key"), "secret")
            self.assertEqual(store.get("ai", "custom_api_key"), "custom-secret")

    def test_pywebview_installer_tracks_owned_dependencies_and_keeps_user_python(self):
        root = Path(__file__).resolve().parents[1]
        setup_script = (root / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        uninstall_script = (root / "installer" / "uninstall_windows.ps1").read_text(encoding="utf-8")
        installer_script = (root / "installer" / "StreamSnipAI.iss").read_text(encoding="utf-8")
        self.assertIn("api_server.py", setup_script)
        self.assertIn("[switch]$DesktopShell", setup_script)
        self.assertIn("desktop-shell.json", setup_script)
        self.assertIn("source_root = $source", setup_script)
        self.assertIn("python_executable = $runtimePython", setup_script)
        self.assertIn("data_root = $dataRoot", setup_script)
        self.assertIn("-DesktopShell", installer_script)
        self.assertIn("CurStepChanged(CurStep: TSetupStep)", installer_script)
        self.assertIn("ewWaitUntilTerminated", installer_script)
        self.assertIn("ResultCode <> 0", installer_script)
        self.assertNotIn("setup_native_windows.ps1", installer_script)
        self.assertFalse((root / "installer" / "setup_native_windows.ps1").exists())
        self.assertEqual(installer_script.count("ShowCommand, ewWaitUntilTerminated, ResultCode"), 1)
        self.assertEqual(installer_script.count("SW_HIDE, ewWaitUntilTerminated, ResultCode"), 1)
        self.assertIn("function InitializeUninstall(): Boolean;", installer_script)
        self.assertIn("procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);", installer_script)
        self.assertIn("zernio_connections.py", installer_script)
        self.assertIn("StreamSnipAI.exe", installer_script)
        self.assertNotIn("StreamSnip.Desktop", installer_script)
        self.assertNotIn("custom_words.txt", installer_script)
        self.assertNotIn('Mark-DependencyInstalled "python"', setup_script)
        self.assertIn('Mark-DependencyInstalled "ffmpeg"', setup_script)
        self.assertIn('Remove-PathSafely (Join-Path $AppDir "python-base") "app-local Python base"', uninstall_script)
        self.assertIn('Remove-PathSafely (Join-Path $AppDir "runtime") "isolated Python runtime"', uninstall_script)
        self.assertIn('Remove-PathSafely $localRoot "StreamSnip AI app data"', uninstall_script)
        self.assertIn('python_installed_by_streamsnip', uninstall_script)
        self.assertIn('ffmpeg_installed_by_streamsnip', uninstall_script)
        self.assertIn('Python.Python.3.12', uninstall_script)
        self.assertIn('Gyan.FFmpeg', uninstall_script)
        self.assertIn('source\\models', uninstall_script)
        self.assertIn('uninstall_windows.ps1', installer_script)
        self.assertIn('CurUninstallStepChanged(CurUninstallStep: TUninstallStep)', installer_script)
        self.assertIn('[UninstallDelete]', installer_script)
        self.assertIn('filesandordirs; Name: "{app}\\source"', installer_script)

    def test_core_can_skip_creator_monitor_resume(self):
        with patch.object(autoclip, "load_publishing_settings", return_value={"provider": "test", "zernio": None}), \
             patch.object(autoclip, "load_settings", return_value={}), \
             patch.object(autoclip, "clean_cfg", side_effect=lambda value: dict(value or {})), \
             patch.object(autoclip, "apply_storage_paths"), \
             patch.object(autoclip, "save_settings"), \
             patch.object(autoclip, "STORAGE_PATH_WARNING", None), \
             patch.object(autoclip.Core, "_make_publisher", return_value=object()), \
             patch.object(autoclip.Core, "_init_creator_database"), \
             patch.object(autoclip.Core, "_load_creator_profiles", return_value={}), \
             patch.object(autoclip.Core, "_migrate_shared_media"), \
             patch.object(autoclip.Core, "_resume_creator_monitors") as resume:
            autoclip.Core(resume_creator_monitors=False)

        resume.assert_not_called()

    def test_normal_startup_still_resumes_saved_creator_monitors(self):
        with patch.dict(autoclip.os.environ, {"STREAMSNIP_SETUP_SMOKE": "0"}), \
             patch.object(autoclip, "load_publishing_settings", return_value={"provider": "test", "zernio": None}), \
             patch.object(autoclip, "load_settings", return_value={}), \
             patch.object(autoclip, "clean_cfg", side_effect=lambda value: dict(value or {})), \
             patch.object(autoclip, "apply_storage_paths"), \
             patch.object(autoclip, "save_settings"), \
             patch.object(autoclip, "STORAGE_PATH_WARNING", None), \
             patch.object(autoclip.Core, "_make_publisher", return_value=object()), \
             patch.object(autoclip.Core, "_init_creator_database"), \
             patch.object(autoclip.Core, "_load_creator_profiles", return_value={}), \
             patch.object(autoclip.Core, "_migrate_shared_media"), \
             patch.object(autoclip.Core, "_resume_creator_monitors") as resume:
            autoclip.Core()

        resume.assert_called_once_with()

    def test_installer_sets_setup_smoke_mode_before_importing_autoclip(self):
        root = Path(__file__).resolve().parents[1]
        setup_script = (root / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        smoke_script = setup_script.split("$whisperSmoke = @'", 1)[1].split("\n'@", 1)[0]

        setup_mode = 'os.environ["STREAMSNIP_SETUP_SMOKE"] = "1"'
        self.assertIn(setup_mode, smoke_script)
        self.assertLess(smoke_script.index(setup_mode), smoke_script.index("import autoclip"))
        app_source = (root / "autoclip.py").read_text(encoding="utf-8")
        self.assertIn(
            'CORE = Core(resume_creator_monitors=os.environ.get("STREAMSNIP_SETUP_SMOKE") != "1")',
            app_source,
        )

    def test_installer_accepts_python_310_plus_and_installs_only_when_none_exists(self):
        root = Path(__file__).resolve().parents[1]
        setup_script = (root / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        uninstall_script = (root / "installer" / "uninstall_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("sys.version_info[:2] >= (3,10)", setup_script)
        self.assertIn("sys.version_info.releaselevel == 'final'", setup_script)
        self.assertIn("$launcher.Source -0p", setup_script)
        self.assertIn("Sort-Object", setup_script)
        self.assertIn("Install-PythonStable", setup_script)
        self.assertIn("python-base", setup_script)
        self.assertIn("if (-not $python -and -not $CheckOnly) { $python = Install-PythonStable $requirements }", setup_script)
        self.assertIn("Test-PythonDependencyCompatibility", setup_script)
        self.assertIn("--dry-run", setup_script)
        self.assertIn("Sort-Object -Property @{ Expression = { [version]$_.Version }; Descending = $true }", setup_script)
        self.assertIn("python-3.14.10-embed-amd64.zip", setup_script)
        self.assertIn("python314._pth", setup_script)
        self.assertNotIn("python-3.15.2-amd64.exe", setup_script)
        self.assertNotIn('Mark-DependencyInstalled "python"', setup_script)
        self.assertIn('Remove-PathSafely (Join-Path $AppDir "python-base") "app-local Python base"', uninstall_script)
        self.assertIn('Remove-PathSafely (Join-Path $AppDir "runtime") "isolated Python runtime"', uninstall_script)
        self.assertIn('Remove-PathSafely $localRoot "StreamSnip AI app data"', uninstall_script)
        self.assertNotIn("Install-Python312", setup_script)
        self.assertIn('runtime.previous', setup_script)
        self.assertIn('Runtime migration failed. The previous working Python runtime was restored.', setup_script)
        self.assertIn('The new Python runtime does not match the selected Python', setup_script)

    def test_ai_settings_replace_existing_provider_key(self):
        class MemoryCredentialStore:
            def __init__(self):
                self.values = {}

            def set(self, provider, name, value):
                self.values[(provider, name)] = value

            def get(self, provider, name):
                return self.values.get((provider, name), "")

            def delete(self, provider, name):
                return self.values.pop((provider, name), None) is not None

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            store = MemoryCredentialStore()
            with patch.object(autoclip, "AI_SETTINGS_FILE", path), patch.object(autoclip, "_credential_store_for", return_value=store):
                autoclip.save_ai_settings({
                    "provider": "gemini",
                    "gemini_api_key": "old-provider-key",
                })
                saved = autoclip.save_ai_settings({
                    "provider": "gemini",
                    "gemini_api_key": "replacement-provider-key",
                })
                reloaded = autoclip.load_ai_settings()

        self.assertTrue(saved["gemini_key_set"])
        self.assertEqual(reloaded["gemini_api_key"], "replacement-provider-key")
        self.assertNotIn("replacement-provider-key", str(saved))

    def test_ai_settings_reports_credential_store_that_refuses_replacement(self):
        class StaleCredentialStore:
            def __init__(self):
                self.value = ""

            def set(self, provider, name, value):
                if not self.value:
                    self.value = value

            def get(self, provider, name):
                return self.value

            def delete(self, provider, name):
                self.value = ""
                return True

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            store = StaleCredentialStore()
            with patch.object(autoclip, "AI_SETTINGS_FILE", path), patch.object(autoclip, "_credential_store_for", return_value=store):
                autoclip.save_ai_settings({
                    "provider": "gemini",
                    "gemini_api_key": "existing-key",
                })
                with self.assertRaisesRegex(RuntimeError, "could not verify the replacement"):
                    autoclip.save_ai_settings({
                        "provider": "gemini",
                        "gemini_api_key": "new-key",
                    })

        self.assertEqual(store.value, "existing-key")

    def test_engine_refreshes_ai_credentials_before_each_processed_chunk(self):
        engine = autoclip.Engine(autoclip.clean_cfg({}), lambda *_args: None)
        engine.ai_cfg_for_render = {
            "provider": "gemini",
            "gemini_api_key": "previous-key",
        }
        latest = {
            "provider": "gemini",
            "gemini_api_key": "replacement-key",
            "gemini_model": "gemini-test",
        }
        with patch.object(autoclip, "load_ai_settings", return_value=latest) as load, patch.object(engine, "_process") as process:
            engine.process("chunk.mp4")

        load.assert_called_once_with()
        process.assert_called_once_with("chunk.mp4")
        self.assertEqual(engine.ai_cfg_for_render, latest)

    def test_ai_settings_preserve_one_time_huggingface_setup_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text(__import__("json").dumps({
                "provider": "hooks",
                "huggingface_setup_completed": True,
            }), encoding="utf-8")
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                loaded = autoclip.load_ai_settings()
                self.assertEqual(loaded["huggingface_setup_completed"], "True")
                autoclip.save_ai_settings({"provider": "gemini"})
                stored = __import__("json").loads(path.read_text(encoding="utf-8"))
                self.assertTrue(stored["huggingface_setup_completed"])
                self.assertNotIn("huggingface_setup_completed", autoclip.public_ai_settings())

    def test_ai_settings_default_huggingface_setup_choice_is_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            with patch.object(autoclip, "AI_SETTINGS_FILE", path):
                self.assertEqual(autoclip.load_ai_settings()["huggingface_setup_completed"], "false")

    def test_ai_settings_can_clear_saved_credentials(self):
        class MemoryCredentialStore:
            values = {}
            def set(self, provider, name, value): self.values[(provider, name)] = value
            def get(self, provider, name): return self.values.get((provider, name), "")
            def delete(self, provider, name): return self.values.pop((provider, name), None) is not None

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            store = MemoryCredentialStore()
            with patch.object(autoclip, "AI_SETTINGS_FILE", path), \
                 patch.object(autoclip, "_credential_store_for", return_value=store):
                autoclip.save_ai_settings({
                    "provider": "gemini",
                    "gemini_api_key": "gemini-secret",
                    "huggingface_token": "hf-secret",
                })
                cleared = autoclip.save_ai_settings({
                    "clear_gemini_key": True,
                    "clear_huggingface_token": True,
                })
                stored = path.read_text(encoding="utf-8")
            self.assertFalse(cleared["gemini_key_set"])
            self.assertFalse(cleared["huggingface_token_set"])
            self.assertNotIn("gemini-secret", stored)
            self.assertNotIn("hf-secret", stored)
            self.assertEqual(store.get("ai", "gemini_api_key"), "")
            self.assertEqual(store.get("ai", "huggingface_token"), "")
            self.assertNotEqual(__import__("os").environ.get("HF_TOKEN"), "hf-secret")
            self.assertNotEqual(__import__("os").environ.get("HUGGING_FACE_HUB_TOKEN"), "hf-secret")

    def test_app_update_uses_registered_install_version_and_release_checksum(self):
        digest = "a" * 64
        release = {
            "tag_name": "v4.0.10",
            "name": "StreamSnip AI 4.0.10",
            "html_url": "https://github.com/sifat-jaman-13/stream-clip-ai/releases/tag/v4.0.10",
            "assets": [{
                "name": "StreamSnipAI-Setup.exe",
                "browser_download_url": "https://github.com/sifat-jaman-13/stream-clip-ai/releases/download/v4.0.10/StreamSnipAI-Setup.exe",
                "digest": "sha256:" + digest,
                "size": 12345,
            }],
        }
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(release).encode("utf-8")
        installed = {
            "version": "4.0.6",
            "installed": True,
            "install_dir": r"C:\Apps\StreamSnip AI Native",
            "app_executable": r"C:\Apps\StreamSnip AI Native\shell\StreamSnipAI.exe",
        }
        with patch.object(autoclip, "_installed_app_info", return_value=installed, create=True), \
             patch.object(autoclip.urllib.request, "urlopen", return_value=response):
            result = autoclip.check_app_update()

        self.assertEqual(result["current"], "4.0.6")
        self.assertEqual(result["latest"], "4.0.10")
        self.assertTrue(result["update"])
        self.assertTrue(result["can_install"])
        self.assertEqual(result["installer_sha256"], digest)
        self.assertEqual(result["installer_size"], 12345)
        self.assertEqual(result["installer_url"], release["assets"][0]["browser_download_url"])

    def test_app_update_does_not_offer_native_installer_for_source_checkout(self):
        release = {
            "tag_name": "v4.1.4",
            "html_url": "https://github.com/sifat-jaman-13/stream-clip-ai/releases/tag/v4.1.4",
            "assets": [{
                "name": "StreamSnipAI-Setup.exe",
                "browser_download_url": "https://github.com/sifat-jaman-13/stream-clip-ai/releases/download/v4.1.4/StreamSnipAI-Setup.exe",
                "digest": "sha256:" + ("a" * 64),
                "size": 12345,
            }],
        }
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(release).encode("utf-8")
        with patch.object(autoclip, "_installed_app_info", return_value={
            "version": "4.1.3", "installed": False,
        }), patch.object(autoclip.urllib.request, "urlopen", return_value=response):
            result = autoclip.check_app_update()

        self.assertTrue(result["update"])
        self.assertFalse(result["installed"])
        self.assertFalse(result["can_install"])
        self.assertTrue(result["installer_url"])

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows-only native installer handoff")
    def test_install_app_update_downloads_verifies_and_schedules_installer(self):
        payload = b"test-installer-payload"
        digest = __import__("hashlib").sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            response = MagicMock()
            response.__enter__.return_value.read.side_effect = [payload, b""]
            release = {
                "current": "4.0.6",
                "latest": "4.0.10",
                "update": True,
                "installer_url": "https://github.com/sifat-jaman-13/stream-clip-ai/releases/download/v4.0.10/StreamSnipAI-Setup.exe",
                "installer_name": "StreamSnipAI-Setup.exe",
                "installer_sha256": digest,
                "installer_size": len(payload),
                "can_install": True,
            }
            installed = {
                "version": "4.0.6",
                "installed": True,
                "install_dir": directory,
                "app_executable": str(Path(directory) / "shell" / "StreamSnipAI.exe"),
            }
            with patch.object(autoclip, "check_app_update", return_value=release), \
                 patch.object(autoclip, "_installed_app_info", return_value=installed, create=True), \
                 patch.object(autoclip.urllib.request, "urlopen", return_value=response), \
                 patch.object(autoclip.tempfile, "mkdtemp", return_value=directory), \
                 patch.object(autoclip.os, "getppid", return_value=4321), \
                 patch.object(autoclip.subprocess, "Popen") as launch_helper:
                result = autoclip.install_app_update(parent_pid=4321)

            self.assertTrue(result["ok"])
            self.assertTrue(result["pending_restart"])
            self.assertEqual(result["latest"], "4.0.10")
            downloaded = Path(directory) / "StreamSnipAI-Setup.exe"
            self.assertEqual(downloaded.read_bytes(), payload)
            helper = Path(directory) / "install-update.ps1"
            self.assertTrue(helper.is_file())
            self.assertIn("ParentPid", helper.read_text(encoding="utf-8-sig"))
            helper_args = launch_helper.call_args.args[0]
            installer_index = helper_args.index("-InstallerPath")
            self.assertEqual(helper_args[installer_index + 1], str(downloaded))
            self.assertIn("4321", str(launch_helper.call_args))

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows-only native installer handoff")
    def test_install_app_update_rejects_a_bad_checksum_before_launching(self):
        payload = b"tampered-installer"
        with tempfile.TemporaryDirectory() as directory:
            response = MagicMock()
            response.__enter__.return_value.read.side_effect = [payload, b""]
            release = {
                "current": "4.0.6",
                "latest": "4.0.10",
                "update": True,
                "installer_url": "https://github.com/sifat-jaman-13/stream-clip-ai/releases/download/v4.0.10/StreamSnipAI-Setup.exe",
                "installer_name": "StreamSnipAI-Setup.exe",
                "installer_sha256": "0" * 64,
                "installer_size": len(payload),
                "can_install": True,
            }
            with patch.object(autoclip, "check_app_update", return_value=release), \
                 patch.object(autoclip, "_installed_app_info", return_value={"version": "4.0.6", "installed": True, "install_dir": directory,
                     "app_executable": str(Path(directory) / "shell" / "StreamSnipAI.exe")}, create=True), \
                 patch.object(autoclip.urllib.request, "urlopen", return_value=response), \
                 patch.object(autoclip.tempfile, "mkdtemp", return_value=directory), \
                 patch.object(autoclip.os, "getppid", return_value=4321), \
                 patch.object(autoclip.subprocess, "Popen") as launch_helper:
                with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                    autoclip.install_app_update(parent_pid=4321)
            launch_helper.assert_not_called()
    def test_app_update_refuses_installer_assets_outside_official_github_release(self):
        release = {
            "tag_name": "v4.0.10",
            "assets": [{
                "name": "StreamSnipAI-Setup.exe",
                "browser_download_url": "https://attacker.example/setup.exe",
                "digest": "sha256:" + ("a" * 64),
            }],
        }
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(release).encode("utf-8")
        with patch.object(autoclip, "_installed_app_info", return_value={"version": "4.0.6"}), \
             patch.object(autoclip.urllib.request, "urlopen", return_value=response):
            result = autoclip.check_app_update()

        self.assertTrue(result["update"])
        self.assertFalse(result["can_install"])
        self.assertEqual(result["installer_url"], "")
        self.assertEqual(result["installer_sha256"], "")

    def test_newer_installed_version_is_not_reported_as_outdated(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"tag_name":"v1.1.5"}'
        with patch.object(autoclip, "APP_VERSION", "1.1.6"), patch.object(
            autoclip, "_installed_app_info", return_value={"version": "1.1.6", "installed": False}
        ), patch.object(autoclip.urllib.request, "urlopen", return_value=response):
            result = autoclip.check_app_update()
        self.assertFalse(result["update"])

    def test_large_v3_turbo_cache_uses_its_actual_hugging_face_namespace(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "hub" / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"
            model_file = cache / "snapshots" / "snapshot-id" / "model.bin"
            model_file.parent.mkdir(parents=True)
            model_file.touch()
            response = MagicMock()
            response.__enter__.return_value.read.return_value = b'{"info":{"version":"1.0"}}'
            with patch.dict("os.environ", {"HF_HOME": directory}), \
                 patch.object(autoclip, "load_settings", return_value={"model": "large-v3-turbo"}), \
                 patch.object(autoclip, "run", return_value=types.SimpleNamespace(stdout="ffmpeg version 1.0")), \
                 patch.object(autoclip.importlib_metadata, "version", return_value="1.0"), \
                 patch.object(autoclip.urllib.request, "urlopen", return_value=response):
                result = autoclip.check_updates()
        model = next(item for item in result["items"] if item["name"] == "Speech model: large-v3-turbo")
        self.assertEqual(model["current"], "Cached")
        self.assertFalse(model["update"])

    def test_verified_app_owned_whisper_model_is_reused_without_hub_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            model_file = Path(directory) / "distil-large-v3" / "model.bin"
            model_file.parent.mkdir(parents=True)
            model_file.touch()
            with patch.object(autoclip, "WHISPER_MODELS", Path(directory)):
                self.assertEqual(autoclip.download_whisper_model("distil-large-v3"),
                                 str(model_file.parent))

    def test_nonfinite_settings_use_defaults(self):
        cfg = autoclip.clean_cfg({"min_score": float("inf"), "cam_x": float("nan")})
        self.assertEqual(cfg["min_score"], autoclip.DEFAULTS["min_score"])
        self.assertEqual(cfg["cam_x"], autoclip.DEFAULTS["cam_x"])

    def test_frozen_app_finds_ffmpeg_next_to_its_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            internal = root / "_internal"
            internal.mkdir()
            ffmpeg_dir = root / "vendor" / "ffmpeg"
            ffmpeg_dir.mkdir(parents=True)
            ffmpeg = ffmpeg_dir / ("ffmpeg.exe" if autoclip.os.name == "nt" else "ffmpeg")
            ffmpeg.touch()
            with patch.object(autoclip, "HERE", internal), patch.object(
                autoclip.sys, "executable", str(root / ("StreamSnipAI.exe" if autoclip.os.name == "nt" else "StreamSnipAI"))
            ):
                self.assertEqual(Path(autoclip.ffmpeg_exe()).resolve(), ffmpeg.resolve())

    def test_installed_source_finds_assets_in_parent_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            assets = root / "assets"
            source.mkdir()
            assets.mkdir()
            icon = assets / "app-icon.png"
            logo = assets / "brand-logo.png"
            icon.write_bytes(b"icon")
            logo.write_bytes(b"logo")
            with patch.object(autoclip, "HERE", source):
                self.assertEqual(autoclip.asset_file("app-icon.png"), icon.resolve())
                self.assertEqual(autoclip.asset_file("brand-logo.png"), logo.resolve())
                self.assertIsNone(autoclip.asset_file("../settings.json"))

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows-only window API")
    def test_post_close_message_targets_only_the_visible_owned_app_window(self):
        import ctypes
        from ctypes import wintypes

        class User32:
            def __init__(self):
                self.messages = []
            def EnumWindows(self, callback, _):
                callback(101, 0)
                callback(202, 0)
            def GetWindowThreadProcessId(self, hwnd, target):
                ctypes.cast(target, ctypes.POINTER(wintypes.DWORD)).contents.value = (
                    4321 if hwnd == 101 else 9999
                )
                return 1
            def IsWindowVisible(self, hwnd):
                return True
            def PostMessageW(self, hwnd, message, wparam, lparam):
                self.messages.append((hwnd, message, wparam, lparam))
                return True

        user32 = User32()
        self.assertTrue(autoclip.post_close_message_to_process_windows(4321, user32))
        self.assertEqual(user32.messages, [(101, 0x0010, 0, 0)])

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows-only process shutdown")
    def test_app_window_close_requests_graceful_process_tree_exit(self):
        process = MagicMock()
        process.poll.return_value = None
        process.pid = 4321
        with patch.object(autoclip.subprocess, "run") as run:
            self.assertTrue(autoclip.request_app_window_close(process, timeout=0.1))
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["taskkill.exe", "/PID", "4321"])
        self.assertNotIn("/F", command)
        process.wait.assert_called_once_with(timeout=0.1)

    @unittest.skipUnless(autoclip.os.name == "nt", "Windows-only browser app launch")
    def test_open_window_launches_an_isolated_tracked_browser_app(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = root / "StreamSnip AI" / "app-window-profile" / "msedge"
            child = MagicMock()
            exists = lambda candidate: str(candidate).lower().endswith("msedge.exe")
            with patch.dict(autoclip.os.environ, {
                "PROGRAMFILES(X86)": str(root),
                "PROGRAMFILES": str(root),
                "LOCALAPPDATA": str(root),
            }), patch.object(autoclip.os.path, "exists", side_effect=exists), \
                 patch.object(autoclip.shutil, "which", return_value=None), \
                 patch.object(autoclip, "popen", return_value=child) as launch, \
                 patch.object(autoclip, "_data_root", root):
                autoclip.open_window("http://127.0.0.1:45678/dashboard/")

            launch.assert_called_once()
            arguments = launch.call_args.args[0]
            self.assertIn("--app=http://127.0.0.1:45678/dashboard/", arguments)
            self.assertIn("--user-data-dir=" + str(profile), arguments)
            self.assertTrue(profile.is_dir())

    def test_creator_studio_quit_shows_a_shutdown_overlay(self):
        root = Path(__file__).resolve().parents[1]
        app_source = (root / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn("shutdown-overlay", app_source)
        self.assertIn("Closing StreamSnip AI", app_source)
        self.assertIn("Your finished clips stay safe.", app_source)

    def test_native_creator_studio_does_not_open_a_long_lived_window_lease(self):
        root = Path(__file__).resolve().parents[1]
        app_source = (root / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertNotIn("installWindowLeaseLifecycle()", app_source)

    def test_window_close_quits_but_page_reload_can_reconnect(self):
        dashboard_api = (Path(__file__).resolve().parents[1] / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
        self.assertIn('window.addEventListener("pagehide"', dashboard_api)
        self.assertIn('window.addEventListener("pageshow"', dashboard_api)
        self.assertIn("/api/window/lease", dashboard_api)

    def test_pagehide_releases_its_named_lease_without_waiting_for_sse_disconnect(self):
        timer = MagicMock()
        original_leases = set(autoclip._WINDOW_LEASES)
        try:
            autoclip._WINDOW_LEASES.clear()
            with patch.object(autoclip.threading, "Timer", return_value=timer):
                lease = autoclip.begin_window_lease("test-window-close")
                self.assertEqual(lease, "test-window-close")
                self.assertTrue(autoclip.close_window_lease("test-window-close"))
                self.assertNotIn("test-window-close", autoclip._WINDOW_LEASES)
                timer.start.assert_called_once_with()
                # The late SSE finally callback must be harmless and idempotent.
                autoclip.end_window_lease(lease)
        finally:
            autoclip.cancel_window_close_shutdown()
            autoclip._WINDOW_LEASES.clear()
            autoclip._WINDOW_LEASES.update(original_leases)

    def test_closing_one_window_does_not_close_other_window_leases(self):
        timer = MagicMock()
        original_leases = set(autoclip._WINDOW_LEASES)
        original_closed = set(autoclip._WINDOW_CLOSED_LEASES)
        was_quit = autoclip.QUIT.is_set()
        try:
            autoclip._WINDOW_LEASES.clear()
            autoclip._WINDOW_CLOSED_LEASES.clear()
            autoclip.QUIT.clear()
            with patch.object(autoclip.threading, "Timer", return_value=timer):
                first = autoclip.begin_window_lease("window-one")
                second = autoclip.begin_window_lease("window-two")
                self.assertTrue(autoclip.close_window_lease(first))
                self.assertNotIn(first, autoclip._WINDOW_LEASES)
                self.assertIn(second, autoclip._WINDOW_LEASES)
                timer.start.assert_not_called()
                autoclip.end_window_lease(second)
                timer.start.assert_called_once_with()
        finally:
            autoclip.cancel_window_close_shutdown()
            autoclip._WINDOW_LEASES.clear()
            autoclip._WINDOW_LEASES.update(original_leases)
            autoclip._WINDOW_CLOSED_LEASES.clear()
            autoclip._WINDOW_CLOSED_LEASES.update(original_closed)
            if was_quit:
                autoclip.QUIT.set()

    def test_close_received_before_stream_start_cannot_resurrect_window(self):
        timer = MagicMock()
        original_leases = set(autoclip._WINDOW_LEASES)
        original_closed = set(autoclip._WINDOW_CLOSED_LEASES)
        was_quit = autoclip.QUIT.is_set()
        try:
            autoclip._WINDOW_LEASES.clear()
            autoclip._WINDOW_CLOSED_LEASES.clear()
            autoclip.QUIT.clear()
            with patch.object(autoclip.threading, "Timer", return_value=timer):
                self.assertFalse(autoclip.close_window_lease("late-window"))
                self.assertIsNone(autoclip.begin_window_lease("late-window"))
                self.assertNotIn("late-window", autoclip._WINDOW_LEASES)
                timer.start.assert_called_once_with()
        finally:
            autoclip.cancel_window_close_shutdown()
            autoclip._WINDOW_LEASES.clear()
            autoclip._WINDOW_LEASES.update(original_leases)
            autoclip._WINDOW_CLOSED_LEASES.clear()
            autoclip._WINDOW_CLOSED_LEASES.update(original_closed)
            if was_quit:
                autoclip.QUIT.set()

    def test_window_reload_cancels_pending_close_shutdown(self):
        timer = MagicMock()
        with patch.object(autoclip.threading, "Timer", return_value=timer):
            autoclip.schedule_window_close_shutdown()
            timer.start.assert_called_once_with()
            autoclip.cancel_window_close_shutdown()
        timer.cancel.assert_called_once_with()

    def test_active_window_lease_defers_close_until_socket_ends(self):
        timer = MagicMock()
        with patch.object(autoclip.threading, "Timer", return_value=timer):
            lease = autoclip.begin_window_lease()
            autoclip.schedule_window_close_shutdown()
            timer.start.assert_not_called()
            autoclip.end_window_lease(lease)
            timer.start.assert_called_once_with()
            autoclip.cancel_window_close_shutdown()


    def test_explicit_empty_post_hashtags_do_not_add_generic_clip_tags(self):
        metadata = autoclip.build_clip_metadata_text(
            "clip.mp4", "source.ts", 2, 12, "A transcript.",
            post_title="A Specific Clip Title",
            post_description="Review the video context before posting.",
            post_hashtags=[],
        )
        self.assertNotIn("#clips", metadata)
        self.assertNotIn("#viral", metadata)
        self.assertNotIn("#shorts", metadata)

    def test_low_confidence_clip_metadata_blocks_automatic_publishing_until_review(self):
        with tempfile.TemporaryDirectory() as directory:
            clip = Path(directory) / "needs-review.mp4"
            clip.write_bytes(b"video")
            autoclip.set_clip_needs_review(clip, True)
            self.assertTrue(autoclip.clip_needs_review(clip))
            core = object.__new__(autoclip.Core)
            core.publisher = MagicMock()
            core.publishing = {"provider": "zernio"}
            core.push = MagicMock()
            core._submit_clip_if_approved(clip)
            core.publisher.submit.assert_not_called()
            core.push.assert_called_once()
            self.assertIn("needs manual review", core.push.call_args.args[0].lower())
            autoclip.set_clip_needs_review(clip, False)
            self.assertFalse(autoclip.clip_needs_review(clip))
            core._submit_clip_if_approved(clip)
            core.publisher.submit.assert_called_once_with(clip)

    def test_unlink_clip_pair_removes_internal_review_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            clip = Path(directory) / "review.mp4"
            clip.write_bytes(b"video")
            clip.with_suffix(".txt").write_text("title", encoding="utf-8")
            autoclip.set_clip_needs_review(clip, True)
            autoclip._unlink_clip_pair(clip)
            self.assertFalse(clip.exists())
            self.assertFalse(clip.with_suffix(".txt").exists())
            self.assertFalse(autoclip.clip_needs_review(clip))

    def test_clip_metadata_title_stays_within_youtube_limit_and_keeps_full_text(self):
        transcript = (
            "This is a deliberately long first sentence that exceeds the YouTube title limit "
            "while preserving the complete spoken words in the description for upload."
        )
        metadata = autoclip.build_clip_metadata_text(
            "long_clip.mp4", "source_recording.ts", 4, 38, transcript
        )
        title, description = metadata.split("\n", 1)
        self.assertLessEqual(len(title), 100)
        self.assertTrue(title.endswith("..."))
        self.assertIn(transcript, description)


    def test_profanity_filter_masks_words_without_substring_false_positives(self):
        words = [
            (1.0, 1.2, "The"),
            (1.2, 1.6, "Fucking"),
            (1.6, 1.9, "game"),
            (1.9, 2.2, "shit!"),
            (2.2, 2.5, "is"),
            (2.5, 2.8, "over."),
        ]
        filtered = autoclip.censor_transcript_words(words)
        self.assertEqual(filtered[1][2], "****")
        self.assertEqual(filtered[3][2], "****")
        jesus = autoclip.censor_transcript_words([(0.0, 0.2, "Jesus"), (0.2, 0.5, "Christ!")])
        self.assertEqual([word[2] for word in jesus], ["****", "****"])
        self.assertEqual(filtered[2][2], "game")
        self.assertEqual(filtered[1][:2], words[1][:2])
        self.assertEqual(filtered[2], words[2])

        # Whole-token matching must not censor innocent words containing "ass".
        safe_text = autoclip.censor_profanity_text("The assistant passed the class.")
        self.assertEqual(safe_text, "The assistant passed the class.")

    def test_profanity_filter_detects_common_variants_and_avoids_substring_matches(self):
        words = [
            (0.0, 0.2, "fuk"),
            (0.2, 0.4, "sh1t"),
            (0.4, 0.6, "bullsh*t"),
            (0.6, 0.8, "dipshit"),
            (0.8, 1.0, "shite"),
            (1.0, 1.2, "assistant"),
            (1.2, 1.4, "classic"),
            (1.4, 1.6, "passionate"),
        ]
        filtered = autoclip.censor_transcript_words(words)
        self.assertEqual([entry[2] for entry in filtered],
                         ["****", "****", "****", "****", "****", "assistant", "classic", "passionate"])
        self.assertEqual(
            autoclip.censor_profanity_text("That was f*cked, bullsh*t, and a$$! The assistant passed."),
            "That was ****, ****, and ****! The assistant passed."
        )
        multilingual = autoclip.censor_transcript_words([
            (0.0, 0.2, "chutiya"), (0.2, 0.4, "blyat"), (0.4, 0.6, "coño")
        ])
        self.assertEqual([entry[2] for entry in multilingual], ["****", "****", "****"])

    def test_profanity_filter_supports_multiword_and_custom_terms(self):
        words = [
            (0.0, 0.2, "You"),
            (0.2, 0.4, "son"),
            (0.4, 0.6, "of"),
            (0.6, 0.8, "a"),
            (0.8, 1.0, "bitch!"),
            (1.0, 1.2, "you"),
            (1.2, 1.4, "absolute"),
            (1.4, 1.6, "clown"),
        ]
        filtered = autoclip.censor_transcript_words(words, extra_terms="absolute clown")
        self.assertEqual([entry[2] for entry in filtered],
                         ["You", "****", "****", "****", "****", "you", "****", "****"])
        self.assertEqual(
            autoclip.censor_profanity_text("You absolute clown!", extra_terms="absolute clown"),
            "You **** ****!"
        )

    def test_profanity_filter_can_be_disabled_and_defaults_to_enabled(self):
        self.assertTrue(autoclip.clean_cfg({})["profanity_filter_enabled"])
        self.assertEqual(autoclip.clean_cfg({})["profanity_audio_mode"], "beep")
        self.assertEqual(autoclip.clean_cfg({"profanity_audio_mode": "mute"})["profanity_audio_mode"], "mute")
        self.assertEqual(autoclip.clean_cfg({"profanity_audio_mode": "unknown"})["profanity_audio_mode"], "beep")
        self.assertFalse(autoclip.clean_cfg({
            "profanity_filter_enabled": False
        })["profanity_filter_enabled"])
        words = [(0.0, 0.5, "fuck")]
        self.assertEqual(
            autoclip.censor_transcript_words(words, enabled=False),
            words
        )
        self.assertEqual(
            autoclip.censor_profanity_text("fuck you", enabled=False),
            "fuck you"
        )

    def test_profanity_audio_filter_beeps_only_at_detected_word_timestamps(self):
        words = [
            (12.1, 12.4, "****"),
            (12.45, 12.8, "****"),
            (15.0, 15.3, "****"),
            (16.0, 16.4, "clean"),
        ]
        audio_filter = autoclip.profanity_audio_filter(words, 10.0, 18.0, mode="beep")
        self.assertIn("aeval=exprs=", audio_filter)
        self.assertIn(":channel_layout=stereo", audio_filter)
        self.assertIn("sin(2*PI*1000*t)", audio_filter)
        self.assertIn("between(t,2.080,2.820)", audio_filter)
        self.assertIn("between(t,4.980,5.320)", audio_filter)
        self.assertNotIn("between(t,6.000", audio_filter)

    def test_profanity_audio_filter_can_mute_instead_of_beeping(self):
        words = [(12.1, 12.4, "****")]
        audio_filter = autoclip.profanity_audio_filter(words, 10.0, 18.0, mode="mute")
        self.assertIn("volume=0:enable=", audio_filter)
        self.assertIn("between(t,2.080,2.420)", audio_filter)



    def test_post_description_drops_quote_paragraph_made_unreadable_by_profanity_filter(self):
        description = "What the fucking hell should we do? We are going now." + "\n\n" + (
            "The streamer changes course after the plan becomes too risky."
        )
        result = autoclip.sanitize_post_description(description)
        self.assertNotIn("****", result)
        self.assertNotIn("fucking", result)
        self.assertIn("The streamer changes course", result)

    def test_post_description_uses_review_copy_when_every_paragraph_is_heavily_censored(self):
        description = "That was fucking shit." + "\n\n" + "This is bullshit."
        result = autoclip.sanitize_post_description(description)
        self.assertEqual(
            result,
            "Review the clip and edit this description to keep its spoken context clear before publishing.",
        )
        self.assertNotIn("****", result)

    def test_post_description_preserves_a_single_word_redaction(self):
        description = "That was a shit moment and the game kept going."
        result = autoclip.sanitize_post_description(description)
        self.assertEqual(result, "That was a **** moment and the game kept going.")

    def test_post_description_removes_quotes_already_masked_in_the_transcript(self):
        description = (
            "**** Right You Should **** **** **** **** We are Going **** **** Oh Wow, Lou, in You Get."
            + "\n\n"
            + "The speech transcript is fragmented, so the actual context cannot be confirmed."
        )
        result = autoclip.sanitize_post_description(description)
        self.assertNotIn("****", result)
        self.assertNotIn("Right You Should", result)
        self.assertIn("The speech transcript is fragmented", result)


    def test_renderer_beeps_profanity_and_sanitizes_ai_generated_metadata(self):
        cfg = autoclip.clean_cfg({})
        engine = autoclip.Engine(cfg, lambda *_: None)
        engine.ai_cfg_for_render = {"provider": "gemini", "gemini_api_key": "test-key", "gemini_model": "gemini-3.1-flash-lite"}
        words = [
            (10.2, 10.6, "This"),
            (10.6, 11.2, "fucking"),
            (11.2, 11.7, "worked!"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)

            def fake_run(command, cwd, **_kwargs):
                (Path(cwd) / command[-1]).write_bytes(b"test video")
                return types.SimpleNamespace(returncode=0, stderr="")

            with patch.object(autoclip, "OUT", output), \
                 patch.object(autoclip, "make_ass") as make_ass, \
                 patch.object(autoclip, "run", side_effect=fake_run) as render_run, \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "generate_social_copy", return_value={
                     "title": "This fucking worked!",
                     "description": "That was a fucking shit moment.",
                     "hashtags": ["#gaming", "#bullshit"],
                 }) as copy:
                engine.render("source_recording.mp4", 10, 18, words, "filtered_clip")

            filtered_words = make_ass.call_args.args[0]
            self.assertEqual(filtered_words[1][2], "****")
            self.assertEqual(copy.call_args.args[0], "This **** worked!")
            command = render_run.call_args.args[0]
            audio_filter = command[command.index("-af") + 1]
            self.assertIn("aeval=exprs=", audio_filter)
            self.assertIn("between(t,0.580,1.220)", audio_filter)

            metadata = (output / "filtered_clip.txt").read_text(encoding="utf-8").lower()
            metadata_lines = metadata.splitlines()
            self.assertIn("****", metadata_lines[0])
            public_description = "\n".join(metadata_lines[2:])
            self.assertNotIn("****", public_description)
            self.assertIn("review the clip and edit this description", public_description)
            self.assertNotIn("fucking", metadata)
            self.assertNotIn("bullshit", metadata)


    def test_streamlink_prefers_the_current_python_install_over_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            local_scripts = root / "Scripts"
            local_scripts.mkdir()
            local_exe = local_scripts / "streamlink.exe"
            local_exe.write_bytes(b"local entry point")
            foreign_exe = str(root / "Python314" / "Scripts" / "streamlink.exe")
            with patch.object(autoclip.sys, "prefix", str(root)), \
                 patch.object(autoclip.sys, "executable", str(root / "python.exe")), \
                 patch.object(autoclip.shutil, "which", return_value=foreign_exe):
                self.assertEqual(autoclip._find_streamlink_exe(), str(local_exe))

    def test_streamlink_environment_does_not_inject_foreign_python_paths(self):
        with patch.dict(autoclip.os.environ, {"PYTHONPATH": r"C:\\Python314\\Lib"}, clear=False):
            env = autoclip.streamlink_env()
        self.assertEqual(env["PYTHONPATH"], r"C:\\Python314\\Lib")


    def test_api_json_body_parser_accepts_empty_object(self):
        self.assertEqual(autoclip.parse_json_object(b""), {})
        self.assertEqual(autoclip.parse_json_object(b'{"ok": true}'), {"ok": True})

    def test_api_json_body_parser_rejects_malformed_json(self):
        with self.assertRaisesRegex(ValueError, "invalid JSON body"):
            autoclip.parse_json_object(b'{"settings":')

    def test_api_json_body_parser_rejects_non_object_payloads(self):
        for raw in (b"[]", b"null", b'"settings"', b"123"):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ValueError, "JSON body must be an object"):
                    autoclip.parse_json_object(raw)

    def test_api_json_body_parser_rejects_invalid_utf8(self):
        with self.assertRaisesRegex(ValueError, "invalid JSON body"):
            autoclip.parse_json_object(b"\xff")


    def test_installer_reuses_python_315_without_the_optional_onnxruntime_vad_wheel(self):
        root = Path(__file__).resolve().parents[1]
        setup_script = (root / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        python_support = (root / "installer" / "python315_support.ps1").read_text(encoding="utf-8")
        requirements = (root / "requirements.txt").read_text(encoding="utf-8")
        readme = (root / "README.md").read_text(encoding="utf-8")
        self.assertIn("New-StreamSnipRequirementsProfile", setup_script)
        self.assertIn("Install-StreamSnipDependencies", setup_script)
        self.assertIn("faster-whisper==1.2.1", python_support)
        self.assertIn("--no-deps", python_support)
        self.assertIn("onnxruntime", requirements)
        self.assertIn("3.15", python_support)
        self.assertIn("Test-PythonDependencyCompatibility $python $requirements", setup_script)
        self.assertIn("optional ONNX Runtime VAD is unavailable", python_support)
        self.assertIn('RuntimeSchema = "8"', setup_script)
        self.assertIn("$requiredModules += \"onnxruntime\"", setup_script)
        self.assertIn("$requiredImports += \"onnxruntime\"", setup_script)
        self.assertIn("pip uninstall", setup_script)
        self.assertIn("opencv-contrib-python-headless", setup_script)
        self.assertIn("Python 3.15", readme)
        self.assertIn("optional VAD filter", readme)
        self.assertIn("Python 3.14.10 runtime", readme)


    def test_local_api_bind_host_never_exposes_the_desktop_engine_on_network_interfaces(self):
        for requested in ("0.0.0.0", "::", "192.168.1.20", "*", ""):
            with self.subTest(requested=requested):
                self.assertEqual(autoclip.resolve_bind_host(requested), "127.0.0.1")
        self.assertEqual(autoclip.resolve_bind_host("localhost"), "localhost")
        self.assertEqual(autoclip.resolve_bind_host("::1"), "::1")

    def test_ai_provider_requests_reject_local_file_and_remote_plaintext_schemes(self):
        unsafe_urls = (
            "file:///C:/Windows/win.ini",
            "ftp://api.example/v1/chat",
            "http://api.example/v1/chat",
        )
        for url in unsafe_urls:
            with self.subTest(url=url):
                with patch("ai_highlights.safe_urlopen") as opener:
                    with self.assertRaisesRegex(ai_highlights.AIProviderError, "HTTPS"):
                        ai_highlights._json_request(url)
                    opener.assert_not_called()

    def test_ollama_accepts_docker_host_alias(self):
        with patch.object(ai_highlights, "_json_request", return_value={"models": []}) as request:
            self.assertEqual(ai_highlights.ollama_models("http://host.docker.internal:11434"), [])
        request.assert_called_once()

    def test_ai_provider_requests_allow_local_ollama_http(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"models": []}'

        with patch("ai_highlights.safe_urlopen", return_value=Response()) as opener:
            result = ai_highlights._json_request("http://127.0.0.1:11434/api/tags")
        self.assertEqual(result, {"models": []})
        opener.assert_called_once()


if __name__ == "__main__":
    unittest.main()
