import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { themes, resolveThemeId } from "../src/theme.ts";
import { resolveFocusedCreatorId } from "../src/liveStudioState.ts";

const dashboardRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const projectRoot = resolve(dashboardRoot, "..");
const appSource = readFileSync(resolve(dashboardRoot, "src/App.tsx"), "utf8");
const appCss = readFileSync(resolve(dashboardRoot, "src/App.css"), "utf8");
const docsHtml = readFileSync(resolve(projectRoot, "docs/index.html"), "utf8");
const docsScript = readFileSync(resolve(projectRoot, "docs/assets/site.js"), "utf8");
const docsCss = readFileSync(resolve(projectRoot, "docs/assets/site.css"), "utf8");
const userGuide = readFileSync(resolve(projectRoot, "docs/USER_GUIDE.md"), "utf8");

const creators = [
  { id: "active", target: "https://www.twitch.tv/active" },
  { id: "preferred", target: "https://www.twitch.tv/preferred" },
  { id: "saved", target: "https://www.youtube.com/@saved" },
];

test("a stale pinned creator cannot hide a currently active creator", () => {
  assert.equal(resolveFocusedCreatorId(creators, {
    pinnedId: "deleted-profile",
    activeId: "active",
    preferredId: "preferred",
    settingsCreatorId: "saved",
  }), "active");
});

test("a valid pinned creator remains focused ahead of remembered settings when no capture is active", () => {
  assert.equal(resolveFocusedCreatorId(creators, {
    pinnedId: "preferred",
    preferredId: "saved",
    settingsCreatorId: "saved",
  }), "preferred");
});

test("creator focus falls through stale hints and matches the saved target", () => {
  assert.equal(resolveFocusedCreatorId(creators, {
    pinnedId: "deleted-profile",
    activeId: "deleted-active",
    preferredId: "deleted-preference",
    settingsCreatorId: "deleted-settings-id",
    settingsTarget: "https://youtube.com/@SAVED/",
  }), "saved");
});

test("the workspace exposes all twelve curated theme identifiers", () => {
  const ids = themes.map((theme) => theme.id);
  assert.equal(ids.length, 12);
  assert.equal(new Set(ids).size, 12);
  for (const id of ids) {
    assert.ok(
      appCss.includes('html[data-theme="' + id + '"]') || appCss.includes("html[data-theme='" + id + "']"),
      id + " must have a CSS theme",
    );
  }
});

test("saved theme aliases migrate to the canonical Odysseus identifiers", () => {
  assert.equal(resolveThemeId("odysseus"), "odysseus-dark");
  assert.equal(resolveThemeId("odysseus-dark"), "odysseus-dark");
  assert.equal(resolveThemeId("odysseas"), "odysseus-paper");
  assert.equal(resolveThemeId("odysseus-paper"), "odysseus-paper");
  assert.equal(resolveThemeId("github"), "github");
  assert.equal(resolveThemeId("nord"), "nord");
  assert.equal(resolveThemeId("unknown-theme"), "studio-dark");
});

test("every public theme choice is registered in JavaScript and has a CSS palette", () => {
  const choices = [...docsHtml.matchAll(/<button[^>]*data-theme-choice="([^"]+)"/g)].map((match) => match[1]);
  assert.equal(choices.length, 13, "the system option plus twelve palettes must be present");
  for (const choice of choices) {
    assert.ok(docsScript.includes(choice + ":") || docsScript.includes('"' + choice + '":'), choice + " must have a website theme name");
    if (choice !== "system") {
      assert.ok(docsCss.includes('html[data-theme="' + choice + '"]'), choice + " must have a website CSS palette");
    }
  }
});

test("legacy website theme preferences migrate to canonical palette IDs", () => {
  assert.match(docsScript, /odysseus\s*:\s*"odysseus-dark"/);
  assert.match(docsScript, /odysseas\s*:\s*"odysseus-paper"/);
});

test("Live Studio exposes all five pre-capture setup tabs and keeps AI setup out of Settings", () => {
  assert.match(appSource, /id:\s*"capture",\s*label:\s*"Capture"/);
  assert.match(appSource, /id:\s*"framing",\s*label:\s*"Framing"/);
  assert.match(appSource, /id:\s*"ai",\s*label:\s*"AI provider"/);
  assert.match(appSource, /id:\s*"transcription",\s*label:\s*"Transcription"/);
  assert.match(appSource, /id:\s*"captions",\s*label:\s*"Captions"/);
  const settingsStart = appSource.indexOf("function SettingsPage(");
  const settingsEnd = appSource.indexOf("function GeneralSettings(", settingsStart);
  const settingsComponent = appSource.slice(settingsStart, settingsEnd);
  assert.doesNotMatch(settingsComponent, /ai-provider|transcriber/);
});

test("aggregate Live Studio status never claims idle while sources are capturing", () => {
  assert.match(appSource, /activeLiveCaptures > 0 \? activeLiveCaptures \+ " capturing" : "No active session"/);
  assert.match(appSource, /activeLiveCaptures > 0 \? activeLiveCaptures \+ " capturing" : "Ready"/);
  assert.doesNotMatch(appSource, /selectedCreatorCapturing \? "Live" : "\?"/);
});

test("Help and the User Guide send shared AI and transcription setup to Live Studio", () => {
  assert.doesNotMatch(appSource, /Settings &gt; AI provider|Settings &gt; Transcriber model/);
  assert.match(appSource, /Live Studio &gt; AI provider/);
  assert.match(appSource, /Live Studio &gt; Transcription/);
  assert.doesNotMatch(userGuide, /Settings > AI provider|Settings > Transcriber model/);
  assert.match(userGuide, /Live Studio > AI provider/);
  assert.match(userGuide, /Live Studio > Transcription/);
});

test("language validation labels describe the actual two-to-three-letter rule", () => {
  assert.doesNotMatch(appSource, /2\?3/);
  assert.match(appSource, /2–3 letter/);
});

test("Live Studio creator cards keep long names, status pills, and actions in separate non-overlapping tracks", () => {
  assert.match(appCss, /Prevent creator identity[\s\S]*?\.live-creator-option\s*\{[^}]*display:\s*grid/s);
  assert.match(appCss, /\.live-creator-option-copy\s*\{[^}]*min-width:\s*0/s);
  assert.match(appCss, /\.live-creator-option-copy strong\s*\{[^}]*overflow:\s*hidden/s);
  assert.match(appCss, /\.live-creator-option\s*>\s*\.status-pill\s*\{[^}]*flex:\s*0 0 auto/s);
  assert.match(appCss, /\.live-creator-option\s*>\s*\.button\s*\{[^}]*flex:\s*0 0 auto/s);
});

test("page navigation resets the page scroll position to keep headings and summary cards visible", () => {
  assert.match(appSource, /const pageContentRef = useRef<HTMLElement \| null>\(null\)/);
  assert.match(appSource, /pageContentRef\.current\?\.scrollTo\(\{ top: 0, left: 0, behavior: "auto" \}\)/);
  assert.match(appSource, /<main className="page-content" ref=\{pageContentRef\}>/);
});

test("Dashboard prioritizes all active capture sources before limiting the activity preview to five rows", () => {
  assert.match(appSource, /const creators = prioritizeDashboardCreators\([\s\S]*?isCreatorCaptureActive\(creator, workspace\)/);
  assert.match(appSource, /creators\.slice\(0,\s*5\)\.map\(\(creator/);
});

test("Live Studio starts a saved channel from its own profile without writing stale shared settings over it", () => {
  assert.match(appSource, /const sourceIdentity = mode === "live" \? creatorTargetKey\(source\) : ""/);
  assert.match(appSource, /workspace\.creators\.find\(\(creator\) => creatorTargetKey\(creator\.target\) === sourceIdentity\)/);
  assert.match(appSource, /if \(!matchingCreator\) await workspace\.saveSettings\(captureConfig\)/);
  assert.match(appSource, /if \(mode !== "live"\) update\(\{ target: value, creator_id: "" \}\)/);
  assert.match(appSource, /creatorProfileLoaded/);
});
