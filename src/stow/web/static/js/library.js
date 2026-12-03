import { api } from "./api.js";
import { cloneTemplate, clear, setText, show } from "./dom.js";
import { formatBytes, formatDate, plural } from "./format.js";

function absolutePath(file, downloadsDir) {
  if (!downloadsDir) {
    return file.relative_path;
  }
  const separator = downloadsDir.includes("\\") ? "\\" : "/";
  const root = downloadsDir.replace(/[\\/]$/, "");
  const relative = file.relative_path.replace(/[\\/]/g, separator);
  return `${root}${separator}${relative}`;
}

async function copyText(value) {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(value);
      return;
    } catch {
      // Fall through to the selection-based copy path.
    }
  }
  const field = document.createElement("textarea");
  field.value = value;
  field.setAttribute("readonly", "");
  field.style.position = "fixed";
  field.style.opacity = "0";
  document.body.append(field);
  field.select();
  document.execCommand("copy");
  field.remove();
}

export function renderLibrary(files, context) {
  const list = document.getElementById("library-list");
  const empty = document.getElementById("library-empty");
  const count = document.getElementById("library-count");
  const savingTo = document.getElementById("saving-to");
  const footerPath = document.getElementById("save-path-footer");
  if (!list || !empty) {
    return;
  }

  clear(list);
  show(empty, files.length === 0);
  setText(count, files.length ? plural(files.length, "file") : "");
  if (context.downloadsDir) {
    show(savingTo, true);
    setText(footerPath, context.downloadsDir);
  }

  for (const file of files) {
    const row = cloneTemplate("library-row-template");
    const title = row.querySelector(".library-title");
    const meta = row.querySelector(".library-meta");
    const download = row.querySelector(".library-download");
    const copy = row.querySelector(".library-copy");
    const remove = row.querySelector(".library-remove");
    const confirm = row.querySelector(".remove-confirm");
    const confirmRemove = row.querySelector(".confirm-remove");
    const confirmKeep = row.querySelector(".confirm-keep");

    setText(title, file.title || file.filename);
    const parts = [formatBytes(file.size), formatDate(file.created_at), file.filename];
    setText(meta, parts.filter(Boolean).join(" · "));

    download.href = api.fileUrl(file);
    download.setAttribute("download", file.filename);

    copy.addEventListener("click", async () => {
      try {
        await copyText(absolutePath(file, context.downloadsDir));
        context.onCopied?.();
      } catch {
        context.onError("Couldn’t copy the path. Select it from the footer instead.");
      }
    });

    const closeConfirm = () => {
      show(confirm, false);
      remove.disabled = false;
      remove.focus();
    };

    remove.addEventListener("click", () => {
      show(confirm, true);
      remove.disabled = true;
      confirmRemove.focus();
    });
    confirmKeep.addEventListener("click", closeConfirm);
    confirm.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closeConfirm();
      }
    });

    confirmRemove.addEventListener("click", async () => {
      confirmRemove.disabled = true;
      confirmRemove.textContent = "Removing…";
      try {
        await context.onDelete(file);
        context.onDeleted?.(file);
      } catch (error) {
        confirmRemove.disabled = false;
        confirmRemove.textContent = "Remove file";
        context.onError(error);
      }
    });

    list.append(row);
  }
}
