import { ApiError, api } from "./api.js";
import { copyText } from "./clipboard.js";
import { cloneTemplate, show } from "./dom.js";
import { showToast } from "./toast.js";

const state = {
  status: null,
  host: "",
  busy: false,
  confirmDisable: false,
  trigger: null,
  expiryTimer: null,
  disconnected: false,
};

const els = {};

function cacheElements() {
  els.button = document.getElementById("pair-button");
  els.dialog = document.getElementById("pair-dialog");
  els.close = document.getElementById("pair-close");
  els.body = document.getElementById("pair-body");
}

function clearExpiryTimer() {
  if (state.expiryTimer) {
    window.clearTimeout(state.expiryTimer);
    state.expiryTimer = null;
  }
}

function scheduleExpiry(seconds) {
  clearExpiryTimer();
  if (!Number.isFinite(seconds) || seconds <= 0) {
    return;
  }
  state.expiryTimer = window.setTimeout(() => {
    state.expiryTimer = null;
    if (els.dialog?.open) {
      void refresh();
    }
  }, (seconds + 1) * 1000);
}

function formatExpiry(seconds) {
  const minutes = Math.max(1, Math.ceil((seconds || 0) / 60));
  return `${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
}

function setBusy(busy, label = "") {
  state.busy = busy;
  for (const button of els.body?.querySelectorAll("button") || []) {
    button.disabled = busy;
    if (label && button.dataset.action === "new-code") {
      button.textContent = label;
    }
  }
}

function renderLoading() {
  if (!els.body) {
    return;
  }
  els.body.replaceChildren();
  const note = document.createElement("p");
  note.className = "pair-note";
  note.textContent = "Checking phone access…";
  els.body.append(note);
}

function renderMessage(lede, note, { retry = true } = {}) {
  if (!els.body) {
    return;
  }
  els.body.replaceChildren();
  const node = cloneTemplate("pair-message-template");
  node.querySelector("[data-lede]").textContent = lede;
  node.querySelector("[data-note]").textContent = note;
  show(node.querySelector('[data-action="retry"]'), retry);
  els.body.append(node);
}

function renderError(error) {
  const note = error instanceof ApiError ? error.hint || error.message : String(error);
  renderMessage("Couldn’t reach Stow.", note);
}

function renderOff(status) {
  const node = cloneTemplate("pair-off-template");
  const managed = Boolean(status.managed);
  const tokenMissing = status.reason === "token_required";
  const lede = node.querySelector("[data-lede]");
  const note = node.querySelector("[data-note]");
  const command = node.querySelector("[data-command]");
  const commandText = node.querySelector("[data-command-text]");
  const error = node.querySelector("[data-error]");
  const warning = node.querySelector("[data-warning]");
  const enable = node.querySelector('[data-action="enable"]');

  if (managed) {
    lede.textContent = tokenMissing
      ? "Phone access needs an access token."
      : "Phone access is off.";
    note.textContent = tokenMissing
      ? "Turn it on to generate a token and show a pairing code."
      : "Turn it on to let a phone on this Wi-Fi use Stow. It takes one scan.";
    show(enable, true);
    show(command, false);
  } else {
    lede.textContent = "Stow is desktop-only right now.";
    note.textContent = status.container
      ? "Publish port 8080 on your LAN and set STOW_TOKEN, then restart the container."
      : "Restart Stow with phone access to show a pairing code.";
    show(enable, false);
    show(command, true);
    commandText.textContent = status.container
      ? "STOW_TOKEN=…  # then publish 8080 on your LAN"
      : "stow serve --lan";
  }

  if (status.error) {
    show(error, true);
    error.textContent = status.error;
  }
  if (status.warning) {
    show(warning, true);
    warning.textContent = status.warning;
  }

  els.body.replaceChildren(node);
}

function renderOn(status) {
  if (!status.qr || !status.url) {
    renderMessage(
      "No pairing code yet.",
      status.error || "Stow couldn’t find a network address for this computer.",
    );
    return;
  }
  const node = cloneTemplate("pair-on-template");
  const image = node.querySelector(".pair-qr");
  const url = node.querySelector("[data-url]");
  const network = node.querySelector("[data-network]");
  const hosts = node.querySelector("[data-hosts]");
  const error = node.querySelector("[data-error]");
  const warning = node.querySelector("[data-warning]");
  const expiry = node.querySelector("[data-expiry]");
  const disable = node.querySelector('[data-action="disable"]');
  const disconnect = node.querySelector('[data-action="disconnect"]');

  image.src = status.qr;
  url.value = status.url;
  expiry.textContent = formatExpiry(status.expires_in);

  const candidates = Array.isArray(status.candidates) ? status.candidates : [];
  if (candidates.length > 1) {
    show(network, true);
    for (const host of candidates) {
      const option = document.createElement("option");
      option.value = host;
      option.textContent = host;
      option.selected = host === status.host;
      hosts.append(option);
    }
  }

  if (status.error) {
    show(error, true);
    error.textContent = status.error;
  }
  if (status.warning) {
    show(warning, true);
    warning.textContent = status.warning;
  }
  if (!status.managed || status.phone) {
    disable.hidden = true;
  }
  if (status.phone) {
    const newCode = node.querySelector('[data-action="new-code"]');
    if (newCode) {
      newCode.hidden = true;
    }
  }
  if (!status.phone || !status.this_device) {
    disconnect.hidden = true;
  }

  if (state.confirmDisable) {
    disable.textContent = "Confirm: turn off phone access";
    disable.classList.add("danger");
  }

  els.body.replaceChildren(node);
  scheduleExpiry(status.expires_in);
}

function render() {
  const status = state.status;
  if (!status) {
    renderLoading();
    return;
  }
  if (state.disconnected) {
    renderMessage(
      "This device is disconnected.",
      "Scan a fresh pairing code on the computer to connect this phone again.",
      { retry: false },
    );
    return;
  }
  if (status.enabled) {
    renderOn(status);
  } else {
    renderOff(status);
  }
}

async function refresh(host = state.host) {
  state.busy = true;
  renderLoading();
  try {
    state.status = await api.pairing(host);
    state.host = state.status.host || host || "";
    render();
  } catch (error) {
    renderError(error);
  } finally {
    state.busy = false;
  }
}

async function waitFor(predicate) {
  let lastError = null;
  for (let attempt = 0; attempt < 12; attempt += 1) {
    await new Promise((resolve) => window.setTimeout(resolve, 350 + attempt * 120));
    try {
      const status = await api.pairing(state.host);
      if (predicate(status)) {
        return status;
      }
    } catch (error) {
      lastError = error;
      if (!(error instanceof ApiError) || (error.status !== 0 && error.status !== 401)) {
        throw error;
      }
    }
  }
  throw lastError || new ApiError("The change didn’t finish. Try again.");
}

function statusFrom(result) {
  return result && typeof result.enabled === "boolean" ? result : null;
}

async function enablePhoneAccess() {
  setBusy(true);
  try {
    const result = await api.enablePhoneAccess();
    state.status = statusFrom(result) || (await waitFor((status) => status.enabled));
    state.host = state.status.host || state.host;
    state.confirmDisable = false;
    render();
    showToast("Phone access is on");
    window.setTimeout(() => {
      if (els.dialog?.open) {
        void refresh();
      }
    }, 1_200);
  } catch (error) {
    renderError(error);
  } finally {
    state.busy = false;
  }
}

async function disablePhoneAccess() {
  setBusy(true);
  try {
    const result = await api.disablePhoneAccess();
    state.status = statusFrom(result) || (await waitFor((status) => !status.enabled));
    state.confirmDisable = false;
    render();
    showToast("Phone access turned off");
    window.setTimeout(() => {
      if (els.dialog?.open) {
        void refresh();
      }
    }, 1_200);
  } catch (error) {
    renderError(error);
  } finally {
    state.busy = false;
  }
}

async function requestNewCode() {
  setBusy(true, "Making…");
  try {
    const result = await api.newPairingCode(state.host);
    state.status = statusFrom(result) || (await api.pairing(state.host));
    render();
  } catch (error) {
    renderError(error);
  } finally {
    setBusy(false);
  }
}

async function disconnectDevice() {
  setBusy(true);
  try {
    await api.disconnectDevice();
    state.disconnected = true;
    state.status = null;
    render();
  } catch (error) {
    renderError(error);
  } finally {
    state.busy = false;
  }
}

async function copyValue(value, message) {
  try {
    await copyText(value);
    showToast(message);
  } catch {
    showToast("Couldn’t copy. Select the text instead.", { error: true });
  }
}

function bindEvents() {
  els.button?.addEventListener("click", () => {
    if (!els.dialog) {
      return;
    }
    state.trigger = els.button;
    state.status = null;
    state.host = "";
    state.confirmDisable = false;
    state.disconnected = false;
    els.dialog.showModal();
    void refresh();
  });

  els.close?.addEventListener("click", () => els.dialog?.close());

  els.dialog?.addEventListener("click", (event) => {
    if (event.target === els.dialog) {
      els.dialog.close();
    }
  });

  els.dialog?.addEventListener("close", () => {
    clearExpiryTimer();
    state.status = null;
    state.busy = false;
    state.trigger?.focus();
  });

  els.body?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button || state.busy) {
      return;
    }
    const action = button.dataset.action;
    if (action === "enable") {
      void enablePhoneAccess();
    } else if (action === "new-code") {
      void requestNewCode();
    } else if (action === "copy") {
      const value = els.body.querySelector("[data-url]")?.value || "";
      void copyValue(value, "Link copied");
    } else if (action === "copy-command") {
      const value = els.body.querySelector("[data-command-text]")?.textContent || "";
      void copyValue(value, "Command copied");
    } else if (action === "disable") {
      if (!state.confirmDisable) {
        state.confirmDisable = true;
        render();
        return;
      }
      void disablePhoneAccess();
    } else if (action === "disconnect") {
      void disconnectDevice();
    } else if (action === "retry") {
      void refresh();
    } else if (action === "close") {
      els.dialog?.close();
    }
  });

  els.body?.addEventListener("change", (event) => {
    if (event.target.matches("[data-hosts]")) {
      state.host = event.target.value;
      void refresh(state.host);
    }
  });
}

async function hideOnPhone() {
  try {
    const status = await api.pairing();
    if (status?.phone) {
      els.button.hidden = true;
    }
  } catch {
    // A missing token is handled by the main token gate.
  }
}

export function initPairing() {
  cacheElements();
  if (!els.button || !els.dialog || !els.body) {
    return;
  }
  bindEvents();
  void hideOnPhone();
}
