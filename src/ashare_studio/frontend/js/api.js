// Lightweight API client with automatic X-Studio-Session bootstrap

let _sessionToken = "";

export async function ensureSession() {
  if (_sessionToken) return _sessionToken;
  const resp = await fetch("/api/session/bootstrap", { credentials: "same-origin" });
  if (!resp.ok) throw new Error(`会话初始化失败 (${resp.status})`);
  const data = await resp.json();
  _sessionToken = data.session_token || "";
  return _sessionToken;
}

export async function apiGet(path) {
  const resp = await fetch(path, { credentials: "same-origin" });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `请求失败 (${resp.status})`);
  }
  return data;
}

export async function apiPost(path, body = {}) {
  const token = await ensureSession();
  const resp = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-Studio-Session": token,
    },
    body: JSON.stringify(body),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    if (resp.status === 403 && _sessionToken) {
      // Refresh session token once in case server restarted
      _sessionToken = "";
      const refreshed = await ensureSession();
      const retry = await fetch(path, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Studio-Session": refreshed,
        },
        body: JSON.stringify(body),
      });
      const retryData = await retry.json().catch(() => ({}));
      if (retry.ok) return retryData;
      throw new Error(retryData.detail || `请求失败 (${retry.status})`);
    }
    throw new Error(data.detail || `请求失败 (${resp.status})`);
  }
  return data;
}

export function fmtPct(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "-";
  const n = Number(v) * 100;
  return `${n >= 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

export function fmtNum(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "-";
  return Number(v).toFixed(digits);
}
