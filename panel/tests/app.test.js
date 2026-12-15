import assert from "node:assert/strict";
import test from "node:test";

import { startPanel } from "../static/app.js";
import { createFakeEnv, flushMicrotasks } from "./fake_browser.js";

function emitOnlineState(source, ledState = "OFF", deviceId = "dev-01") {
  source.emitEvent("state", {
    device_id: deviceId,
    broker_connected: true,
    status: "online",
    led_state: ledState,
  });
}

test("startPanel otwiera /api/events i renderuje stan początkowy oraz migawkę online i offline", () => {
  const env = createFakeEnv();
  startPanel(env);

  assert.equal(env.eventSources.length, 1);
  assert.equal(env.eventSources[0].url, "/api/events");
  assert.equal(env.document.getElementById("connection-status").textContent, "Łączenie z panelem…");
  assert.equal(env.document.getElementById("device-id").textContent, "");
  assert.equal(env.document.getElementById("device-status").textContent, "nieznany");
  assert.equal(env.document.getElementById("led-state").textContent, "nieznany");
  assert.equal(env.document.getElementById("led-on-btn").disabled, true);
  assert.equal(env.document.getElementById("led-off-btn").disabled, true);
  assert.equal(env.document.getElementById("publish-submit-btn").disabled, true);

  env.eventSources[0].emitEvent("state", {
    device_id: "dev-01",
    broker_connected: true,
    status: "offline",
    led_state: "OFF",
  });
  assert.equal(env.document.getElementById("connection-status").textContent, "Połączono z brokerem");
  assert.equal(env.document.getElementById("device-id").textContent, "dev-01");
  assert.equal(env.document.getElementById("device-status").textContent, "offline");
  assert.equal(env.document.getElementById("led-state").textContent, "wyłączona");
  assert.equal(env.document.getElementById("led-on-btn").disabled, true);
  assert.equal(env.document.getElementById("led-off-btn").disabled, true);
  assert.equal(env.document.getElementById("publish-submit-btn").disabled, false);

  emitOnlineState(env.eventSources[0], "ON");
  assert.equal(env.document.getElementById("device-status").textContent, "online");
  assert.equal(env.document.getElementById("led-state").textContent, "włączona");
  assert.equal(env.document.getElementById("led-on-btn").disabled, false);
  assert.equal(env.document.getElementById("led-off-btn").disabled, false);
});

test("polecenie diody czeka na pasujące zdarzenie state i nie potwierdza się innym stanem", async () => {
  const env = createFakeEnv();
  startPanel(env);
  const source = env.eventSources[0];
  emitOnlineState(source, "OFF");

  env.fetch.enqueueJson(202, { accepted: true });
  env.document.getElementById("led-on-btn").click();
  await flushMicrotasks();

  assert.equal(env.fetch.calls.length, 1);
  assert.equal(env.fetch.calls[0].url, "/api/led");
  assert.equal(env.fetch.calls[0].options.headers["Content-Type"], "application/json");
  assert.equal(env.fetch.calls[0].options.body, JSON.stringify({ state: "ON" }));
  assert.equal(env.document.getElementById("led-state").textContent, "wyłączona");
  assert.equal(
    env.document.getElementById("led-feedback").textContent,
    "Wysłano, czekam na potwierdzenie urządzenia…",
  );
  assert.equal(env.document.getElementById("led-on-btn").disabled, true);
  assert.equal(env.document.getElementById("led-off-btn").disabled, true);

  emitOnlineState(source, "OFF");
  assert.equal(env.document.getElementById("led-on-btn").disabled, true);
  assert.equal(
    env.document.getElementById("led-feedback").textContent,
    "Wysłano, czekam na potwierdzenie urządzenia…",
  );

  emitOnlineState(source, "ON");
  assert.equal(env.document.getElementById("led-state").textContent, "włączona");
  assert.equal(env.document.getElementById("led-feedback").textContent, "");
  assert.equal(env.document.getElementById("led-on-btn").disabled, false);
  assert.equal(env.clock.pendingCount(), 0);
});

test("brak potwierdzenia diody po 5000 ms pokazuje komunikat, a spóźnione potwierdzenie go kasuje", async () => {
  const env = createFakeEnv();
  startPanel(env);
  const source = env.eventSources[0];
  emitOnlineState(source, "OFF");

  env.fetch.enqueueJson(202, { accepted: true });
  env.document.getElementById("led-on-btn").click();
  await flushMicrotasks();

  env.clock.advance(4999);
  assert.equal(
    env.document.getElementById("led-feedback").textContent,
    "Wysłano, czekam na potwierdzenie urządzenia…",
  );
  assert.equal(env.document.getElementById("led-on-btn").disabled, true);

  env.clock.advance(1);
  assert.equal(
    env.document.getElementById("led-feedback").textContent,
    "Brak potwierdzenia od urządzenia.",
  );
  assert.equal(env.document.getElementById("led-on-btn").disabled, false);
  assert.equal(env.document.getElementById("led-off-btn").disabled, false);

  emitOnlineState(source, "ON");
  assert.equal(env.document.getElementById("led-feedback").textContent, "");
});

test("błąd polecenia diody kończy oczekiwanie, nie jest nadpisywany po 5000 ms i znika po pasującym state", async () => {
  const env = createFakeEnv();
  startPanel(env);
  const source = env.eventSources[0];
  emitOnlineState(source, "OFF");

  env.fetch.enqueueJson(503, { detail: "Broker rozłączony." });
  env.document.getElementById("led-on-btn").click();
  await flushMicrotasks();

  assert.equal(env.document.getElementById("led-feedback").textContent, "Broker rozłączony.");
  assert.equal(env.document.getElementById("led-on-btn").disabled, false);

  env.clock.advance(5000);
  assert.equal(env.document.getElementById("led-feedback").textContent, "Broker rozłączony.");

  emitOnlineState(source, "ON");
  assert.equal(env.document.getElementById("led-feedback").textContent, "");
});

test("spóźniony błąd starszego polecenia diody nie nadpisuje nowszego polecenia", async () => {
  const env = createFakeEnv();
  startPanel(env);
  const source = env.eventSources[0];
  emitOnlineState(source, "OFF");

  const firstRequest = env.fetch.enqueueDeferred();
  env.document.getElementById("led-on-btn").click();
  env.clock.advance(5000);
  assert.equal(env.document.getElementById("led-off-btn").disabled, false);

  env.fetch.enqueueJson(202, { accepted: true });
  env.document.getElementById("led-off-btn").click();
  await flushMicrotasks();

  firstRequest.resolveJson(503, { detail: "Stary błąd." });
  await flushMicrotasks();

  assert.equal(
    env.document.getElementById("led-feedback").textContent,
    "Wysłano, czekam na potwierdzenie urządzenia…",
  );
  assert.equal(env.document.getElementById("led-off-btn").disabled, true);
});

test("błędy HTTP bez JSON detail oraz błąd sieci dla diody i dowolnej wiadomości", async () => {
  const env = createFakeEnv();
  startPanel(env);
  emitOnlineState(env.eventSources[0], "OFF");

  env.fetch.enqueueNonJson(502, "<html>Bad Gateway</html>");
  env.document.getElementById("led-on-btn").click();
  await flushMicrotasks();
  assert.equal(env.document.getElementById("led-feedback").textContent, "Błąd HTTP 502.");

  env.fetch.enqueueNetworkError();
  env.document.getElementById("led-on-btn").click();
  await flushMicrotasks();
  assert.equal(env.document.getElementById("led-feedback").textContent, "Panel nie odpowiada.");
});

test("formularz dowolnej wiadomości wywołuje preventDefault, wysyła wartości bez przycinania i zachowuje pola", async () => {
  const env = createFakeEnv();
  startPanel(env);
  emitOnlineState(env.eventSources[0], "OFF");

  const topicEl = env.document.getElementById("publish-topic");
  const payloadEl = env.document.getElementById("publish-payload");
  topicEl.value = "  test/temat  ";
  payloadEl.value = "  wartość z odstępami  ";

  const deferred = env.fetch.enqueueDeferred();
  let prevented = false;
  env.document.getElementById("publish-form").dispatchEvent({
    type: "submit",
    preventDefault() {
      prevented = true;
    },
  });

  assert.equal(prevented, true);
  assert.equal(env.document.getElementById("publish-submit-btn").disabled, true);
  assert.equal(env.fetch.calls[0].url, "/api/publish");
  assert.equal(
    env.fetch.calls[0].options.body,
    JSON.stringify({ topic: "  test/temat  ", payload: "  wartość z odstępami  " }),
  );

  deferred.resolveJson(202, { accepted: true });
  await flushMicrotasks();

  assert.equal(env.document.getElementById("publish-submit-btn").disabled, false);
  assert.equal(env.document.getElementById("publish-feedback").textContent, "Przyjęto do wysłania.");
  assert.equal(topicEl.value, "  test/temat  ");
  assert.equal(payloadEl.value, "  wartość z odstępami  ");

  env.fetch.enqueueJson(422, { detail: "Niedozwolony temat." });
  env.document.getElementById("publish-form").dispatchEvent({
    type: "submit",
    preventDefault() {},
  });
  await flushMicrotasks();
  assert.equal(env.document.getElementById("publish-feedback").textContent, "Niedozwolony temat.");
});

test("dziennik wstawia wpisy przez textContent, pokazuje dopiski i trzyma limit 200 wpisów", () => {
  const env = createFakeEnv();
  startPanel(env);
  const source = env.eventSources[0];
  const listEl = env.document.getElementById("journal-list");

  const unsafePayload = "<img src=x onerror=alert(1)><b>tekst</b>";
  source.emitEvent("message", {
    topic: "a/b",
    payload: unsafePayload,
    retain: true,
    truncated: true,
    received_at: "2026-12-15T12:00:00Z",
  });

  assert.equal(listEl.children.length, 1);
  const firstEntry = listEl.children[0];
  assert.equal(firstEntry.htmlAssignments, 0);
  assert.ok(firstEntry.textContent.includes("a/b"));
  assert.ok(firstEntry.textContent.includes("zapamiętana"));
  assert.ok(firstEntry.textContent.includes("obcięta"));
  assert.ok(firstEntry.textContent.includes(unsafePayload));

  for (let i = 1; i <= 205; i += 1) {
    source.emitEvent("message", {
      topic: `t/${i}`,
      payload: i === 205 ? "" : `p-${i}`,
      retain: false,
      truncated: false,
      received_at: "2026-12-15T12:00:01Z",
    });
  }

  assert.equal(listEl.children.length, 200);
  assert.ok(listEl.children[0].textContent.includes("t/205"));
  assert.ok(listEl.children[0].textContent.includes("(pusta)"));
  assert.ok(listEl.children[199].textContent.includes("t/6"));
});

test("zerwanie strumienia zeruje stan; readyState 2 otwiera nowy strumień po 3000 ms, a readyState 0 nie", () => {
  const env = createFakeEnv();
  startPanel(env);
  const first = env.eventSources[0];
  emitOnlineState(first, "ON");

  first.emitError(0);
  assert.equal(
    env.document.getElementById("connection-status").textContent,
    "Brak połączenia z panelem, ponawiam…",
  );
  assert.equal(env.document.getElementById("device-id").textContent, "");
  assert.equal(env.document.getElementById("device-status").textContent, "nieznany");
  assert.equal(env.document.getElementById("led-state").textContent, "nieznany");
  assert.equal(first.closed, false);
  assert.equal(env.clock.pendingCount(), 0);

  first.emitError(2);
  assert.equal(first.closed, true);
  assert.equal(env.eventSources.length, 1);

  env.clock.advance(2999);
  assert.equal(env.eventSources.length, 1);

  env.clock.advance(1);
  assert.equal(env.eventSources.length, 2);
  assert.equal(env.eventSources[1].url, "/api/events");
});

test("powrót do karty zamyka stary strumień, otwiera nowy i kasuje zaplanowane wznowienie", () => {
  const env = createFakeEnv();
  startPanel(env);
  const first = env.eventSources[0];
  emitOnlineState(first, "ON");

  env.document.setVisibility("hidden");
  assert.equal(env.eventSources.length, 1);
  assert.equal(first.closed, false);

  env.document.setVisibility("visible");
  assert.equal(first.closed, true);
  assert.equal(env.eventSources.length, 2);
  assert.equal(env.document.getElementById("device-status").textContent, "nieznany");
  assert.equal(env.document.getElementById("led-state").textContent, "nieznany");

  const second = env.eventSources[1];
  second.emitError(2);
  assert.equal(env.clock.pendingCount(), 1);

  env.document.setVisibility("visible");
  assert.equal(env.eventSources.length, 3);
  assert.equal(env.clock.pendingCount(), 0);

  env.clock.advance(3000);
  assert.equal(env.eventSources.length, 3);
});
