import assert from "node:assert/strict";
import { test } from "node:test";
import { elapsedAtTime, prioritizeDashboardCreators, resolveDashboardCapture } from "../src/dashboardCapture.ts";
import { resolveFocusedCreatorId } from "../src/liveStudioState.ts";
import type { Creator, DashboardState } from "../src/types.ts";

test("Dashboard elapsed display advances every second from the latest snapshot while active", () => {
  assert.equal(elapsedAtTime(125, true, 1000, 1001), 126);
  assert.equal(elapsedAtTime(125, true, 1000, 1005), 130);
  assert.equal(elapsedAtTime(125, false, 1000, 1005), 125);
  assert.equal(elapsedAtTime(125, true, 1005, 1002), 125);
});

const emptyState: DashboardState = {
  running: false, stopping: false, mode: null, phase: "idle",
  status: "No active capture", progress: 0,
  posting: { active: false, total: 0, completed: 0, current: "", errors: 0 },
  logs: [], last_id: 0, session: { clips: 0, chunks: 0, elapsed: 0 },
  clips: [], clip_total: 0, ready_total: 0, review_total: 0,
  posted_total: 0, scheduled_total: 0,
};

test("Dashboard treats an independent Live Studio creator worker as an active capture", () => {
  const creators: Creator[] = [{
    id: "ohnepixel", name: "ohnepixel", target: "https://www.twitch.tv/ohnepixel",
    running: true, phase: "recording", status: "Recording... 62 MB captured",
    capture_started_at: 1000, clips: 0, chunks: 1,
  }];
  const summary = resolveDashboardCapture(emptyState, creators, 1125);
  assert.equal(summary.running, true);
  assert.equal(summary.phase, "recording");
  assert.equal(summary.status, "Recording... 62 MB captured");
  assert.equal(summary.mode, "live");
  assert.equal(summary.elapsed, 125);
  assert.equal(summary.creatorCount, 1);
  assert.equal(summary.creatorNames[0], "ohnepixel");
  assert.equal(summary.clips, 0);
  assert.equal(summary.chunks, 1);
});

test("Dashboard aggregates elapsed time, clips, chunks, and names for parallel live captures", () => {
  const creators: Creator[] = [
    { id: "a", name: "Creator A", target: "https://twitch.tv/a", running: true, phase: "recording", capture_started_at: 1000, clips: 2, chunks: 1 },
    { id: "b", name: "Creator B", target: "https://twitch.tv/b", running: true, phase: "transcribing", capture_started_at: 1040, clips: 1, chunks: 2 },
  ];
  const summary = resolveDashboardCapture(emptyState, creators, 1125);
  assert.equal(summary.running, true);
  assert.equal(summary.creatorCount, 2);
  assert.deepEqual(summary.creatorNames, ["Creator A", "Creator B"]);
  assert.equal(summary.elapsed, 125);
  assert.equal(summary.clips, 3);
  assert.equal(summary.chunks, 3);
  assert.equal(summary.phase, "transcribing");
});

test("Dashboard preserves the original global single-source session values", () => {
  const state: DashboardState = {
    ...emptyState, running: true, mode: "file", phase: "rendering",
    status: "Rendering VOD", progress: 45,
    session: { clips: 4, chunks: 2, elapsed: 360 },
  };
  const summary = resolveDashboardCapture(state, [], 1200);
  assert.equal(summary.running, true);
  assert.equal(summary.mode, "file");
  assert.equal(summary.status, "Rendering VOD");
  assert.equal(summary.phase, "rendering");
  assert.equal(summary.elapsed, 360);
  assert.equal(summary.clips, 4);
  assert.equal(summary.chunks, 2);
});

test("Dashboard combines an active VOD session with independent Live Studio captures", () => {
  const state: DashboardState = {
    ...emptyState, running: true, mode: "file", phase: "transcribing",
    status: "Transcribing VOD", progress: 35,
    session: { clips: 4, chunks: 2, elapsed: 360 },
  };
  const creators: Creator[] = [{
    id: "ohnepixel", name: "ohnepixel", target: "https://twitch.tv/ohnepixel",
    running: true, phase: "recording", capture_started_at: 1000, clips: 1, chunks: 3,
  }];
  const summary = resolveDashboardCapture(state, creators, 1125);
  assert.equal(summary.running, true);
  assert.equal(summary.mode, "file");
  assert.equal(summary.status, "Transcribing VOD");
  assert.equal(summary.elapsed, 360);
  assert.equal(summary.creatorCount, 2);
  assert.deepEqual(summary.creatorNames, ["ohnepixel"]);
  assert.equal(summary.clips, 5);
  assert.equal(summary.chunks, 5);
  assert.match(summary.subtitle, /ohnepixel/);
});

test("Dashboard returns idle when there is neither a global session nor a live creator worker", () => {
  const summary = resolveDashboardCapture(emptyState, [
    { id: "a", name: "Creator A", target: "https://twitch.tv/a", running: false, phase: "offline" },
  ], 1200);
  assert.equal(summary.running, false);
  assert.equal(summary.elapsed, null);
  assert.equal(summary.creatorCount, 0);
});

test("Dashboard remains active during a polling race when the legacy live source flag is present", () => {
  const summary = resolveDashboardCapture(emptyState, [
    {
      id: "legacy-live", name: "Legacy Live Creator", target: "https://twitch.tv/live",
      running: false, capture_active: true, phase: "recording", status: "Recording live source",
    },
  ], 1200);
  assert.equal(summary.running, true);
  assert.equal(summary.mode, "live");
  assert.equal(summary.creatorCount, 1);
  assert.equal(summary.phase, "recording");
  assert.equal(summary.creatorNames[0], "Legacy Live Creator");
  assert.match(summary.status, /Recording live source/);
});

test("Dashboard puts active creators before idle saved profiles and keeps order within each group", () => {
  const creators: Creator[] = [
    { id: "idle-a", name: "Idle A", target: "https://twitch.tv/idle-a", running: false },
    { id: "active-worker", name: "Active Worker", target: "https://twitch.tv/active-worker", running: true },
    { id: "idle-b", name: "Idle B", target: "https://twitch.tv/idle-b", running: false },
    { id: "active-source", name: "Active Source", target: "https://twitch.tv/active-source", capture_active: true },
  ];
  assert.deepEqual(
    prioritizeDashboardCreators(creators).map((creator) => creator.id),
    ["active-worker", "active-source", "idle-a", "idle-b"],
  );
});

test("Dashboard activity ordering uses the same global-session active predicate as the capture card", () => {
  const creators: Creator[] = [
    { id: "idle", name: "Idle", target: "https://twitch.tv/idle", running: false, capture_active: false },
    { id: "global-live", name: "Global live source", target: "https://twitch.tv/global-live", running: false, capture_active: false },
  ];
  const ordered = prioritizeDashboardCreators(creators, (creator) =>
    creator.id === "global-live" || Boolean(creator.running || creator.capture_active),
  );
  assert.deepEqual(ordered.map((creator) => creator.id), ["global-live", "idle"]);
});

test("Live Studio restores the saved profile for the channel URL before a stale remembered creator ID", () => {
  const creators = [
    { id: "previous", target: "https://www.twitch.tv/loserfruit" },
    { id: "same-channel", target: "https://www.twitch.tv/ohnepixel" },
  ];
  assert.equal(resolveFocusedCreatorId(creators, {
    settingsCreatorId: "previous",
    settingsTarget: "https://www.twitch.tv/loserfruit",
    preferredId: "previous",
    currentTarget: "https://twitch.tv/ohnepixel/live",
  }), "same-channel");
});

test("Live Studio preserves active creator focus but lets the current URL override stale pinned/preferred IDs", () => {
  const creators = [
    { id: "active", target: "https://www.twitch.tv/ohnepixel" },
    { id: "preferred", target: "https://www.twitch.tv/loserfruit" },
  ];
  assert.equal(resolveFocusedCreatorId(creators, {
    activeId: "active",
    preferredId: "preferred",
    currentTarget: "https://twitch.tv/ohnepixel/live",
  }), "active");
  assert.equal(resolveFocusedCreatorId(creators, {
    pinnedId: "preferred",
    preferredId: "preferred",
    currentTarget: "https://twitch.tv/ohnepixel/live",
  }), "active");
  assert.equal(resolveFocusedCreatorId(creators, {
    pinnedId: "preferred",
  }), "preferred");
});
