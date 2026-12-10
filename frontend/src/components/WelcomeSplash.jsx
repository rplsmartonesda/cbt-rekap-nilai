import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import {
  ArrowRight,
  Calculator,
  Database,
  FolderKanban,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import Highlight from "./Highlight";
import PrimaryPill from "./PrimaryPill";
import { getJakartaGreeting, getJakartaNowLabel } from "../lib/time";

export const WELCOME_HIDE_KEY = "cbt_rekap_hide_welcome_v1";

/**
 * Warm, high-impact institutional Welcome modal shown on app startup.
 * Crafted in SMK Antartika 1 Sidoarjo Navy & School Yellow visual language.
 */
export default function WelcomeSplash({ open, activeSession, appVersion, onClose }) {
  const [dontShowAgain, setDontShowAgain] = useState(false);

  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => {
      if (e.key === "Escape" || e.key === "Enter") {
        e.preventDefault();
        if (dontShowAgain) {
          try {
            localStorage.setItem(WELCOME_HIDE_KEY, "1");
          } catch {
            // ignore storage errors
          }
        }
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [open, dontShowAgain, onClose]);

  if (!open) return null;

  const greeting = getJakartaGreeting();
  const nowLabel = getJakartaNowLabel();

  const handleEnter = () => {
    if (dontShowAgain) {
      try {
        localStorage.setItem(WELCOME_HIDE_KEY, "1");
      } catch {
        // ignore storage errors
      }
    }
    onClose();
  };

  return createPortal(
    <div className="fixed inset-0 z-[110] flex items-center justify-center p-3 sm:p-6 overflow-y-auto">
      {/* Backdrop */}
      <button
        type="button"
        aria-label="Mulai aplikasi"
        tabIndex={-1}
        onClick={handleEnter}
        className="fixed inset-0 cursor-default bg-school-navy/80 backdrop-blur-[4px] animate-backdrop-in"
      />

      <div className="relative w-full max-w-xl my-auto animate-dialog-in">
        {/* Signature Yellow Accent Corners */}
        <div
          aria-hidden
          className="hidden sm:block pointer-events-none absolute -top-3 -right-3 w-40 h-28 rounded-[28px] bg-school-yellow"
        />
        <div
          aria-hidden
          className="hidden sm:block pointer-events-none absolute -bottom-2.5 -left-2.5 w-24 h-20 rounded-[24px] bg-school-yellow/80"
        />

        <div
          role="dialog"
          aria-modal="true"
          className="relative max-h-[90vh] overflow-y-auto bg-white rounded-[26px] shadow-[0_32px_70px_-24px_rgba(11,27,51,0.68)] border border-school-line/40"
        >
          {/* Rich Navy Hero Header with Subtle Blueprint Grid */}
          <div
            className="relative px-6 pt-6 pb-7 text-white sm:px-8 sm:pt-7 bg-school-navy overflow-hidden"
            style={{
              backgroundImage:
                "linear-gradient(to right, rgba(255,255,255,0.045) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.045) 1px, transparent 1px)",
              backgroundSize: "28px 28px",
            }}
          >
            {/* Soft Gold Ambient Glow */}
            <div
              aria-hidden
              className="pointer-events-none absolute -top-20 -right-16 w-64 h-64 rounded-full bg-school-yellow/15 blur-3xl"
            />

            <div className="relative flex items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className="grid w-12 h-12 rounded-2xl place-items-center bg-white p-1.5 shadow-md shrink-0">
                  <img
                    src="/LOGO-ANTARTIKA.png"
                    alt="Logo SMK Antartika 1 Sidoarjo"
                    className="object-contain w-full h-full"
                  />
                </span>
                <div>
                  <p className="text-xs font-extrabold uppercase tracking-[0.1em] text-school-yellow">
                    SMK Antartika 1 Sidoarjo
                  </p>
                  <p className="text-[11px] font-semibold text-white/70 tabular-nums">
                    {nowLabel}
                  </p>
                </div>
              </div>

              <span className="px-2.5 py-1 rounded-full bg-white/10 border border-white/15 font-mono text-[11px] font-bold text-school-yellow">
                v{appVersion || "0.1.0"}
              </span>
            </div>

            <div className="relative mt-6">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-school-yellow/15 border border-school-yellow/35 text-school-yellow text-xs font-extrabold">
                <Sparkles className="w-3.5 h-3.5" strokeWidth={2.5} />
                <span>{greeting}, Proktor!</span>
              </span>

              <h2 className="mt-3 text-2xl sm:text-[1.9rem] font-extrabold leading-[1.12] tracking-[-0.025em]">
                Selamat Datang di CBT{" "}
                <Highlight className="mt-0.5">Rekap Nilai</Highlight>
              </h2>
              <p className="mt-2.5 text-sm leading-relaxed text-white/75 max-w-[48ch]">
                Otomasi rekap nilai ujian CBT cepat, presisi, dan 100% offline — dari file{" "}
                <code className="font-mono text-school-yellow">.xls</code> langsung jadi Master Excel rapi dalam hitungan detik.
              </p>
            </div>
          </div>

          {/* White Body */}
          <div className="px-6 py-5 sm:px-8 sm:py-6 space-y-5">
            {/* Active Session Live Card */}
            <div className="p-4 rounded-2xl bg-school-paper border border-school-line flex items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <span className="grid w-10 h-10 rounded-xl place-items-center bg-school-navy text-school-yellow shrink-0">
                  <FolderKanban className="w-5 h-5" strokeWidth={2.25} />
                </span>
                <div className="min-w-0">
                  <p className="text-[11px] font-extrabold uppercase tracking-[0.08em] text-school-muted">
                    {activeSession ? "Sesi Ujian Aktif Saat Ini" : "Siap Memulai"}
                  </p>
                  {activeSession ? (
                    <>
                      <p className="text-sm sm:text-base font-extrabold text-school-navy truncate">
                        {activeSession.name}
                      </p>
                      <p className="text-xs font-semibold text-school-muted tabular-nums">
                        {activeSession.student_count} siswa · {activeSession.subject_count} mapel tersimpan di database lokal
                      </p>
                    </>
                  ) : (
                    <p className="text-sm font-extrabold text-school-navy">
                      Buat sesi ujian pertama Anda untuk mulai merekap nilai.
                    </p>
                  )}
                </div>
              </div>
            </div>

            {/* 3 Quick Pillars */}
            <div className="grid grid-cols-3 gap-2.5 text-center">
              {[
                { Icon: Database, title: "100% Offline", sub: "SQLite Lokal Aman" },
                { Icon: ShieldCheck, title: "Smart Merge", sub: "Susulan & Auto-Heal" },
                { Icon: Calculator, title: "Presisi Eksak", sub: "Decimal ROUND_HALF_UP" },
              ].map(({ Icon, title, sub }) => (
                <div
                  key={title}
                  className="p-3 rounded-xl bg-white border border-school-line"
                >
                  <Icon className="w-4 h-4 mx-auto text-school-navy" strokeWidth={2.5} />
                  <p className="mt-1.5 text-xs font-extrabold text-school-navy">{title}</p>
                  <p className="text-[11px] text-school-muted leading-tight mt-0.5">{sub}</p>
                </div>
              ))}
            </div>

            {/* Footer Action Row */}
            <div className="pt-2 border-t border-school-line flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <label className="inline-flex items-center gap-2 text-xs font-semibold text-school-muted cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={dontShowAgain}
                  onChange={(e) => setDontShowAgain(e.target.checked)}
                  className="w-4 h-4 accent-school-navy rounded"
                />
                <span>Jangan tampilkan otomatis lagi</span>
              </label>

              <PrimaryPill type="button" icon={ArrowRight} onClick={handleEnter}>
                Mulai Rekap Sekarang
              </PrimaryPill>
            </div>

            <p className="text-center text-[11px] font-medium text-school-muted">
              &ldquo;Pilih Sekolah Berkualitas, Bukan Janji Tapi{" "}
              <span className="px-1 font-extrabold rounded bg-school-yellow text-school-navy">
                Bukti
              </span>
              &rdquo;
            </p>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
