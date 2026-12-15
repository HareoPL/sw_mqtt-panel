import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const TESTS_DIR = path.dirname(fileURLToPath(import.meta.url));
const INDEX_HTML_PATH = path.resolve(TESTS_DIR, "..", "static", "index.html");

export class FakeElement {
  constructor(tagName, id = "") {
    this.tagName = tagName.toUpperCase();
    this.id = id;
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.value = "";
    this.children = [];
    this.parentNode = null;
    this._textContent = "";
    this._htmlAssignments = 0;
    this._listeners = new Map();
  }

  get firstChild() {
    return this.children.length > 0 ? this.children[0] : null;
  }

  get lastChild() {
    return this.children.length > 0 ? this.children[this.children.length - 1] : null;
  }

  get textContent() {
    if (this.children.length === 0) {
      return this._textContent;
    }
    return this.children.map((child) => child.textContent).join("");
  }

  set textContent(value) {
    this.children = [];
    this._textContent = value === null || value === undefined ? "" : String(value);
  }

  get innerHTML() {
    return "";
  }

  set innerHTML(value) {
    this._htmlAssignments += 1;
    this.children = [];
    this._textContent = String(value).replace(/<[^>]*>/g, "");
  }

  get htmlAssignments() {
    let total = this._htmlAssignments;
    for (const child of this.children) {
      total += child.htmlAssignments;
    }
    return total;
  }

  appendChild(child) {
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  insertBefore(child, referenceNode) {
    child.parentNode = this;
    if (referenceNode === null || referenceNode === undefined) {
      this.children.push(child);
      return child;
    }
    const index = this.children.indexOf(referenceNode);
    if (index === -1) {
      this.children.push(child);
    } else {
      this.children.splice(index, 0, child);
    }
    return child;
  }

  removeChild(child) {
    const index = this.children.indexOf(child);
    if (index !== -1) {
      this.children.splice(index, 1);
      child.parentNode = null;
    }
    return child;
  }

  addEventListener(type, listener) {
    if (!this._listeners.has(type)) {
      this._listeners.set(type, []);
    }
    this._listeners.get(type).push(listener);
  }

  dispatchEvent(event) {
    const listeners = this._listeners.get(event.type) ?? [];
    for (const listener of listeners) {
      listener(event);
    }
  }

  click() {
    if (this.disabled) {
      return;
    }
    this.dispatchEvent({ type: "click" });
  }
}

export class FakeEventSource {
  constructor(url) {
    this.url = url;
    this.readyState = 1;
    this.closed = false;
    this._listeners = new Map();
  }

  addEventListener(type, listener) {
    if (!this._listeners.has(type)) {
      this._listeners.set(type, []);
    }
    this._listeners.get(type).push(listener);
  }

  emitEvent(type, data) {
    const serialized = typeof data === "string" ? data : JSON.stringify(data);
    const listeners = this._listeners.get(type) ?? [];
    for (const listener of listeners) {
      listener({ type, data: serialized });
    }
  }

  emitError(readyState = 0) {
    this.readyState = readyState;
    const listeners = this._listeners.get("error") ?? [];
    for (const listener of listeners) {
      listener({ type: "error" });
    }
  }

  close() {
    this.readyState = 2;
    this.closed = true;
  }
}

function parseIdsFromIndexHtml() {
  const html = fs.readFileSync(INDEX_HTML_PATH, "utf-8");
  const pattern = /<([a-zA-Z0-9-]+)\b[^>]*\bid="([^"]+)"/g;
  const elements = new Map();
  let match = pattern.exec(html);
  while (match !== null) {
    elements.set(match[2], new FakeElement(match[1], match[2]));
    match = pattern.exec(html);
  }
  return elements;
}

export function createFakeDocument() {
  const byId = parseIdsFromIndexHtml();
  const listeners = new Map();
  const doc = {
    visibilityState: "visible",
    getElementById(id) {
      return byId.get(id) ?? null;
    },
    createElement(tagName) {
      return new FakeElement(tagName);
    },
    addEventListener(type, listener) {
      if (!listeners.has(type)) {
        listeners.set(type, []);
      }
      listeners.get(type).push(listener);
    },
    setVisibility(nextState) {
      doc.visibilityState = nextState;
      const list = listeners.get("visibilitychange") ?? [];
      for (const listener of list) {
        listener({ type: "visibilitychange" });
      }
    },
  };
  return doc;
}

export function createFakeClock() {
  let now = 0;
  let nextId = 1;
  const timers = new Map();

  return {
    setTimeout(callback, delayMs) {
      const id = nextId;
      nextId += 1;
      timers.set(id, { id, callback, delayMs, dueAt: now + delayMs });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    advance(ms) {
      const target = now + ms;
      while (true) {
        let earliest = null;
        for (const timer of timers.values()) {
          if (timer.dueAt <= target && (earliest === null || timer.dueAt < earliest.dueAt)) {
            earliest = timer;
          }
        }
        if (earliest === null) {
          break;
        }
        timers.delete(earliest.id);
        now = earliest.dueAt;
        earliest.callback();
      }
      now = target;
    },
    pendingCount() {
      return timers.size;
    },
    pendingDelays() {
      return Array.from(timers.values()).map((timer) => timer.delayMs);
    },
  };
}

function makeJsonResponse(status, body) {
  return {
    status,
    ok: status >= 200 && status < 300,
    json: () => Promise.resolve(body),
  };
}

function makeDeferredFetchEntry() {
  let resolveDeferred;
  let rejectDeferred;
  const promise = new Promise((resolve, reject) => {
    resolveDeferred = resolve;
    rejectDeferred = reject;
  });
  return {
    promise,
    handle: {
      resolveJson(status, body) {
        resolveDeferred(makeJsonResponse(status, body));
      },
      rejectNetwork() {
        rejectDeferred(new TypeError("NetworkError"));
      },
    },
  };
}

export function createFakeFetch() {
  const calls = [];
  const queue = [];

  function fetchFn(url, options) {
    const call = { url, options };
    calls.push(call);
    if (queue.length > 0) {
      return queue.shift()(call);
    }
    return new Promise((resolve, reject) => {
      call.resolve = resolve;
      call.reject = reject;
    });
  }

  fetchFn.calls = calls;
  fetchFn.enqueueJson = (status, body) => {
    queue.push(() => Promise.resolve(makeJsonResponse(status, body)));
  };
  fetchFn.enqueueNonJson = (status, rawText) => {
    queue.push(() =>
      Promise.resolve({
        status,
        ok: status >= 200 && status < 300,
        json: () => Promise.reject(new SyntaxError(`Invalid JSON: ${rawText}`)),
      }),
    );
  };
  fetchFn.enqueueNetworkError = () => {
    queue.push(() => Promise.reject(new TypeError("NetworkError")));
  };
  fetchFn.enqueueDeferred = () => {
    const entry = makeDeferredFetchEntry();
    queue.push(() => entry.promise);
    return entry.handle;
  };
  return fetchFn;
}

export function createFakeEnv() {
  const document = createFakeDocument();
  const clock = createFakeClock();
  const fetch = createFakeFetch();
  const eventSources = [];

  return {
    document,
    clock,
    fetch,
    eventSources,
    createEventSource(url) {
      const source = new FakeEventSource(url);
      eventSources.push(source);
      return source;
    },
    setTimeout(callback, delayMs) {
      return clock.setTimeout(callback, delayMs);
    },
    clearTimeout(id) {
      clock.clearTimeout(id);
    },
  };
}

export function createStrictWindow(env) {
  function StrictEventSource(url) {
    return env.createEventSource(url);
  }

  const win = {
    document: env.document,
    EventSource: StrictEventSource,
    fetch(url, options) {
      if (this !== win) {
        throw new TypeError("Illegal invocation: fetch");
      }
      return env.fetch(url, options);
    },
    setTimeout(callback, delayMs) {
      if (this !== win) {
        throw new TypeError("Illegal invocation: setTimeout");
      }
      return env.setTimeout(callback, delayMs);
    },
    clearTimeout(id) {
      if (this !== win) {
        throw new TypeError("Illegal invocation: clearTimeout");
      }
      env.clearTimeout(id);
    },
  };
  return win;
}

export async function flushMicrotasks() {
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
}
