import { ApiError, api } from "./api.js";
import { $, cloneTemplate, show } from "./dom.js";
import { showToast } from "./toast.js";

const COOKIE_LIMIT = 512 * 1024;

const state = {
  settings: null,
  busy: false,
  confirmRemove: false,
  trigger: null,
  onChanged: null,
};

const els = {};

function cacheElements() {
  els.button = $("#settings-button");
  els.dialog = $("#settings-dialog");
  els.close = $("#settings-close");
  els.body = $("#settings-body");
}

export function noteSettings(settings) {
  if (!settings || !els.button) {
    return;
  }
  els.button.hidden = !settings.local;
  if (els.dialog?.open) {
    state.settings = settings;
    render();
  }
}

function renderLoading() {
  if (!els.body) {
    return;
  }
  els.body.replaceChildren();
  const note = document.createElement("p");
  note.className = "pair-note";
  note.textContent = "Reading settings…";
  els.body.append(note);
}

function formatDate(value) {
  if (!value) {
    return "";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function setBusy(busy) {
  state.busy = busy;
  for (const control of els.body?.querySelectorAll("button, input") || []) {
    control.disabled = busy;
  }
}

function errorNode(node) {
  return node.querySelector("[data-error]");
}

function showError(message) {
  const error = errorNode(els.body);
  if (!error) {
    return;
  }
  error.textContent = message;
  show(error, true);
}

function render() {
  const settings = state.settings;
  if (!settings || !els.body) {
    renderLoading();
    return;
  }
  const node = cloneTemplate("settings-template");
  const sites = node.querySelector('[data-setting="allow_any_url"]');
  const sitesStatus = node.querySelector("[data-sites-status]");
  const cookieStamp = node.querySelector("[data-cookies-stamp]");
  const cookieStatus = node.querySelector("[data-cookies-status]");
  const choose = node.querySelector('[data-action="choose-cookies"]');
  const remove = node.querySelector('[data-action="remove-cookies"]');
  const cookies = settings.cookies || {};

  sites.checked = Boolean(settings.allow_any_url);
  sitesStatus.textContent = settings.allow_any_url
    ? "Other sites are on."
    : "YouTube only. Turn this on to paste links from other sites.";

  if (cookies.configured) {
    cookieStamp.textContent = "On";
    cookieStamp.classList.add("is-on");
    const when = formatDate(cookies.updated_at);
    cookieStatus.textContent = when
      ? `Using cookies.txt · updated ${when}`
      : "Using cookies.txt";
  } else {
    cookieStamp.textContent = "Not set";
    cookieStatus.textContent = "No cookies file. Public links still work.";
  }

  if (cookies.managed === false) {
    show(choose, false);
    show(remove, false);
    cookieStatus.textContent = cookies.configured
      ? "Using the file set by STOW_COOKIES_FILE."
      : "No cookie file at the path set by STOW_COOKIES_FILE.";
  } else {
    choose.textContent = cookies.configured ? "Replace cookies.txt" : "Choose cookies.txt";
    show(remove, cookies.configured);
    if (cookies.configured && state.confirmRemove) {
      remove.textContent = "Confirm: remove cookies";
      remove.classList.add("danger");
    }
  }

  els.body.replaceChildren(node);
  setBusy(state.busy);
}

function renderError(error) {
  const message = error instanceof ApiError ? error.hint || error.message : String(error);
  if (state.settings) {
    render();
    showError(message);
    return;
  }
  if (!els.body) {
    return;
  }
  els.body.replaceChildren();
  const note = document.createElement("p");
  note.className = "pair-note";
  note.textContent = "Couldn’t read settings.";
  const line = document.createElement("p");
  line.className = "pair-error";
  line.textContent = message;
  els.body.append(note, line);
}

async function refresh() {
  try {
    const settings = await api.settings();
    state.settings = settings;
    state.onChanged?.(settings);
    render();
  } catch (error) {
    state.settings = null;
    renderError(error);
  }
}

async function toggleAllowAnyUrl(enabled) {
  state.busy = true;
  try {
    const settings = await api.updateSettings({ allow_any_url: enabled });
    state.settings = settings;
    state.onChanged?.(settings);
    state.busy = false;
    state.confirmRemove = false;
    render();
    showToast(enabled ? "Other sites enabled" : "YouTube-only mode enabled");
  } catch (error) {
    state.busy = false;
    renderError(error);
  }
}

async function importCookies(file) {
  if (file.size > COOKIE_LIMIT) {
    showError("That file is larger than 512 KB. Export only the sites you need.");
    return;
  }
  state.busy = true;
  render();
  try {
    const result = await api.importCookies(file);
    state.settings = { ...state.settings, cookies: result.cookies };
    state.busy = false;
    state.confirmRemove = false;
    render();
    showToast("Cookies imported");
  } catch (error) {
    state.busy = false;
    renderError(error);
  }
}

async function removeCookies() {
  if (!state.confirmRemove) {
    state.confirmRemove = true;
    render();
    return;
  }
  state.busy = true;
  render();
  try {
    await api.deleteCookies();
    state.settings = await api.settings();
    state.onChanged?.(state.settings);
    state.busy = false;
    state.confirmRemove = false;
    render();
    showToast("Cookies removed");
  } catch (error) {
    state.busy = false;
    renderError(error);
  }
}

function bindEvents() {
  els.button?.addEventListener("click", () => {
    if (!els.dialog) {
      return;
    }
    state.trigger = els.button;
    state.settings = null;
    state.busy = false;
    state.confirmRemove = false;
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
    state.settings = null;
    state.busy = false;
    state.confirmRemove = false;
    state.trigger?.focus();
  });

  els.body?.addEventListener("change", (event) => {
    const target = event.target;
    if (target.matches('[data-setting="allow_any_url"]')) {
      void toggleAllowAnyUrl(target.checked);
    } else if (target.matches("[data-cookie-input]")) {
      const file = target.files?.[0];
      target.value = "";
      if (file) {
        void importCookies(file);
      }
    }
  });

  els.body?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button || state.busy) {
      return;
    }
    if (button.dataset.action === "choose-cookies") {
      els.body.querySelector("[data-cookie-input]")?.click();
    } else if (button.dataset.action === "remove-cookies") {
      void removeCookies();
    }
  });
}

export function initSettings({ onChanged } = {}) {
  cacheElements();
  if (!els.button || !els.dialog || !els.body) {
    return;
  }
  state.onChanged = onChanged || null;
  bindEvents();
}
