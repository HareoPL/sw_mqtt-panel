export const JOURNAL_LIMIT = 200;
export const LED_CONFIRM_TIMEOUT_MS = 5000;
export const STREAM_RECONNECT_DELAY_MS = 3000;
export const STREAM_CLOSED_READY_STATE = 2;

const CONNECTION_TEXTS = {
  connecting: "Łączenie z panelem…",
  broker_ok: "Połączono z brokerem",
  broker_down: "Panel działa, brak połączenia z brokerem",
  reconnecting: "Brak połączenia z panelem, ponawiam…",
};

const STATUS_TEXTS = {
  online: "online",
  offline: "offline",
};

const LED_TEXTS = {
  ON: "włączona",
  OFF: "wyłączona",
};

const LED_VALUES = {
  ON: "on",
  OFF: "off",
};

const UNKNOWN_TEXT = "nieznany";
const LED_WAITING_TEXT = "Wysłano, czekam na potwierdzenie urządzenia…";
const LED_TIMEOUT_TEXT = "Brak potwierdzenia od urządzenia.";
const PUBLISH_ACCEPTED_TEXT = "Przyjęto do wysłania.";
const NETWORK_ERROR_TEXT = "Panel nie odpowiada.";
const EMPTY_PAYLOAD_TEXT = "(pusta)";

function normalizeStatus(value) {
  return value === "online" || value === "offline" ? value : null;
}

function normalizeLedState(value) {
  return value === "ON" || value === "OFF" ? value : null;
}

function padTwoDigits(value) {
  return String(value).padStart(2, "0");
}

export function formatLocalTime(isoTimestamp) {
  if (typeof isoTimestamp !== "string" || isoTimestamp.length === 0) {
    return "";
  }
  const parsed = new Date(isoTimestamp);
  if (Number.isNaN(parsed.getTime())) {
    return isoTimestamp;
  }
  const hours = padTwoDigits(parsed.getHours());
  const minutes = padTwoDigits(parsed.getMinutes());
  const seconds = padTwoDigits(parsed.getSeconds());
  return `${hours}:${minutes}:${seconds}`;
}

export function formatHttpError(status, body) {
  if (body !== null && typeof body === "object" && typeof body.detail === "string" && body.detail.length > 0) {
    return body.detail;
  }
  return `Błąd HTTP ${status}.`;
}

export function formatNetworkError() {
  return NETWORK_ERROR_TEXT;
}

export function createInitialState() {
  return {
    connection: "connecting",
    deviceId: "",
    status: null,
    ledState: null,
    ledCommand: {
      seq: 0,
      phase: "idle",
      expectedState: null,
      message: "",
    },
    publish: {
      inFlight: false,
      kind: "",
      message: "",
    },
    journal: [],
  };
}

export function applyStateEvent(state, event) {
  const payload = event !== null && typeof event === "object" ? event : {};
  const brokerConnected = payload.broker_connected === true;
  const deviceId = typeof payload.device_id === "string" ? payload.device_id : "";
  const status = normalizeStatus(payload.status);
  const ledState = normalizeLedState(payload.led_state);

  let ledCommand = state.ledCommand;
  if (ledCommand.expectedState !== null && ledState === ledCommand.expectedState) {
    ledCommand = {
      seq: ledCommand.seq,
      phase: "idle",
      expectedState: null,
      message: "",
    };
  }

  return {
    ...state,
    connection: brokerConnected ? "broker_ok" : "broker_down",
    deviceId,
    status,
    ledState,
    ledCommand,
  };
}

export function applyStreamError(state) {
  return {
    ...state,
    connection: "reconnecting",
    deviceId: "",
    status: null,
    ledState: null,
  };
}

export function applyStreamReopening(state) {
  return {
    ...state,
    connection: "connecting",
    deviceId: "",
    status: null,
    ledState: null,
  };
}

export function startLedCommand(state, targetState) {
  const seq = state.ledCommand.seq + 1;
  return {
    seq,
    state: {
      ...state,
      ledCommand: {
        seq,
        phase: "pending",
        expectedState: targetState,
        message: LED_WAITING_TEXT,
      },
    },
  };
}

export function timeoutLedCommand(state, seq) {
  const current = state.ledCommand;
  if (current.seq !== seq || current.phase !== "pending") {
    return state;
  }
  return {
    ...state,
    ledCommand: {
      ...current,
      phase: "timeout",
      message: LED_TIMEOUT_TEXT,
    },
  };
}

export function failLedCommand(state, seq, errorMessage) {
  const current = state.ledCommand;
  if (current.seq !== seq || current.phase === "idle") {
    return state;
  }
  return {
    ...state,
    ledCommand: {
      ...current,
      phase: "error",
      message: errorMessage,
    },
  };
}

export function startPublish(state) {
  return {
    ...state,
    publish: {
      inFlight: true,
      kind: "info",
      message: "",
    },
  };
}

export function finishPublish(state, errorMessage) {
  if (errorMessage === null) {
    return {
      ...state,
      publish: {
        inFlight: false,
        kind: "ok",
        message: PUBLISH_ACCEPTED_TEXT,
      },
    };
  }
  return {
    ...state,
    publish: {
      inFlight: false,
      kind: "error",
      message: errorMessage,
    },
  };
}

export function applyMessageEvent(state, event) {
  const payload = event !== null && typeof event === "object" ? event : {};
  const flags = [];
  if (payload.retain === true) {
    flags.push("zapamiętana");
  }
  if (payload.truncated === true) {
    flags.push("obcięta");
  }
  const rawPayload = typeof payload.payload === "string" ? payload.payload : "";
  const entry = {
    timeText: formatLocalTime(payload.received_at),
    topic: typeof payload.topic === "string" ? payload.topic : "",
    flags,
    payloadText: rawPayload.length === 0 ? EMPTY_PAYLOAD_TEXT : rawPayload,
  };
  const nextJournal = [entry, ...state.journal].slice(0, JOURNAL_LIMIT);
  return {
    entry,
    state: {
      ...state,
      journal: nextJournal,
    },
  };
}

function ledFeedbackKindFor(phase) {
  return phase === "error" || phase === "timeout" ? "error" : "info";
}

export function selectView(state) {
  const brokerOk = state.connection === "broker_ok";
  const canControlLed = brokerOk && state.status === "online" && state.ledCommand.phase !== "pending";
  const canPublish = brokerOk && !state.publish.inFlight;

  return {
    connectionState: state.connection,
    connectionText: CONNECTION_TEXTS[state.connection] ?? CONNECTION_TEXTS.connecting,
    deviceId: state.deviceId,
    statusValue: state.status ?? "unknown",
    statusText: STATUS_TEXTS[state.status] ?? UNKNOWN_TEXT,
    ledValue: LED_VALUES[state.ledState] ?? "unknown",
    ledText: LED_TEXTS[state.ledState] ?? UNKNOWN_TEXT,
    canControlLed,
    ledFeedback: state.ledCommand.message,
    ledFeedbackKind: ledFeedbackKindFor(state.ledCommand.phase),
    canPublish,
    publishFeedback: state.publish.message,
    publishFeedbackKind: state.publish.kind,
  };
}
