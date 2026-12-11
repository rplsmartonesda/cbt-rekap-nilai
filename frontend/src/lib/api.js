/**
 * Local REST API client for CBT Rekap Nilai (100% offline loopback).
 * Supports dual-mode export: native Windows Save Dialog via PyWebView bridge
 * when available, or standard browser Blob download otherwise.
 */

const BASE = "";

export class ApiError extends Error {
  constructor(message, status, data = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

async function requestJson(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      credentials: "same-origin",
      ...options,
      headers,
    });
  } catch {
    throw new ApiError("Backend lokal tidak dapat dihubungi. Pastikan aplikasi berjalan normal.", 0);
  }

  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const payload = isJson ? await res.json().catch(() => null) : null;

  if (!res.ok) {
    if (
      res.status === 401 &&
      payload &&
      payload.code === "LAN_PIN_REQUIRED" &&
      typeof window !== "undefined"
    ) {
      window.dispatchEvent(new CustomEvent("cbt:lan-pin-required"));
    }
    const detail =
      (payload && (payload.detail || payload.message)) ||
      `Permintaan gagal (HTTP ${res.status}).`;
    throw new ApiError(detail, res.status, payload);
  }
  return payload;
}

// ---------------------------------------------------------------------------
// System & In-App Auto-Updater
// ---------------------------------------------------------------------------
export const getSystemInfo = () => requestJson("/api/system/info");
export const getSystemHealth = () => requestJson("/api/system/health");
export const getDisplayPreferences = () => requestJson("/api/system/preferences");
export const updateDisplayPreferences = (payload) =>
  requestJson("/api/system/preferences", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
export const checkForUpdates = () => requestJson("/api/system/updates/check");
export const installUpdate = (payload) =>
  requestJson("/api/system/updates/install", {
    method: "POST",
    body: JSON.stringify(payload),
  });

// ---------------------------------------------------------------------------
// LAN Access (Wi-Fi / Intranet Sekolah)
// ---------------------------------------------------------------------------
export const getLanClientStatus = () => requestJson("/api/system/lan/client-status");
export const verifyLanPin = (pin) =>
  requestJson("/api/system/lan/verify-pin", {
    method: "POST",
    body: JSON.stringify({ pin }),
  });
export const logoutLanSession = () =>
  requestJson("/api/system/lan/logout", {
    method: "POST",
  });
export const getLanConfig = () => requestJson("/api/system/lan/config");
export const updateLanConfig = (payload) =>
  requestJson("/api/system/lan/config", {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export async function revealExportedFile(filePath) {
  const pyApi = typeof window !== "undefined" ? window.pywebview?.api : null;
  if (pyApi && typeof pyApi.reveal_file === "function" && filePath) {
    return pyApi.reveal_file(filePath);
  }
  return false;
}

export async function confirmCloseDesktopApp() {
  const pyApi = typeof window !== "undefined" ? window.pywebview?.api : null;
  if (pyApi && typeof pyApi.confirm_close_app === "function") {
    return pyApi.confirm_close_app();
  }
  return false;
}

// ---------------------------------------------------------------------------
// Sessions, Subjects & Aliases
// ---------------------------------------------------------------------------
export const listSessions = () => requestJson("/api/sessions");

export const createSession = (data) =>
  requestJson("/api/sessions", { method: "POST", body: JSON.stringify(data) });

export const updateSession = (sessionId, data) =>
  requestJson(`/api/sessions/${sessionId}`, { method: "PATCH", body: JSON.stringify(data) });

export const deleteSession = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}`, { method: "DELETE" });

export const activateSession = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/activate`, { method: "POST" });

export const deactivateSession = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/deactivate`, { method: "POST" });

export const lockSession = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/lock`, { method: "POST" });

export const unlockSession = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/unlock`, { method: "POST" });

export const getSessionOverview = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/overview`);

export const listSubjects = (sessionId, gradeLevel = null) => {
  const qs = gradeLevel ? `?grade_level=${encodeURIComponent(gradeLevel)}` : "";
  return requestJson(`/api/sessions/${sessionId}/subjects${qs}`);
};

export const createSubject = (sessionId, gradeLevel, displayName) =>
  requestJson(`/api/sessions/${sessionId}/subjects`, {
    method: "POST",
    body: JSON.stringify({ grade_level: gradeLevel, display_name: displayName }),
  });

export const renameSubject = (sessionId, subjectId, displayName) =>
  requestJson(`/api/sessions/${sessionId}/subjects/${subjectId}`, {
    method: "PATCH",
    body: JSON.stringify({ display_name: displayName }),
  });

export const reorderSubjects = (sessionId, gradeLevel, subjectIds) =>
  requestJson(`/api/sessions/${sessionId}/subjects/reorder`, {
    method: "POST",
    body: JSON.stringify({ grade_level: gradeLevel, subject_ids: subjectIds }),
  });

export const listAliases = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/aliases`);

export const deleteAlias = (sessionId, aliasId) =>
  requestJson(`/api/sessions/${sessionId}/aliases/${aliasId}`, { method: "DELETE" });

// ---------------------------------------------------------------------------
// Imports (CBT .xls & Master .xlsx)
// ---------------------------------------------------------------------------
export const previewCbtUpload = (sessionId, files, options = {}) => {
  const form = new FormData();
  for (const file of files) {
    form.append("files", file);
  }
  if (options.add_new_students !== undefined) {
    form.append("add_new_students", String(Boolean(options.add_new_students)));
  }
  if (options.auto_heal_codes !== undefined) {
    form.append("auto_heal_codes", String(Boolean(options.auto_heal_codes)));
  }
  if (options.overwrite_manual !== undefined) {
    form.append("overwrite_manual", String(Boolean(options.overwrite_manual)));
  }
  return requestJson(`/api/sessions/${sessionId}/imports/cbt/preview`, {
    method: "POST",
    body: form,
  });
};

export const repreviewCbtStaged = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/imports/cbt/repreview`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const commitCbtUpload = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/imports/cbt/commit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const previewMasterUpload = (sessionId, file) => {
  const form = new FormData();
  form.append("file", file);
  return requestJson(`/api/sessions/${sessionId}/imports/master/preview`, {
    method: "POST",
    body: form,
  });
};

export const commitMasterUpload = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/imports/master/commit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

// ---------------------------------------------------------------------------
// Recap & Manual Edit
// ---------------------------------------------------------------------------
export const getGradeRecap = (sessionId, gradeLevel, params = {}) => {
  const qs = new URLSearchParams();
  if (params.view_mode) qs.set("view_mode", params.view_mode);
  if (params.class_name) qs.set("class_name", params.class_name);
  if (params.q) qs.set("q", params.q);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return requestJson(`/api/sessions/${sessionId}/recap/${gradeLevel}${suffix}`);
};

export const getAttendancePreview = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/attendance`);

export const uploadAttendance = (sessionId, file) => {
  const form = new FormData();
  form.append("file", file);
  return requestJson(`/api/sessions/${sessionId}/attendance`, { method: "POST", body: form });
};

export const applyAttendance = (sessionId, revision, selectionKeys) =>
  requestJson(`/api/sessions/${sessionId}/attendance/apply`, {
    method: "POST",
    body: JSON.stringify({ revision, selection_keys: selectionKeys }),
  });

export const manualEditScore = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/scores/manual`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const saveRecapStyles = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/recap/styles`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export const moveRecapRows = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/recap/rows/move`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

// ---------------------------------------------------------------------------
// Conversions
// ---------------------------------------------------------------------------
export const getConversions = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/conversions`);

export const saveConversionRule = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/conversions`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export const saveGradeRulesBulk = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/conversions/grades/bulk`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export const deleteConversionRule = (sessionId, ruleId) =>
  requestJson(`/api/sessions/${sessionId}/conversions/${ruleId}`, {
    method: "DELETE",
  });

export const previewConversionSimulator = (sessionId, payload) =>
  requestJson(`/api/sessions/${sessionId}/conversions/preview`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

// ---------------------------------------------------------------------------
// Snapshots & Audit Batches
// ---------------------------------------------------------------------------
export const listImportBatches = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/batches`);

export const listExportHistory = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/exports`);

export const listSnapshots = (sessionId) =>
  requestJson(`/api/sessions/${sessionId}/snapshots`);

export const restoreSnapshot = (sessionId, snapshotId, payload = {}) =>
  requestJson(`/api/sessions/${sessionId}/snapshots/${snapshotId}/restore`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

// ---------------------------------------------------------------------------
// Dual-Mode Export (.xlsx): PyWebView Native Save Dialog OR Browser Blob
// ---------------------------------------------------------------------------
function extractFilenameFromDisposition(headerVal, fallback) {
  if (!headerVal) return fallback;
  const utf8Match = headerVal.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match && utf8Match[1]) {
    try {
      return decodeURIComponent(utf8Match[1]);
    } catch {
      // ignore decode error
    }
  }
  const basicMatch = headerVal.match(/filename="([^"]+)"/i);
  if (basicMatch && basicMatch[1]) return basicMatch[1];
  return fallback;
}

export async function exportSessionExcel(
  sessionId,
  { export_mode, grades, highlight_tu, highlight_empty_cells, empty_cell_color, suggestedName },
) {
  const defaultFilename = suggestedName || "DAFTAR_NILAI_CBT.xlsx";
  const bodyPayload = {
    export_mode,
    grades,
    highlight_tu,
    ...(highlight_empty_cells !== undefined ? { highlight_empty_cells } : {}),
    ...(empty_cell_color !== undefined ? { empty_cell_color } : {}),
  };

  // 1. Desktop mode (PyWebView bridge for Milestone 5)
  const pyApi = typeof window !== "undefined" ? window.pywebview?.api : null;
  if (pyApi && typeof pyApi.save_xlsx_dialog === "function") {
    const selectedPath = await pyApi.save_xlsx_dialog(defaultFilename);
    if (!selectedPath) {
      return { cancelled: true };
    }
    const saved = await requestJson(`/api/sessions/${sessionId}/export`, {
      method: "POST",
      body: JSON.stringify({
        ...bodyPayload,
        save_to_path: selectedPath,
      }),
    });
    return { cancelled: false, mode: "desktop", ...saved };
  }

  // 2. Browser download fallback
  let res;
  try {
    res = await fetch(`${BASE}/api/sessions/${sessionId}/export`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bodyPayload),
    });
  } catch {
    throw new ApiError("Backend lokal tidak dapat dihubungi saat export Excel.", 0);
  }

  if (!res.ok) {
    const payload = await res.json().catch(() => null);
    if (
      res.status === 401 &&
      payload &&
      payload.code === "LAN_PIN_REQUIRED" &&
      typeof window !== "undefined"
    ) {
      window.dispatchEvent(new CustomEvent("cbt:lan-pin-required"));
    }
    throw new ApiError(
      (payload && payload.detail) || `Gagal export Excel (HTTP ${res.status}).`,
      res.status,
      payload,
    );
  }

  const blob = await res.blob();
  const filename = extractFilenameFromDisposition(
    res.headers.get("content-disposition"),
    defaultFilename,
  );
  const sheetsHeader = res.headers.get("x-export-sheets") || "";
  const sheet_names = sheetsHeader ? sheetsHeader.split(",") : [];

  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);

  return {
    cancelled: false,
    mode: "browser",
    filename,
    bytes_written: blob.size,
    sheet_names,
  };
}
