import { cloneTemplate, clear, focusHeading, setPressed, setText, show } from "./dom.js";
import { formatBytes, formatDuration } from "./format.js";

const FIRST_PAGE = 60;

const DEFAULT_PRESETS = [
  { id: "best", label: "Best available", filesize: null },
  { id: "1080", label: "1080p", filesize: null },
  { id: "720", label: "720p", filesize: null },
  { id: "480", label: "480p", filesize: null },
  { id: "audio", label: "Audio only (M4A)", filesize: null },
  { id: "custom", label: "Custom format…", filesize: null },
];

function bestHeight(media) {
  const heights = (media.formats || [])
    .filter((format) => format.vcodec && format.vcodec !== "none" && format.height)
    .map((format) => Number(format.height));
  return heights.length ? Math.max(...heights) : null;
}

function metaParts(media) {
  const parts = [];
  if (media.channel) {
    parts.push(media.channel);
  }
  if (media.duration) {
    parts.push(formatDuration(media.duration));
  }
  const height = bestHeight(media);
  if (height) {
    parts.push(`${height}p`);
  }
  return parts;
}

function setThumb(img, fallback, src, alt) {
  if (!img) {
    return;
  }
  if (src) {
    img.src = src;
    img.alt = alt;
    show(fallback, false);
    img.addEventListener(
      "error",
      () => {
        img.hidden = true;
        show(fallback, true);
      },
      { once: true },
    );
  } else {
    img.hidden = true;
    img.alt = "";
    show(fallback, true);
  }
}

function makeOption(value, label, selected) {
  const option = document.createElement("option");
  option.value = value;
  option.textContent = label;
  option.selected = selected;
  return option;
}

function buildControls(media, context, submitLabel) {
  const form = cloneTemplate("download-controls-template");
  const qualitySelect = form.querySelector(".quality-select");
  const customField = form.querySelector(".custom-field");
  const customInput = form.querySelector(".custom-input");
  const customHint = form.querySelector(".custom-hint");
  const errorBlock = form.querySelector(".form-error");
  const submit = form.querySelector(".download-button");
  const savePath = form.querySelector("[data-save-path]");

  const presets = media.presets?.length ? media.presets : DEFAULT_PRESETS;
  for (const preset of presets) {
    const label = preset.filesize
      ? `${preset.label} · ~${formatBytes(preset.filesize)}`
      : preset.label;
    qualitySelect.append(makeOption(preset.id, label, preset.id === "best"));
  }
  if (!presets.some((preset) => preset.id === "best") && presets[0]) {
    qualitySelect.value = presets[0].id;
  }

  setText(savePath, context.settings?.downloads_dir || "the downloads folder");

  const syncCustom = () => {
    const custom = qualitySelect.value === "custom";
    show(customField, custom);
    show(customHint, custom);
    if (custom) {
      window.setTimeout(() => customInput.focus({ preventScroll: true }), 0);
    }
  };
  qualitySelect.addEventListener("change", syncCustom);
  syncCustom();

  const setError = (message = "", hint = "") => {
    if (!message) {
      show(errorBlock, false);
      errorBlock.textContent = "";
      return;
    }
    show(errorBlock, true);
    errorBlock.textContent = hint ? `${message} ${hint}` : message;
  };

  const setLabel = (text, disabled = false) => {
    submit.textContent = text;
    submit.disabled = disabled || context.downloadBlocked;
  };
  setLabel(submitLabel);

  const payload = () => {
    const quality = qualitySelect.value;
    const customFormat = quality === "custom" ? customInput.value.trim() : null;
    if (quality === "custom" && !customFormat) {
      throw new Error("Choose a format ID for the custom quality.");
    }
    const options = { skip_existing: true, write_thumbnail: false, embed_metadata: false };
    for (const input of form.querySelectorAll("[data-option]")) {
      options[input.dataset.option] = input.checked;
    }
    return {
      kind: media.kind,
      url: media.webpage_url,
      title: media.title,
      quality,
      custom_format: customFormat,
      options,
    };
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setError();
    if (context.downloadBlocked) {
      setError(
        context.settings?.worker === false
          ? "The download service isn’t running. Restart Stow."
          : "Free some disk space before downloading.",
      );
      return;
    }
    let body;
    try {
      body = payload();
      if (context.playlistItems) {
        body.playlist_items = context.playlistItems();
      }
    } catch (error) {
      setError(error.message || "Check the download details and try again.");
      if (qualitySelect.value === "custom") {
        customInput.focus();
      }
      return;
    }
    const original = submit.textContent;
    submit.disabled = true;
    submit.textContent = "Adding…";
    try {
      await context.onQueue(body);
    } catch (error) {
      setError(error.message || "The download couldn’t be added.", error.hint || "");
      submit.disabled = false;
      submit.textContent = original;
    }
  });

  return {
    form,
    setLabel,
    setError,
    payload,
    submit,
  };
}

function setupModeToggle(card, media, context) {
  const modeToggle = card.querySelector(".mode-toggle");
  const modes = media.available_modes || [];
  if (!(modes.includes("video") && modes.includes("playlist"))) {
    show(modeToggle, false);
    return;
  }
  show(modeToggle, true);
  const current = context.mode === "playlist" ? "playlist" : "video";
  for (const button of modeToggle.querySelectorAll("button")) {
    setPressed(button, button.dataset.mode === current);
    button.addEventListener("click", () => {
      if (button.dataset.mode !== current) {
        context.onModeChange(button.dataset.mode);
      }
    });
  }
}

function renderVideo(container, media, context) {
  const card = cloneTemplate("video-card-template");
  const img = card.querySelector(".media-thumb");
  const fallback = card.querySelector(".thumb-fallback");
  const chip = card.querySelector(".duration-chip");
  const title = card.querySelector(".media-title");
  const channel = card.querySelector(".media-channel");
  const meta = card.querySelector(".media-meta");

  setThumb(img, fallback, media.thumbnail, `${media.title} thumbnail`);
  setText(title, media.title);
  setText(channel, media.channel || "");
  show(channel, Boolean(media.channel));
  setText(meta, metaParts(media).join(" · "));
  setText(chip, media.duration ? formatDuration(media.duration) : "");
  show(chip, Boolean(media.duration));
  setupModeToggle(card, media, context);

  const controls = buildControls(media, context, "Download video");
  card.querySelector(".download-controls-slot").append(controls.form);
  container.append(card);
  focusHeading(title);
}

function renderPlaylist(container, media, context) {
  const card = cloneTemplate("playlist-card-template");
  const title = card.querySelector(".media-title");
  const meta = card.querySelector(".media-meta");
  const sheet = card.querySelector(".contact-sheet");
  const showAll = card.querySelector(".show-all");
  const truncatedNote = card.querySelector(".truncated-note");

  setText(title, media.title);
  const playlistMeta = [];
  if (media.channel) {
    playlistMeta.push(media.channel);
  }
  playlistMeta.push(`${media.count} ${media.count === 1 ? "video" : "videos"}`);
  if (media.duration) {
    playlistMeta.push(formatDuration(media.duration));
  }
  setText(meta, playlistMeta.join(" · "));
  setupModeToggle(card, media, context);

  let expanded = Boolean(context.expanded);
  const selection = context.selection;

  const controls = buildControls(media, context, "Download video");
  card.querySelector(".download-controls-slot").append(controls.form);

  const updateCta = () => {
    const selected = media.entries.filter((entry) => selection.has(entry.index));
    const count = selected.length;
    if (count === 0) {
      controls.setLabel("Download video", true);
      return;
    }
    if (media.truncated && count === media.entries.length) {
      controls.setLabel("Download full playlist", false);
      return;
    }
    controls.setLabel(
      count === 1 ? "Download video" : `Download ${count} videos`,
      false,
    );
  };

  const renderEntries = () => {
    clear(sheet);
    const visible = expanded ? media.entries : media.entries.slice(0, FIRST_PAGE);
    for (const entry of visible) {
      const cell = cloneTemplate("playlist-entry-template");
      const input = cell.querySelector(".contact-check");
      const img = cell.querySelector(".contact-thumb img");
      const duration = cell.querySelector(".contact-duration");
      const index = cell.querySelector(".contact-index");
      const cellTitle = cell.querySelector(".contact-title");
      const thumb = cell.querySelector(".contact-thumb");

      input.value = String(entry.index);
      input.checked = selection.has(entry.index);
      input.setAttribute(
        "aria-label",
        `${entry.index}. ${entry.title}${entry.duration ? `, ${formatDuration(entry.duration)}` : ""}`,
      );
      cell.classList.toggle("is-selected", input.checked);
      setText(index, String(entry.index).padStart(2, "0"));
      setText(cellTitle, entry.title);
      setText(duration, entry.duration ? formatDuration(entry.duration) : "");
      show(duration, Boolean(entry.duration));

      if (entry.thumbnail) {
        img.src = entry.thumbnail;
        img.alt = `${entry.title} thumbnail`;
      } else {
        img.hidden = true;
        img.alt = "";
      }
      const fallback = document.createElement("span");
      fallback.className = "contact-fallback";
      fallback.hidden = Boolean(entry.thumbnail);
      thumb.insertBefore(fallback, thumb.querySelector(".contact-duration"));
      if (entry.thumbnail) {
        img.addEventListener(
          "error",
          () => {
            img.hidden = true;
            fallback.hidden = false;
          },
          { once: true },
        );
      }

      input.addEventListener("change", () => {
        if (input.checked) {
          selection.add(entry.index);
        } else {
          selection.delete(entry.index);
        }
        cell.classList.toggle("is-selected", input.checked);
        context.onSelectionChange(new Set(selection));
        updateCta();
      });
      sheet.append(cell);
    }
  };

  const syncShowAll = () => {
    if (media.entries.length <= FIRST_PAGE) {
      show(showAll, false);
      return;
    }
    show(showAll, true);
    showAll.textContent = expanded
      ? "Show fewer"
      : `Show all ${media.entries.length} videos`;
  };

  showAll.addEventListener("click", () => {
    expanded = !expanded;
    context.onExpandedChange(expanded);
    renderEntries();
    syncShowAll();
  });

  card.querySelector('[data-action="select-all"]').addEventListener("click", () => {
    for (const entry of media.entries) {
      selection.add(entry.index);
    }
    context.onSelectionChange(new Set(selection));
    renderEntries();
    updateCta();
  });

  card.querySelector('[data-action="clear"]').addEventListener("click", () => {
    selection.clear();
    context.onSelectionChange(new Set(selection));
    renderEntries();
    updateCta();
  });

  if (media.truncated) {
    show(truncatedNote, true);
    truncatedNote.textContent =
      "Showing the first 500 videos. Select all to download the full playlist.";
  }

  context.playlistItems = () => {
    if (media.truncated && selection.size === media.entries.length) {
      return null;
    }
    const indices = [...selection].sort((a, b) => a - b);
    const parts = [];
    let start = indices[0];
    let previous = indices[0];
    for (const index of indices.slice(1)) {
      if (index === previous + 1) {
        previous = index;
        continue;
      }
      parts.push(start === previous ? String(start) : `${start}-${previous}`);
      start = index;
      previous = index;
    }
    parts.push(start === previous ? String(start) : `${start}-${previous}`);
    return parts.join(",");
  };

  renderEntries();
  syncShowAll();
  updateCta();
  container.append(card);
  focusHeading(title);
}

export function renderMedia(container, media, context) {
  clear(container);
  show(container, true);
  const resolved = { ...context, downloadBlocked: Boolean(context.downloadBlocked) };
  if (media.kind === "playlist") {
    renderPlaylist(container, media, resolved);
  } else {
    renderVideo(container, media, resolved);
  }
}
