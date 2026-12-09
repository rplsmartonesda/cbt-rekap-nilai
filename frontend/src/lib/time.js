/**
 * Asia/Jakarta (WIB) date & relative time formatting helpers (100% offline Intl).
 *
 * Relative rule:
 * - < 60 detik        -> "Barusan"
 * - 1..59 menit       -> "X menit yang lalu"
 * - 60..119 menit     -> "1 jam yang lalu" (maksimal 1 jam)
 * - >= 120 menit      -> "Rabu, 9 Des 2026 · 21.29 WIB"
 */

const JAKARTA_TZ = "Asia/Jakarta";

export function parseApiTimestamp(raw, { naiveAsJakarta = false } = {}) {
  if (!raw) return null;
  if (raw instanceof Date) return Number.isNaN(raw.getTime()) ? null : raw;

  const str = String(raw).trim();
  if (!str) return null;

  // Normalize space separator to 'T'
  const isoLike = str.includes(" ") && !str.includes("T") ? str.replace(" ", "T") : str;
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(isoLike);

  const normalized = hasZone
    ? isoLike
    : `${isoLike}${naiveAsJakarta ? "+07:00" : "Z"}`;

  const dt = new Date(normalized);
  return Number.isNaN(dt.getTime()) ? null : dt;
}

export function formatJakartaFull(raw, { withSeconds = false, naiveAsJakarta = false } = {}) {
  const dt = parseApiTimestamp(raw, { naiveAsJakarta });
  if (!dt) return raw ? String(raw) : "—";

  const datePart = new Intl.DateTimeFormat("id-ID", {
    timeZone: JAKARTA_TZ,
    weekday: "long",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(dt);

  const timePart = new Intl.DateTimeFormat("id-ID", {
    timeZone: JAKARTA_TZ,
    hour: "2-digit",
    minute: "2-digit",
    ...(withSeconds ? { second: "2-digit" } : {}),
    hour12: false,
  }).format(dt);

  return `${datePart} · ${timePart} WIB`;
}

export function formatJakartaRelative(raw, nowMs = Date.now(), { naiveAsJakarta = false } = {}) {
  const dt = parseApiTimestamp(raw, { naiveAsJakarta });
  if (!dt) return raw ? String(raw) : "—";

  const diffSec = Math.floor((nowMs - dt.getTime()) / 1000);
  if (diffSec < 60) {
    return "Barusan";
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return `${diffMin} menit yang lalu`;
  }
  if (diffMin < 120) {
    return "1 jam yang lalu";
  }
  return formatJakartaFull(dt);
}

export function getJakartaGreeting(now = new Date()) {
  const hourStr = new Intl.DateTimeFormat("en-US", {
    timeZone: JAKARTA_TZ,
    hour: "numeric",
    hour12: false,
  }).format(now);
  const hour = Number(hourStr) % 24;

  if (hour >= 4 && hour < 11) return "Selamat Pagi";
  if (hour >= 11 && hour < 15) return "Selamat Siang";
  if (hour >= 15 && hour < 18) return "Selamat Sore";
  return "Selamat Malam";
}

export function getJakartaNowLabel(now = new Date()) {
  const datePart = new Intl.DateTimeFormat("id-ID", {
    timeZone: JAKARTA_TZ,
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(now);

  const timePart = new Intl.DateTimeFormat("id-ID", {
    timeZone: JAKARTA_TZ,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(now);

  return `${datePart} · ${timePart} WIB`;
}
