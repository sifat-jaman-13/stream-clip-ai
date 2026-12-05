import type { Creator, DashboardState } from "./types";

declare global {
  interface Window {
    __STREAMSNIP_TOKEN__?: string;
    pywebview?: {
      api?: {
        get_session_token?: () => Promise<string>;
        read_clipboard_text?: () => Promise<string>;
        close_window?: () => Promise<boolean>;
      };
    };
  }
}

let tokenPromise: Promise<string> | null = null;

async function waitForNativeSessionBridge(): Promise<(() => Promise<string>) | null> {
  const current = window.pywebview?.api?.get_session_token;
  if (current) return current.bind(window.pywebview?.api);
  const nativeExpected = new URLSearchParams(window.location.search).get("native") === "1";
  if (!window.pywebview && !nativeExpected) return null;
  await new Promise<void>((resolve) => {
    const finish = () => resolve();
    window.addEventListener("pywebviewready", finish, { once: true });
    window.setTimeout(finish, 5000);
  });
  const ready = window.pywebview?.api?.get_session_token;
  return ready ? ready.bind(window.pywebview?.api) : null;
}

async function getToken(): Promise<string> {
  if (window.__STREAMSNIP_TOKEN__) return window.__STREAMSNIP_TOKEN__;
  if (!tokenPromise) {
    tokenPromise = (async () => {
      const nativeBootstrap = await waitForNativeSessionBridge();
      if (nativeBootstrap) {
        const token = await nativeBootstrap();
        if (!token) throw new Error("Could not establish the native app session.");
        // The Python native shell bootstraps the API token outside WebView2's
        // cookie jar. Present that established token from the browser once so
        // the backend can issue the HttpOnly cookie used by native media tags.
        const mediaSession = await fetch("/api/session", {
          cache: "no-store",
          credentials: "same-origin",
          headers: { "X-Token": token },
        });
        if (!mediaSession.ok) {
          throw new Error("Could not establish the browser media session.");
        }
        window.__STREAMSNIP_TOKEN__ = token;
        return token;
      }
      // Browser-only development is supported on non-Windows platforms. The
      // packaged Windows app must obtain its token through the native bridge.
      const response = await fetch("/api/session", {
        cache: "no-store",
        headers: { "X-Requested-With": "StreamSnipAI" },
      });
      if (!response.ok) throw new Error("Could not establish a local app session.");
      const payload = (await response.json()) as { token: string };
      window.__STREAMSNIP_TOKEN__ = payload.token;
      return payload.token;
    })().catch((reason) => {
      tokenPromise = null;
      throw reason;
    });
  }
  return tokenPromise;
}

function invalidateSessionToken(staleToken: string) {
  if (window.__STREAMSNIP_TOKEN__ === staleToken) {
    delete window.__STREAMSNIP_TOKEN__;
  }
  tokenPromise = null;
}

export async function readClipboardText(): Promise<string> {
  const nativeRead = window.pywebview?.api?.read_clipboard_text;
  if (nativeRead) return nativeRead.call(window.pywebview?.api);
  if (!navigator.clipboard?.readText) {
    throw new Error("Clipboard access is unavailable. Use Ctrl+V in the video link field.");
  }
  return navigator.clipboard.readText();
}

export async function checkEngineHealth(): Promise<boolean> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 2500);
  try {
    const response = await fetch("/api/health", { cache: "no-store", headers: { "X-Requested-With": "StreamSnipAI" }, signal: controller.signal });
    if (!response.ok) return false;
    const payload = (await response.json()) as { status?: string };
    return payload.status === "ok";
  } finally {
    window.clearTimeout(timeout);
  }
}

async function refreshSessionToken(staleToken: string): Promise<string> {
  invalidateSessionToken(staleToken);
  return getToken();
}

const makeWindowLeaseId = () =>
  typeof window.crypto?.randomUUID === "function"
    ? window.crypto.randomUUID()
    : "window-" + Date.now() + "-" + Math.random().toString(36).slice(2);

export function installWindowLeaseLifecycle(): () => void {
  if (typeof window === "undefined") return () => undefined;

  let leaseId = makeWindowLeaseId();
  let active = false;
  let disposed = false;
  let controller: AbortController | null = null;
  let sessionToken = window.__STREAMSNIP_TOKEN__ || "";

  const reportWindowOpen = () => {
    void apiPost("/api/window/open", {}).catch(() => undefined);
  };

  const stopLeaseStream = () => {
    active = false;
    controller?.abort();
    controller = null;
  };

  const reportWindowClosed = (closingLeaseId: string) => {
    const token = sessionToken || window.__STREAMSNIP_TOKEN__ || "";
    if (!token) return;
    void fetch("/api/window/closing?id=" + encodeURIComponent(closingLeaseId), {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Token": token },
      body: JSON.stringify({ id: closingLeaseId }),
      keepalive: true,
    }).catch(() => undefined);
  };

  const startLeaseStream = () => {
    if (active || disposed) return;
    active = true;
    const streamController = new AbortController();
    controller = streamController;

    void (async () => {
      try {
        sessionToken = sessionToken || await getToken();
        while (active && !disposed && controller === streamController) {
          try {
            let response = await fetch(
              "/api/window/lease?id=" + encodeURIComponent(leaseId),
              {
                headers: { "X-Token": sessionToken },
                cache: "no-store",
                signal: streamController.signal,
              },
            );
            if (response.status === 403) {
              sessionToken = await refreshSessionToken(sessionToken);
              response = await fetch(
                "/api/window/lease?id=" + encodeURIComponent(leaseId),
                {
                  headers: { "X-Token": sessionToken },
                  cache: "no-store",
                  signal: streamController.signal,
                },
              );
            }
            if (!response.ok || !response.body) {
              throw new Error("The app window lease could not be established.");
            }
            const reader = response.body.getReader();
            while (active && !disposed && controller === streamController) {
              const part = await reader.read();
              if (part.done) break;
            }
          } catch {
            if (!active || disposed || streamController.signal.aborted) break;
            await new Promise((resolve) => window.setTimeout(resolve, 350));
          }
        }
      } catch {
        // A failed token bootstrap must release the active guard. Otherwise a
        // later pageshow is ignored and this window never renews its lease.
        if (controller === streamController) {
          active = false;
          controller = null;
        }
      }
    })();
  };

  const onPageShow = () => {
    if (!active) leaseId = makeWindowLeaseId();
    reportWindowOpen();
    startLeaseStream();
  };

  const onPageHide = () => {
    const closingLeaseId = leaseId;
    stopLeaseStream();
    reportWindowClosed(closingLeaseId);
  };

  reportWindowOpen();
  startLeaseStream();
  window.addEventListener("pageshow", onPageShow);
  window.addEventListener("pagehide", onPageHide);

  return () => {
    const closingLeaseId = leaseId;
    disposed = true;
    stopLeaseStream();
    window.removeEventListener("pageshow", onPageShow);
    window.removeEventListener("pagehide", onPageHide);
    reportWindowClosed(closingLeaseId);
  };
}

export async function apiGet<T>(path: string): Promise<T> {
  let token = await getToken();
  const send = (sessionToken: string) => fetch(path, {
    cache: "no-store",
    headers: { "X-Token": sessionToken },
  });
  let response = await send(token);
  if (response.status === 403) {
    // A restarted engine invalidates the process token; refresh once, just as POST does.
    token = await refreshSessionToken(token);
    response = await send(token);
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = (payload as { error?: string }).error || ("Request failed (" + response.status + ")");
    throw new Error(message);
  }
  return payload as T;
}

export async function apiGetText(path: string): Promise<string> {
  let token = await getToken();
  const send = (sessionToken: string) => fetch(path, {
    cache: "no-store",
    headers: { "X-Token": sessionToken },
  });
  let response = await send(token);
  if (response.status === 403) {
    token = await refreshSessionToken(token);
    response = await send(token);
  }
  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(detail || ("Request failed (" + response.status + ")"));
  }
  return response.text();
}

type AppToastTone = "success" | "error" | "info";
type AppToastDetail = { tone: AppToastTone; title: string; message?: string };

export async function apiDownload(path: string, filename: string): Promise<void> {
  const label = path === "/api/log/download" ? "Download activity log" : "Download file";
  try {
    let token = await getToken();
    const send = (sessionToken: string) => fetch(path, {
      cache: "no-store",
      headers: { "X-Token": sessionToken },
    });
    let response = await send(token);
    if (response.status === 403) {
      token = await refreshSessionToken(token);
      response = await send(token);
    }

    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      const message = (payload as { error?: string }).error || ("Download failed (" + response.status + ")");
      throw new Error(message);
    }

    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    notifyApp("success", label + " started", "Saved as " + filename + ".");
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : "The local app server could not prepare the download.";
    notifyApp("error", label + " failed", message);
    throw reason;
  }
}

const actionLabels: Record<string, string> = {
  "/api/start": "Start capture",
  "/api/stop": "Stop capture",
  "/api/creators/add": "Add creator monitor",
  "/api/creators/remove": "Remove creator monitor",
  "/api/creators/start": "Start creator capture",
  "/api/creators/stop": "Stop creator capture",
  "/api/creators/start-many": "Start selected creator captures",
  "/api/creators/stop-many": "Stop selected creator captures",
  "/api/creators/stop-capture": "Stop creator capture",
  "/api/delete": "Delete clip",
  "/api/delete_many": "Delete selected clips",
  "/api/delete_all": "Delete clips",
  "/api/publishing/publish": "Queue publishing",
  "/api/publishing/publish-one": "Queue clip publishing",
  "/api/clip-metadata": "Save clip metadata",
  "/api/reveal": "Open clip location",
  "/api/ai/settings": "Save AI settings",
  "/api/ai/test": "Test AI provider",
  "/api/quit": "Quit StreamSnip AI",
};

const quietSuccessPaths = new Set([
  "/api/settings", // Debounced autosave: keep the UI quiet unless it fails.
  "/api/client-log",
  "/api/log/clear",
  "/api/quit", // The shutdown overlay is the success feedback for this action.
  "/api/window/open",
  "/api/window/closing",
  "/api/publishing/accounts", // Account refresh is a read operation.
  "/api/publishing/account", // Connection toggles update UI state directly.
  "/api/publishing/disconnect", // Disconnect state is reflected in Publisher.
  "/api/publishing/sync-posts", // Sync reports its own result in the page.
]);

export function notifyApp(tone: AppToastTone, title: string, message = "") {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<AppToastDetail>("streamsnip:toast", {
    detail: { tone, title, message },
  }));
}

function actionLabel(path: string) {
  return actionLabels[path] || path.split("/").filter(Boolean).pop()?.replace(/[-_]/g, " ") || "App action";
}

function reportClientAction(token: string, level: "info" | "error", path: string, message: string) {
  if (!token || path === "/api/client-log") return;
  void fetch("/api/client-log", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Token": token },
    body: JSON.stringify({ level, action: path, message: message.slice(0, 400) }),
    keepalive: true,
  }).catch(() => undefined);
}

export async function apiPost<T>(path: string, body: unknown = {}): Promise<T> {
  const label = actionLabel(path);
  const shouldReportFailures = !["/api/client-log", "/api/window/open", "/api/window/closing"].includes(path);
  const shouldReportSuccess = shouldReportFailures && !quietSuccessPaths.has(path);
  let token: string;
  try {
    token = await getToken();
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : "Could not establish a local app session.";
    notifyApp("error", label + " failed", message);
    throw reason;
  }

  let response: Response;
  const send = (sessionToken: string) => fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Token": sessionToken },
    body: JSON.stringify(body),
  });
  try {
    response = await send(token);
    // A 403 means this process token expired after an engine restart. The API
    // rejects it before dispatching the action, so one fresh-token retry is safe.
    if (response.status === 403) {
      token = await refreshSessionToken(token);
      response = await send(token);
    }
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : "The local app server could not be reached.";
    notifyApp("error", label + " failed", message);
    if (shouldReportFailures) reportClientAction(token, "error", path, message);
    throw reason;
  }

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = (payload as { error?: string }).error || ("Request failed (" + response.status + ")");
    notifyApp("error", label + " failed", message);
    if (shouldReportFailures) reportClientAction(token, "error", path, message);
    throw new Error(message);
  }

  const failedItems = (payload as { failed?: unknown } | null)?.failed;
  if (Array.isArray(failedItems) && failedItems.length > 0) {
    const first = failedItems[0] && typeof failedItems[0] === "object"
      ? failedItems[0] as { name?: unknown; error?: unknown }
      : {};
    const deleted = Number((payload as { deleted?: unknown } | null)?.deleted || 0);
    const message = `${deleted} clip(s) deleted; ${failedItems.length} could not be deleted. ${String(first.name || "Clip")}: ${String(first.error || "Windows could not release this file.")}`;
    notifyApp("error", label + " partially completed", message);
    if (shouldReportFailures) reportClientAction(token, "error", path, message);
    return payload as T;
  }

  if (!quietSuccessPaths.has(path)) {
    const queuedPublishing = ["/api/publishing/publish", "/api/publishing/publish-one"].includes(path);
    const message = queuedPublishing
      ? "Queued by the local engine. Check Activity for the final per-platform result."
      : path === "/api/start"
        ? "The capture engine accepted the start request."
        : path === "/api/stop"
          ? "The capture engine accepted the stop request."
          : "Completed successfully.";
    notifyApp("success", label + (queuedPublishing ? " queued" : " completed"), message);
  }
  if (shouldReportSuccess) reportClientAction(token, "info", path, label + " accepted by the local API.");
  return payload as T;
}

export async function loadDashboard(tab: "clips" | "scheduled" | "review", since: number, offset = 0) {
  const [state, creatorResponse] = await Promise.all([
    apiGet<DashboardState>(
      "/api/state?since=" + since + "&clip_offset=" + offset + "&clip_tab=" + tab,
    ),
    apiGet<{ creators: Creator[] }>("/api/creators"),
  ]);
  return { state, creators: creatorResponse.creators };
}
