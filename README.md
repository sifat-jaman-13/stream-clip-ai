<div align="center">
  <img src="assets/streamsnipai-banner.svg" width="100%" alt="StreamSnip AI, a native Windows studio for turning live streams into shareable clips">
  <p><strong>Capture the moment. Shape the clip. Review it. Publish when you are ready.</strong></p>
  <p>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest"><img src="https://img.shields.io/github/v/release/sifat-jaman-13/stream-clip-ai?display_name=tag&style=flat-square&label=latest%20release" alt="Latest release"></a>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/sifat-jaman-13/stream-clip-ai/tests.yml?branch=master&style=flat-square&label=tests" alt="Test workflow"></a>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/actions/workflows/build-installer.yml"><img src="https://img.shields.io/github/actions/workflow/status/sifat-jaman-13/stream-clip-ai/build-installer.yml?branch=master&style=flat-square&label=Windows%20installer" alt="Windows installer workflow"></a>
    <img src="https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-2878d0?style=flat-square&logo=windows" alt="Windows 10 and 11">
    <img src="https://img.shields.io/badge/interface-React%20%2B%20pywebview-236b78?style=flat-square" alt="React and pywebview">
    <img src="https://img.shields.io/badge/licence-proprietary%20non--commercial-c47d46?style=flat-square" alt="Proprietary non-commercial licence">
  </p>
  <p>
    <a href="https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest"><strong>Download for Windows</strong></a>
    | <a href="https://sifat-jaman-13.github.io/stream-clip-ai/">Project website</a>
    | <a href="docs/USER_GUIDE.md">Complete user guide</a>
    | <a href="https://github.com/sifat-jaman-13/stream-clip-ai/issues">Report a problem</a>
  </p>
</div>

## What it is

StreamSnip AI is a **native Windows creator studio** for turning supported Twitch and YouTube live streams, recorded VODs, and local videos into short-form clips. It brings capture, creator monitoring, local transcription, AI-assisted highlight selection, facecam-aware framing, animated captions, clip review, metadata, and controlled publishing into one workflow.

The installed desktop app uses FastAPI + React/TypeScript + pywebview. FastAPI is the only local backend, React/Vite is the only application interface, and pywebview opens that same React build in a Windows desktop window using WebView2. Capture, transcription, rendering, and publishing orchestration remain in Python.

**Capture always requires an explicit start.** Publishing is either manual or optional auto-posting when enabled. Clips with metadata awaiting review are held back, and a clip enters Scheduled only after Zernio confirms the scheduled destination.

## See the app

Screenshots below show the React Creator Studio interface.

<p align="center">
  <img src="docs/assets/product/dashboard.png" width="100%" alt="StreamSnip AI Studio dashboard with session metrics, capture status, creator activity, and recent clips">
</p>

<details>
  <summary><strong>View the other workspaces</strong></summary>
  <br>
  <table>
    <tr>
      <td width="50%">
        <p align="center"><strong>Live Studio</strong></p>
        <img src="docs/assets/product/live-studio.png" width="100%" alt="StreamSnip AI Live Studio with saved creator selection, capture settings, and session status">
      </td>
      <td width="50%">
        <p align="center"><strong>Creator monitoring</strong></p>
        <img src="docs/assets/product/creator-monitoring.png" width="100%" alt="StreamSnip AI Creators workspace showing monitoring status, VOD inbox, clip counts, and actions">
      </td>
    </tr>
    <tr>
      <td width="50%">
        <p align="center"><strong>Clip Library</strong></p>
        <img src="docs/assets/product/clip-library.png" width="100%" alt="StreamSnip AI Clip Library in Studio Dark with portrait-first clip cards, inline video preview, selection, and quick actions">
      </td>
      <td width="50%">
        <p align="center"><strong>Publisher</strong></p>
        <img src="docs/assets/product/publishing.png" width="100%" alt="StreamSnip AI Publisher with Zernio connections, selected clip panel, and publishing controls">
      </td>
    </tr>
  </table>
</details>

## Install on Windows

1. Open [GitHub Releases](https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest).
2. Download `StreamSnipAI-Setup.exe` and its matching `.sha256` file into the same folder.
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

4. Run the installer and launch StreamSnip AI from the Start menu or desktop shortcut.

The app supports Windows 10/11 x64. You do not need to install Python or FFmpeg globally; setup prepares an isolated runtime, reuses compatible components, and installs or repairs missing packages. It can reuse a compatible 64-bit Python installation, including **Python 3.15**. On Python 3.15, setup installs Faster-Whisper 1.2.1 through a dedicated compatibility path and omits its optional ONNX Runtime-backed VAD dependency. If no installed Python passes the dependency checks, setup installs a private Python 3.14.10 runtime for the app. Internet access is required when setup needs to download packages or model files.

The installer is currently unsigned, so Windows SmartScreen may show a publisher warning. Only continue if the installer came from the official release and its checksum matches.

## Quick start: first clip

1. **Check Dashboard.** Wait for the local engine to show that it is connected and ready.
2. **Choose a source.** In Live Studio, select Live stream for Twitch/YouTube or Video file / VOD for a local video. Paste the URL or use Browse video.
3. **Preview.** Press Preview source frame to verify the selected source. This is only a still-frame check.
4. **Configure.** Set Capture, Framing, and Captions in Live Studio. In Settings, configure the shared AI provider and Transcriber model before recording.
5. **Start.** Press Start capture. Follow the actual status and progress in Live Studio or Dashboard.
6. **Stop.** Press Stop capture when you are finished. Allow active work to stop gracefully.
7. **Review.** Open Clip Library and browse the portrait-first clip cards. Hover a card for a muted preview, open its large player to inspect the video and post copy, and edit the title or description before posting.
8. **Publish if wanted.** Open Publisher, connect up to five Zernio API keys, and enable the destinations you want. Use **Post** on a clip for immediate publishing or **Auto schedule** to queue every ready clip.

See the [complete user guide](docs/USER_GUIDE.md) for detailed setup, each setting, creator monitoring, publishing, storage, and troubleshooting.

## What to configure before capture

Creator-specific capture, framing, and caption controls live in Live Studio. AI and transcription providers are application-wide settings shared by every creator; they are not configured separately per creator.

| Tab | Main options |
| --- | --- |
| Capture | Live source, 5-15 minute processing chunks (5 minutes minimum), clip duration, before/after context, minimum score, bitrate, and per-chunk clip limit |
| Framing | Per-creator video layout and output ratio, automatic facecam detection, and manual facecam/gameplay regions |
| Captions | Per-creator subtitle mode/style, font, colors, position, creator credit, and tag |
| Application-wide AI | Gemini, Ollama, OpenAI-compatible, or Anthropic provider and model; shared by every creator |
| Application-wide transcription | Faster-Whisper model, language, and CPU/GPU settings; shared by every creator |
| Shared defaults | Clipping thresholds and profanity filtering apply across creators |

### AI providers

- **Gemini, OpenAI, and Claude** are hosted APIs. Use your own API key, model access, and quota.
- **Ollama** runs on the local service you configure and does not require a hosted AI API key.
- **Custom OpenAI-compatible API** can point to a compatible hosted or local endpoint.

The selected AI model analyzes transcript windows, scores candidate moments from 0-100, and supplies the selected score and editorial reason to title/description generation. The default minimum score is 80. The scoring rubric weighs hook, cold-viewer clarity, entertainment, payoff, and social potential; it is transcript-based and cannot verify visual gameplay or facial reactions. Generated titles and descriptions are checked for relevance and grounding. If usable AI metadata cannot be produced, the clip is held for review instead of being treated as ready to publish. Use Test provider, then Save AI settings. Hosted providers receive transcript text for the task you choose; check their privacy and billing terms.

### Transcription and output

Faster-Whisper, FFmpeg rendering, OpenCV/YuNet, and local Hook Words processing run on your PC. Facecam framing uses local multi-frame facecam detection with a supported GPU provider first and CPU only when no compatible GPU is available; review automatic results and adjust the manual framing regions when needed.

Each creator keeps independent facecam/game regions, video layout, output ratio, and caption appearance. Supported ratios are 9:16 portrait, 16:9 landscape, 1:1 square, and 4:5. AI provider, caption/transcription provider, clipping thresholds, and profanity filtering remain shared defaults.

## AI highlight scoring and post metadata

The configured AI provider ranks transcript-based candidate moments on a 0-100 scale. The rubric considers the opening hook, clarity for a viewer without stream context, entertainment, payoff, and likely social interaction. The default selection threshold is **80**; lower-scoring candidates are not rendered as clips. Loudness, profanity, and generic hype are not treated as virality by themselves. Because the scoring request uses transcript text, it cannot independently judge visual gameplay, facial expressions, or on-screen events.

The selected score and editorial reason are passed into the configured AI copywriter to create a clip-specific title and description. Copy is validated and retried when it is too generic or insufficiently grounded. If generation still cannot produce acceptable metadata, the clip is marked for manual review rather than silently receiving placeholder copy or being auto-published.

## Appearance and typography

JetBrains Mono remains the default UI font. The other bundled fonts are Manrope and Inter. The picker also offers Windows/system families including Segoe UI, Aptos, Arial, Tahoma, Verdana, Trebuchet MS, Consolas, Georgia, and Times New Roman. Theme text colors are contrast-corrected so labels remain readable across the available palettes.

## Workspaces

| Workspace | Purpose |
| --- | --- |
| Dashboard | Session status, processing rundown, recent clips, creator activity, and engine events |
| Live Studio | Source selection, capture settings, creator framing, and caption controls |
| Creators | Independent live-channel monitors and creator profiles; VOD files are processed from Live Studio |
| Clip Library | Browse portrait-first cards, preview clips inline or in the large player, edit metadata, copy post copy, download, reveal files, and bulk manage clips |
| Scheduled | Zernio-confirmed scheduled posts and completed publishing history |
| Hype words | Local phrases used by the Hook Words scoring option |
| Publisher | Five Zernio API-key slots, account discovery, and destination controls |
| Settings | Application-wide AI provider, Transcriber model, appearance, and shared Library/out and Library/src folders |
| Activity | Engine and workflow event history |
| Help & how-to | In-app quick start and troubleshooting |
| About | App version, architecture, source, and release links |

## Publishing and supported destinations

Publishing uses your configured Zernio integration. Publisher provides five independent API-key slots. Each slot discovers its Facebook, Instagram, and YouTube destinations, and you can enable the accounts you want to use. Use the per-clip **Post** action for immediate publishing, **Auto schedule** to queue ready clips, or enable optional auto-posting for newly completed eligible clips. Review-marked clips are not eligible until their metadata is approved. Scheduled status is recorded only after Zernio confirms the destination; failed or pending requests remain in Clip Library.

The current integration supports **Facebook, Instagram, and YouTube**. **TikTok is not a supported destination in this integration.** Account availability, upload limits, quotas, and posting errors are controlled by Zernio and the connected platforms. A clip moves to **Scheduled** only after Zernio confirms a future-dated destination. The Scheduled view also retains completed posts with a **Posted** status; pending or failed requests do not move a clip out of Clip Library.

Review every video and its metadata before posting. Highlight scores are suggestions, not guarantees of views or engagement.

## Local files and privacy

The installed app stores its local engine data under:

```
%LOCALAPPDATA%\StreamSnip AI\
```

Rendered clips are stored in the shared Library/out folder; live source recordings and capture chunks are stored in Library/src. VOD files selected elsewhere are processed in place and are not moved automatically. Downloaded models, settings, provider configuration, creator profiles, publishing configuration, and logs remain in local application data. Creator profiles do not create media folders.

- Capture, transcription, facecam detection, rendering, and Hook Words are local.
- Ollama analysis stays on the local service you configure.
- Hosted AI receives transcript text for the task you request.
- Zernio receives selected media and post details when you publish.

The local API binds to loopback and uses a per-process session token for state-changing requests. **Do not expose it to an untrusted network or the public internet.** Never commit API keys, social tokens, cookies, or local browser profiles.

## Troubleshooting

- **Engine offline:** wait for startup; use runtime repair or rerun the latest installer and choose Repair. Check `%LOCALAPPDATA%\StreamSnip AI\setup.log` and `streamsnip.log`.
- **No source preview:** confirm the URL is supported and online, or verify the local file exists and opens in a media player.
- **No clips:** confirm the AI provider test succeeds, check the model/quota, review the minimum score (80 by default), and allow the full minimum five-minute capture chunk to finish. A score below the configured threshold correctly produces no clip.
- **Slow transcription:** try a smaller Faster-Whisper model, ensure it is downloaded, and check available RAM/VRAM and disk space.
- **Publishing failure:** refresh connected accounts, check account enablement and provider quota, and inspect Activity for the destination result.

The [complete user guide](docs/USER_GUIDE.md) has step-by-step recovery instructions and more troubleshooting cases.

## Build from source

**Prerequisites:** Windows 10/11 x64, Python 3.10+, Node.js 22 with npm, and Inno Setup 6. FFmpeg is provisioned by the packaged runtime; have FFmpeg on PATH only when running the Python application directly.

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

.\build_installer.ps1
python -m pytest -q
```

The build script runs React lint and Vite production build, packages the pywebview shell with PyInstaller, compiles the Inno Setup installer, and writes StreamSnipAI-Setup.exe plus its SHA-256 sidecar under dist\installer\. It does not build a second UI or compile a C# desktop shell.

## Project information

- [Complete user guide](docs/USER_GUIDE.md)
- [Product overview](PRODUCT.md)
- [Design system](DESIGN.md)
- [Release history](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)
- [Third-party notices](licenses/third-party/)

### Licence

The project source is under the custom [Proprietary Non-Commercial Use Licence](LICENSE). It is **not** an OSI-approved open-source licence. Commercial use and public redistribution are not granted by this licence; obtain written permission from the applicable rights holders before either.

### Support

- [Open an issue](https://github.com/sifat-jaman-13/stream-clip-ai/issues)
- [Download releases](https://github.com/sifat-jaman-13/stream-clip-ai/releases)
- [Visit the project website](https://sifat-jaman-13.github.io/stream-clip-ai/)
