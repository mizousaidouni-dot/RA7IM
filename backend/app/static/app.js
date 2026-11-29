const RAHIM_APP = {
  baseUrl() {
    if (window.location.origin && window.location.origin.startsWith("http")) {
      return window.location.origin.replace(/\/+$/, "");
    }
    return "https://ra7im-production.up.railway.app";
  },
  token() {
    return localStorage.getItem("rahim_token") || "";
  },
  setToken(val) {
    if (val) localStorage.setItem("rahim_token", val);
    else localStorage.removeItem("rahim_token");
  },
  user() {
    return localStorage.getItem("rahim_user") || "";
  },
  setUser(val) {
    if (val) localStorage.setItem("rahim_user", val);
    else localStorage.removeItem("rahim_user");
  },
  isSignedIn() {
    return Boolean(this.token() && this.user());
  },
  logout(redirectUrl = "auth.html") {
    this.setToken("");
    this.setUser("");
    window.location.href = redirectUrl;
  },
  tier() {
    return localStorage.getItem("rahim_tier") || "pro";
  },
  setTier(val) {
    localStorage.setItem("rahim_tier", val || "pro");
  }
};

function esc(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function syncServerHealth(statusId, latencyId, jsonId) {
  const statusEl = statusId ? document.getElementById(statusId) : null;
  const latEl = latencyId ? document.getElementById(latencyId) : null;
  const jsonEl = jsonId ? document.getElementById(jsonId) : null;
  const start = performance.now();

  try {
    const res = await fetch(`${RAHIM_APP.baseUrl()}/health`);
    const ms = Math.round(performance.now() - start);
    if (latEl) latEl.textContent = `${ms} ms`;
    const body = await res.json().catch(() => ({ ok: res.ok }));
    if (jsonEl) jsonEl.textContent = JSON.stringify(body, null, 2);
    if (statusEl) {
      statusEl.textContent = res.ok ? `متصل (${ms}ms)` : `HTTP ${res.status}`;
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = "غير متصل";
    if (latEl) latEl.textContent = "-- ms";
    if (jsonEl) jsonEl.textContent = JSON.stringify({ error: String(err) }, null, 2);
  }
}

window.addEventListener("DOMContentLoaded", () => {
  const uEl = document.getElementById("topUser");
  const logoutBtn = document.getElementById("logoutBtn");
  const signedIn = RAHIM_APP.isSignedIn();

  if (uEl) {
    uEl.textContent = signedIn ? RAHIM_APP.user() : "غير مسجل";
  }
  if (logoutBtn) {
    logoutBtn.style.display = signedIn ? "inline-flex" : "none";
  }
  syncServerHealth("topStatus", null, null);
});