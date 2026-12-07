## [4.3.43] - 2026-12-08

### Keep installer runtime verification isolated from live streams
- Set STREAMSNIP_SETUP_SMOKE=1 in the installer-only Python process before importing autoclip.py.
- Let the import-time Core instance skip automatic creator-monitor resumption during that setup smoke test. Normal app startup continues to resume saved monitors.
- Prevent installer verification from launching real Streamlink/FFmpeg creator captures or creating unintended source recordings in the user's Library.

### Verification
- Add regression coverage proving setup-mode startup skips monitor resumption, ordinary startup still resumes monitors, and the installer sets the smoke flag before importing the engine.
- Python suite: 623 tests and 44 subtests passed.

## [4.3.42] - 2026-12-07

### Apply replacement AI credentials to ongoing processing
- Verify every newly supplied AI credential by reading it back from the protected local credential store before reporting the save as successful. A stale or non-updating store now produces a clear save error instead of silently retaining the old key.
- Reload the app-wide AI provider settings at the start of each processed source segment. Existing live captures and VOD jobs use a newly saved key/provider/model on their next segment without restarting the capture.
- Preserve the existing secret-handling policy: keys remain in the DPAPI-backed credential store and are never returned to the dashboard.

### Open the actual clip output folder
- Change each Clip Library folder action to open the parent directory of the resolved MP4 directly, using the same folder-opening path as the shared clips folder. This avoids Explorer's file-selection fallback to Documents.

### Verification
- Add regression coverage for key replacement, detecting a credential store that refuses an overwrite, refreshing credentials between segments, and opening a clip's parent directory.
- Python suite: 620 tests and 44 subtests passed.
- Dashboard: 36 frontend tests passed; production TypeScript/Vite build passed; Oxlint reported 0 warnings and 0 errors.

## [4.3.41] - 2026-12-05

### Process Twitch VODs in incremental five-minute downloads
- Replace the whole-VOD download with sequential Streamlink HLS range downloads capped at five minutes each.
- Start transcription and highlight scoring as soon as each five-minute range finishes downloading; the next range is not downloaded until the current range has completed processing.
- Continue at the next fixed five-minute offset even when HLS segment rounding makes a full chunk a few seconds short; detect the end only when Twitch has no more playable segments.
- Remux each downloaded HLS range with stream copy and reset its presentation timestamps to zero. This prevents Twitch's non-zero HLS start timestamp from making a five-minute chunk appear longer than five minutes to FFprobe, transcription, or rendering.
- Delete each temporary Twitch source chunk after its analysis and rendering finish, including chunks with no moments above the score threshold.
- Retain the current source chunk if transcription, scoring, or rendering raises an error. A clip that exhausts all three render attempts also retains its source chunk for recovery.
- Keep local video-file chunk processing unchanged.

### Verification
- Added regression tests for five-minute HLS offsets/durations, sequential chunk processing, completed-chunk deletion, failure retention, and Twitch VOD routing.
- Python suite: 617 tests and 44 subtests passed.
- Live Twitch VOD validation: downloaded the next chunk at the 5:00 offset, normalized it to 300.01 seconds, and confirmed the temporary source was removed after the check.

## [4.3.40] - 2026-12-05

### Process Twitch VODs in incremental five-minute downloads
- Replace the whole-VOD download with sequential Streamlink HLS range downloads capped at five minutes each.
- Start transcription and highlight scoring as soon as each five-minute range finishes downloading; the next range is not downloaded until the current range has completed processing.
- Delete each temporary Twitch source chunk after its analysis and rendering finish, including chunks with no moments above the score threshold.
- Retain the current source chunk if transcription, scoring, or rendering raises an error. A clip that exhausts all three render attempts also retains its source chunk for recovery.
- Keep local video-file chunk processing unchanged.

### Verification
- Regression tests cover near-full HLS chunk rounding, final partial chunks, completed-chunk deletion, and source retention after processing errors.

## [4.3.39] - 2026-12-03

### Avoid stalled Xet model transfers during setup
- Disable Hugging Face Xet transfers only for the installer speech-model bootstrap and use the standard HTTPS download path instead.
- Restore any pre-existing `HF_HUB_DISABLE_XET` process setting after model bootstrapping.
- Retain model integrity checks and fail setup if any required model is missing or incomplete.
- Keep the Python 3.15.2 compatibility and clean NVIDIA CUDA/cuDNN wheel bootstrap fixes from 4.3.38.

### Verification
- Installer tests cover the Xet-free standard HTTPS model-download path.
- Windows/Linux Python matrix, CodeQL, frontend tests, and Windows installer build are run on this release.

## [4.3.38] - 2026-12-03

### Repair CUDA wheel detection on clean NVIDIA installations
- Treat a missing top-level `nvidia` namespace as a missing CUDA wheel instead of allowing `importlib.util.find_spec("nvidia.cublas")` to raise `ModuleNotFoundError`.
- Let setup proceed to install the NVIDIA CUDA 12 and cuDNN 9 runtime wheels on clean GPU PCs, then verify the expected DLLs before CUDA inference smoke tests.
- Add a regression test that executes the actual embedded Python probe with the NVIDIA namespace missing and verifies it reports missing wheels instead of crashing.

### Verification
- Python 3.15.2 dependency resolution and optional ONNX Runtime/VAD path retained from 4.3.37.
- CUDA-wheel bootstrap regression covered by installer tests.

## [4.3.37] - 2026-12-03

### Reuse Python 3.15 without the optional ONNX Runtime wheel
- Reuse an existing 64-bit Python 3.15 installation when the rest of StreamSnip's dependencies resolve successfully instead of rejecting it solely because ONNX Runtime has no Python 3.15 wheel.
- Exclude both Faster-Whisper and its optional ONNX Runtime dependency from the normal Python 3.15 requirements profile, then install the tested Faster-Whisper compatibility package without pulling unsupported wheels.
- Make ONNX Runtime optional in Python 3.15 runtime validation and dependency consistency checks. The engine already detects its absence and disables only the optional Silero VAD filter; transcription, CUDA/CPU inference, capture, and rendering remain available.
- Keep ONNX Runtime required on Python 3.10–3.14. Increment the runtime schema so existing app-local environments are rebuilt against the corrected compatibility rules.

### Verification
- Installer regression tests cover Python 3.15 dependency-profile and post-install checks.
- The Windows installer should reuse a compatible existing Python 3.15 installation rather than downloading the private Python 3.14.10 fallback.

## [4.3.36] - 2026-12-02

### Live Gemini model discovery and safe provider exhaustion
- Replace the hard-coded Gemini selector with a live model catalog fetched from the user's saved or newly entered Gemini API key. Paginate Google's model list and include every model advertising `generateContent`; embedding-only models are excluded.
- Keep the last successful Gemini model first only while the API still lists it. Try every model currently exposed by the key before declaring Gemini unavailable. A quota/rate-limit response skips that model's remaining retries and advances to the next API-listed model; temporary service and response failures retain their retry attempts.
- After the Gemini catalog is exhausted, check configured fallbacks. If Ollama and other configured fallback providers fail, block highlight analysis and tell the user to start Ollama with a text model, switch provider/API key, or retry after the service recovers.
- Never reinterpret provider failure as a genuine zero-score result or silently substitute local hook/audio scoring for an AI provider. Failed analysis preserves the live source segment for recovery/retry; normal no-highlight results are still distinct from provider errors.
- When all Gemini models and configured fallbacks fail, stop that creator's live capture, keep the creator in an explicit AI-error state, and skip any already queued segments without deleting them. Other creator workers remain independent.
- Refresh the API model catalog for each new segment so the app does not get stuck with a stale list when Google changes availability.

### Verification
- Python suite: 595 tests and 38 subtests passed.
- Dashboard tests: 35 passed; lint: 0 warnings/errors; TypeScript production build passed.

## [4.3.35] - 2026-12-02

### Reliable transcript word timing
- Validate every faster-whisper word's start/end timestamps before it enters highlight scoring and caption generation.
- Recover missing or incomplete word-level marks by distributing transcript tokens across the speech segment's valid start/end bounds.
- Fail visibly rather than silently scoring incomplete transcript text when neither word-level nor segment-level timing is available.
- Log verified timestamped-word counts and any recovered segment-timed words for diagnosis.

### Verification
- Added regression tests for missing word marks, partially invalid word marks, and unrecoverable transcript timing.

## [4.3.34] - 2026-12-02

### Recover saved live creator monitors
- Persist the creator monitors the user explicitly starts and automatically resume those monitors when StreamSnip AI starts again, including after an unexpected shutdown.
- Explicitly stopping a creator clears its resume preference; closing or restarting the app preserves it. Removed creator profiles are cleaned through the existing SQLite foreign-key cascade.
- Resume no more than the existing 10-monitor concurrency limit and ignore transient, non-persisted creator profiles.
- Add regression coverage for restart recovery, explicit-stop opt-out, and transient in-memory creator profiles.

### Verification
- Python backend regression suite and dashboard unit tests pass; dashboard lint and production build pass.

## [4.3.33] - 2026-12-02

### Automatic source cleanup and render retry
- Delete temporary Streamlink live segments after the chunk is fully processed when source cleanup is enabled: successful clip output, no moment reaching the score bar, or all selected clips skipped after retry exhaustion.
- Retry each failed clip render up to 3 total attempts; after the third failure, log and skip that moment, then continue to the next selected moment.
- Preserve source files when processing is interrupted, cleanup is disabled, or the input is a VOD/user-owned recording. Keep non-Streamlink files outside automatic cleanup.
- Add regression tests for below-score deletion, exactly three render attempts, and moving to the next selected moment after retries.

### Verification
- Full Python regression suite passes, including new retry/cleanup tests.

## [4.3.32] - 2026-12-02

### Dashboard timer and live-source retention
- Make Dashboard elapsed-time displays tick every second between the four-second backend state polls, including active creator-worker sessions and the global session timer.
- Verify the temporary Streamlink source cleanup rule: delete a `seg_*.ts` file only after at least one non-empty MP4 clip is confirmed; retain it when no AI-selected moment qualifies or all renders fail.
- Add regression coverage for deletion enabled on both successful rendering and no-worthy-clips paths, plus failed-render retention.
- Update README, User Guide, and the GitHub Pages site with the precise source-retention behavior.

### Verification
- Dashboard unit tests and production TypeScript build pass.
- Backend regression tests confirm completed live segments are deleted only after a rendered clip, while no-worthy and failed-render sources remain.

## [4.3.31] - 2026-12-02

### Global AI Setup
- Add a dedicated AI Setup section to the main navigation.
- Move the AI provider/model/credentials and transcription engine/model/language controls out of creator/session setup into AI Setup.
- Keep AI and transcription preferences application-wide for every saved creator, simultaneous live capture, and local VOD.
- Keep creator-owned settings limited to framing and caption appearance; switching creators no longer changes the AI Setup destination or presents AI/transcription as per-creator controls.
- Route missing Gemini-key guidance directly to AI Setup and update Help, README, and the User Guide.

### Verification
- Add UI architecture regression coverage for the dedicated global AI Setup page.
- Retain backend regression coverage proving creator profile saves cannot override app-wide transcription settings.

## [4.3.30] - 2026-12-02

### Gemini copy retries and provider clarity
- Document the exact three full-copy attempts, two title-only attempts, and hook-word title plus #clip #reels #shorts description fallback.
- Clarify that the last successful Gemini model stays first for later jobs and rotates only after failure; correct the stale model-order comment.
- Align the AI provider screen's initial Gemini model with the app's actual low-cost default, Gemini 3.1 Flash-Lite.
- Clarify that Gemini remains the selected copy provider during metadata fallback; viral-moment analysis has its separate provider fallback path.

## [4.3.29] - 2026-12-02

### Reliable first-install Python runtime creation
- Let the pinned virtualenv bootstrap seed pip 26.3 directly into app-local runtimes instead of relying on a manual package copy for embedded Python.
- Keep the verified pip-copy fallback for standard venv environments that intentionally omit pip.
- Retain GPU-first adapter detection, NVIDIA CUDA acceleration when available, and CPU fallback on CPU-only or unsupported-GPU Windows systems.

## [4.3.28] - 2026-12-02

### Reliable app-local Python and ONNX Runtime bootstrap
- Replace the Windows Python MSI fallback with the official, SHA-256-verified Python 3.14.10 embeddable distribution. It installs privately inside StreamSnip AI and does not modify Windows Python registrations, PATH, or other Python installations.
- Bootstrap pip 26.3 and virtualenv 21.15.14 from pinned, SHA-256-verified bootstrap files; validate the complete app dependency set before switching the Python base.
- Create the isolated app runtime with the standard venv module when available, or the private virtualenv bootstrap for the embeddable interpreter. Seed pip from the exact selected base interpreter.
- Keep ONNX Runtime required. When Python 3.15 has no compatible wheel, select another compatible interpreter or create the app-local Python 3.14.10 runtime, so optional VAD is not silently omitted.
- Preserve the existing runtime backup/rollback and user Library data during interpreter migration.

### Verification
- Verified the official Python 3.14.10 embeddable package SHA-256 against Python.org.
- Confirmed the embeddable runtime resolves the complete requirements set, including ONNX Runtime 1.32.0, Faster-Whisper 1.2.1, CTranslate2, and CUDA 12 wheels.
- Verified virtualenv creation without ensurepip and successful pip seeding into the isolated runtime.

## [4.3.27] - 2026-12-02

### ONNX Runtime and Python compatibility
- Keep CPU ONNX Runtime as a required runtime dependency on every supported Python version; do not silently omit it on Python 3.15.
- Before reusing an existing Python 3.15 runtime, verify that its package resolver can satisfy the complete dependency set.
- If Python 3.15 has no compatible ONNX Runtime wheel, select another compatible installed interpreter; if none exists, install the app-local stable Python 3.14.10 runtime.
- Rebuild an incompatible existing runtime using the installer's backup-and-rollback path, preserving the user's Library, clips, recordings, models, credentials, and creator profiles.

### Verification
- Added installer regression coverage for Python 3.15 dependency validation and interpreter fallback.
- Confirmed the current ONNX Runtime Windows wheels support CPython 3.14 but not CPython 3.15. See the release notes and setup log for the selected interpreter.

## [4.3.26] - 2026-12-02

### Gemini metadata fallback
- Retry full Gemini title-and-description generation up to three times, then request a grounded title-only result up to two times.
- If Gemini cannot provide usable copy, use selected-highlight words as the title and #clip #reels #shorts as the description. A metadata-generation failure alone no longer sends an otherwise selected clip to Manual Review.
- Tell Gemini not to call the streamer “the player”; use a person’s name only when the transcript explicitly identifies it, otherwise use the configured streamer handle.
- Keep non-Gemini provider failures and clips with missing/insufficient transcript context in Manual Review.

### Activity and diagnostics
- Add Copy log, Download log, and confirmation-protected Clear logs controls to Activity.
- Copy and Download export the actual redacted Activity entries. Clear logs resets the in-memory Activity history and timestamp-only diagnostic file without touching clips, source recordings, saved creators, or credentials.
- Protect log clearing with the local app session token and prevent stale polling responses from restoring cleared entries.

### Speech runtime
- Include the CPU onnxruntime package for supported Python versions so Faster-Whisper can enable its optional VAD filter. This is independent of CUDA/RTX support; Python 3.15 continues to omit the optional ONNX package where no supported wheel is available.

### Verification
- Python suite: **577 passed, 38 subtests passed**.
- Dashboard: **34 tests passed**, lint **0 warnings / 0 errors**, TypeScript production build passed.

## [4.3.25] - 2026-12-02

### Zernio internet-time scheduling
- Base scheduled posts on the current internet time read from Cloudflare and Google HTTPS Date headers, then add the Publisher queue interval.
- Compare independent time sources and accept one verified source when the other is temporarily unavailable; stop scheduling if neither can be reached or the sources differ by more than five seconds.
- Continue sending local wall time with the device's IANA timezone, reuse one instant across selected accounts, and preserve it across safe retries.

## [4.3.24] - 2026-12-02

### Dashboard and saved creator profiles
- Keep active Live Studio creators above idle saved profiles in Dashboard creator activity, including the currently recording channel when more than five profiles are configured.
- Reset the page scroll position on workspace navigation so page headings and summary metrics remain visible.
- Keep Dashboard capture state, progress, and elapsed time consistent while the state and creator APIs are polled concurrently.
- Restore each saved Twitch/YouTube channel's own framing and caption profile when that same channel is selected again, including equivalent URL forms. Starting a saved creator no longer writes a stale shared-settings snapshot over that profile.

### Zernio scheduling
- Calculate each scheduled post from the device's current system clock plus the configured queue interval, then send the local wall-clock time and the device's IANA regional timezone.
- Use one scheduled instant for all selected accounts for the same clip; retain the original instant and timezone when safely retrying an unknown API outcome.
- Include the local region in Publisher scheduling guidance and install the timezone mapping/database dependencies.

## [4.3.23] - 2026-12-02

### Dashboard and live capture
- Fix the Dashboard showing "No active capture" and a zeroed session while an independent Live Studio creator worker was recording.
- Expose each active creator worker's start timestamp through the creators API, preserve it while stopping, and clear it when the worker completes.
- Aggregate active creator names, elapsed time, in-session clips, and chunks into the Dashboard capture card and current-session summary.
- Preserve the original single-source/VOD session status and parallel multi-creator start behavior.

### Verification
- Dashboard regression tests cover one live creator, multiple simultaneous creators, the original global session, and true idle.
- Full Python suite, frontend tests, lint, TypeScript compilation, and production build are run before release.

## [4.3.22] - 2026-12-01

### User interface
- Move the shared AI provider and transcription configuration into dedicated tabs in Live Studio. Settings is now focused on appearance, shared media folders, and general application housekeeping.
- Add twelve curated workspace themes with canonical IDs and migration support for legacy Odysseus theme preferences. Preserve the selected theme, accent, font, and text size locally.
- Resolve Live Studio creator focus against the current saved creator list so stale remembered IDs cannot hide a valid selected or active creator.
- Show aggregate live-capture status and total live clips when no individual creator is focused, without misreporting another creator's capture as the focused source.
- Prevent creator names, status pills, and Configure actions from overlapping. Creator cards use responsive grid tracks, ellipsis for long metadata, and a stacked action row at narrow widths.

### Documentation
- Align README, in-app Help references, the complete user guide, and GitHub Pages with the five Live Studio setup tabs and the twelve available themes.
- Correct stale Settings navigation instructions and document the current shared-versus-creator-specific configuration model.

### Verification
- Python suite: **566 passed, 38 subtests passed**.
- Dashboard: **21 tests passed**, lint **0 warnings / 0 errors**, TypeScript production build passed.
- Theme contrast audit: **all 12 palettes passed** the configured text and accent contrast floors.

## [4.3.21] - 2026-12-01

### Security
- Require the StreamSnip session token for clip media and thumbnail reads in both the FastAPI middleware and legacy route adapter. The native WebView exchanges its bridge-issued token for a host-only, HttpOnly, SameSite=Strict media cookie. Cookie-authenticated media requests must carry a same-origin Fetch Metadata signal; video, image, range, and download elements continue to work without tokens in media URLs.
- Validate every resolved IP for hosted AI and Zernio URLs; reject DNS answers containing private, loopback, link-local, or otherwise non-global addresses. Connect to the validated IP while retaining the original hostname for TLS verification, and revalidate redirects to prevent DNS rebinding between validation and connection.
- Keep HTTP available only for explicitly local Ollama/LAN/Docker endpoints; reject link-local metadata addresses, bypass environment proxies, and disallow cross-origin redirects so DNS changes or redirects cannot send credentials or video payloads to another destination.
- Mark clip and thumbnail responses `private, no-store` to prevent local media from entering shared caches.

### Verification
- Full Python suite: **566 passed, 29 subtests passed**.
- Dashboard: **9 tests passed**, lint **0 warnings / 0 errors**, TypeScript production build passed.

## [4.3.20] - 2026-12-01

- Complete upgrade cleanup for previous installations by deleting the old AutoFaceCam DirectML bootstrap script and the YuNet model license notice.
- Preserve all unrelated third-party font notices and the shared user Library.

## [4.3.19] - 2026-12-01

- Remove automatic facecam detection and its YuNet model/license, OpenCV dependency, and isolated DirectML helper runtime. Keep manual facecam/gameplay preview, draggable/resizable creator regions, saved framing, and FFmpeg layouts.
- Installer upgrades remove the retired detector files, model, and private DirectML runtime without touching the shared Library or Whisper model cache.

## [4.3.18] - 2026-12-01

- Process long local VODs in temporary FFmpeg stream-copy checkpoints. Each chunk is transcribed, analyzed, and rendered before continuing; completed clips survive a later chunk failure, source offsets remain tied to the original VOD, and the original file is preserved.
- Honor the Faster-Whisper language setting and automatic detection. Retry transcription once, recover to CPU INT8 when CUDA fails at load or runtime, and use software decode/x264 when hardware rendering fails.
- Extend Facecam + game rendering to 16:9, 1:1, and 4:5 with a saved facecam overlay; keep the portrait stack for 9:16.
- Commit the manual-review marker before a clip becomes visible, remove failed output artifacts, and keep fallback-generated metadata in Manual Review.
- Stop Gemini model rotation immediately on quota errors; keep transcript grounding generic and evidence-based instead of applying creator/game-specific banned-word rules.
- Stream verified installer downloads to disk, improve offline update diagnostics, use an in-app update confirmation, and restrict release links to the official repository.
- Reduce clip-index scans with a bounded cache, cache review-marker state, support the Review tab in clip-name operations, make custom-word saves atomic, and return retryable pending-thumbnail responses.
- Add regressions for language handling, VOD checkpoint offsets, CUDA/NVENC fallback, review gating, clip-index caching, and retryable API/UI states.
- Native Quit avoids the WebView2 bridge teardown deadlock; the shell exits after backend shutdown completes, and single-instance launch protection remains active.
- Pause the VOD stream-copy segmenter while each checkpoint is transcribed/rendered and check temporary-disk reserve during chunking, preventing an AI backlog from silently filling the temp drive.
- Keep long-VOD RMS audio analysis disk-backed instead of buffering hours of decoded audio in RAM, and explicitly close the NumPy memory map before deleting its temporary file on Windows.

## [4.3.17] - 2026-12-01

### Fixed
- Delete all respects the current Ready or Manual Review tab. The API scopes the deletion set by tab, and review-marked media cannot be swept up by deleting Ready clips.
- Live Studio clip boundaries now use the configured seconds before and after the highlight. Defaults match the UI (20 seconds before, 15 seconds after), are validated/persisted rather than overwritten, and may extend past the legacy 30-second default up to the 60-second safety cap to preserve the requested context.
- Creator removal is blocked while its background monitor or matching Live Studio capture is active. The UI disables removal for active captures, and the backend remains authoritative if the state changes.
- Corrected the profanity normalizer regex so exclamation-mark substitutions inside words are normalized (for example, sh!t → shit) and censored.

### Tests
- Added regression coverage for Ready/Review delete-all scoping, configured pre/post-roll capture, active Live Studio creator removal, and exclamation-obfuscated profanity.
- Full Python suite: **518 passed, 1 skipped, 21 subtests passed**; dashboard lint and production build passed.

## [4.3.16] - 2026-12-01

### Fixed
- Keep low-confidence clips exclusively in the Manual review tab. The Clips tab now lists only post-ready clips, so its visible rows agree with the ready-clip count and review items are not mixed into the publishable queue.

### Tests
- Added a regression proving that an unreviewed clip appears in Manual review and is excluded from Clips, while a ready clip remains in Clips.
- Full Python suite: **514 passed, 1 skipped, 21 subtests passed**; dashboard tests: **9 passed**; lint and production build passed.

## [4.3.15] - 2026-12-01

### Fixed
- Replaced the transcript fallback's three canned moment titles/descriptions with transcript-derived title phrases and a short quoted context window. Fallback copy stays marked for manual review and no longer claims a visual event from ASR alone.
- The pinned DirectML facecam helper now verifies pip is importable after bootstrap and performs a real YuNet model inference probe before reporting GPU readiness.
- Facecam detection on a physical GPU uses DirectML with CPU execution-provider fallback disabled; initialization failures surface a clear error instead of silently switching to CPU.
- Added facecam GPU runtime modules to the installer and packaged Python modules; preserved the manual facecam/gameplay framing editor and per-creator saved geometry.

### Verification
- Python regression and metadata tests: **92 passed**.
- Full Python suite (`pytest tests -q`): **513 passed, 1 skipped, 21 subtests passed**.
- Facecam detector tests: **13 passed, 1 skipped**; a real DirectML YuNet probe passed on the NVIDIA RTX 3060 Ti.
- Dashboard tests: **9 passed**; TypeScript production build passed; lint: **0 warnings / 0 errors**.

## [4.3.14] - 2026-12-01

### Fixed
- Window lease bootstrap now releases its active guard after session-token failure so a later page show can retry.
- Clip bulk selection is scoped to the current search; changing the search clears selection and select-all uses actual clip membership, preventing same-count/different-clips mistakes.
- Debounced settings are flushed on navigation and before transcriber-specific saves; timer handles clear after firing to avoid duplicate saves.
- Disconnecting a Zernio connection clears its local account posting-toggle drafts.
- Restored the legacy creator-folder API routes using the shared Library folders.
- Sanitized custom ASS font names so commas and newlines cannot corrupt subtitle style fields.
- Corrected the description validator message to match its 10–70 word limit and replaced fixed fallback descriptions with transcript-grounded patterns.

### Tests
- Full Python suite: **508 passed**, including 21 subtests.
- Dashboard suite: **9 passed**; lint: **0 warnings / 0 errors**; TypeScript and production build passed.

## [4.3.13] - 2026-12-01

### Fixed
- Fixed native dashboard startup/UI stalls by exposing a minimal pywebview bridge instead of the full shell/controller object graph.
- Quit and the Windows close button now request graceful backend shutdown asynchronously; the shell exits on backend process termination and removes its shutdown marker.
- Shortened the bounded shutdown path and made the authenticated Quit request idempotent; a hung native window triggers backend cleanup and process-tree termination instead of leaving the server/engine running.
- Fixed clip A/V timing: preserve source video timestamps, remove per-stream timestamp resets and forced 30 fps re-timestamping, and apply a measured audio sample delay to early source audio.

### Tests
- Full Python suite: **500 passed**, including 21 subtests.
- Native-host suite: 13 passed; dashboard suite: 9 passed; lint and production build passed.
- Added a synthetic FFmpeg regression with a known early-audio offset; local event timing was within 2 ms after correction.

## [4.3.12] - 2026-12-01

### Fixed
- Removed a WebView2 shutdown deadlock caused by destroying the native window from its active JavaScript bridge callback.
- The native shell now acknowledges Quit without destroying the window in the bridge call, waits for the backend's bounded cleanup, and exits directly when the backend process ends.
- The backend-exit watcher no longer invokes a potentially blocking `window.destroy()` call; this prevents the shell from remaining unresponsive after the engine has stopped.
- Preserved the existing single-instance mutex and the configured `%LOCALAPPDATA%\StreamSnip AI\Library` data root.

### Tests
- Added regression assertions that the bridge close callback does not destroy the WebView2 window and that backend exit terminates the native shell without waiting on the GUI thread.
- Full Python regression suite: 486 passed, including 21 subtests.
- Native-host focused tests: 8 passed.

## [4.3.11] - 2026-12-01

### Fixed
- Live Studio multi-source capture now starts newly saved creators even when custom framing and captions have not been configured. Each creator uses validated built-in visual defaults until its custom appearance is saved.
- Live Studio's focused single-creator capture and preview no longer block on the custom-setup flags. Saved per-creator framing and caption choices still override the defaults.
- Kept batch startup atomic: every selected creator is validated before any capture worker starts, and Stop selected still affects only checked sources.

### Tests
- Added regression coverage for batch capture with uncustomized creator profiles and for rejecting removed creator IDs before any worker starts.
- Added a dashboard regression check to ensure the Live Studio UI documents and permits default visual settings.

- Verification: 486 Python tests passed, including 21 subtests; 8 frontend tests passed; production build and lint succeeded.

## [4.3.10] - 2026-11-30

### Fixed
- Enforce one native desktop instance; a repeated launch focuses the existing window instead of starting another app/backend.
- Keep the backend in native-host mode so it cannot open a separate browser window.
- Use a fresh, dedicated WebView2 profile and pywebview startup callback so the dashboard initializes instead of leaving a blank/unresponsive host.
- Close the native shell through `WM_CLOSE` after backend cleanup instead of force-killing its parent process tree.
- Add desktop-shell lifecycle diagnostics at `%LOCALAPPDATA%\StreamSnip AI\desktop-shell.log`.

### Tests
- Verify duplicate launches do not spawn another backend.
- Verify backend shutdown requests a graceful native-window close.
- Full Python suite: 482 passed, including 21 subtests.

## [4.3.9] - 2026-11-30

### Fixed
- Make legacy shared-media migration process video files before sidecars, ensuring SQLite clip metadata paths are updated regardless of Windows/Linux filesystem traversal order.

### Tests
- Verify legacy creator clips, metadata sidecars, and source recordings migrate into shared Library/out and Library/src without losing their database paths.
- Full Python suite: 480 passed, including 21 subtests.

## [4.3.8] - 2026-11-30

### Fixed
- Keep the Live Studio creator selected by the user focused ahead of the first already-active creator, so another creator can be configured and added while existing captures continue.
- Make legacy shared-media migration process video files before sidecars, so SQLite clip metadata paths are updated consistently across Windows and Linux filesystem traversal orders.

### Tests
- Add a regression check for creator focus priority when one or more captures are already active.

## [4.3.7] - 2026-11-30

### Added
- Live Studio can now select and start up to 10 saved Twitch/YouTube creator captures in one batch.
- Added Start selected and Stop selected controls. Each source runs in its own capture worker; stopping a selected source leaves the other captures running.
- Added per-source capture status in Live Studio while preserving each creator's saved framing and caption profile.

### Fixed
- Route single-source Live Studio captures through the same independent creator capture worker used by the Creators page, instead of the legacy single global live engine.
- Validate all selected creator profiles and capacity before starting any worker, avoiding partially-started batches.
- Make batch stopping resilient when one selected capture finishes or stops concurrently.

### Tests
- Add regression coverage for multiple independent workers, duplicate selections, setup validation, capacity checks, selected-only stopping, and Live Studio controls.
- Full Python suite: 479 passed, including 21 subtests.
- Frontend unit tests: 8 passed; lint: 0 warnings/errors; production dashboard build successful.

## [4.3.6] - 2026-11-30

### Improved
- Calibrate AI highlight scoring around hook, cold-viewer clarity, entertainment, payoff, and social potential; do not reward shouting, profanity, or generic hype by themselves.
- Keep the default minimum score at 80 and make transcript-only scoring limitations explicit.
- Pass the selected score and editorial reason into the configured AI title/description generator.

### Fixed
- Report when a valid transcript produced no clip because no moment met the configured score/selection requirements, instead of incorrectly labelling the segment short or silent.

### Verified
- Run the Loserfruit live-stream capture and Gemini scoring pipeline against real five-minute segments.
- Verify Gemini title/description generation using a real stream transcript; retry after a transient timeout and validate the resulting copy.
- Run the focused regression suite: 309 passed, 1 deselected, and 17 subtests passed.

## [4.3.4] - 2026-11-30

### Fixed
- Apply full Gemini text-model discovery and failover to clip title/description generation as well as highlight scoring.
- Keep the last Gemini model that successfully generated valid social copy at the front of the queue for later clips, and move off it only when it becomes unavailable.
- Skip Gemini models immediately on model-not-found or unsupported-model responses; retry transient service failures before moving to the next model.
- Keep the Gemini copy model list and active model in process-local caches without storing API keys in cache keys or logs.

### Tests
- Verify social-copy generation discovers models beyond the hardcoded fallback list.
- Verify a successful Gemini fallback remains preferred on the next clip and failover resumes when that model disappears.
- Verify the legacy media-migration test always uses one isolated SQLite database path across platforms.
## [4.3.3] - 2026-11-30

### Fixed
- Keep the last Gemini model that successfully generated a valid response at the front of the model queue for subsequent clips. Continue using it until it becomes unavailable, then fail over and pin the next model that succeeds.
- Discover all text-generation-capable Gemini models exposed by the configured API key and try alternate models when the selected or previously working model is unavailable.
- Skip models immediately on model-not-found or unsupported-model responses instead of wasting the full retry budget; retain bounded retries for transient service failures.

### Tests
- Verify a previously successful alternate is preferred on the next generation request.
- Verify an unavailable Gemini model is skipped immediately and the next available text model succeeds.
- Run the complete Python regression suite.
## [4.3.2] - 2026-11-30

### Fixed
- Strengthen Gemini title retries with concise transcript-grounded anchor phrases when the generated headline fails the two-detail validator. The title/description grounding validators remain enabled.

### Tests
- Reproduce a one-detail Gemini title rejection and verify the correction prompt includes grounded phrases such as the selected two-seater and quick-kiss details.
- Isolate the legacy media-migration regression test's SQLite database so it behaves consistently across the Python CI matrix.

## [4.3.1] - 2026-11-30

### Fixed
- Allow a short clip transcript to use the selected AI highlight reason as additional grounded context for Gemini title/description generation.
- Keep the normal title, description, and grounding validators active; short transcripts without a sufficiently detailed, transcript-linked highlight reason still require review.

### Tests
- Verify a short reaction can receive validated Gemini social copy when the selected highlight reason supplies concrete context.
- Verify short transcript-only fragments remain blocked from unsupported social-copy generation.

## [4.3.0] - 2026-11-30

### Fixed
- When Gemini and local social-copy providers fail, use the selected AI highlight reason—validated against transcript anchors—to generate a specific title and description instead of a generic review headline.
- Keep fallback-generated metadata explicitly marked for manual review; it remains blocked from Zernio until approved.
- Remove creator-specific hardcoded fallback headlines so the fallback logic works across different creators and topics.

### Tests
- Verify reason-grounded fallback title and description generation when Gemini and Ollama both fail.
- Verify Zernio rejection leaves the clip in Clip Library and only a confirmed scheduled response moves it to Scheduled; the MP4 remains in Library/out.
- Run the real configured Gemini model against an actual creator clip transcript and verify the generated title and description are post-ready.

## [4.2.9] - 2026-11-30

### Fixed
- Standardize all rendered clips in Library/out and all source recordings in Library/src. Migrate legacy creator-nested clips, recordings, review markers, and the old default Library/rec folder safely; update clip database paths and remove empty legacy media folders.
- Remove per-creator media path settings, creator-specific VOD folder watchers, and their UI/API routes. Creator profiles remain channel settings and clip attribution only.
- Use Gemini's explicit 0-100 viral score directly; remove local transcript-based score reweighting so the selected AI model owns the virality score.
- Retry Gemini social-copy generation on the selected model, then fall back to other Gemini text models; use local Ollama if Gemini models are unavailable.
- If all AI copy providers fail, create transcript-grounded title and description, render the clip with a review marker, and keep it in the Clip Library instead of failing the clip job. Review-marked clips cannot be auto-posted or manually sent to Zernio until approved.
- Strengthen social-copy grounding so a playful remark is not turned into an unsupported claim that an event happened.
- Only move a clip from Clip Library to Scheduled after Zernio confirms that destination was accepted. Failed uploads remain in Clip Library; the MP4 stays in Library/out for Zernio.

### Tests
- Verify migration of creator clips and source recordings into the two shared folders without moving creator profile/config files.
- Verify direct AI viral scores, Gemini model fallback, transcript-copy fallback, and manual-review gating.
- Simulate Zernio rejection and confirmed scheduling; verify only the confirmed scheduled response moves the clip into the Scheduled view.
- Keep real creator-stream Gemini/Whisper/FFmpeg integration QA and shared-folder path resolution checks.

## [4.2.8] - 2026-11-30

### Fixed
- Reorder the clip pipeline so the selected moment's viral score and editorial reason are sent to the configured AI copywriter before FFmpeg starts rendering the video.
- Require a validated AI-generated title and description before producing a completed clip; never substitute transcript text or generic placeholder copy as finished metadata.
- If AI metadata generation fails or is not configured, skip video rendering and preserve the source recording for retry instead of creating an incomplete clip.
- Save the AI-generated title, description, hashtags, and rendered video as one completed clip artifact.
- Strengthen title instructions with concrete anchor terms and allow up to three corrective AI generations before failing safely.
- Stop appending generic #clips and #viral tags to generated post metadata.

### Tests
- Verify AI metadata generation happens before the FFmpeg render call and receives the selected viral score and highlight reason.
- Verify missing or failed AI metadata prevents rendering and leaves no completed MP4 or metadata sidecar.
- Keep real FFmpeg integration coverage for caption timing, accurate seeking, and audio EOF recovery.

## [4.2.7] - 2026-11-30

### Fixed
- Resolve completed Live Studio clips through the registered clip library before automatic publishing, including clips rendered into a creator's own Live clips folder; do not assume every clip is under the legacy output directory.
- Keep auto-publishing disabled for clips whose registered file cannot be resolved, with a clear local Activity message instead of attempting a stale path.
- Update Help instructions to direct AI and transcription setup to application-wide Settings and document all five caption-location presets.
- Download Activity logs through the authenticated app session and refresh an expired session token before retrying; keep the local log endpoint protected.

### Tests
- Verify Live Studio auto-publishing receives the resolved creator-specific clip path.
- Verify an unresolved clip is skipped rather than passed to the publisher.
- Keep boundary-window tests for full-length clips selected near segment edges.

## [4.2.6] - 2026-11-30

### Fixed
- Preserve the configured clip duration when a selected viral moment is near the beginning or end of a recording segment by shifting the clip window within the available source.
- Prevent edge-of-segment highlights from rendering as only a few seconds long and starving transcription-based title/description generation of speech context.

### Tests
- Add regression coverage for 30-second clips selected near both recording boundaries.
- Verify the selected viral moment remains inside the clip and the configured duration cap is respected.

## [4.2.5] - 2026-11-30

### Fixed
- Make Clip Library > Open folder open the shared creator-records directory, where each creator's live clips, recordings, and VOD clips are stored, instead of the unrelated legacy output folder.
- Keep the filesystem path internal; the Open folder action reports success without exposing a local path to the UI.

### Tests
- Verify the authenticated Clip Library open-folder API delegates to the creator-records directory.
- Verify the creator-records folder helper opens the shared creator root.

## [Unreleased]

## [4.2.4] - 2026-11-29

### Changed
- Move AI provider configuration out of Live Studio and into the application-wide Settings > AI provider section.
- Move transcription engine, Whisper model, language, and custom transcription command into Settings > Transcriber model.
- Live Studio now contains only source/capture, creator framing, and creator caption controls.
- Make the selected AI provider/model and transcriber configuration app-wide; every creator reads the same application defaults.

### Fixed
- Add a dedicated authenticated API endpoint for saving the app-wide transcriber configuration.
- Prevent creator-profile saves from changing the app-wide transcriber provider, command, language, or model.
- Keep creator profile persistence limited to creator-specific visual framing and caption/profanity appearance; preserve the global transcriber configuration when switching creators.

### Tests
- Verify a creator cannot override transcriber settings by saving its profile.
- Verify changing the transcriber in application Settings changes the effective settings for every saved creator.
- Build and lint the relocated Settings UI.

## [4.2.3] - 2026-11-29

### Fixed
- Preserve each AI-selected highlight's editorial reason alongside its calibrated viral score and pass both into clip metadata generation.
- Generate original AI titles and descriptions after viral-score selection, focused on the specific scored moment rather than rewriting or dumping its transcript.
- Pass the same score and highlight reason into the Whisper large-v3 recovery attempt before asking the AI writer to regenerate metadata.
- Stop substituting transcript-derived descriptions when the AI provider is unconfigured or generation fails; render the clip, mark the metadata for review, and block automatic publishing until valid AI copy exists.

### Tests
- Add regression coverage for score/reason propagation from highlight selection through rendering and AI metadata generation.
- Verify the no-credential path does not use transcript text as public post copy and keeps the clip in review.
- Update AI prompt and render expectations for original, selected-moment metadata.

## [4.2.2] - 2026-11-29

### Fixed
- When first-pass clip speech cannot support reliable title/description copy, re-transcribe the rendered clip with Whisper large-v3 on the available GPU before creating fallback copy.
- Run metadata retry without optional VAD when ONNX Runtime is unavailable, rather than failing the clip.
- Produce specific, transcript-grounded fallback titles and descriptions for recognizable moments; retain review status for short fragments that do not provide enough context.
- Make review descriptions refer to detected transcript topics/fragments instead of repeating the same generic paragraph across unrelated clips.
- Reject unsupported AI-copy claims such as invented malfunction/recovery events, avoid generative requests for very short transcripts, and filter contextual hashtags that are not grounded in the transcript.
- Verify the selected AI provider has its required key, model, and endpoint before generating social copy; use transparent transcript fallback when it is not configured.

### Tests
- Add real-creator transcript cases for the Uber/escape-vehicle exchange, the short knife fragment, and the “Psych!” exchange.
- Add regression coverage for large-v3 metadata transcription, optional VAD absence, unsupported AI claims, and transcript-grounded hashtags.

## [4.2.1] - 2026-11-29

### Fixed
- Reject duplicate creator links in the backend before saving a new creator, using normalized Twitch and YouTube identities.
- Treat Twitch case, www/mobile host aliases, trailing slashes, optional /live suffixes, and tracking query parameters as the same channel.
- Treat equivalent YouTube short, watch, live, embed, and shorts video links as the same video; normalize channel handle and channel-ID /live aliases.
- Show an inline duplicate warning and disable Save creator when the link already exists.
- Keep distinct channels, different YouTube video IDs, and same-name links on different platforms independent.

### Tests
- Add Python backend regression tests for Twitch/YouTube duplicate creation, URL aliases, and non-mutation on rejection.
- Add frontend regression tests for canonical Twitch and YouTube creator identities.

## [4.2.0] - 2026-11-29

### Fixed
- Keep the automatic-submit toggle anchored within its own settings row and hydrate its value from the saved Zernio status without overwriting an in-progress edit.
- Give each of the five Zernio API connection cards its own Save connection and Check for accounts actions.
- Show all five connection cards, including unconfigured slots, instead of hiding the fourth and fifth slots.
- Stage account enable/disable choices per connection and save only that card's changes; preserve every other saved key, account list, and selection.
- Keep account IDs scoped to their owning connection so the same account ID under different API keys cannot be merged.
- Clarify that automatic submission sends the same finished video and its title/description to every selected destination.

### Tests
- Add frontend regression tests for per-card save isolation, unsaved API keys, replacement keys, and overlapping account IDs.

## [4.1.9] - 2026-11-29

### Fixed
- Preserve ordinary r and n characters when editing clip titles; only CR/LF characters are normalized.
- Add a regression test for title normalization and line-break handling.

## [4.1.8] - 2026-11-29

### Fixed
- Do not promote a topic-only quote because unrelated subjects appear elsewhere in the transcript. Fallback copy is publish-ready only when the chosen line is a clear action or complete reaction and the segment provides at least two supporting context cues; otherwise the clip stays in review.
- Store a private review marker for low-confidence clips and skip automatic publishing across Live Studio, creator monitors, and VOD until the user reviews the clip.
- Remove the private review marker when the clip is deleted; manual publishing remains available after review.

## [4.1.7] - 2026-11-29

### Fixed
- Move Live Studio Preview, Start, and Stop controls into the selected creator card; keep the selected creator pinned while its capture is running. The sticky action bar is now limited to local video/VOD processing.
- Reject topic-only transcript fragments as publishable fallback titles. Unclear or empty transcripts now request review without quoting a fragment or appending generic hashtags.
- Ignore hashtag-like values as creator credits and infer the actual Twitch/YouTube handle instead.

## [4.1.6] - 2026-11-29

### Fixed
- Save video layout, output format, framing geometry, caption appearance, creator credit, and profanity treatment separately for each creator.
- Clear the previous creator frame when switching sources and ignore late settings responses from a previously selected creator.
- Require explicitly saved framing and caption setup before a live capture can start; enforce the requirement in both the UI and local engine.

## [4.1.5] - 2026-11-29

### Fixed
- Exclude the transient OpenAI Codex virtual mount from the installer process PATH before pip installs. This prevents Windows `WinError 448` without modifying the user's persistent PATH.
- Add a Windows PowerShell regression test for dependency installation with the untrusted mount present.


## [4.1.4] - 2026-11-29

### Fixed
- Fix Python 3.15 pip bootstrap under Windows PowerShell 5.1 by running the quoted probe from a temporary script file instead of passing multiline code through `-c`.
- Keep the working runtime pip in place instead of self-upgrading through Windows virtual mount points that can fail with WinError 448.
- Wire Settings' app-update action to the native updater: verify the official GitHub installer SHA-256, close the app gracefully, install, and relaunch.
- Restrict automatic native installer handoff to registered desktop installations; source checkouts are directed to the official release page.


## [4.1.3] - 2026-11-29

### Fixed
- Let the native shell identify its local shutdown token request as same-origin, so closing the app completes the normal backend shutdown path instead of waiting for a forced termination fallback.
- Add a native-shell regression test for authenticated graceful shutdown.
- Reuse a valid installed runtime during an update, so a broken global Python probe cannot block an otherwise healthy app installation.
- Use .NET SHA-256 hashing in setup instead of assuming the PowerShell `Get-FileHash` command is available.

### Fixed
- Preserve emoji-first creator initials without splitting UTF-16 surrogate pairs in the dashboard.
- Fix Windows Proactor transport cleanup to call the actual asyncio server detach API without an extra transport argument.
- Use singular and plural labels for session, creator, publishing, VOD, vocabulary, and activity counts.
- Add frontend regression tests for Unicode creator initials and count wording, and run them in the dashboard and installer CI checks.
- Exclude unused cross-platform pywebview backends and development test modules from the Windows installer; stop shipping production JavaScript source maps.

## [4.1.0] - 2026-11-28

### Added
- Restore the responsive, portrait-first Clip Library card experience from the stronger 2.x web interface.
- Add muted hover previews, prominent play controls, an expanded video-preview and metadata modal, and per-clip copy, download, reveal-folder, edit, delete, Post, and Schedule actions.
- Retain page selection, bulk review/deletion, pagination, and the existing Zernio publishing and scheduling workflow.
- Add confirmed, per-connection Zernio disconnect actions that clear only the chosen connection.

### Fixed
- Deleting one clip card now clears stale bulk selection before opening its confirmation, preventing an unintended multi-clip delete.
- Preserve explicit selected-account order while publishing the same clip to selected destinations across Zernio connections.
- Update the README, frontend guide, and user guide to describe the current card-based Clip Library and Scheduled workspace.

### Verification
- Python regression suite: 353 tests and 17 subtests passed.
- Dashboard lint and production build passed; Windows x64 installer build passed.
- GitHub Tests, CodeQL (Python and JavaScript/TypeScript), and Windows installer workflows passed for the release commit.

## [4.0.16] - 2026-11-28

### Fixed
- Replace immutable WinUI theme-dictionary brush entries instead of attempting to mutate their shared SolidColorBrush instances during ApplyTheme.
- Select the native Light/Dark template once during page construction; runtime palette changes now repaint the persistent shell directly without changing the locked RequestedTheme property.
- Repaint the sidebar, workspace card, navigation, top bar, search field, engine status, footer, and page-action host together on every theme change.
- Move palette selection entirely into Settings and remove the top-bar appearance control.
- Replace native font glyph icons with vector path geometry for search and video placeholders so icons render independently of the selected application font.
- Reset the main content scroll position when navigating between pages.
- Preserve all 12 native palettes and their control-state foreground/background mappings while avoiding startup-time UnauthorizedAccessException.

### Verification
- Native Release build, full Python tests, dashboard lint/build, theme contrast/parity audits, and installed startup verification passed.
- Manually switched Studio Dark to Studio Light, Light to Solarized Paper, and Solarized Paper back to Studio Dark in the running app; shell surfaces and text updated together in each transition.

## [4.0.15] - 2026-11-28

### Fixed
- Rebuilt Studio Light, Odysseus Paper, and Solarized Paper with distinct surface levels, deeper readable text, and restrained, semantically distinct action/status colors.
- Make WinUI Light and Default theme dictionaries follow StreamSnip's selected palette for text inputs, dropdowns, buttons, checkboxes, radio controls, progress bars, and tab headers; high-contrast mode continues to use Windows resources.
- Correct dropdown selected/hover/disabled colors so a control never combines white text with a light surface or the reverse.
- Center creator initials within a dedicated square content host and explicitly position avatars in the Dashboard, Live Studio, and Creators grids.
- Give the Dashboard creator-monitor column sufficient width and row spacing so creator initials and labels no longer crowd each other.
- Update the browser theme swatches and creator initials to match the selected palette and centered avatar component.

### Verification
- Added theme-dictionary and avatar-layout regression checks; run the native and full test suites, WCAG contrast and palette-parity audits, dashboard lint/build, and installed-app visual checks.

## [4.0.14] - 2026-11-28

### Fixed
- Reworked all three light palettes with distinct cool-porcelain, navy-paper, and warm-parchment systems; raised primary, body, muted, accent, and semantic status contrast across every light surface.
- Applied each palette's Light/Dark WinUI template theme at runtime so native tabs, text inputs, buttons, and dropdowns no longer inherit the Windows system theme accidentally.
- Removed the global TextBlock foreground override that was masking parent button and tab selected-state colors.
- Replaced fixed-color TabView header text with native state-aware headers.
- Fixed creator initial alignment and reused the centered avatar component on Dashboard, Live Studio, and Creators.

### Verification
- Added WCAG contrast regression checks for all three light palettes and layout regression checks for creator avatars.
- Full Python suite, dashboard lint/build, native Release build, and installed-app theme smoke tests passed.

## [4.0.13] - 2026-11-28

### Fixed
- Override WinUI TextBox, PasswordBox, AutoSuggestBox, Button, ComboBox, dropdown-item, and TabView header foreground/background resources for every control state.
- Keep normal, hover, focused, pressed, and disabled text readable against the selected theme's own control surfaces instead of inheriting contrasting colors from the Windows OS theme.
- Rebase implicit WinUI control styles on the official default styles so the native templates and visual states remain intact.
- Give selected TabView headers a palette-matched background and foreground.

### Verification
- Full Python regression suite, dashboard lint/build, and native Release build passed.
- Installed-app contrast review explicitly exercised the dark-sidebar Odysseus Paper palette and native input/button/tab states.

# Changelog

## [4.0.12] - 2026-11-28

### Fixed
- Calculate native sidebar foregrounds against both the outer sidebar and its inset surface, including the dark-sidebar/light-content theme.
- Keep selected and unselected navigation text at accessible contrast in every native theme; sidebar badges now use the actual inset surface.
- Separate accent/status fill colors from their text colors and calculate accessible accent, success, warning, and danger foregrounds for each theme.
- Give the native Quit action explicit theme foreground, surface, and border colors.
- Apply the same multi-surface contrast checks to dashboard body text, sidebar text, accent labels, and semantic status text.
- Correct the About and footer version labels to 4.0.12.

### Verification
- Theme contrast tests cover all 12 palettes and both sidebar surfaces.
- Python regression suite, dashboard lint/production build, native Release build, and installed-app startup smoke checks passed.

## [4.0.11] - 2026-11-28

### Fixed
- Aligned the complete 12-theme React color-token registry with the native WinUI palette definitions, including surfaces, borders, sidebar roles, and semantic status colors.
- Made sidebar navigation, workspace panels, brand mark, and running/healthy indicators use the active theme's shared semantic tokens instead of palette-specific hard-coded colors.
- Corrected native XAML startup brush placeholders so the first frame matches the documented Studio Dark default.
- Kept JetBrains Mono as the default typeface and exposed the bundled sans-serif font families in Settings ? Appearance as well as the quick appearance menu.
- Added consistent contrast correction for primary, body, muted, and sidebar text across all themes.

### Verification
- Dashboard lint and production build passed.
- Native XAML, palette parity, font preference, and release metadata tests passed.
- Windows native Release build and installed-app smoke checks completed.

## [4.0.10] - 2026-11-27

### Added
- Restored the saved-creator selector in native Live Studio and made the Framing tab available for automatic and manual facecam/game placement.
- Added independent creator-owned facecam/game regions, video layout, output ratio, and caption appearance; shared AI/caption providers, clipping thresholds, and profanity defaults remain global.
- Added GPU-first facecam inference through DirectML on supported Windows GPUs, with CPU used only when no compatible GPU is present.
- Expanded the font picker with Manrope, DM Sans, Poppins, Lato, Nunito Sans, Fira Code, and additional Windows/system and serif choices while retaining JetBrains Mono as the default.
- Added theme-aware text contrast correction and startup-time XAML brush placeholders for reliable sidebar text rendering.

### Fixed
- Corrected creator setting ownership so layout and 9:16/16:9 output ratio no longer leak between creators; moved profanity filtering into shared defaults.
- Preserve creator-specific output/recording directories when applying a saved creator profile.
- Define sidebar text resources before XAML initialization so the packaged desktop app starts without a missing-resource error.
- Replaced the raw JSON-only native app update check with an installed-version status and an in-app Install update action.
- Detect the actual Windows-registered desktop installation version instead of assuming the running Python source version is the installed app version.
- Download the official GitHub Windows installer, validate its published SHA-256 digest, and refuse to run an unverifiable or modified download.
- Complete installation through a detached helper after StreamSnip AI and its local engine have shut down, then relaunch the updated desktop app.

### Verification
- Python regression suite, updater checksum tests, creator-profile ownership tests, and native XAML resource tests pass.
- Windows native build, DirectML facecam helper, dashboard lint/production build, and self-contained installer build pass.
- NVIDIA GeForce RTX 3060 Ti facecam inference smoke test reports GPU (DirectML).

## [4.0.9] - 2026-11-27

### Changed
- Promoted Studio Dark to the default appearance in the native app, browser Creator Studio, and public website.
- Kept all 12 curated themes available; saved theme selections remain selectable and are preserved.
- Updated the product screenshots across the README, user guide, and public website to match the Studio Dark 4.0.9 interface.
- Added bundled Inter, Open Sans, IBM Plex Sans, Roboto, and Source Sans 3 font options alongside JetBrains Mono, Segoe UI, and Consolas in the native app and browser Creator Studio.
- Corrected appearance-setting navigation to rebuild the Settings page instead of appending duplicate views; persisted Small, Medium, and Large text sizes now apply consistently.

### Verification
- Studio Dark contrast: primary 15.72:1, body 12.22:1, muted 7.64:1, quiet 5.14:1, accent text 4.77:1.
- Theme parity: all 12 palettes match across React, CSS, and WinUI.
- Full Python tests, frontend lint/build, Windows Release build, screenshot review, and installer workflow verified before release.

## [4.0.8] - 2026-11-27

### Added
- Reworked Zernio publishing into five fixed, equivalent API-key connection slots in the native Publisher and browser Creator Studio.
- Added immediate per-clip Zernio publishing and an explicit Auto schedule action for all ready clips.
- Added a persistent Scheduled registry that separates provider-confirmed future posts from completed posts while keeping both visible in Scheduled history.

### Fixed
- Clips leave the ready-to-review list only after Zernio confirms a scheduled or published destination.
- A zero-minute Auto schedule interval now defaults to five minutes between clips; the per-clip Post action always publishes immediately.
- Enforced the five-connection limit in the local backend and clarified that multiple keys can still share Zernio team quotas.
- Preserved Scheduled and Posted registry state when deleting clips and updated the Publisher/Scheduled documentation.

### Verification
- Full Python regression suite, frontend lint and production build, and Windows Release build verified before release.
- Zernio scheduling and failure-state regression tests cover confirmed and rejected provider outcomes.

## [4.0.7] - 2026-11-27

### Fixed
- Keep the generated WinUI XAML PRI resource index in Release builds and stop installer compilation when it is missing.
- Repair the Live Studio page-render failure caused by missing native XAML resources in the previous installer.
- Keep Dashboard session details and progress controls current as captures start, advance, and stop.
- Preserve the engine-retry notice while navigating between pages.
- Make configuration-preserving uninstall recoverable across retries and retain dependency ownership state until cleanup succeeds.
- Replace the stale 4.0.5 error screenshot with screenshots captured from the corrected native application.

### Verification
- Windows Release build includes `StreamSnip.Desktop.pri` and the native application launches.
- Live Studio, Dashboard, Creators, Clip Library, and Publishing pages render without the prior page-render diagnostic.
- Native installer/uninstaller regression tests, config-restore functional tests, and release metadata checks pass.

## [4.0.6] - 2026-11-26

### Added
- Rebuilt the public GitHub Pages website around real native WinUI 3 product screenshots and a clearer download path.
- Replaced the repository README with a structured product and technical guide, including current publishing destinations, install verification, local-first boundaries, and developer instructions.
- Consolidated bundled third-party notices under licenses/third-party/ and documented the exact scope of each notice.

### Fixed
- Removed an unrelated NeonClipping licence notice; StreamSnip's caption treatment is independently implemented.
- Kept the YuNet MIT notice for the bundled face-detection model and the JetBrains Mono OFL notice for the bundled font, without attributing StreamSnip's own detection/framing logic to either.
- Synchronized the application version across Python metadata, the native desktop UI, the package manifest, and installer defaults.

### Verification
- 257 Python tests passed, including 8 subtests.
- Frontend lint and Vite production build passed; the native WinUI 3 application publish succeeded.
- The tagged Windows release workflow compiles the Inno Setup 6 installer and attaches its matching SHA-256 checksum.

## [4.0.4] - 2026-11-25

### Fixed
- Live Studio associates captures started from a saved creator with that creator's ID and routes new recordings and clips into the creator's dedicated folders.
- Creator status distinguishes foreground Live Studio capture from the separate background-monitor worker, including legacy live sessions matched by their saved channel URL.
- Creator activity counts include active Live Studio captures, and each creator row links back to its active session without confusing it with a background monitor.
- Prevented the same saved creator from being recorded simultaneously by a Live Studio capture and a separate background-monitor worker.

### Verification
- 188 Python tests passed, including 8 subtests; all four focused creator regressions passed.
- Frontend lint reported 0 warnings and 0 errors; TypeScript and Vite production build passed.
- Windows installer compiled successfully; installed 4.0.4 API health and creator records verified.

## [4.0.3] - 2026-11-25

### Fixed
- Python discovery now considers all registered and commonly installed stable 64-bit Python interpreters from 3.10 onward, orders them newest-first, and validates real StreamSnip dependency resolution in a disposable virtual environment before selection.
- Skips a Python version when the current Windows dependency stack cannot resolve its required wheels (currently Python 3.15 is skipped because ONNX Runtime has no matching Windows distribution); selects the newest compatible installed Python instead.
- When no compatible system interpreter exists, installs verified Python 3.14.10 privately under the StreamSnip install directory without changing global Python installations or PATH.
- Rebuilds the app virtual environment when the selected Python major/minor changes, preserving the previous runtime until the new dependencies and speech-model checks succeed. Failed migrations restore the previous runtime.
- The app-local Python fallback is removed by the StreamSnip uninstaller; user-installed system Python versions are never claimed or removed.

### Verification
- 184 Python unit tests passed, including both Gemini retry/rotation tests and installer/launcher regression coverage.
- Python compilation passed; frontend lint reported 0 warnings/errors; TypeScript and Vite production build passed.
- PowerShell setup script parsed successfully, real Windows discovery selected Python 3.14.10 after rejecting 3.15.2 for its unavailable Windows ONNX Runtime distribution, and the 4.0.3 Windows installer compiled successfully with Inno Setup 6.7.3.

## [4.0.2] - 2026-11-25

### Fixed
- Moved dependency installation and speech-model verification to the install/repair workflow only. Normal desktop shortcut launches now start the prepared app runtime directly and do not rerun setup or model checks.
- The installer runs one-time preparation without launching the app from the setup script, then offers a separate post-install launch action.
- The console launcher now directly supervises the installed Python app process and exits with it, preserving reliable shutdown without running the setup script on every launch.

### Verification
- Added regression checks that the normal launcher starts the preconfigured runtime directly, waits for the app process, and never invokes the setup script. Installer entries explicitly run one-time preparation and then launch the app.

## [4.0.1] - 2026-11-25

### Fixed
- Closing the Creator Studio window now releases its specific server-side window lease immediately rather than depending only on a streaming connection teardown. Late stream starts cannot resurrect a window after its close request, and closing one of multiple windows does not stop the remaining session.
- Shortcut launches keep the backend attached to the supervised StreamSnip support-console session. The support console exits when the app exits instead of allowing the application process to become a detached background service.
- Added `api_server.py` to the Windows installer payload and setup preflight; the installed source now includes the FastAPI module imported by the engine.

### Verification
- 183 Python unit tests passed, including named lease registration/release, close-before-stream-start races, multi-window behavior, React Creator Studio lifecycle wiring, Gemini retry/rotation, and Windows installer checks.
- Frontend lint reported 0 warnings/errors; TypeScript and Vite production build passed.
- PowerShell setup script parsed successfully; the Windows launcher compiled and Inno Setup 6.7.3 produced the 4.0.1 installer with `api_server.py` included.

## [4.0.0] - 2026-11-25

### Added
- Added direct per-clip Zernio publishing from the clip dialog, including editable title/description, per-post destination selection, multi-platform account mapping, and manual native-upload fallback.
- Expanded Zernio account discovery and publishing targets to connected social accounts across Instagram, TikTok, Facebook, YouTube, X, LinkedIn, Pinterest, Reddit, Bluesky, Threads, and Google Business.
- Kept the simple single-source live Start/Stop control at the top of the workspace and added independent Start Live / Stop Live controls to every saved creator.
- Added a per-creator custom transcriber option. Users can run a local executable or script with input/output/language placeholders and return timestamped word or segment JSON; local custom transcribers require no StreamSnip API key.
- Added custom transcriber JSON parsing for word-level output, segment-level output, and Whisper.cpp-style millisecond offsets.
- Added the multi-creator dashboard with independent live controls and separate Live and Recorded VOD folder trees, including per-creator watched VOD inboxes, output clips, processed originals, and failed archives.
- Added stable-file detection before a watched VOD is processed, preventing files that are still copying from being opened.
- Added a shared resource-controlled processing queue while allowing up to two stream captures concurrently.
- Unified the clip gallery across local, per-creator Live, and per-creator Recorded VOD outputs, with source labels and shared preview, download, delete, and direct-publish actions.
- Added automatic cleanup of temporary live recording chunks after successful clip rendering or a completed no-clip analysis. If all clip renders fail, the source recording is retained for retry; manually supplied VOD originals are never removed by this cleanup.
- Added a persistent Posted tab backed by a local registry. Immediate Zernio posts and opt-in auto-post successes move automatically; manual platform uploads can be marked posted by the creator. Scheduled posts are not marked as posted prematurely.
- Added per-clip delete, select-all across the entire current tab, delete-selected, and delete-all-current-tab actions for both Clips and Posted.
- Added automatic multi-frame facecam detection for live streams and local VODs, with separate editable facecam and gameplay regions.
- Added rendered MP4 output previews using the same crop, layout, and subtitle filter graph as final clips.
- Added six caption animation modes, the GTA Neon style, five caption-location presets, and cleaner default caption sizing.
- Expanded profanity matching and added word-level beep or mute processing for censored audio intervals.
- Raised the default and minimum live-recording video bitrate to 8,000 Kbps.
- Rewrote the README and updated the GitHub Pages site to announce the 4.0 roadmap, local-first credential requirements, creator workflow, and licence.

### Changed
- Direct publishing now supports per-post account selections and caption overrides without modifying the saved sidecar caption.
- Kept manual upload pages as a fallback; users still attach the local file and press Publish themselves.
- Changed profanity handling so the original, uncensored transcript is used for viral-moment scoring. Optional censoring only changes rendered audio, captions, and generated post copy; it never rejects a clip or blocks publishing.
- Clarified that no API key is required for local capture, local transcription, or rendering. Zernio credentials are only needed for direct publishing; hosted AI credentials are only needed when the user selects a hosted provider.
- Corrected package metadata to identify the proprietary non-commercial licence rather than MIT.
- Promoted the Creator Studio, multi-creator workflow, editing, framing, and publishing improvements to the 4.0.0 major release.

### Verification
- Windows PC: 177 unittest tests passed; Python compilation passed; frontend lint reported 0 errors; React production build passed; the 4.0.0 Windows installer compiled successfully.
- Compiled all application and test Python modules using the installed StreamSnip runtime.
- Verified embedded app and GitHub Pages JavaScript with Node syntax checks; parsed the landing page and confirmed there are no duplicate IDs or broken in-page anchors.
- Added regression coverage for live recording cleanup, retaining sources after render failures, persistent Posted state, and immediate-versus-scheduled Zernio posting callbacks.
- No real social post was created during this test run. A real live capture and long-duration VOD session still need a user-session acceptance test.

## [3.0.0] - 2026-11-22

### Major release

- Ships the transcript-grounded title and description generation overhaul as the 3.0.0 major release.
- Keeps gemini-3.1-flash-lite as the creator-copy default and honors the exact Gemini model saved in AI settings.
- Retries transient Gemini metadata failures once against the same selected model instead of silently switching Gemini models.
- Validates titles, quotes, and descriptions against the actual clip transcript; rejects generic clickbait, unsupported ownership or event claims, invented quotes, and generic filler.
- When Gemini is unavailable, attempts the installed Ollama model and then uses concise transcript excerpts rather than dumping the full transcript.
- Updates the Windows installer metadata, README version, and download site to 3.0.0.

### Verification

- Runs regression tests for Gemini model selection and retry, transcript grounding, quote validation, and safe fallback behavior.
- Windows installer is built from the same 3.0.0 source revision; see the GitHub release for the installer and SHA-256 checksum.

## [2.1.5] - 2026-11-22

### Changed

- Set `gemini-3.1-flash-lite` as the default Gemini model in new AI settings and preserve an existing explicit model selection.
- Keep post-metadata requests on the selected Gemini model; retry that model once rather than silently rotating copy generation to another Gemini model.
- When Gemini metadata generation fails, try the installed local Ollama model before falling back to short, exact transcript excerpts.
- Strengthen title and description prompts and validation to reject generic clickbait, unsupported claims, invented quotes, and transcript dumps.
- Replace the previous raw-transcript metadata fallback with a concise extractive title and short spoken-line excerpts.

### Tests

- Added coverage for the default/preserved Gemini 3.1 model, same-model retry, local Ollama fallback, grounding corrections, and concise fallback copy.
- Verified the regression suite on Windows and Ubuntu with Python 3.10 and 3.12.

## [2.1.4] - 2026-11-22

### Added

- Added a default-on profanity filter for timestamped transcripts.
- Matching words and phrases are masked in subtitles and generated clip metadata, while their audio intervals are muted in exported videos.
- Added an in-app switch and custom word/phrase list so creators can tune or disable filtering.

### Tests

- Added regression coverage for exact-token matching, custom phrases, preserved word timestamps, toggle behavior, and audio mute intervals.

## [2.1.3] - 2026-11-22

### Changed

- Rewrote the support-terminal startup message to clearly warn users to keep the terminal open while StreamSnip AI runs.
- Explained that users must click **Quit** inside the app and wait for shutdown before closing the terminal.
- Warned that closing the terminal directly may interrupt active recording, clip processing, or uploads.
- Updated the README and GitHub Pages site to describe provider-matched automatic titles/descriptions and the explicit safe-shutdown instructions.

Notable StreamSnip AI changes are documented here. Complete release notes and downloadable assets are available on the [GitHub Releases page](https://github.com/sifat-jaman-13/stream-clip-ai/releases).

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases use semantic versioning.

## [2.1.2] - 2026-11-22

### Changed

- Uninstall now removes the app-local Python virtual environment, pip dependencies, and downloaded Whisper speech models.
- Setup records whether it installed Python 3.12 or FFmpeg through WinGet; uninstall removes only those globally installed dependencies and leaves pre-existing tools alone.
- Existing clips, recordings, and local settings are retained.

### Tests

- Added verification for app-local dependency cleanup and dependency ownership tracking.

## [Unreleased]

## [2.1.1] - 2026-11-22

### Changed

- Clarified that Hugging Face authentication is optional and unauthenticated model downloads may be slower.
- Remember the first-run Hugging Face setup choice, including skipping it, so the launcher does not ask on every start.
- Save a supplied Hugging Face token in the existing local AI settings; users can add a token later from AI settings.
- Mask token entry so the credential is not echoed in the setup console.

### Tests

- Added coverage for preserving the one-time Hugging Face setup marker in AI settings.

## [2.1.0] - 2026-11-22

### Changed

- Simplified AI settings copy to describe automatic clip-title and description generation without third-party tool references.
- AI titles and descriptions are now generated automatically for every clip; the old on/off setting is ignored.
- Post-copy generation follows the same provider selected for highlight detection, with transcript-based copy retained for Hook words mode and provider failures.
- Removed the separate AI-copy toggle from the settings interface.
- Removed the end-card text overlay and synthetic CTA voice generation from settings and clip rendering.

### Tests

- Added regression coverage proving legacy opt-out settings cannot disable automatic copy generation and copy uses the selected highlight provider.

## [2.0.9] - 2026-11-22

### Changed

- Reworked the shared AI post-copy prompt for Gemini, Ollama, and Hugging Face to use the same creator-style format: catchy Title Case titles, relevant emojis, quote-led captions with explanatory context, creator credit, and ready-to-post hashtags.
- Added a style example based on the requested streamer-clip caption format and explicit safeguards against assigning one speaker's actions to another.
- Added validation to reject quote-only descriptions that omit the explanatory caption.
- Updated the AI settings hint and documentation to explain that the same writing instructions are provider-independent.

### Tests

- Added regression coverage for creator-style formatting, quote-only rejection, and ready-to-post hashtag output.
- Exercised live copy generation with the saved Gemini key and the installed local Ollama model llama3.2:3b; Ollama outputs that fail the copy checks use the safe transcript fallback.

### Changed

- Bumped StreamSnip AI to 2.0.9.

## [2.0.8] - 2026-11-22

### Fixed

- Added gemini-3.1-flash-lite as the dedicated lightweight fallback for AI post copy; it was verified to generate copy with the saved API credential. Highlight-analysis model selection remains unchanged.
- Gemini post-copy now makes at most one fallback request to the default model when the selected model is quota-limited, unavailable, or returns unusable JSON; invalid credentials are not retried.
- Tightened the prompt to favor sentence-case title openers accepted by the grounded-copy validator.

### Changed

- Bumped StreamSnip AI to 2.0.8.

## [2.0.7] - 2026-11-22

### Added

- Added transcript-grounded AI post-copy generation using the selected Gemini, Ollama, or Hugging Face provider, with a single bounded request per completed clip.
- Added automatic AI-written titles and descriptions for completed clips.
- Added strict title/description/hashtag validation, a transcript-based fallback, and a conservative sentence-case/proper-name check to reject unsupported locations or game titles.
- Per-clip TXT sidecars now contain clean post-ready copy; source filenames and timestamps remain in the internal `clips_metadata.txt` index.
- Added provider, format, validation, and renderer regression coverage for AI post metadata.

### Changed

- Bumped StreamSnip AI to 2.0.7 and included the new metadata module in source packaging, installer, and PyInstaller configuration.

## [2.0.6] - 2026-11-21

### Added

- Generated clips now receive matching TXT sidecars with a transcript-derived title on the first line and a full description below it, plus creator credit, hashtags, filenames, and source timestamps. A cumulative `clips_metadata.txt` index is also maintained.

## [2.0.5] - 2026-11-21

### Changed

- Relaxed Gemini's viral rubric to reward emotion, absurdity, irony, escalation, risky decisions, strong reactions, and memorable quotes—not only explicit payoffs.
- Returned sub-80 candidates for transparent scoring while keeping the user's configured threshold as the final clip gate.
- Reduced score dampening so Gemini's contextual judgment remains primary when speech recognition misses visual context.

## [2.0.4] - 2026-11-21

### Fixed

- Corrected Gemini rotation regression coverage for a backup model that succeeds before exhausting its retry budget.

## [2.0.3] - 2026-11-21

### Changed

- Gemini now performs two complete model-rotation rounds before Ollama fallback, staying on each model until all three attempts are exhausted.

## [2.0.2] - 2026-11-21

### Fixed

- Gemini quota/rate-limit errors now skip repeated attempts for the same model and rotate immediately to the next available model.

## [2.0.1] - 2026-11-21

### Added

- Added a persistent live diagnostic log with pause/resume, clear-view, and download controls in the web UI.
- Runtime logs are also saved to `streamsnip.log` in the app data directory for post-failure troubleshooting.

## [2.0.0] - 2026-11-21

### Added

- Activity logs now include the transcribed words for every processed chunk, capped to keep the UI responsive.
- Any processed recording chunk that produces zero clips is deleted immediately after processing.

### Changed

- Promoted the strict AI-only clipping workflow to the 2.0 release line.

## [1.2.14] - 2026-11-21

### Changed

- AI highlight providers are now strict: an empty, invalid, failed, or below-threshold AI result creates no clips and does not fall back to hook/audio peaks.
- In live mode, a chunk with no qualifying AI moment is deleted after processing to prevent ordinary footage from accumulating.

## [1.2.13] - 2026-11-21

### Fixed

- Moved Hugging Face token entry to the first interactive setup step and made the terminal prompt explicit, avoiding the installer-launched PowerShell input behavior that could silently skip the token.

## [1.2.12] - 2026-11-21

### Changed

- Made the Hugging Face token prompt prominent and explicit before speech-model downloads; token entry remains hidden and optional.

## [1.2.11] - 2026-11-21

### Added

- Windows setup now asks for an optional Hugging Face token with hidden input before downloading speech models, enabling authenticated downloads and higher Hub rate limits without writing the token to the setup log.

## [1.2.10] - 2026-11-21

### Fixed

- Fixed Windows PowerShell 5.1 setup quoting that corrupted the embedded speech-model bootstrap script before Python could run it.

## [1.2.9] - 2026-11-21

### Fixed

- Replaced shared Hugging Face snapshot loading with verified, app-owned Whisper model folders so a missing `model.bin` cannot repeatedly reopen a stale cache snapshot.
- The Windows installer now downloads and verifies every speech model from the app's model list before its first launch.

## [1.2.8] - 2026-11-21

### Fixed

- Made AI highlight scoring strict: Gemini and Ollama must provide an explicit score, receive a viral-moment rubric, and have each score conservatively calibrated against nearby transcript engagement before the configured viral-score floor is applied.

## [1.2.7] - 2026-11-21

### Fixed

- Resolved UI assets from both source-layout and installed-layout paths so the StreamSnip AI header logo and browser/app favicon load correctly from the Windows installer.
- Added regression coverage for the installer's sibling `source` and `assets` directories.

## [1.2.6] - 2026-11-21

### Added

- Added in-app controls to clear saved Gemini and Hugging Face credentials without editing local JSON files.
- Added cross-platform regression-test automation, issue forms, contribution guidance, and a private-reporting security policy.

### Changed

- Reworked the README to match current installation, AI provider, privacy, Docker, publishing, shutdown, and development behavior.
- Aligned the in-app About panel, package metadata, Docker branding, source documentation, and GitHub repository metadata with the StreamSnip AI project.
- Restored the standard MIT license text so repository tooling can identify it correctly.

### Security

- Clearing a saved Hugging Face token now also removes matching process environment values.
- Confirmed the previously exposed local Hugging Face token is rejected remotely, absent from reachable Git history, and removed from known local settings/environment locations.

## [1.2.5] - 2026-11-20

### Fixed

- Prioritized `gemini-3.8-flash` and migrated the retired `gemini-2.5-flash` setting.
- Added full Gemini text-model discovery and three attempts per model before Ollama fallback on retryable failures.
- Made the provider test exercise real text generation and report the successful model.
- Made Quit/app-window close stop the local server, recording/rendering work, and tracked child-process trees.
- Preserved safe page reloads with a reconnect grace period.

### Validation

- Added regression coverage for Gemini rotation, provider checks, process-tree shutdown, and app-window lifecycle.

## [1.2.4] - 2026-11-20

### Added

- New StreamSnip AI app icon and brand artwork.
- In-app Gemini/Hugging Face connection testing.

### Fixed

- Added clearer Zernio DNS diagnostics and retries.
- Updated the default Hugging Face hosted model and migrated the retired default.
- Applied the app icon consistently to the launcher and installer.

## [1.2.3] - 2026-11-20

### Fixed

- Corrected Windows Python detection when the `py` launcher exists without Python 3.12.
- Reused supported Python 3.10-3.12 installations and created an isolated app runtime.
- Improved FFmpeg discovery, PATH refresh, repeat launches, setup diagnostics, and installer completion.

[Unreleased]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v4.0.0...HEAD
[4.0.0]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v3.0.0...v4.0.0
[3.0.0]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.1.5...v3.0.0
[2.1.5]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.1.4...v2.1.5
[2.1.4]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.1.3...v2.1.4
[2.0.9]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.8...v2.0.9
[2.0.7]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.6...v2.0.7
[2.0.6]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.5...v2.0.6
[2.0.5]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.4...v2.0.5
[2.0.4]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.3...v2.0.4
[2.0.3]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.2...v2.0.3
[2.0.2]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.14...v2.0.0
[1.2.14]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.13...v1.2.14
[1.2.13]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.12...v1.2.13
[1.2.12]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.11...v1.2.12
[1.2.11]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.10...v1.2.11
[1.2.10]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.9...v1.2.10
[1.2.9]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.8...v1.2.9
[1.2.8]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.7...v1.2.8
[1.2.7]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.6...v1.2.7
[1.2.6]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.5...v1.2.6
[1.2.5]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.4...v1.2.5
[1.2.4]: https://github.com/sifat-jaman-13/stream-clip-ai/compare/v1.2.3...v1.2.4
[1.2.3]: https://github.com/sifat-jaman-13/stream-clip-ai/releases/tag/v1.2.3

### Metadata and cross-browser QA — 24 November 2026

- Reworked the transcript-only metadata fallback to remove common ASR fillers/repetitions, filter intro and subscribe boilerplate, rank complete specific moments, and avoid double-quoted transcript dumps in descriptions.
- Added a clear review note and an activity-log warning when the available transcript is too unclear to produce reliable post copy. Existing clip sidecars are preserved; the new logic applies to newly rendered clips.
- Clarified browser status: Playwright package availability is separate from whether an upload browser session is currently open.
- Fresh validation: **144 backend tests passed**, Python compilation passed, React production build passed, frontend lint reported 0 warnings/errors, all 19 themes and 15 navigation routes passed browser QA, and Firefox/Chrome/Edge launch smoke tests passed.
- No live recording, clip deletion, credential write, AI vendor request, or social post was triggered during this QA run.

## Default-browser manual posting (24 Nov 2026)

- Removed Playwright-based manual upload automation and all dedicated browser-profile creation.
- Manual Post now opens the selected platform URL through the operating system's default browser, preserving the user's ordinary browser profile and sign-in.
- Removed the browser picker and Playwright dependency. Video selection and metadata paste are manual; the final Publish click remains with the user.
- Added regression tests proving legacy browser selections are ignored and no profile directory is created.

## Zernio-only publishing cleanup (25 Nov 2026)

- Removed the legacy manual platform-opening and external-post marking flows; publishing is exclusively through Zernio.
- Removed obsolete browser automation packaging, API actions, UI styles, and documentation.
- Preserved Zernio account configuration, publishing callbacks, and existing clip/recording data.
