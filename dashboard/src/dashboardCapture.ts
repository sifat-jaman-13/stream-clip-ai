import type { Creator, DashboardState } from "./types";

export interface DashboardCaptureSummary {
  running: boolean;
  phase: string;
  status: string;
  mode: string | null;
  progress: number;
  elapsed: number | null;
  clips: number;
  chunks: number;
  creatorCount: number;
  creatorNames: string[];
  subtitle: string;
}

/** Advance a dashboard elapsed-time snapshot locally while its session is active. */
export function elapsedAtTime(
  snapshotElapsed: number,
  running: boolean,
  snapshotAtSeconds: number,
  nowSeconds: number,
): number {
  const base = Math.max(0, Math.floor(numberOrZero(snapshotElapsed)));
  if (!running) return base;
  const delta = Math.max(0, Math.floor(numberOrZero(nowSeconds) - numberOrZero(snapshotAtSeconds)));
  return base + delta;
}

const numberOrZero = (value: unknown): number => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
};

/** Keep active Live Studio sources visible in the Dashboard's short activity list. */
export function prioritizeDashboardCreators(
  creators: Creator[],
  isActive: (creator: Creator) => boolean = (creator) =>
    Boolean(creator.running || creator.capture_active || creator.capture_stopping),
): Creator[] {
  return creators
    .map((creator, index) => ({
      creator,
      index,
      active: isActive(creator),
    }))
    .sort((left, right) => Number(right.active) - Number(left.active) || left.index - right.index)
    .map((entry) => entry.creator);
}

const activeCreatorWorkers = (creators: Creator[]) =>
  creators.filter((creator) => Boolean(creator.running));

const elapsedForWorkers = (workers: Creator[], nowSeconds: number): number | null => {
  const starts = workers
    .map((creator) => numberOrZero(creator.capture_started_at))
    .filter((value) => value > 0);
  return starts.length
    ? Math.max(0, Math.floor(nowSeconds - Math.min(...starts)))
    : null;
};

const phaseForWorkers = (workers: Creator[]): string => {
  const phaseOrder = ["stopping", "rendering", "analyzing", "transcribing", "recording", "waiting"];
  return phaseOrder.find((candidate) =>
    workers.some((creator) => String(creator.phase || "").toLowerCase() === candidate),
  ) || String(workers[0]?.phase || "recording");
};

const creatorNamesFor = (creators: Creator[]): string[] =>
  creators.map((creator) => String(creator.name || creator.id || "").trim()).filter(Boolean);

/**
 * The global /api/state session covers the original single-source workflow.
 * Live Studio independent creator workers are reported by /api/creators, so
 * the Dashboard aggregates both sources instead of treating a false global
 * state.running flag as proof that no capture is active.
 */
export function resolveDashboardCapture(
  state: DashboardState,
  creators: Creator[],
  nowSeconds = Date.now() / 1000,
): DashboardCaptureSummary {
  const workers = activeCreatorWorkers(creators);
  const workerNames = creatorNamesFor(workers);
  const workerElapsed = elapsedForWorkers(workers, nowSeconds);
  const workerClips = workers.reduce((total, creator) => total + numberOrZero(creator.clips), 0);
  const workerChunks = workers.reduce((total, creator) => total + numberOrZero(creator.chunks), 0);

  if (state.running) {
    const legacyCreatorNames = creatorNamesFor(
      creators.filter((creator) => creator.capture_active && !creator.running),
    );
    const names = [...new Set([...legacyCreatorNames, ...workerNames])];
    const additionalSources = workers.length;
    const subtitle = state.mode === "file" ? "Processing a video file" : "Recording a live stream";
    return {
      running: true,
      phase: state.phase || "recording",
      status: state.status || "Capture running",
      mode: state.mode,
      progress: Math.max(numberOrZero(state.progress), ...workers.map((creator) => numberOrZero(creator.progress))),
      elapsed: Math.max(numberOrZero(state.session.elapsed), workerElapsed || 0),
      clips: numberOrZero(state.session.clips) + workerClips,
      chunks: numberOrZero(state.session.chunks) + workerChunks,
      creatorCount: 1 + additionalSources,
      creatorNames: names,
      subtitle: subtitle + (names.length ? " | " + names.join(", ") : ""),
    };
  }

  // /api/state and /api/creators are polled in parallel. During a short
  // transition, the creator endpoint may report the main live source as
  // capture_active before /api/state reports running=true. Do not show Idle
  // for that source while the two snapshots converge.
  const legacySources = creators.filter((creator) => creator.capture_active && !creator.running);
  const activeSources = [...workers, ...legacySources];
  if (!activeSources.length) {
    return {
      running: false,
      phase: state.phase || "idle",
      status: state.status || "No active capture",
      mode: state.mode,
      progress: 0,
      elapsed: null,
      clips: 0,
      chunks: 0,
      creatorCount: 0,
      creatorNames: [],
      subtitle: "Choose a live source or a recorded video to begin.",
    };
  }

  const creatorNames = creatorNamesFor(activeSources);
  const creatorCount = activeSources.length;
  const status = creatorCount === 1
    ? String(activeSources[0].status || "").trim() || "Live Studio capture active"
    : String(creatorCount) + " live creator captures active";
  const nameSummary = creatorNames.slice(0, 3).join(", ");
  const remaining = creatorCount - Math.min(creatorCount, 3);
  const subtitle = "Live Studio: " + nameSummary + (remaining > 0 ? " + " + remaining + " more" : "");

  return {
    running: true,
    phase: phaseForWorkers(activeSources),
    status,
    mode: "live",
    progress: Math.max(0, ...activeSources.map((creator) => numberOrZero(creator.progress))),
    elapsed: workerElapsed,
    clips: workerClips,
    chunks: workerChunks,
    creatorCount,
    creatorNames,
    subtitle,
  };
}
