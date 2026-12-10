import { useEffect } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, RotateCcw, Trash2, X } from "lucide-react";

/**
 * High-contrast confirmation dialog adapted from unlock/DisconnectDialog.jsx,
 * rendered via React Portal into `document.body` so it always centers cleanly
 * across the entire desktop viewport regardless of page scroll or CSS transforms.
 */
export default function ConfirmModal({
  open,
  title,
  description,
  consequences = [],
  confirmLabel = "Konfirmasi",
  cancelLabel = "Batal",
  tone = "danger", // "danger" | "warning"
  icon: CustomIcon = null,
  busy = false,
  onClose,
  onConfirm,
}) {
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [open, busy, onClose]);

  if (!open) return null;

  const isDanger = tone === "danger";
  const BadgeIcon = CustomIcon || (isDanger ? Trash2 : RotateCcw);

  return createPortal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-3 sm:p-6 overflow-y-auto">
      {/* Full-viewport backdrop */}
      <button
        type="button"
        aria-label="Tutup"
        tabIndex={-1}
        onClick={() => !busy && onClose()}
        className="fixed inset-0 cursor-default bg-school-navy/70 backdrop-blur-[3px] animate-backdrop-in"
      />

      <div className="relative w-full max-w-[27rem] my-auto animate-dialog-in">
        {/* Balanced signature yellow accent behind top-right corner */}
        <div
          aria-hidden
          className="hidden sm:block pointer-events-none absolute -top-2.5 -right-2.5 w-32 h-24 rounded-[26px] bg-school-yellow"
        />

        <div
          role="dialog"
          aria-modal="true"
          className="relative max-h-[90vh] overflow-y-auto bg-white rounded-[24px] shadow-[0_28px_60px_-20px_rgba(11,27,51,0.55)] border border-school-line/40"
        >
          {/* Compact, balanced Navy Header */}
          <div className="relative px-6 pt-5 pb-5 text-white bg-school-navy">
            <button
              type="button"
              onClick={onClose}
              disabled={busy}
              aria-label="Tutup"
              className="absolute grid w-8 h-8 transition-colors rounded-full top-4 right-4 place-items-center text-white/70 hover:text-white hover:bg-white/10 disabled:opacity-40"
            >
              <X className="w-4 h-4" strokeWidth={2.5} />
            </button>

            <div className="flex items-start gap-3.5 pr-8">
              <span
                className={`grid w-10 h-10 rounded-full place-items-center shrink-0 mt-0.5 ${
                  isDanger ? "bg-rose-600 text-white" : "bg-school-yellow text-school-navy"
                }`}
              >
                <BadgeIcon className="w-4 h-4" strokeWidth={2.5} />
              </span>
              <div className="min-w-0">
                <h3 className="text-lg font-extrabold leading-snug tracking-[-0.015em]">
                  {title}
                </h3>
                {description && (
                  <p className="mt-1 text-[13.5px] leading-relaxed text-white/75">
                    {description}
                  </p>
                )}
              </div>
            </div>
          </div>

          {/* White Body */}
          <div className="px-6 py-5 space-y-5">
            {consequences.length > 0 && (
              <div>
                <p className="text-[11px] font-extrabold tracking-[0.08em] uppercase text-school-muted">
                  Dampak aksi ini
                </p>
                <ul className="mt-2.5 space-y-2">
                  {consequences.map((text) => (
                    <li
                      key={text}
                      className="flex items-start gap-2.5 text-[13.5px] leading-snug font-semibold text-school-navy"
                    >
                      <AlertTriangle
                        className={`w-4 h-4 mt-0.5 shrink-0 ${
                          isDanger ? "text-rose-600" : "text-amber-600"
                        }`}
                        strokeWidth={2.5}
                      />
                      <span>{text}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5">
              <button
                type="button"
                onClick={onClose}
                disabled={busy}
                className="w-full sm:w-auto px-5 py-2.5 min-h-[44px] text-xs sm:text-sm font-extrabold transition-colors bg-white border-2 rounded-full border-school-line text-school-navy hover:border-school-navy/40 disabled:opacity-50"
              >
                {cancelLabel}
              </button>
              <button
                type="button"
                onClick={onConfirm}
                disabled={busy}
                className={`w-full sm:w-auto justify-center group inline-flex items-center gap-3 py-1.5 pl-5 pr-1.5 min-h-[44px] rounded-full text-xs sm:text-sm font-extrabold uppercase tracking-[0.03em] transition-colors disabled:opacity-50 ${
                  isDanger
                    ? "bg-rose-700 text-white hover:bg-rose-800"
                    : "bg-school-yellow text-school-navy hover:bg-school-yellow-hover"
                }`}
              >
                <span>{busy ? "Memproses..." : confirmLabel}</span>
                <span
                  className={`grid w-8 h-8 rounded-full place-items-center shrink-0 ${
                    isDanger ? "bg-white text-rose-700" : "bg-school-navy text-white"
                  }`}
                >
                  {busy ? (
                    <span className="w-3.5 h-3.5 border-2 rounded-full border-current/25 border-t-current animate-spin" />
                  ) : (
                    <BadgeIcon className="w-3.5 h-3.5" strokeWidth={2.5} />
                  )}
                </span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
