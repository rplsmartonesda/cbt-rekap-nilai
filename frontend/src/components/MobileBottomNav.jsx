import {
  FileSpreadsheet,
  Settings,
  Table2,
  UploadCloud,
} from "lucide-react";

const ITEMS = [
  { id: "upload", label: "Upload", Icon: UploadCloud },
  { id: "recap", label: "Rekap", Icon: Table2 },
  { id: "export", label: "Ekspor", Icon: FileSpreadsheet },
  { id: "settings", label: "Atur", Icon: Settings },
];

/**
 * Thumb-friendly mobile bottom navigation bar (`< md` only) with safe-area support
 * and matching notification dots for staged uploads, LAN status, and updates.
 */
export default function MobileBottomNav({
  activeTab,
  onChange,
  disabled = false,
  uploadDraftCount = 0,
  hasUpdate = false,
  isLanActive = false,
}) {
  return (
    <nav
      aria-label="Navigasi mobile"
      className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-white/95 backdrop-blur-md border-t border-school-line shadow-[0_-8px_28px_-14px_rgba(11,27,51,0.22)] pb-[env(safe-area-inset-bottom)]"
    >
      <div className="grid grid-cols-4 max-w-lg mx-auto px-1">
        {ITEMS.map(({ id, label, Icon }) => {
          const isActive = activeTab === id;
          const isDisabled = disabled && id !== "settings";
          return (
            <button
              key={id}
              type="button"
              disabled={isDisabled}
              aria-current={isActive ? "page" : undefined}
              onClick={() => onChange(id)}
              className={`relative flex flex-col items-center justify-center gap-1 min-h-[58px] py-1.5 px-1 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-school-yellow ${
                isActive
                  ? "text-school-navy"
                  : isDisabled
                    ? "text-school-muted/40 cursor-not-allowed"
                    : "text-school-muted active:text-school-navy"
              }`}
            >
              <span
                className={`relative grid place-items-center w-11 h-7 rounded-full transition-colors ${
                  isActive ? "bg-school-navy text-school-yellow" : "bg-transparent"
                }`}
              >
                <Icon className="w-[18px] h-[18px]" strokeWidth={2.25} />

                {/* Upload draft dot */}
                {id === "upload" && uploadDraftCount > 0 && (
                  <span
                    aria-label={`${uploadDraftCount} draft`}
                    className="absolute -top-0.5 right-0.5 min-w-[16px] h-4 px-1 rounded-full bg-school-yellow text-school-navy text-[9px] font-extrabold grid place-items-center ring-2 ring-white tabular-nums"
                  >
                    {uploadDraftCount}
                  </span>
                )}

                {/* Settings indicator dot (update yellow pulsing > LAN emerald) */}
                {id === "settings" && hasUpdate && (
                  <span
                    aria-label="Pembaruan tersedia"
                    className="absolute -top-0.5 right-1 flex w-2.5 h-2.5"
                  >
                    <span className="absolute inline-flex w-full h-full rounded-full opacity-75 animate-ping bg-school-yellow" />
                    <span className="relative inline-flex w-2.5 h-2.5 rounded-full bg-school-yellow ring-2 ring-white" />
                  </span>
                )}
                {id === "settings" && !hasUpdate && isLanActive && (
                  <span
                    aria-label="Akses LAN aktif"
                    className="absolute -top-0.5 right-1 inline-flex w-2.5 h-2.5 rounded-full bg-emerald-500 ring-2 ring-white"
                  />
                )}
              </span>

              <span className={`text-[11px] leading-none ${isActive ? "font-extrabold" : "font-bold"}`}>
                {label}
              </span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
