import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Info,
  PackageSearch,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  WifiOff,
  X,
} from "lucide-react";
import PrimaryPill from "./PrimaryPill";
import { installUpdate } from "../lib/api";

/**
 * In-app Auto-Updater & App Info modal following unlock/DisconnectDialog aesthetic.
 */
export default function UpdateModal({
  open,
  systemInfo,
  updateInfo,
  isLanClient = false,
  checking,
  onClose,
  onCheckNow,
  onNotify,
}) {
  const [installing, setInstalling] = useState(false);

  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => {
      if (e.key === "Escape" && !installing) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [open, installing, onClose]);

  if (!open) return null;

  const currentVersion = updateInfo?.current_version || systemInfo?.app_version || "0.1.0";
  const isAvailable = Boolean(updateInfo?.update_available);
  const isOffline = Boolean(updateInfo?.offline);
  const isConfigured = updateInfo?.configured !== false;
  const isMacDmg = updateInfo?.install_mode === "macos_dmg";
  const status =
    updateInfo?.status ||
    (isAvailable
      ? "update_available"
      : isOffline
        ? "offline"
        : isConfigured
          ? "up_to_date"
          : "unconfigured");

  const isNoRelease = status === "no_release";
  const isPlatformUnavailable = status === "platform_unavailable";
  const isErrorStatus = status === "http_error" || status === "invalid_manifest";

  const handleInstall = async () => {
    if (!updateInfo?.download_url || !updateInfo?.sha256 || !updateInfo?.installer_name) {
      onNotify({
        tone: "error",
        title: "Metadata rilis tidak lengkap",
        message: "URL unduhan atau checksum SHA-256 tidak ditemukan pada manifest rilis.",
      });
      return;
    }
    setInstalling(true);
    try {
      const res = await installUpdate({
        download_url: updateInfo.download_url,
        sha256: updateInfo.sha256,
        installer_name: updateInfo.installer_name,
        install_mode: updateInfo.install_mode,
      });
      onNotify({
        tone: "success",
        title: res.launched
          ? isMacDmg
            ? "DMG Pembaruan Terbuka"
            : "Memasang Pembaruan..."
          : "Installer Terverifikasi",
        message: res.message,
      });
      if (!res.launched || isMacDmg) {
        setInstalling(false);
      }
    } catch (err) {
      setInstalling(false);
      onNotify({
        tone: "error",
        title: "Gagal mengunduh / memverifikasi update",
        message: err.message,
      });
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 sm:p-6 overflow-y-auto">
      <button
        type="button"
        aria-label="Tutup"
        tabIndex={-1}
        onClick={() => !installing && onClose()}
        className="fixed inset-0 cursor-default bg-school-navy/70 backdrop-blur-[3px] animate-backdrop-in"
      />

      <div className="relative w-full max-w-lg my-auto animate-dialog-in">
        <div
          aria-hidden
          className="pointer-events-none absolute -top-2.5 -right-2.5 w-36 h-24 rounded-[26px] bg-school-yellow"
        />

        <div
          role="dialog"
          aria-modal="true"
          className="relative overflow-hidden bg-white rounded-[24px] shadow-[0_28px_60px_-20px_rgba(11,27,51,0.58)] border border-school-line/40"
        >
          {/* Navy Header */}
          <div className="relative px-6 pt-6 pb-6 text-white sm:px-7 bg-school-navy">
            <button
              type="button"
              onClick={onClose}
              disabled={installing}
              aria-label="Tutup"
              className="absolute grid w-9 h-9 transition-colors rounded-full top-4 right-4 place-items-center text-white/70 hover:text-white hover:bg-white/10 disabled:opacity-40"
            >
              <X className="w-[18px] h-[18px]" strokeWidth={2.5} />
            </button>
            <span
              className={`grid w-11 h-11 rounded-full place-items-center ${
                isAvailable
                  ? "bg-school-yellow text-school-navy"
                  : "bg-white/15 text-school-yellow"
              }`}
            >
              {isAvailable ? (
                <Sparkles className="w-5 h-5" strokeWidth={2.5} />
              ) : (
                <ShieldCheck className="w-5 h-5" strokeWidth={2.5} />
              )}
            </span>
            <h3 className="mt-4 text-xl font-extrabold leading-tight tracking-[-0.02em]">
              {isAvailable
                ? `Pembaruan v${updateInfo.latest_version} Tersedia`
                : "Informasi Aplikasi & Pembaruan"}
            </h3>
            <p className="mt-1 text-sm text-white/75">
              {systemInfo?.app_name || "CBT Rekap Nilai"} · SMK Antartika 1 Sidoarjo
            </p>
          </div>

          {/* White Body */}
          <div className="px-6 pt-5 pb-6 sm:px-7 space-y-4">
            <dl className="grid grid-cols-2 gap-3">
              <div className="p-3 rounded-xl bg-school-paper border border-school-line">
                <dt className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted">
                  Versi Terpasang
                </dt>
                <dd className="mt-1 font-mono text-base font-extrabold text-school-navy tabular-nums">
                  v{currentVersion}
                </dd>
              </div>
              <div className="p-3 rounded-xl bg-school-paper border border-school-line">
                <dt className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted">
                  Versi Terbaru
                </dt>
                <dd className="mt-1 font-mono text-base font-extrabold text-school-navy tabular-nums">
                  {updateInfo?.latest_version ? `v${updateInfo.latest_version}` : "—"}
                </dd>
              </div>
            </dl>

            {/* Status Callout */}
            <div
              className={`flex items-start gap-2.5 p-3.5 rounded-2xl border text-xs sm:text-sm font-semibold ${
                isAvailable || isNoRelease || isPlatformUnavailable
                  ? "bg-school-yellow-tint border-school-yellow text-school-navy"
                  : isErrorStatus
                    ? "bg-rose-50 border-rose-200 text-rose-950"
                    : status === "offline"
                      ? "bg-school-paper border-school-line text-school-muted"
                      : "bg-emerald-50 border-emerald-200 text-emerald-950"
              }`}
            >
              {status === "offline" ? (
                <WifiOff className="w-4 h-4 mt-0.5 shrink-0" strokeWidth={2.5} />
              ) : isNoRelease ? (
                <PackageSearch className="w-4 h-4 mt-0.5 shrink-0 text-school-navy" strokeWidth={2.5} />
              ) : isPlatformUnavailable ? (
                <Info className="w-4 h-4 mt-0.5 shrink-0 text-school-navy" strokeWidth={2.5} />
              ) : isErrorStatus ? (
                <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0 text-rose-700" strokeWidth={2.5} />
              ) : isAvailable ? (
                <Sparkles className="w-4 h-4 mt-0.5 shrink-0" strokeWidth={2.5} />
              ) : (
                <CheckCircle2 className="w-4 h-4 mt-0.5 shrink-0 text-emerald-700" strokeWidth={2.5} />
              )}
              <div className="space-y-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-extrabold">
                    {updateInfo?.message ||
                      (isConfigured
                        ? "Aplikasi sudah menggunakan versi terbaru."
                        : "Mode offline penuh (sumber pembaruan belum dikonfigurasi).")}
                  </p>
                  {isErrorStatus && updateInfo?.http_status && (
                    <span className="px-2 py-0.5 rounded-full bg-rose-100 border border-rose-300 font-mono text-[10px] font-extrabold text-rose-800">
                      HTTP {updateInfo.http_status}
                    </span>
                  )}
                </div>
                {isNoRelease && (
                  <p className="text-xs font-medium text-school-navy/85">
                    Perangkat Anda terhubung ke internet, namun belum ada rilis publik yang diterbitkan di GitHub Releases. Fitur auto-update akan aktif otomatis begitu rilis pertama tersedia.
                  </p>
                )}
                <p className="text-xs font-medium opacity-85">
                  {isAvailable && isMacDmg ? (
                    <>
                      Setelah DMG terbuka, seret <strong>CBT Rekap Nilai</strong> ke folder{" "}
                      <strong>Applications</strong>; database nilai Anda di{" "}
                      <code className="font-mono break-all">
                        {systemInfo?.data_dir || "~/Library/Application Support/cbt-rekap-nilai"}
                      </code>{" "}
                      tetap aman.
                    </>
                  ) : (
                    <>
                      Database SQLite lokal di{" "}
                      <code className="font-mono break-all">
                        {systemInfo?.data_dir || "%LOCALAPPDATA%\\cbt-rekap-nilai"}
                      </code>{" "}
                      tetap aman dan tidak tersentuh saat update.
                    </>
                  )}
                </p>
              </div>
            </div>

            {isAvailable && updateInfo?.release_notes && (
              <div className="p-3.5 rounded-xl bg-school-paper border border-school-line">
                <p className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                  Catatan Rilis
                </p>
                <p className="text-xs sm:text-sm text-school-navy whitespace-pre-wrap leading-relaxed max-h-36 overflow-y-auto">
                  {updateInfo.release_notes}
                </p>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2.5 pt-2">
              <button
                type="button"
                disabled={checking || installing}
                onClick={onCheckNow}
                className="inline-flex items-center gap-2 px-4 py-2.5 text-xs sm:text-sm font-extrabold rounded-full border-2 border-school-line bg-white text-school-navy hover:border-school-navy/40 disabled:opacity-50 transition-colors"
              >
                <RefreshCw
                  className={`w-4 h-4 ${checking ? "animate-spin" : ""}`}
                  strokeWidth={2.5}
                />
                <span>{checking ? "Memeriksa..." : "Cek Pembaruan Sekarang"}</span>
              </button>

              {isAvailable && !isLanClient ? (
                <PrimaryPill
                  type="button"
                  icon={Download}
                  loading={installing}
                  disabled={installing}
                  onClick={handleInstall}
                >
                  {installing
                    ? "Mengunduh & Verifikasi..."
                    : isMacDmg
                      ? "Unduh & Buka DMG Update"
                      : "Unduh & Pasang Update"}
                </PrimaryPill>
              ) : (
                <button
                  type="button"
                  onClick={onClose}
                  className="px-5 py-2.5 text-xs sm:text-sm font-extrabold rounded-full bg-school-navy text-white hover:bg-school-navy-2 transition-colors"
                >
                  Tutup
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
