from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import autoclip
import ai_highlights
import post_metadata


class UserAuditFixTests(unittest.TestCase):
    def test_load_ai_settings_preserves_builtin_hooks_and_huggingface_provider(self):
        class EmptyCredentialStore:
            def get(self, *_args):
                return ""

            def set(self, *_args):
                pass

        for provider in ("hooks", "huggingface"):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "ai_settings.json"
                path.write_text(json.dumps({"provider": provider}), encoding="utf-8")
                with patch.object(autoclip, "AI_SETTINGS_FILE", path), \
                     patch.object(autoclip, "_credential_store_for", return_value=EmptyCredentialStore()), \
                     patch.object(autoclip, "_register_runtime_log_secret"):
                    settings = autoclip.load_ai_settings()
                self.assertEqual(settings["provider"], provider)

    def test_save_ai_settings_accepts_builtin_hooks_provider(self):
        class EmptyCredentialStore:
            def get(self, *_args):
                return ""

            def set(self, *_args):
                pass

            def delete(self, *_args):
                pass

        current = {
            "provider": "gemini", "ollama_url": "http://127.0.0.1:11434",
            "ollama_model": "", "gemini_model": "model", "huggingface_model": "model",
            "custom_api_base": "https://example.com/v1", "custom_api_model": "",
            "custom_api_key": "", "gemini_api_key": "", "openai_api_base": "",
            "openai_model": "", "openai_api_key": "", "anthropic_api_base": "",
            "anthropic_model": "", "anthropic_api_key": "", "huggingface_token": "",
            "metadata_copy_enabled": "true",
        }
        saved = []
        with patch.object(autoclip, "load_ai_settings", return_value=dict(current)), \
             patch.object(autoclip, "_credential_store_for", return_value=EmptyCredentialStore()), \
             patch.object(autoclip, "atomic_json_write", side_effect=lambda _path, value: saved.append(value)), \
             patch.object(autoclip, "apply_huggingface_token"), \
             patch.object(autoclip, "_register_runtime_log_secret"), \
             patch.object(autoclip, "public_ai_settings", return_value={"provider": "hooks"}):
            result = autoclip.save_ai_settings({"provider": "hooks"})
        self.assertEqual(result["provider"], "hooks")
        self.assertEqual(saved[0]["provider"], "hooks")

    def test_gemini_model_discovery_uses_supplied_key_and_returns_only_model_ids(self):
        catalog = ["gemini-3.8-flash", "gemini-3.1-pro-preview"]
        with patch.object(autoclip, "load_ai_settings", return_value={"gemini_api_key": "saved-key"}), \
             patch.object(autoclip, "_gemini_available_models", return_value=catalog) as discover, \
             patch.object(autoclip, "_register_runtime_log_secret"):
            result = autoclip.discover_gemini_models({
                "gemini_api_key": "temporary-key",
                "gemini_model": "gemini-3.8-flash",
            })
        discover.assert_called_once_with("temporary-key")
        self.assertEqual(result["models"], catalog)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["selected_model"], "gemini-3.8-flash")
        self.assertNotIn("temporary-key", str(result))
        self.assertNotIn("saved-key", str(result))

    def test_dashboard_gemini_picker_is_populated_from_the_api_not_hardcoded_ids(self):
        root = Path(__file__).resolve().parents[1]
        app_source = (root / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        workspace_source = (root / "dashboard" / "src" / "workspace.ts").read_text(encoding="utf-8")
        self.assertIn("geminiModels.map((model)", app_source)
        self.assertIn("refreshGeminiModels", app_source)
        self.assertIn('"/api/ai/gemini/models"', workspace_source)
        self.assertNotIn('value="gemini-3.8-flash"', app_source)

    def test_ai_highlight_provider_failure_blocks_segment_instead_of_local_scoring(self):
        engine = autoclip.Engine(
            autoclip.clean_cfg({"mode": "file", "min_score": 70, "clips_per_chunk": 2}),
            lambda *_args: None,
        )
        engine.seg_seconds = 180
        rms = autoclip.np.full(180, 0.01, dtype=float)
        words = [(20.0, 20.5, "ordinary"), (80.0, 80.5, "omg")]
        failure = autoclip.AIProviderError(
            "All Gemini models failed. Start Ollama, change provider, or retry."
        )
        with patch.object(engine, "rms_per_second", return_value=rms), \
             patch.object(autoclip, "load_custom", return_value={}), \
             patch.object(autoclip, "load_ai_settings", return_value={"provider": "gemini"}), \
             patch.object(autoclip, "select_moments", side_effect=failure):
            with self.assertRaisesRegex(autoclip.AIProviderError, "Start Ollama"):
                engine.find_peaks("sample.wav", words)
        self.assertTrue(engine.ai_provider_blocked)
        self.assertIn("Start Ollama", engine.ai_provider_block_reason)

    def test_live_capture_stops_after_provider_failure_and_preserves_queued_segments(self):
        class FakeEngine:
            def __init__(self):
                self.cfg = {"mode": "live", "creator_id": "creator"}
                self.abort = False
                self.ai_provider_blocked = False
                self.ai_provider_block_reason = ""
                self.process_calls = 0
                self.stopped = False
                self.logs = []

            def process(self, _path):
                self.process_calls += 1
                raise autoclip.AIProviderError(
                    "Highlight analysis is blocked. Start Ollama or change provider/API key."
                )

            def stop(self):
                self.stopped = True

            def log(self, message):
                self.logs.append(message)

        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "seg_first.ts"
            second = Path(directory) / "seg_second.ts"
            first.write_bytes(b"first-recording")
            second.write_bytes(b"second-recording")
            engine = FakeEngine()

            self.assertFalse(autoclip._process_live_segment(engine, first))
            self.assertTrue(engine.ai_provider_blocked)
            self.assertTrue(engine.stopped)
            self.assertIn("Start Ollama", engine.ai_provider_block_reason)

            # A later queued source segment must not be analyzed after the outage.
            self.assertFalse(autoclip._process_live_segment(engine, second))
            self.assertEqual(engine.process_calls, 1)
            self.assertEqual(first.read_bytes(), b"first-recording")
            self.assertEqual(second.read_bytes(), b"second-recording")
            self.assertTrue(any("restart this creator" in line for line in engine.logs))

    def test_creator_error_status_survives_late_recording_and_done_events(self):
        import threading

        core = object.__new__(autoclip.Core)
        core.lock = threading.RLock()
        core.creators = {"creator": {"name": "Creator"}}
        core.creator_status = {
            "creator": {"phase": "error", "status": "AI analysis blocked — start/check Ollama."}
        }
        core.push = lambda _message: None

        autoclip.Core.emit_creator(core, "creator", "status", ("recording", "Recording...", 0))
        autoclip.Core.emit_creator(core, "creator", "done", "")
        self.assertEqual(core.creator_status["creator"]["phase"], "error")
        self.assertIn("Ollama", core.creator_status["creator"]["status"])

    def test_live_recording_is_preserved_when_highlight_provider_fails(self):
        import threading

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "seg_provider-failure.ts"
            source.write_bytes(b"recording-data")
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {
                "mode": "live", "creator_id": "creator", "min_score": 85,
                "pre": 20, "post": 15, "delete_rec": True,
            }
            engine.log = lambda _message: None
            engine.status = lambda *_args: None
            engine.check = lambda: None
            engine.transcribe = lambda _path: [(1.0, 1.5, "hello")]

            def fail_analysis(_path, _words):
                raise autoclip.AIProviderError("All AI providers failed. Start Ollama or retry.")

            engine.find_peaks = fail_analysis
            with patch.object(autoclip, "PROCESSING_LOCK", threading.Lock()):
                with self.assertRaisesRegex(autoclip.AIProviderError, "All AI providers failed"):
                    engine.process(source)
            self.assertEqual(source.read_bytes(), b"recording-data")

    def test_hype_words_adjust_ai_moment_ranking(self):
        engine = autoclip.Engine(
            autoclip.clean_cfg({"mode": "file", "min_score": 70, "clips_per_chunk": 2}),
            lambda *_args: None,
        )
        engine.seg_seconds = 180
        rms = autoclip.np.full(180, 0.01, dtype=float)
        words = [(80.0, 80.5, "omg")]
        with patch.object(engine, "rms_per_second", return_value=rms), \
             patch.object(autoclip, "load_custom", return_value={}), \
             patch.object(autoclip, "load_ai_settings", return_value={"provider": "gemini"}), \
             patch.object(autoclip, "select_moments", return_value=[(20, 80, ""), (80, 80, "")]):
            picks, _duration = engine.find_peaks("sample.wav", words)
        self.assertEqual(picks[0][0], 80)


    def test_hooks_provider_generates_local_hook_title_and_review_copy(self):
        result = post_metadata.generate_social_copy(
            "That was omg, no way, I cannot believe it",
            "Creator",
            {"provider": "hooks", "hook_terms": {"no way": 4.0}},
        )
        self.assertEqual(result["provider"], "built-in hook words")
        self.assertEqual(result["hook_term"], "no way")
        self.assertTrue(result["title"])
        self.assertTrue(result["description"])
        self.assertTrue(result["needs_review"])

    def test_gemini_quality_retry_uses_model_count_discovered_during_first_call(self):
        calls = []

        def response(_prompt, config, log=lambda _message: None):
            calls.append(len(calls) + 1)
            config["_gemini_copy_models"] = ["m1", "m2", "m3", "m4"]
            return {
                "title": "tiny" if len(calls) < 4 else "The No Way Reaction Changes Everything",
                "description": "A player says no way after the final call and laughs about the surprising result.",
                "hashtags": [],
                "_gemini_model": "m1",
            }

        transcript = "A player says no way after the final call and laughs about the surprising result before continuing the game."
        with patch.object(post_metadata, "_provider_response", side_effect=response), \
             patch.object(post_metadata, "_validate_description_length"), \
             patch.object(post_metadata, "_validate_description_structure"), \
             patch.object(post_metadata, "_validate_transcript_grounding"), \
             patch.object(post_metadata, "_reject_unsupported_ownership_claims"), \
             patch.object(post_metadata, "_reject_negated_name_context"):
            result = post_metadata.generate_social_copy(
                transcript, "Creator",
                {"provider": "gemini", "gemini_api_key": "test", "gemini_model": "m1"},
            )
        self.assertEqual(len(calls), 4)
        self.assertEqual(result["provider"], "gemini")

    def test_description_length_and_structure_use_the_same_word_limits(self):
        valid = "A player says no way after the final call and laughs about the surprising result."
        short = "A player says no way after the final call."
        post_metadata._validate_description_length(valid)
        post_metadata._validate_description_structure(valid)
        with self.assertRaises(post_metadata.AIProviderError):
            post_metadata._validate_description_length(short)
        with self.assertRaises(post_metadata.AIProviderError):
            post_metadata._validate_description_structure(short)

    def test_ollama_model_list_is_cached_and_embedding_model_is_never_selected(self):
        config = {
            "ollama_url": "http://ollama:11434",
            "ollama_model": "",
            "_ai_window": (0, 60),
        }
        with (
            patch.object(ai_highlights, "ollama_models", return_value=["nomic-embed-text", "qwen3.5:9b"]) as list_models,
            patch.object(ai_highlights, "_json_request", return_value={"response": '{"moments": []}'}) as request,
        ):
            ai_highlights._ollama("score this", config)
            ai_highlights._ollama("score next", config)
        self.assertEqual(list_models.call_count, 1)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[0].args[1]["model"], "qwen3.5:9b")

    def test_ollama_missing_selected_model_fails_instead_of_using_first_installed(self):
        with patch.object(ai_highlights, "ollama_models", return_value=["nomic-embed-text", "qwen3.5:9b"]):
            with self.assertRaisesRegex(ai_highlights.AIProviderError, "not installed"):
                ai_highlights._ollama(
                    "score this",
                    {"ollama_url": "http://127.0.0.1:11434", "ollama_model": "missing-model"},
                )

    def test_lan_and_docker_ollama_http_urls_are_allowed_but_public_http_is_rejected(self):
        self.assertEqual(
            ai_highlights._validated_provider_url("http://192.168.1.25:11434"),
            "http://192.168.1.25:11434",
        )
        self.assertEqual(
            ai_highlights._validated_provider_url("http://ollama:11434"),
            "http://ollama:11434",
        )
        with self.assertRaises(ai_highlights.AIProviderError):
            ai_highlights._validated_provider_url("http://example.com:11434")

    def test_connection_reset_during_json_response_is_retryable_provider_error(self):
        with patch("url_security.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("8.8.8.8", 443))]), \
             patch.object(ai_highlights, "safe_urlopen", side_effect=ConnectionResetError("peer reset")):
            with self.assertRaises(ai_highlights.AIProviderError) as raised:
                ai_highlights._json_request("https://api.example.com/v1", {"prompt": "test"})
        self.assertTrue(raised.exception.retryable)

    def test_gemini_quota_stops_copy_model_rotation_immediately(self):
        quota_error = ai_highlights.AIProviderError("HTTP 429: quota exhausted", quota=True, retryable=True)
        with (
            patch.object(post_metadata, "_gemini_available_models", return_value=["m1", "m2", "m3"]),
            patch.object(post_metadata, "_json_request", side_effect=quota_error) as request,
            patch.dict(post_metadata._GEMINI_MODEL_CACHE, {}, clear=True),
            patch.dict(post_metadata._GEMINI_ACTIVE_CACHE, {}, clear=True),
            patch.dict(ai_highlights._GEMINI_CACHE_IDS, {}, clear=True),
        ):
            with self.assertRaises(ai_highlights.AIProviderError):
                post_metadata._provider_response(
                    "write copy",
                    {"provider": "gemini", "gemini_api_key": "test", "gemini_model": "m1"},
                )
        self.assertEqual(request.call_count, 1)

    def test_graceful_live_stop_terminates_streamlink_but_keeps_ffmpeg_to_finalize_segment(self):
        class FakeProcess:
            def __init__(self):
                self.terminated = False

            def poll(self):
                return None

            def terminate(self):
                self.terminated = True

        engine = autoclip.Engine(autoclip.clean_cfg({"mode": "live"}), lambda *_args: None)
        streamlink = FakeProcess()
        ffmpeg = FakeProcess()
        engine.procs = [streamlink, ffmpeg]
        engine.stop(force=False)
        self.assertTrue(engine.stop_flag)
        self.assertFalse(engine.abort)
        self.assertTrue(streamlink.terminated)
        self.assertFalse(ffmpeg.terminated)

    def test_live_segment_enqueue_is_nonblocking_and_tracks_pending_work(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"mode": "live"}), lambda *_args: None)
        segment = Path(tempfile.gettempdir()) / "queue-test-segment.ts"
        while True:
            try:
                autoclip.LIVE_SEGMENT_QUEUE.get_nowait()
                autoclip.LIVE_SEGMENT_QUEUE.task_done()
            except autoclip.queue.Empty:
                break
        with patch.object(autoclip, "_ensure_live_segment_worker"):
            queued = autoclip._enqueue_live_segment(engine, segment)
        self.assertTrue(queued)
        self.assertEqual(engine.pending_segments, 1)
        item = autoclip.LIVE_SEGMENT_QUEUE.get_nowait()
        self.assertEqual(item[0], engine)
        self.assertEqual(item[1], segment)
        autoclip.LIVE_SEGMENT_QUEUE.task_done()
        with engine.pending_condition:
            engine.pending_segments = 0
            engine.pending_condition.notify_all()

    def test_live_startup_recovery_queues_unprocessed_segments_only(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"mode": "live"}), lambda *_args: None)
        with tempfile.TemporaryDirectory() as directory:
            engine.rec_dir = directory
            pending = Path(directory) / "seg_1201_050000__00001.ts"
            processed = Path(directory) / "seg_1201_050000__00002.ts"
            pending.write_bytes(b"x" * 250_000)
            processed.write_bytes(b"x" * 250_000)
            Path(str(processed) + ".processed").write_text("processed", encoding="utf-8")
            with patch.object(autoclip, "_enqueue_live_segment") as enqueue:
                count = engine.recover_pending_live_segments()
        self.assertEqual(count, 1)
        enqueue.assert_called_once()
        queued_engine, queued_path = enqueue.call_args.args
        self.assertIs(queued_engine, engine)
        # Windows may expose the same TEMP directory via its short 8.3 alias.
        self.assertEqual(queued_path.resolve(), pending.resolve())

    def test_window_lease_expiry_does_not_abort_active_capture_or_processing(self):
        class FakeTimer:
            def __init__(self, _delay, callback):
                self.callback = callback
            def start(self):
                self.callback()
            def cancel(self):
                pass

        class ActiveCore:
            lock = autoclip.threading.RLock()
            running = True
            creator_workers = {}
            def push(self, message):
                self.message = message
            def stop(self, *_args, **_kwargs):
                raise AssertionError("Window lease expiry must not stop active work")
            def stop_all_creators(self, *_args, **_kwargs):
                raise AssertionError("Window lease expiry must not stop active creators")

        previous_quit = autoclip.QUIT.is_set()
        autoclip.QUIT.clear()
        autoclip._WINDOW_LEASES.clear()
        autoclip._WINDOW_CLOSE_TIMER = None
        core = ActiveCore()
        try:
            with patch.object(autoclip, "CORE", core), patch.object(autoclip.threading, "Timer", FakeTimer):
                autoclip.schedule_window_close_shutdown(delay=0)
            self.assertFalse(autoclip.QUIT.is_set())
            self.assertIn("continuing safely", core.message)
        finally:
            autoclip._WINDOW_CLOSE_TIMER = None
            autoclip._WINDOW_LEASES.clear()
            if previous_quit:
                autoclip.QUIT.set()
            else:
                autoclip.QUIT.clear()

    def test_custom_hype_weights_are_clamped_and_comment_rules_match_ui(self):
        parsed = autoclip.parse_custom(
            "# comment | 9\nword | 0\nphrase | 20\nbad | nan\ninside # phrase | 3"
        )
        self.assertNotIn("comment", parsed)
        self.assertEqual(parsed["word"], 0.1)
        self.assertEqual(parsed["phrase"], 10.0)
        self.assertEqual(parsed["bad"], 2.0)
        self.assertEqual(parsed["inside phrase"], 3.0)

    def test_hype_phrase_trie_applies_custom_phrase_weight(self):
        trie, _max_length = autoclip._hype_phrase_trie((("no way", 4.0),))
        self.assertEqual(trie["no"]["way"][None], 4.0)

    def test_profanity_phrase_matching_scales_with_tokens_and_matches_words(self):
        terms = autoclip._profanity_terms("")
        tokens = ["ordinary"] * 30000
        tokens[15000:15002] = ["holy", "shit"]
        matched = autoclip._profanity_matches(tokens, terms)
        self.assertEqual(matched, {15000, 15001})

    def test_find_peaks_returns_exact_media_duration_not_floor_of_audio_seconds(self):
        engine = autoclip.Engine(
            autoclip.clean_cfg({"mode": "file", "min_score": 90}),
            lambda *_args: None,
        )
        with patch.object(engine, "rms_per_second", return_value=autoclip.np.ones(120)), \
             patch.object(autoclip, "media_duration_seconds", return_value=120.875), \
             patch.object(autoclip, "load_custom", return_value={}), \
             patch.object(autoclip, "load_ai_settings", return_value={"provider": "hooks"}):
            picks, duration = engine.find_peaks("duration.mp4", [])
        self.assertEqual(picks, [])
        self.assertEqual(duration, 120.875)

if __name__ == "__main__":
    unittest.main()
