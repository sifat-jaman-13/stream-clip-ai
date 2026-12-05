# StreamSnip AI User Guide

This guide covers installation, first capture, creator monitoring, clip review, publishing, settings, storage, and troubleshooting.

## What StreamSnip AI does

StreamSnip AI is a **native Windows creator studio** for turning supported Twitch and YouTube live streams, recorded VODs, and local videos into short-form clips. It connects capture, creator monitoring, local transcription, AI-assisted highlight selection, manual facecam/game framing, animated captions, clip review, post metadata, and controlled publishing. Live Studio keeps creator/session-specific setup together: Capture, Framing, and Captions. The separate AI Setup section owns the app-wide AI provider and transcription engine for every creator and local video.

The installed desktop app uses FastAPI + React/TypeScript + pywebview. FastAPI is the single local backend, React/Vite is the single application interface, and pywebview hosts that same React build in a Windows window using WebView2. Media work stays in Python with Streamlink, FFmpeg, Faster-Whisper, and the AI provider you configure.

**Important:** opening Live Studio does not start recording. You choose a source, configure the session, and press **Start capture** yourself. Publishing is manual unless you explicitly enable optional auto-posting; clips marked for metadata review remain blocked until approved.

## Screenshots

Screenshots below show the React Creator Studio interface.

<p align="center">
  <img src="assets/product/dashboard.png" width="100%" alt="StreamSnip AI Studio dashboard with session metrics, capture status, creator activity, and recent clips">
</p>

<details>
  <summary><strong>View the other workspaces</strong></summary>
  <br>
  <table>
    <tr>
      <td width="50%">
        <p align="center"><strong>Live Studio</strong></p>
        <img src="assets/product/live-studio.png" width="100%" alt="StreamSnip AI Live Studio with saved creator selection, capture settings, and session status">
      </td>
      <td width="50%">
        <p align="center"><strong>Creator monitoring</strong></p>
        <img src="assets/product/creator-monitoring.png" width="100%" alt="StreamSnip AI Creators workspace showing monitoring status, VOD inbox, clip counts, and actions">
      </td>
    </tr>
    <tr>
      <td width="50%">
        <p align="center"><strong>Clip Library</strong></p>
        <img src="assets/product/clip-library.png" width="100%" alt="StreamSnip AI Clip Library in Studio Dark with portrait-first clip cards, inline video preview, selection, and quick actions">
      </td>
      <td width="50%">
        <p align="center"><strong>Publisher</strong></p>
        <img src="assets/product/publishing.png" width="100%" alt="StreamSnip AI Publisher with Zernio connections, selected clip panel, and publishing controls">
      </td>
    </tr>
  </table>
</details>

## Install StreamSnip AI

### Requirements

- Windows 10 or Windows 11, 64-bit.
- Internet access during setup if the installer needs to download or repair runtime packages, FFmpeg components, or speech-model files.
- Free disk space for recordings, source videos, generated clips, and downloaded transcription models. Video files and AI models can be large.

You do **not** need to install Python or FFmpeg globally before using the packaged app. The installer prepares an isolated application runtime and does not replace system Python or change the global `PATH`.

### Download and verify

1. Open [the latest GitHub release](https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest).
2. Download `StreamSnipAI-Setup.exe` and its matching `.sha256` file into the same folder.
3. Open PowerShell in that folder and run:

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

The installer is currently unsigned, so Windows SmartScreen may show a publisher warning. Only continue if you downloaded the installer from this project's official GitHub release and the SHA-256 verification succeeded.

### What setup does

Setup prepares the native desktop app and its isolated local engine. It checks for compatible runtime components and required packages, reuses compatible components, and installs or repairs missing items. It can reuse a compatible 64-bit Python installation, including **Python 3.15**. On Python 3.15, setup uses the compatible Faster-Whisper installation path and treats ONNX Runtime/VAD as optional when a compatible wheel is unavailable. If no installed Python passes the dependency checks, setup installs a private Python 3.14.10 runtime for the app. During installer speech-model bootstrap, StreamSnip disables Hugging Face Xet transfers for that download operation and uses standard HTTPS; it restores any pre-existing `HF_HUB_DISABLE_XET` value afterward. Model integrity checks remain active, and missing or incomplete model files are not accepted as successful downloads. Speech-model downloads may also be deferred until you first select or use a model. Setup diagnostics are written to:

```
%LOCALAPPDATA%\StreamSnip AI\setup.log
```

A Hugging Face token is optional. It may help with gated or rate-limited model downloads, but it is not an AI highlight-provider key.

## Launching and closing the desktop app

- Launch **StreamSnip AI** from the Start menu or desktop shortcut. The app opens one native window; launching it again focuses the existing window instead of creating a second instance.
- The native window embeds the local React studio in WebView2. It does not open a separate Edge/Chrome browser for the desktop workflow.
- Saved creators, clips, connected publishing accounts, and schedules stay in `%LOCALAPPDATA%\StreamSnip AI\Library`. The desktop shell and its local engine use this same Library; a restart does not create a fresh workspace.
- Close the app with **Quit** or the Windows **X**. Quit closes directly without a blocking confirmation; both Quit and X request backend shutdown asynchronously. The native shell exits when the backend stops and has a bounded process-tree stop if cleanup stalls. The JavaScript bridge exposes only the close action, not the shell controller. Avoid launching `autoclip.py` separately while the desktop app is running.
- If startup or shutdown fails, check `%LOCALAPPDATA%\StreamSnip AI\desktop-shell.log` and `Library\streamsnip.log` before attempting a repair.

## First launch: make your first clip

This is the recommended first-time workflow. Each step is performed in the native Windows app.

### 1. Check the Dashboard

Open **Dashboard** and confirm the local engine is connected and ready. The Dashboard aggregates independent Live Studio creator workers as well as the original single-source workflow. While a creator capture is active, its Capture status card shows the creator's live status, elapsed time, and in-session clips/chunks; multiple active sources are combined instead of incorrectly showing an idle session. Active creators are moved to the top of the Creator activity preview, ahead of idle saved profiles, so they remain visible even when more than five creators are configured. Switching workspaces returns the page to the top so its heading and summary cards are visible. The Dashboard also shows recent clips and engine events.

If the engine is offline, use the runtime repair option in the app or rerun the latest installer and choose Repair. Do not start a capture while the engine is unavailable.

### 2. Choose a source in Live Studio

Open **Live Studio**.

- Set **Source type** to **Live stream** to capture saved Twitch or YouTube creator profiles.
- Check every creator you want to capture. Live Studio can run up to **10 independent live captures at the same time**.
- Use **Configure** beside a creator to load that profile's framing and caption settings. Custom setup is optional: a profile without saved visual changes starts with the built-in framing and caption defaults.
- Press **Start selected** to start all checked, ready sources. **Stop selected** stops only the checked active sources; other captures keep running.
- Choose **Video / Twitch VOD** to paste a public Twitch VOD URL (`https://www.twitch.tv/videos/VIDEO_ID`) or use **Browse** to select a local video file. Press **Start processing** below the source panel. Twitch VODs are downloaded with Streamlink into `Library/src/twitch-vods` before entering the existing VOD pipeline; local files are processed in place.
- Use **Preview source frame** to verify a source before starting it.

Each saved creator runs in its own capture worker and retains its own framing, layout, and caption appearance. AI provider and transcription settings stay shared across all sources. The preview is a still-frame check; it does not start capture. Supported local video extensions in the file picker include MP4, MKV, MOV, WEBM, AVI, and TS. Twitch VOD links must use the canonical `/videos/VIDEO_ID` URL on `twitch.tv`; the VOD must be public and available to Streamlink.

Long downloaded Twitch VODs and local VODs are split into temporary stream-copy MKV checkpoints using the configured 5-15 minute chunk length. Each closed chunk is transcribed, analyzed, and rendered before the next checkpoint is committed. If a later chunk fails or processing is stopped, clips already completed remain in the Library. Temporary chunks are cleaned up, and the original VOD is never moved, deleted, or re-encoded.

### 3. Configure Capture

In Live Studio, open the **Capture** tab. These settings apply to the next capture; they do not change clips already rendered.

| Setting | What it controls |
| --- | --- |
| Capture chunk length | Length of each recording segment, in minutes |
| Seconds before highlight | Source footage retained before a detected moment |
| Seconds after highlight | Source footage retained after a detected moment |
| Minimum highlight score | Threshold used to filter candidate moments |
| Capture bitrate | Recording bitrate in Kbps; higher values use more disk space |
| Maximum clips per chunk | Limit on clips generated from each chunk |

The current UI accepts chunk lengths of 5–15 minutes (5 minutes minimum), pre/post highlight windows of 3-90 seconds, highlight scores of 0-100, capture bitrates of 8,000-50,000 Kbps, and 0-10 clips per chunk. The default chunk length is 5 minutes and the default minimum highlight score is 80.

### 4. Configure the AI provider

Open **AI Setup > AI provider**. One application-wide provider/model is shared by every creator and local video; it analyzes transcript windows, scores candidate highlights, and generates clip titles and descriptions.

| Provider | Setup |
| --- | --- |
| Google Gemini | Enter the model ID and Google AI Studio API key |
| Ollama | Enter the local Ollama server URL (default `http://127.0.0.1:11434`) and an installed model name |
| OpenAI / ChatGPT API | Enter API base URL, model ID, and API key |
| Anthropic / Claude API | Enter API base URL, Claude model ID, and API key |
| Custom OpenAI-compatible API | Enter the compatible base URL and model; a key may be left blank for a local endpoint |

For hosted providers, create an API key with the provider and make sure your account has access to the selected model and available quota. API billing and limits are set by the provider, not StreamSnip AI.

Use **Test provider** to check the current configuration, then **Save AI settings**. Credentials are entered into password fields; leave the key field empty when keeping an already saved key. Ollama runs locally and does not require a hosted AI key, but the Ollama service and selected model must be installed and running.

The model returns a 0–100 score using hook, cold-viewer clarity, entertainment, payoff, and social potential. The default minimum is 80. Scoring uses transcript text rather than video frames, so it cannot verify gameplay visuals or facial reactions. The selected score and editorial reason are passed into title/description generation; copy that cannot pass validation is held for manual review.

### 5. Configure Transcription

Open **AI Setup > Transcription**. Transcription settings are shared by every creator and local video.

- Choose a Faster-Whisper model. Larger models can improve recognition but usually require more RAM, VRAM, and processing time.
- Set the transcription language to `auto` or a 2-3 letter Whisper language code such as `en`, `bn`, `hi`, or `ur`. Custom-command transcribers may use locale tags such as `en-US`.
- Choose CPU threads for CPU transcription. Compatible NVIDIA CUDA acceleration is preferred when it works; if CUDA initialization or transcription fails, Faster-Whisper retries on CPU INT8.

Faster-Whisper transcription and media processing run locally. The first run may download model files, so allow time and disk space. Long VODs are processed in temporary checkpoints to limit the audio decode size and retain completed clips after a later failure.

### 6. Configure creator-specific framing and captions

When **Live stream** is selected, choose a profile from **Saved creators** and use its **Configure** action before changing the creator's visual setup. Live Studio loads that channel's saved framing and caption profile automatically. Selecting the same channel again later restores the previous setup; equivalent Twitch/YouTube URL forms resolve to the saved creator instead of creating a new configuration.

Open **Framing** to configure the selected creator:

1. Set that creator's **Video layout** and **Output format** at the top of the tab. Each creator can use a different layout and ratio: 9:16 portrait, 16:9 landscape, 1:1 square, or 4:5.
2. Choose a live stream or use **Browse video** to load a local VOD, then press **Load source frame**.
3. In the source-frame editor, drag the **pink facecam region** and **cyan gameplay region** into position, then resize them with their corner handles.
4. Press **Save framing** or **Save creator setup** when the placement looks right.

Open **Captions** to set that creator's subtitle mode/style, font, colors, position, creator credit, and creator tag.

**Shared defaults are separate from creator profiles:** the AI provider/model, Faster-Whisper model and language, clipping thresholds, and profanity filter apply across creators and local videos. Creator profiles store visual framing and caption appearance only. Until custom Framing and Captions are saved, the profile can still capture using the built-in visual defaults.

Framing is manual: the source-frame preview lets you place and resize the facecam and gameplay regions directly. The saved per-creator coordinates are used by the FFmpeg layout renderer; review an output preview before processing a long recording.

### 7. Start and stop capture

After selecting the source, you can start immediately with the built-in visual defaults or save custom creator framing/captions first:

1. Press **Start capture** in Live Studio.
2. Watch the real engine status and progress in Live Studio or Dashboard.
3. The engine records or processes the source, transcribes speech, analyzes candidate moments, and renders clips as the workflow progresses.
4. Press **Stop capture** when you are finished.

A graceful stop requests that active work finish safely. Do not force-close the app while it is writing a recording or rendering a clip. For a live source that is offline, the capture engine may wait and reconnect when the stream becomes available.

### 8. Review the output

Open **Clip Library** and select a rendered clip.

- Preview the MP4 and check the crop, captions, and timing.
- Review the generated title, description, and tags.
- Correct metadata before publishing.
- Use the clip's file or folder actions to locate the saved media.

Each generated clip has an MP4 and a matching TXT metadata sidecar. AI-selected moments are suggestions; they are not a promise of views, engagement, or virality.

## Creator monitoring

Use **Creators** to add and manage saved Twitch/YouTube profiles. Use **Live Studio** when you want to configure and run several of those sources together.

1. Select **Add creator**.
2. Enter a creator name and a Twitch or YouTube channel URL.
3. Confirm the detected handle/name and save the profile.
4. Open **Live Studio**, check the profiles you want, and press **Start selected**. You can also start or stop one profile from the Creators page.

Live Studio runs up to 10 independent creator captures at once. Every capture keeps that profile's saved framing, layout/aspect ratio, and caption appearance; AI and transcription settings remain application-wide. Creator profiles do not own media folders: live source recordings and capture chunks are stored in the shared Library/src folder, and rendered clips are stored in Library/out. A VOD file selected from another location is processed from that location and is not moved automatically. Twitch VOD downloads are stored under the shared Library/src/twitch-vods folder and preserved as source recordings. Removing a creator profile removes its settings record only; existing recordings and clips are kept.

## Clip Library and Scheduled

**Clip Library** is for generated clips that are ready for review. It uses a responsive, portrait-first card grid rather than the older compact row list. Each card shows the video preview, title, creator/source, date, file size, and available status. On desktop, hover a card to play a muted preview; select the play control or card preview to open the larger player and its post-copy and metadata panel.

Use each card's actions to copy the title and description, download the MP4, open the shared output folder, edit the title or description, or delete that clip. **Post** submits a post-ready clip through Zernio immediately; **Schedule** opens the scheduling flow. Clips marked for metadata review cannot be posted until their title/description is approved. Select multiple cards to use the bulk actions. The large preview also provides the video, post copy, download, and metadata-edit controls.

**Scheduled** is the combined publishing-history view. Clips accepted by Zernio for future publishing appear with a **Scheduled** status; clips that have already been published appear with a **Posted** status. A clip leaves Clip Library only after Zernio confirms at least one destination. Failed requests are not marked as scheduled or posted.

Use **Auto schedule** at the top of Clip Library to submit every ready clip to the enabled Zernio accounts. StreamSnip spaces the posts using the saved interval in Publisher. When that interval is zero, Auto schedule uses a five-minute spacing. Each scheduled instant starts from current internet time read from independent HTTPS Date headers (Cloudflare and Google), plus that clip's queue delay, then goes to Zernio as local wall time with the device's IANA regional timezone (for example, `Asia/Dhaka`). If only one source responds, StreamSnip uses it; if neither responds or the two disagree by more than five seconds, it stops scheduling rather than falling back to an inaccurate PC clock. All selected Zernio accounts for one clip receive the same instant, and retries keep the original schedule. Keep the PC's regional timezone correct. You can review the destination result in Activity.

When temporary-live-chunk cleanup is enabled, a Streamlink seg_*.ts chunk is deleted only after at least one non-empty MP4 has been verified as rendered. If no moment meets the AI selection requirements or all renders fail, the source chunk stays in Library/src for retry. User-selected VOD files and non-Streamlink .ts files are preserved. Back up any source you need before processing.

## Publisher and Zernio

Publishing is optional and requires your own Zernio API access and supported social account access.

1. Open **Publisher**.
2. Connect your Zernio API key in Publisher, then save and verify the connection to discover the accounts available to that workspace.
3. Select **Save & verify** or **Save all connections** to check the keys and discover connected accounts.
4. Enable posting for the accounts you want to use. Refresh accounts after changing the connected accounts at Zernio.
5. Return to Clip Library and use **Post** for immediate publishing or **Auto schedule** for the full ready queue.
6. Check the destination result in the app and Activity.

The current Zernio integration supports **Facebook, Instagram, and YouTube**. **TikTok is not a supported destination in the current Zernio integration.** Account availability, upload limits, API quotas, and posting errors are controlled by Zernio and the connected platforms. Multiple API keys may still belong to the same Zernio workspace and share its usage allowance

StreamSnip AI records a destination as scheduled or published only after Zernio confirms the corresponding state. Review every clip, title, description, and destination before submitting.

## Other workspaces

| Workspace | What it is for |
| --- | --- |
| Dashboard | Session state, processing rundown, recent clips, creator activity, and engine events |
| Live Studio | Multi-select up to 10 saved live sources, start/stop selected captures, and optionally customize per-creator framing and captions; defaults work without setup |
| Creators | Add and manage saved live-source profiles, start/stop individual captures, and manage recorded-VOD folders |
| Clip Library | Portrait-first cards, inline and expanded previews, metadata editing, quick actions, and bulk review |
| Scheduled | Zernio-confirmed scheduled posts and completed publishing history |
| Hype words | Manage local highlight phrases used by the Hook Words scoring option |
| Publisher | Zernio connection, account discovery, and destination controls |
| AI Setup | One app-wide AI provider/model and one app-wide transcription engine/model/language shared by all creators and local videos. |
| Settings | Workspace appearance, shared media folders, and general application housekeeping. |
| Activity | Engine and workflow event history |
| Help & how-to | In-app quick start and troubleshooting |
| About | App version, architecture, source, and release links |

## Appearance and settings

Studio Dark is the default appearance for new installs. Settings > Appearance offers twelve curated palettes: Studio Dark, Odysseus, Studio Light, GitHub Dark, Nord, Odysseus Paper, Ocean Depths, Forest Night, Solarized Paper, Rose Graphite, Ember Studio, and Slate Studio. Explicit saved theme choices are preserved.

Use the topbar appearance selector or **Settings > Appearance** to choose a theme. Where available, you can set a custom six-digit hex accent and reset it to the active theme's default. The accent changes primary actions and current selections; semantic success, warning, and error colors remain distinct.

In the native app, **Application font** offers JetBrains Mono by default, plus the bundled Manrope and Inter families. The picker also offers Windows/system families including Segoe UI, Aptos, Arial, Tahoma, Verdana, Trebuchet MS, Consolas, Georgia, and Times New Roman. The selected family applies across the entire desktop interface and can be changed at any time. **Application text size** offers Small (13 DIP body), Medium (14 DIP body, default), and Large (16 DIP body). Headings and supporting text scale proportionally. Both settings are saved locally and affect the desktop UI only; rendered video captions keep their separate typography.

Settings are saved locally. AI credentials are managed in **AI Setup > AI provider** and require the explicit **Save AI settings** action. The **Transcription** panel in AI Setup controls the shared Faster-Whisper engine, model, language, and CPU/GPU behaviour. These settings are application-wide and never change when you select another creator.

## Automatic live-source cleanup and render retries

With **Delete temporary live recordings after processing** enabled, StreamSnip removes a temporary Streamlink seg_*.ts chunk once its processing queue finishes:
- A non-empty MP4 clip was successfully rendered.
- No moment met the configured viral-score threshold.
- Selected moments failed rendering and each exhausted 3 attempts; the engine logs the skipped moment and continues to the next one.

A render is attempted up to 3 times per selected moment. After the third failure, that moment is skipped rather than blocking the creator queue. If processing is interrupted before the chunk finishes, its source is kept. VODs and user-selected recordings are not deleted by this live-chunk cleanup. Turning the cleanup setting off retains live source chunks.

## Files, storage, and privacy

The installed app stores its local engine data under:

```
%LOCALAPPDATA%\StreamSnip AI\
```

Common data includes:

| Location | Contents |
| --- | --- |
| `Library\out\` | All rendered clips and their metadata sidecars |
| `Library\src\` | Source recordings and capture chunks |
| `models\` | Downloaded speech and model assets |
| `settings.json` | General engine settings |
| `ai_settings.json` | AI provider configuration |
| `custom_words.txt` | Local Hook Words phrases |
| `zernio.json` / `publishing.json` | Publishing connection and account configuration |
| `streamsnip.log` | Local engine diagnostic log |

Creator profiles are settings records only and do not have media folders. Use the shared-folder Open buttons in Settings to access Library/out and Library/src.

### Where processing happens

| Task | Where the data goes |
| --- | --- |
| Capture, source recordings, local video, FFmpeg rendering, Faster-Whisper, and Hook Words | Your Windows PC |
| Local language-model analysis | Your configured Ollama service |
| Hosted AI analysis | Transcript text is sent to the provider you selected for that task |
| Social publishing | Selected media and post details are sent to Zernio and the destination platform you choose |

You can use local capture, transcription, rendering, Hook Words, and Ollama without a hosted AI API key. Hosted AI services receive transcript text when you choose and invoke them; check their privacy, retention, and billing terms before connecting.

The local FastAPI engine binds to loopback and uses a per-process session token for state-changing requests. **Do not expose the engine API to an untrusted network or the public internet.** Never commit API keys, social tokens, cookies, source URLs containing private access tokens, or local browser profiles.

## Troubleshooting

### The app says the local engine is offline or unavailable

- The native shell starts the local backend and waits for its health endpoint before opening Studio. Give the initial startup check a moment to finish.
- If the status remains unavailable, close StreamSnip AI and check `%LOCALAPPDATA%\StreamSnip AI\desktop-shell.log`, `setup.log`, and `Library\streamsnip.log`.
- Use runtime repair if available; otherwise rerun the latest official installer and choose Repair.
- Do not launch `autoclip.py` or a second StreamSnip process alongside the native app.

### Clip audio is ahead of the streamer

- Update to StreamSnip AI 4.3.15 or newer.
- The renderer now keeps the source video timestamps, avoids forcing a new 30 fps timeline, and applies a measured sample delay when the captured segment's audio packets lead video.
- Do not add a guessed global delay or manually re-encode the clip; render a fresh clip from the source segment after updating.

### Source preview does not show a frame

- Confirm the URL is a supported Twitch or YouTube stream/VOD URL.
- Check that the stream is online and accessible in your region/account.
- For a local file, confirm the file exists and can be opened by a media player.
- Try the preview again after a few seconds. A preview frame does not mean capture has started.

### Capture starts but no clips appear

- Confirm the source contains audio/speech that can be transcribed.
- Check that the AI provider test succeeds and that the selected model is available.
- Lower the minimum highlight score if it is too restrictive.
- Increase the maximum clips per chunk if you intentionally want more candidates.
- Allow transcription, analysis, and rendering to finish; longer VODs can take time.
- Check Activity and the engine log for the actual stage or error.

### Transcription is slow or runs out of memory

- Select a smaller Faster-Whisper model.
- Reduce CPU threads if the system becomes unresponsive.
- Ensure the model has finished downloading.
- Use a compatible NVIDIA GPU when available, or allow CPU processing to complete.
- Keep enough disk space for model files and temporary media.

### AI provider test or analysis fails

- Recheck the provider, model ID, API base URL, and key.
- Confirm the account has model access and remaining quota.
- For Ollama, verify that the local service is running and the model is installed.
- Use **Test provider** before starting another capture.

### Publishing fails

- Refresh the Zernio account list and confirm the target account is enabled.
- Check the destination platform's connection, media requirements, and quota.
- Review the per-destination result and Activity log.
- Do not retry repeatedly if the provider reports a rate limit or a post is still processing.

### A clip is missing or cannot be opened

- Check the output folder and available disk space.
- Wait for the current render to finish before closing the app.
- Check the clip's TXT sidecar and engine log for the source and render details.
- Rendered clips are stored in Library/out; source recordings are stored in Library/src.
- Use the shared-media folder buttons in Settings, or the Creators page Open clips/Open sources actions, to open these folders.
- Creator profiles are channel settings only; media is not stored in creator-specific directories.

## Update, repair, backup, and uninstall

- **Update:** Download the newest installer from [GitHub Releases](https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest) and run it over the existing installation.
- **Repair:** Rerun the latest installer if the native app or isolated runtime is missing or damaged.
- **Backup:** Before reinstalling, moving data, or uninstalling, copy %LOCALAPPDATA%/StreamSnip AI/ and any external model cache you want to keep. The shared media folders are Library/out (clips) and Library/src (source recordings).
- **Uninstall:** Use Windows Installed apps or the app's uninstaller. Read the uninstaller's config-retention prompt carefully and keep a separate backup of recordings and clips.

Do not delete Library/out or Library/src until you have verified that you no longer need their contents. The app no longer creates per-creator media folders.

## Build from source

### Developer prerequisites

- Windows 10/11 x64
- Python 3.10 or newer
- Node.js 22 with npm
- Inno Setup 6
- FFmpeg on PATH when running the Python application directly from source. The packaged installer provisions its own FFmpeg runtime.

### Development setup

```powershell
git clone https://github.com/sifat-jaman-13/stream-clip-ai.git
cd stream-clip-ai

python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,live]"

cd dashboard
npm ci
npm run lint
npm run build
cd ..

.\build_installer.ps1
python -m pytest -q
```

The build script runs React lint and Vite production build, packages the pywebview shell with PyInstaller, compiles the Inno Setup installer, and writes StreamSnipAI-Setup.exe plus its SHA-256 sidecar under dist\installer\.

For contribution rules and project design constraints, read [CONTRIBUTING.md](../CONTRIBUTING.md), [PRODUCT.md](../PRODUCT.md), and [DESIGN.md](../DESIGN.md).

## Known limitations and expectations

- Supported live sources are Twitch and YouTube; local video files and public Twitch VOD URLs can also be processed.
- The current Zernio publishing integration supports Facebook, Instagram, and YouTube; it does not support TikTok.
- Hosted AI requires your own API key, model access, and provider quota. Ollama is the local alternative.
- Highlight selection is probabilistic. Always review the clip and metadata.
- Manual facecam/game framing depends on the saved region coordinates; review an output preview before processing a long recording.
- StreamSnip AI does not promise viral results, views, or engagement.
- Capture and publishing remain explicit user actions.

## Project information

- **Product overview:** [PRODUCT.md](../PRODUCT.md)
- **Design system:** [DESIGN.md](../DESIGN.md)
- **Release history:** [CHANGELOG.md](../CHANGELOG.md)
- **Contributing:** [CONTRIBUTING.md](../CONTRIBUTING.md)
- **Security:** [SECURITY.md](../SECURITY.md)
- **Third-party notices:** [licenses/third-party/](../licenses/third-party/)

### Licence

The project source is under the custom [Proprietary Non-Commercial Use Licence](../LICENSE). It is **not** an OSI-approved open-source licence. Commercial use and public redistribution are not granted by this licence; obtain written permission from the applicable rights holders before either.

### Support

- [Open an issue](https://github.com/sifat-jaman-13/stream-clip-ai/issues)
- [Download releases](https://github.com/sifat-jaman-13/stream-clip-ai/releases)
- [Visit the project website](https://ai.unholyzero.tech/)
