import assert from "node:assert/strict";
import { test } from "node:test";
import { checkEngineHealth } from "../src/api.ts";
import { creatorInitial, quantity } from "../src/uiText.ts";
import { creatorTargetKey } from "../src/creatorTarget.ts";
import { buildZernioConnectionSavePayload } from "../src/features/publishing/zernioForm.ts";
import { apiDownload } from "../src/api.ts";

const fox = "\u{1F98A}";
const technologist = "\u{1F469}\u{1F3FD}\u{200D}\u{1F4BB}";

test("creatorInitial preserves emoji code points and normalizes ordinary names", () => {
  assert.equal(creatorInitial(`${fox} Fox`), fox);
  assert.equal(creatorInitial("  dana  "), "D");
  assert.equal(creatorInitial(`${technologist} Priya`), "\u{1F469}");
  assert.equal(creatorInitial("   "), "C");
  assert.equal(creatorInitial(null), "C");
});

test("quantity uses singular wording for exactly one", () => {
  assert.equal(quantity(1, "clip"), "1 clip");
  assert.equal(quantity(0, "message"), "0 messages");
  assert.equal(quantity(2, "message"), "2 messages");
  assert.equal(quantity(1, "ready clip"), "1 ready clip");
  assert.equal(quantity(2, "ready clip"), "2 ready clips");
  assert.equal(quantity(2, "valid entry", "valid entries"), "2 valid entries");
  assert.equal(quantity(Number.NaN, "file"), "0 files");
});

test("saving one Zernio card does not submit another unsaved key or its draft selection", () => {
  const payload = buildZernioConnectionSavePayload({
    drafts: [
      { id: "slot-1", label: "Edited but not saved", apiKey: "", saved: true },
      { id: "slot-2", label: "Second brand", apiKey: "  key-two  ", saved: false },
      { id: "slot-3", label: "Third brand", apiKey: "key-three", saved: false },
    ],
    savedConnections: [
      { id: "slot-1", label: "Saved first brand", accounts: [{ id: "same-account", posting_enabled: true }] },
    ],
    accountsByConnection: new Map([
      ["slot-1", [{ id: "same-account", posting_enabled: true }]],
      ["slot-2", [{ id: "same-account", posting_enabled: false }]],
    ]),
    postingSelections: {
      "slot-1:same-account": false,
      "slot-2:same-account": true,
    },
    targetConnectionId: "slot-2",
  });

  assert.deepEqual(payload, [
    {
      id: "slot-1",
      label: "Saved first brand",
      accounts: [{ id: "same-account", posting_enabled: true }],
    },
    {
      id: "slot-2",
      label: "Second brand",
      api_key: "key-two",
      accounts: [{ id: "same-account", posting_enabled: true }],
    },
  ]);
});

test("saving a replacement key preserves every other saved connection without mixing account IDs", () => {
  const payload = buildZernioConnectionSavePayload({
    drafts: [
      { id: "slot-1", label: "First brand", apiKey: "replacement-one", saved: true },
      { id: "slot-2", label: "Second brand changed locally", apiKey: "", saved: true },
      { id: "slot-3", label: "Unconfigured", apiKey: "", saved: false },
    ],
    savedConnections: [
      { id: "slot-1", label: "First brand", accounts: [{ id: "shared-id", posting_enabled: true }] },
      { id: "slot-2", label: "Second brand", accounts: [{ id: "shared-id", posting_enabled: false }] },
    ],
    accountsByConnection: new Map([
      ["slot-1", [{ id: "shared-id", posting_enabled: true }]],
      ["slot-2", [{ id: "shared-id", posting_enabled: false }]],
    ]),
    postingSelections: { "slot-2:shared-id": true },
    targetConnectionId: "slot-1",
  });

  assert.equal(payload.length, 2);
  assert.equal(payload[0].api_key, "replacement-one");
  assert.equal("api_key" in payload[1], false);
  assert.equal(payload[1].label, "Second brand");
  assert.deepEqual(payload[0].accounts, [{ id: "shared-id", posting_enabled: true }]);
  assert.deepEqual(payload[1].accounts, [{ id: "shared-id", posting_enabled: false }]);
});

test("creator target keys normalize Twitch casing, www, trailing slashes, and tracking query", () => {
  assert.equal(
    creatorTargetKey("https://www.twitch.tv/Test_Channel/?ref=sidebar"),
    creatorTargetKey("http://twitch.tv/test_channel"),
  );
  assert.equal(
    creatorTargetKey("https://m.twitch.tv/test_channel/live"),
    creatorTargetKey("https://twitch.tv/test_channel"),
  );
});

test("creator target keys recognize equivalent YouTube video URLs without merging different videos", () => {
  assert.equal(
    creatorTargetKey("https://youtu.be/AbCdEf12345?t=38"),
    creatorTargetKey("https://www.youtube.com/watch?v=AbCdEf12345&si=tracking"),
  );
  assert.notEqual(
    creatorTargetKey("https://youtube.com/watch?v=AbCdEf12345"),
    creatorTargetKey("https://youtube.com/watch?v=OtherVideo123"),
  );
});

test("creator target keys recognize equivalent YouTube channel URLs and keep platforms distinct", () => {
  assert.equal(
    creatorTargetKey("https://www.youtube.com/@Creator/live"),
    creatorTargetKey("https://m.youtube.com/@creator/"),
  );
  assert.notEqual(
    creatorTargetKey("https://twitch.tv/same_name"),
    creatorTargetKey("https://youtube.com/@same_name"),
  );
  assert.equal(
    creatorTargetKey("https://youtube.com/channel/UCAbCdEf123/live"),
    creatorTargetKey("https://www.youtube.com/channel/UCAbCdEf123"),
  );
});

test("authenticated log download sends the app token and starts a named browser download", async () => {
  const windowDescriptor = Object.getOwnPropertyDescriptor(globalThis, "window");
  const documentDescriptor = Object.getOwnPropertyDescriptor(globalThis, "document");
  const originalFetch = globalThis.fetch;
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;
  let requestHeaders: Record<string, string> | undefined;
  let capturedBlob: Blob | null = null;
  const anchor = {
    href: "",
    download: "",
    style: { display: "" },
    clicked: false,
    removed: false,
    click() { this.clicked = true; },
    remove() { this.removed = true; },
  };

  Object.defineProperty(globalThis, "window", {
    configurable: true,
    value: {
      __STREAMSNIP_TOKEN__: "unit-test-token",
      dispatchEvent: () => true,
      setTimeout: (callback: () => void) => {
        callback();
        return 0;
      },
    },
  });
  Object.defineProperty(globalThis, "document", {
    configurable: true,
    value: {
      createElement: (tag: string) => {
        assert.equal(tag, "a");
        return anchor;
      },
      body: { appendChild: () => undefined },
    },
  });
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    requestHeaders = init?.headers as Record<string, string> | undefined;
    return new Response("StreamSnip activity log", {
      status: 200,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }) as typeof fetch;
  URL.createObjectURL = ((blob: Blob) => {
    capturedBlob = blob;
    return "blob:streamsnip-test";
  }) as typeof URL.createObjectURL;
  URL.revokeObjectURL = (() => undefined) as typeof URL.revokeObjectURL;

  try {
    await apiDownload("/api/log/download", "streamsnip.log");

    assert.equal(requestHeaders?.["X-Token"], "unit-test-token");
    assert.equal(anchor.download, "streamsnip.log");
    assert.equal(anchor.href, "blob:streamsnip-test");
    assert.equal(anchor.clicked, true);
    assert.equal(anchor.removed, true);
    assert.equal(await capturedBlob?.text(), "StreamSnip activity log");
  } finally {
    globalThis.fetch = originalFetch;
    if (windowDescriptor) Object.defineProperty(globalThis, "window", windowDescriptor);
    else Reflect.deleteProperty(globalThis, "window");
    if (documentDescriptor) Object.defineProperty(globalThis, "document", documentDescriptor);
    else Reflect.deleteProperty(globalThis, "document");
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
  }
});


test("engine health is true only when the local health endpoint reports ok", async () => {
  const oldFetch = globalThis.fetch;
  const oldWindow = globalThis.window;
  let requestHeaders: HeadersInit | undefined;
  Object.defineProperty(globalThis, "window", { configurable: true, value: { setTimeout, clearTimeout } });
  try {
    globalThis.fetch = (async (_input, init) => { requestHeaders = init?.headers; return new Response(JSON.stringify({ status: "ok" }), { status: 200 }); }) as typeof fetch;
    assert.equal(await checkEngineHealth(), true);
    assert.deepEqual(requestHeaders, { "X-Requested-With": "StreamSnipAI" });
    globalThis.fetch = (async () => new Response(JSON.stringify({ status: "starting" }), { status: 503 })) as typeof fetch;
    assert.equal(await checkEngineHealth(), false);
  } finally {
    globalThis.fetch = oldFetch;
    Object.defineProperty(globalThis, "window", { configurable: true, value: oldWindow });
  }
});
