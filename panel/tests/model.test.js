import assert from "node:assert/strict";
import test from "node:test";

import {
  JOURNAL_LIMIT,
  LED_CONFIRM_TIMEOUT_MS,
  STREAM_CLOSED_READY_STATE,
  STREAM_RECONNECT_DELAY_MS,
  applyMessageEvent,
  applyStateEvent,
  applyStreamError,
  applyStreamReopening,
  createInitialState,
  failLedCommand,
  finishPublish,
  formatHttpError,
  formatLocalTime,
  formatNetworkError,
  selectView,
  startLedCommand,
  startPublish,
  timeoutLedCommand,
} from "../static/model.js";

test("nazwane stałe limitów mają dokładne wartości ze specyfikacji", () => {
  assert.equal(JOURNAL_LIMIT, 200);
  assert.equal(LED_CONFIRM_TIMEOUT_MS, 5000);
  assert.equal(STREAM_RECONNECT_DELAY_MS, 3000);
  assert.equal(STREAM_CLOSED_READY_STATE, 2);
});

test("stan początkowy pokazuje łączenie, nieznane urządzenie i nieaktywne przyciski", () => {
  const view = selectView(createInitialState());

  assert.equal(view.connectionState, "connecting");
  assert.equal(view.connectionText, "Łączenie z panelem…");
  assert.equal(view.deviceId, "");
  assert.equal(view.statusText, "nieznany");
  assert.equal(view.ledText, "nieznany");
  assert.equal(view.canControlLed, false);
  assert.equal(view.canPublish, false);
});

test("zdarzenia state aktualizują połączenie, identyfikator, obecność, diodę i aktywność przycisków", () => {
  let state = createInitialState();

  state = applyStateEvent(state, {
    device_id: "dev-a",
    broker_connected: true,
    status: "online",
    led_state: "ON",
  });
  let view = selectView(state);
  assert.equal(view.connectionText, "Połączono z brokerem");
  assert.equal(view.deviceId, "dev-a");
  assert.equal(view.statusText, "online");
  assert.equal(view.ledText, "włączona");
  assert.equal(view.canControlLed, true);
  assert.equal(view.canPublish, true);

  state = applyStateEvent(state, {
    device_id: "dev-a",
    broker_connected: true,
    status: "offline",
    led_state: "OFF",
  });
  view = selectView(state);
  assert.equal(view.statusText, "offline");
  assert.equal(view.ledText, "wyłączona");
  assert.equal(view.canControlLed, false);
  assert.equal(view.canPublish, true);

  state = applyStateEvent(state, {
    device_id: "dev-a",
    broker_connected: false,
    status: null,
    led_state: null,
  });
  view = selectView(state);
  assert.equal(view.connectionText, "Panel działa, brak połączenia z brokerem");
  assert.equal(view.statusText, "nieznany");
  assert.equal(view.ledText, "nieznany");
  assert.equal(view.canControlLed, false);
  assert.equal(view.canPublish, false);
});

test("zerwanie i ponowne otwieranie strumienia zerują znany stan urządzenia do nieznany", () => {
  const connected = applyStateEvent(createInitialState(), {
    device_id: "dev-b",
    broker_connected: true,
    status: "online",
    led_state: "ON",
  });

  const brokenView = selectView(applyStreamError(connected));
  assert.equal(brokenView.connectionText, "Brak połączenia z panelem, ponawiam…");
  assert.equal(brokenView.deviceId, "");
  assert.equal(brokenView.statusText, "nieznany");
  assert.equal(brokenView.ledText, "nieznany");
  assert.equal(brokenView.canControlLed, false);
  assert.equal(brokenView.canPublish, false);

  const reopeningView = selectView(applyStreamReopening(connected));
  assert.equal(reopeningView.connectionText, "Łączenie z panelem…");
  assert.equal(reopeningView.deviceId, "");
  assert.equal(reopeningView.statusText, "nieznany");
  assert.equal(reopeningView.ledText, "nieznany");
});

test("polecenie diody potwierdza wyłącznie pasujące zdarzenie state", () => {
  let state = applyStateEvent(createInitialState(), {
    device_id: "dev-c",
    broker_connected: true,
    status: "online",
    led_state: "OFF",
  });

  const started = startLedCommand(state, "ON");
  state = started.state;
  let view = selectView(state);
  assert.equal(view.ledText, "wyłączona");
  assert.equal(view.canControlLed, false);
  assert.equal(view.ledFeedback, "Wysłano, czekam na potwierdzenie urządzenia…");

  state = applyStateEvent(state, {
    device_id: "dev-c",
    broker_connected: true,
    status: "online",
    led_state: "OFF",
  });
  view = selectView(state);
  assert.equal(view.canControlLed, false);
  assert.equal(view.ledFeedback, "Wysłano, czekam na potwierdzenie urządzenia…");

  state = applyStateEvent(state, {
    device_id: "dev-c",
    broker_connected: true,
    status: "online",
    led_state: "ON",
  });
  view = selectView(state);
  assert.equal(view.ledText, "włączona");
  assert.equal(view.canControlLed, true);
  assert.equal(view.ledFeedback, "");
});

test("brak potwierdzenia diody, błąd, ignorowanie spóźnionego błędu i brak nadpisania błędu limitem czasu", () => {
  let state = applyStateEvent(createInitialState(), {
    device_id: "dev-d",
    broker_connected: true,
    status: "online",
    led_state: "OFF",
  });

  const first = startLedCommand(state, "ON");
  state = timeoutLedCommand(first.state, first.seq);
  assert.equal(selectView(state).ledFeedback, "Brak potwierdzenia od urządzenia.");
  assert.equal(selectView(state).canControlLed, true);

  const second = startLedCommand(state, "OFF");
  state = failLedCommand(second.state, first.seq, "Stary błąd");
  assert.equal(selectView(state).ledFeedback, "Wysłano, czekam na potwierdzenie urządzenia…");
  assert.equal(selectView(state).canControlLed, false);

  state = failLedCommand(state, second.seq, "Brak połączenia z brokerem.");
  assert.equal(selectView(state).ledFeedback, "Brak połączenia z brokerem.");
  assert.equal(selectView(state).canControlLed, true);

  state = timeoutLedCommand(state, second.seq);
  assert.equal(selectView(state).ledFeedback, "Brak połączenia z brokerem.");

  state = applyStateEvent(state, {
    device_id: "dev-d",
    broker_connected: true,
    status: "online",
    led_state: "OFF",
  });
  assert.equal(selectView(state).ledFeedback, "");
});

test("błędy HTTP i publikacji używają detail, kodu HTTP albo komunikatu o braku odpowiedzi", () => {
  assert.equal(formatHttpError(422, { detail: "Niepoprawny temat." }), "Niepoprawny temat.");
  assert.equal(formatHttpError(502, null), "Błąd HTTP 502.");
  assert.equal(formatHttpError(500, { detail: ["lista"] }), "Błąd HTTP 500.");
  assert.equal(formatHttpError(500, { detail: "" }), "Błąd HTTP 500.");
  assert.equal(formatNetworkError(), "Panel nie odpowiada.");

  let state = applyStateEvent(createInitialState(), {
    device_id: "dev-e",
    broker_connected: true,
    status: "offline",
    led_state: null,
  });
  state = startPublish(state);
  assert.equal(selectView(state).canPublish, false);

  state = finishPublish(state, null);
  assert.equal(selectView(state).canPublish, true);
  assert.equal(selectView(state).publishFeedback, "Przyjęto do wysłania.");

  state = finishPublish(state, "Odrzucono.");
  assert.equal(selectView(state).publishFeedback, "Odrzucono.");
});

test("dziennik formatuje czas, etykiety i pusty ładunek oraz trzyma limit 200 wpisów", () => {
  const iso = "2026-12-15T12:34:56Z";
  const expectedDate = new Date(iso);
  const pad = (n) => String(n).padStart(2, "0");
  const expectedTime = `${pad(expectedDate.getHours())}:${pad(expectedDate.getMinutes())}:${pad(expectedDate.getSeconds())}`;
  assert.equal(formatLocalTime(iso), expectedTime);

  let state = createInitialState();
  for (let i = 1; i <= 205; i += 1) {
    const res = applyMessageEvent(state, {
      topic: `topic/${i}`,
      payload: i === 205 ? "" : `msg-${i}`,
      retain: i === 205,
      truncated: i === 204,
      received_at: iso,
    });
    state = res.state;
  }

  assert.equal(state.journal.length, 200);
  assert.equal(state.journal[0].topic, "topic/205");
  assert.equal(state.journal[0].payloadText, "(pusta)");
  assert.deepEqual(state.journal[0].flags, ["zapamiętana"]);
  assert.deepEqual(state.journal[1].flags, ["obcięta"]);
  assert.equal(state.journal[199].topic, "topic/6");
});
