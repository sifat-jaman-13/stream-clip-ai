import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  Activity, AlertCircle, ArrowRight, ArrowUpRight, BadgeCheck, Check, CheckCircle2,
  ChevronDown, ChevronLeft, ChevronRight, CalendarClock, CircleHelp, Clapperboard, CloudUpload, Copy, Cpu, Download,
  ExternalLink, Eye, FileText, FileVideo, FolderOpen, HardDrive, Info, LayoutDashboard,
  Menu, Palette, Play, Plus, ClipboardPaste, Radio,
  RadioTower, RefreshCw, Search, Send, Settings, ShieldCheck, SlidersHorizontal, Sparkles, Square, Trash2,
  Users, Video, WandSparkles, X, Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { apiDownload, apiGetText, apiPost, notifyApp, readClipboardText } from "./api";
import { useWorkspace, type AppSettings, type Workspace } from "./workspace";
import MultiZernioConnections from "./features/publishing/MultiZernioConnections";
import type { Clip, Creator, LogEntry } from "./types";
import { creatorInitial, quantity } from "./uiText";
import { resolveFocusedCreatorId } from "./liveStudioState";
import { elapsedAtTime, prioritizeDashboardCreators, resolveDashboardCapture } from "./dashboardCapture";
import { resolveThemeId, themes, type ThemeId } from "./theme";
import { creatorTargetKey } from "./creatorTarget";
import "./App.css";

type PageId = "overview" | "live" | "creators" | "ai-setup" | "clips" | "published" | "publishing" | "words" | "activity" | "settings" | "help" | "about";
type FontId = "jetbrains-mono" | "manrope" | "inter" | "segoe-ui" | "aptos" | "arial" | "tahoma" | "verdana" | "trebuchet-ms" | "consolas" | "georgia" | "times-new-roman";

const DEVICE_TIME_ZONE = (() => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "device local timezone";
  } catch {
    return "device local timezone";
  }
})();
type StudioSetupTab = "capture" | "framing" | "captions";
type RecordLike = Record<string, any>;
type ToastDetail = { tone: "success" | "error" | "info"; title: string; message?: string };

const fontOptions: Array<{ id: FontId; name: string; family: string; kind: string }> = [
  { id: "jetbrains-mono", name: "JetBrains Mono", family: '"JetBrains Mono", Consolas, monospace', kind: "Bundled monospace · default" },
  { id: "manrope", name: "Manrope", family: 'Manrope, "Segoe UI", sans-serif', kind: "Bundled sans serif" },
  { id: "inter", name: "Inter", family: 'Inter, "Segoe UI", sans-serif', kind: "Bundled sans serif" },
  { id: "segoe-ui", name: "Segoe UI", family: '"Segoe UI", Arial, sans-serif', kind: "Windows system" },
  { id: "aptos", name: "Aptos", family: 'Aptos, "Segoe UI", sans-serif', kind: "Windows system" },
  { id: "arial", name: "Arial", family: 'Arial, sans-serif', kind: "Windows system" },
  { id: "tahoma", name: "Tahoma", family: 'Tahoma, sans-serif', kind: "Windows system" },
  { id: "verdana", name: "Verdana", family: 'Verdana, sans-serif', kind: "Windows system" },
  { id: "trebuchet-ms", name: "Trebuchet MS", family: '"Trebuchet MS", sans-serif', kind: "Windows system" },
  { id: "consolas", name: "Consolas", family: 'Consolas, "Courier New", monospace', kind: "Windows system" },
  { id: "georgia", name: "Georgia", family: 'Georgia, serif', kind: "Windows system" },
  { id: "times-new-roman", name: "Times New Roman", family: '"Times New Roman", serif', kind: "Windows system" },
];

const fontGroups = [
  { label: "Bundled fonts", items: fontOptions.filter((item) => item.kind.startsWith("Bundled")) },
  { label: "System fonts", items: fontOptions.filter((item) => item.kind === "Windows system") },
];

const pageInfo: Record<PageId, { title: string; description: string }> = {
  overview: { title: "Studio overview", description: "Your capture activity, creator sources, and clips in one place." },
  live: { title: "Live Studio", description: "Choose a source and control capture from your local engine." },
  creators: { title: "Creators", description: "Manage live creator profiles; process source videos from the shared Library/src folder." },
  "ai-setup": { title: "AI Setup", description: "Configure one application-wide AI provider and transcription engine for every creator and video." },
  clips: { title: "Clip library", description: "Review generated clips and edit metadata." },
  published: { title: "Scheduled", description: "Scheduled Zernio posts and completed publishing history." },
  publishing: { title: "Publisher", description: "Manage five Zernio connections and their publishing destinations." },
  words: { title: "Hype words", description: "Tune the phrase list used by the local highlight scorer." },
  activity: { title: "Activity", description: "Recent engine events and actionable processing errors." },
  settings: { title: "Settings", description: "Manage application storage and workspace appearance. Prepare sessions in Live Studio." },
  help: { title: "Help", description: "How the local capture and clip workflow behaves." },
  about: { title: "About StreamSnip AI", description: "Application details and project resources." },
};

const navGroups: Array<{ label: string; items: Array<{ id: PageId; label: string; icon: LucideIcon }> }> = [
  { label: "Capture", items: [
    { id: "overview", label: "Dashboard", icon: LayoutDashboard },
    { id: "live", label: "Live Studio", icon: Radio },
    { id: "creators", label: "Creators", icon: Users },
    { id: "words", label: "Hype words", icon: WandSparkles },
  ] },
  { label: "Library", items: [
    { id: "clips", label: "Clip library", icon: Clapperboard },
    { id: "published", label: "Scheduled", icon: BadgeCheck },
  ] },
  { label: "Publish", items: [
    { id: "publishing", label: "Publisher", icon: CloudUpload },
  ] },
  { label: "System", items: [
    { id: "ai-setup", label: "AI Setup", icon: Sparkles },
    { id: "settings", label: "Settings", icon: Settings },
    { id: "activity", label: "Activity", icon: Activity },
    { id: "help", label: "Help", icon: CircleHelp },
    { id: "about", label: "About", icon: Info },
  ] },
];

const clipUrl = (name: string) => "/clips/" + encodeURIComponent(name);
const num = (value: unknown, fallback = 0) => Number.isFinite(Number(value)) ? Number(value) : fallback;
const count = (value: unknown) => new Intl.NumberFormat().format(num(value));
const duration = (value: number) => {
  const total = Math.max(0, Math.floor(value || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  return hours ? hours + "h " + String(minutes).padStart(2, "0") + "m" : minutes + "m " + String(seconds).padStart(2, "0") + "s";
};
const dateLabel = (value?: number | string | null) => {
  if (value === undefined || value === null || value === "") return "—";
  const numeric = Number(value);
  const date = new Date(Number.isFinite(numeric) ? numeric * 1000 : String(value));
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(date);
};
const sizeLabel = (value?: number) => {
  const mb = num(value);
  return mb >= 1024 ? (mb / 1024).toFixed(1) + " GB" : mb.toFixed(mb < 10 ? 1 : 0) + " MB";
};
const isCreatorCaptureActive = (creator: Creator, workspace: Workspace) => {
  if (creator.capture_active) return true;
  const activeTarget = String(workspace.settings?.target || "");
  return workspace.state.running
    && workspace.state.mode === "live"
    && !!activeTarget
    && creatorTargetKey(activeTarget) === creatorTargetKey(creator.target);
};
const inferCreatorTag = (value: string) => {
  const target = value.trim();
  if (!target) return "";
  let url: URL;
  try {
    url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(target) ? target : "https://" + target);
  } catch {
    return "";
  }
  const host = url.hostname.toLowerCase().replace(/^www\./, "");
  const parts = url.pathname.split("/").filter(Boolean).map((part) => {
    try { return decodeURIComponent(part); } catch { return part; }
  });
  if (host === "clips.twitch.tv") return "";
  if (host === "twitch.tv" || host.endsWith(".twitch.tv")) {
    const handle = parts[0] || "";
    if (["videos", "directory", "search", "clip", "downloads", "settings"].includes(handle.toLowerCase())) return "";
    const clean = handle.replace(/[^a-z0-9_]/gi, "").slice(0, 80);
    return clean ? "@" + clean : "";
  }
  if (host === "youtube.com" || host.endsWith(".youtube.com")) {
    const first = parts[0] || "";
    const handle = first.startsWith("@") ? first.slice(1) : ["c", "user"].includes(first.toLowerCase()) ? parts[1] || "" : "";
    const clean = handle.replace(/[^a-z0-9_.-]/gi, "").slice(0, 80);
    return clean ? "@" + clean : "";
  }
  return "";
};
const isTwitchVodUrl = (value: string) => {
  try {
    const url = new URL(value.trim());
    return url.protocol === "https:"
      && ["twitch.tv", "www.twitch.tv", "m.twitch.tv"].includes(url.hostname.toLowerCase())
      && /^\/videos\/\d+\/?$/.test(url.pathname)
      && (!url.port || url.port === "443")
      && !url.username && !url.password && !url.hash;
  } catch {
    return false;
  }
};
const phaseLabel = (phase: string) => ({
  idle: "Idle", offline: "Offline", waiting: "Connecting", recording: "Recording", stopping: "Stopping",
  transcribing: "Transcribing", analyzing: "Finding highlights", rendering: "Rendering clips",
  queued: "Queued", done: "Complete", error: "Error",
} as Record<string, string>)[phase] || (phase ? phase.replace(/[_-]/g, " ") : "Idle");
const initialTheme = (): ThemeId => {
  try {
    return resolveThemeId(localStorage.getItem("streamsnip.theme"));
  } catch {
    return "studio-dark";
  }
};
const initialAccent = (): string => {
  try {
    const saved = localStorage.getItem("streamsnip.accent") || "";
    return /^#[0-9a-f]{6}$/i.test(saved) ? saved : "";
  } catch { /* Local storage may be disabled. */ }
  return "";
};
const initialFont = (): FontId => {
  try {
    const saved = localStorage.getItem("streamsnip.font") || "";
    const isSupported = fontOptions.some((item) => item.id === saved);
    if (!isSupported) {
      localStorage.setItem("streamsnip.font", "jetbrains-mono");
      localStorage.setItem("streamsnip.font-version", "9");
      return "jetbrains-mono";
    }
    // Version changes must never overwrite a still-supported user preference.
    localStorage.setItem("streamsnip.font-version", "9");
    return saved as FontId;
  } catch { /* Local storage may be disabled. */ }
  return "jetbrains-mono";
};
function rgbFromHex(value: string): [number, number, number] {
  const hex = value.trim().replace(/^#/, "");
  // Production CSS minifiers shorten colors such as #FFFFFF to #fff.
  if (/^[0-9a-f]{3}$/i.test(hex)) {
    return hex.split("").map((channel) => parseInt(channel + channel, 16)) as [number, number, number];
  }
  if (!/^[0-9a-f]{6}$/i.test(hex)) return [0, 0, 0];
  return [0, 2, 4].map((offset) => parseInt(hex.slice(offset, offset + 2), 16)) as [number, number, number];
}
function relativeLuminance(value: string): number {
  const channels = rgbFromHex(value).map((channel) => {
    const normalized = channel / 255;
    return normalized <= 0.04045 ? normalized / 12.92 : Math.pow((normalized + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}
function contrastRatio(foreground: string, background: string): number {
  const a = relativeLuminance(foreground);
  const b = relativeLuminance(background);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}
function blendHex(target: string, foreground: string, amount: number): string {
  const a = rgbFromHex(target);
  const b = rgbFromHex(foreground);
  return "#" + a.map((channel, index) => Math.round(channel * amount + b[index] * (1 - amount)).toString(16).padStart(2, "0")).join("");
}
function ensureContrastAcross(foreground: string, backgrounds: string[], minimum: number): string {
  const worst = (candidate: string) => Math.min(...backgrounds.map((background) => contrastRatio(candidate, background)));
  if (worst(foreground) >= minimum) return foreground;
  const target = worst("#FFFFFF") >= worst("#000000") ? "#FFFFFF" : "#000000";
  for (let step = 1; step <= 100; step += 1) {
    const candidate = blendHex(target, foreground, step / 100);
    if (worst(candidate) >= minimum) return candidate;
  }
  return target;
}

const toneFor = (phase: string, running = false): "neutral" | "success" | "warning" | "danger" | "live" => {
  if (phase === "error") return "danger";
  if (["waiting", "stopping", "transcribing", "analyzing", "rendering"].includes(phase)) return "warning";
  return running || phase === "recording" ? "live" : "neutral";
};

export default function App() {
  const workspace = useWorkspace();
  const [page, setPage] = useState<PageId>("overview");
  const [theme, setTheme] = useState<ThemeId>(initialTheme);
  const [customAccent, setCustomAccent] = useState<string>(initialAccent);
  const [font, setFont] = useState<FontId>(initialFont);
  const [preferredCreatorId, setPreferredCreatorId] = useState("");
  const [themeOpen, setThemeOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [globalSearch, setGlobalSearch] = useState("");
  const [clipSearch, setClipSearch] = useState("");
  const [selectedClip, setSelectedClip] = useState<Clip | null>(null);
  const [publishClip, setPublishClip] = useState<Clip | null>(null);
  const [bulkNames, setBulkNames] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const [quitting, setQuitting] = useState(false);
  const [toast, setToast] = useState<ToastDetail | null>(null);
  const themeControlRef = useRef<HTMLDivElement | null>(null);
  const globalSearchRef = useRef<HTMLInputElement | null>(null);
  const pageContentRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    pageContentRef.current?.scrollTo({ top: 0, left: 0, behavior: "auto" });
  }, [page]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("streamsnip.theme", theme); } catch { /* Local storage may be disabled. */ }
  }, [theme]);

  useEffect(() => {
    const root = document.documentElement;
    const inline = root.style;
    const tokens = ["--ink", "--body", "--muted", "--quiet", "--sidebar-ink", "--sidebar-body", "--sidebar-muted", "--sidebar-line", "--accent-text", "--sidebar-accent-text", "--sidebar-accent-border", "--success-text", "--warning-text", "--danger-text"];
    tokens.forEach((token) => inline.removeProperty(token));
    const palette = window.getComputedStyle(root);
    const color = (token: string) => palette.getPropertyValue(token).trim();
    const surfaces = ["--app-bg", "--surface", "--surface-soft", "--surface-hover"].map(color);
    const sidebar = [color("--sidebar-bg"), color("--sidebar-surface")];
    const effectiveAccent = /^#[0-9a-f]{6}$/i.test(customAccent) ? customAccent : color("--accent");
    const smallTextFloor = theme === "studio-light" ? 7 : 4.5;
    const corrected: Array<[string, string, string[], number]> = [
      ["--ink", color("--ink"), surfaces, 7],
      ["--body", color("--body"), surfaces, 4.5],
      ["--muted", color("--muted"), surfaces, smallTextFloor],
      ["--quiet", color("--quiet"), surfaces, smallTextFloor],
      ["--sidebar-ink", color("--sidebar-ink"), sidebar, 7],
      ["--sidebar-body", color("--sidebar-body"), sidebar, 4.5],
      ["--sidebar-muted", color("--sidebar-muted"), sidebar, smallTextFloor],
      ["--sidebar-line", color("--sidebar-line"), sidebar, 3],
      ["--sidebar-accent-text", effectiveAccent, sidebar, 4.5],
      ["--sidebar-accent-border", effectiveAccent, sidebar, 3],
      ["--accent-text", effectiveAccent, surfaces, 4.5],
      ["--success-text", color("--success"), surfaces, 4.5],
      ["--warning-text", color("--warning"), surfaces, 4.5],
      ["--danger-text", color("--danger"), surfaces, 4.5],
    ];
    corrected.forEach(([token, value, backgrounds, minimum]) => {
      inline.setProperty(token, ensureContrastAcross(value, backgrounds, minimum));
    });
  }, [theme, customAccent]);

  useEffect(() => {
    const style = document.documentElement.style;
    if (!customAccent) {
      ["--accent", "--accent-hover", "--accent-soft", "--accent-ink"].forEach((token) => style.removeProperty(token));
      try { localStorage.removeItem("streamsnip.accent"); } catch { /* Local storage may be disabled. */ }
      return;
    }
    const hex = customAccent.slice(1);
    const channels = [0, 2, 4].map((offset) => parseInt(hex.slice(offset, offset + 2), 16) / 255);
    const linear = channels.map((channel) => channel <= 0.04045 ? channel / 12.92 : Math.pow((channel + 0.055) / 1.055, 2.4));
    const luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
    const contrastAgainst = (other: number) => (Math.max(luminance, other) + 0.05) / (Math.min(luminance, other) + 0.05);
    const blackContrast = contrastAgainst(0.005605); // #111111
    const whiteContrast = contrastAgainst(1);
    style.setProperty("--accent", customAccent);
    style.setProperty("--accent-hover", "color-mix(in srgb, " + customAccent + " 86%, var(--ink))");
    style.setProperty("--accent-soft", "color-mix(in srgb, " + customAccent + " 14%, var(--surface))");
    style.setProperty("--accent-ink", blackContrast >= whiteContrast ? "#111111" : "#ffffff");
    try { localStorage.setItem("streamsnip.accent", customAccent); } catch { /* Local storage may be disabled. */ }
  }, [customAccent]);

  useEffect(() => {
    const selected = fontOptions.find((item) => item.id === font) || fontOptions[0];
    document.documentElement.style.setProperty("--font-family", selected.family);
    try {
      localStorage.setItem("streamsnip.font", font);
      localStorage.setItem("streamsnip.font-version", "9");
    } catch { /* Local storage may be disabled. */ }
  }, [font]);

  useEffect(() => {
    const listener = (event: Event) => {
      const detail = (event as CustomEvent<ToastDetail>).detail;
      if (detail) setToast(detail);
    };
    window.addEventListener("streamsnip:toast", listener);
    return () => window.removeEventListener("streamsnip:toast", listener);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), toast.tone === "error" ? 5200 : 3300);
    return () => window.clearTimeout(timer);
  }, [toast]);


  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const isEditing = !!target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable);
      if ((event.key === "k" && (event.ctrlKey || event.metaKey)) || (event.key === "/" && !isEditing && !event.ctrlKey && !event.metaKey && !event.altKey)) {
        event.preventDefault();
        globalSearchRef.current?.focus();
        globalSearchRef.current?.select();
      }
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, []);

  useEffect(() => {
    if (!themeOpen) return;
    const close = (event: KeyboardEvent) => { if (event.key === "Escape") setThemeOpen(false); };
    const closeOutside = (event: PointerEvent) => {
      if (themeControlRef.current && !themeControlRef.current.contains(event.target as Node)) {
        setThemeOpen(false);
      }
    };
    window.addEventListener("keydown", close);
    window.addEventListener("pointerdown", closeOutside);
    return () => {
      window.removeEventListener("keydown", close);
      window.removeEventListener("pointerdown", closeOutside);
    };
  }, [themeOpen]);

  const setClipTab = workspace.setClipTab;
  const refreshWorkspace = workspace.refresh;
  const navigate = useCallback((next: PageId) => {
    setPage(next);
    setMobileOpen(false);
    setThemeOpen(false);
    if (next === "clips") setClipTab("clips");
    if (next === "published") setClipTab("scheduled");
  }, [setClipTab]);

  const post = useCallback(async <T,>(key: string, path: string, body: RecordLike = {}): Promise<T | null> => {
    setBusy(key);
    try {
      const result = await apiPost<T>(path, body);
      await refreshWorkspace();
      return result;
    } catch (error) {
      const message = error instanceof Error ? error.message : "The request could not be completed.";
      setToast({
        tone: "error",
        title: "Could not complete " + key.replace(/-/g, " "),
        message,
      });
      return null;
    } finally { setBusy(""); }
  }, [refreshWorkspace]);

  const requestQuit = useCallback(async () => {
    // Quit is an explicit user action: do not open a blocking WebView2 confirm
    // dialog. The native bridge requests graceful backend shutdown immediately.
    if (quitting) return;
    setQuitting(true);
    try {
      // Prefer the native bridge: it requests graceful backend shutdown without
      // relying on a browser fetch or destroying WebView2 from its own callback.
      if (window.pywebview?.api?.close_window) {
        await window.pywebview.api.close_window();
        return;
      }
      await apiPost("/api/quit", {});
      window.close();
    } catch {
      setQuitting(false);
    }
  }, [quitting]);

  const openBulkPublishing = (names: string[]) => {
    setPublishClip(null);
    setBulkNames(names);
    navigate("publishing");
  };
  const handleSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setClipSearch(globalSearch.trim());
    navigate("clips");
  };
  const connected = workspace.connected;
  const running = workspace.state.running;
  const activeCreators = workspace.creators.filter((creator) => creator.running || isCreatorCaptureActive(creator, workspace)).length;
  const title = pageInfo[page].title;
  const selectedTheme = themes.find((item) => item.id === theme) || themes[0];

  return <div className="app-shell">
    <Sidebar page={page} navigate={navigate} connected={connected} running={running} clipTotal={workspace.state.clip_total} activeCreators={activeCreators} mobileOpen={mobileOpen} close={() => setMobileOpen(false)} />
    {mobileOpen ? <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} /> : null}
    <div className="main-shell">
      <header className="topbar">
        <div className="topbar-start">
          <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={19} /></button>
          <div className="breadcrumbs"><span>StreamSnip AI</span><span className="crumb-divider">/</span><strong>{title}</strong></div>
        </div>
        <div className="topbar-tools">
          <form className="global-search" onSubmit={handleSearch}>
            <Search size={16} />
            <input ref={globalSearchRef} aria-label="Search clips" placeholder="Search clips" value={globalSearch} onChange={(event) => setGlobalSearch(event.target.value)} />
            {globalSearch ? <button type="button" className="search-clear-btn" aria-label="Clear global search" onClick={() => setGlobalSearch("")}><X size={13} /></button> : <kbd>/</kbd>}
          </form>
          <EnginePill connected={connected} running={running} stopping={workspace.state.stopping} />
          <div className="theme-control" ref={themeControlRef}>
            <button className="theme-trigger" aria-label={"Appearance: " + selectedTheme.name} aria-expanded={themeOpen} onClick={() => setThemeOpen((value) => !value)}><Palette size={16} /><span>{selectedTheme.name}</span><ChevronDown size={13} /></button>
            {themeOpen ? <div className="theme-popover" role="dialog" aria-label="Workspace appearance">
              <div className="theme-popover-title"><strong>Appearance</strong><span>Saved on this device</span></div>
              {themes.map((item) => <ThemeOption key={item.id} item={item} selected={theme === item.id} select={() => { setTheme(item.id); }} />)}

              <div className="theme-accent-picker">
                <div className="theme-accent-copy">
                  <label htmlFor="workspace-accent">Accent color</label>
                  <small>Customize primary actions and active selections.</small>
                </div>
                <input
                  id="workspace-accent"
                  type="color"
                  aria-label="Choose custom accent color"
                  value={customAccent || selectedTheme.colors[selectedTheme.colors.length - 1]}
                  onChange={(event) => setCustomAccent(event.target.value)}
                />
                <button type="button" className="theme-accent-reset" onClick={() => setCustomAccent("")} disabled={!customAccent}>
                  Reset to theme
                </button>
              </div>
              <div className="theme-font-picker">
                <label htmlFor="workspace-font">Font family</label>
                <select id="workspace-font" value={font} onChange={(event) => setFont(event.target.value as FontId)}>
                  {fontGroups.map((group) => <optgroup key={group.label} label={group.label}>{group.items.map((item) => <option key={item.id} value={item.id}>{item.name}{item.id === "jetbrains-mono" ? " · Default" : ""}</option>)}</optgroup>)}
                </select>
                <small>JetBrains Mono is the default. Choose one of three bundled families or a font installed on Windows.</small>
                <span className="theme-font-preview" style={{ fontFamily: (fontOptions.find((item) => item.id === font) || fontOptions[0]).family }}>StreamSnip AI · Creator Studio</span>
              </div>
            </div> : null}
          </div>
          <button className="icon-button" aria-label="Help" onClick={() => navigate("help")}><CircleHelp size={17} /></button>
          <button className="topbar-quit" onClick={() => void requestQuit()} disabled={quitting}>{quitting ? "Shutting down..." : "Quit"}</button>
        </div>
      </header>

      {workspace.error ? <div className="connection-alert" role="alert"><AlertCircle size={16} /><span>{workspace.error}</span><button onClick={() => void workspace.refresh()}><RefreshCw size={14} />Retry</button></div> : null}

      <main className="page-content" ref={pageContentRef}>
        {page === "overview" ? <OverviewPage workspace={workspace} navigate={navigate} openClip={(clip) => { setSelectedClip(clip); navigate("clips"); }} /> : null}
        {page === "live" ? <LivePage workspace={workspace} busy={busy} post={post} navigate={navigate} preferredCreatorId={preferredCreatorId} /> : null}
        {page === "creators" ? <CreatorsPage workspace={workspace} busy={busy} post={post} navigate={navigate} onCaptureCreator={setPreferredCreatorId} /> : null}
        {page === "ai-setup" ? <AISetupPage workspace={workspace} /> : null}
        {page === "clips" || page === "published" ? <ClipLibraryPage key={page + "|" + workspace.clipOffset} workspace={workspace} published={page === "published"} navigate={navigate} query={clipSearch} setQuery={setClipSearch} selectedClip={selectedClip} setSelectedClip={setSelectedClip} openBulkPublishing={openBulkPublishing} busy={busy} post={post} /> : null}
        {page === "publishing" ? <PublishingPage key={(publishClip?.name || "bulk") + "|" + bulkNames.join(",")} workspace={workspace} clip={publishClip} bulkNames={bulkNames} busy={busy} post={post} openLibrary={() => navigate("clips")} /> : null}
        {page === "words" ? <HypeWordsPage key={workspace.words.text} workspace={workspace} /> : null}
        {page === "activity" ? <ActivityPage workspace={workspace} busy={busy} post={post} /> : null}
        {page === "settings" ? <SettingsPage workspace={workspace} theme={theme} setTheme={setTheme} customAccent={customAccent} setCustomAccent={setCustomAccent} font={font} setFont={setFont} busy={busy} post={post} navigate={navigate} /> : null}
        {page === "help" ? <HelpPage navigate={navigate} /> : null}
        {page === "about" ? <AboutPage /> : null}
      </main>
      <footer className="app-footer"><span>StreamSnip AI</span><i>·</i><span>Capture and rendering stay on this PC.</span><span className="footer-spacer" /><span>{workspace.saving ? "Saving settings…" : workspace.saveError || "Local workspace"}</span></footer>
    </div>
    {toast ? <Toast toast={toast} close={() => setToast(null)} /> : null}
    {quitting ? (
      <div className="shutdown-overlay" role="status" aria-live="polite">
        <div className="shutdown-card">
          <span className="shutdown-icon"><Clapperboard size={22} /></span>
          <strong>Closing StreamSnip AI</strong>
          <p>Stopping active capture and creator monitors. Your finished clips stay safe.</p>
          <div className="shutdown-progress" aria-hidden="true"><span /></div>
          <small>Closing the app window…</small>
        </div>
      </div>
    ) : null}
  </div>;
}

function Sidebar({ page, navigate, connected, running, clipTotal, activeCreators, mobileOpen, close }: {
  page: PageId; navigate: (page: PageId) => void; connected: boolean; running: boolean; clipTotal: number; activeCreators: number; mobileOpen: boolean; close: () => void;
}) {
  return <aside className={"sidebar" + (mobileOpen ? " sidebar-open" : "")}>
    <div className="brand-row">
      <span className="brand-mark"><Clapperboard size={20} /></span>
      <span className="brand-copy"><strong>StreamSnip AI</strong><small>Creator Studio</small></span>
      <button className="icon-button sidebar-close" aria-label="Close navigation" onClick={close}><X size={17} /></button>
    </div>
    <div className="workspace-card"><span className="workspace-avatar">S</span><span className="workspace-copy"><strong>Local workspace</strong><small>On this device</small></span><ChevronDown size={15} /></div>
    <nav className="sidebar-nav" aria-label="Main navigation">
      {navGroups.map((group) => <div className="nav-group" key={group.label}>
        <span className="nav-group-title">{group.label}</span>
        {group.items.map((item) => {
          const Icon = item.icon;
          const badge = item.id === "clips" && clipTotal > 0 ? count(clipTotal) : item.id === "creators" && activeCreators > 0 ? count(activeCreators) : "";
          return <button key={item.id} className={"nav-item" + (page === item.id ? " active" : "")} aria-current={page === item.id ? "page" : undefined} onClick={() => navigate(item.id)}><Icon size={18} /><span>{item.label}</span>{badge ? <b className={"nav-badge" + (item.id === "creators" ? " is-live" : "")}>{badge}</b> : null}</button>;
        })}
      </div>)}
    </nav>
    <div className="sidebar-bottom">
      <div className={"sidebar-engine" + (running ? " engine-running" : "")}><i /><span><strong>{!connected ? "Connecting to engine" : running ? "Capture active" : "Engine connected"}</strong><small>{connected ? "Local processing" : "Waiting for local API"}</small></span><ShieldCheck size={15} /></div>
    </div>
  </aside>;
}

function EnginePill({ connected, running, stopping }: { connected: boolean; running: boolean; stopping: boolean }) {
  const label = !connected ? "Engine unavailable" : stopping ? "Stopping" : running ? "Capture running" : "Engine ready";
  return <span className={"engine-pill" + (!connected ? " is-offline" : running ? " is-running" : "")}><i />{label}</span>;
}
function ThemeOption({ item, selected, select }: { item: typeof themes[number]; selected: boolean; select: () => void }) {
  return <button className={"theme-option" + (selected ? " selected" : "")} onClick={select}>
    <span className="theme-swatches">{item.colors.map((color) => <i key={color} style={{ background: color }} />)}</span>
    <span className="theme-option-copy"><strong>{item.name}</strong><small>{item.description}</small></span>
    {selected ? <Check size={16} /> : null}
  </button>;
}
function PageHeading({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <div className="page-heading"><div><h1>{title}</h1>{description ? <p>{description}</p> : null}</div>{actions ? <div className="page-heading-actions">{actions}</div> : null}</div>;
}
function Panel({ title, description, action, children, className = "" }: { title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={"panel " + className}><div className="panel-heading"><div><h2>{title}</h2>{description ? <p>{description}</p> : null}</div>{action ? <div className="panel-action">{action}</div> : null}</div>{children}</section>;
}
function Button({ children, kind = "secondary", onClick, disabled, size = "normal", type = "button", title }: {
  children: ReactNode; kind?: "primary" | "secondary" | "quiet" | "danger" | "warning"; onClick?: () => void; disabled?: boolean; size?: "normal" | "small"; type?: "button" | "submit"; title?: string;
}) {
  return <button type={type} className={"button button-" + kind + (size === "small" ? " button-small" : "")} onClick={onClick} disabled={disabled} title={title}>{children}</button>;
}
function StatusPill({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "success" | "warning" | "danger" | "live" }) {
  return <span className={"status-pill status-" + tone}><i />{children}</span>;
}
function Field({ label, hint, children, className = "" }: { label: string; hint?: string; children: ReactNode; className?: string }) {
  return <label className={"field " + className}><span className="field-label">{label}</span>{children}{hint ? <small className="field-hint">{hint}</small> : null}</label>;
}
function Toggle({ checked, onChange, label, description }: { checked: boolean; onChange: (value: boolean) => void; label: string; description?: string }) {
  return <label className="toggle-row"><span><strong>{label}</strong>{description ? <small>{description}</small> : null}</span><input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} /><i aria-hidden="true" /></label>;
}
function Stat({ label, value, detail }: { label: string; value: ReactNode; detail?: string }) {
  return <div className="summary-stat"><span>{label}</span><strong>{value}</strong>{detail ? <small>{detail}</small> : null}</div>;
}
function ElapsedTimer({ seconds, running }: { seconds: number; running: boolean }) {
  const [elapsed, setElapsed] = useState(seconds);
  useEffect(() => {
    if (!running) return;
    const startedAt = Date.now() / 1000;
    const timer = window.setInterval(() => {
      setElapsed(elapsedAtTime(seconds, true, startedAt, Date.now() / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [running, seconds]);
  return <>{duration(running ? elapsed : seconds)}</>;
}
function EmptyState({ icon: Icon = FileVideo, title, description, action }: { icon?: LucideIcon; title: string; description: string; action?: ReactNode }) {
  return <div className="empty-state"><span className="empty-icon"><Icon size={22} /></span><strong>{title}</strong><p>{description}</p>{action ? <div>{action}</div> : null}</div>;
}
function Toast({ toast, close }: { toast: ToastDetail; close: () => void }) {
  const Icon = toast.tone === "error" ? AlertCircle : toast.tone === "success" ? CheckCircle2 : Info;
  return <div className={"toast toast-" + toast.tone} role="status"><Icon size={17} /><div><strong>{toast.title}</strong>{toast.message ? <small>{toast.message}</small> : null}</div><button aria-label="Dismiss notification" onClick={close}><X size={15} /></button></div>;
}

function OverviewPage({ workspace, navigate, openClip }: { workspace: Workspace; navigate: (page: PageId) => void; openClip: (clip: Clip) => void }) {
  const state = workspace.state;
  const recent = state.clips.slice(0, 5);
  const creators = prioritizeDashboardCreators(
    workspace.creators,
    (creator) => Boolean(creator.running || creator.capture_stopping || isCreatorCaptureActive(creator, workspace)),
  );
  const active = creators.filter((creator) => creator.running || isCreatorCaptureActive(creator, workspace));
  const [clockNow, setClockNow] = useState(() => Date.now() / 1000);
  const capture = resolveDashboardCapture(state, creators, clockNow);
  useEffect(() => {
    if (!capture.running) return;
    const timer = window.setInterval(() => setClockNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, [capture.running]);
  const hasCreatorClock = creators.some((creator) => creator.running && Number(creator.capture_started_at) > 0);
  const useGlobalSessionTimer = state.running && !hasCreatorClock;
  const captureElapsedSeconds = useGlobalSessionTimer ? state.session.elapsed : capture.elapsed;
  const captureElapsed = useGlobalSessionTimer
    ? <ElapsedTimer key={`${state.session.elapsed}:${state.running}`} seconds={state.session.elapsed} running />
    : captureElapsedSeconds === null ? "Live" : duration(captureElapsedSeconds);
  const captureDetail = capture.running
    ? quantity(capture.creatorCount, "source") + " · " + quantity(capture.clips, "clip") + " · " + quantity(capture.chunks, "chunk")
    : quantity(state.session.clips, "clip") + " · " + quantity(state.session.chunks, "chunk");
  const captureSubtitle = capture.running ? <>
    {capture.subtitle}
    {captureElapsedSeconds === null ? null : <> · {useGlobalSessionTimer
      ? <ElapsedTimer key={`${state.session.elapsed}:${state.running}`} seconds={state.session.elapsed} running />
      : duration(captureElapsedSeconds)}</>}
  </> : capture.subtitle;
  return <div className="page-stack">
    <PageHeading title="Studio overview" description="Monitor sources, review the latest clips, and keep your workflow moving." actions={<Button kind="primary" onClick={() => navigate("live")}><Radio size={16} />Open Live Studio</Button>} />
    <div className="summary-strip">
      <Stat label="Ready to review" value={count(state.clip_total)} detail="Unpublished clips" />
      <Stat label="Scheduled" value={count(state.scheduled_total)} detail="Scheduled and completed Zernio posts" />
      <Stat label="Active creators" value={count(active.length)} detail={quantity(creators.length, "creator") + " configured"} />
      <Stat label="Current session" value={capture.running ? captureElapsed : duration(state.session.elapsed)} detail={captureDetail} />
    </div>
    <div className="overview-grid">
      <div className="overview-main">
        <Panel title="Capture status" description="Your local engine and current source." action={<StatusPill tone={toneFor(capture.phase, capture.running)}>{phaseLabel(capture.phase)}</StatusPill>}>
          <div className="capture-status">
            <span className={"capture-symbol" + (capture.running ? " capture-symbol-live" : "")}><RadioTower size={23} /></span>
            <span className="capture-copy"><strong>{capture.running ? capture.status : "No active capture"}</strong><small>{capture.running ? captureSubtitle : capture.subtitle}</small></span>
            <Button kind="primary" onClick={() => navigate("live")}>{capture.running ? "View session" : "Configure capture"}<ArrowRight size={15} /></Button>
          </div>
          <WorkflowStrip phase={capture.phase} running={capture.running} />
          {capture.running && (state.running || capture.progress > 0) ? <div className="progress-line"><div><span>{capture.status}</span><b>{Math.max(0, Math.min(100, capture.progress))}%</b></div><i><span style={{ width: Math.max(2, Math.min(100, capture.progress)) + "%" }} /></i></div> : null}
        </Panel>
        <Panel title="Recent clips" description="Latest output from your capture and VOD workflows." action={<Button kind="quiet" size="small" onClick={() => navigate("clips")}>Open library<ArrowUpRight size={14} /></Button>}>
          {recent.length ? <div className="recent-clip-list">{recent.map((clip) => <ClipCompact key={clip.name} clip={clip} click={() => openClip(clip)} />)}</div> : <EmptyState icon={Clapperboard} title="No clips yet" description="Generated clips appear here after the engine finds and renders a highlight." action={<Button onClick={() => navigate("live")}>Choose a source</Button>} />}
        </Panel>
      </div>
      <aside className="overview-side">
        <Panel title="Creator activity" description="Live Studio captures and background monitors." action={<Button kind="quiet" size="small" onClick={() => navigate("creators")}>Manage<ArrowUpRight size={14} /></Button>}>
          {creators.length ? <div className="monitor-compact-list">{creators.slice(0, 5).map((creator) => {
            const captureActive = isCreatorCaptureActive(creator, workspace);
            const activeNow = creator.running || captureActive;
            return <div className="monitor-compact-row" key={creator.id}>
              <span className="creator-initial">{creatorInitial(creator.name)}</span>
              <span className="creator-compact-copy"><strong>{creator.name}</strong><small>{captureActive ? "Recording in Live Studio" : creator.status || creator.phase || "Saved source"}</small></span>
              <StatusPill tone={activeNow ? "live" : "neutral"}>{captureActive ? "Recording" : creator.running ? "Capturing" : "Idle"}</StatusPill>
            </div>;
          })}</div> : <EmptyState icon={Users} title="No creator sources" description="Add a channel to capture live streams and manage recorded VODs." action={<Button onClick={() => navigate("creators")}>Add creator</Button>} />}
        </Panel>
        <Panel title="Latest activity" description="Recent local engine events." action={<Button kind="quiet" size="small" onClick={() => navigate("activity")}>Full activity<ArrowUpRight size={14} /></Button>}>
          {workspace.logs.length ? <div className="mini-log-list">{workspace.logs.slice(-6).reverse().map((log) => <div className="mini-log-row" key={log.id}><time>{log.t}</time><span>{log.m}</span></div>)}</div> : <div className="inline-empty">Engine events appear here when work begins.</div>}
        </Panel>
        <div className="storage-note"><ShieldCheck size={16} /><span><strong>Local-first processing</strong><small>Capture and rendering stay on this PC. Hosted AI providers receive transcript text when selected.</small></span></div>
      </aside>
    </div>
  </div>;
}

function WorkflowStrip({ phase, running }: { phase: string; running: boolean }) {
  const stages = [
    { id: "capture", label: "Capture", phases: ["waiting", "recording", "stopping"] },
    { id: "transcribe", label: "Transcribe", phases: ["transcribing"] },
    { id: "analyze", label: "Analyze", phases: ["analyzing"] },
    { id: "render", label: "Render", phases: ["rendering"] },
    { id: "publish", label: "Publish", phases: ["queued"] },
  ];
  const active = stages.find((stage) => stage.phases.includes(phase))?.id;
  const activeIndex = stages.findIndex((stage) => stage.id === active);
  return <div className="workflow-strip" aria-label="Capture workflow">
    {stages.map((stage, index) => <div className={"workflow-stage" + (active === stage.id ? " current" : "") + (activeIndex > index ? " passed" : "")} key={stage.id}>
      <span>{activeIndex > index ? <Check size={13} /> : index + 1}</span><strong>{stage.label}</strong>
    </div>)}
    {!running && !active ? <small>Ready</small> : null}
  </div>;
}
function ClipCompact({ clip, click }: { clip: Clip; click: () => void }) {
  return <button className="recent-clip-row" onClick={click}>
    <span className="recent-clip-icon"><FileVideo size={18} /></span>
    <span className="recent-clip-copy"><strong>{clip.title || clip.name}</strong><small>{clip.creator_name || clip.source || "Generated clip"} · {dateLabel(clip.mtime)}</small></span>
    <span className="recent-clip-size">{sizeLabel(clip.size_mb)}</span><ArrowUpRight size={14} className="recent-clip-arrow" />
  </button>;
}

function LivePage({ workspace, busy, post, navigate, preferredCreatorId }: { workspace: Workspace; busy: string; preferredCreatorId: string; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null>; navigate: (page: PageId) => void }) {
  const settings = workspace.settings || {};
  const preferredCreator = workspace.creators.find((creator) => creator.id === preferredCreatorId);
  const [mode, setMode] = useState(preferredCreator ? "live" : String(settings.mode || "live"));
  const [target, setTarget] = useState(preferredCreator?.target || String(settings.target || ""));
  const [setupTab, setSetupTab] = useState<StudioSetupTab>("capture");
  const [frame, setFrame] = useState("");
  const [outputPreview, setOutputPreview] = useState("");
  const [outputPreviewCreator, setOutputPreviewCreator] = useState("");
  const [frameSize, setFrameSize] = useState({ width: 16, height: 9 });
  const [facecamBox, setFacecamBox] = useState({ x: Number(settings.cam_x ?? 70), y: Number(settings.cam_y ?? 4), w: Number(settings.cam_w ?? 29), h: Number(settings.cam_h ?? 37) });
  const [gameBox, setGameBox] = useState({ x: Number(settings.game_area_x ?? 23.6), y: Number(settings.game_area_y ?? 0), w: Number(settings.game_area_w ?? 52.8), h: Number(settings.game_area_h ?? 100) });
  // Creator profiles load asynchronously. Reconcile their geometry during
  // render so the preview never displays stale framing or causes an effect loop.
  const creatorGeometryKey = [
    settings.cam_x ?? 70, settings.cam_y ?? 4, settings.cam_w ?? 29, settings.cam_h ?? 37,
    settings.game_area_x ?? 23.6, settings.game_area_y ?? 0,
    settings.game_area_w ?? 52.8, settings.game_area_h ?? 100,
  ].join(":");
  const [appliedCreatorGeometryKey, setAppliedCreatorGeometryKey] = useState(creatorGeometryKey);
  if (appliedCreatorGeometryKey !== creatorGeometryKey) {
    setAppliedCreatorGeometryKey(creatorGeometryKey);
    setFacecamBox({
      x: Number(settings.cam_x ?? 70), y: Number(settings.cam_y ?? 4),
      w: Number(settings.cam_w ?? 29), h: Number(settings.cam_h ?? 37),
    });
    setGameBox({
      x: Number(settings.game_area_x ?? 23.6), y: Number(settings.game_area_y ?? 0),
      w: Number(settings.game_area_w ?? 52.8), h: Number(settings.game_area_h ?? 100),
    });
  }
  const [drag, setDrag] = useState<{ region: "facecam" | "game"; mode: "move" | "resize"; startX: number; startY: number; box: typeof facecamBox } | null>(null);
  const [pinnedCreatorId, setSelectedCreatorId] = useState("");
  const activeCaptureCreatorId = workspace.creators.find((creator) => isCreatorCaptureActive(creator, workspace))?.id || "";
  const selectedCreatorId = resolveFocusedCreatorId(workspace.creators, {
    pinnedId: pinnedCreatorId,
    activeId: activeCaptureCreatorId,
    preferredId: preferredCreator?.id,
    settingsCreatorId: String(settings.creator_id || ""),
    settingsTarget: String(settings.target || ""),
    currentTarget: target,
  });
  const [creatorSettingsLoadedId, setCreatorSettingsLoadedId] = useState("");
  const selectedCreator = workspace.creators.find((creator) => creator.id === selectedCreatorId) || null;
  const [captureSelection, setCaptureSelection] = useState<string[]>(() => selectedCreatorId ? [selectedCreatorId] : []);
  const selectedCaptureCreators = workspace.creators.filter((creator) => captureSelection.includes(creator.id));
  const selectedCapturingCreators = selectedCaptureCreators.filter((creator) => creator.running || isCreatorCaptureActive(creator, workspace));
  const selectedReadyCreators = selectedCaptureCreators.filter((creator) => !creator.running && !isCreatorCaptureActive(creator, workspace));
  const activeLiveCaptures = workspace.creators.filter((creator) => creator.running || isCreatorCaptureActive(creator, workspace)).length;
  const totalLiveClips = workspace.creators.reduce((total, creator) => total + num(creator.live_clips), 0);
  const selectedCreatorCapturing = Boolean(selectedCreator && (selectedCreator.running || isCreatorCaptureActive(selectedCreator, workspace)));
  const toggleCaptureSelection = (creatorId: string, checked: boolean) => {
    setCaptureSelection((current) => checked
      ? (current.includes(creatorId) ? current : [...current, creatorId])
      : current.filter((id) => id !== creatorId));
  };
  const focusCreator = (creator: Creator) => {
    if (running) return;
    if (creator.id === selectedCreatorId) {
      setSetupTab("framing");
      return;
    }
    setSelectedCreatorId(creator.id);
    setCreatorSettingsLoadedId("");
    setTarget(creator.target);
    setFrame("");
    setOutputPreview("");
    setDrag(null);
    setSetupTab("framing");
  };
  const startSelectedCaptures = async () => {
    const ids = selectedReadyCreators.map((creator) => creator.id);
    if (!ids.length || busy || running || workspace.saving || !workspace.configLoaded) return;
    if (workspace.ai.provider === "gemini" && !workspace.ai.gemini_key_set) {
      navigate("ai-setup");
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Gemini API key required", message: "Add and save your app-wide Gemini API key in AI Setup before starting live captures.",
      } }));
      return;
    }
    try {
      // Creator visuals are already persisted in creator_settings. The start
      // endpoint reads that saved profile directly; re-saving the shared UI
      // snapshot here could overwrite a previously configured channel.
      await workspace.saveAI();
    } catch {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "AI settings could not be saved", message: workspace.saveError || "Review the app-wide AI settings and try again.",
      } }));
      return;
    }
    const result = await post<{ started: string[]; already_running: string[] }>(
      "start-selected", "/api/creators/start-many", { ids },
    );
    if (result) {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "success", title: "Live captures started",
        message: `${result.started.length} source${result.started.length === 1 ? "" : "s"} started${result.already_running.length ? `; ${result.already_running.length} already running` : ""}.`,
      } }));
    }
  };
  const stopSelectedCaptures = async () => {
    const ids = selectedCapturingCreators.map((creator) => creator.id);
    if (!ids.length || busy) return;
    const result = await post<{ stopping: string[]; inactive: string[] }>(
      "stop-selected", "/api/creators/stop-many", { ids, force: false },
    );
    if (result) {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "success", title: "Selected captures stopping",
        message: `${result.stopping.length} source${result.stopping.length === 1 ? "" : "s"} stopping. Other captures remain active.`,
      } }));
    }
  };
  const sourceTarget = mode === "live" ? (target.trim() || selectedCreator?.target || "") : target;
  const running = workspace.state.running;
  const loadCreatorSettings = workspace.loadCreatorSettings;
  useEffect(() => {
    if (mode !== "live" || !selectedCreatorId) return;
    let current = true;
    void loadCreatorSettings(selectedCreatorId).then((loaded) => {
      if (current && loaded) setCreatorSettingsLoadedId(selectedCreatorId);
    }).catch(() => {
      if (current) window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Creator settings could not be loaded", message: "Select the creator again and retry.",
      } }));
    });
    return () => { current = false; };
  }, [selectedCreatorId, mode, loadCreatorSettings]);
  const creatorProfileLoaded = mode !== "live" || Boolean(selectedCreatorId && creatorSettingsLoadedId === selectedCreatorId && String(settings.creator_id || "") === selectedCreatorId);
  const update = (patch: Partial<AppSettings>) => { setOutputPreview(""); workspace.updateSettings(patch); };
  const browse = async () => {
    const result = await post<{ path: string }>("browse-source", "/api/browse", {});
    if (result?.path) {
      setTarget(result.path);
      setMode("file");
      setOutputPreview("");
      update({ target: result.path, mode: "file" });
    }
  };
  const changeMode = (value: string) => {
    setMode(value);
    setOutputPreview("");
    setFrame("");
    if (value !== "live") setCreatorSettingsLoadedId("");
    if (value !== "live") {
      // A VOD must not inherit the last live channel URL or creator identity.
      const clearLiveSource = mode === "live";
      if (clearLiveSource) setTarget("");
      update({ mode: value, creator_id: "", ...(clearLiveSource ? { target: "" } : {}) });
    } else {
      // Live source edits are resolved against saved creator URLs. Do not
      // autosave the shared config while a different channel profile is loading.
      setTarget(preferredCreator?.target || "");
    }
  };
  const changeTarget = (value: string) => {
    setTarget(value);
    setOutputPreview("");
    // Live sources use creator-owned settings from creator_settings. Saving a
    // typed URL here could attach the previous creator_id and overwrite its
    // visual profile before the new channel finishes loading.
    if (mode !== "live") update({ target: value, creator_id: "" });
  };
  const start = async () => {
    const source = sourceTarget.trim();
    if (!source || running || busy || !workspace.configLoaded) return;
    if (mode === "file" && /^https?:\/\//i.test(source) && !isTwitchVodUrl(source)) {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Unsupported video link",
        message: "Paste a Twitch VOD URL in the format https://www.twitch.tv/videos/123456789, or choose a local video file.",
      } }));
      return;
    }
    const sourceIdentity = mode === "live" ? creatorTargetKey(source) : "";
    const matchingCreator = sourceIdentity
      ? workspace.creators.find((creator) => creatorTargetKey(creator.target) === sourceIdentity)
      : undefined;
    if (mode === "live" && !matchingCreator) {
      setSetupTab("framing");
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Saved creator not found", message: "Add this Twitch or YouTube channel in Creators first; saved channel setups are reused automatically.",
      } }));
      return;
    }
    if (mode === "live" && matchingCreator
      && (selectedCreatorId !== matchingCreator.id || !creatorProfileLoaded)) {
      if (selectedCreatorId !== matchingCreator.id) {
        setSelectedCreatorId(matchingCreator.id);
        setCreatorSettingsLoadedId("");
        setTarget(matchingCreator.target);
      }
      setSetupTab("framing");
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "success", title: "Loading saved creator setup", message: "Live Studio is restoring the saved framing and caption settings for " + matchingCreator.name + ". Start capture again once the profile is ready.",
      } }));
      return;
    }
    const captureConfig: AppSettings = { ...(workspace.settings || settings), mode, target: source };
    delete captureConfig.creator_id;
    if (matchingCreator) captureConfig.creator_id = matchingCreator.id;
    if (workspace.ai.provider === "gemini" && !workspace.ai.gemini_key_set) {
      navigate("ai-setup");
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error",
        title: "Gemini API key required",
        message: "Open the AI provider tab in Live Studio, add your app-wide Gemini API key, and save it before starting capture.",
      } }));
      return;
    }
    try {
      // Independent live captures load their creator-owned settings from the
      // database inside Core.start_creator. Save a shared settings snapshot
      // only for the single-source/VOD engine.
      if (!matchingCreator) await workspace.saveSettings(captureConfig);
      await workspace.saveAI();
    } catch {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error",
        title: "Session settings could not be saved",
        message: workspace.saveError || "Review the settings and try again.",
      } }));
      return;
    }
    if (mode === "live" && matchingCreator) {
      await post("start-" + matchingCreator.id, "/api/creators/start", { id: matchingCreator.id });
    } else {
      await post("start-capture", "/api/start", captureConfig);
    }
  };
  const saveFraming = async () => {
    const next: AppSettings = {
      ...settings,
      ...(mode === "live" ? { creator_id: selectedCreatorId, framing_configured: true } : {}),
      cam_x: Number(facecamBox.x.toFixed(1)), cam_y: Number(facecamBox.y.toFixed(1)),
      cam_w: Number(facecamBox.w.toFixed(1)), cam_h: Number(facecamBox.h.toFixed(1)),
      game_area_x: Number(gameBox.x.toFixed(1)), game_area_y: Number(gameBox.y.toFixed(1)),
      game_area_w: Number(gameBox.w.toFixed(1)), game_area_h: Number(gameBox.h.toFixed(1)),
    };
    try {
      await workspace.saveSettings(next);
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "success", title: "Framing saved", message: "This creator will use these facecam and game regions.",
      } }));
    } catch {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Framing was not saved", message: workspace.saveError || "Try saving again.",
      } }));
    }
  };
  const stop = async () => {
    if (mode === "live" && selectedCreator) {
      if (selectedCreator.running) {
        await post("stop-" + selectedCreator.id, "/api/creators/stop", { id: selectedCreator.id, force: false });
        return;
      }
      if (isCreatorCaptureActive(selectedCreator, workspace)) {
        await post("stop-capture-" + selectedCreator.id, "/api/creators/stop-capture", { id: selectedCreator.id, force: false });
        return;
      }
    }
    if (workspace.state.stopping || !running) return;
    await post("stop-capture", "/api/stop", { force: false });
  };
  const preview = async () => {
    const result = await post<{ image: string }>("preview-source", "/api/frame", { mode, target: sourceTarget });
    if (result?.image) setFrame(result.image);
  };
  const previewOutput = async () => {
    const previewSettings = {
      ...settings,
      cam_x: facecamBox.x, cam_y: facecamBox.y, cam_w: facecamBox.w, cam_h: facecamBox.h,
      game_area_x: gameBox.x, game_area_y: gameBox.y, game_area_w: gameBox.w, game_area_h: gameBox.h,
    };
    const result = await post<{ video: string }>("preview-output", "/api/output-preview", {
      mode, target: sourceTarget, settings: previewSettings,
    });
    if (result?.video) {
      setOutputPreview(result.video);
      setOutputPreviewCreator(mode === "live"
        ? (selectedCreator?.target === sourceTarget ? selectedCreator.name : inferCreatorTag(sourceTarget) || "Live source")
        : "Local video");
    } else {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Output preview unavailable",
        message: "Check that the selected creator is live or choose a readable video file, then try again.",
      } }));
    }
  };
  const tabs: Array<{ id: StudioSetupTab; label: string; icon: LucideIcon }> = [
    { id: "capture", label: "Capture", icon: Radio },
    { id: "framing", label: "Framing", icon: Video },
    { id: "captions", label: "Captions", icon: Clapperboard },
  ];
  return <div className="page-stack live-studio-page">
    <PageHeading title="Live Studio" description="Configure creators, select multiple live sources, and run independent captures side by side." actions={<StatusPill tone={activeLiveCaptures ? "live" : toneFor(workspace.state.phase, running)}>{activeLiveCaptures ? `${activeLiveCaptures} capturing` : phaseLabel(workspace.state.phase)}</StatusPill>} />
    <Panel title="Source" description="Paste a Twitch or YouTube channel link, or choose a local VOD.">
      <div className="segmented-control">
        <button className={mode === "live" ? "selected" : ""} onClick={() => changeMode("live")} disabled={running}><Radio size={15} />Live stream</button>
        <button className={mode === "file" ? "selected" : ""} onClick={() => changeMode("file")} disabled={running}><Video size={15} />Video / Twitch VOD</button>
      </div>
      {mode === "live" ? <div className="live-creator-picker">
        <div className="live-creator-picker-heading"><div><strong>Select sources to capture</strong><small>Check several saved creators, then start them together. Each source keeps its own visual settings; creators without custom framing or captions use the built-in defaults. Active sources continue while you configure another creator.</small></div><Button size="small" onClick={() => navigate("creators")}><Users size={14}/>Manage creators</Button></div>
        {workspace.creators.length ? <>
          <div className="live-capture-selection-bar">
            <span>{selectedCaptureCreators.length} selected | {activeLiveCaptures} currently capturing | up to 10 simultaneous sources</span>
            <div>
              <Button size="small" kind="primary" onClick={() => void startSelectedCaptures()} disabled={!selectedReadyCreators.length || !!busy || running || workspace.saving || !workspace.configLoaded}><Play size={13} fill="currentColor"/>Start selected ({selectedReadyCreators.length})</Button>
              <Button size="small" kind="danger" onClick={() => void stopSelectedCaptures()} disabled={!selectedCapturingCreators.length || !!busy}><Square size={13} fill="currentColor"/>Stop selected ({selectedCapturingCreators.length})</Button>
            </div>
          </div>
          <div className="live-creator-list" aria-label="Saved creator sources">
            {workspace.creators.map((creator) => {
              const capturing = Boolean(creator.running || isCreatorCaptureActive(creator, workspace));
              const statusText = capturing ? (creator.status || "Live capture active") : (creator.status || creator.phase || creator.target);
              return <div key={creator.id} className={"live-creator-option" + (selectedCreator?.id === creator.id ? " focused" : "")}>
                <label className="live-creator-select">
                  <input type="checkbox" checked={captureSelection.includes(creator.id)} disabled={running} onChange={(event) => toggleCaptureSelection(creator.id, event.target.checked)} aria-label={`Select ${creator.name} for live capture`}/>
                  <span className="creator-initial">{creatorInitial(creator.name)}</span>
                  <span className="live-creator-option-copy"><strong>{creator.name}</strong><small>{statusText}</small></span>
                </label>
                <StatusPill tone={capturing ? "live" : "neutral"}>{capturing ? "Capturing" : "Ready"}</StatusPill>
                <Button size="small" kind={selectedCreator?.id === creator.id ? "primary" : "quiet"} onClick={() => focusCreator(creator)} disabled={running || !!busy || workspace.saving}>Configure</Button>
              </div>;
            })}
          </div>
        </> : <EmptyState icon={Users} title="No saved creators yet" description="Add Twitch or YouTube creators first. You can select several here and capture them at the same time." action={<Button onClick={() => navigate("creators")}>Add creators</Button>}/>}
        {selectedCreator ? <div className="studio-source-meta creator-capture-card">
          <div className="studio-channel-detection"><span>Focused creator</span><strong>{selectedCreator.name}</strong><small>{selectedCreator.target}</small><small className="creator-capture-card-state">{selectedCreatorCapturing ? "This creator is recording independently. Other selected sources can continue in parallel." : !creatorProfileLoaded ? "Loading this creator's visual settings..." : settings.framing_configured && settings.captions_configured ? "Custom framing and captions saved - Ready for capture" : settings.framing_configured ? "Saved framing + default captions will be used. Customize captions any time." : settings.captions_configured ? "Default framing + saved captions will be used. Customize framing any time." : "Default framing and captions will be used. Save custom settings any time."}</small></div>
          <div className="studio-creator-controls">
            <span className="studio-creator-save">{workspace.saving ? "Saving..." : workspace.saveError || ""}</span>
            <Button size="small" onClick={() => void previewOutput()} disabled={!sourceTarget.trim() || !creatorProfileLoaded || !!busy || workspace.saving}><Eye size={14}/>Preview clip</Button>
            {selectedCreatorCapturing ? <Button size="small" kind="danger" onClick={() => void stop()} disabled={!!busy || !!selectedCreator.capture_stopping || workspace.state.stopping}><Square size={13} fill="currentColor"/>Stop capture</Button> : <Button size="small" kind="primary" onClick={() => void start()} disabled={!sourceTarget.trim() || !creatorProfileLoaded || !!busy || workspace.saving || !workspace.configLoaded}><Play size={13} fill="currentColor"/>Start capture</Button>}
          </div>
          <StatusPill tone={selectedCreatorCapturing ? "live" : "success"}>{selectedCreatorCapturing ? "Capturing" : "Ready"}</StatusPill>
        </div> : null}
      </div> : <Field label="Twitch VOD URL or local video" hint="Paste a public Twitch VOD link, or browse for a video file supported by FFmpeg.">
        <div className="field-with-action vod-source-input"><input value={target} onChange={(event) => changeTarget(event.target.value)} disabled={running} placeholder="Paste https://www.twitch.tv/videos/123456789 or choose a local video" aria-label="Twitch VOD URL or local video path"/><Button onClick={() => void (async () => { try { const text = (await readClipboardText()).trim(); if (!text) { notifyApp("info", "Clipboard is empty", "Copy a Twitch VOD URL first, then press Paste."); return; } changeTarget(text); notifyApp("success", "Link pasted", "The clipboard text was added to the VOD source field."); } catch (error) { notifyApp("error", "Paste failed", error instanceof Error ? error.message : "Could not read the Windows clipboard."); } })()} disabled={running || !!busy} title="Paste from clipboard"><ClipboardPaste size={15}/>Paste</Button><Button onClick={() => void browse()} disabled={running || !!busy}><FolderOpen size={15}/>Browse</Button></div>
      </Field>}
    </Panel>
    {mode === "file" ? <div className="studio-runbar" role="region" aria-label="Video processing actions">
      <div className="studio-runbar-copy">
        <span className={"studio-runbar-indicator" + (running ? " running" : "")} />
        <span><strong>{running ? (isTwitchVodUrl(sourceTarget) ? "Downloading and processing Twitch VOD" : "Processing video") : "Video source ready"}</strong><small>{running ? "The source is being prepared and analyzed" : (isTwitchVodUrl(sourceTarget) ? "Twitch VOD link ready to download" : target.trim() ? "Local video selected" : "Choose a local video or paste a Twitch VOD URL") + " | App-wide AI and transcription | " + (workspace.saving ? "Saving settings" : "Settings ready")}</small></span>
      </div>
      <div className="studio-runbar-actions">
        <span className="studio-runbar-save">{workspace.saving ? "Saving..." : workspace.saveError || ""}</span>
        <Button onClick={() => void previewOutput()} disabled={!sourceTarget.trim() || isTwitchVodUrl(sourceTarget) || !!busy || workspace.saving}><Eye size={15} />Preview clip</Button>
        {!running ? <Button kind="primary" onClick={() => void start()} disabled={!sourceTarget.trim() || (!!/^https?:\/\//i.test(sourceTarget) && !isTwitchVodUrl(sourceTarget)) || !!busy || workspace.saving || !workspace.configLoaded}><Play size={15} fill="currentColor" />Start processing</Button> : <Button kind="danger" onClick={() => void stop()} disabled={!!busy || workspace.state.stopping}><Square size={14} fill="currentColor" />{workspace.state.stopping ? "Stopping..." : "Stop processing"}</Button>}
      </div>
    </div> : null}



    <div className="studio-workspace-layout">
      <section className="studio-setup" aria-label="Session setup">
        <div className="studio-setup-heading">
          <div><h2>Session setup</h2><p>Creator-specific capture, framing, and caption options. Configure shared AI and transcription once in AI Setup.</p></div>
          <span className="studio-save-state">{workspace.saving ? "Saving changes..." : workspace.saveError || "Saved on this PC"}</span>
        </div>
        <nav className="studio-tabs" role="tablist" aria-label="Session configuration">
          {tabs.map((tab, index) => {
            const Icon = tab.icon;
            return <button key={tab.id} type="button" role="tab" id={"studio-tab-" + tab.id} aria-controls="studio-setup-panel" aria-selected={setupTab === tab.id} tabIndex={setupTab === tab.id ? 0 : -1} className={"studio-tab" + (setupTab === tab.id ? " selected" : "")} onClick={() => setSetupTab(tab.id)} onKeyDown={(event) => {
              if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
              event.preventDefault();
              const nextIndex = (index + (event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length;
              const next = tabs[nextIndex];
              setSetupTab(next.id);
              document.getElementById("studio-tab-" + next.id)?.focus();
            }}>
              <Icon size={16} /><span>{tab.label}</span>
            </button>;
          })}
        </nav>
        <div className="studio-tab-panel" id="studio-setup-panel" role="tabpanel" aria-labelledby={"studio-tab-" + setupTab}>
          {setupTab === "capture" ? <CaptureSettings workspace={workspace} /> : null}
          {setupTab === "captions" ? (mode === "live" && !creatorProfileLoaded ? <div className="facecam-empty"><Clapperboard size={22}/><strong>{selectedCreator ? "Loading captions for " + selectedCreator.name : "Choose a creator first"}</strong><small>Each creator has separate caption styles and placement.</small></div> : <CaptionSettings workspace={workspace} mode={mode} target={target} />) : null}
          {setupTab === "framing" ? (
            (mode === "live" && !creatorProfileLoaded ? <div className="facecam-empty"><Video size={22}/><strong>{selectedCreator ? "Loading framing for " + selectedCreator.name : "Choose a creator first"}</strong><small>The previous creator preview is cleared. This creator profile loads before editing.</small></div> : <Panel title="Manual facecam and gameplay framing" description="Load a source frame, then position and resize the facecam and gameplay regions before rendering.">
      <div className="facecam-toolbar">
        <div><strong>Framing preview</strong><small>Use the pink facecam region and cyan gameplay region to set the crop for this creator.</small></div>
        <Button onClick={() => void preview()} disabled={!sourceTarget.trim() || !!busy}><Eye size={15}/>Load framing preview</Button>
      </div>
      {frame ? <div className="facecam-editor-wrap"><div className="facecam-editor-stage" style={{ aspectRatio: `${frameSize.width} / ${frameSize.height}`, maxWidth: `min(100%, ${(440 * frameSize.width / frameSize.height).toFixed(1)}px)` }} onPointerMove={(event) => {
        if (!drag) return;
        const rect = event.currentTarget.getBoundingClientRect();
        const dx = (event.clientX - drag.startX) / rect.width * 100;
        const dy = (event.clientY - drag.startY) / rect.height * 100;
        const setBox = drag.region === "facecam" ? setFacecamBox : setGameBox;
        setBox(drag.mode === "move"
          ? { ...drag.box, x: Math.max(0, Math.min(100 - drag.box.w, drag.box.x + dx)), y: Math.max(0, Math.min(100 - drag.box.h, drag.box.y + dy)) }
          : { ...drag.box, w: Math.max(5, Math.min(100 - drag.box.x, drag.box.w + dx)), h: Math.max(5, Math.min(100 - drag.box.y, drag.box.h + dy)) });
      }} onPointerUp={() => setDrag(null)} onPointerCancel={() => setDrag(null)}>
        <img src={frame} alt="Video frame used to inspect the facecam region" onLoad={(event) => setFrameSize({ width: event.currentTarget.naturalWidth || 16, height: event.currentTarget.naturalHeight || 9 })}/>
        <div className="facecam-selection game-region" style={{ left: gameBox.x + "%", top: gameBox.y + "%", width: gameBox.w + "%", height: gameBox.h + "%" }} onPointerDown={(event) => { event.stopPropagation(); setOutputPreview(""); event.currentTarget.setPointerCapture(event.pointerId); setDrag({ region: "game", mode: "move", startX: event.clientX, startY: event.clientY, box: gameBox }); }}>
          <span>GAME CAPTURE</span><button type="button" aria-label="Resize game capture region" className="facecam-resize game-resize" onPointerDown={(event) => { event.stopPropagation(); setOutputPreview(""); event.currentTarget.setPointerCapture(event.pointerId); setDrag({ region: "game", mode: "resize", startX: event.clientX, startY: event.clientY, box: gameBox }); }} />
        </div>
        <div className="facecam-selection camera-region" style={{ left: facecamBox.x + "%", top: facecamBox.y + "%", width: facecamBox.w + "%", height: facecamBox.h + "%" }} onPointerDown={(event) => { event.stopPropagation(); setOutputPreview(""); event.currentTarget.setPointerCapture(event.pointerId); setDrag({ region: "facecam", mode: "move", startX: event.clientX, startY: event.clientY, box: facecamBox }); }}>
          <span>FACECAM</span><button type="button" aria-label="Resize facecam region" className="facecam-resize" onPointerDown={(event) => { event.stopPropagation(); setOutputPreview(""); event.currentTarget.setPointerCapture(event.pointerId); setDrag({ region: "facecam", mode: "resize", startX: event.clientX, startY: event.clientY, box: facecamBox }); }} />
        </div>
      </div><small className="facecam-editor-hint"><b>Pink:</b> facecam (top panel). <b>Cyan:</b> gameplay capture (bottom panel). Drag either box to move; use its corner handle to resize.</small>
      <div className="facecam-editor-actions">
        <Button onClick={() => { setFacecamBox({ x: 70, y: 4, w: 29, h: 37 }); setGameBox({ x: 23.6, y: 0, w: 52.8, h: 100 }); setOutputPreview(""); }}>Reset both regions</Button>
        <Button kind="primary" onClick={() => void saveFraming()} disabled={workspace.saving || (mode === "live" && !creatorProfileLoaded)}>Save framing</Button>
      </div></div> : <div className="facecam-empty"><Video size={22}/><strong>Load a frame to set up both regions</strong><small>Move and resize the facecam and game capture regions independently.</small></div>}
      <div className="facecam-layout-values"><span>Facecam <b>{facecamBox.x.toFixed(1)}%, {facecamBox.y.toFixed(1)}% · {facecamBox.w.toFixed(1)} × {facecamBox.h.toFixed(1)}%</b></span><span>Game <b>{gameBox.x.toFixed(1)}%, {gameBox.y.toFixed(1)}% · {gameBox.w.toFixed(1)} × {gameBox.h.toFixed(1)}%</b></span></div>
    </Panel>)
          ) : null}
        </div>
      </section>

      <aside className="studio-session-column">
        <Panel title={mode === "live" ? (selectedCreator ? selectedCreator.name + " capture" : activeLiveCaptures ? "Live capture status" : "Session status") : "Session status"} description={mode === "live" ? "Focused creator status and aggregate activity for all live sources." : "Live progress reported by the local engine."}>
          <div className="session-state">
            <span className={"session-state-icon" + ((mode === "live" ? activeLiveCaptures > 0 : running) ? " is-active" : "")}><RadioTower size={22}/></span>
            <span><strong>{mode === "live"
              ? (selectedCreator
                ? (selectedCreator.status || (selectedCreatorCapturing ? "Recording live stream" : "Ready for capture"))
                : activeLiveCaptures > 0 ? activeLiveCaptures + " capturing" : "No active session")
              : (running ? workspace.state.status : "No active session")}</strong><small>{mode === "live"
              ? (selectedCreatorCapturing
                ? "This creator is recording independently. Other active creators continue in parallel."
                : activeLiveCaptures > 0
                  ? (selectedCreator ? "Other live sources are still running; this focused creator is not currently recording." : "Select a creator to inspect one of the active sources.")
                  : "Select a creator and start a capture to see its activity here.")
              : (running ? (workspace.state.mode === "file" ? "Processing a video file" : "Recording a live stream") + " - " + duration(workspace.state.session.elapsed) : "Start a capture to see live progress here.")}</small></span>
            <StatusPill tone={mode === "live" ? (activeLiveCaptures > 0 ? "live" : "neutral") : toneFor(workspace.state.phase, running)}>{mode === "live"
              ? (selectedCreatorCapturing ? "Capturing" : activeLiveCaptures > 0 ? activeLiveCaptures + " capturing" : "Ready")
              : phaseLabel(workspace.state.phase)}</StatusPill>
          </div>
          {mode !== "live" && running ? <><WorkflowStrip phase={workspace.state.phase} running={running}/><div className="progress-line"><div><span>{workspace.state.status}</span><b>{Math.max(0, Math.min(100, workspace.state.progress))}%</b></div><i><span style={{width:Math.max(2, Math.min(100, workspace.state.progress)) + "%"}}/></i></div></> : null}
          <div className="session-facts"><div><span>{mode === "live" ? "Clips in library" : "Clips created"}</span><strong>{count(mode === "live" ? (selectedCreator ? selectedCreator.live_clips : totalLiveClips) : workspace.state.session.clips)}</strong></div><div><span>Active sources</span><strong>{count(mode === "live" ? activeLiveCaptures : (running ? 1 : 0))}</strong></div><div><span>Elapsed</span><strong>{mode === "live" ? "—" : duration(workspace.state.session.elapsed)}</strong></div></div>
        </Panel>
        <Panel title="Processing tools" description="The local components used for each session.">
          <ToolRow icon={Cpu} title="NVIDIA GPU" detail="CUDA is selected automatically when available." />
          <ToolRow icon={HardDrive} title="FFmpeg" detail="Video cutting, encoding, and caption rendering." />
          <ToolRow icon={Radio} title="Streamlink" detail="Live Twitch and YouTube capture." />
        </Panel>
        <div className="storage-note"><ShieldCheck size={16} /><span><strong>Capture is user-controlled</strong><small>Opening Live Studio never starts a recording. Your settings are saved before capture begins.</small></span></div>
      </aside>
    </div>


    {outputPreview ? <Panel title={outputPreviewCreator + " · Rendered clip preview"} action={<Button kind="quiet" size="small" onClick={() => setOutputPreview("")}>Close</Button>}>
      <div className="clip-output-preview">
        <div className="clip-output-preview-viewport"><video src={outputPreview} controls autoPlay loop muted playsInline preload="auto" aria-label={"Rendered clip preview for " + outputPreviewCreator} /></div>
        <div className="clip-output-preview-copy">
          <span className="clip-output-preview-kicker">PLAYABLE OUTPUT PREVIEW · 2.5 SEC</span>
          <strong>{String(settings.output_format || "9:16")} · {String(settings.layout || "Facecam + game (Twitch)")}</strong>
          <p>This short video is rendered from the selected creator's own source using the same crop, layout, and caption-rendering pipeline as saved clips.</p>
          <p>The sample words are illustrative. Real clips use detected speech and your selected caption style and position. Preview audio is muted; the final clip keeps its processed audio.</p>
        </div>
      </div>
    </Panel> : null}
  </div>;
}

function ToolRow({ icon: Icon, title, detail }: { icon: LucideIcon; title: string; detail: string }) {
  return <div className="tool-row"><Icon size={17} /><span><strong>{title}</strong><small>{detail}</small></span></div>;
}

function CreatorsPage({ workspace, busy, post, navigate, onCaptureCreator }: { workspace: Workspace; busy: string; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null>; navigate: (page: PageId) => void; onCaptureCreator: (creatorId: string) => void }) {
  const creators = workspace.creators;
  const [formOpen, setFormOpen] = useState(false);
  const [name, setName] = useState("");
  const [nameEdited, setNameEdited] = useState(false);
  const [target, setTarget] = useState("");
  const [removing, setRemoving] = useState<Creator | null>(null);
  const targetIdentity = creatorTargetKey(target);
  const duplicateCreator = targetIdentity
    ? creators.find((creator) => creatorTargetKey(creator.target) === targetIdentity)
    : undefined;
  const activeSources = creators.filter((creator) => creator.running || isCreatorCaptureActive(creator, workspace)).length;
  const add = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (duplicateCreator) return;
    const result = await post<{ creator?: Creator }>("add-creator", "/api/creators/add", { name, target });
    if (result) { setName(""); setNameEdited(false); setTarget(""); setFormOpen(false); }
  };
  return <div className="page-stack">
    <PageHeading title="Creators" description="Manage saved channels and independent live captures. All rendered clips are stored together in Library/out; all source recordings are stored in Library/src." actions={<><Button onClick={() => void post("open-shared-clips", "/api/open_folder", {})}><FolderOpen size={15} />Open clips</Button><Button onClick={() => void post("open-shared-sources", "/api/open_src_folder", {})}><FolderOpen size={15} />Open sources</Button><Button kind="primary" onClick={() => setFormOpen((value) => !value)}><Plus size={16} />Add creator</Button></>} />
    {formOpen ? <Panel title="Add a creator" description="Paste a Twitch or YouTube channel or stream URL."><form className="add-creator-form" onSubmit={(event) => void add(event)}>
      <Field label="Creator name" hint={nameEdited ? "Name entered manually." : "Filled from supported Twitch and YouTube channel links; you can edit it."}><input value={name} onChange={(event) => { setName(event.target.value); setNameEdited(true); }} maxLength={80} required placeholder="Auto-detected from channel URL" /></Field>
      <Field label="Twitch or YouTube URL"><input value={target} aria-invalid={Boolean(duplicateCreator)} onChange={(event) => { const value = event.target.value; setTarget(value); if (!nameEdited) setName(inferCreatorTag(value).replace(/^@/, "")); }} required placeholder="https://www.twitch.tv/channel" /></Field>
      {duplicateCreator ? <small className="field-hint" role="alert">{duplicateCreator.name} is already in your Creator list. Use the existing entry instead of adding this link again.</small> : null}
      <div className="form-actions"><Button kind="primary" type="submit" disabled={!name.trim() || !target.trim() || Boolean(duplicateCreator) || !!busy}><Plus size={15} />Save creator</Button><Button onClick={() => { setFormOpen(false); setName(""); setNameEdited(false); setTarget(""); }}>Cancel</Button></div>
    </form></Panel> : null}
    <div className="creator-toolbar"><span>{quantity(creators.length, "configured creator")}</span><span>{quantity(activeSources, "active live source")}</span></div>
    {creators.length ? <div className="creator-table">
      <div className="creator-table-head"><span>Creator</span><span>Live activity</span><span>Clips in Library/out</span><span>Actions</span></div>
      {creators.map((creator) => {
        const captureActive = isCreatorCaptureActive(creator, workspace);
        const captureRunning = creator.running || captureActive;
        const activeNow = captureRunning;
        const liveDetail = captureActive
          ? (creator.running ? "Live capture and background monitor are active." : "Recording in Live Studio · Background monitor stopped.")
          : creator.status || "Saved source";
        const clipCount = Number(creator.live_clips || 0) + Number(creator.vod_clips || 0);
        return <div className="creator-table-row" key={creator.id}>
          <div className="creator-identity"><span className={"creator-avatar" + (activeNow ? " active" : "")}>{creatorInitial(creator.name)}</span><span><strong>{creator.name}</strong><small title={creator.target}>{creator.target}</small></span></div>
          <div className="creator-status-cell"><StatusPill tone={activeNow ? "live" : creator.phase === "stopping" ? "warning" : "neutral"}>{captureActive ? "Capture active" : creator.running ? "Capturing" : phaseLabel(creator.phase || "idle")}</StatusPill><small>{liveDetail}</small></div>
          <div className="creator-counts"><strong>{quantity(clipCount, "clip")}</strong><small>Shared output folder</small></div>
          <div className="creator-actions">
            {creator.running ? <Button size="small" kind="primary" onClick={() => void post("stop-" + creator.id, "/api/creators/stop", { id: creator.id })} disabled={!!busy || creator.phase === "stopping"}><Square size={13}/>{creator.phase === "stopping" ? "Finishing..." : "Stop capture"}</Button> : !captureActive ? <Button size="small" kind="primary" onClick={() => void post("start-" + creator.id, "/api/creators/start", { id: creator.id })} disabled={!!busy}><Play size={13}/>Start capture</Button> : null}
            {!captureRunning ? <Button size="small" onClick={() => { onCaptureCreator(creator.id); navigate("live"); }}><Radio size={13}/>Configure capture</Button> : <Button size="small" onClick={() => navigate("live")}><Radio size={13}/>View capture</Button>}
            {captureActive && !creator.running ? <Button size="small" kind="warning" onClick={() => void post("stop-capture-" + creator.id, "/api/creators/stop-capture", { id: creator.id, force: false })} disabled={!!busy || !!creator.capture_stopping}><Square size={13}/>{creator.capture_stopping ? "Finishing..." : "Stop capture"}</Button> : null}
            <Button size="small" kind="danger" onClick={() => setRemoving(creator)} disabled={!!busy || captureRunning}><Trash2 size={13} />Remove</Button>
          </div>
        </div>;
      })}
    </div> : <EmptyState icon={Users} title="No creator sources yet" description="Add a Twitch or YouTube channel to start an independent monitor. Clips and source recordings use the two shared Library folders." action={<Button kind="primary" onClick={() => setFormOpen(true)}><Plus size={15} />Add creator</Button>} />}
    {removing ? <div className="inline-confirm"><span>Remove {removing.name}? Creator settings will be removed; existing clips and source recordings in the shared folders will be kept. Stop its capture first if active.</span><Button size="small" kind="danger" disabled={!!busy || creators.some((item) => item.id === removing.id && (item.running || isCreatorCaptureActive(item, workspace)))} onClick={() => { void post("remove-" + removing.id, "/api/creators/remove", { id: removing.id }).then((result) => { if (result) setRemoving(null); }); }}>Remove creator</Button><Button size="small" onClick={() => setRemoving(null)}>Cancel</Button></div> : null}
  </div>;
}

function ClipLibraryPage({ workspace, published, navigate, query, setQuery, selectedClip, setSelectedClip, openBulkPublishing, busy, post }: {
  workspace: Workspace; published: boolean; navigate: (page: PageId) => void; query: string; setQuery: (value: string) => void; selectedClip: Clip | null;
  setSelectedClip: (clip: Clip | null) => void; openBulkPublishing: (names: string[]) => void;
  busy: string; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null>;
}) {
  const [selectionState, setSelectionState] = useState<{ query: string; names: string[] }>({ query, names: [] });
  const selectedForQuery = selectionState.query === query ? selectionState.names : [];
  const setSelectedNames = (names: string[]) => setSelectionState({ query, names });
  const [previewClip, setPreviewClip] = useState<Clip | null>(null);
  const [metadataDraft, setMetadataDraft] = useState<{ name: string; title: string; description: string } | null>(null);
  const [confirm, setConfirm] = useState<"selected" | "all" | null>(null);
  const [confirmAutoSchedule, setConfirmAutoSchedule] = useState(false);
  const title = metadataDraft && metadataDraft.name === selectedClip?.name ? metadataDraft.title : selectedClip?.title || "";
  const description = metadataDraft && metadataDraft.name === selectedClip?.name ? metadataDraft.description : selectedClip?.description || "";
  useEffect(() => {
    if (!previewClip) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPreviewClip(null);
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [previewClip]);
  const setTitle = (value: string) => {
    if (!selectedClip) return;
    setMetadataDraft((current) => ({
      name: selectedClip.name,
      title: value,
      description: current?.name === selectedClip.name ? current.description : selectedClip.description || "",
    }));
  };
  const setDescription = (value: string) => {
    if (!selectedClip) return;
    setMetadataDraft((current) => ({
      name: selectedClip.name,
      title: current?.name === selectedClip.name ? current.title : selectedClip.title || "",
      description: value,
    }));
  };
  const clips = workspace.state.clips;
  const filtered = useMemo(() => clips.filter((clip) =>
    (clip.title || "").concat(" ", clip.name, " ", clip.creator_name || "", " ", clip.source || "")
      .toLowerCase().includes(query.toLowerCase())
  ), [clips, query]);
  const total = published ? workspace.state.scheduled_total : workspace.state.clip_total;
  const pageSize = 60;
  const currentPage = Math.floor(workspace.clipOffset / pageSize) + 1;
  const maxPages = Math.max(1, Math.ceil(total / pageSize));
  const postingBlocked = !!busy || workspace.state.posting.active;
  const toggleAll = () => {
    const visibleNames = filtered.map((clip) => clip.name);
    if (!visibleNames.length) return;
    const allVisibleSelected = visibleNames.every((name) => selectedForQuery.includes(name));
    setSelectedNames(allVisibleSelected
      ? selectedForQuery.filter((name) => !visibleNames.includes(name))
      : Array.from(new Set([...selectedForQuery, ...visibleNames])));
  };
  const toggleOne = (name: string) => {
    setSelectedNames(selectedForQuery.includes(name)
      ? selectedForQuery.filter((item) => item !== name)
      : selectedForQuery.concat(name));
  };
  const releaseClipPlayers = async () => {
    // A clip's inspector/preview streams through this process. Stop every
    // library player before asking Windows to unlink its MP4.
    document.querySelectorAll<HTMLVideoElement>(".inspector-video, .clip-preview-player").forEach((player) => {
      player.pause();
      player.removeAttribute("src");
      player.load();
    });
    setPreviewClip(null);
    setSelectedClip(null);
    // Let React unmount the players and WebView2 cancel their range requests.
    await new Promise<void>((resolve) => {
      window.requestAnimationFrame(() => window.requestAnimationFrame(() => resolve()));
    });
  };
  const deleteNow = async () => {
    const deleteAll = confirm === "all";
    const singleName = selectedClip?.name || "";
    const manyNames = selectedForQuery.slice();
    await releaseClipPlayers();
    if (deleteAll) await post("delete-all", "/api/delete_all", { clip_tab: published ? "scheduled" : workspace.clipTab === "review" ? "review" : "clips" });
    else if (manyNames.length === 1) await post("delete-one", "/api/delete", {
      name: manyNames[0], remove_delivery_history: published,
    });
    else if (manyNames.length > 1) await post("delete-many", "/api/delete_many", {
      names: manyNames, remove_delivery_history: published,
    });
    else if (singleName) await post("delete-one", "/api/delete", {
      name: singleName, remove_delivery_history: published,
    });
    setConfirm(null);
    setSelectedNames([]);
  };
  const publishClip = async (clip: Clip, postTitle = clip.title || clip.name, postDescription = clip.description || "", scheduleOnly = false) => {
    if (published || postingBlocked || clip.posted || clip.scheduled) return;
    const result = await post((scheduleOnly ? "schedule-" : "publish-") + clip.name, "/api/publishing/publish-one", {
      name: clip.name,
      title: postTitle,
      description: postDescription,
      ...(scheduleOnly ? { auto_schedule: true } : {}),
    });
    if (result) setSelectedNames(selectedForQuery.filter((name) => name !== clip.name));
  };
  const autoSchedule = async () => {
    setConfirmAutoSchedule(false);
    await post("auto-schedule", "/api/publishing/publish", { all: true, auto_schedule: true });
    setSelectedNames([]);
    setSelectedClip(null);
  };
  const saveMetadata = async () => {
    if (!selectedClip || !title.trim() || !description.trim()) return;
    const result = await post<{ ok: boolean }>("save-clip-metadata", "/api/clip-metadata", { name: selectedClip.name, title, description });
    if (result) {
      setSelectedClip({ ...selectedClip, title, description, needs_review: false });
      setMetadataDraft(null);
    }
  };
  const retryMetadata = async (clip: Clip) => {
    const result = await post<{ ok: boolean; title: string; description: string }>(
      "retry-ai-" + clip.name, "/api/retry-clip-metadata",
      { name: clip.name, creator_name: clip.creator_name || "" },
    );
    if (result) {
      setSelectedClip({ ...clip, title: result.title, description: result.description, needs_review: false });
      setMetadataDraft(null);
    }
  };
  const copyPostCopy = async (clip: Clip) => {
    const text = [clip.title || clip.name, clip.description || clip.caption || ""].filter(Boolean).join("\n\n");
    if (!navigator.clipboard?.writeText) {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone: "error", title: "Clipboard unavailable" } }));
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone: "success", title: "Copied post copy" } }));
    } catch {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone: "error", title: "Could not copy post copy" } }));
    }
  };
  const deleteClipCard = (clip: Clip) => {
    // Keep the target in the pending selection without mounting its video
    // inspector, which would keep the same MP4 open in the app's media server.
    setSelectedNames([clip.name]);
    setPreviewClip(null);
    setSelectedClip(null);
    setConfirm("selected");
  };
  return <div className="page-stack">
    <PageHeading
      title={published ? "Scheduled" : workspace.clipTab === "review" ? "Manual Review" : "Clip library"}
      description={published
        ? "Scheduled Zernio posts and completed publishing history appear here."
        : workspace.clipTab === "review"
          ? "AI title or description failed. Retry AI generation or edit both fields manually; clips stay blocked from posting until reviewed."
          : "Browse portrait previews, edit metadata, and post or schedule finished clips."}
      actions={<>
        {!published ? <Button kind="primary" onClick={() => setConfirmAutoSchedule(true)} disabled={!(workspace.state.ready_total ?? workspace.state.clip_total) || postingBlocked || workspace.clipTab === "review"}>
          <CalendarClock size={15} />Auto schedule
        </Button> : null}
        <Button onClick={() => void post("open-clips-folder", "/api/open_folder", {})}><FolderOpen size={15} />Open folder</Button>
      </>}
    />
    <div className="library-toolbar">
      <div className="library-tabs">
        <button className={!published && workspace.clipTab !== "review" ? "selected" : ""} onClick={() => { workspace.setClipTab("clips"); navigate("clips"); setSelectedClip(null); setSelectedNames([]); }}>
          <Video size={15} />Ready to review <b>{count(workspace.state.ready_total ?? workspace.state.clip_total)}</b>
        </button>
        <button className={!published && workspace.clipTab === "review" ? "selected" : ""} onClick={() => { navigate("clips"); workspace.setClipTab("review"); setSelectedClip(null); setSelectedNames([]); }}>
          <FileText size={15} />Manual Review <b>{count(workspace.state.review_total || 0)}</b>
        </button>
        <button className={published ? "selected" : ""} onClick={() => { navigate("published"); setSelectedClip(null); setSelectedNames([]); }}>
          <BadgeCheck size={15} />Scheduled <b>{count(workspace.state.scheduled_total)}</b>
        </button>
      </div>
      <label className="library-search">
        <Search size={15} /><input value={query} onChange={(event) => { const value = event.target.value; setQuery(value); setSelectionState({ query: value, names: [] }); }} placeholder="Filter this page by title or creator" />
        {query ? <button type="button" className="search-clear-btn" aria-label="Clear clip search" onClick={() => setQuery("")}><X size={13} /></button> : null}
      </label>
    </div>
    {selectedForQuery.length ? <div className="selection-bar">
      <strong>{count(selectedForQuery.length)} selected</strong>
      <Button size="small" onClick={() => openBulkPublishing(selectedForQuery)} disabled={published}><Send size={14} />Publish selected</Button>
      <Button size="small" kind="danger" onClick={() => setConfirm("selected")}><Trash2 size={14} />Delete</Button>
      <Button size="small" kind="quiet" onClick={() => setSelectedNames([])}>Clear</Button>
    </div> : null}
    <div className={"clip-library-layout" + (selectedClip ? " has-inspector" : "")}>
      <section className="clip-grid-panel">
        <div className="clip-grid-toolbar">
          <label>
            <input
              type="checkbox"
              checked={filtered.length > 0 && filtered.every((clip) => selectedForQuery.includes(clip.name))}
              disabled={!filtered.length}
              onChange={toggleAll}
            />
            <span>{filtered.length ? "Select this page" : "Clips"}</span>
          </label>
          <span>{count(total)} total</span>
          <button className="text-button danger-text" type="button" onClick={() => setConfirm("all")} disabled={!total}>Delete all</button>
        </div>
        {filtered.length ? <div className="clip-grid">
          {filtered.map((clip, index) => {
            const selected = selectedClip?.name === clip.name;
            const checked = selectedForQuery.includes(clip.name);
            const status = clip.posted ? "Posted" : clip.scheduled ? "Scheduled" : clip.needs_review ? "Manual review" : "";
            const blocked = postingBlocked || clip.posted || clip.scheduled || !!clip.needs_review;
            return <article className={"clip-card" + (selected ? " is-active" : "") + (checked ? " is-checked" : "")} key={clip.name}>
              <div className="clip-card-media">
                <button
                  type="button"
                  className="clip-card-preview"
                  onClick={() => setPreviewClip(clip)}
                  aria-label={"Play preview of " + (clip.title || clip.name)}
                >
                  <video
                    src={clipUrl(clip.name)}
                    muted
                    loop
                    playsInline
                    preload={index < 8 ? "metadata" : "none"}
                    onLoadedMetadata={(event) => { try { event.currentTarget.currentTime = 0.35; } catch { /* The browser may not be ready to seek yet. */ } }}
                    onMouseEnter={(event) => { event.currentTarget.preload = "auto"; void event.currentTarget.play().catch(() => {}); }}
                    onMouseLeave={(event) => {
                      const video = event.currentTarget;
                      video.pause();
                      try { video.currentTime = 0.35; } catch { /* Keep the preview frame when seeking is unavailable. */ }
                    }}
                  />
                  <span className="clip-card-play" aria-hidden="true"><Play size={15} fill="currentColor" /></span>
                </button>
                <label className="clip-card-select" title="Select clip">
                  <input
                    type="checkbox"
                    checked={checked}
                    aria-label={"Select " + (clip.title || clip.name)}
                    onChange={() => toggleOne(clip.name)}
                  />
                </label>
                {status ? <span className={"clip-card-status " + (clip.posted ? "is-posted" : "is-scheduled")}>{status}</span> : null}
              </div>
              <div className="clip-card-body">
                <button type="button" className="clip-card-title" onClick={() => setSelectedClip(clip)}>
                  {clip.title || clip.name}
                </button>
                <span className="clip-card-source">{clip.creator_name || clip.source || "Generated clip"}</span>
                <div className="clip-card-meta">
                  <span>{dateLabel(clip.mtime)}</span><span aria-hidden="true">&#183;</span><span>{sizeLabel(clip.size_mb)}</span>
                </div>
                <div className="clip-card-actions">
                  {!published ? <>
                    <Button kind="primary" size="small" onClick={() => void publishClip(clip)} disabled={blocked}>
                      <Send size={13} />{busy === "publish-" + clip.name ? "Posting..." : "Post"}
                    </Button>
                    <Button kind="secondary" size="small" onClick={() => void publishClip(clip, clip.title || clip.name, clip.description || "", true)} disabled={blocked}>
                      <CalendarClock size={13} />{busy === "schedule-" + clip.name ? "Scheduling..." : "Schedule"}
                    </Button>
                  </> : <Button kind="secondary" size="small" onClick={() => setSelectedClip(clip)}><FileText size={13} />Details</Button>}
                </div>
                <div className="clip-card-tools" aria-label="Clip actions">
                  <button type="button" title="Copy post title and description" aria-label="Copy post title and description" onClick={() => void copyPostCopy(clip)}><Copy size={14} /></button>
                  <a title="Download clip" aria-label="Download clip" href={clipUrl(clip.name)} download><Download size={14} /></a>
                  <button type="button" title="Show in folder" aria-label="Show in folder" onClick={() => void post("reveal-clip-" + clip.name, "/api/reveal", { name: clip.name })}><FolderOpen size={14} /></button>
                  <button type="button" title="Edit clip details" aria-label="Edit clip details" onClick={() => setSelectedClip(clip)}><FileText size={14} /></button>
                  <button type="button" className="clip-card-delete" title="Delete clip" aria-label="Delete clip" onClick={() => deleteClipCard(clip)}><Trash2 size={14} /></button>
                </div>
              </div>
            </article>;
          })}
        </div> : <div className="clip-grid-empty">
          <EmptyState
            icon={published ? BadgeCheck : Clapperboard}
            title={query ? "No matching clips" : published ? "Nothing scheduled yet" : "Your clip library is empty"}
            description={query
              ? "Try another title, file name, or creator."
              : published
                ? "Scheduled posts and completed Zernio posts will appear here after the provider confirms them."
                : "Clips appear here after a source has been processed and a highlight rendered."}
            action={query ? <Button onClick={() => setQuery("")}>Clear search</Button> : undefined}
          />
        </div>}
        <div className="pagination-row">
          <span>Page {currentPage} of {maxPages}</span>
          <div>
            <Button size="small" disabled={workspace.clipOffset <= 0} onClick={() => workspace.setClipOffset(Math.max(0, workspace.clipOffset - pageSize))}><ChevronLeft size={15} />Previous</Button>
            <Button size="small" disabled={workspace.clipOffset + pageSize >= total} onClick={() => workspace.setClipOffset(workspace.clipOffset + pageSize)}>Next<ChevronRight size={15} /></Button>
          </div>
        </div>
      </section>
      {selectedClip ? <aside className="clip-inspector">
        <div className="inspector-head"><strong>Clip details</strong><button className="icon-button" aria-label="Close clip details" onClick={() => setSelectedClip(null)}><X size={16} /></button></div>
        <video className="inspector-video" controls playsInline preload="metadata" src={clipUrl(selectedClip.name)} />
        <div className="inspector-file"><strong>{selectedClip.name}</strong><span>{sizeLabel(selectedClip.size_mb)}</span></div>
        <Field label="Post title"><input maxLength={100} value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Add a title" /></Field>
        <Field label="Post description"><textarea rows={5} maxLength={2200} value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Write a description" /></Field>
        {selectedClip.needs_review ? <div className="inline-confirm" role="status"><strong>AI metadata failed.</strong> This clip needs a successful AI retry or manual title and description before posting.</div> : null}
        <div className="inspector-actions">
          {selectedClip.needs_review ? <Button onClick={() => void retryMetadata(selectedClip)} disabled={!!busy}><Sparkles size={15} />Retry AI title + description</Button> : null}
          <Button kind="primary" onClick={() => void saveMetadata()} disabled={!title.trim() || !description.trim() || !!busy}><Check size={15} />Save details</Button>
          {!published ? <Button onClick={() => void publishClip(selectedClip, title, description)} disabled={postingBlocked || selectedClip.posted || selectedClip.scheduled}><Send size={15} />Publish via Zernio</Button> : null}
        </div>
        <div className="inspector-subactions">
          <a href={clipUrl(selectedClip.name)} download><Download size={14} />Download clip</a>
          <button type="button" onClick={() => void copyPostCopy({ ...selectedClip, title, description })}><Copy size={14} />Copy post copy</button>
          <button onClick={() => void post("reveal-clip", "/api/reveal", { name: selectedClip.name })}><FolderOpen size={14} />Show in folder</button>
        </div>
        <Button kind="danger" size="small" onClick={() => deleteClipCard(selectedClip)}><Trash2 size={14} />Delete clip</Button>
      </aside> : null}
    </div>
    {previewClip ? <div className="clip-preview-overlay" role="presentation" onClick={() => setPreviewClip(null)}>
      <div className="clip-preview-dialog" role="dialog" aria-modal="true" aria-labelledby="clip-preview-title" onClick={(event) => event.stopPropagation()}>
        <video className="clip-preview-player" src={clipUrl(previewClip.name)} controls autoPlay playsInline />
        <aside className="clip-preview-side">
          <div className="clip-preview-head">
            <div>
              <h2 id="clip-preview-title">{previewClip.title || previewClip.name}</h2>
              <span>{previewClip.creator_name || previewClip.source || "Generated clip"} &#183; {sizeLabel(previewClip.size_mb)}</span>
            </div>
            <button className="icon-button" type="button" aria-label="Close clip preview" onClick={() => setPreviewClip(null)}><X size={17} /></button>
          </div>
          <div className="clip-preview-copy">
            <strong>Post description</strong>
            <p>{previewClip.description || previewClip.caption || "No description saved for this clip yet."}</p>
          </div>
          <div className="clip-preview-actions">
            <Button size="small" onClick={() => void copyPostCopy(previewClip)}><Copy size={14} />Copy post copy</Button>
            <a className="button button-secondary button-small" href={clipUrl(previewClip.name)} download><Download size={14} />Download</a>
            <Button kind="primary" size="small" onClick={() => { setSelectedClip(previewClip); setPreviewClip(null); }}><FileText size={14} />Edit details</Button>
            <Button size="small" kind="quiet" onClick={() => setPreviewClip(null)}>Close preview</Button>
          </div>
        </aside>
      </div>
    </div> : null}
    {confirmAutoSchedule && !published ? <div className="inline-confirm" role="alert">
      <span>Schedule all {quantity(workspace.state.ready_total ?? workspace.state.clip_total, "ready clip")} through the enabled Zernio accounts? The default spacing is 5 minutes when no interval is configured. Times use verified internet time and {DEVICE_TIME_ZONE}. Clips move here only after Zernio confirms acceptance.</span>
      <Button kind="primary" size="small" onClick={() => void autoSchedule()} disabled={postingBlocked}>Schedule all</Button>
      <Button size="small" onClick={() => setConfirmAutoSchedule(false)}>Cancel</Button>
    </div> : null}
    {confirm ? <div className="inline-confirm" role="alert">
      <span>{confirm === "all"
        ? published
          ? "Remove all " + quantity(total, "item") + " from StreamSnip? Local videos, thumbnails, metadata and app history will be deleted. Posts already on social accounts will remain there."
          : "Permanently delete all " + quantity(total, "clip") + " in this tab?"
        : published
          ? "Remove the selected item(s) from StreamSnip, including local videos, thumbnails, metadata and app history? Existing social posts will remain live."
          : "Permanently delete the selected clip(s) and their caption files?"}</span>
      <Button kind="danger" size="small" onClick={() => void deleteNow()}>Confirm delete</Button>
      <Button size="small" onClick={() => setConfirm(null)}>Cancel</Button>
    </div> : null}
  </div>;
}

function PublishingPage({ workspace, clip, bulkNames, busy, post, openLibrary }: {
  workspace: Workspace; clip: Clip | null; bulkNames: string[];
  busy: string; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null>; openLibrary: () => void;
}) {
  const pub = workspace.publishing.providers?.zernio || workspace.publishing;
  const [autoPostDraft, setAutoPostDraft] = useState<{ value: boolean; base: boolean } | null>(null);
  const autoPost = autoPostDraft && autoPostDraft.base === Boolean(pub.auto_post)
    ? autoPostDraft.value
    : Boolean(pub.auto_post);
  const [schedule, setSchedule] = useState(String(Math.max(0, num(pub.schedule_minutes, 0))));
  const [visibility, setVisibility] = useState(String(pub.visibility || "public"));
  const [title, setTitle] = useState(clip?.title || "");
  const [description, setDescription] = useState(clip?.description || "");
  const selectedAccounts = workspace.accounts.filter((account) =>
    Boolean(account.posting_enabled) && account.is_active !== false
      && account.provider_enabled !== false,
  );
  const selectedCount = selectedAccounts.length;
  const accountRefs = selectedAccounts.map((account) => ({
    connection_id: account.connection_id,
    account_id: account.id,
  }));
  const saveSettings = async () => {
    const scheduleMinutes = Math.round(Math.max(0, Number(schedule) || 0));
    setSchedule(String(scheduleMinutes));
    try {
      await workspace.savePublishing({ auto_post: autoPost, schedule_minutes: scheduleMinutes, visibility });
    } catch { /* The API layer reports failures. */ }
  };
  const publish = async () => {
    if (!selectedCount) return;
    if (bulkNames.length) await post("publish-batch", "/api/publishing/publish", { names: bulkNames, account_refs: accountRefs });
    else if (clip) await post("publish-one", "/api/publishing/publish-one", { name: clip.name, title, description, account_refs: accountRefs });
  };
  return <div className="page-stack">
    <PageHeading title="Publisher" description={"Manage Zernio connections and schedule posts from internet time in " + DEVICE_TIME_ZONE + "."} actions={<Button onClick={() => void workspace.refreshPublishing()}><RefreshCw size={15} />Refresh status</Button>} />
    <div className="publishing-layout">
      <div className="publishing-main">
        <MultiZernioConnections workspace={workspace} />
        <Panel title="Publisher defaults" description="These options apply to Zernio jobs.">
          <div className="settings-grid"><Field label="YouTube visibility"><select value={visibility} onChange={(event) => setVisibility(event.target.value)}><option value="public">Public</option><option value="unlisted">Unlisted</option><option value="private">Private</option></select></Field><Field label="Queue interval (minutes)" hint={`Scheduled jobs use verified internet time plus this interval, displayed in the device's regional timezone (${DEVICE_TIME_ZONE}). If internet time cannot be confirmed, scheduling stops instead of using an inaccurate clock. When set to 0, Auto schedule uses 5 minutes; per-video Publish sends immediately.`}><input type="number" min="0" step="1" value={schedule} onChange={(event) => setSchedule(event.target.value)} onBlur={() => setSchedule(String(Math.round(Math.max(0, Number(schedule) || 0))))} /></Field></div>
          <Toggle checked={autoPost} onChange={(value) => setAutoPostDraft({ value, base: Boolean(pub.auto_post) })} label="Automatically submit finished clips" description="When enabled, every new finished clip is sent to each account enabled above. The saved title and description go with the same video through each selected connection's own API key." />
          <div className="form-actions"><Button kind="primary" onClick={() => void saveSettings()} disabled={!!busy}><Check size={15} />Save Publisher defaults</Button></div>
        </Panel>
      </div>
      <aside className="publishing-aside">
        <Panel title="Selected clip" description={bulkNames.length ? quantity(bulkNames.length, "clip") + " selected for publishing." : "Choose a clip from the library to prepare a post."}>
          {clip ? <div className="publish-clip-card"><video src={clipUrl(clip.name)} muted playsInline preload="metadata" /><strong>{clip.title || clip.name}</strong><small>{clip.creator_name || clip.source || "Generated clip"} · {sizeLabel(clip.size_mb)}</small></div> : bulkNames.length ? <div className="bulk-selected"><Clapperboard size={20} /><strong>{quantity(bulkNames.length, "clip")}</strong><small>Publishing uses the saved caption metadata for each clip.</small></div> : <EmptyState icon={Video} title="No clip selected" description="Select one or more clips in the library to prepare a publishing job." action={<Button onClick={openLibrary}>Open clip library</Button>} />}
          {clip || bulkNames.length ? <div className="publishing-job-actions">
            {clip ? <><Field label="Post title"><input maxLength={100} value={title} onChange={(event) => setTitle(event.target.value)} /></Field><Field label="Post description"><textarea rows={5} maxLength={2200} value={description} onChange={(event) => setDescription(event.target.value)} /></Field></> : null}
            <Button kind="primary" onClick={() => void publish()} disabled={!selectedCount || !!busy}><Send size={15} />Queue with Zernio</Button>
          </div> : null}
        </Panel>
      </aside>
    </div>
  </div>;
}

function HypeWordsPage({ workspace }: { workspace: Workspace }) {
  const [text, setText] = useState(workspace.words.text);
  const [saving, setSaving] = useState(false);
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !line.startsWith("#"));
  const parsed = lines.map((line) => {
    const parts = line.split("|");
    const phrase = parts[0].trim();
    const score = Number(parts.length > 1 ? parts[1].trim() : "2");
    return { raw: line, phrase, score, valid: !!phrase && parts.length <= 2 && Number.isFinite(score) && score >= 0.1 && score <= 10 };
  });
  const validEntries = parsed.filter((entry) => entry.valid);
  const invalidCount = parsed.length - validEntries.length;
  const save = async () => {
    if (invalidCount) {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone: "error", title: "Fix invalid hype words", message: invalidCount + " line(s) have an invalid phrase or score. Scores must be between 0.1 and 10." } }));
      return;
    }
    setSaving(true); try { await workspace.saveWords(text); } catch { /* API layer reports errors. */ } finally { setSaving(false); }
  };
  return <div className="page-stack">
    <PageHeading title="Hype words" description="Scoring-only phrases help rank moments. They are never inserted into captions or post copy." actions={<Button kind="primary" onClick={() => void save()} disabled={saving}><Check size={15} />Save phrase list</Button>} />
    <div className="settings-layout">
      <div className="settings-main-column"><Panel title="Custom words and phrases" description="One phrase per line. Add an optional score after a vertical bar, for example: no way bro | 3">
        <Field label="Custom phrase list"><textarea className="words-editor" rows={18} value={text} onChange={(event) => setText(event.target.value)} /></Field>
        <div className="save-status"><span>{quantity(validEntries.length, "valid entry", "valid entries")} · {quantity(invalidCount, "invalid line")}</span><span>{saving ? "Saving…" : "Scores: 0.1–10"}</span></div>
        {invalidCount ? <div className="form-error" role="alert">{quantity(invalidCount, "invalid line")}. Use phrase or phrase | score, with a score from 0.1 to 10.</div> : null}
        <div className="hype-preview"><strong>Preview</strong>{validEntries.slice(0, 5).map((entry) => <span key={entry.raw}>{entry.phrase}<small>{entry.score}×</small></span>)}{!validEntries.length ? <small>No valid phrases yet.</small> : null}</div>
        <Button kind="primary" onClick={() => void save()} disabled={saving || invalidCount > 0}><Check size={15} />Save phrase list</Button>
      </Panel></div>
      <aside className="settings-side-column"><Panel title="Built-in scoring vocabulary" description="These built-in terms affect highlight ranking only; they are not caption text.">
        <div className="vocabulary-counts"><div><strong>{count(workspace.words.words.length)}</strong><span>{workspace.words.words.length === 1 ? "Word" : "Words"}</span></div><div><strong>{count(workspace.words.phrases.length)}</strong><span>{workspace.words.phrases.length === 1 ? "Phrase" : "Phrases"}</span></div></div>
        <div className="chip-cloud">{workspace.words.words.slice(0, 24).map((word) => <span key={word}>{word}</span>)}</div>
      </Panel><div className="storage-note"><Info size={16} /><span><strong>Scoring only</strong><small>Matching phrases add weight during highlight detection. They do not become caption text, titles, or descriptions.</small></span></div></aside>
    </div>
  </div>;
}

function isProblemLog(log: LogEntry) {
  const level = String(log.level || "").toLowerCase();
  if (level) return ["error", "fatal", "critical"].includes(level);
  if (log.file_lock) return true;
  return /\b(error|failed|failure|exception|rejected)\b/i.test(log.m);
}
function ActivityPage({ workspace, busy, post }: { workspace: Workspace; busy: string; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null> }) {
  const [filter, setFilter] = useState("");
  const [view, setView] = useState<"all" | "problems">("all");
  const [pageNumber, setPageNumber] = useState(1);
  const pageSize = 50;
  const problemCount = useMemo(() => workspace.logs.filter(isProblemLog).length, [workspace.logs]);
  const filtered = workspace.logs.filter((log) => {
    if (view === "problems" && !isProblemLog(log)) return false;
    return (log.m + " " + log.t).toLowerCase().includes(filter.toLowerCase());
  });
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visibleLogs = filtered.slice().reverse().slice((pageNumber - 1) * pageSize, pageNumber * pageSize);
  return <div className="page-stack">
    <PageHeading title="Activity" description="Messages from capture, transcription, rendering, creator monitors, and publishing." actions={<div className="activity-actions">
      <Button kind="secondary" onClick={() => void apiGetText("/api/log/download").then(async (value) => {
        await navigator.clipboard.writeText(value);
        notifyApp("success", "Activity log copied", "The complete runtime log is on your clipboard.");
      }).catch((error) => notifyApp("error", "Copy log failed", error instanceof Error ? error.message : "Clipboard access was unavailable."))}><Copy size={15} />Copy log</Button>
      <Button kind="secondary" onClick={() => void apiDownload("/api/log/download", "streamsnip.log").catch(() => undefined)}><Download size={15} />Download log</Button>
      <Button kind="secondary" disabled={!!busy} onClick={() => {
        if (window.confirm("Clear all Activity logs? This cannot be undone. Saved clips and recordings will not be affected.")) {
          void workspace.clearLogs().then(() => notifyApp("success", "Activity logs cleared", "The Activity history and downloadable log were cleared."))
            .catch((error) => notifyApp("error", "Clear logs failed", error instanceof Error ? error.message : "The logs could not be cleared."));
        }
      }}><Trash2 size={15} />Clear logs</Button>
    </div>} />
    <Panel title="Engine events" description={quantity(filtered.length, "message") + " shown."} action={<div className="activity-toolbar">
      <div className="activity-filter-tabs" role="tablist" aria-label="Activity filter">
        <button type="button" role="tab" aria-selected={view === "all"} className={view === "all" ? "selected" : ""} onClick={() => { setView("all"); setPageNumber(1); }}>All events</button>
        <button type="button" role="tab" aria-selected={view === "problems"} className={view === "problems" ? "selected" : ""} onClick={() => { setView("problems"); setPageNumber(1); }}>Problems only{problemCount ? <b>{count(problemCount)}</b> : null}</button>
      </div>
      <label className="library-search"><Search size={15} /><input value={filter} onChange={(event) => { setFilter(event.target.value); setPageNumber(1); }} placeholder="Filter events" />{filter ? <button type="button" className="search-clear-btn" aria-label="Clear event filter" onClick={() => setFilter("")}><X size={13} /></button> : null}</label>
    </div>}>
      {filtered.length ? <><div className="activity-list">{visibleLogs.map((log) => <ActivityRow key={log.id} log={log} post={post} busy={busy} />)}</div>
        <div className="pagination-row"><span>Page {pageNumber} of {pageCount} · {quantity(filtered.length, "message")}</span><div><Button size="small" disabled={pageNumber <= 1} onClick={() => setPageNumber((current) => Math.max(1, current - 1))}><ChevronLeft size={15} />Previous</Button><Button size="small" disabled={pageNumber >= pageCount} onClick={() => setPageNumber((current) => Math.min(pageCount, current + 1))}>Next<ChevronRight size={15} /></Button></div></div></> : <EmptyState icon={Activity} title={view === "problems" ? "No problems recorded" : "No activity found"} description={view === "problems" ? "Errors and warnings from capture, AI, or publishing will appear here." : "Engine messages appear here when capture, processing, or publishing work begins."} action={filter ? <Button onClick={() => setFilter("")}>Clear filter</Button> : undefined} />}
    </Panel>
  </div>;
}
function ActivityRow({ log, post, busy }: { log: LogEntry; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null>; busy: string }) {
  const lock = log.file_lock as RecordLike | undefined;
  return <div className={"activity-row" + (isProblemLog(log) ? " is-problem" : "")}><time>{log.t}</time><i /><div><p>{log.m}</p>{lock ? <div className="file-lock-warning"><AlertCircle size={14} /><span>{lock.can_stop === false ? "StreamSnip's own preview server is releasing this file. Close the clip preview and retry." : "Another application is holding this file open."}</span>{lock.can_stop === false ? null : <Button size="small" onClick={() => void post("stop-file-holder", "/api/stop_file_holder", { name: lock.file, pid: lock.pid })} disabled={!!busy || !lock.file || !lock.pid}>Close locking app</Button>}</div> : null}</div></div>;
}

function SettingsPage({ workspace, theme, setTheme, customAccent, setCustomAccent, font, setFont, busy, post, navigate }: { workspace: Workspace; theme: ThemeId; setTheme: (theme: ThemeId) => void; customAccent: string; setCustomAccent: (value: string) => void; font: FontId; setFont: (font: FontId) => void; busy: string; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null>; navigate: (page: PageId) => void }) {
  const [section, setSection] = useState("general");
  const sections: Array<[string, string, LucideIcon]> = [
    ["general", "General", Settings],
    ["appearance", "Appearance", Palette],
  ];
  return <div className="page-stack"><PageHeading title="Settings" description="Manage shared media storage, application housekeeping, and workspace appearance. Processing setup lives in Live Studio." />
    <div className="settings-layout"><nav className="settings-subnav" aria-label="Application settings">{sections.map(([id, label, Icon]) => <button key={id} className={section === id ? "active" : ""} onClick={() => setSection(id)}><Icon size={16} />{label}</button>)}</nav>
      <div className="settings-main-column">
        {section === "general" ? <><GeneralSettings workspace={workspace} busy={busy} post={post} /><Panel title="Capture setup" description="Choose a source, configure creator framing and captions, and set app-wide AI and transcription options in Live Studio."><Button kind="primary" onClick={() => navigate("live")}><Radio size={15} />Open Live Studio</Button></Panel></> : null}
        {section === "appearance" ? <AppearanceSettings theme={theme} setTheme={setTheme} customAccent={customAccent} setCustomAccent={setCustomAccent} font={font} setFont={setFont} /> : null}
      </div>
    </div>
  </div>;
}
function GeneralSettings({ workspace, busy, post }: { workspace: Workspace; busy: string; post: <T,>(key: string, path: string, body?: RecordLike) => Promise<T | null> }) {
  const settings = workspace.settings || {};
  const [componentCheck, setComponentCheck] = useState<RecordLike | null>(null);
  const [componentCheckBusy, setComponentCheckBusy] = useState(false);
  const [componentCheckError, setComponentCheckError] = useState("");
  const checkComponents = async () => {
    setComponentCheckBusy(true);
    setComponentCheckError("");
    try { setComponentCheck(await apiPost<RecordLike>("/api/check_updates", {})); }
    catch (error) { setComponentCheckError(error instanceof Error ? error.message : "Component check failed."); }
    finally { setComponentCheckBusy(false); }
  };
  const [appUpdateBusy, setAppUpdateBusy] = useState(false);
  const [appUpdateError, setAppUpdateError] = useState("");
  const [appUpdateStatus, setAppUpdateStatus] = useState("");
  const [updateConfirmation, setUpdateConfirmation] = useState<null | { kind: "install" | "release"; current: string; latest: string; url: string }>(null);
  const checkAndInstallAppUpdate = async () => {
    setAppUpdateBusy(true);
    setAppUpdateError("");
    setAppUpdateStatus("");
    try {
      const release = await apiPost<RecordLike>("/api/check_app_update", {});
      const current = String(release.current || "unknown");
      const latest = String(release.latest || "unknown");
      if (!release.update) {
        setAppUpdateStatus("StreamSnip AI is up to date (v" + current + ").");
        return;
      }
      const releaseUrl = String(release.url || "https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest");
      if (!release.can_install) {
        setAppUpdateStatus("v" + latest + " is available, but this installation cannot perform a verified in-app update. Open the GitHub release to review the installer.");
        setUpdateConfirmation({ kind: "release", current, latest, url: releaseUrl });
        return;
      }
      setUpdateConfirmation({ kind: "install", current, latest, url: releaseUrl });
    } catch (error) {
      setAppUpdateError(error instanceof Error ? error.message : "The app update could not be completed.");
    } finally {
      setAppUpdateBusy(false);
    }
  };
  const confirmUpdateAction = async () => {
    const pending = updateConfirmation;
    if (!pending) return;
    setUpdateConfirmation(null);
    if (pending.kind === "release") {
      const safeUrl = pending.url.startsWith("https://github.com/sifat-jaman-13/stream-clip-ai/releases/")
        ? pending.url
        : "https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest";
      window.open(safeUrl, "_blank", "noopener,noreferrer");
      return;
    }
    setAppUpdateBusy(true);
    setAppUpdateError("");
    try {
      const update = await apiPost<RecordLike>("/api/install_app_update", {});
      if (!update.pending_restart) throw new Error("The verified installer could not be prepared for restart.");
      setAppUpdateStatus("Installer downloaded and verified. Closing StreamSnip AI to install v" + pending.latest + "?");
      await apiPost("/api/quit", {});
    } catch (error) {
      setAppUpdateError(error instanceof Error ? error.message : "The app update could not be completed.");
    } finally {
      setAppUpdateBusy(false);
    }
  };
  const update = (key: string, value: string | number | boolean) => workspace.updateSettings({ [key]: value });
  return <>
    <Panel title="Shared media folders" description="StreamSnip uses two fixed folders so every clip has one stable location for publishing.">
      <div className="path-field"><Field label="Rendered clips"><input value="Library\\out" readOnly /></Field><Button onClick={() => void post("open-output-folder", "/api/open_folder", {})}><FolderOpen size={14} />Open</Button></div>
      <div className="path-field"><Field label="Source recordings"><input value="Library\\src" readOnly /></Field><Button onClick={() => void post("open-source-folder", "/api/open_src_folder", {})}><FolderOpen size={14} />Open</Button></div>
      <Toggle checked={Boolean(settings.delete_rec)} onChange={(value) => update("delete_rec", value)} label="Delete temporary live recordings after processing" description="Completed live recording chunks may be removed from Library/src after their clips have rendered." />
    </Panel>
    <Panel title="Application updates" description="Check the repository and local components for available updates.">
      <div className="update-actions"><Button onClick={() => void checkAndInstallAppUpdate()} disabled={!!busy || appUpdateBusy}>{appUpdateBusy ? <><RefreshCw size={15} />Checking / installing…</> : <><RefreshCw size={15} />Check & install update</>}</Button><Button onClick={() => void checkComponents()} disabled={componentCheckBusy || !!busy}><RefreshCw size={15} />{componentCheckBusy ? "Checking components…" : "Check components"}</Button><Button onClick={() => void post("update-components", "/api/update_components", {})} disabled={!!busy}><Download size={15} />Update components</Button></div>{componentCheckError ? <div className="inline-error" role="alert">{componentCheckError}</div> : null}{componentCheck ? <div className="component-check-results" role="status"><div className="component-check-heading"><strong>Component check complete</strong><small>{String(componentCheck.checked_at || "")}</small></div>{Array.isArray(componentCheck.items) ? componentCheck.items.map((item: RecordLike) => <div className="component-check-row" key={String(item.name)}><span><strong>{String(item.name)}</strong><small>{String(item.current || "Unknown")} {item.latest && item.latest !== "Unknown" ? "→ " + String(item.latest) : ""}{item.note ? " · " + String(item.note) : ""}</small></span><StatusPill tone={item.update ? "warning" : item.current === "Not installed" || item.current === "Not available" ? "danger" : "success"}>{item.update ? "Update available" : item.current === "Not installed" || item.current === "Not available" ? "Missing" : "Checked"}</StatusPill></div>) : <small>No component details returned.</small>}</div> : null}{appUpdateError ? <div className="inline-error" role="alert">{appUpdateError}</div> : null}{appUpdateStatus ? <div className="save-status" role="status">{appUpdateStatus}</div> : null}
    </Panel>
    <div className="save-status">{workspace.saving ? "Saving…" : workspace.savedAt ? "Saved " + dateLabel(workspace.savedAt / 1000) : "Settings save automatically."}{workspace.saveError ? <span className="danger-text">{workspace.saveError}</span> : null}</div>
    {updateConfirmation ? <div className="update-confirm-overlay" role="presentation" onClick={() => setUpdateConfirmation(null)}><div className="update-confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="update-confirm-title" onClick={(event) => event.stopPropagation()}><h3 id="update-confirm-title">{updateConfirmation.kind === "install" ? "Install StreamSnip AI v" + updateConfirmation.latest + "?" : "Open the official release?"}</h3><p>{updateConfirmation.kind === "install" ? "The verified installer will be downloaded, SHA-256 checked, then StreamSnip AI will close, install the update, and reopen. Your Library and saved settings are preserved." : "This installation cannot run the in-app updater. Open the official GitHub release page to review and download the installer."}</p><div className="update-confirm-actions"><Button onClick={() => setUpdateConfirmation(null)}>Cancel</Button><Button kind="primary" onClick={() => void confirmUpdateAction()} disabled={appUpdateBusy}>{updateConfirmation.kind === "install" ? "Download & install" : "Open release"}</Button></div></div></div> : null}
  </>;
}
function CaptureSettings({ workspace }: { workspace: Workspace }) {
  const settings = workspace.settings || {};
  const update = (patch: Partial<AppSettings>) => workspace.updateSettings(patch);
  return <Panel title="Capture defaults" description="Used when you start a new live or VOD session.">
    <div className="settings-grid">
      <Field label="Clips per batch"><input type="number" min="0" max="10" value={num(settings.clips_per_chunk, 2)} onChange={(event) => update({ clips_per_chunk: Number(event.target.value) })} /></Field>
      <Field label="Batch length (minutes)"><input type="number" min="5" max="15" value={num(settings.chunk_min, 5)} onChange={(event) => update({ chunk_min: Number(event.target.value) })} /></Field>
      <Field label="Seconds before highlight"><input type="number" min="3" max="90" value={num(settings.pre, 20)} onChange={(event) => update({ pre: Number(event.target.value) })} /></Field>
      <Field label="Seconds after highlight"><input type="number" min="3" max="90" value={num(settings.post, 15)} onChange={(event) => update({ post: Number(event.target.value) })} /></Field>
      <Field label="Minimum highlight score"><input type="number" min="0" max="100" step="0.5" value={num(settings.min_score, 70)} onChange={(event) => update({ min_score: Number(event.target.value) })} /></Field>
      <Field label="Capture bitrate (Kbps)"><input type="number" min="8000" max="50000" step="500" value={num(settings.capture_bitrate_kbps, 8000)} onChange={(event) => update({ capture_bitrate_kbps: Number(event.target.value) })} /></Field>
    </div>
    <div className="save-status">{workspace.saving ? "Saving changes…" : "Capture defaults save automatically."}</div>
  </Panel>;
}
function AISetupPage({ workspace }: { workspace: Workspace }) {
  return <div className="page-stack">
    <PageHeading title="AI Setup" description="One app-wide configuration. Your AI provider, model, and speech-to-text engine apply to every creator, live capture, and local VOD." />
    <AISettings workspace={workspace} />
    <SpeechSettings workspace={workspace} />
  </div>;
}

function AISettings({ workspace }: { workspace: Workspace }) {
  const ai = workspace.ai;
  const detectGemini = workspace.detectGemini;
  const updateAI = workspace.updateAI;
  const [secrets, setSecrets] = useState({ gemini_api_key: "", huggingface_token: "", custom_api_key: "" });
  const [models, setModels] = useState<string[]>([]);
  const [geminiModels, setGeminiModels] = useState<string[]>([]);
  const [geminiModelsLoading, setGeminiModelsLoading] = useState(false);
  const [geminiModelsError, setGeminiModelsError] = useState("");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (key: keyof typeof ai, value: string | boolean) => workspace.updateAI({ [key]: value });
  const setSecret = (key: keyof typeof secrets, value: string) => setSecrets((current) => ({ ...current, [key]: value }));
  const refreshGeminiModels = useCallback(async (apiKey = "", quiet = false) => {
    setGeminiModelsLoading(true);
    setGeminiModelsError("");
    try {
      const result = await detectGemini(apiKey);
      const available = result.models || [];
      setGeminiModels(available);
      if (available.length && !available.includes(ai.gemini_model)) {
        updateAI({
          gemini_model: available.includes("gemini-3.1-flash-lite")
            ? "gemini-3.1-flash-lite"
            : available[0],
        });
      }
      if (!quiet) {
        window.dispatchEvent(new CustomEvent("streamsnip:toast", {
          detail: { tone: "success", title: available.length + " Gemini text-generation model(s) loaded from this API key." },
        }));
      }
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "Could not load models from the Gemini API.";
      setGeminiModelsError(message);
      if (!quiet) {
        window.dispatchEvent(new CustomEvent("streamsnip:toast", {
          detail: { tone: "error", title: message },
        }));
      }
    } finally {
      setGeminiModelsLoading(false);
    }
  }, [detectGemini, updateAI, ai.gemini_model]);
  useEffect(() => {
    if (ai.provider !== "gemini" || !ai.gemini_key_set || geminiModels.length) return;
    // oxlint-disable-next-line react/set-state-in-effect -- initial catalog fetch synchronizes saved Gemini settings with the remote API.
    void refreshGeminiModels("", true);
  }, [ai.provider, ai.gemini_key_set, geminiModels.length, refreshGeminiModels]);
  const test = async () => {
    setTesting(true);
    setTestResult({ ok: true, message: "Testing provider connection…" });
    try {
      const result = await workspace.testAI(secrets);
      const next = { ok: result.ok !== false, message: result.message || "Provider test completed." };
      setTestResult(next);
      if (next.ok && ai.provider === "gemini") {
        await refreshGeminiModels(secrets.gemini_api_key, true);
      }
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone: next.ok ? "success" : "error", title: next.message } }));
    } catch (reason) {
      const next = { ok: false, message: reason instanceof Error ? reason.message : "Provider test failed. Check the model, API key, and network." };
      setTestResult(next);
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone: "error", title: next.message } }));
    } finally { setTesting(false); }
  };
  const save = async () => {
    setSaving(true);
    try {
      await workspace.saveAI(secrets);
      setSecrets({ gemini_api_key: "", huggingface_token: "", custom_api_key: "" });
      if (ai.provider === "gemini") await refreshGeminiModels("", true);
    } catch { /* API layer reports errors. */ } finally { setSaving(false); }
  };
  const detect = async () => {
    try {
      const result = await workspace.detectOllama();
      setModels(result.models || []);
      if (!ai.ollama_model && result.models.length) set("ollama_model", result.models[0]);
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: { tone: "success", title: result.models.length + " Ollama model(s) found." } }));
    } catch { /* API layer reports errors. */ }
  };
  return <div className="page-stack compact-stack">
    <Panel title="AI provider" description="One app-wide provider handles viral-moment analysis and AI-written titles and descriptions for every creator. Gemini is the first-run default.">
      <Field label="Provider"><select value={ai.provider} onChange={(event) => set("provider", event.target.value)}><option value="gemini">Google Gemini · recommended default</option><option value="ollama">Ollama · local</option><option value="hooks">Built-in hook words · offline</option><option value="huggingface">Hugging Face</option><option value="custom">Custom OpenAI-compatible API</option></select></Field>
      {ai.provider === "gemini" ? <div className="provider-info"><StatusPill tone={ai.gemini_key_set ? "success" : "warning"}>{ai.gemini_key_set ? "Gemini key saved" : "Gemini API key required"}</StatusPill><small>The same Google Gemini account analyzes viral moments and writes titles and descriptions for every creator. API usage counts against your Google AI quota.</small></div> : null}
      {ai.provider === "ollama" ? <><div className="settings-grid"><Field label="Ollama URL"><input value={ai.ollama_url} onChange={(event) => set("ollama_url", event.target.value)} /></Field><Field label="Model name"><input value={ai.ollama_model} onChange={(event) => set("ollama_model", event.target.value)} /></Field></div><Button onClick={() => void detect()}><RefreshCw size={14} />Detect installed models</Button>{models.length ? <div className="chip-cloud">{models.map((model) => <button key={model} onClick={() => set("ollama_model", model)}>{model}</button>)}</div> : null}</> : null}
      {ai.provider === "gemini" ? <><div className="settings-grid"><Field label="Gemini model" hint="Live list from this API key. The last successful model is tried first; the remaining listed models are fallback choices."><select value={geminiModels.includes(ai.gemini_model) ? ai.gemini_model : ""} onChange={(event) => set("gemini_model", event.target.value)} disabled={geminiModelsLoading || !geminiModels.length}><option value="" disabled>{geminiModelsLoading ? "Loading models from Gemini API…" : geminiModels.length ? "Choose a model" : "Load models from Gemini API"}</option>{geminiModels.map((model) => <option value={model} key={model}>{model}</option>)}</select></Field><div className="field"><span className="field-label">API model list</span><Button onClick={() => void refreshGeminiModels(secrets.gemini_api_key)} disabled={geminiModelsLoading}><RefreshCw size={14} />{geminiModelsLoading ? "Loading…" : "Refresh Gemini models"}</Button><small className="field-hint">{geminiModels.length ? geminiModels.length + " model(s) returned by this API key with generateContent support." : "The list is loaded from Google's API, not a built-in model catalogue."}</small></div></div>{geminiModelsError ? <div className="provider-info" role="alert"><StatusPill tone="danger">Model list unavailable</StatusPill><small>{geminiModelsError}</small></div> : null}<Field label="Gemini API key" hint={ai.gemini_key_set ? "A key is already saved. Leave blank to keep it." : "Stored locally and never returned to the interface."}><input type="password" autoComplete="new-password" value={secrets.gemini_api_key} onChange={(event) => setSecret("gemini_api_key", event.target.value)} placeholder={ai.gemini_key_set ? "Saved key" : "Enter API key"} /></Field></> : null}
      {ai.provider === "huggingface" ? <><Field label="Hugging Face model"><input value={ai.huggingface_model} onChange={(event) => set("huggingface_model", event.target.value)} /></Field><Field label="Hugging Face token" hint={ai.huggingface_token_set ? "A token is already saved. Leave blank to keep it." : "Stored locally and never returned to the interface."}><input type="password" autoComplete="new-password" value={secrets.huggingface_token} onChange={(event) => setSecret("huggingface_token", event.target.value)} placeholder={ai.huggingface_token_set ? "Saved token" : "Enter token"} /></Field></> : null}
      {ai.provider === "custom" ? <><div className="settings-grid"><Field label="API base URL"><input value={ai.custom_api_base} onChange={(event) => set("custom_api_base", event.target.value)} /></Field><Field label="Model"><input value={ai.custom_api_model} onChange={(event) => set("custom_api_model", event.target.value)} /></Field></div><Field label="API key" hint={ai.custom_api_key_set ? "A key is already saved. Leave blank to keep it." : "Optional for local or unauthenticated endpoints."}><input type="password" autoComplete="new-password" value={secrets.custom_api_key} onChange={(event) => setSecret("custom_api_key", event.target.value)} placeholder={ai.custom_api_key_set ? "Saved key" : "Enter API key"} /></Field></> : null}
      <div className="form-actions"><Button kind="primary" onClick={() => void save()} disabled={saving}><Check size={15} />Save AI settings</Button><Button onClick={() => void test()} disabled={testing}><Zap size={15} />{testing ? "Testing…" : "Test provider"}</Button></div>
      {testResult ? <div className="provider-info" role={testResult.ok ? "status" : "alert"}><StatusPill tone={testing ? "warning" : testResult.ok ? "success" : "danger"}>{testing ? "Testing" : testResult.ok ? "Test passed" : "Test failed"}</StatusPill><small>{testResult.message}</small></div> : null}
      <p className="field-hint">Provider secrets are not returned by the public configuration endpoint.</p>
    </Panel>
    <Panel title="Clip metadata" description="AI-generated titles and descriptions are enabled for supported providers."><ToolRow icon={Sparkles} title="AI post copy" detail="Uses transcript text to prepare title and description fields." /><StatusPill tone={workspace.ai.metadata_copy_enabled ? "success" : "neutral"}>{workspace.ai.metadata_copy_enabled ? "Enabled" : "Disabled"}</StatusPill></Panel>
  </div>;
}
function SpeechSettings({ workspace }: { workspace: Workspace }) {
  const settings = workspace.settings || {};
  const [draft, setDraft] = useState({
    transcriber_provider: String(settings.transcriber_provider || "faster-whisper"),
    transcriber_command: String(settings.transcriber_command || ""),
    transcriber_language: String(settings.transcriber_language || "auto"),
    model: String(settings.model || "distil-large-v3"),
  });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [languageError, setLanguageError] = useState("");
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- synchronize the app-wide draft after async settings hydration.
    setDraft({
      transcriber_provider: String(settings.transcriber_provider || "faster-whisper"),
      transcriber_command: String(settings.transcriber_command || ""),
      transcriber_language: String(settings.transcriber_language || "auto"),
      model: String(settings.model || "distil-large-v3"),
    });
  }, [settings.transcriber_provider, settings.transcriber_command, settings.transcriber_language, settings.model]);

  const save = async () => {
    const language = draft.transcriber_language.trim().toLowerCase();
    const validLanguage = language === "auto" || (draft.transcriber_provider === "custom-command"
      ? /^[a-z]{2,3}(-[a-z]{2,4})?$/.test(language)
      : /^[a-z]{2,3}$/.test(language));
    if (!validLanguage) {
      setLanguageError(draft.transcriber_provider === "custom-command"
        ? "Enter auto, a language code, or a locale such as en-US."
        : "Enter auto or a 2–3 letter Whisper language code, such as en or bn.");
      setSaved(false);
      return;
    }
    setLanguageError("");
    setSaving(true);
    setSaved(false);
    try {
      await workspace.saveTranscriberSettings({ ...draft, transcriber_language: language });
      setSaved(true);
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "success",
        title: "Transcriber settings saved",
        message: "This speech-to-text model and provider now apply to every creator.",
      } }));
    } catch {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Transcriber settings were not saved",
        message: workspace.saveError || "Check the settings and try again.",
      } }));
    } finally {
      setSaving(false);
    }
  };

  return <div className="page-stack compact-stack">
    <Panel title="Transcriber model" description="One app-wide speech-to-text configuration. Every creator, live capture, and VOD uses this same transcriber; creator profiles cannot override it.">
      <Field label="Transcription engine">
        <select value={draft.transcriber_provider} onChange={(event) => setDraft((current) => ({ ...current, transcriber_provider: event.target.value }))}>
          <option value="faster-whisper">Faster-Whisper · local GPU/CPU</option>
          <option value="custom-command">Custom command</option>
        </select>
      </Field>
      <div className="settings-grid">
        <Field label="Language">
          <input value={draft.transcriber_language} onChange={(event) => { setDraft((current) => ({ ...current, transcriber_language: event.target.value })); setLanguageError(""); }} placeholder="auto, en, bn, en-US" maxLength={8} pattern="auto|[A-Za-z]{2,3}(-[A-Za-z]{2,4})?" aria-invalid={!!languageError} />
          <small className="field-hint">Faster-Whisper uses auto or a 2–3 letter code (en, bn, hi, ur); custom commands may use a locale such as en-US.</small>
          {languageError ? <small className="inline-error" role="alert">{languageError}</small> : null}
        </Field>
        <Field label="Whisper model">
          <select value={draft.model} onChange={(event) => setDraft((current) => ({ ...current, model: event.target.value }))}>
            {["distil-large-v3", "large-v3-turbo", "medium", "large-v3", "small", "base"].map((model) => <option key={model}>{model}</option>)}
          </select>
        </Field>
      </div>
      {draft.transcriber_provider === "custom-command" ? <Field label="Custom transcription command" hint="Executed by the local engine for every creator.">
        <textarea rows={4} value={draft.transcriber_command} onChange={(event) => setDraft((current) => ({ ...current, transcriber_command: event.target.value }))} />
      </Field> : null}
      <ToolRow icon={Cpu} title="GPU acceleration with CPU fallback" detail="CUDA is used when it works; if GPU initialization or transcription fails, the engine retries on CPU INT8." />
      <div className="form-actions">
        <Button kind="primary" onClick={() => void save()} disabled={saving}><Check size={15} />{saving ? "Saving…" : "Save transcriber settings"}</Button>
        {saved ? <StatusPill tone="success">Saved · app-wide</StatusPill> : null}
      </div>
    </Panel>
  </div>;
}
function RangeSetting({ label, value, min, max, step = 1, onChange }: {
  label: string; value: number; min: number; max: number; step?: number; onChange: (value: number) => void;
}) {
  const display = Number.isInteger(value) ? String(value) : value.toFixed(1);
  return <label className="range-setting"><span><span>{label}</span><strong>{display}%</strong></span><input type="range" min={min} max={max} step={step} value={value} onChange={(event) => onChange(Number(event.target.value))} /></label>;
}

function CaptionSettings({ workspace, mode, target }: { workspace: Workspace; mode: string; target: string }) {
  const settings = workspace.settings || {};
  const update = (patch: Partial<AppSettings>) => workspace.updateSettings(patch);
  const layout = String(settings.layout || "Facecam + game (Twitch)");
  const cropX = num(settings.crop_x, 34.2);
  const cropY = num(settings.crop_y, 0);
  const cropW = num(settings.crop_w, 31.6);
  const cropH = num(settings.crop_h, 100);
  const detectedTag = mode === "live" ? inferCreatorTag(target) : "";
  const highlightColors: Record<string, string> = {
    Yellow: "#EFFF43", Green: "#7CFF5B", Cyan: "#50E8FF", Orange: "#FF9B42", Pink: "#FF45A8",
  };
  const previewHighlightColor = highlightColors[String(settings.color || "Yellow")] || highlightColors.Yellow;
  const setRange = (key: string, value: number) => update({ [key]: value });
  const saveCaptions = async () => {
    try {
      await workspace.saveSettings({ ...settings, captions_configured: true });
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "success", title: "Captions saved", message: "These caption settings are saved for this creator.",
      } }));
    } catch {
      window.dispatchEvent(new CustomEvent("streamsnip:toast", { detail: {
        tone: "error", title: "Captions were not saved", message: workspace.saveError || "Try saving again.",
      } }));
    }
  };
  return <div className="page-stack compact-stack">
    <Panel title="Video layout" description="Output format, layout, crop, and every caption choice are saved separately for the selected creator.">
      <div className="settings-grid"><Field label="Output format"><select value={String(settings.output_format || "9:16")} onChange={(event) => update({ output_format: event.target.value })}>{["9:16", "16:9", "1:1", "4:5"].map((format) => <option key={format}>{format}</option>)}</select></Field><Field label="Layout preset"><select value={String(settings.layout || "Facecam + game (Twitch)")} onChange={(event) => update({ layout: event.target.value })}>{["Facecam + game (Twitch)", "Blur background", "Fill (crop center)", "Selected crop"].map((layout) => <option key={layout}>{layout}</option>)}</select></Field></div>
    </Panel>
    {layout === "Selected crop" ? <Panel title="Selected crop area" description="Set the crop rectangle as percentages of the source frame.">
      <div className="framing-range-grid">
        <RangeSetting label="Left" value={cropX} min={0} max={90} step={0.5} onChange={(value) => setRange("crop_x", value)} />
        <RangeSetting label="Top" value={cropY} min={0} max={90} step={0.5} onChange={(value) => setRange("crop_y", value)} />
        <RangeSetting label="Width" value={cropW} min={10} max={Math.max(10, 100 - cropX)} step={0.5} onChange={(value) => setRange("crop_w", value)} />
        <RangeSetting label="Height" value={cropH} min={10} max={Math.max(10, 100 - cropY)} step={0.5} onChange={(value) => setRange("crop_h", value)} />
      </div>
      <div className="form-actions"><Button onClick={() => update({ crop_x: 34.2, crop_y: 0, crop_w: 31.6, crop_h: 100 })}>Reset crop area</Button></div>
    </Panel> : null}
    <Panel title="Caption style" description="Preset captions are the default. Switch to Custom caption only when you want to override the standard styling and placement.">
      <div className="caption-mode-switch" role="group" aria-label="Caption editing mode">
        <button type="button" className={!settings.subtitle_custom ? "selected" : ""} onClick={() => update({ subtitle_custom: false })}><Check size={14}/>Preset captions <small>Default</small></button>
        <button type="button" className={settings.subtitle_custom ? "selected" : ""} onClick={() => update({ subtitle_custom: true })}><SlidersHorizontal size={14}/>Custom caption</button>
      </div>
      <div className="settings-grid">
        <Field label="Subtitle mode"><select value={String(settings.subtitle_mode || "Karaoke")} onChange={(event) => update({ subtitle_mode: event.target.value })}><option>Karaoke</option><option>Classic</option></select></Field>
        <Field label="Subtitle style"><select value={String(settings.subtitle_style || "GTA Neon")} onChange={(event) => update({ subtitle_style: event.target.value })}>{["GTA Neon", "Classic", "Hormozi", "Neon", "MrBeast", "Minimal", "Fire"].map((style) => <option key={style}>{style}</option>)}</select></Field>
        <Field label="Caption animation"><select value={String(settings.subtitle_animation || "highlight")} onChange={(event) => update({ subtitle_animation: event.target.value })}><option value="highlight">Highlight — keep phrase visible</option><option value="pop_in">Pop-in — build phrase word by word</option><option value="pop_in_line">Pop-in line — animate the whole phrase</option><option value="one_by_one">One by one — show only the current word</option><option value="build_up">Build up — accumulate words without popping</option><option value="full_line">Full line — show the complete phrase</option></select></Field>
        <Field label="Base font size"><input type="number" min="60" max="150" value={num(settings.caption_size, 82)} onChange={(event) => update({ caption_size: Number(event.target.value) })} /></Field>
        <Field label="Words per line"><input type="number" min="1" max="4" value={num(settings.words_per_line, 3)} onChange={(event) => update({ words_per_line: Number(event.target.value) })} /></Field>
        <Field label="Highlight color"><select value={String(settings.color || "Yellow")} onChange={(event) => update({ color: event.target.value })}>{["Yellow", "Green", "Cyan", "Orange", "Pink"].map((color) => <option key={color}>{color}</option>)}</select></Field>
        {!settings.subtitle_custom ? <Field label="Caption location preset"><select value={String(settings.position || "Lower third")} onChange={(event) => update({ position: event.target.value })}><option>Top</option><option>Upper third</option><option>Middle</option><option>Lower third</option><option>Bottom</option></select></Field> : null}
      </div>
      {settings.subtitle_custom ? <div className="settings-grid custom-caption-controls">
        <Field label="Font family"><input value={String(settings.font || "Impact")} onChange={(event) => update({ font: event.target.value })} /></Field>
        <Field label="Custom font size"><input type="number" min="60" max="180" value={num(settings.subtitle_font_size, 100)} onChange={(event) => update({ subtitle_font_size: Number(event.target.value) })} /></Field>
        <Field label="Vertical nudge"><input type="number" min="-400" max="400" value={num(settings.subtitle_nudge, 0)} onChange={(event) => update({ subtitle_nudge: Number(event.target.value) })} /></Field>
        <Field label="Text color"><input type="color" value={String(settings.subtitle_text_color || "#FFFFFF")} onChange={(event) => update({ subtitle_text_color: event.target.value })} /></Field>
        <Field label="Stroke color"><input type="color" value={String(settings.subtitle_stroke_color || "#000000")} onChange={(event) => update({ subtitle_stroke_color: event.target.value })} /></Field>
        <Field label="Position"><select value={String(settings.subtitle_position || "Bottom")} onChange={(event) => update({ subtitle_position: event.target.value })}><option>Top</option><option>Center</option><option>Bottom</option></select></Field>
        <Field label="Alignment"><select value={String(settings.subtitle_alignment || "Center")} onChange={(event) => update({ subtitle_alignment: event.target.value })}><option>Left</option><option>Center</option></select></Field>
      </div> : null}
      <div className="caption-preview-layout">
        <div className="caption-preview-copy">
          <strong>Caption preview</strong>
          <p>{settings.subtitle_custom ? "Custom position and styling are active." : "This preview follows the selected location preset."} The sample updates as you change settings.</p>
          <span className="caption-preview-meta">{String(settings.subtitle_style || "GTA Neon")} · {String(settings.position || "Lower third")} · {String(settings.subtitle_animation || "highlight").replace(/_/g, " ")}</span>
        </div>
        <div className="caption-preview-phone" aria-label="Caption placement preview">
          <div className="caption-preview-top"><span>FACECAM</span></div>
          <div className="caption-preview-game"><span>GAME CAPTURE</span></div>
          <div className={"caption-preview-words style-" + String(settings.subtitle_style || "GTA Neon").toLowerCase().replace(/\s+/g, "-") + " location-" + (settings.subtitle_custom ? String(settings.subtitle_position || "Bottom").toLowerCase() : String(settings.position || "Lower third").toLowerCase().replace(/\s+/g, "-"))}
            style={{ color: settings.subtitle_custom ? String(settings.subtitle_text_color || "#FFFFFF") : "inherit", WebkitTextStroke: settings.subtitle_custom ? "0.5px " + String(settings.subtitle_stroke_color || "#000000") : "0.5px #301045", fontFamily: String(settings.font || "Impact"), fontSize: Math.max(11, num(settings.subtitle_custom ? settings.subtitle_font_size : settings.caption_size, 82) * 0.15) + "px" }}>
            <span>NO WAY</span> <b style={{ color: settings.subtitle_custom ? String(settings.subtitle_text_color || "#FFFFFF") : previewHighlightColor }}>THAT JUST HAPPENED</b>
          </div>
        </div>
      </div>
      {mode === "live" ? <div className="form-actions"><Button kind="primary" onClick={() => void saveCaptions()} disabled={!settings.creator_id || workspace.saving}>Save captions</Button></div> : null}
    </Panel>
    <Panel title="Creator credit and profanity filter" description="Control the credit overlay and how detected profanity is treated.">
      <Field label="Creator credit" hint={settings.streamer_tag ? "Manual creator credit override." : detectedTag ? "Auto-detected as " + detectedTag + ". Edit to set an override; clear the field to return to automatic detection." : "A channel handle is inferred when the source URL exposes one."}><input maxLength={80} value={String(settings.streamer_tag || detectedTag)} onChange={(event) => update({ streamer_tag: event.target.value })} placeholder="Auto-detected from source URL" /></Field>
      <Toggle checked={Boolean(settings.show_tag_video)} onChange={(value) => update({ show_tag_video: value })} label="Show creator tag in the video" />
      <Toggle checked={Boolean(settings.profanity_filter_enabled)} onChange={(value) => update({ profanity_filter_enabled: value })} label="Filter detected profanity" description="Detected words become **** in captions. Only the matching word is replaced in audio; surrounding speech stays unchanged." />
      {settings.profanity_filter_enabled ? <Field label="Audio treatment"><select value={String(settings.profanity_audio_mode || "beep")} onChange={(event) => update({ profanity_audio_mode: event.target.value })}><option value="beep">Beep — replace the word with a tone</option><option value="mute">Mute — silence the word</option></select><small className="field-hint">Applied only to detected word timestamps. Beep is the default.</small></Field> : null}
      <Field label="Additional words and phrases to filter"><textarea rows={5} value={String(settings.profanity_filter_words || "")} onChange={(event) => update({ profanity_filter_words: event.target.value })} placeholder="Add one word or phrase per line" /><small className="field-hint">Built-in profanity coverage is included automatically. Add streamer-specific spellings or phrases here, one per line.</small></Field>
    </Panel>
  </div>;
}
function AppearanceSettings({ theme, setTheme, customAccent, setCustomAccent, font, setFont }: {
  theme: ThemeId;
  setTheme: (theme: ThemeId) => void;
  customAccent: string;
  setCustomAccent: (value: string) => void;
  font: FontId;
  setFont: (font: FontId) => void;
}) {
  const selectedTheme = themes.find((item) => item.id === theme) || themes[0];
  return <Panel title="Workspace appearance" description="Choose one of twelve curated palettes and customize your accent color. Appearance is saved on this device.">
    <div className="theme-grid">{themes.map((item) => <button key={item.id} className={"theme-card" + (theme === item.id ? " selected" : "")} onClick={() => setTheme(item.id)}>
      <span className="theme-preview"><i style={{ background: item.colors[0] }} /><i style={{ background: item.colors[1] }} /><i style={{ background: item.colors[item.colors.length - 1] }} /></span><span className="theme-card-copy"><strong>{item.name}</strong><small>{item.description}</small></span>{theme === item.id ? <CheckCircle2 size={17} /> : null}
    </button>)}</div>

    <div className="theme-accent-picker">
      <div className="theme-accent-copy">
        <label htmlFor="settings-workspace-accent">Custom accent color</label>
        <small>Primary actions and selected controls use this color. Status colors remain unchanged.</small>
      </div>
      <input
        id="settings-workspace-accent"
        type="color"
        aria-label="Choose custom accent color"
        value={customAccent || selectedTheme.colors[selectedTheme.colors.length - 1]}
        onChange={(event) => setCustomAccent(event.target.value)}
      />
      <button type="button" className="theme-accent-reset" onClick={() => setCustomAccent("")} disabled={!customAccent}>
        Reset to theme
      </button>
    </div>
    <div className="theme-font-picker settings-font-picker">
      <label htmlFor="settings-workspace-font">Application font</label>
      <select id="settings-workspace-font" value={font} onChange={(event) => setFont(event.target.value as FontId)}>
        {fontGroups.map((group) => <optgroup key={group.label} label={group.label}>{group.items.map((item) => <option key={item.id} value={item.id}>{item.name}{item.id === "jetbrains-mono" ? " · Default" : ""}</option>)}</optgroup>)}
      </select>
      <small>Three bundled families are included: JetBrains Mono, Manrope, and Inter. Other choices use fonts installed on Windows.</small>
      <span className="theme-font-preview" style={{ fontFamily: (fontOptions.find((item) => item.id === font) || fontOptions[0]).family }}>The quick brown fox · StreamSnip AI</span>
    </div>
  </Panel>;
}
function HelpPage({ navigate }: { navigate: (page: PageId) => void }) {
  return <div className="page-stack">
    <PageHeading title="Help & how-to" description="Setup walkthroughs, workflow guides, troubleshooting, and what each part of StreamSnip AI does." />
    <Panel title="Quick start: first clip" description="Follow this order the first time you use the app.">
      <ol className="help-steps">
        <li><strong>Connect your sources.</strong> Add Twitch or YouTube profiles in Creators, then open Live Studio and check the creators you want to capture together (up to ten). Choose Video / Twitch VOD to paste a public Twitch VOD URL or browse for a local video.</li>
        <li><strong>Set up AI.</strong> In AI Setup, choose Gemini (recommended API provider), add your Google AI Studio API key, choose a model, and use Test provider. Keep a model that passes; it remains selected for future jobs.</li>
        <li><strong>Choose transcription.</strong> In AI Setup, choose the app-wide Faster-Whisper engine, model, and language. Speech recognition runs locally; the speech model may download the first time.</li>
        <li><strong>Set framing and captions.</strong> Open the Framing tab in Live Studio and load a still frame. Drag the pink facecam box and cyan game-capture box independently, then save both regions. In Captions, choose one of five location presets or switch to Custom caption and review the placement preview.</li>
        <li><strong>Start processing.</strong> Press Start selected for the checked live creators, or Start capture for one focused creator or local video. Watch capture activity in Live Studio and Activity.</li>
        <li><strong>Review and publish.</strong> Open Clip library, edit the TXT-backed title/description, then use Publisher to manage Zernio destinations.</li>
      </ol>
      <Button kind="primary" onClick={() => navigate("ai-setup")}>Open AI Setup <ArrowRight size={14} /></Button>
    </Panel>
    <div className="help-grid">
      <Panel title="Live Studio multi-source capture" description="Capture several saved Twitch or YouTube creators together."><p>Select up to ten creator profiles and press Start selected. Every source has its own capture worker and uses its saved framing/captions, while AI and transcription settings remain shared. Stop selected affects only the checked active sources; other captures continue.</p><Button onClick={() => navigate("live")}>Live Studio</Button></Panel>
      <Panel title="Recorded video / VOD" description="Process a Twitch VOD link or local video."><p>Paste a Twitch VOD URL or choose a local video file, then press Start processing. The engine transcribes the video, analyzes transcript windows, then renders selected moments. Keep enough disk space for source and output files.</p><Button onClick={() => navigate("live")}>File processing setup</Button></Panel>
      <Panel title="Gemini model selection, retries & title fallback" description="Gemini is the default app-wide provider. A model that works is kept active instead of rotating on every clip."><p>StreamSnip remembers the last successful Gemini model for the current API key and selected model. It tries that known-good model first on later jobs, and only moves to another available Gemini text model after repeated failures. Each model gets up to three API attempts before rotation. This preference is shared by viral-moment analysis and clip metadata during the app session.</p><p>For clip titles and descriptions, Gemini gets three complete title-and-description generation attempts. If those do not produce valid copy, it gets two title-only attempts. If those also fail, StreamSnip uses the selected highlight's detected hook words as the title and <code>#clip #reels #shorts</code> as the description. A metadata failure does not silently switch the copy job to Ollama or another provider.</p><p>Viral-moment analysis has its own configured fallback-provider path. Provider selection is app-wide in AI Setup and is shared by all creators.</p></Panel>
      <Panel title="Creators & multi-source capture" description="Save channels and manage independent live captures."><p>Add a Twitch or YouTube channel in Creators. Select multiple saved channels in Live Studio to capture up to ten sources at once, or start/stop a single capture from Creators. Each capture uses its creator-specific framing and caption settings. All rendered clips are in Library/out and all source recordings are in Library/src. Removing a profile does not delete existing media.</p><Button onClick={() => navigate("creators")}>Manage creators</Button></Panel>
      <Panel title="Transcription & captions" description="Speech recognition and visual subtitle rendering."><p>Faster-Whisper uses your PC and compatible NVIDIA GPU acceleration. Larger models can improve recognition but use more VRAM and time. Facecam (pink) and game capture (cyan) are independent source-frame regions in Live Studio. Caption placement offers Top, Upper third, Middle, Lower third, and Bottom presets; Custom caption exposes manual size, color, stroke, alignment, and nudge controls.</p><Button onClick={() => navigate("ai-setup")}>Configure AI and transcription</Button></Panel>
      <Panel title="Clip library & metadata" description="Find, edit, and organize generated clips."><p>Clips include a video and matching text metadata. Gemini, Ollama, Hugging Face, and compatible custom models generate both title and description from the clip transcript. Built-in Hook words mode uses its strongest matched phrase as the title and a conservative transcript-based description. Search the library, preview, edit title/description, open the containing folder, or download. The Scheduled view records Zernio-confirmed scheduled posts and completed posts.</p><Button onClick={() => navigate("clips")}>Open clip library</Button></Panel>
      <Panel title="Publisher" description="Zernio scheduling and publishing."><p>Configure up to five Zernio connections, discover accounts, enable posting destinations, and save scheduling defaults.</p><Button onClick={() => navigate("publishing")}>Publisher settings</Button></Panel>
      <Panel title="Settings & component checks" description="Storage, app updates, and runtime versions."><p>Settings controls output/recording folders and appearance. Check app update queries the latest GitHub release. Check components reads installed FFmpeg, Python package versions and the selected Whisper model cache; it is read-only and does not install anything. Update components changes packages and may download the speech model—review the confirmation first.</p><Button onClick={() => navigate("settings")}>Open Settings</Button></Panel>
      <Panel title="Troubleshooting" description="Common issues and where to look."><p><strong>Source won’t open:</strong> verify the URL, stream is live/public, and Streamlink/FFmpeg are available. <strong>AI test fails:</strong> check API key, model availability, quota, and network; review Activity. <strong>Clips are missing:</strong> check output folder and Activity errors. <strong>Slow processing:</strong> use a smaller Whisper model, reduce parallel workload, and check GPU/VRAM. <strong>Disk full:</strong> move output/recording folders in Settings.</p><Button onClick={() => navigate("activity")}>Open Activity log</Button></Panel>
    </div>
  </div>;
}
function AboutPage() {
  return <div className="page-stack">
    <PageHeading title="About StreamSnip AI" description="A local-first creator clipping workspace." />
    <Panel title="Application" description="StreamSnip AI connects live monitoring, transcription, AI-assisted highlight detection, video rendering, and publishing handoff.">
      <div className="about-brand"><span className="brand-mark"><Clapperboard size={22} /></span><span><strong>StreamSnip AI</strong><small>Creator Studio · Local workspace</small></span></div>
      <p>The Python engine handles capture and processing on this computer. The interface reads engine state from the local API; provider credentials stay in local configuration.</p>
      <div className="project-links"><a href="https://github.com/sifat-jaman-13/stream-clip-ai" target="_blank" rel="noreferrer"><ExternalLink size={15} />GitHub source</a><a href="https://github.com/sifat-jaman-13/stream-clip-ai/releases/latest" target="_blank" rel="noreferrer"><ExternalLink size={15} />Latest release</a></div>
    </Panel>
  </div>;
}
