from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ai_highlights
import autoclip


class AuditRegressionTests(unittest.TestCase):
    def test_ai_editorial_score_cannot_be_overturned_by_local_audio(self):
        adjusted = autoclip._apply_local_rank_adjustment(
            [84.0, 85.0, 90.0], [100.0, 0.0, 100.0], min_score=80.0,
        )
        self.assertEqual(adjusted.tolist(), [86.0, 83.0, 92.0])

    def test_settings_version_corruption_falls_back_to_legacy_migration(self):
        raw = {"min_score": 3, "_settings_version": "not-a-number"}
        writes = []
        with patch.object(autoclip, "_get_sql_setting", return_value=raw), \
             patch.object(autoclip, "_legacy_json", return_value=None), \
             patch.object(autoclip, "_set_sql_setting", side_effect=lambda *args: writes.append(args)):
            loaded = autoclip.load_settings()
        self.assertEqual(loaded["min_score"], 100.0)
        self.assertTrue(writes)

    def test_save_settings_surfaces_database_write_failure(self):
        with patch.object(autoclip, "_set_sql_setting", side_effect=OSError("disk unavailable")):
            with self.assertRaisesRegex(RuntimeError, "Could not save settings"):
                autoclip.save_settings({"target": "https://twitch.tv/example"})

    def test_publishing_credential_save_requires_encrypted_roundtrip(self):
        class MismatchedCredentialStore:
            def set(self, *_args):
                pass

            def get(self, *_args):
                return "different-secret"

        cfg = {"zernio": {"connections": [{"id": "slot-1", "api_key": "preserve-this-key"}]}}
        with patch.object(autoclip, "_credential_store_for", return_value=MismatchedCredentialStore()), \
             patch.object(autoclip, "_set_sql_setting") as save_sql:
            with self.assertRaisesRegex(RuntimeError, "publishing settings were not changed"):
                autoclip.save_publishing_settings(cfg)
        save_sql.assert_not_called()
        self.assertEqual(cfg["zernio"]["connections"][0]["api_key"], "preserve-this-key")

    def test_version_keys_normalize_trailing_zero_components(self):
        self.assertEqual(autoclip._version_key("4.1"), autoclip._version_key("v4.1.0"))
        self.assertGreater(autoclip._version_key("4.1.1"), autoclip._version_key("4.1.0"))

    def test_gemini_cache_handles_ninth_distinct_credential(self):
        with patch.dict(ai_highlights._GEMINI_CACHE_IDS, {}, clear=True), \
             patch.dict(ai_highlights._GEMINI_MODEL_CACHE, {}, clear=True), \
             patch.dict(ai_highlights._GEMINI_ACTIVE_CACHE, {}, clear=True):
            aliases = [ai_highlights._gemini_cache_id(f"secret-{index}") for index in range(9)]
            self.assertEqual(len(aliases), 9)
            self.assertEqual(len(ai_highlights._GEMINI_CACHE_IDS), 8)
            self.assertEqual(len(set(aliases)), 9)

    def test_highlight_prompt_states_its_task_and_output_scope(self):
        prompt = ai_highlights._prompt([(0, 1, "oh my god"), (2, 3, "where are you")], 60)
        self.assertIn("TASK: evaluate this timestamped speech transcript", prompt)
        self.assertIn("highlight discovery and editorial scoring", prompt)
        self.assertIn("not writing titles or descriptions", prompt)
        self.assertIn("candidate timestamps, calibrated scores, and evidence-based reasons only", prompt)

    def test_highlight_prompt_requires_transcript_evidence_for_reaction_causes(self):
        prompt = ai_highlights._prompt([(0, 1, "oh my god"), (2, 3, "where are you")], 60)
        self.assertIn("Never infer the cause of a reaction", prompt)
        self.assertIn("do not call a reaction a jump scare", prompt)
        self.assertIn("Every reason must be directly supported", prompt)
        self.assertIn("if context is missing, say so and lower the score", prompt)

    def test_select_moments_does_not_mutate_callers_config(self):
        config = {"ai_window_minutes": 3, "custom_api_base": "https://example.com"}
        original = dict(config)
        with patch.object(ai_highlights, "_call_backend", return_value={"moments": [{"time": 1, "score": 90}]}):
            ai_highlights.select_moments("ollama", [(1, 2, "wow")], 60, config)
        self.assertEqual(config, original)

    def test_zernio_secret_without_connection_id_is_not_removed(self):
        cfg = {"connections": [{"api_key": "keep-this-secret"}]}

        class Store:
            def set(self, *_args):
                raise AssertionError("A connection without an ID must not be stored.")

            def get(self, *_args):
                return ""

        changed = autoclip._migrate_zernio_secrets(cfg, Store())
        self.assertFalse(changed)
        self.assertEqual(cfg["connections"][0]["api_key"], "keep-this-secret")

    def test_zernio_secret_is_not_removed_when_encrypted_store_write_fails(self):
        cfg = {"api_key": "keep-this-secret"}

        class Store:
            def set(self, *_args):
                raise OSError("DPAPI unavailable")

            def get(self, *_args):
                return ""

        with self.assertRaises(OSError):
            autoclip._migrate_zernio_secrets(cfg, Store())
        self.assertEqual(cfg["api_key"], "keep-this-secret")


    def test_ai_secret_migration_does_not_scrub_plaintext_when_roundtrip_verification_fails(self):
        class MismatchedCredentialStore:
            def set(self, _provider, _name, _value):
                pass

            def get(self, _provider, _name):
                return "different-secret"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ai_settings.json"
            path.write_text(json.dumps({
                "provider": "gemini",
                "gemini_api_key": "keep-this-key",
            }), encoding="utf-8")
            with patch.object(autoclip, "AI_SETTINGS_FILE", path),  \
                 patch.object(autoclip, "_credential_store_for", return_value=MismatchedCredentialStore()):
                with self.assertRaisesRegex(RuntimeError, "plaintext settings file was retained"):
                    autoclip.load_ai_settings()
            stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored["gemini_api_key"], "keep-this-key")

    def test_zernio_delivery_keeps_first_connection_for_duplicate_remote_post(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out"
            output.mkdir()
            clip = output / "connection_refresh.mp4"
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
                autoclip.record_zernio_posted(
                    clip.name,
                    records=[{
                        "connection_id": "old-slot",
                        "account_id": "yt-1",
                        "platform": "youtube",
                        "post_id": "remote-post-1",
                        "published_at": 1000,
                        "status": "published",
                    }],
                )
                autoclip.record_zernio_posted(
                    clip.name,
                    records=[{
                        "connection_id": "new-slot",
                        "account_id": "yt-1",
                        "platform": "youtube",
                        "post_id": "remote-post-1",
                        "published_at": 1001,
                        "status": "published",
                    }],
                )
                with autoclip._database_connection() as db:
                    rows = db.execute(
                        "SELECT connection_id FROM clip_deliveries WHERE post_id=?",
                        ("remote-post-1",),
                    ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["connection_id"], "old-slot")


class AuditSourceRegressionTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1]

    def test_live_studio_and_publisher_pages_do_not_remount_on_each_keystroke_or_poll(self):
        app = (self.ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertNotRegex(app, r"<LivePage\s+key=")
        self.assertNotRegex(app, r"<PublishingPage\s+key=.*JSON\.stringify\(workspace\.publishing\)")
        self.assertIn("setFacecamBox({", app)
        self.assertIn("setGameBox({", app)

    def test_keep_config_backup_includes_sqlite_database_and_wal(self):
        uninstaller = (self.ROOT / "installer" / "uninstall_windows.ps1").read_text(encoding="utf-8")
        self.assertIn(r'Relative = "Library\streamsnip.db"', uninstaller)
        self.assertIn(r'Relative = "Library\streamsnip.db-wal"', uninstaller)

    def test_gpu_runtime_packages_are_optional_and_installed_only_for_nvidia(self):
        pyproject = (self.ROOT / "pyproject.toml").read_text(encoding="utf-8")
        requirements = (self.ROOT / "requirements.txt").read_text(encoding="utf-8")
        setup = (self.ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        gpu_extra = pyproject.split("[project.optional-dependencies]", 1)[1].split("[project.scripts]", 1)[0]
        for package in ("nvidia-cublas-cu12", "nvidia-cuda-runtime-cu12", "nvidia-cudnn-cu12"):
            self.assertIn(package, gpu_extra)
            self.assertNotIn(package, requirements)
        self.assertIn("if ($nvidiaPresent -and -not (Test-CudaWheelFiles $runtimePython))", setup)

    def test_font_preference_storage_uses_one_version(self):
        app = (self.ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertEqual(app.count('localStorage.setItem("streamsnip.font-version", "9")'), 3)
        self.assertNotIn('localStorage.setItem("streamsnip.font-version", "8")', app)

    def test_all_theme_border_and_accent_hover_contrasts_meet_ui_thresholds(self):
        import re

        css = (self.ROOT / "dashboard" / "src" / "App.css").read_text(encoding="utf-8")
        palettes = {}
        pattern = re.compile(r'(?m)(^:root|^html\[data-theme="([^"]+)"\])\s*\{([^}]*)\}')
        for match in pattern.finditer(css):
            name = match.group(2) or "root"
            values = dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', match.group(3)))
            palettes.setdefault(name, {}).update(values)

        def luminance(value):
            channels = [int(value[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            channels = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

        def ratio(first, second):
            high, low = sorted((luminance(first), luminance(second)), reverse=True)
            return (high + 0.05) / (low + 0.05)

        self.assertEqual(
            set(palettes),
            {
                "root", "studio-dark", "studio-light", "solarized", "odysseus-dark",
                "github", "nord", "odysseus-paper", "ocean", "forest",
                "rose-graphite", "ember", "slate",
            },
        )
        for name, values in palettes.items():
            with self.subTest(theme=name):
                self.assertGreaterEqual(ratio(values["--surface"], values["--line-strong"]), 3.0)
                self.assertGreaterEqual(ratio(values["--accent-hover"], values["--accent-ink"]), 4.5)

    def test_live_studio_geometry_tracks_loaded_creator_settings(self):
        app = (self.ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn("setFacecamBox({", app)
        self.assertIn("setGameBox({", app)
        self.assertIn("settings.game_area_w ?? 52.8", app)
        self.assertIn("settings.game_area_h ?? 100", app)

    def test_api_get_uses_session_token_and_retries_expired_sessions(self):
        api = (self.ROOT / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
        get_body = api.split("export async function apiGet", 1)[1].split("type AppToastTone", 1)[0]
        self.assertIn('"X-Token": sessionToken', get_body)
        self.assertIn("refreshSessionToken(token)", get_body)

    def test_workspace_refresh_serializes_polling_and_advances_log_cursor(self):
        workspace = (self.ROOT / "dashboard" / "src" / "workspace.ts").read_text(encoding="utf-8")
        refresh = workspace.split("const refresh = useCallback(async () =>", 1)[1].split("const loadConfig", 1)[0]
        self.assertIn("if (refreshInFlight.current) return", refresh)
        self.assertIn("refreshInFlight.current = true", refresh)
        self.assertIn("if (result.state.last_id > lastId.current)", refresh)
        self.assertIn("refreshInFlight.current = false", refresh)

    def test_window_lease_bootstrap_failure_releases_active_guard(self):
        api = (self.ROOT / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
        lease = api.split("const startLeaseStream = () =>", 1)[1].split("const onPageShow", 1)[0]
        self.assertIn("if (controller === streamController)", lease)
        self.assertIn("active = false", lease)
        self.assertIn("controller = null", lease)

    def test_workspace_flushes_debounced_settings_on_unmount(self):
        workspace = (self.ROOT / "dashboard" / "src" / "workspace.ts").read_text(encoding="utf-8")
        cleanup = workspace.split("useEffect(() => () => {", 1)[1].split("const updateSettings", 1)[0]
        self.assertIn("settingsTimer.current", cleanup)
        self.assertIn("settingsRef.current", cleanup)
        self.assertIn("persistSettingsSnapshot(pending)", cleanup)
        self.assertIn("settingsTimer.current = null", workspace)
        transcriber = workspace.split("const saveTranscriberSettings", 1)[1].split("const loadCreatorSettings", 1)[0]
        self.assertIn("persistSettingsSnapshot(pending)", transcriber)

    def test_clip_selection_is_query_scoped_and_uses_membership_not_counts(self):
        app = (self.ROOT / "dashboard" / "src" / "App.tsx").read_text(encoding="utf-8")
        page = app.split("function ClipLibraryPage", 1)[1].split("function ", 1)[0]
        self.assertIn("selectionState", page)
        self.assertIn("selectedForQuery", page)
        self.assertIn("filtered.every((clip) => selectedForQuery.includes(clip.name))", page)
        self.assertNotIn("selectedNames.length === filtered.length", page)
        self.assertIn("openBulkPublishing(selectedForQuery)", page)

    def test_disconnect_clears_local_posting_drafts_for_connection(self):
        source = (self.ROOT / "dashboard" / "src" / "features" / "publishing" / "MultiZernioConnections.tsx").read_text(encoding="utf-8")
        block = source.split("const removeConnection = async", 1)[1].split("const visibleDrafts", 1)[0]
        self.assertIn("setPostingDrafts", block)
        self.assertIn('!key.startsWith(item.id + ":")', block)

    def test_custom_ass_font_is_sanitized_for_comma_delimited_style_row(self):
        source = (self.ROOT / "autoclip.py").read_text(encoding="utf-8")
        self.assertIn('font = re.sub(r"[,\\r\\n]", "", str(font or "")).strip() or "Arial"', source)

    def test_legacy_creator_folder_routes_have_shared_folder_compatibility_methods(self):
        source = (self.ROOT / "autoclip.py").read_text(encoding="utf-8")
        core = source.split("class Core:", 1)[1].split("class AppRoutes", 1)[0]
        self.assertIn("def open_creator_folder(", core)
        self.assertIn("def open_creators_folder(", core)

    def test_description_validation_message_matches_word_limit(self):
        source = (self.ROOT / "post_metadata.py").read_text(encoding="utf-8")
        self.assertIn("AI description must be one complete original sentence of 10-25 words.", source)
        fallback = source.split("def _build_recognizable_stream_moment_fallback", 1)[1].split("def _highlight_reason_review_copy", 1)[0]
        self.assertIn("The transcript includes", fallback)
        self.assertIn("title_words", fallback)
        self.assertNotIn("We Almost Made It Ourselves", fallback)
        self.assertNotIn("Knife, Real Quick?", fallback)
        self.assertNotIn("I'll Spare You", fallback)


if __name__ == "__main__":
    unittest.main()
