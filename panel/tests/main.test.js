import assert from "node:assert/strict";
import test from "node:test";

import { createFakeEnv, createStrictWindow, flushMicrotasks } from "./fake_browser.js";

async function withStrictWindow(env, run) {
  const hadWindow = Object.prototype.hasOwnProperty.call(globalThis, "window");
  const previousWindow = globalThis.window;
  globalThis.window = createStrictWindow(env);
  try {
    await run();
  } finally {
    if (hadWindow) {
      globalThis.window = previousWindow;
    } else {
      delete globalThis.window;
    }
  }
}

test("main.js uruchamia startPanel z wywołaniami window zachowującymi właściwy odbiornik this", async () => {
  const env = createFakeEnv();
  await withStrictWindow(env, async () => {
    await import("../static/main.js");

    assert.equal(env.eventSources.length, 1);
    assert.equal(env.eventSources[0].url, "/api/events");

    env.eventSources[0].emitEvent("state", {
      device_id: "dev-main",
      broker_connected: true,
      status: "online",
      led_state: "OFF",
    });

    env.fetch.enqueueJson(202, { accepted: true });
    env.document.getElementById("led-on-btn").click();
    await flushMicrotasks();

    assert.equal(env.fetch.calls.length, 1);
    assert.deepEqual(env.clock.pendingDelays(), [5000]);

    env.eventSources[0].emitEvent("state", {
      device_id: "dev-main",
      broker_connected: true,
      status: "online",
      led_state: "ON",
    });
    assert.equal(env.clock.pendingCount(), 0);

    env.eventSources[0].emitError(2);
    assert.deepEqual(env.clock.pendingDelays(), [3000]);

    env.document.setVisibility("visible");
    assert.equal(env.clock.pendingCount(), 0);
    assert.equal(env.eventSources.length, 2);
  });
});
