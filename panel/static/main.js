import { startPanel } from "./app.js";

startPanel({
  document: window.document,
  fetch: (url, options) => window.fetch(url, options),
  createEventSource: (url) => new window.EventSource(url),
  setTimeout: (callback, delayMs) => window.setTimeout(callback, delayMs),
  clearTimeout: (timerId) => window.clearTimeout(timerId),
});
