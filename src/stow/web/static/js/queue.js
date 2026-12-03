import { cloneTemplate, clear, setText, show } from "./dom.js";
import { formatEta, formatSpeed } from "./format.js";

const STATUS = {
  queued: { label: "Queued", className: "" },
  running: { label: "Downloading", className: "is-live" },
  completed: { label: "Filed", className: "is-filed" },
  failed: { label: "Failed", className: "is-live" },
  cancelled: { label: "Cancelled", className: "" },
};

function statusFor(job) {
  return STATUS[job.status] || { label: job.status, className: "" };
}

function jobTitle(job) {
  return job.title || (job.kind === "playlist" ? "YouTube playlist" : "YouTube video");
}

function subtitle(job) {
  if (job.status === "running") {
    if (job.current_index && job.total_items && job.current_title) {
      return `Downloading ${job.current_index} of ${job.total_items} — ${job.current_title}`;
    }
    return job.current_title || "Downloading…";
  }
  if (job.status === "queued") {
    return job.playlist_items
      ? "Waiting for the current download · selected videos"
      : "Waiting for the current download";
  }
  if (job.status === "failed") {
    return job.error?.message || "The download failed.";
  }
  if (job.status === "cancelled") {
    return "Cancelled. No file was kept.";
  }
  return "";
}

function progressMeta(job) {
  if (job.status !== "running") {
    return job.quality ? `Quality ${job.quality}` : "";
  }
  const parts = [`${Math.round(job.progress || 0)}%`];
  const speed = formatSpeed(job.speed);
  if (speed) {
    parts.push(speed);
  }
  const eta = formatEta(job.eta);
  if (eta) {
    parts.push(`${eta} left`);
  }
  return parts.join(" · ");
}

function actionButton(label, className, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `button ghost ${className}`.trim();
  button.textContent = label;
  button.addEventListener("click", handler);
  return button;
}

export function renderQueue(jobs, context) {
  const list = document.getElementById("queue-list");
  const empty = document.getElementById("queue-empty");
  const count = document.getElementById("queue-count");
  const summary = document.getElementById("queue-summary");
  if (!list || !empty) {
    return;
  }

  clear(list);
  show(empty, jobs.length === 0);
  setText(count, jobs.length ? String(jobs.length) : "");
  const active = jobs.filter((job) => job.status === "queued" || job.status === "running");
  const queued = jobs.filter((job) => job.status === "queued").length;
  if (active.length === 0) {
    setText(summary, jobs.length ? "No active downloads." : "");
  } else if (queued > 0) {
    setText(summary, `${active.length} active · ${queued} waiting`);
  } else {
    setText(summary, `${active.length} active`);
  }

  for (const job of jobs) {
    const row = cloneTemplate("queue-row-template");
    const title = row.querySelector(".queue-title");
    const stamp = row.querySelector(".queue-stamp");
    const sub = row.querySelector(".queue-sub");
    const track = row.querySelector(".progress-track");
    const fill = row.querySelector(".progress-fill");
    const meta = row.querySelector(".queue-meta");
    const error = row.querySelector(".queue-error");
    const actions = row.querySelector(".queue-actions");
    const state = statusFor(job);

    setText(title, jobTitle(job));
    setText(stamp, state.label);
    if (state.className) {
      stamp.classList.add(state.className);
    }
    setText(sub, subtitle(job));
    setText(meta, progressMeta(job));

    const progress = Math.max(0, Math.min(100, Number(job.progress) || 0));
    track.setAttribute("aria-valuenow", String(Math.round(progress)));
    track.setAttribute("aria-label", `${jobTitle(job)} progress`);
    fill.style.width = `${progress}%`;
    track.classList.toggle("is-complete", job.status === "completed");

    if (job.status === "failed") {
      show(error, true);
      error.textContent = job.error?.hint
        ? `${job.error.message || "The download failed."} ${job.error.hint}`
        : job.error?.message || "The download failed. Check your connection and retry.";
    }

    row.classList.toggle(
      "is-terminal",
      job.status === "failed" || job.status === "cancelled",
    );

    if (job.status === "queued" || job.status === "running") {
      if (job.cancel_requested) {
        const cancelling = actionButton("Cancelling…", "", () => {});
        cancelling.disabled = true;
        actions.append(cancelling);
      } else {
        actions.append(
          actionButton("Cancel download", "", async (event) => {
            const button = event.currentTarget;
            button.disabled = true;
            button.textContent = "Cancelling…";
            try {
              await context.onCancel(job.id);
            } catch (failure) {
              button.disabled = false;
              button.textContent = "Cancel download";
              context.onError(failure);
            }
          }),
        );
      }
    } else if (job.status === "failed" || job.status === "cancelled") {
      actions.append(
        actionButton("Retry", "", async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          try {
            await context.onRetry(job.id);
          } catch (failure) {
            button.disabled = false;
            context.onError(failure);
          }
        }),
      );
      actions.append(
        actionButton("Remove", "danger", async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          try {
            await context.onDelete(job.id);
          } catch (failure) {
            button.disabled = false;
            context.onError(failure);
          }
        }),
      );
    }

    list.append(row);
  }
}
