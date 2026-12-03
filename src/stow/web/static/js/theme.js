const THEME_KEY = "stow.theme";

function storedTheme() {
  try {
    const value = localStorage.getItem(THEME_KEY);
    return value === "light" || value === "dark" ? value : "";
  } catch {
    return "";
  }
}

function systemTheme() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function paintChrome(theme) {
  const meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) {
    return;
  }
  meta.setAttribute("content", theme === "dark" ? "#121512" : "#f1f2ed");
}

function effectiveTheme() {
  const explicit = document.documentElement.dataset.theme;
  if (explicit === "light" || explicit === "dark") {
    return explicit;
  }
  return systemTheme();
}

export function initTheme() {
  const toggle = document.getElementById("theme-toggle");
  const explicit = storedTheme();
  if (explicit) {
    document.documentElement.dataset.theme = explicit;
  }
  paintChrome(effectiveTheme());

  const sync = () => {
    const dark = effectiveTheme() === "dark";
    toggle?.setAttribute("aria-pressed", dark ? "true" : "false");
    toggle?.setAttribute("aria-label", dark ? "Use light theme" : "Use dark theme");
    paintChrome(effectiveTheme());
  };
  sync();

  toggle?.addEventListener("click", () => {
    const next = effectiveTheme() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      // Private browsing can refuse storage; the theme still applies for this page.
    }
    sync();
  });

  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (!storedTheme()) {
      sync();
    }
  });

  return sync;
}
