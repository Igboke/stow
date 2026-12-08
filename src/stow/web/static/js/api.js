const TOKEN_KEY = "stow.token";

export class ApiError extends Error {
  constructor(message, { status = 0, code = "request_failed", hint = "" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.hint = hint;
  }
}

export function getToken() {
  return sessionStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(value) {
  const trimmed = String(value || "").trim();
  if (trimmed) {
    sessionStorage.setItem(TOKEN_KEY, trimmed);
  } else {
    sessionStorage.removeItem(TOKEN_KEY);
  }
}

export function tokenFromUrl() {
  const url = new URL(window.location.href);
  const value = url.searchParams.get("token");
  if (!value) {
    return "";
  }
  setToken(value);
  url.searchParams.delete("token");
  window.history.replaceState({}, "", url.pathname + url.search + url.hash);
  return value;
}

async function request(path, { method = "GET", body, headers = {} } = {}) {
  const requestHeaders = { Accept: "application/json", ...headers };
  const token = getToken();
  if (token) {
    requestHeaders["X-Stow-Token"] = token;
  }

  let payload;
  if (body !== undefined) {
    if (body instanceof FormData) {
      payload = body;
    } else {
      requestHeaders["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers: requestHeaders,
      body: payload,
      credentials: "same-origin",
    });
  } catch (error) {
    throw new ApiError("Stow can’t reach the local server. Is it still running?", {
      code: "network_error",
    });
  }

  if (response.status === 401) {
    window.dispatchEvent(new CustomEvent("stow:unauthorized"));
    throw new ApiError("This Stow needs its access token.", {
      status: 401,
      code: "unauthorized",
    });
  }

  if (response.status === 204) {
    return null;
  }

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const error = data && data.error ? data.error : {};
    throw new ApiError(error.message || "Something went wrong. Try again.", {
      status: response.status,
      code: error.code || "request_failed",
      hint: error.hint || "",
    });
  }

  return data;
}

export const api = {
  health() {
    return request("/api/health");
  },

  settings() {
    return request("/api/settings");
  },

  updateSettings(values) {
    return request("/api/settings", { method: "PATCH", body: values });
  },

  importCookies(file) {
    const body = new FormData();
    body.append("file", file, "cookies.txt");
    return request("/api/settings/cookies", { method: "POST", body });
  },

  deleteCookies() {
    return request("/api/settings/cookies", { method: "DELETE" });
  },

  checkUpdates() {
    return request("/api/updates");
  },

  resolve(url, mode = "auto") {
    return request("/api/resolve", { method: "POST", body: { url, mode } });
  },

  createJob(payload) {
    return request("/api/jobs", { method: "POST", body: payload });
  },

  listJobs({ limit = 50, status = "" } = {}) {
    const params = new URLSearchParams({ limit: String(limit) });
    if (status) {
      params.set("status", status);
    }
    return request(`/api/jobs?${params.toString()}`);
  },

  cancelJob(id) {
    return request(`/api/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
  },

  retryJob(id) {
    return request(`/api/jobs/${encodeURIComponent(id)}/retry`, { method: "POST" });
  },

  deleteJob(id) {
    return request(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" });
  },

  pairing(host = "") {
    const params = new URLSearchParams();
    if (host) {
      params.set("host", host);
    }
    const suffix = params.size ? `?${params.toString()}` : "";
    return request(`/api/pairing${suffix}`);
  },

  newPairingCode(host = "") {
    const params = new URLSearchParams();
    if (host) {
      params.set("host", host);
    }
    const suffix = params.size ? `?${params.toString()}` : "";
    return request(`/api/pairing/code${suffix}`, { method: "POST" });
  },

  enablePhoneAccess() {
    return request("/api/pairing/enable", { method: "POST" });
  },

  disablePhoneAccess() {
    return request("/api/pairing/disable", { method: "POST" });
  },

  disconnectDevice() {
    return request("/api/pairing/disconnect", { method: "POST" });
  },

  library() {
    return request("/api/library");
  },

  deleteFile(id) {
    return request(`/api/library/${encodeURIComponent(id)}`, { method: "DELETE" });
  },

  fileUrl(file) {
    const base = file.download_url || `/api/library/${encodeURIComponent(file.id)}/file`;
    const token = getToken();
    if (!token) {
      return base;
    }
    const separator = base.includes("?") ? "&" : "?";
    return `${base}${separator}token=${encodeURIComponent(token)}`;
  },
};
