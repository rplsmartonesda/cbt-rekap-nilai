import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  FolderKanban,
  Lock,
  PauseCircle,
  Plus,
  Settings,
  Settings2,
  Unlock,
} from "lucide-react";

/** Session toolbar for the current workspace. */
export default function BrandHeader({
  sessions,
  activeSession,
  activeTab,
  updateInfo,
  lanClient = null,
  lanRunning = false,
  onSelectSession,
  onRequestLockToggle,
  onRequestDeactivate,
  onOpenCreateSession,
  onOpenSettings,
}) {
  const isLanClient = Boolean(lanClient?.is_lan_client);
  const isSettingsActive = activeTab === "settings";
  const hasUpdate = !isLanClient && Boolean(updateInfo?.update_available);
  const isLanActive = isLanClient || Boolean(lanRunning);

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

  const settingsTooltip = hasUpdate
    ? `Pengaturan — Pembaruan v${updateInfo.latest_version} tersedia`
    : isLanClient
      ? "Pengaturan — Terhubung via Mode Browser LAN"
      : lanRunning
        ? "Pengaturan — Mode Akses LAN sedang aktif"
        : "Buka Pengaturan (Sesi, Konversi, LAN & Aplikasi)";

  return (
    <header className="relative z-40 w-full max-w-[1240px] px-4 pt-4 mx-auto shrink-0 sm:px-6 lg:px-8 xl:px-10">
      <div className="flex min-h-[60px] flex-wrap items-center justify-between gap-2 rounded-2xl border border-school-line bg-white px-3 py-2 sm:flex-nowrap sm:gap-3 sm:px-4">
        {/* Compact identity for tablet and phone; desktop identity lives in the sidebar. */}
        <div className="flex w-full min-w-0 items-center gap-2 sm:w-auto sm:gap-3 lg:hidden">
          <img
            src="/LOGO-ANTARTIKA.png"
            alt="Logo SMK Antartika 1 Sidoarjo"
            className="object-contain w-8 h-8 sm:w-10 sm:h-10 shrink-0"
          />
          <div className="flex flex-col min-w-0 leading-none">
            <span className="text-[12px] sm:text-[15px] font-extrabold tracking-[0.01em] text-school-navy uppercase truncate">
              CBT Rekap Nilai
            </span>
            <span className="mt-0.5 sm:mt-1 text-[9px] sm:text-[11px] font-bold tracking-[0.1em] sm:tracking-[0.12em] text-school-muted uppercase truncate">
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

        <div className="hidden min-w-0 items-center gap-2 text-sm lg:flex" aria-label="Lokasi saat ini">
          <span className="font-semibold text-school-muted">Ruang kerja</span>
          <ChevronRight className="h-4 w-4 shrink-0 text-school-muted/70" strokeWidth={2} />
          <span className="truncate font-extrabold text-school-navy">
            {{ upload: "Upload CBT", recap: "Rekap Nilai", export: "Ekspor Excel", settings: "Pengaturan" }[activeTab] || "CBT Rekap Nilai"}
          </span>
        </div>

        {/* Session controls */}
        <div className="flex w-full min-w-0 items-center gap-1.5 sm:w-auto sm:shrink-0 sm:gap-2">
          {/* 1. Active Session Switcher Pill */}
          <div className="relative min-w-0 flex-1 sm:flex-none" ref={dropdownRef}>
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              aria-expanded={menuOpen}
              className="inline-flex w-full min-w-0 items-center gap-1.5 sm:w-auto sm:gap-2 min-h-[40px] pl-3 pr-2.5 sm:pl-3.5 sm:pr-3 py-1.5 text-xs sm:text-sm font-extrabold rounded-xl border border-school-line bg-school-paper text-school-navy hover:border-school-navy/40 transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40"
            >
              <FolderKanban className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-school-navy shrink-0" strokeWidth={2.25} />
              <span className="min-w-0 flex-1 truncate sm:max-w-[220px] sm:flex-none">
                {activeSession ? activeSession.name : "Pilih Sesi"}
              </span>
              {activeSession?.is_locked && (
                <span
                  title="Sesi Selesai · Terkunci (Read-Only)"
                  className="grid w-4 h-4 sm:w-5 sm:h-5 rounded-full place-items-center bg-school-yellow text-school-navy shrink-0"
                >
                  <Lock className="w-2.5 h-2.5 sm:w-3 sm:h-3" strokeWidth={2.75} />
                </span>
              )}
              <ChevronDown
                className={`w-3.5 h-3.5 sm:w-4 sm:h-4 text-school-muted transition-transform duration-200 shrink-0 ${
                  menuOpen ? "rotate-180" : ""
                }`}
                strokeWidth={2.5}
              />
            </button>

            {menuOpen && (
              <div className="absolute right-0 mt-2 w-[min(20rem,calc(100vw-1.5rem))] rounded-2xl bg-white border border-school-line shadow-[0_24px_48px_-20px_rgba(11,27,51,0.32)] overflow-hidden z-50 animate-dialog-in">
                <div className="px-4 py-2.5 bg-school-paper border-b border-school-line flex items-center justify-between">
                  <span className="text-[11px] font-extrabold uppercase tracking-[0.08em] text-school-muted">
                    Pilih Sesi Ujian
                  </span>
                  <span className="text-[11px] font-bold text-school-muted tabular-nums">
                    {sessions.length} sesi
                  </span>
                </div>
                <div className="max-h-60 overflow-y-auto divide-y divide-school-line/60">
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
                      className="w-full min-h-[38px] inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-white border border-school-line text-school-navy hover:border-school-yellow hover:bg-school-yellow-tint/70 transition-colors"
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
                      className="w-full min-h-[38px] inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-white border border-school-line text-school-muted hover:text-school-navy hover:border-school-navy/40 transition-colors"
                    >
                      <PauseCircle className="w-3.5 h-3.5" strokeWidth={2.5} />
                      <span>Tutup Sesi Aktif</span>
                    </button>
                  )}
                  {onOpenSettings && (
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        onOpenSettings("sessions");
                      }}
                      className="w-full min-h-[38px] inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-white border border-school-line text-school-navy hover:border-school-navy/40 transition-colors"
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
                    className="w-full min-h-[38px] inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-extrabold rounded-full bg-school-navy text-white hover:bg-school-navy-2 transition-colors"
                  >
                    <Plus className="w-3.5 h-3.5 text-school-yellow" strokeWidth={3} />
                    <span>Buat Sesi Baru</span>
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* 2. Settings Gear Pill / Icon Button with Smart Corner Status Dot */}
          <button
            type="button"
            onClick={() => onOpenSettings?.()}
            aria-label="Pengaturan"
            aria-current={isSettingsActive ? "page" : undefined}
            title={settingsTooltip}
            className={`relative inline-flex items-center justify-center gap-2 w-10 h-10 rounded-xl border text-xs sm:text-sm font-extrabold transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40 shrink-0 lg:hidden ${
              isSettingsActive
                ? "bg-school-navy border-school-navy text-white"
                : "bg-school-paper border-school-line text-school-navy hover:border-school-navy/40"
            }`}
          >
            <Settings className="w-4 h-4 shrink-0" strokeWidth={2.25} />

            {/* Corner status indicator dot */}
            {hasUpdate ? (
              <span
                aria-label="Pembaruan tersedia"
                className="absolute -top-0.5 -right-0.5 flex w-3 h-3"
              >
                <span className="absolute inline-flex w-full h-full rounded-full opacity-75 animate-ping bg-school-yellow" />
                <span className="relative inline-flex w-3 h-3 rounded-full bg-school-yellow ring-2 ring-white" />
              </span>
            ) : isLanActive ? (
              <span
                aria-label="Akses LAN aktif"
                className="absolute -top-0.5 -right-0.5 inline-flex w-3 h-3 rounded-full bg-emerald-500 ring-2 ring-white"
              />
            ) : null}
          </button>
        </div>
      </div>
    </header>
  );
}
