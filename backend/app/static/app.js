const RAHIM_STATE = {
  getBaseUrl() {
    const saved = localStorage.getItem("rahim_base_url");
    if (saved) return saved.replace(/\/+$/, "");
    if (window.location.origin && window.location.origin.startsWith("http")) {
      return window.location.origin.replace(/\/+$/, "");
    }
    return "https://ra7im-production.up.railway.app";
  },
  setBaseUrl(url) {
    localStorage.setItem("rahim_base_url", (url || "").trim().replace(/\/+$/, ""));
  },
  getToken() {
    return localStorage.getItem("rahim_jwt") || "";
  },
  setToken(token) {
    if (token) localStorage.setItem("rahim_jwt", token);
    else localStorage.removeItem("rahim_jwt");
  },
  getUser() {
    return localStorage.getItem("rahim_user") || "GUEST";
  },
  setUser(user) {
    localStorage.setItem("rahim_user", user || "GUEST");
  },
  getModelConfig() {
    return {
      tier: localStorage.getItem("rahim_tier") || "lite",
      model: localStorage.getItem("rahim_model") || "qwen2.5:7b"
    };
  },
  setModelConfig(tier, model) {
    localStorage.setItem("rahim_tier", tier);
    localStorage.setItem("rahim_model", model);
  }
};

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function pingBackendStatus(statusElId, pingElId, rawElId) {
  const base = RAHIM_STATE.getBaseUrl();
  const statusEl = statusElId ? document.getElementById(statusElId) : null;
  const pingEl = pingElId ? document.getElementById(pingElId) : null;
  const rawEl = rawElId ? document.getElementById(rawElId) : null;
  const t0 = performance.now();

  try {
    const res = await fetch(`${base}/health`);
    const ms = Math.round(performance.now() - t0);
    if (pingEl) pingEl.textContent = `${ms} ms`;
    const data = await res.json().catch(() => ({ ok: res.ok }));
    if (rawEl) rawEl.textContent = JSON.stringify(data, null, 2);
    if (statusEl) {
      statusEl.textContent = res.ok ? `متصل (${ms}ms)` : `HTTP ${res.status}`;
    }
    return { ok: res.ok, ms, data };
  } catch (err) {
    if (statusEl) statusEl.textContent = "غير متصل";
    if (pingEl) pingEl.textContent = "-- ms";
    if (rawEl) rawEl.textContent = JSON.stringify({ error: String(err) }, null, 2);
    return { ok: false, error: err };
  }
}

window.addEventListener("DOMContentLoaded", () => {
  const userLabel = document.getElementById("headerUser");
  if (userLabel) userLabel.textContent = RAHIM_STATE.getUser();
  pingBackendStatus("headerStatus", null, null);
});