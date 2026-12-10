import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import QRCode from "qrcode";
import {
  AlertTriangle,
  Check,
  Copy,
  Dices,
  QrCode,
  ShieldCheck,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import PrimaryPill from "./PrimaryPill";
import { getLanConfig, updateLanConfig } from "../lib/api";

async function copyTextSafe(text) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below for non-HTTPS origins / WebView2
    }
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    return ok;
  } catch {
    return false;
  }
}

/**
 * Host-only LAN Access management modal with 100% offline QR Code generation (`qrcode`),
 * port/PIN controls, multi-adapter IP selector, and Windows Firewall guidance.
 */
export default function LanAccessModal({
  open,
  onClose,
  onStatusChange,
  onNotify,
}) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [config, setConfig] = useState(null);

  // Editable draft form
  const [enabled, setEnabled] = useState(false);
  const [port, setPort] = useState("8088");
  const [pin, setPin] = useState("");
  const [pinRequired, setPinRequired] = useState(true);

  const [selectedUrlIdx, setSelectedUrlIdx] = useState(0);
  const [qrDataUrl, setQrDataUrl] = useState("");
  const [copiedUrl, setCopiedUrl] = useState("");
  const [copiedPin, setCopiedPin] = useState(false);

  const syncFromConfig = useCallback(
    (data) => {
      setConfig(data);
      setEnabled(Boolean(data.enabled));
      setPort(String(data.port || 8088));
      setPin(String(data.pin || ""));
      setPinRequired(Boolean(data.pin_required));
      setSelectedUrlIdx(0);
      onStatusChange?.(data);
    },
    [onStatusChange],
  );

  const loadConfig = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getLanConfig();
      syncFromConfig(data);
    } catch (err) {
      onNotify?.({
        tone: "error",
        title: "Gagal memuat konfigurasi Akses LAN",
        message: err.message,
      });
    } finally {
      setLoading(false);
    }
  }, [syncFromConfig, onNotify]);

  useEffect(() => {
    if (!open) return;
    loadConfig();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => {
      if (e.key === "Escape" && !saving) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [open, saving, loadConfig, onClose]);

  const urls = config?.urls || [];
  const primaryUrl = urls[selectedUrlIdx] || urls[0] || "";

  // Generate 100% offline QR Code DataURL whenever active URL changes
  useEffect(() => {
    if (!open || !config?.running || !primaryUrl) {
      setQrDataUrl("");
      return;
    }
    let cancelled = false;
    QRCode.toDataURL(primaryUrl, {
      width: 220,
      margin: 2,
      errorCorrectionLevel: "M",
      color: { dark: "#0B1B33", light: "#FFFFFF" },
    })
      .then((url) => {
        if (!cancelled) setQrDataUrl(url);
      })
      .catch(() => {
        if (!cancelled) setQrDataUrl("");
      });
    return () => {
      cancelled = true;
    };
  }, [open, config?.running, primaryUrl]);

  if (!open) return null;

  const handleSave = async (e) => {
    e?.preventDefault();
    const portNum = Number(port);
    if (!Number.isInteger(portNum) || portNum < 1024 || portNum > 65535) {
      onNotify?.({
        tone: "warning",
        title: "Port tidak valid",
        message: "Masukkan nomor port antara 1024 hingga 65535 (contoh: 8088).",
      });
      return;
    }
    const cleanPin = pin.replace(/\D/g, "");
    if (!/^\d{4,8}$/.test(cleanPin)) {
      onNotify?.({
        tone: "warning",
        title: "PIN tidak valid",
        message: "PIN harus terdiri dari 4 hingga 8 digit angka.",
      });
      return;
    }

    setSaving(true);
    try {
      const updated = await updateLanConfig({
        enabled,
        port: portNum,
        pin: cleanPin,
        pin_required: pinRequired,
      });
      syncFromConfig(updated);
      if (updated.last_error) {
        onNotify?.({
          tone: "warning",
          title: "Pengaturan tersimpan, namun server LAN gagal menyala",
          message: updated.last_error,
        });
      } else {
        onNotify?.({
          tone: "success",
          title: updated.running
            ? `Akses LAN aktif di port ${updated.active_port}`
            : "Akses LAN dinonaktifkan",
          message: updated.running
            ? "Scan QR Code atau buka URL dari tablet/laptop dalam Wi-Fi yang sama."
            : "Koneksi dari perangkat lain di jaringan LAN telah ditutup.",
        });
      }
    } catch (err) {
      onNotify?.({
        tone: "error",
        title: "Gagal menyimpan pengaturan LAN",
        message: err.message,
      });
    } finally {
      setSaving(false);
    }
  };

  const handleRegeneratePin = async () => {
    if (saving) return;
    setSaving(true);
    try {
      const updated = await updateLanConfig({ regenerate_pin: true });
      syncFromConfig(updated);
      onNotify?.({
        tone: "info",
        title: "PIN baru dibuat",
        message: `PIN baru: ${updated.pin}. Seluruh sesi browser/tablet lama otomatis logout.`,
      });
    } catch (err) {
      onNotify?.({
        tone: "error",
        title: "Gagal mengacak PIN",
        message: err.message,
      });
    } finally {
      setSaving(false);
    }
  };

  const handleCopyUrl = async (urlToCopy) => {
    const ok = await copyTextSafe(urlToCopy);
    if (ok) {
      setCopiedUrl(urlToCopy);
      setTimeout(() => setCopiedUrl(""), 2000);
      onNotify?.({ tone: "success", title: "URL disalin ke clipboard", message: urlToCopy });
    }
  };

  const handleCopyPin = async () => {
    if (!pin) return;
    const ok = await copyTextSafe(pin);
    if (ok) {
      setCopiedPin(true);
      setTimeout(() => setCopiedPin(false), 1800);
    }
  };

  const isRunning = Boolean(config?.running);

  return createPortal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 sm:p-6 overflow-y-auto">
      <button
        type="button"
        aria-label="Tutup"
        tabIndex={-1}
        onClick={() => !saving && onClose()}
        className="fixed inset-0 cursor-default bg-school-navy/70 backdrop-blur-[3px] animate-backdrop-in"
      />

      <div className="relative w-full max-w-2xl my-auto animate-dialog-in">
        {/* Signature Yellow Backing */}
        <div
          aria-hidden
          className="pointer-events-none absolute -top-2.5 -right-2.5 w-36 h-24 rounded-[26px] bg-school-yellow"
        />

        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="lan-access-modal-title"
          className="relative overflow-hidden bg-white rounded-[24px] shadow-[0_28px_60px_-20px_rgba(11,27,51,0.58)] border border-school-line/40"
        >
          {/* Navy Header */}
          <div className="relative px-6 pt-5 pb-5 sm:px-7 bg-school-navy text-white">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              aria-label="Tutup"
              className="absolute grid w-9 h-9 transition-colors rounded-full top-4 right-4 place-items-center text-white/70 hover:text-white hover:bg-white/10 disabled:opacity-40"
            >
              <X className="w-[18px] h-[18px]" strokeWidth={2.5} />
            </button>

            <div className="flex items-start gap-3.5 pr-10">
              <span
                className={`grid w-11 h-11 rounded-full place-items-center shrink-0 ${
                  isRunning
                    ? "bg-emerald-400 text-school-navy"
                    : "bg-school-yellow text-school-navy"
                }`}
              >
                {isRunning ? (
                  <Wifi className="w-5 h-5" strokeWidth={2.5} />
                ) : (
                  <WifiOff className="w-5 h-5" strokeWidth={2.5} />
                )}
              </span>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h3
                    id="lan-access-modal-title"
                    className="text-lg sm:text-xl font-extrabold leading-tight tracking-[-0.02em]"
                  >
                    Mode Akses LAN (Wi-Fi Sekolah)
                  </h3>
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-extrabold ${
                      isRunning
                        ? "bg-emerald-400/20 text-emerald-200 border border-emerald-400/40"
                        : "bg-white/10 text-white/75 border border-white/15"
                    }`}
                  >
                    <span
                      className={`w-2 h-2 rounded-full ${
                        isRunning ? "bg-emerald-400 animate-pulse" : "bg-white/40"
                      }`}
                    />
                    <span>{isRunning ? `Aktif · Port ${config.active_port}` : "Nonaktif"}</span>
                  </span>
                </div>
                <p className="mt-1 text-xs sm:text-sm text-white/75 leading-relaxed">
                  Akses CBT Rekap Nilai dari browser Tablet (MatePad / iPad), MacBook, atau laptop lain dalam Wi-Fi / LAN yang sama — 100% offline.
                </p>
              </div>
            </div>
          </div>

          {/* Body */}
          <div className="px-6 py-5 sm:px-7 max-h-[75vh] overflow-y-auto space-y-5">
            {loading && !config ? (
              <div className="py-10 text-center text-sm font-bold text-school-muted">
                Memuat pengaturan Akses LAN...
              </div>
            ) : (
              <>
                {config?.last_error && (
                  <div className="flex items-start gap-2.5 p-3.5 rounded-2xl bg-rose-50 border border-rose-200 text-xs sm:text-sm font-semibold text-rose-900">
                    <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0 text-rose-700" strokeWidth={2.5} />
                    <span>{config.last_error}</span>
                  </div>
                )}

                {config && config.can_manage_server === false && (
                  <div className="flex items-start gap-2.5 p-3.5 rounded-2xl bg-school-yellow-tint border border-school-yellow text-xs font-semibold text-school-navy">
                    <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" strokeWidth={2.5} />
                    <span>
                      Listener LAN otomatis berjalan saat aplikasi dibuka lewat mode desktop (<code>CBTRekapNilai.exe</code> / <code>run_desktop.py</code>). Perubahan tetap tersimpan ke <code>lan_config.json</code>.
                    </span>
                  </div>
                )}

                <form onSubmit={handleSave} className="space-y-4">
                  {/* Master Toggle */}
                  <div className="flex items-center justify-between gap-4 p-4 rounded-2xl bg-school-paper border border-school-line">
                    <div>
                      <p className="text-sm font-extrabold text-school-navy">
                        Aktifkan Akses LAN (Wi-Fi Sekolah)
                      </p>
                      <p className="text-xs text-school-muted mt-0.5">
                        Membuka server lokal pada <code>0.0.0.0:{port || 8088}</code> sementara aplikasi desktop tetap berjalan di komputer ini.
                      </p>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={enabled}
                      disabled={saving}
                      onClick={() => setEnabled((v) => !v)}
                      className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40 ${
                        enabled ? "bg-emerald-600" : "bg-school-line"
                      }`}
                    >
                      <span
                        className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                          enabled ? "translate-x-6" : "translate-x-1"
                        }`}
                      />
                    </button>
                  </div>

                  {/* Port + PIN inputs */}
                  <div className="grid gap-3.5 sm:grid-cols-12">
                    <div className="sm:col-span-4">
                      <label
                        htmlFor="lan-port-input"
                        className="block text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1"
                      >
                        Port Tetap
                      </label>
                      <input
                        id="lan-port-input"
                        type="number"
                        min={1024}
                        max={65535}
                        disabled={saving}
                        value={port}
                        onChange={(e) => setPort(e.target.value)}
                        className="w-full px-3.5 py-2.5 font-mono text-sm font-extrabold bg-white border-2 rounded-xl border-school-line text-school-navy focus:outline-none focus:border-school-yellow"
                      />
                    </div>

                    <div className="sm:col-span-8">
                      <label
                        htmlFor="lan-pin-config-input"
                        className="block text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1"
                      >
                        PIN Akses (4–8 Digit)
                      </label>
                      <div className="flex items-center gap-2">
                        <div className="relative flex-1">
                          <input
                            id="lan-pin-config-input"
                            type="text"
                            inputMode="numeric"
                            maxLength={8}
                            disabled={saving}
                            value={pin}
                            onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
                            className="w-full pl-3.5 pr-9 py-2.5 font-mono text-base font-extrabold tracking-[0.2em] bg-white border-2 rounded-xl border-school-line text-school-navy focus:outline-none focus:border-school-yellow"
                          />
                          <button
                            type="button"
                            onClick={handleCopyPin}
                            title="Salin PIN"
                            className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-lg text-school-muted hover:text-school-navy hover:bg-school-paper"
                          >
                            {copiedPin ? (
                              <Check className="w-4 h-4 text-emerald-700" strokeWidth={2.5} />
                            ) : (
                              <Copy className="w-4 h-4" strokeWidth={2.25} />
                            )}
                          </button>
                        </div>
                        <button
                          type="button"
                          disabled={saving}
                          onClick={handleRegeneratePin}
                          title="Acak PIN 6 digit baru & logout semua perangkat lama"
                          className="inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-extrabold rounded-xl bg-school-paper border-2 border-school-line text-school-navy hover:border-school-navy/40 disabled:opacity-50 shrink-0 transition-colors"
                        >
                          <Dices className="w-4 h-4" strokeWidth={2.5} />
                          <span>Acak PIN Baru</span>
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Require PIN checkbox */}
                  <label className="flex items-start gap-2.5 px-3.5 py-2.5 rounded-xl bg-school-paper/70 border border-school-line cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={pinRequired}
                      disabled={saving}
                      onChange={(e) => setPinRequired(e.target.checked)}
                      className="mt-0.5 w-4 h-4 rounded accent-school-navy"
                    />
                    <span className="text-xs leading-snug text-school-navy">
                      <strong>Wajibkan PIN</strong> untuk perangkat lain yang membuka lewat LAN. Mengubah atau mengacak PIN otomatis mengeluarkan sesi browser/tablet lama.
                    </span>
                  </label>

                  <div className="flex items-center justify-end gap-2.5">
                    <button
                      type="button"
                      onClick={onClose}
                      disabled={saving}
                      className="px-4 py-2 text-xs sm:text-sm font-extrabold rounded-full border-2 border-school-line text-school-navy hover:border-school-navy/40 disabled:opacity-50"
                    >
                      Tutup
                    </button>
                    <PrimaryPill type="submit" loading={saving} disabled={saving}>
                      {saving ? "Menerapkan..." : "Simpan Pengaturan LAN"}
                    </PrimaryPill>
                  </div>
                </form>

                {/* Active QR Code + URL Section */}
                {isRunning && (
                  <div className="pt-4 border-t border-school-line space-y-4">
                    {urls.length === 0 ? (
                      <div className="p-4 rounded-2xl bg-school-yellow-tint border border-school-yellow text-xs sm:text-sm font-semibold text-school-navy">
                        Server LAN menyala di port <strong className="font-mono">{config.active_port}</strong>, tetapi tidak ada alamat IP jaringan (Wi-Fi/LAN) yang terdeteksi. Hubungkan komputer ini ke Wi-Fi/LAN sekolah lalu buka ulang jendela ini.
                      </div>
                    ) : (
                      <div className="grid gap-4 sm:grid-cols-12 items-center p-4 rounded-2xl bg-school-paper border border-school-line">
                        {/* Offline QR Box */}
                        <div className="sm:col-span-5 flex flex-col items-center justify-center p-3 bg-white rounded-2xl border border-school-line shadow-sm">
                          {qrDataUrl ? (
                            <img
                              src={qrDataUrl}
                              alt={`QR Code untuk ${primaryUrl}`}
                              className="w-44 h-44 object-contain"
                            />
                          ) : (
                            <div className="w-44 h-44 grid place-items-center text-school-muted">
                              <QrCode className="w-10 h-10 opacity-40" />
                            </div>
                          )}
                          <span className="mt-1.5 text-[10px] font-extrabold uppercase tracking-[0.08em] text-school-muted">
                            Scan dari Tablet / HP (Offline)
                          </span>
                        </div>

                        {/* URL & Secondary IPs */}
                        <div className="sm:col-span-7 space-y-3 min-w-0">
                          <div>
                            <p className="text-[11px] font-extrabold uppercase tracking-[0.07em] text-school-muted">
                              Alamat Utama (Ketik di Browser Tablet)
                            </p>
                            <div className="mt-1.5 flex items-center gap-2">
                              <code className="flex-1 px-3 py-2.5 rounded-xl bg-white border-2 border-school-navy text-school-navy font-mono text-xs sm:text-sm font-extrabold truncate">
                                {primaryUrl}
                              </code>
                              <button
                                type="button"
                                onClick={() => handleCopyUrl(primaryUrl)}
                                className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl bg-school-yellow text-school-navy text-xs font-extrabold hover:bg-school-yellow-hover shrink-0 transition-colors"
                              >
                                {copiedUrl === primaryUrl ? (
                                  <>
                                    <Check className="w-3.5 h-3.5" strokeWidth={3} />
                                    <span>Tersalin</span>
                                  </>
                                ) : (
                                  <>
                                    <Copy className="w-3.5 h-3.5" strokeWidth={2.5} />
                                    <span>Salin URL</span>
                                  </>
                                )}
                              </button>
                            </div>
                          </div>

                          {urls.length > 1 && (
                            <div>
                              <p className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                                Alamat IP Cadangan ({urls.length} adapter terdeteksi)
                              </p>
                              <div className="flex flex-wrap gap-1.5">
                                {urls.map((u, idx) => (
                                  <button
                                    key={u}
                                    type="button"
                                    onClick={() => setSelectedUrlIdx(idx)}
                                    className={`px-2.5 py-1 rounded-full font-mono text-[11px] font-bold border transition-colors ${
                                      idx === selectedUrlIdx
                                        ? "bg-school-navy text-school-yellow border-school-navy"
                                        : "bg-white text-school-navy border-school-line hover:border-school-navy/40"
                                    }`}
                                  >
                                    {u}
                                  </button>
                                ))}
                              </div>
                            </div>
                          )}

                          <div className="flex items-start gap-2 p-2.5 rounded-xl bg-white border border-school-line text-[11px] text-school-muted leading-relaxed">
                            <ShieldCheck className="w-4 h-4 text-school-navy shrink-0 mt-0.5" strokeWidth={2.5} />
                            <span>
                              Pastikan port TCP <strong className="font-mono text-school-navy">{config.active_port}</strong> diizinkan di <strong>Windows Firewall</strong> (profil jaringan <em>Private</em>) agar tablet atau laptop lain dapat terhubung.
                            </span>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
