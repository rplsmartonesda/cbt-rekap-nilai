/** Shared color presets & contrast helpers for empty-cell highlighting (100% offline). */

export const DEFAULT_DISPLAY_PREFS = {
  highlight_empty_cells: false,
  empty_cell_color: "#F1F5F9",
};

export const EMPTY_CELL_COLOR_PRESETS = [
  { hex: "#F1F5F9", label: "Abu Sangat Muda" },
  { hex: "#E2E8F0", label: "Abu-abu Lembut" },
  { hex: "#CBD5E1", label: "Abu Sedang (Cetak)" },
  { hex: "#FEF9C3", label: "Kuning Muda" },
  { hex: "#FFEDD5", label: "Oranye Muda" },
  { hex: "#E0F2FE", label: "Biru Muda" },
  { hex: "#DCFCE7", label: "Hijau Muda" },
  { hex: "#F3E8FF", label: "Ungu Muda" },
];

export function normalizeHexColor(raw) {
  if (typeof raw !== "string") return null;
  const cleaned = raw.trim();
  const m6 = cleaned.match(/^#?([0-9a-fA-F]{6})$/);
  if (m6) return `#${m6[1].toUpperCase()}`;
  const m3 = cleaned.match(/^#?([0-9a-fA-F]{3})$/);
  if (m3) {
    const [r, g, b] = m3[1].toUpperCase().split("");
    return `#${r}${r}${g}${g}${b}${b}`;
  }
  return null;
}

/** Return true when a `#RRGGBB` color is perceptually dark so text/dash stays legible. */
export function isDarkHexColor(hex) {
  const norm = normalizeHexColor(hex);
  if (!norm) return false;
  const r = parseInt(norm.slice(1, 3), 16);
  const g = parseInt(norm.slice(3, 5), 16);
  const b = parseInt(norm.slice(5, 7), 16);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance < 0.52;
}
