const region = () => document.getElementById("toast-region");

export function showToast(message, { error = false, duration = 4200 } = {}) {
  const host = region();
  if (!host) {
    return;
  }
  const toast = document.createElement("div");
  toast.className = error ? "toast is-error" : "toast";
  toast.setAttribute("role", error ? "alert" : "status");
  toast.textContent = message;
  host.append(toast);
  window.setTimeout(() => {
    toast.remove();
  }, duration);
}
