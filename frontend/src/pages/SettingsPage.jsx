import { useCallback, useEffect, useState } from "react";
import QRCode from "qrcode";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Database,
  Dices,
  Download,
  FolderKanban,
  Globe,
  Info,
  LogOut,
  PackageSearch,
  Palette,
  QrCode,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Wifi,
  WifiOff,
} from "lucide-react";
import PrimaryPill from "../components/PrimaryPill";
import SessionsPage from "./SessionsPage";
import ConversionPage from "./ConversionPage";
import {
  getLanConfig,
  installUpdate,
  updateDisplayPreferences,
  updateLanConfig,
} from "../lib/api";
import {
  DEFAULT_DISPLAY_PREFS,
  EMPTY_CELL_COLOR_PRESETS,
  isDarkHexColor,
  normalizeHexColor,
} from "../lib/colors";

async function copyTextSafe(text) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below for non-HTTPS LAN / WebView2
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
 * Inline Akses LAN & PIN panel rendered inside SettingsPage (no stacked modals).
 */
function LanSettingsPanel({
  isActive,
  lanClient,
  onLanStatusChange,
  onLanLogout,
  onNotify,
}) {
  const isLanClient = Boolean(lanClient?.is_lan_client);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [config, setConfig] = useState(null);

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
      onLanStatusChange?.(data);
    },
    [onLanStatusChange],
  );

  const loadConfig = useCallback(async () => {
    if (isLanClient) return;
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
  }, [isLanClient, syncFromConfig, onNotify]);

  useEffect(() => {
    if (!isActive || isLanClient) return;
    loadConfig();
  }, [isActive, isLanClient, loadConfig]);

  const urls = config?.urls || [];
  const primaryUrl = urls[selectedUrlIdx] || urls[0] || "";

  useEffect(() => {
    if (!isActive || isLanClient || !config?.running || !primaryUrl) {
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
  }, [isActive, isLanClient, config?.running, primaryUrl]);

  // Browser LAN (Phone / Tablet) view
  if (isLanClient) {
    return (
      <div className="space-y-6">
        <div>
          <h2 className="text-xl sm:text-2xl font-extrabold leading-tight tracking-[-0.02em] text-school-navy">
            Akses LAN &amp; PIN
          </h2>
          <p className="mt-1.5 text-xs sm:text-sm text-school-muted">
            Status koneksi perangkat ini ke komputer server CBT Rekap Nilai.
          </p>
        </div>

        <div className="relative">
          <div
            aria-hidden
            className="pointer-events-none absolute -top-2.5 -right-2.5 w-32 h-24 rounded-[26px] bg-school-yellow"
          />
          <section className="relative rounded-[24px] bg-school-navy text-white p-5 sm:p-7 shadow-[0_24px_48px_-24px_rgba(11,27,51,0.58)] space-y-5">
            <div className="flex items-start gap-3.5">
              <span className="grid w-11 h-11 rounded-2xl place-items-center bg-emerald-400 text-school-navy shrink-0">
                <Globe className="w-5 h-5" strokeWidth={2.5} />
              </span>
              <div className="min-w-0">
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-400/20 border border-emerald-400/40 text-emerald-200 text-[11px] font-extrabold">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                  <span>Terhubung via Mode Browser LAN</span>
                </span>
                <h3 className="mt-2 text-lg sm:text-xl font-extrabold leading-tight">
                  Sesi Intranet Sekolah Aktif
                </h3>
                <p className="mt-1 text-xs sm:text-sm text-white/75 leading-relaxed">
                  Seluruh data sesi, rekap nilai, dan export Excel sinkron langsung dengan database SQLite di komputer server Windows. Pengaturan port &amp; PIN hanya dapat diubah langsung dari komputer server.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-white/15">
              <div className="flex items-center gap-2 text-xs font-semibold text-white/80">
                <ShieldCheck className="w-4 h-4 text-school-yellow shrink-0" strokeWidth={2.5} />
                <span>
                  {lanClient?.pin_required
                    ? "Terlindungi cookie sesi PIN HttpOnly."
                    : "Akses LAN tanpa PIN (diatur dari komputer server)."}
                </span>
              </div>

              {lanClient?.pin_required && onLanLogout && (
                <button
                  type="button"
                  onClick={onLanLogout}
                  className="inline-flex items-center justify-center gap-2 min-h-[44px] px-5 py-2.5 rounded-full bg-rose-600 hover:bg-rose-700 text-white text-xs sm:text-sm font-extrabold transition-colors"
                >
                  <LogOut className="w-4 h-4" strokeWidth={2.5} />
                  <span>Kunci / Keluar (Logout PIN)</span>
                </button>
              )}
            </div>
          </section>
        </div>
      </div>
    );
  }

  // Desktop Host view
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
            ? "Scan QR Code atau buka URL dari HP/Tablet/Laptop dalam Wi-Fi yang sama."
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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl sm:text-2xl font-extrabold leading-tight tracking-[-0.02em] text-school-navy">
            Akses LAN &amp; PIN (Wi-Fi Sekolah)
          </h2>
          <p className="mt-1.5 text-xs sm:text-sm text-school-muted">
            Buka CBT Rekap Nilai dari browser HP, Tablet (MatePad / iPad), MacBook, atau laptop lain dalam jaringan Wi-Fi / LAN yang sama — 100% offline.
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-extrabold border shrink-0 ${
            isRunning
              ? "bg-emerald-50 border-emerald-300 text-emerald-900"
              : "bg-school-paper border-school-line text-school-muted"
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              isRunning ? "bg-emerald-500 animate-pulse" : "bg-school-muted/40"
            }`}
          />
          <span>{isRunning ? `Aktif · Port ${config.active_port}` : "Nonaktif"}</span>
        </span>
      </div>

      <section className="p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-5">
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
                <div className="min-w-0">
                  <p className="text-sm font-extrabold text-school-navy">
                    Aktifkan Akses LAN (Wi-Fi Sekolah)
                  </p>
                  <p className="text-xs text-school-muted mt-0.5">
                    Membuka server lokal pada <code className="font-mono">0.0.0.0:{port || 8088}</code> sementara aplikasi desktop tetap berjalan di komputer ini.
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
                    htmlFor="settings-lan-port"
                    className="block text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1"
                  >
                    Port Tetap
                  </label>
                  <input
                    id="settings-lan-port"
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
                    htmlFor="settings-lan-pin"
                    className="block text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1"
                  >
                    PIN Akses (4–8 Digit)
                  </label>
                  <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                    <div className="relative flex-1">
                      <input
                        id="settings-lan-pin"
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
                      className="inline-flex items-center justify-center gap-1.5 min-h-[44px] px-3.5 py-2.5 text-xs font-extrabold rounded-xl bg-school-paper border-2 border-school-line text-school-navy hover:border-school-navy/40 disabled:opacity-50 shrink-0 transition-colors"
                    >
                      <Dices className="w-4 h-4" strokeWidth={2.5} />
                      <span>Acak PIN Baru</span>
                    </button>
                  </div>
                </div>
              </div>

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

              <div className="flex justify-end">
                <PrimaryPill type="submit" loading={saving} disabled={saving} className="w-full sm:w-auto">
                  {saving ? "Menerapkan..." : "Simpan Pengaturan LAN"}
                </PrimaryPill>
              </div>
            </form>

            {/* Active QR Code + URL Section */}
            {isRunning && (
              <div className="pt-4 border-t border-school-line space-y-4">
                {urls.length === 0 ? (
                  <div className="p-4 rounded-2xl bg-school-yellow-tint border border-school-yellow text-xs sm:text-sm font-semibold text-school-navy">
                    Server LAN menyala di port <strong className="font-mono">{config.active_port}</strong>, tetapi tidak ada alamat IP jaringan (Wi-Fi/LAN) yang terdeteksi. Hubungkan komputer ini ke Wi-Fi/LAN sekolah lalu muat ulang halaman ini.
                  </div>
                ) : (
                  <div className="grid gap-4 md:grid-cols-12 items-center p-4 rounded-2xl bg-school-paper border border-school-line">
                    <div className="md:col-span-5 flex flex-col items-center justify-center p-3 bg-white rounded-2xl border border-school-line shadow-sm">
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
                        Scan dari HP / Tablet (100% Offline)
                      </span>
                    </div>

                    <div className="md:col-span-7 space-y-3 min-w-0">
                      <div>
                        <p className="text-[11px] font-extrabold uppercase tracking-[0.07em] text-school-muted">
                          Alamat Utama (Buka di Browser HP / Tablet)
                        </p>
                        <div className="mt-1.5 flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                          <code className="flex-1 px-3 py-2.5 rounded-xl bg-white border-2 border-school-navy text-school-navy font-mono text-xs sm:text-sm font-extrabold truncate">
                            {primaryUrl}
                          </code>
                          <button
                            type="button"
                            onClick={() => handleCopyUrl(primaryUrl)}
                            className="inline-flex items-center justify-center gap-1.5 min-h-[42px] px-3.5 py-2 rounded-xl bg-school-yellow text-school-navy text-xs font-extrabold hover:bg-school-yellow-hover shrink-0 transition-colors"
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
                          Pastikan port TCP <strong className="font-mono text-school-navy">{config.active_port}</strong> diizinkan di <strong>Windows Firewall</strong> (profil jaringan <em>Private</em>) agar HP/tablet lain dapat terhubung.
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}

/**
 * Inline Aplikasi & Pembaruan panel rendered inside SettingsPage.
 */
function AppUpdatesPanel({
  systemInfo,
  updateInfo,
  isLanClient,
  checking,
  onCheckNow,
  onNotify,
}) {
  const [installing, setInstalling] = useState(false);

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
      onNotify?.({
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
      onNotify?.({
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
      onNotify?.({
        tone: "error",
        title: "Gagal mengunduh / memverifikasi update",
        message: err.message,
      });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl sm:text-2xl font-extrabold leading-tight tracking-[-0.02em] text-school-navy">
          Aplikasi &amp; Pembaruan
        </h2>
        <p className="mt-1.5 text-xs sm:text-sm text-school-muted">
          Informasi versi terpasang, status pembaruan otomatis GitHub Releases, serta lokasi database SQLite lokal.
        </p>
      </div>

      <section className="bg-white border rounded-2xl border-school-line overflow-hidden">
        {/* Navy App Identity Strip */}
        <div className="px-5 py-5 sm:px-6 bg-school-navy text-white flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <img
              src="/LOGO-ANTARTIKA.png"
              alt="SMK Antartika 1 Sidoarjo"
              className="w-11 h-11 object-contain rounded-xl bg-white p-1 shrink-0"
            />
            <div>
              <h3 className="text-base sm:text-lg font-extrabold leading-tight">
                {systemInfo?.app_name || "CBT Rekap Nilai"}
              </h3>
              <p className="text-xs text-white/75">
                SMK Antartika 1 Sidoarjo · Desktop Offline &amp; Intranet LAN
              </p>
            </div>
          </div>
          <span className="px-3 py-1 rounded-full bg-school-yellow text-school-navy font-mono text-xs font-extrabold tabular-nums">
            v{currentVersion}
          </span>
        </div>

        {/* Version & Status Body */}
        <div className="p-5 sm:p-6 space-y-4">
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="p-3.5 rounded-xl bg-school-paper border border-school-line">
              <dt className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted">
                Versi Terpasang
              </dt>
              <dd className="mt-1 font-mono text-lg font-extrabold text-school-navy tabular-nums">
                v{currentVersion}
              </dd>
            </div>
            <div className="p-3.5 rounded-xl bg-school-paper border border-school-line">
              <dt className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted">
                Versi Terbaru (GitHub Releases)
              </dt>
              <dd className="mt-1 font-mono text-lg font-extrabold text-school-navy tabular-nums">
                {updateInfo?.latest_version ? `v${updateInfo.latest_version}` : "—"}
              </dd>
            </div>
          </dl>

          {/* Status Callout */}
          <div
            className={`flex items-start gap-2.5 p-4 rounded-2xl border text-xs sm:text-sm font-semibold ${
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
                  {isLanClient
                    ? "Aplikasi berjalan melalui Mode Browser LAN (pembaruan dikelola langsung dari komputer server)."
                    : updateInfo?.message ||
                      (isConfigured
                        ? "Aplikasi sudah menggunakan versi terbaru."
                        : "Mode offline penuh (sumber pembaruan belum dikonfigurasi).")}
                </p>
                {!isLanClient && isErrorStatus && updateInfo?.http_status && (
                  <span className="px-2 py-0.5 rounded-full bg-rose-100 border border-rose-300 font-mono text-[10px] font-extrabold text-rose-800">
                    HTTP {updateInfo.http_status}
                  </span>
                )}
              </div>
              {!isLanClient && isNoRelease && (
                <p className="text-xs font-medium text-school-navy/85">
                  Perangkat Anda terhubung ke internet, namun belum ada rilis publik yang diterbitkan di GitHub Releases. Fitur auto-update aktif otomatis begitu rilis pertama tersedia.
                </p>
              )}
              {!isLanClient && isAvailable && isMacDmg && (
                <p className="text-xs font-medium opacity-85">
                  Setelah DMG terbuka, seret <strong>CBT Rekap Nilai</strong> ke folder <strong>Applications</strong>; database nilai Anda tetap aman.
                </p>
              )}
            </div>
          </div>

          {!isLanClient && isAvailable && updateInfo?.release_notes && (
            <div className="p-4 rounded-xl bg-school-paper border border-school-line">
              <p className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                Catatan Rilis
              </p>
              <p className="text-xs sm:text-sm text-school-navy whitespace-pre-wrap leading-relaxed max-h-44 overflow-y-auto">
                {updateInfo.release_notes}
              </p>
            </div>
          )}

          {/* Local SQLite Path Info */}
          <div className="flex items-start gap-2.5 p-3.5 rounded-xl bg-school-paper border border-school-line text-xs text-school-muted">
            <Database className="w-4 h-4 text-school-navy mt-0.5 shrink-0" strokeWidth={2.5} />
            <div className="min-w-0">
              <p className="font-extrabold text-school-navy">Lokasi Database SQLite Lokal (100% Offline)</p>
              <code className="block mt-0.5 font-mono text-[11px] break-all text-school-muted">
                {systemInfo?.data_dir || "%LOCALAPPDATA%\\cbt-rekap-nilai"}
              </code>
              <p className="mt-1 text-[11px]">
                Database ujian Anda tetap aman dan tidak tersentuh saat memasang pembaruan aplikasi.
              </p>
            </div>
          </div>

          {!isLanClient && (
            <div className="flex flex-col sm:flex-row flex-wrap items-stretch sm:items-center justify-between gap-2.5 pt-2">
              <button
                type="button"
                disabled={checking || installing}
                onClick={onCheckNow}
                className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2.5 text-xs sm:text-sm font-extrabold rounded-full border-2 border-school-line bg-white text-school-navy hover:border-school-navy/40 disabled:opacity-50 transition-colors"
              >
                <RefreshCw
                  className={`w-4 h-4 ${checking ? "animate-spin" : ""}`}
                  strokeWidth={2.5}
                />
                <span>{checking ? "Memeriksa..." : "Cek Pembaruan Sekarang"}</span>
              </button>

              {isAvailable && (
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
              )}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

/**
 * Inline Display & Cell Color Preferences panel rendered inside SettingsPage.
 * Controls empty-cell highlighting across both the Recap Table UI and Exported Excel (.xlsx).
 */
function DisplaySettingsPanel({ displayPrefs, onDisplayPrefsChange, onNotify }) {
  const [highlightEmpty, setHighlightEmpty] = useState(
    Boolean(displayPrefs?.highlight_empty_cells),
  );
  const [color, setColor] = useState(
    displayPrefs?.empty_cell_color || DEFAULT_DISPLAY_PREFS.empty_cell_color,
  );
  const [hexInput, setHexInput] = useState(
    displayPrefs?.empty_cell_color || DEFAULT_DISPLAY_PREFS.empty_cell_color,
  );
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setHighlightEmpty(Boolean(displayPrefs?.highlight_empty_cells));
    const nextColor = displayPrefs?.empty_cell_color || DEFAULT_DISPLAY_PREFS.empty_cell_color;
    setColor(nextColor);
    setHexInput(nextColor);
  }, [displayPrefs?.highlight_empty_cells, displayPrefs?.empty_cell_color]);

  const normalizedHex = normalizeHexColor(hexInput);
  const effectiveColor = normalizedHex || color;
  const darkEmptyBg = highlightEmpty && isDarkHexColor(effectiveColor);

  const isDirty =
    highlightEmpty !== Boolean(displayPrefs?.highlight_empty_cells) ||
    effectiveColor !== (displayPrefs?.empty_cell_color || DEFAULT_DISPLAY_PREFS.empty_cell_color);

  const selectColor = (nextHex) => {
    const norm = normalizeHexColor(nextHex);
    if (!norm) return;
    setColor(norm);
    setHexInput(norm);
    if (!highlightEmpty) {
      setHighlightEmpty(true);
    }
  };

  const handleHexInputChange = (val) => {
    setHexInput(val);
    const norm = normalizeHexColor(val);
    if (norm) {
      setColor(norm);
    }
  };

  const handleSave = async (e) => {
    e?.preventDefault();
    const valid = normalizeHexColor(hexInput);
    if (!valid) {
      onNotify?.({
        tone: "warning",
        title: "Kode warna tidak valid",
        message: "Gunakan format heksadesimal 6 digit seperti #FEF9C3 atau pilih dari palet.",
      });
      return;
    }
    setSaving(true);
    try {
      const saved = await updateDisplayPreferences({
        highlight_empty_cells: highlightEmpty,
        empty_cell_color: valid,
      });
      onDisplayPrefsChange?.(saved);
      onNotify?.({
        tone: "success",
        title: "Pengaturan warna sel kosong disimpan",
        message: saved.highlight_empty_cells
          ? `Sel kosong kini ditandai warna ${saved.empty_cell_color} di Tabel Rekap & Export Excel (.xlsx).`
          : "Warna sel kosong di Excel kembali mengikuti acuan; tabel rekap tampil tanpa warna tambahan.",
      });
    } catch (err) {
      onNotify?.({
        tone: "error",
        title: "Gagal menyimpan pengaturan tampilan",
        message: err.message,
      });
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    setSaving(true);
    try {
      const saved = await updateDisplayPreferences(DEFAULT_DISPLAY_PREFS);
      onDisplayPrefsChange?.(saved);
      onNotify?.({
        tone: "info",
        title: "Pengaturan tampilan dikembalikan ke default",
      });
    } catch (err) {
      onNotify?.({
        tone: "error",
        title: "Gagal mereset pengaturan tampilan",
        message: err.message,
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl sm:text-2xl font-extrabold tracking-[-0.02em] text-school-navy">
          Tampilan &amp; Warna Sel
        </h2>
        <p className="mt-1 text-xs sm:text-sm text-school-muted">
          Pilih warna untuk sel tanpa nilai (siswa tidak mengikuti mapel / beda jurusan). Jika dimatikan, Excel memakai warna dari file acuan dan tabel rekap tampil tanpa warna tambahan.
        </p>
      </div>

      <form onSubmit={handleSave} className="grid gap-6 xl:grid-cols-12 items-start">
        {/* Left: Toggle & Color Picker */}
        <section className="xl:col-span-7 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-5">
          {/* Enable Toggle */}
          <label className="flex items-start justify-between gap-4 p-4 rounded-2xl border-2 border-school-line bg-school-paper/60 cursor-pointer">
            <div className="min-w-0">
              <p className="text-sm font-extrabold text-school-navy flex items-center gap-2">
                <Palette className="w-4 h-4 shrink-0" strokeWidth={2.4} />
                <span>Ganti Warna Sel Kosong (Tidak Ada Nilai)</span>
              </p>
              <p className="mt-1 text-xs text-school-muted leading-relaxed">
                Memberi warna latar pada sel yang tidak memiliki nilai (bukan{" "}
                <code className="font-mono font-bold text-rose-700">TU</code>). Isi sel di Excel tetap kosong agar rumus{" "}
                <code className="font-mono">AVERAGE</code>/<code className="font-mono">COUNT</code> tetap akurat.
              </p>
            </div>
            <input
              type="checkbox"
              checked={highlightEmpty}
              disabled={saving}
              onChange={(e) => setHighlightEmpty(e.target.checked)}
              className="mt-1 w-5 h-5 accent-school-navy rounded shrink-0 cursor-pointer"
            />
          </label>

          {/* Preset Swatches */}
          <div className={`space-y-3 transition-opacity ${highlightEmpty ? "" : "opacity-65"}`}>
            <div className="flex items-center justify-between gap-2">
              <p className="text-[11px] font-extrabold uppercase tracking-[0.07em] text-school-muted">
                Pilihan Warna Cepat (Ramah Cetak &amp; Excel)
              </p>
              <span className="font-mono text-xs font-bold text-school-navy">
                {effectiveColor}
              </span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {EMPTY_CELL_COLOR_PRESETS.map((preset) => {
                const selected = effectiveColor === preset.hex;
                return (
                  <button
                    key={preset.hex}
                    type="button"
                    onClick={() => selectColor(preset.hex)}
                    className={`flex items-center gap-2.5 p-2.5 min-h-[44px] rounded-xl border-2 text-left transition-all ${
                      selected
                        ? "border-school-navy bg-school-yellow-tint/45 shadow-sm"
                        : "border-school-line bg-white hover:border-school-navy/40"
                    }`}
                  >
                    <span
                      className="w-6 h-6 rounded-lg border border-black/15 shrink-0 grid place-items-center"
                      style={{ backgroundColor: preset.hex }}
                    >
                      {selected && (
                        <Check
                          className={`w-3.5 h-3.5 ${
                            isDarkHexColor(preset.hex) ? "text-white" : "text-school-navy"
                          }`}
                          strokeWidth={3}
                        />
                      )}
                    </span>
                    <span className="min-w-0">
                      <span className="block text-[11px] font-extrabold text-school-navy leading-tight truncate">
                        {preset.label}
                      </span>
                      <span className="block font-mono text-[10px] text-school-muted">
                        {preset.hex}
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Custom Color Picker + Hex Input */}
          <div className="pt-4 border-t border-school-line space-y-2.5">
            <label className="block text-[11px] font-extrabold uppercase tracking-[0.07em] text-school-muted">
              Atau Pilih Warna Bebas (Custom)
            </label>
            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex items-center gap-2.5 px-3 py-2 min-h-[44px] rounded-xl border-2 border-school-line bg-white hover:border-school-navy/40 cursor-pointer">
                <input
                  type="color"
                  aria-label="Pilih warna kustom sel kosong"
                  value={effectiveColor}
                  onChange={(e) => selectColor(e.target.value)}
                  className="w-8 h-7 rounded cursor-pointer border-0 bg-transparent p-0"
                />
                <span className="text-xs font-extrabold text-school-navy">Pilih Warna</span>
              </label>

              <div className="flex-1 min-w-[140px] max-w-[200px]">
                <input
                  type="text"
                  value={hexInput}
                  onChange={(e) => handleHexInputChange(e.target.value)}
                  placeholder="#F1F5F9"
                  maxLength={7}
                  className={`w-full px-3.5 py-2.5 min-h-[44px] font-mono text-sm font-bold uppercase rounded-xl border-2 bg-white text-school-navy focus:outline-none ${
                    normalizedHex
                      ? "border-school-line focus:border-school-yellow"
                      : "border-rose-400 focus:border-rose-500"
                  }`}
                />
              </div>
            </div>
            {!normalizedHex && (
              <p className="text-xs font-bold text-rose-700">
                Format kode warna tidak valid. Contoh yang benar: #FEF9C3
              </p>
            )}
          </div>

          {/* Action Buttons */}
          <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-between gap-2.5 pt-3 border-t border-school-line">
            <button
              type="button"
              disabled={saving}
              onClick={handleReset}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-4 py-2.5 min-h-[44px] text-xs font-extrabold rounded-full border-2 border-school-line bg-white text-school-navy hover:border-school-navy/40 disabled:opacity-50"
            >
              <RotateCcw className="w-3.5 h-3.5" strokeWidth={2.5} />
              <span>Reset Default</span>
            </button>

            <PrimaryPill
              type="submit"
              loading={saving}
              disabled={saving || !normalizedHex || !isDirty}
              className="w-full sm:w-auto justify-center min-h-[44px]"
            >
              {saving ? "Menyimpan..." : "Simpan Pengaturan"}
            </PrimaryPill>
          </div>
        </section>

        {/* Right: Live Mini-Preview Card */}
        <section className="xl:col-span-5 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-4">
          <div>
            <p className="text-[11px] font-extrabold uppercase tracking-[0.07em] text-school-muted">
              Pratinjau Langsung
            </p>
            <h3 className="mt-0.5 text-base font-extrabold text-school-navy">
              Contoh Tampilan Tabel &amp; Excel
            </h3>
          </div>

          <div className="overflow-x-auto rounded-xl border border-school-line">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="bg-school-navy text-white">
                  <th className="px-3 py-2.5 text-left font-extrabold border-r border-white/10">
                    Nama Siswa
                  </th>
                  <th className="px-2.5 py-2.5 text-center font-extrabold border-r border-white/10">
                    MTK
                  </th>
                  <th className="px-2.5 py-2.5 text-center font-extrabold border-r border-white/10">
                    B. ING
                  </th>
                  <th className="px-2.5 py-2.5 text-center font-extrabold">
                    KRISTEN
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-school-line bg-white">
                <tr>
                  <td className="px-3 py-2.5 font-bold text-school-navy border-r border-school-line">
                    Ahmad Fauzi
                  </td>
                  <td className="px-2.5 py-2.5 text-center font-mono font-bold text-school-navy border-r border-school-line tabular-nums">
                    86
                  </td>
                  <td className="px-2.5 py-2.5 text-center border-r border-school-line">
                    <span className="px-2 py-0.5 rounded-md bg-rose-50 border border-rose-200 text-rose-800 font-extrabold text-[11px]">
                      TU
                    </span>
                  </td>
                  <td
                    className="px-2.5 py-2.5 text-center transition-colors"
                    style={highlightEmpty ? { backgroundColor: effectiveColor } : undefined}
                  >
                    <span
                      className={
                        darkEmptyBg ? "text-white/55 select-none" : "text-school-muted/45 select-none"
                      }
                    >
                      —
                    </span>
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2.5 font-bold text-school-navy border-r border-school-line">
                    Robert Stuart
                  </td>
                  <td className="px-2.5 py-2.5 text-center font-mono font-bold text-school-navy border-r border-school-line tabular-nums">
                    90
                  </td>
                  <td
                    className="px-2.5 py-2.5 text-center border-r border-school-line transition-colors"
                    style={highlightEmpty ? { backgroundColor: effectiveColor } : undefined}
                  >
                    <span
                      className={
                        darkEmptyBg ? "text-white/55 select-none" : "text-school-muted/45 select-none"
                      }
                    >
                      —
                    </span>
                  </td>
                  <td className="px-2.5 py-2.5 text-center font-mono font-bold text-school-navy tabular-nums">
                    85
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div className="p-3.5 rounded-xl bg-school-paper border border-school-line text-xs text-school-muted space-y-1.5">
            <p className="font-extrabold text-school-navy">Perbedaan status sel:</p>
            <p>
              • <strong className="text-school-navy">Angka</strong> — siswa mengikuti ujian dan memperoleh nilai.
            </p>
            <p>
              • <strong className="text-rose-700">TU</strong> — siswa terdaftar di file CBT namun belum mengerjakan.
            </p>
            <p>
              • <strong className="text-school-navy">Sel Kosong</strong> — siswa memang tidak mengikuti mapel tersebut (mis. beda jurusan / beda agama).{" "}
              {highlightEmpty
                ? `Akan diwarnai ${effectiveColor}.`
                : "Tabel rekap tanpa warna tambahan; Excel mengikuti warna acuan."}
            </p>
          </div>
        </section>
      </form>
    </div>
  );
}

const SUB_MENUS = [
  { id: "sessions", label: "Sesi, Master & Mapel", shortLabel: "Sesi & Master", Icon: FolderKanban },
  { id: "conversion", label: "Aturan Konversi", shortLabel: "Konversi", Icon: SlidersHorizontal },
  { id: "display", label: "Tampilan & Warna", shortLabel: "Tampilan", Icon: Palette },
  { id: "lan", label: "Akses LAN & PIN", shortLabel: "LAN & PIN", Icon: Wifi },
  { id: "app", label: "Aplikasi & Pembaruan", shortLabel: "Aplikasi", Icon: ShieldCheck },
];

/**
 * Unified Settings Page combining Sessions/Master, Conversion Rules, LAN Access & PIN,
 * and App Info/Updates under one compact section navigation.
 */
export default function SettingsPage({
  section = "sessions",
  onChangeSection,
  isActive = true,
  dataVersion = 0,
  sessions,
  activeSession,
  overview,
  systemInfo,
  displayPrefs,
  updateInfo,
  checkingUpdate,
  lanClient,
  lanRunning,
  onRefreshAll,
  onOpenCreateSession,
  onRequestLockToggle,
  onDisplayPrefsChange,
  onLanStatusChange,
  onLanLogout,
  onCheckUpdateNow,
  onNotify,
  onGoToTab,
}) {
  const isLanClient = Boolean(lanClient?.is_lan_client);
  const hasUpdate = !isLanClient && Boolean(updateInfo?.update_available);
  const isLanActive = isLanClient || Boolean(lanRunning);

  return (
    <div className="space-y-5 animate-view-enter">
      {/* Page Hero */}
      <section>
        <h1 className="text-[clamp(1.6rem,2.6vw,2.15rem)] font-extrabold leading-tight tracking-[-0.03em] text-school-navy">
          Pengaturan
        </h1>
        <p className="mt-1.5 max-w-[66ch] text-sm leading-relaxed text-school-muted">
          Kelola sesi, aturan nilai, tampilan, dan koneksi aplikasi.
        </p>
      </section>

      <div className="space-y-5">
        <div className="min-w-0">
          <div className="max-w-full overflow-x-auto no-scrollbar pb-1">
            <nav aria-label="Bagian pengaturan" className="grid grid-cols-6 gap-1 rounded-xl border border-school-line bg-white p-1 sm:inline-flex sm:flex-nowrap sm:items-center">
              {SUB_MENUS.map(({ id, shortLabel, Icon }, index) => {
                const active = section === id;
                const badge =
                  id === "sessions"
                    ? sessions.length
                    : id === "conversion"
                      ? overview?.conversion_rules_count || 0
                      : 0;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onChangeSection(id)}
                    aria-current={active ? "page" : undefined}
                    className={`relative col-span-2 inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-lg px-2 py-2 text-[11px] font-extrabold whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-school-yellow sm:min-h-[40px] sm:px-3.5 sm:text-xs ${index >= 3 ? "col-span-3" : ""} ${
                      active
                        ? "bg-school-navy text-white"
                        : "text-school-muted hover:text-school-navy hover:bg-school-paper"
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5 shrink-0" strokeWidth={2.25} />
                    <span>{shortLabel}</span>
                    {badge > 0 && (
                      <span
                        className={`hidden rounded-full px-1.5 py-0.5 text-[10px] font-extrabold tabular-nums sm:inline-flex ${
                          active ? "bg-school-yellow text-school-navy" : "bg-school-paper text-school-muted"
                        }`}
                      >
                        {badge}
                      </span>
                    )}
                    {id === "display" && displayPrefs?.highlight_empty_cells && (
                      <span
                        className="w-2.5 h-2.5 rounded-full border border-black/20 shrink-0"
                        style={{ backgroundColor: displayPrefs.empty_cell_color }}
                      />
                    )}
                    {id === "lan" && isLanActive && (
                      <span className="w-2 h-2 rounded-full bg-emerald-500 shrink-0" />
                    )}
                    {id === "app" && hasUpdate && (
                      <span className="w-2 h-2 rounded-full bg-school-yellow shrink-0" />
                    )}
                  </button>
                );
              })}
            </nav>
          </div>

        </div>

        {/* Sub-menu Content Area (keeps Sessions & Conversion mounted to preserve unsaved drafts) */}
        <div className="min-w-0">
          <div className={section === "sessions" ? "" : "hidden"}>
            <SessionsPage
              sessions={sessions}
              activeSession={activeSession}
              overview={overview}
              isActive={isActive && section === "sessions"}
              dataVersion={dataVersion}
              embedded
              onRefreshAll={onRefreshAll}
              onOpenCreateSession={onOpenCreateSession}
              onRequestLockToggle={onRequestLockToggle}
              onNotify={onNotify}
              onGoToTab={onGoToTab}
            />
          </div>

          <div className={section === "conversion" ? "" : "hidden"}>
            <ConversionPage
              activeSession={activeSession}
              isActive={isActive && section === "conversion"}
              dataVersion={dataVersion}
              embedded
              onRefreshAll={onRefreshAll}
              onUnlockSession={(s) => onRequestLockToggle(s, "unlock")}
              onNotify={onNotify}
            />
          </div>

          <div className={section === "display" ? "" : "hidden"}>
            <DisplaySettingsPanel
              displayPrefs={displayPrefs}
              onDisplayPrefsChange={onDisplayPrefsChange}
              onNotify={onNotify}
            />
          </div>

          <div className={section === "lan" ? "" : "hidden"}>
            <LanSettingsPanel
              isActive={isActive && section === "lan"}
              lanClient={lanClient}
              onLanStatusChange={onLanStatusChange}
              onLanLogout={onLanLogout}
              onNotify={onNotify}
            />
          </div>

          <div className={section === "app" ? "" : "hidden"}>
            <AppUpdatesPanel
              systemInfo={systemInfo}
              updateInfo={updateInfo}
              isLanClient={isLanClient}
              checking={checkingUpdate}
              onCheckNow={onCheckUpdateNow}
              onNotify={onNotify}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
