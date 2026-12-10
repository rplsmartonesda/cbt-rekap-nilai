import { useEffect, useState } from "react";
import {
  FileSpreadsheet,
  Lock,
  Table2,
  UploadCloud,
} from "lucide-react";

const TABS = [
  { id: "upload", label: "Upload CBT", Icon: UploadCloud },
  { id: "recap", label: "Rekap Nilai", Icon: Table2 },
  { id: "export", label: "Export & Riwayat", Icon: FileSpreadsheet },
];

/**
 * Streamlined 3-tab sticky workflow navigation bar for Desktop & Tablet (`>= md`).
 * Hidden on mobile (`< md`), where MobileBottomNav takes over cleanly.
 */
export default function NavPillBar({
  activeTab,
  onChange,
  onOpenSettings,
  badges = {},
  disabled = false,
  activeSession = null,
}) {
  const [isSticky, setIsSticky] = useState(false);

  useEffect(() => {
    const onScroll = () => {
      setIsSticky(window.scrollY > 56);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <div
      className={`hidden md:block sticky top-0 z-30 w-full transition-all duration-200 shrink-0 ${
        isSticky
          ? "bg-school-paper/90 backdrop-blur-md border-b border-school-line/85 shadow-[0_10px_28px_-20px_rgba(11,27,51,0.32)] py-2.5"
          : "pt-3.5 pb-1 bg-transparent border-b border-transparent"
      }`}
    >
      <nav
        aria-label="Navigasi utama"
        className="w-full max-w-[1440px] px-4 mx-auto sm:px-6 flex items-center justify-between gap-3"
      >
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          {/* Compact emblem fades in cleanly once BrandHeader scrolls out of view */}
          {isSticky && (
            <button
              type="button"
              onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
              title="Kembali ke atas"
              className="grid w-10 h-10 rounded-full place-items-center bg-white border border-school-line shadow-sm hover:border-school-navy/40 transition-colors shrink-0 animate-view-enter"
            >
              <img
                src="/LOGO-ANTARTIKA.png"
                alt="SMK Antartika 1"
                className="w-6 h-6 object-contain"
              />
            </button>
          )}

          <div className="max-w-full overflow-x-auto no-scrollbar rounded-full">
            <div className="inline-flex flex-nowrap items-center gap-1 p-1.5 bg-white border rounded-full border-school-line shadow-[0_6px_18px_-14px_rgba(11,27,51,0.22)]">
              {TABS.map(({ id, label, Icon }) => {
                const isActive = activeTab === id;
                const isLocked = disabled;
                const badge = badges[id];
                return (
                  <button
                    key={id}
                    type="button"
                    disabled={isLocked}
                    aria-current={isActive ? "page" : undefined}
                    onClick={() => onChange(id)}
                    className={`inline-flex items-center gap-2 min-h-[40px] px-4 py-2 rounded-full text-sm font-extrabold whitespace-nowrap transition-colors duration-150 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40 ${
                      isActive
                        ? "bg-school-navy text-white"
                        : isLocked
                          ? "text-school-muted/45 cursor-not-allowed"
                          : "text-school-muted hover:text-school-navy hover:bg-school-paper"
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" strokeWidth={2.25} />
                    <span>{label}</span>
                    {badge !== undefined && badge !== null && badge !== 0 && (
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded-full font-extrabold tabular-nums ${
                          isActive
                            ? "bg-school-yellow text-school-navy"
                            : id === "upload"
                              ? "bg-school-yellow text-school-navy"
                              : "bg-school-paper text-school-muted"
                        }`}
                      >
                        {badge}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Compact active session indicator visible when scrolled */}
        {isSticky && activeSession && (
          <button
            type="button"
            onClick={() => {
              onOpenSettings?.("sessions");
              window.scrollTo({ top: 0, behavior: "smooth" });
            }}
            title="Sesi aktif — klik untuk kelola sesi"
            className="hidden lg:inline-flex items-center gap-2 px-3.5 py-2 rounded-full bg-white border border-school-line text-xs font-extrabold text-school-navy hover:border-school-navy/40 shadow-sm shrink-0 animate-view-enter"
          >
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                activeSession.is_locked ? "bg-school-yellow" : "bg-emerald-500"
              }`}
            />
            <span className="max-w-[180px] truncate">{activeSession.name}</span>
            {activeSession.is_locked && (
              <Lock className="w-3.5 h-3.5 text-amber-600 shrink-0" strokeWidth={2.5} />
            )}
          </button>
        )}
      </nav>
    </div>
  );
}
