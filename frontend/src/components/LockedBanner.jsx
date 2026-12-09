import { Lock, Unlock } from "lucide-react";
import { formatJakartaFull } from "../lib/time";

/**
 * Reusable Read-Only Archive status callout displayed across screens when the
 * active exam session is finalized/locked (`is_locked === true`).
 */
export default function LockedBanner({ session, onUnlock, detail }) {
  if (!session?.is_locked) return null;

  return (
    <div
      role="status"
      className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between px-4 py-3.5 sm:px-5 rounded-2xl bg-school-yellow-tint border-2 border-school-yellow/80 text-school-navy shadow-[0_10px_24px_-20px_rgba(11,27,51,0.35)]"
    >
      <div className="flex items-start gap-3 min-w-0">
        <span className="grid w-9 h-9 rounded-full place-items-center bg-school-navy text-school-yellow shrink-0 mt-0.5">
          <Lock className="w-4 h-4" strokeWidth={2.5} />
        </span>
        <div className="min-w-0">
          <p className="text-sm font-extrabold leading-snug">
            Sesi &ldquo;{session.name}&rdquo; berstatus Selesai · Terkunci (Mode Arsip Read-Only)
          </p>
          <p className="mt-0.5 text-xs sm:text-[13px] font-medium text-school-navy/85 leading-relaxed">
            {detail ||
              "Perubahan data dikunci agar arsip ujian tetap aman. Anda tetap dapat melihat rekap, riwayat audit, dan Export Excel."}
            {session.locked_at && (
              <span className="ml-1.5 font-semibold text-school-muted">
                (Dikunci {formatJakartaFull(session.locked_at)})
              </span>
            )}
          </p>
        </div>
      </div>

      {onUnlock && (
        <button
          type="button"
          onClick={() => onUnlock(session)}
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-full bg-school-navy text-school-yellow text-xs font-extrabold hover:bg-school-navy-2 transition-colors shrink-0"
        >
          <Unlock className="w-3.5 h-3.5" strokeWidth={2.5} />
          <span>Buka Kunci Sesi</span>
        </button>
      )}
    </div>
  );
}
