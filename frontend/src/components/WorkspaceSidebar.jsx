import {
  FileSpreadsheet,
  LockKeyhole,
  Plus,
  Settings2,
  Table2,
  UploadCloud,
} from "lucide-react";

const WORKFLOW = [
  { id: "upload", label: "Upload CBT", detail: "Masukkan hasil ujian", Icon: UploadCloud },
  { id: "recap", label: "Rekap Nilai", detail: "Periksa dan koreksi", Icon: Table2 },
  { id: "export", label: "Ekspor Excel", detail: "Simpan hasil akhir", Icon: FileSpreadsheet },
];

export default function WorkspaceSidebar({
  activeTab,
  activeSession,
  badges,
  hasUpdate,
  onChange,
  onOpenCreateSession,
}) {
  return (
    <aside className="sticky top-0 hidden h-dvh w-[248px] shrink-0 flex-col border-r border-school-line bg-white px-4 py-5 lg:flex xl:w-[264px] xl:px-5">
      <div className="flex items-center gap-3 px-2">
        <img
          src="/LOGO-ANTARTIKA.png"
          alt="Logo SMK Antartika 1 Sidoarjo"
          className="h-10 w-10 shrink-0 object-contain"
        />
        <div className="min-w-0">
          <p className="truncate text-sm font-extrabold leading-tight text-school-navy">
            CBT Rekap Nilai
          </p>
          <p className="mt-0.5 truncate text-[11px] font-semibold text-school-muted">
            SMK Antartika 1 Sidoarjo
          </p>
        </div>
      </div>

      <nav aria-label="Alur kerja utama" className="mt-9 space-y-1">
        {WORKFLOW.map(({ id, label, detail, Icon }) => {
          const active = activeTab === id;
          const badge = badges[id];
          return (
            <button
              key={id}
              type="button"
              disabled={!activeSession}
              aria-current={active ? "page" : undefined}
              onClick={() => onChange(id)}
              className={`flex min-h-[56px] w-full items-center gap-3 rounded-xl px-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-school-yellow ${
                active
                  ? "bg-school-navy text-white"
                  : activeSession
                    ? "text-school-navy hover:bg-school-paper"
                    : "cursor-not-allowed text-school-muted/45"
              }`}
            >
              <Icon
                className={`h-[19px] w-[19px] shrink-0 ${active ? "text-school-yellow" : ""}`}
                strokeWidth={2.1}
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-extrabold">{label}</span>
                <span className={`mt-0.5 block truncate text-[11px] ${active ? "text-white/70" : "text-school-muted"}`}>
                  {detail}
                </span>
              </span>
              {badge !== undefined && badge !== null && badge !== 0 && (
                <span className={`shrink-0 rounded-md px-1.5 py-0.5 text-[10px] font-bold tabular-nums ${
                  active ? "bg-white/15 text-white" : "bg-school-paper text-school-muted"
                }`}>
                  {badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="mt-auto space-y-4 border-t border-school-line pt-4">
        <button
          type="button"
          onClick={() => onChange("settings")}
          aria-current={activeTab === "settings" ? "page" : undefined}
          className={`flex min-h-[44px] w-full items-center gap-3 rounded-xl px-3 text-left text-[13px] font-extrabold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-school-yellow ${
            activeTab === "settings"
              ? "bg-school-navy text-white"
              : "text-school-navy hover:bg-school-paper"
          }`}
        >
          <Settings2 className={`h-[19px] w-[19px] ${activeTab === "settings" ? "text-school-yellow" : ""}`} strokeWidth={2.1} />
          <span className="flex-1">Pengaturan</span>
          {hasUpdate && <span className="h-2.5 w-2.5 rounded-full bg-school-yellow" aria-label="Pembaruan tersedia" />}
        </button>

        {activeSession ? (
          <div className="rounded-xl bg-school-paper px-3 py-3">
            <p className="text-[11px] font-semibold text-school-muted">Sesi aktif</p>
            <p className="mt-1 break-words text-[13px] font-extrabold leading-snug text-school-navy">
              {activeSession.name}
            </p>
            <p className="mt-2 flex items-center gap-1.5 text-[11px] font-semibold text-school-muted">
              {activeSession.is_locked && <LockKeyhole className="h-3.5 w-3.5" strokeWidth={2.2} />}
              {activeSession.is_locked ? "Terkunci · dapat dilihat" : `${activeSession.student_count || 0} siswa`}
            </p>
          </div>
        ) : (
          <button
            type="button"
            onClick={onOpenCreateSession}
            className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl bg-school-yellow px-3 text-xs font-extrabold text-school-navy transition-colors hover:bg-school-yellow-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-school-navy"
          >
            <Plus className="h-4 w-4" strokeWidth={2.4} />
            Buat sesi pertama
          </button>
        )}
      </div>
    </aside>
  );
}
