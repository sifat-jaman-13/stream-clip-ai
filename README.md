<div align="center">
  <img src="assets/streamsnipai-banner.svg" width="100%" alt="StreamSnip AI - a Windows studio for capturing streams and creating reviewed short-form clips">
  <p><strong>Capture the moment. Find the story. Make the clip yours.</strong></p>
  <p>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest"><img src="https://img.shields.io/github/v/release/sifat-jaman-13/stream-clip-ai?display_name=tag&style=flat-square&label=latest%20release" alt="Latest release"></a>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/sifat-jaman-13/stream-clip-ai/tests.yml?branch=master&style=flat-square&label=tests" alt="Test workflow"></a>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/actions/workflows/build-installer.yml"><img src="https://img.shields.io/github/actions/workflow/status/sifat-jaman-13/stream-clip-ai/build-installer.yml?branch=master&style=flat-square&label=Windows%20installer" alt="Windows installer workflow"></a>
    <img src="https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-2878d0?style=flat-square&logo=windows" alt="Windows 10 and 11">
    <img src="https://img.shields.io/badge/licence-proprietary%20non--commercial-c47d46?style=flat-square" alt="Proprietary non-commercial licence">
  </p>
  <p>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest"><strong>Download for Windows</strong></a>
    | <a href="https://ai.unholyzero.tech/">Project website</a>
    | <a href="docs/USER_GUIDE.md">User guide</a>
    | <a href="https://github.com/sifat-jaman-13/stream-clip-ai/issues">Report a problem</a>
  </p>
</div>

## StreamSnip AI in a nutshell

StreamSnip AI is a **local-first Windows desktop studio** for turning Twitch and YouTube live streams, recorded VODs, and local video files into short-form clips. It combines live capture, creator monitoring, speech transcription, AI-assisted highlight scoring, manual facecam/game framing, animated captions, metadata review, and optional publishing in one application.

The goal is not to promise viral results or publish everything automatically. The AI helps find promising moments and prepare post copy; you inspect the video, correct anything that needs attention, and decide where it goes.

**Current release: 4.3.43** | Windows 10/11 x64 | [Release notes](CHANGELOG.md)

### What's new in 4.3.43

- **Installer verification no longer resumes saved live streams:** the installer marks its isolated runtime smoke process before importing the engine, preventing setup checks from starting real creator captures or writing source recordings. Normal app startup still resumes creators that were saved as active.

### What's new in 4.3.42

- **AI key replacement takes effect during ongoing captures:** AI Setup verifies a replacement in the protected credential store, and each new source segment reloads the current provider settings. Existing captures and VOD processing use the updated key on the next segment; the app does not need to be restarted.
- **Clip Library folder button opens the clip's output directory:** each clip's Show in folder action opens the actual containing folder under Library/out instead of relying on Explorer's file-selection behavior.

### What's new in 4.3.41

- **Incremental Twitch VOD processing:** download and analyze one five-minute HLS range at a time instead of downloading the entire VOD first. HLS segment rounding no longer causes a nearly full chunk to end the VOD early, and non-zero Twitch timestamps are normalized so each chunk has an accurate five-minute timeline. Completed ranges are deleted after scoring/rendering; failed ranges are retained for recovery.
- **Reliable speech-model bootstrap (4.3.39):** setup disables Hugging Face Xet transfers only while bootstrapping speech models, uses the standard HTTPS download path, then restores any pre-existing `HF_HUB_DISABLE_XET` setting. Model integrity checks remain enabled; an incomplete or missing model still fails setup clearly.
- **Python 3.15 installer compatibility (4.3.37):** optional ONNX Runtime/VAD dependency resolution no longer blocks setup on Python versions without a compatible wheel.
- **NVIDIA CUDA setup recovery (4.3.38):** a missing optional NVIDIA Python namespace no longer aborts CUDA setup; the installer probes and installs the compatible CUDA 12/cuDNN 9 runtime path when supported.
### Recent product improvements

- **Gemini model discovery is live:** AI Setup fetches the current models exposed by the saved Gemini API key and lists every model advertising `generateContent`; it no longer relies on a short hard-coded menu.
- **Gemini fallback exhausts the API catalog:** the last successful model stays first while it remains listed by the key. A model-level quota response moves to the next listed model, and temporary service failures receive their retry attempts.
- **Provider failure stops live processing safely:** when Gemini and configured fallbacks such as Ollama cannot analyze a segment, StreamSnip stops that creator's capture, shows instructions to start Ollama/change provider or API key/retry, skips already queued segments, and preserves every unprocessed source recording instead of making a false no-clip decision. Other creators continue independently.
- **Transcript timing is verified before highlight scoring:** every recognized word must have valid start/end marks. If word-level marks are missing, StreamSnip recovers them from the speech segment bounds; if no valid timing exists, it fails visibly instead of silently losing the transcript.
- **Live creator monitors recover after restart:** creators you explicitly start are remembered and resumed on the next app launch, including after an unexpected shutdown. Explicitly stopping a creator opts it out; the 10-monitor concurrency limit still applies.
- **Dashboard timer ticks in real time:** active elapsed-time displays advance every second between backend refreshes.
- **Temporary live-source cleanup and render retry:** when enabled, completed temporary Streamlink `seg_*.ts` chunks are cleaned up after processing, including below-score results. Each selected moment gets up to 3 render attempts; after the third failure, the queue moves on. Interrupted processing and user-selected VOD files are preserved.
- **New app-wide AI Setup section:** configure the AI provider/model/API key and transcription engine/model/language once for the entire app. These settings apply to every saved creator, simultaneous capture, and local VOD; they are no longer creator-specific or located in Live Studio.
- **Gemini fallback no longer blocks selected clips for missing descriptions:** retry full copy three times, then title-only twice. If both fail, use selected-highlight words as the title and #clip #reels #shorts as the description. A metadata outage alone does not force Manual Review.
- **Task-aware Gemini prompts:** highlight discovery and editorial scoring use a dedicated scoring prompt; title and description generation use a separate metadata-writing prompt. Each request states its job, evidence limits, and expected output so Gemini does not confuse scoring with copywriting.
- **Clip context without duplicated speech:** metadata generation receives the selected clip transcript as primary evidence, adjacent speech before and after it for setup and payoff, the source-recording start/end offsets, creator attribution, score, and selection reason. The selected speech is not resent inside the surrounding context, reducing redundant prompt tokens without discarding relevant context.
- **Creator-aware wording:** Gemini is told not to call the streamer “the player”; it uses an explicitly identified transcript name or the configured streamer handle.
- **Activity log controls:** copy the complete redacted Activity log, download it, or clear it after confirmation. Clearing logs does not delete clips, source recordings, creator profiles, or credentials.
- **Python 3.15 speech compatibility:** setup can reuse a compatible existing 64-bit Python 3.15 installation. Where Python 3.15 has no compatible ONNX Runtime wheel, only the optional VAD filter (Silero VAD) is omitted; Faster-Whisper transcription, CUDA/CPU inference, capture, and rendering remain available. ONNX Runtime remains required on Python 3.10–3.14.

The native desktop shell runs as a single app instance, opens one embedded WebView2 window (not a separate browser), and uses the same local `Library` database for saved creators, clips, accounts, and schedules. Launching it again focuses the existing window. The WebView bridge exposes only its close action; **Quit** (without a blocking confirmation dialog) and the Windows **X** request backend shutdown asynchronously. The shell exits when the backend stops and force-terminates its process tree after a bounded grace period if cleanup hangs.

## Screenshots

<p align="center">
  <img src="docs/assets/product/dashboard.png" width="100%" alt="StreamSnip AI dashboard showing session status, processing progress, creator activity, and recent clips">
</p>

<details>
  <summary><strong>Explore the workspaces</strong></summary>
  <br>
  <table>
    <tr>
      <td width="50%"><p align="center"><strong>Live Studio</strong></p><img src="docs/assets/product/live-studio.png" width="100%" alt="Live Studio source and capture controls"></td>
      <td width="50%"><p align="center"><strong>Creators</strong></p><img src="docs/assets/product/creator-monitoring.png" width="100%" alt="Creator monitoring and profile management"></td>
    </tr>
    <tr>
      <td width="50%"><p align="center"><strong>Clip Library</strong></p><img src="docs/assets/product/clip-library.png" width="100%" alt="Portrait-first clip library and preview"></td>
      <td width="50%"><p align="center"><strong>Publisher</strong></p><img src="docs/assets/product/publishing.png" width="100%" alt="Zernio account connections and publishing controls"></td>
    </tr>
  </table>
</details>

## How the workflow works

1. **Choose your source.** In Live Studio, select one or more saved Twitch/YouTube creators and start up to **10 independent live captures** together. Choose **Video / Twitch VOD** to paste a public Twitch VOD URL (`https://www.twitch.tv/videos/123456789`) or browse for a local video file. Twitch VODs are downloaded with Streamlink into `Library\src\twitch-vods` and then processed by the same VOD pipeline; local files are processed in place.
2. **Record enough context.** Live capture uses 5–15 minute chunks with a **5-minute minimum**. Long Twitch VODs and local VODs are split into temporary stream-copy checkpoints; each chunk is processed before the next, completed clips remain after a later failure, and the original VOD is never moved or modified.
3. **Transcribe locally.** Faster-Whisper honors the selected language (`auto`, `en`, `bn`, etc.). CUDA is used when it works; a CUDA initialization/transcription failure retries on CPU INT8. Custom-command transcribers may use locale tags such as `en-US`.
4. **Score moments with AI.** The configured provider scores transcript candidates from 0–100 using hook, cold-viewer clarity, entertainment, payoff, and social potential. The default minimum score is **80**.
5. **Create the clip.** The selected moment is rendered with the creator's framing and caption settings using FFmpeg.
6. **Generate and validate post copy.** The AI writer creates a clip-specific title and description. Gemini gets three full title-and-description attempts, followed by two title-only attempts. If Gemini still cannot provide usable copy, the selected highlight's hook words become the title and the description defaults to #clip #reels #shorts. A Gemini metadata failure alone does not block an otherwise selected clip; other provider failures or insufficient transcript context can still require manual review.
7. **Review and publish.** Inspect the MP4 and its metadata in Clip Library. Publish or schedule through Zernio only when the clip is ready.

The Dashboard also reflects the independent Live Studio creator workers: the Capture status card, session timer, and in-session clip/chunk counts update from active creator captures instead of relying only on the legacy single-session status. The elapsed timer ticks once per second between backend refreshes. With multiple creators active, the Dashboard aggregates their clip/chunk counts and times the session from the earliest active source. Active creators are prioritized in the Creator activity panel even when many saved profiles exist, and switching workspaces resets the page scroll to keep the heading and summary cards visible.

The scoring model reads transcript text; it does **not** inspect the video frames. It therefore cannot independently judge a visual play, facial reaction, or on-screen event that is not described in speech. Scores are editorial guidance, not a prediction of views or engagement.

## What you can do

| Area | What it does |
| --- | --- |
| Dashboard | Aggregate active Live Studio creator captures, display live source status and elapsed time, total in-session clips and chunks, and keep active creator entries visible at the top of Creator activity. |
| Live Studio | Three creator/session tabs: Capture, Framing, and Captions. Select up to 10 saved Twitch/YouTube creators, configure each profile, and start or stop selected sources together; uncustomized profiles use built-in visual defaults |
| Native shell | One WebView2 window and one backend; duplicate launches activate the existing window. Quit waits for backend shutdown and avoids destroying WebView2 inside its bridge callback. |
| Creators | Save Twitch and YouTube profiles, manage individual live captures and recorded-VOD folders, and keep each creator's framing/captions separate |
| Capture | Record 5–15 minute chunks, with a 5-minute minimum; configure clip length, context, bitrate, score threshold, and per-chunk clip count |
| AI highlights | Score transcript moments for hook, clarity, entertainment, payoff, and social potential; default threshold 80. Local Hype Words can add phrase-based ranking signals |
| Framing | Adjust facecam/gameplay regions manually; configure each creator's layout and output ratio |
| Captions | Configure subtitle mode, animation, font, colour, placement, creator credit, and tag per creator |
| Clip Library | Preview, inspect, edit metadata, download, open the shared output folder, and bulk-manage rendered clips |
| Scheduled | Track Zernio-confirmed scheduled posts and completed publishing history, displayed in the device's local time |
| Publisher | Connect Zernio, discover supported Facebook/Instagram/YouTube accounts, review destination settings, and post or schedule clips using verified internet time |
| AI Setup | Configure one application-wide AI provider/model and one application-wide transcription engine/model/language for every creator and local video |
| Settings | Manage workspace appearance, shared media folders, and general application housekeeping |
| Hype words | Edit local scoring phrases; these phrases affect ranking only and are not inserted into captions or post copy |
| Activity and Help | Review engine events and use the in-app setup/troubleshooting guide |

### Shared settings vs. creator settings

AI provider/model and Faster-Whisper transcription settings are **application-wide** and shared by every creator and local VOD. Configure both in the top-level **AI Setup** section; they are not configured separately per channel. Creator profiles store visual settings such as framing, output ratio, caption style, and attribution. When you select the same saved Twitch/YouTube channel again, Live Studio resolves the channel URL and automatically reloads that creator's saved framing and caption profile—even when the URL uses a different equivalent form (for example, a Twitch URL with or without `www` or `/live`). Starting that channel reads its profile directly and does not overwrite it with settings left over from another creator. A creator that has not saved custom framing/captions can still start from Live Studio using the built-in visual defaults; saving custom settings overrides those defaults for that creator. Creator profiles do not own media directories.

### AI providers and defaults

- **Google Gemini** is the first-run default. Choose a Gemini model in **AI Setup > AI provider** and use **Test provider**. The last successful Gemini model is tried first on later jobs; another available model is tried only after a failure. Copy generation retries three times for title plus description, then twice for title-only. If all Gemini copy attempts fail, the selected highlight words are used as the title and #clip #reels #shorts as the description. Model availability depends on Google and your API key.
- **Ollama** runs through your local Ollama service and requires an installed model.
- **Hugging Face** and a **custom OpenAI-compatible API** are additional configurable providers.
- **Built-in Hook Words** is the offline option: local phrase matching helps rank moments without a hosted AI key. It is not equivalent to generative AI copywriting.

Hosted AI receives transcript text for the task you request. Provider keys, model access, quotas, privacy policies, and billing are controlled by the provider. Local transcription and rendering do not require a hosted AI API key.

### Workspace appearance

The desktop workspace includes twelve curated colour themes: Studio Dark (default), Odysseus, Studio Light, GitHub Dark, Nord, Odysseus Paper, Ocean Depths, Forest Night, Solarized Paper, Rose Graphite, Ember Studio, and Slate Studio. Theme choice, accent colour, application font, and text size are saved locally. JetBrains Mono is the default application font; bundled Manrope and Inter plus Windows/system fonts are also available. These settings affect the interface, not rendered video captions.

### Highlight scoring and metadata quality

The scoring rubric considers:

- **Hook:** does the moment give a new viewer a reason to keep watching?
- **Clarity:** can someone understand the moment without knowing the full stream?
- **Entertainment:** is there humor, surprise, tension, emotion, conflict, skill, or a memorable point?
- **Payoff:** does the moment deliver a reveal, reaction, punchline, decision, reversal, or useful insight?
- **Social potential:** is there a reason to watch, react, share, or comment?

Shouting, profanity, repeated words, and generic hype do not earn a high score by themselves. Quiet, clever, or story-driven moments can still be strong candidates. The default threshold is **80**, and you can adjust it in Live Studio.

Highlight discovery and metadata writing are separate Gemini tasks with separate prompts and output expectations. Scoring asks for candidate timestamps, calibrated editorial scores, and evidence-based reasons; it does not ask for titles or descriptions. Once a moment is selected, the metadata writer is explicitly told not to score or select it again. Its context package keeps the selected clip transcript primary and adds surrounding speech from before and after the clip, the source-recording start/end offsets, creator attribution, the selected score, and the editorial reason. The selected speech is excluded from the adjacent-context text so it is not billed twice, while setup and payoff remain available. Prompts require transcript-grounded claims and prohibit pretending to inspect visuals or infer an event that the speech does not establish. Built-in Hook Words mode uses its strongest matched phrase as the title and a conservative transcript-based description. Generated copy is checked for relevance and transcript grounding. Gemini has a dedicated recovery path: three full-copy attempts, two title-only attempts, then a hook-word title with #clip #reels #shorts as the description. The same clip context is preserved through full-copy, correction, and title-only retries. A Gemini metadata failure by itself does not send an otherwise selected clip to Manual Review. Other provider failures, missing/insufficient transcript context, or copy that cannot be safely grounded may still require manual review. A review marker is a safety state, not a claim that the metadata is ready.

## Install on Windows

1. Open [the latest GitHub release](https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest).
2. Download `StreamSnipAI-Setup.exe` and the matching `StreamSnipAI-Setup.exe.sha256` sidecar into the same folder.
3. Open PowerShell in that folder and verify the installer:

```powershell
$installer = '.\StreamSnipAI-Setup.exe'
$checksum = "$installer.sha256"
$expected = ((Get-Content -LiteralPath $checksum -Raw).Trim() -split '\s+')[0].ToLowerInvariant()
$actual = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()

if ($actual -ne $expected) {
    throw 'SHA-256 mismatch. Do not run this installer.'
}

Write-Host "SHA-256 verified: $actual"
```

4. Run the installer and follow the setup prompts.
5. Launch StreamSnip AI from the Start menu or desktop shortcut.

### Installer notes

- Supported platform: Windows 10/11, 64-bit.
- You do not need to install Python or FFmpeg globally. Setup prepares an isolated application runtime and reuses compatible components when possible.
- Setup reuses a compatible 64-bit Python installation when its dependency checks pass. If no installed interpreter is compatible, it installs a private Python 3.14.10 runtime without changing Windows Python registrations or the global `PATH`.
- Python 3.15 can run Faster-Whisper without the optional ONNX Runtime-backed Silero VAD filter when no compatible ONNX Runtime wheel exists. Transcription remains available.
- Installer speech-model bootstrap uses standard Hugging Face HTTPS downloads to avoid stalled Xet transfers. The installer restores any pre-existing `HF_HUB_DISABLE_XET` value and verifies downloaded model files.
- Internet access is required when setup needs to download packages, FFmpeg components, or speech-model files. Model downloads may also occur on first use.
- The installer is currently unsigned. Windows SmartScreen may show a publisher warning. Only continue if the installer came from the official GitHub release and its SHA-256 matches.

## First-run checklist

1. Open **Dashboard** and wait for the local engine to show as connected and ready.
2. Open **AI Setup > AI provider**. Gemini is the default provider. Enter your own API key, confirm the model, use **Test provider**, and save. Or configure Ollama or another supported provider.
3. Open **AI Setup > Transcription** and choose a Faster-Whisper model and language (`auto`, `en`, `bn`, etc.). CUDA is used when it works; the engine retries on CPU INT8 if CUDA initialization or transcription fails. Custom-command transcribers may use locale tags such as `en-US`. The model is shared by all creators.
4. Open **Live Studio** and choose **Live stream** or **Video / Twitch VOD**. For a recorded Twitch broadcast, paste its `https://www.twitch.tv/videos/VIDEO_ID` URL and press **Start processing**. Streamlink downloads it into `Library\src\twitch-vods`; for a local video, use **Browse** and press the same button.
5. Use **Preview source frame** to confirm the source. This is a still-frame check; it does not start recording.
6. In Live Studio, configure Capture, Framing, and Captions. AI provider and transcription are already configured globally in AI Setup; select the saved creator profile before changing creator-specific visual settings.
7. Press **Start capture**. Live capture uses at least a five-minute processing chunk. Follow the actual engine status and progress.
8. Press **Stop capture** when finished and allow active processing to complete.
9. Open **Clip Library**. Inspect the video, crop, captions, title, and description. Approve or correct any metadata marked for review.
10. If you want to publish, connect Zernio in **Publisher**, enable the desired accounts, and use the clip's **Post** or **Schedule** action. Auto-posting is optional and must be enabled in the app.

For a full walkthrough, see the [User Guide](docs/USER_GUIDE.md).

## Framing, captions, and output

Each creator can have its own facecam/gameplay regions, video layout, output ratio, and caption appearance. Load a source-frame preview in Live Studio, move and resize the facecam/gameplay regions manually, then save the creator setup. Supported output ratios include **9:16**, **16:9**, **1:1**, and **4:5**.

Caption controls include subtitle mode/style, font, colour, position, animation, creator credit, and tag. The profanity filter can mask or beep the detected word according to the configured mode. Rendered captions are part of the output video; changing the application UI font does not change caption typography.

## Publishing: what is supported

StreamSnip AI uses your own Zernio integration for social publishing. The current integration supports:

- Facebook
- Instagram
- YouTube

**TikTok is not a supported destination in the current Zernio integration.** Do not assume that connecting a Zernio account enables every platform.

You can publish a ready clip immediately with **Post**, schedule it with **Schedule**, or use **Auto schedule** for the ready queue. Scheduled times start from internet time read from two independent HTTPS Date headers (Cloudflare and Google), then add the configured queue interval. The result is sent to Zernio as local wall time with the device's IANA regional timezone (for example, `Asia/Dhaka`). If only one time source responds, it is used; if neither responds or both differ by more than five seconds, scheduling stops with an error rather than silently using an inaccurate PC clock. All selected accounts for one clip receive the same instant; a safe retry preserves the original time and timezone. Keep Windows regional settings correct. Optional auto-posting can submit eligible clips after processing when enabled. Review-marked clips are blocked until their metadata is approved.

A clip moves to **Scheduled** only after Zernio confirms that a destination accepted the scheduled post. Completed posts are shown with **Posted** status. Failed or pending submissions are not reported as successful. Account availability, upload limits, API quotas, and delivery errors are controlled by Zernio and the destination platforms. Zernio and the connected platforms control account availability and quotas. Different API keys may still belong to the same Zernio workspace and share its usage allowance.

Always inspect the video, title, description, and destination before publishing. A successful API submission does not guarantee reach or engagement.

## Where your files are stored

The installed app stores its data under:

```text
%LOCALAPPDATA%\StreamSnip AI\
```

| Folder/file | Contents |
| --- | --- |
| `Library\out\` | All rendered clips and their metadata sidecars |
| `Library\src\` | Live source recordings and capture chunks |
| `models\` | Downloaded speech and model assets |
| `settings.json` | General engine settings |
| `ai_settings.json` | AI provider preferences (credentials are protected separately) |
| `custom_words.txt` | Local Hook Words phrases |
| `zernio.json` / `publishing.json` | Publishing configuration |
| `setup.log` / `streamsnip.log` | Installer and engine diagnostics |

All rendered clips use the shared `Library\out` folder; all live source recordings use the shared `Library\src` folder. Creator profiles are settings records, not media folders. The app provides folder controls for both shared locations; Settings also exposes the source-recordings folder and the option to delete temporary live chunks after processing. A VOD selected from another location is processed in place and is not moved automatically.

When temporary-live-chunk cleanup is enabled, completed Streamlink `seg_*.ts` chunks are eligible for deletion after processing, including chunks where no moment meets the score threshold. Each selected moment is rendered up to three times; after the third failure the queue continues. Interrupted processing, user-selected VOD files, and non-Streamlink `.ts` files are preserved. Back up any source you need to retain. Use the app's shared-folder controls rather than relying on a creator-specific media path.

## Privacy and security

| Work | Processing location |
| --- | --- |
| Stream capture and local video handling | Your Windows PC |
| Faster-Whisper transcription | Your Windows PC |
| Manual facecam/game framing and FFmpeg rendering | Your Windows PC |
| Hook Words processing | Your Windows PC |
| Ollama analysis | Your configured local Ollama service |
| Gemini, OpenAI, Anthropic, or other hosted AI | Transcript text is sent to the provider for the task you invoke |
| Social publishing | Selected media and post details are sent to Zernio and the destination platform |

The local FastAPI engine binds to loopback and uses a per-process session token for state-changing requests. **Do not expose the local engine API to an untrusted network or the public internet.** Never commit API keys, social tokens, cookies, private source URLs, or local browser profiles. Review the privacy and retention policies of any hosted AI or publishing provider you connect.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Engine is offline | Wait for startup; use runtime repair or rerun the latest installer and choose Repair. Check `%LOCALAPPDATA%\StreamSnip AI\setup.log` and `streamsnip.log`. |
| Audio is ahead of the streamer | Install 4.3.15 or newer. Rendering now preserves video timestamps, avoids forced 30 fps re-timestamping, and delays early audio samples using the source segment timing. |
| Facecam/game framing looks wrong | In Live Studio's Framing tab, load a source-frame preview, move or resize the facecam and gameplay regions, and save the creator setup. |
| Source preview is blank | Confirm the Twitch/YouTube source is supported and accessible, or check that the local file opens in a media player. Preview is only a still frame. |
| No clips are produced | Allow a complete five-minute minimum chunk; check speech/transcription, provider test, score threshold (80 by default), and Activity. A segment can legitimately produce no clips if no candidate meets the threshold. |
| AI provider fails | Check the API key, model access, endpoint, quota, and provider status. For Ollama, confirm the service is running and the selected model is installed. |
| Metadata needs review | Open the clip in Clip Library, inspect its transcript/video, and use the metadata review/edit/retry controls. Do not publish until the title and description are approved. |
| Transcription is slow | Try a smaller Faster-Whisper model, verify model downloads, and check available RAM, VRAM, and disk space. |
| Publishing fails | Refresh Zernio accounts, confirm the destination is enabled, inspect Activity, and check provider quotas and platform requirements. |
| A file cannot be deleted | Close any player or process holding the file and wait for active rendering/recording to stop before retrying. |

## Build from source

### Prerequisites

- Windows 10/11 x64
- Python 3.10 or newer
- Node.js 22 with npm
- Inno Setup 6
- FFmpeg on `PATH` when running the Python application directly from source; the packaged installer provisions its own FFmpeg runtime

### Build and test

A source checkout must build the dashboard before launching the local Python app; otherwise `/` and `/dashboard` intentionally return a 503 explaining that the frontend is not built. The installer workflow builds this frontend automatically.

```powershell
git clone https://github.com/sifat-jaman-13/stream-clip-ai.git
cd stream-clip-ai

python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,live]"

cd dashboard
npm ci
npm test
npm run lint
npm run build
cd ..

python -m pytest -q
.\build_installer.ps1
```

The installer build compiles the React/Vite interface, packages the pywebview desktop shell with PyInstaller, and creates `dist\installer\StreamSnipAI-Setup.exe` plus its SHA-256 sidecar. The packaged application uses the same React interface as the development build.

## Project links

- [Project website](https://ai.unholyzero.tech/)
- [Latest release and installer](https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest)
- [Complete user guide](docs/USER_GUIDE.md)
- [Product overview](PRODUCT.md)
- [Design system](DESIGN.md)
- [Release history](CHANGELOG.md)
- [Versioning and release policy](docs/VERSIONING.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Third-party notices](licenses/third-party/)
- [Report a bug or request a feature](https://github.com/sifat-jaman-13/stream-clip-ai/issues)

## Licence

The project source is under the custom [Proprietary Non-Commercial Use Licence](LICENSE). It is **not** an OSI-approved open-source licence. Commercial use and public redistribution are not granted by this licence. Obtain written permission from the applicable rights holders before either.
