import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  FolderKanban,
  Globe,
  Lock,
  LogOut,
  PauseCircle,
  Plus,
  Settings2,
  Sparkles,
  Unlock,
  Wifi,
  WifiOff,
} from "lucide-react";

/**
 * White full-pill BrandHeader adapted from unlock/Brand.jsx, extended with
 * desktop Session Switcher pill, Lock status badge, LAN Access control / LAN Browser mode,
 * and interactive version/update pill. Touch-friendly on 768px-1200px tablets.
 */
export default function BrandHeader({
  sessions,
  activeSession,
  activeTab,
  appVersion,
  updateInfo,
  lanClient = null,
  lanRunning = false,
  onSelectSession,
  onRequestLockToggle,
  onRequestDeactivate,
  onOpenCreateSession,
  onGoToSessions,
  onOpenLanModal,
  onLanLogout,
  onOpenUpdateModal,
}) {
  const isLanClient = Boolean(lanClient?.is_lan_client);
  const [menuOpen, setMenuOpen] = useState(false);
  const dropdownRef = useRef(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    };
    const onKey = (e) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", onOutside);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onOutside);
      window.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  return (
    <header className="relative z-40 w-full max-w-[1440px] px-3 sm:px-6 pt-3 sm:pt-4 mx-auto shrink-0">
      <div className="flex flex-wrap items-center justify-between gap-2.5 sm:gap-3 py-2 pl-2.5 pr-2.5 bg-white border rounded-[24px] lg:rounded-full border-school-line sm:pl-3.5 sm:pr-3 shadow-[0_6px_20px_-12px_rgba(11,27,51,0.22)]">
        {/* Left: School Identity */}
        <div className="flex items-center min-w-0 gap-2.5 sm:gap-3">
          <img
            src="/LOGO-ANTARTIKA.png"
            alt="Logo SMK Antartika 1 Sidoarjo"
            className="object-contain w-9 h-9 sm:w-10 sm:h-10 shrink-0"
          />
          <div className="flex flex-col min-w-0 leading-none">
            <span className="text-[13px] sm:text-[15px] font-extrabold tracking-[0.01em] text-school-navy uppercase truncate">
              CBT Rekap Nilai
            </span>
            <span className="mt-1 text-[10px] sm:text-[11px] font-bold tracking-[0.12em] text-school-muted uppercase truncate">
              SMK Antartika 1 Sidoarjo
            </span>
          </div>
          <span className="hidden w-px h-7 mx-1 md:block bg-school-line" aria-hidden />
          <img
            src="/light-smartone.png"
            alt="SmartOne"
            className="hidden object-contain h-8 md:block w-auto opacity-95"
          />
        </div>

        {/* Right: Session Switcher Pill + LAN Access / LAN Mode + Offline & Version Badge */}
        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2 shrink-0">
          <div className="relative" ref={dropdownRef}>
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              aria-expanded={menuOpen}
              className="inline-flex items-center gap-2 min-h-[38px] pl-3.5 pr-3 py-1.5 text-xs sm:text-sm font-extrabold rounded-full border border-school-line bg-school-paper text-school-navy hover:border-school-navy/40 transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40"
            >
              <FolderKanban className="w-4 h-4 text-school-navy shrink-0" strokeWidth={2.25} />
              <span className="max-w-[170px] sm:max-w-[230px] truncate">
                {activeSession ? activeSession.name : "Belum Ada Sesi"}
              </span>
              {activeSession?.is_locked && (
                <span
                  title="Sesi Selesai · Terkunci (Read-Only)"
                  className="grid w-5 h-5 rounded-full place-items-center bg-school-yellow text-school-navy shrink-0"
                >
                  <Lock className="w-3 h-3" strokeWidth={2.75} />
                </span>
              )}
              <ChevronDown
                className={`w-4 h-4 text-school-muted transition-transform duration-200 ${
                  menuOpen ? "rotate-180" : ""
                }`}
                strokeWidth={2.5}
              />
            </button>

            {menuOpen && (
              <div className="absolute right-0 mt-2 w-72 sm:w-80 rounded-2xl bg-white border border-school-line shadow-[0_24px_48px_-20px_rgba(11,27,51,0.32)] overflow-hidden z-50 animate-dialog-in">
                <div className="px-4 py-2.5 bg-school-paper border-b border-school-line flex items-center justify-between">
                  <span className="text-[11px] font-extrabold uppercase tracking-[0.08em] text-school-muted">
                    Pilih Sesi Ujian
                  </span>
                  <span className="text-[11px] font-bold text-school-muted tabular-nums">
                    {sessions.length} sesi
                  </span>
                </div>
                <div className="max-h-64 overflow-y-auto divide-y divide-school-line/60">
                  {sessions.length === 0 ? (
                    <p className="px-4 py-4 text-sm text-school-muted">
                      Belum ada sesi ujian tersimpan.
                    </p>
                  ) : (
                    sessions.map((s) => {
                      const isCurrent = activeSession && activeSession.id === s.id;
                      return (
                        <button
                          key={s.id}
                          type="button"
                          onClick={() => {
                            setMenuOpen(false);
                            if (!isCurrent) onSelectSession(s.id);
                          }}
                          className={`w-full px-4 py-3 text-left flex items-center justify-between gap-2 transition-colors ${
                            isCurrent ? "bg-school-yellow-tint/70" : "hover:bg-school-paper"
                          }`}
                        >
                          <div className="min-w-0">
                            <p className="text-sm font-extrabold text-school-navy truncate flex items-center gap-1.5">
                              <span className="truncate">{s.name}</span>
                              {s.is_locked && (
                                <Lock
                                  className="w-3.5 h-3.5 text-amber-600 shrink-0"
                                  strokeWidth={2.5}
                                  title="Selesai · Terkunci"
                                />
                              )}
                            </p>
                            <p className="text-xs text-school-muted tabular-nums">
                              {s.student_count} siswa · {s.subject_count} mapel
                              {s.is_locked ? " · Terkunci" : ""}
                            </p>
                          </div>
                          {isCurrent && (
                            <span className="grid w-6 h-6 rounded-full place-items-center bg-school-navy text-school-yellow shrink-0">
                              <Check className="w-3.5 h-3.5" strokeWidth={3} />
                            </span>
                          )}
                        </button>
                      );
                    })
                  )}
                </div>
                <div className="p-2 border-t border-school-line bg-school-paper space-y-1.5">
                  {activeSession && onRequestLockToggle && (
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        onRequestLockToggle(activeSession, activeSession.is_locked ? "unlock" : "lock");
                      }}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-white border border-school-line text-school-navy hover:border-school-yellow hover:bg-school-yellow-tint/70 transition-colors"
                    >
                      {activeSession.is_locked ? (
                        <>
                          <Unlock className="w-3.5 h-3.5 text-school-navy" strokeWidth={2.5} />
                          <span>Buka Kunci Sesi</span>
                        </>
                      ) : (
                        <>
                          <Lock className="w-3.5 h-3.5 text-amber-600" strokeWidth={2.5} />
                          <span>Selesaikan &amp; Kunci Sesi</span>
                        </>
                      )}
                    </button>
                  )}
                  {activeSession && onRequestDeactivate && (
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        onRequestDeactivate(activeSession);
                      }}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-white border border-school-line text-school-muted hover:text-school-navy hover:border-school-navy/40 transition-colors"
                    >
                      <PauseCircle className="w-3.5 h-3.5" strokeWidth={2.5} />
                      <span>Tutup Sesi Aktif</span>
                    </button>
                  )}
                  {activeTab !== "sessions" && onGoToSessions && (
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        onGoToSessions();
                      }}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-white border border-school-line text-school-navy hover:border-school-navy/40 transition-colors"
                    >
                      <Settings2 className="w-3.5 h-3.5 text-school-muted" strokeWidth={2.5} />
                      <span>Kelola Sesi &amp; Master</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      onOpenCreateSession?.();
                    }}
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-school-navy text-white hover:bg-school-navy-2 transition-colors"
                  >
                    <Plus className="w-3.5 h-3.5 text-school-yellow" strokeWidth={3} />
                    <span>Buat Sesi Baru</span>
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Desktop Host: LAN Access Config Button | LAN Browser: Mode Badge + Lock/Logout */}
          {isLanClient ? (
            <>
              <span
                title="Terhubung ke komputer server melalui Mode Akses LAN"
                className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-full bg-sky-50 border border-sky-200 text-sky-900 text-xs font-extrabold select-none"
              >
                <Globe className="w-3.5 h-3.5 text-sky-700 shrink-0" strokeWidth={2.5} />
                <span className="whitespace-nowrap">Mode Browser LAN</span>
              </span>
              {lanClient?.pin_required && onLanLogout && (
                <button
                  type="button"
                  onClick={onLanLogout}
                  title="Kunci sesi browser LAN & keluar ke gerbang PIN"
                  className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-full bg-white border border-school-line text-school-navy hover:border-rose-300 hover:bg-rose-50 hover:text-rose-800 text-xs font-extrabold transition-colors"
                >
                  <LogOut className="w-3.5 h-3.5 shrink-0" strokeWidth={2.5} />
                  <span className="whitespace-nowrap">Kunci / Keluar</span>
                </button>
              )}
            </>
          ) : (
            onOpenLanModal && (
              <button
                type="button"
                onClick={onOpenLanModal}
                title={
                  lanRunning
                    ? "Mode Akses LAN sedang AKTIF — klik untuk melihat QR Code & pengaturan"
                    : "Buka pengaturan Mode Akses LAN (Wi-Fi Sekolah)"
                }
                className={`inline-flex items-center gap-1.5 min-h-[38px] px-3 py-1.5 rounded-full border text-xs font-extrabold transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40 ${
                  lanRunning
                    ? "bg-emerald-50 border-emerald-300 text-emerald-900 hover:bg-emerald-100"
                    : "bg-school-paper border-school-line text-school-navy hover:border-school-navy/40"
                }`}
              >
                <span className="relative flex w-2 h-2 shrink-0">
                  {lanRunning && (
                    <span className="absolute inline-flex w-full h-full rounded-full opacity-75 animate-ping bg-emerald-500" />
                  )}
                  <span
                    className={`relative inline-flex w-2 h-2 rounded-full ${
                      lanRunning ? "bg-emerald-500" : "bg-school-muted/40"
                    }`}
                  />
                </span>
                <Wifi className="w-3.5 h-3.5 shrink-0" strokeWidth={2.5} />
                <span className="whitespace-nowrap">Akses LAN</span>
              </button>
            )
          )}

          {!isLanClient && updateInfo?.offline === true && (
            <span
              title="Mode offline — database SQLite lokal tetap aktif 100%"
              className="hidden sm:inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-full bg-school-paper border border-school-line text-school-muted text-xs font-extrabold select-none"
            >
              <WifiOff className="w-3.5 h-3.5" strokeWidth={2.5} />
              <span>Offline</span>
            </span>
          )}

          {isLanClient ? (
            <span
              title="Versi CBT Rekap Nilai pada komputer server"
              className="px-2.5 py-1.5 rounded-full bg-school-navy text-school-yellow font-mono text-[11px] font-bold tabular-nums select-none"
            >
              v{appVersion || "0.1.0"}
            </span>
          ) : updateInfo?.update_available ? (
            <button
              type="button"
              onClick={onOpenUpdateModal}
              title={`Pembaruan v${updateInfo.latest_version} tersedia — klik untuk melihat detail`}
              className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-full bg-school-yellow text-school-navy font-extrabold text-xs hover:bg-school-yellow-hover transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40"
            >
              <span className="relative flex w-2 h-2 shrink-0">
                <span className="absolute inline-flex w-full h-full rounded-full opacity-75 animate-ping bg-school-navy" />
                <span className="relative inline-flex w-2 h-2 rounded-full bg-school-navy" />
              </span>
              <Sparkles className="w-3.5 h-3.5" strokeWidth={2.5} />
              <span className="font-mono tabular-nums">Update v{updateInfo.latest_version}</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={onOpenUpdateModal}
              title="Info aplikasi & cek pembaruan"
              className="min-h-[36px] px-3 py-1.5 rounded-full bg-school-navy text-school-yellow hover:bg-school-navy-2 font-mono text-[11px] font-bold tabular-nums transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40"
            >
              v{appVersion || "0.1.0"}
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
