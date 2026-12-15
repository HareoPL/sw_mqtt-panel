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
  formatNetworkError,
  selectView,
  startLedCommand,
  startPublish,
  timeoutLedCommand,
} from "./model.js";

const API_EVENTS_PATH = "/api/events";
const API_LED_PATH = "/api/led";
const API_PUBLISH_PATH = "/api/publish";

function requireElement(doc, id) {
  const element = doc.getElementById(id);
  if (element === null) {
    throw new Error(`Brak wymaganego elementu DOM: #${id}`);
  }
  return element;
}

function collectElements(doc) {
  return {
    connectionStatus: requireElement(doc, "connection-status"),
    deviceId: requireElement(doc, "device-id"),
    deviceStatus: requireElement(doc, "device-status"),
    ledState: requireElement(doc, "led-state"),
    ledOnBtn: requireElement(doc, "led-on-btn"),
    ledOffBtn: requireElement(doc, "led-off-btn"),
    ledFeedback: requireElement(doc, "led-feedback"),
    publishForm: requireElement(doc, "publish-form"),
    publishTopic: requireElement(doc, "publish-topic"),
    publishPayload: requireElement(doc, "publish-payload"),
    publishSubmitBtn: requireElement(doc, "publish-submit-btn"),
    publishFeedback: requireElement(doc, "publish-feedback"),
    journalList: requireElement(doc, "journal-list"),
  };
}

function parseJsonSafe(rawText) {
  try {
    return JSON.parse(rawText);
  } catch (_err) {
    return null;
  }
}

async function readErrorMessage(response) {
  let parsed = null;
  try {
    parsed = await response.json();
  } catch (_err) {
    parsed = null;
  }
  return formatHttpError(response.status, parsed);
}

async function postJson(fetchFn, path, payload) {
  let response;
  try {
    response = await fetchFn(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (_err) {
    return formatNetworkError();
  }
  if (response.ok) {
    return null;
  }
  return readErrorMessage(response);
}

function buildJournalItem(doc, entry) {
  const item = doc.createElement("li");
  item.className = "journal-item";

  const meta = doc.createElement("div");
  meta.className = "journal-meta";

  const timeEl = doc.createElement("time");
  timeEl.className = "journal-time";
  timeEl.textContent = entry.timeText;
  meta.appendChild(timeEl);

  const topicEl = doc.createElement("span");
  topicEl.className = "journal-topic";
  topicEl.textContent = entry.topic;
  meta.appendChild(topicEl);

  for (const flag of entry.flags) {
    const flagEl = doc.createElement("span");
    flagEl.className = "journal-flag";
    flagEl.textContent = flag;
    meta.appendChild(flagEl);
  }

  const payloadEl = doc.createElement("pre");
  payloadEl.className = "journal-payload";
  payloadEl.textContent = entry.payloadText;

  item.appendChild(meta);
  item.appendChild(payloadEl);
  return item;
}

function renderView(elements, state) {
  const view = selectView(state);
  elements.connectionStatus.textContent = view.connectionText;
  elements.connectionStatus.dataset.state = view.connectionState;
  elements.deviceId.textContent = view.deviceId;
  elements.deviceStatus.textContent = view.statusText;
  elements.deviceStatus.dataset.value = view.statusValue;
  elements.ledState.textContent = view.ledText;
  elements.ledState.dataset.value = view.ledValue;
  elements.ledOnBtn.disabled = !view.canControlLed;
  elements.ledOffBtn.disabled = !view.canControlLed;
  elements.ledFeedback.textContent = view.ledFeedback;
  elements.ledFeedback.dataset.kind = view.ledFeedbackKind;
  elements.publishSubmitBtn.disabled = !view.canPublish;
  elements.publishFeedback.textContent = view.publishFeedback;
  elements.publishFeedback.dataset.kind = view.publishFeedbackKind;
}

function prependJournalItem(doc, listEl, entry) {
  const item = buildJournalItem(doc, entry);
  listEl.insertBefore(item, listEl.firstChild);
  while (listEl.children.length > JOURNAL_LIMIT) {
    listEl.removeChild(listEl.lastChild);
  }
}

class PanelController {
  constructor(env) {
    this.env = env;
    this.elements = collectElements(env.document);
    this.state = createInitialState();
    this.eventSource = null;
    this.reconnectTimerId = null;
    this.ledTimerId = null;
    this.ledTimerSeq = null;
  }

  render() {
    renderView(this.elements, this.state);
  }

  clearLedTimer() {
    if (this.ledTimerId !== null) {
      this.env.clearTimeout(this.ledTimerId);
      this.ledTimerId = null;
      this.ledTimerSeq = null;
    }
  }

  cancelReconnectTimer() {
    if (this.reconnectTimerId !== null) {
      this.env.clearTimeout(this.reconnectTimerId);
      this.reconnectTimerId = null;
    }
  }

  closeStream() {
    if (this.eventSource !== null) {
      this.eventSource.close();
      this.eventSource = null;
    }
  }

  handleStateEvent(source, event) {
    if (source !== this.eventSource) {
      return;
    }
    const data = parseJsonSafe(event.data);
    if (data === null) {
      return;
    }
    this.state = applyStateEvent(this.state, data);
    if (this.state.ledCommand.phase === "idle") {
      this.clearLedTimer();
    }
    this.render();
  }

  handleMessageEvent(source, event) {
    if (source !== this.eventSource) {
      return;
    }
    const data = parseJsonSafe(event.data);
    if (data === null) {
      return;
    }
    const updated = applyMessageEvent(this.state, data);
    this.state = updated.state;
    prependJournalItem(this.env.document, this.elements.journalList, updated.entry);
  }

  handleStreamError(source) {
    if (source !== this.eventSource) {
      return;
    }
    this.state = applyStreamError(this.state);
    this.render();
    if (source.readyState === STREAM_CLOSED_READY_STATE) {
      this.closeStream();
      this.cancelReconnectTimer();
      this.reconnectTimerId = this.env.setTimeout(() => {
        this.reconnectTimerId = null;
        this.openStream(false);
      }, STREAM_RECONNECT_DELAY_MS);
    }
  }

  openStream(resetToConnecting) {
    this.cancelReconnectTimer();
    this.closeStream();
    if (resetToConnecting) {
      this.state = applyStreamReopening(this.state);
      this.render();
    }
    const source = this.env.createEventSource(API_EVENTS_PATH);
    this.eventSource = source;
    source.addEventListener("state", (event) => this.handleStateEvent(source, event));
    source.addEventListener("message", (event) => this.handleMessageEvent(source, event));
    source.addEventListener("error", () => this.handleStreamError(source));
  }

  scheduleLedTimeout(seq) {
    this.clearLedTimer();
    this.ledTimerSeq = seq;
    this.ledTimerId = this.env.setTimeout(() => {
      if (this.ledTimerSeq !== seq) {
        return;
      }
      this.ledTimerId = null;
      this.ledTimerSeq = null;
      this.state = timeoutLedCommand(this.state, seq);
      this.render();
    }, LED_CONFIRM_TIMEOUT_MS);
  }

  async sendLed(targetState) {
    if (!selectView(this.state).canControlLed) {
      return;
    }
    const started = startLedCommand(this.state, targetState);
    this.state = started.state;
    const seq = started.seq;
    this.scheduleLedTimeout(seq);
    this.render();

    const errorMessage = await postJson(this.env.fetch, API_LED_PATH, { state: targetState });
    if (errorMessage !== null) {
      if (this.ledTimerSeq === seq) {
        this.clearLedTimer();
      }
      this.state = failLedCommand(this.state, seq, errorMessage);
      this.render();
    }
  }

  async sendPublish(event) {
    event.preventDefault();
    if (!selectView(this.state).canPublish) {
      return;
    }
    this.state = startPublish(this.state);
    this.render();

    const errorMessage = await postJson(this.env.fetch, API_PUBLISH_PATH, {
      topic: this.elements.publishTopic.value,
      payload: this.elements.publishPayload.value,
    });
    this.state = finishPublish(this.state, errorMessage);
    this.render();
  }

  bindEvents() {
    this.elements.ledOnBtn.addEventListener("click", () => {
      void this.sendLed("ON");
    });
    this.elements.ledOffBtn.addEventListener("click", () => {
      void this.sendLed("OFF");
    });
    this.elements.publishForm.addEventListener("submit", (event) => {
      void this.sendPublish(event);
    });
    this.env.document.addEventListener("visibilitychange", () => {
      if (this.env.document.visibilityState === "visible") {
        this.openStream(true);
      }
    });
  }
}

export function startPanel(env) {
  const controller = new PanelController(env);
  controller.bindEvents();
  controller.openStream(true);
}
