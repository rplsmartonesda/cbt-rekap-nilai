import { useEffect, useRef, useState } from "react";
import { AlertTriangle, LockKeyhole, ShieldCheck, Wifi } from "lucide-react";
import PrimaryPill from "./PrimaryPill";
import { verifyLanPin } from "../lib/api";

/**
 * Full-screen PIN Gate displayed to LAN browser/tablet clients before accessing
 * protected CBT Rekap Nilai APIs. Follows the Navy + Yellow Backing visual system.
 */
export default function LanPinGate({ onAuthenticated, notice = "" }) {
  const [pin, setPin] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState(notice || "");
  const inputRef = useRef(null);

  useEffect(() => {
    setErrorMsg(notice || "");
  }, [notice]);

  useEffect(() => {
    const t = setTimeout(() => inputRef.current?.focus(), 60);
    return () => clearTimeout(t);
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const cleaned = pin.replace(/\D/g, "");
    if (!cleaned || submitting) return;
    setSubmitting(true);
    setErrorMsg("");
    try {
      await verifyLanPin(cleaned);
      setPin("");
      await onAuthenticated();
    } catch (err) {
      setErrorMsg(err.message || "PIN akses LAN tidak valid.");
      inputRef.current?.select();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-[100dvh] w-full bg-school-paper text-school-navy flex flex-col items-center justify-center p-4 sm:p-6 font-sans selection:bg-school-yellow selection:text-school-navy">
      <div className="relative w-full max-w-[27rem] animate-dialog-in">
        {/* Signature Yellow Backing */}
        <div
          aria-hidden
          className="pointer-events-none absolute -top-3 -right-3 w-36 h-28 rounded-[28px] bg-school-yellow"
        />

        <div className="relative overflow-hidden bg-white rounded-[26px] shadow-[0_28px_64px_-22px_rgba(11,27,51,0.45)] border border-school-line/60">
          {/* Navy Header */}
          <div className="px-6 pt-6 pb-6 sm:px-7 bg-school-navy text-white">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <img
                  src="/LOGO-ANTARTIKA.png"
                  alt="Logo SMK Antartika 1 Sidoarjo"
                  className="w-10 h-10 object-contain rounded-xl bg-white p-1 shrink-0"
                />
                <div className="leading-tight">
                  <p className="text-xs font-extrabold uppercase tracking-[0.06em] text-school-yellow">
                    CBT Rekap Nilai
                  </p>
                  <p className="text-[11px] font-bold text-white/75 uppercase tracking-[0.08em]">
                    SMK Antartika 1 Sidoarjo
                  </p>
                </div>
              </div>
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-white/10 border border-white/15 text-[11px] font-extrabold text-school-yellow">
                <Wifi className="w-3.5 h-3.5" strokeWidth={2.5} />
                <span>LAN</span>
              </span>
            </div>

            <div className="mt-5 flex items-start gap-3">
              <span className="grid w-10 h-10 rounded-full place-items-center bg-school-yellow text-school-navy shrink-0 mt-0.5">
                <LockKeyhole className="w-5 h-5" strokeWidth={2.5} />
              </span>
              <div>
                <h1 className="text-xl font-extrabold leading-tight tracking-[-0.02em]">
                  Masukkan PIN Akses LAN
                </h1>
                <p className="mt-1 text-xs sm:text-sm text-white/75 leading-relaxed">
                  Masukkan PIN 6 digit yang tertera pada menu <strong>Akses LAN</strong> di komputer server Windows.
                </p>
              </div>
            </div>
          </div>

          {/* White Form Body */}
          <form onSubmit={handleSubmit} className="px-6 py-6 sm:px-7 space-y-4">
            <div>
              <label
                htmlFor="lan-pin-input"
                className="block text-[11px] font-extrabold uppercase tracking-[0.08em] text-school-muted mb-1.5"
              >
                PIN Akses (4–8 Digit Angka)
              </label>
              <input
                ref={inputRef}
                id="lan-pin-input"
                type="password"
                inputMode="numeric"
                pattern="[0-9]*"
                autoComplete="one-time-code"
                maxLength={8}
                disabled={submitting}
                value={pin}
                onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
                placeholder="••••••"
                className="w-full px-4 py-3.5 text-center font-mono text-2xl font-extrabold tracking-[0.35em] bg-school-paper border-2 rounded-2xl border-school-line text-school-navy placeholder:text-school-muted/40 focus:outline-none focus:bg-white focus:border-school-yellow disabled:opacity-60"
              />
            </div>

            {errorMsg && (
              <div className="flex items-start gap-2 px-3.5 py-2.5 rounded-xl bg-rose-50 border border-rose-200 text-xs font-bold text-rose-800">
                <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" strokeWidth={2.5} />
                <span>{errorMsg}</span>
              </div>
            )}

            <PrimaryPill
              type="submit"
              loading={submitting}
              disabled={pin.length < 4 || submitting}
              className="w-full"
            >
              {submitting ? "Memverifikasi..." : "Buka Akses LAN"}
            </PrimaryPill>

            <div className="pt-2 flex items-center justify-center gap-2 text-[11px] font-semibold text-school-muted">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-700 shrink-0" strokeWidth={2.5} />
              <span>Koneksi lokal 100% offline melalui Wi-Fi / Intranet sekolah</span>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
