import { ApiError, api, setToken, tokenFromUrl } from "./api.js";
import { $, focusHeading, isTypingTarget, show } from "./dom.js";
import { formatBytes } from "./format.js";
import { renderLibrary } from "./library.js";
import { renderMedia } from "./media.js";
import { initPairing } from "./pairing.js";
import { renderQueue } from "./queue.js";
import { initSettings, noteSettings } from "./settings.js";
import { initTheme } from "./theme.js";
import { showToast } from "./toast.js";

const POLL_MS = 1000;
const MAX_POLL_MS = 15_000;
const LOW_DISK = 1024 ** 3;
const CRITICAL_DISK = 200 * 1024 ** 2;

const state = {
  settings: null,
  media: null,
  mode: "auto",
  url: "",
  selection: new Set(),
  expanded: false,
  jobs: [],
  jobsInitialized: false,
  previousStatuses: new Map(),
  library: [],
  pollTimer: null,
  pollInFlight: false,
  pollFailures: 0,
  loading: false,
  gateShown: false,
  downloadBlocked: false,
};

const els = {};

function cacheElements() {
  els.form = $("#resolve-form");
  els.url = $("#url");
  els.fetch = $("#fetch-button");
  els.fetchLabel = els.fetch?.querySelector(".button-label");
  els.progress = $("#fetch-progress");
  els.error = $("#resolve-error");
  els.errorMessage = $("#resolve-error-message");
  els.errorHint = $("#resolve-error-hint");
  els.retry = $("#resolve-retry");
  els.mediaRegion = $("#media-region");
  els.diskFree = $("#disk-free");
  els.diskWarning = $("#disk-warning");
  els.bannerStack = $("#banner-stack");
  els.queueCount = $("#queue-count");
  els.queueSummary = $("#queue-summary");
  els.libraryCount = $("#library-count");
  els.savePathFooter = $("#save-path-footer");
  els.appVersion = $("#app-version");
  els.ytdlpVersion = $("#ytdlp-version");
  els.urlLabel = $("#url-label");
  els.intakeLede = $("#intake-lede");
  els.urlHelper = $("#url-helper");
  els.updateCheck = $("#update-check");
  els.updateStatus = $("#update-status");
  els.tokenGate = $("#token-gate");
  els.tokenForm = $("#token-form");
  els.tokenInput = $("#token-input");
  els.tokenError = $("#token-error");
  els.queueHeading = $("#queue-heading");
  els.libraryHeading = $("#library-heading");
}

function updateIntakeCopy() {
  const anyUrl = Boolean(state.settings?.allow_any_url);
  if (els.urlLabel) {
    els.urlLabel.textContent = anyUrl ? "Paste a video link" : "Paste a YouTube link";
  }
  if (els.url) {
    els.url.placeholder = anyUrl
      ? "https://youtube.com/watch?v=… or another supported site"
      : "https://youtube.com/watch?v=…";
  }
  if (els.urlHelper) {
    els.urlHelper.textContent = anyUrl
      ? "YouTube or another supported site. Files stay on this computer."
      : "A video, a playlist, or a share link. Files stay on this computer.";
  }
  if (els.intakeLede) {
    els.intakeLede.textContent = anyUrl
      ? "Paste a link from YouTube or another supported site. Files stay on this computer."
      : "A video, a playlist, or a share link. Files stay on this computer.";
  }
}

function updateStatusLine(label, result) {
  if (!result) {
    return null;
  }
  const line = document.createElement("span");
  if (result.error) {
    line.textContent = `${label}: ${result.error}`;
    return line;
  }
  if (result.update_available) {
    const link = document.createElement("a");
    link.href = result.url;
    link.target = "_blank";
    link.rel = "noreferrer";
    link.textContent = `${label} ${result.latest} available`;
    line.append(link);
    return line;
  }
  line.textContent = `${label} is up to date`;
  return line;
}

function renderUpdateStatus(data) {
  if (!els.updateStatus) {
    return;
  }
  els.updateStatus.replaceChildren();
  const lines = [
    updateStatusLine("Stow", data?.stow),
    updateStatusLine("yt-dlp", data?.ytdlp),
  ].filter(Boolean);
  lines.forEach((line, index) => {
    if (index > 0) {
      els.updateStatus.append(" · ");
    }
    els.updateStatus.append(line);
  });
}

async function checkForUpdates() {
  if (!els.updateCheck) {
    return;
  }
  els.updateCheck.disabled = true;
  els.updateCheck.textContent = "Checking…";
  if (els.updateStatus) {
    els.updateStatus.textContent = "";
  }
  try {
    renderUpdateStatus(await api.checkUpdates());
  } catch (error) {
    if (els.updateStatus) {
      els.updateStatus.textContent = error.message || "Couldn't check for updates.";
    }
  } finally {
    els.updateCheck.disabled = false;
    els.updateCheck.textContent = "Check for updates";
  }
}

function setFetching(fetching) {
  state.loading = fetching;
  if (!els.url || !els.fetch) {
    return;
  }
  els.url.disabled = fetching;
  els.fetch.disabled = fetching;
  els.fetch.classList.toggle("is-loading", fetching);
  els.fetch.setAttribute("aria-busy", fetching ? "true" : "false");
  if (els.fetchLabel) {
    els.fetchLabel.textContent = fetching ? "Reading…" : "Fetch";
  }
  show(els.progress, fetching);
}

function showResolveError(message, hint = "") {
  if (!els.error) {
    return;
  }
  show(els.error, true);
  els.errorMessage.textContent = message;
  els.errorHint.textContent = hint || "";
}

function hideResolveError() {
  show(els.error, false);
}

function isDownloadBlocked() {
  const settings = state.settings;
  if (!settings) {
    return false;
  }
  if (settings.worker === false) {
    return true;
  }
  return Boolean(settings.disk && settings.disk.free_bytes < CRITICAL_DISK);
}

function updateBlockedState() {
  state.downloadBlocked = isDownloadBlocked();
}

function renderCurrentMedia() {
  if (!state.media || !els.mediaRegion) {
    show(els.mediaRegion, false);
    return;
  }
  renderMedia(els.mediaRegion, state.media, {
    settings: state.settings,
    mode: state.mode === "playlist" ? "playlist" : "video",
    selection: state.selection,
    expanded: state.expanded,
    downloadBlocked: state.downloadBlocked,
    onModeChange: (mode) => {
      resolve({ mode });
    },
    onSelectionChange: (selection) => {
      state.selection = selection;
    },
    onExpandedChange: (expanded) => {
      state.expanded = expanded;
    },
    onQueue: queueDownload,
  });
}

async function resolve({ mode = state.mode } = {}) {
  if (state.loading) {
    return;
  }
  const url = (els.url?.value || state.url || "").trim();
  if (!url) {
    const anyUrl = Boolean(state.settings?.allow_any_url);
    showResolveError(
      anyUrl ? "Paste a video link first." : "Paste a YouTube link first.",
      "A video, playlist, or share link.",
    );
    els.url?.focus();
    return;
  }
  state.url = url;
  hideResolveError();
  setFetching(true);
  let failed = false;
  try {
    const media = await api.resolve(url, mode);
    state.media = media;
    state.selection = new Set();
    state.expanded = false;
    if ((media.available_modes || []).length > 1) {
      state.mode = mode === "playlist" ? "playlist" : "video";
    } else {
      state.mode = "auto";
    }
    updateBlockedState();
    renderCurrentMedia();
  } catch (error) {
    failed = true;
    showResolveError(error.message || "That link couldn’t be read.", error.hint || "");
  } finally {
    setFetching(false);
    if (failed) {
      els.url?.focus();
    }
  }
}

async function queueDownload(payload) {
  const created = await api.createJob(payload);
  if (created?.job) {
    state.previousStatuses.set(created.job.id, created.job.status);
  }
  showToast(`Added to queue — ${payload.title || "download"}`);
  state.media = null;
  state.selection = new Set();
  state.expanded = false;
  state.mode = "auto";
  state.url = "";
  if (els.url) {
    els.url.value = "";
  }
  show(els.mediaRegion, false);
  await refreshJobs();
  focusHeading(els.queueHeading);
}

function renderBanners() {
  if (!els.bannerStack) {
    return;
  }
  els.bannerStack.replaceChildren();
  const settings = state.settings;
  if (!settings) {
    return;
  }
  if (settings.ffmpeg === false) {
    const banner = document.createElement("div");
    banner.className = "banner";
    banner.textContent = "Video merging is unavailable. Reinstall Stow.";
    els.bannerStack.append(banner);
  }
  if (settings.worker === false) {
    const banner = document.createElement("div");
    banner.className = "banner";
    banner.textContent = "The download service isn’t running. Restart Stow.";
    els.bannerStack.append(banner);
  }
}

function setDiskFree(freeBytes) {
  if (!els.diskFree) {
    return;
  }
  els.diskFree.textContent = freeBytes ? `${formatBytes(freeBytes)} free` : "Disk unknown";
}

function updateDiskWarning(freeBytes) {
  if (!els.diskWarning) {
    return;
  }
  if (freeBytes === null || freeBytes === undefined) {
    show(els.diskWarning, false);
    return;
  }
  if (freeBytes < LOW_DISK) {
    show(els.diskWarning, true);
    els.diskWarning.textContent = `Only ${formatBytes(freeBytes)} free. Downloads may fail.`;
    els.diskWarning.classList.toggle("is-critical", freeBytes < CRITICAL_DISK);
  } else {
    show(els.diskWarning, false);
    els.diskWarning.classList.remove("is-critical");
  }
}

async function loadSettings() {
  try {
    const settings = await api.settings();
    applySettings(settings);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) {
      showToast(error.message || "Couldn’t read Stow’s settings.", { error: true });
    }
  }
}

function applySettings(settings) {
  state.settings = settings;
  updateIntakeCopy();
  updateBlockedState();
  setDiskFree(settings.disk?.free_bytes);
  if (els.ytdlpVersion) {
    els.ytdlpVersion.textContent = settings.ytdlp || "—";
  }
  if (els.appVersion) {
    els.appVersion.textContent = settings.version || els.appVersion.textContent;
  }
  if (els.savePathFooter) {
    els.savePathFooter.textContent = settings.downloads_dir || "—";
  }
  renderBanners();
  noteSettings(settings);
}

async function loadLibrary() {
  try {
    const data = await api.library();
    state.library = data.files || [];
    if (state.settings?.disk && typeof data.free_space === "number") {
      state.settings.disk.free_bytes = data.free_space;
      setDiskFree(data.free_space);
    }
    updateDiskWarning(data.free_space);
    renderLibrary(state.library, {
      downloadsDir: state.settings?.downloads_dir || "",
      onCopied: () => showToast("Path copied"),
      onError: (error) => showToast(error.message || String(error), { error: true }),
      onDelete: async (file) => {
        await api.deleteFile(file.id);
        await loadLibrary();
      },
      onDeleted: () => {
        showToast("File removed");
        focusHeading(els.libraryHeading);
      },
    });
    if (els.savePathFooter && state.settings?.downloads_dir) {
      els.savePathFooter.textContent = state.settings.downloads_dir;
    }
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) {
      showToast(error.message || "Couldn’t read the library.", { error: true });
    }
  }
}

function visibleJobs() {
  return state.jobs.filter((job) => job.status !== "completed");
}

function notifyJobChanges() {
  for (const job of state.jobs) {
    const previous = state.previousStatuses.get(job.id);
    if (previous === undefined) {
      continue;
    }
    if (job.status === "completed" && previous !== "completed") {
      showToast(`Download complete — ${job.title || "file ready"}`);
    } else if (job.status === "failed" && previous !== "failed") {
      showToast(job.error?.message || "The download failed.", { error: true });
    } else if (job.status === "cancelled" && previous !== "cancelled") {
      showToast("Download cancelled.");
    }
  }
  state.previousStatuses = new Map(state.jobs.map((job) => [job.id, job.status]));
}

async function refreshJobs() {
  if (state.pollInFlight) {
    return;
  }
  state.pollInFlight = true;
  try {
    const data = await api.listJobs({ limit: 50 });
    state.jobs = data.jobs || [];
    const completed = state.jobs.some(
      (job) =>
        job.status === "completed" &&
        state.previousStatuses.get(job.id) !== "completed" &&
        state.previousStatuses.has(job.id),
    );
    notifyJobChanges();
    state.jobsInitialized = true;
    renderQueue(visibleJobs(), {
      onCancel: async (id) => {
        await api.cancelJob(id);
        showToast("Cancelling…");
        await refreshJobs();
      },
      onRetry: async (id) => {
        await api.retryJob(id);
        showToast("Retry queued.");
        await refreshJobs();
      },
      onDelete: async (id) => {
        await api.deleteJob(id);
        await refreshJobs();
      },
      onError: (error) => showToast(error.message || String(error), { error: true }),
    });

    state.pollFailures = 0;
    if (completed) {
      await loadLibrary();
      await loadSettings();
    }
    const active = state.jobs.some(
      (job) => job.status === "queued" || job.status === "running",
    );
    if (active) {
      schedulePoll(POLL_MS);
    } else {
      clearPoll();
    }
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      clearPoll();
      return;
    }
    state.pollFailures += 1;
    if (state.pollFailures >= 2 && els.queueSummary) {
      els.queueSummary.textContent = "Reconnecting…";
    }
    const delay = Math.min(POLL_MS * 2 ** state.pollFailures, MAX_POLL_MS);
    schedulePoll(delay);
  } finally {
    state.pollInFlight = false;
  }
}

function clearPoll() {
  if (state.pollTimer) {
    window.clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function schedulePoll(delay) {
  clearPoll();
  if (document.visibilityState === "hidden") {
    return;
  }
  state.pollTimer = window.setTimeout(() => {
    state.pollTimer = null;
    void refreshJobs();
  }, delay);
}

function showTokenGate() {
  if (!els.tokenGate) {
    return;
  }
  show(els.tokenGate, true);
  document.body.classList.add("gate-open");
  if (!state.gateShown) {
    state.gateShown = true;
    els.tokenInput?.focus();
  }
}

function hideTokenGate() {
  show(els.tokenGate, false);
  document.body.classList.remove("gate-open");
  state.gateShown = false;
}

async function bootstrap() {
  updateBlockedState();
  await loadSettings();
  updateBlockedState();
  await Promise.all([loadLibrary(), refreshJobs()]);
}

function wireEvents() {
  els.form?.addEventListener("submit", (event) => {
    event.preventDefault();
    void resolve();
  });

  els.retry?.addEventListener("click", () => {
    void resolve();
  });

  els.updateCheck?.addEventListener("click", () => {
    void checkForUpdates();
  });

  els.tokenForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    setToken(els.tokenInput?.value || "");
    show(els.tokenError, false);
    try {
      await api.settings();
      hideTokenGate();
      await bootstrap();
    } catch {
      show(els.tokenError, true);
      els.tokenInput?.focus();
    }
  });

  window.addEventListener("stow:unauthorized", showTokenGate);

  document.addEventListener("keydown", (event) => {
    if (
      event.key === "/" &&
      !event.metaKey &&
      !event.ctrlKey &&
      !event.altKey &&
      !isTypingTarget(event.target)
    ) {
      event.preventDefault();
      els.url?.focus();
      return;
    }
    if (event.key === "Escape") {
      for (const details of document.querySelectorAll("details[open]")) {
        details.open = false;
      }
      if (document.activeElement === els.url) {
        els.url.blur();
      }
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") {
      clearPoll();
    } else {
      void refreshJobs();
    }
  });

  els.url?.addEventListener("input", () => {
    if (!els.error || els.error.hidden) {
      return;
    }
    hideResolveError();
  });
}

function init() {
  cacheElements();
  initTheme();
  tokenFromUrl();
  wireEvents();
  initPairing();
  initSettings({ onChanged: applySettings });
  void bootstrap();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
