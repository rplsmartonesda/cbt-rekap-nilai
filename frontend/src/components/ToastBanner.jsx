import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";

/** Non-blocking toast notification bar positioned cleanly at bottom-right. */
export default function ToastBanner({ toast, onDismiss }) {
  if (!toast) return null;

  const styles = {
    success: "bg-emerald-50 border-emerald-300 text-emerald-950",
    warning: "bg-school-yellow-tint border-school-yellow text-school-navy",
    error: "bg-rose-50 border-rose-300 text-rose-950",
    info: "bg-white border-school-line text-school-navy",
  }[toast.tone || "info"];

  const Icon = {
    success: CheckCircle2,
    warning: AlertTriangle,
    error: AlertTriangle,
    info: Info,
  }[toast.tone || "info"];

  const iconColor = {
    success: "text-emerald-700",
    warning: "text-school-navy",
    error: "text-rose-700",
    info: "text-school-navy",
  }[toast.tone || "info"];

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-20 right-3 md:bottom-24 md:right-6 z-50 w-[min(30rem,calc(100vw-1.5rem))] max-h-[calc(100dvh-7rem)] overflow-y-auto animate-dialog-in"
    >
      <div
        className={`flex items-start gap-3 px-4 py-3.5 border-2 rounded-2xl shadow-[0_18px_36px_-16px_rgba(11,27,51,0.35)] ${styles}`}
      >
        <Icon className={`w-5 h-5 mt-0.5 shrink-0 ${iconColor}`} strokeWidth={2.5} />
        <div className="min-w-0 flex-1 text-sm">
          {toast.title && <p className="font-extrabold leading-snug">{toast.title}</p>}
          {toast.message && <p className="mt-0.5 leading-relaxed opacity-90 break-words">{toast.message}</p>}
          {toast.action && (
            <button
              type="button"
              onClick={toast.action.onClick}
              className="mt-2 inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-school-navy text-school-yellow text-xs font-extrabold hover:bg-school-navy-2 transition-colors"
            >
              {toast.action.label}
            </button>
          )}
        </div>
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Tutup notifikasi"
          className="p-1 rounded-full opacity-65 hover:opacity-100 transition-opacity"
        >
          <X className="w-4 h-4" strokeWidth={2.5} />
        </button>
      </div>
    </div>
  );
}
