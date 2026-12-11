import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  FileSpreadsheet,
  FolderOpen,
  History,
  RotateCcw,
  SlidersHorizontal,
} from "lucide-react";
import PrimaryPill from "../components/PrimaryPill";
import ConfirmModal from "../components/ConfirmModal";
import LockedBanner from "../components/LockedBanner";
import {
  exportSessionExcel,
  listExportHistory,
  listImportBatches,
  listSnapshots,
  restoreSnapshot,
  revealExportedFile,
} from "../lib/api";
import { formatJakartaFull, formatJakartaRelative } from "../lib/time";

const GRADES = ["X", "XI", "XII"];

const EXPORT_MODE_META = {
  CONVERTED: {
    label: "Konversi",
    cls: "bg-school-yellow-tint text-school-navy border border-school-yellow/70",
  },
  REAL: {
    label: "Real",
    cls: "bg-school-paper text-school-navy border border-school-line",
  },
  BOTH: {
    label: "Konversi + Real",
    cls: "bg-school-navy text-school-yellow",
  },
  TU_ONLY: {
    label: "Rekap TU",
    cls: "bg-rose-50 text-rose-800 border border-rose-200",
  },
};

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function ExportHistoryPage({
  activeSession,
  displayPrefs = null,
  isActive = true,
  dataVersion = 0,
  onRefreshAll,
  onUnlockSession,
  onGoToConversion,
  onGoToDisplaySettings,
  onNotify,
}) {
  const isLocked = Boolean(activeSession?.is_locked);
  const [exportMode, setExportMode] = useState("CONVERTED"); // CONVERTED | REAL | BOTH
  const [selectedGrades, setSelectedGrades] = useState(["X", "XI", "XII"]);
  const [highlightTu, setHighlightTu] = useState(true);
  const [highlightEmpty, setHighlightEmpty] = useState(
    Boolean(displayPrefs?.highlight_empty_cells),
  );
  const emptyCellColor = displayPrefs?.empty_cell_color || "#F1F5F9";
  const [exporting, setExporting] = useState(null);

  useEffect(() => {
    setHighlightEmpty(Boolean(displayPrefs?.highlight_empty_cells));
  }, [displayPrefs?.highlight_empty_cells]);
  const [lastExport, setLastExport] = useState(null);

  const [batches, setBatches] = useState([]);
  const [exportLogs, setExportLogs] = useState([]);
  const lastGradesExport = exportLogs.find((entry) => entry.export_mode !== "TU_ONLY");
  const [hasNewerChanges, setHasNewerChanges] = useState(false);
  const [snapshots, setSnapshots] = useState([]);
  const [historyTab, setHistoryTab] = useState("import"); // "import" | "export"
  const [expandedBatchId, setExpandedBatchId] = useState(null);

  const [restoreTarget, setRestoreTarget] = useState(null);
  const [restoring, setRestoring] = useState(false);

  // Live ticker every 30s only while visible so "Barusan" -> "1 menit yang lalu" stays fresh
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    if (!isActive) return;
    setNowMs(Date.now());
    const timer = setInterval(() => setNowMs(Date.now()), 30000);
    return () => clearInterval(timer);
  }, [isActive]);

  useEffect(() => {
    setLastExport(null);
    setExpandedBatchId(null);
    setRestoreTarget(null);
  }, [activeSession?.id]);

  const loadHistory = useCallback(async () => {
    if (!activeSession) {
      setBatches([]);
      setExportLogs([]);
      setHasNewerChanges(false);
      setSnapshots([]);
      return;
    }
    try {
      const [b, s, expRes] = await Promise.all([
        listImportBatches(activeSession.id),
        listSnapshots(activeSession.id),
        listExportHistory(activeSession.id),
      ]);
      setBatches(b);
      setSnapshots(s);
      setExportLogs(expRes?.exports || []);
      setHasNewerChanges(Boolean(expRes?.has_newer_changes));
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal memuat riwayat", message: err.message });
    }
  }, [activeSession?.id, onNotify]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!isActive) return;
    loadHistory();
  }, [isActive, dataVersion, loadHistory]);

  const toggleGrade = (g) => {
    setSelectedGrades((prev) => {
      if (prev.includes(g)) {
        return prev.length > 1 ? prev.filter((x) => x !== g) : prev;
      }
      return GRADES.filter((x) => x === g || prev.includes(x));
    });
  };

  const handleExport = async (mode) => {
    if (!activeSession || exporting) return;
    setExporting(mode);
    try {
      const suffix =
        mode === "REAL" ? " (REAL)" : mode === "BOTH" ? " (KONVERSI & REAL)" : "";
      const cleanName = activeSession.name.trim();
      const prefix = /^daftar\s+nilai\b/i.test(cleanName) ? "" : "DAFTAR NILAI ";
      const tuOnly = mode === "TU_ONLY";
      const sessionLabel = cleanName.replace(/^(?:DAFTAR|REKAP)\s+NILAI(?:\s+TU)?\s+/i, "");
      const suggestedName = tuOnly
        ? `REKAP NILAI TU ${sessionLabel}.xlsx`
        : `${prefix}${cleanName}${suffix}.xlsx`;

      const res = await exportSessionExcel(activeSession.id, {
        export_mode: mode,
        grades: selectedGrades,
        highlight_tu: highlightTu,
        highlight_empty_cells: highlightEmpty,
        empty_cell_color: highlightEmpty ? emptyCellColor : undefined,
        suggestedName,
      });

      if (res.cancelled) {
        return;
      }

      setLastExport(res);
      setHistoryTab("export");
      onNotify({
        tone: "success",
        title: tuOnly ? "File Rekap TU siap" : "File Excel .xlsx siap!",
        message:
          res.mode === "desktop"
            ? `Disimpan ke ${res.saved_path}`
            : `Mengunduh ${res.filename} (${res.sheet_names?.length || selectedGrades.length} sheet).`,
        action:
          res.mode === "desktop" && res.saved_path
            ? {
                label: "Buka Folder File",
                onClick: () => revealExportedFile(res.saved_path),
              }
            : null,
      });
      await loadHistory();
    } catch (err) {
      onNotify({ tone: "error", title: "Export Excel gagal", message: err.message });
    } finally {
      setExporting(null);
    }
  };

  const handleConfirmRestore = async () => {
    if (!restoreTarget || !activeSession) return;
    setRestoring(true);
    try {
      const res = await restoreSnapshot(activeSession.id, restoreTarget.id, {
        create_safety_snapshot: true,
        restore_conversion_rules: false,
      });
      setRestoreTarget(null);
      onNotify({
        tone: "success",
        title: "Snapshot berhasil dipulihkan (Undo)",
        message: `${res.students_restored} siswa & ${res.scores_restored} nilai dipulihkan. Safety snapshot #${res.safety_snapshot_id} otomatis dibuat untuk Redo.`,
      });
      await onRefreshAll(activeSession.id);
      await loadHistory();
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal memulihkan snapshot", message: err.message });
    } finally {
      setRestoring(false);
    }
  };

  const handleRevealHistoryFile = async (savedPath) => {
    if (!savedPath) return;
    const ok = await revealExportedFile(savedPath);
    if (!ok) {
      onNotify({
        tone: "warning",
        title: "File tidak ditemukan",
        message: "File Excel tersebut kemungkinan sudah dipindahkan atau dihapus dari lokasinya.",
      });
      await loadHistory();
    }
  };

  if (!activeSession) {
    return (
      <div className="p-8 bg-white border rounded-2xl border-school-line text-center">
        <p className="text-base font-extrabold text-school-navy">Belum ada sesi ujian aktif.</p>
        <p className="mt-1 text-sm text-school-muted">
          Pilih atau buat sesi di Pengaturan → Sesi, Master &amp; Mapel terlebih dahulu.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6 animate-view-enter">
      <section>
        <h1 className="text-[clamp(1.6rem,2.6vw,2.15rem)] font-extrabold leading-tight tracking-[-0.03em] text-school-navy">
          Ekspor Excel
        </h1>
        <p className="mt-1.5 max-w-[66ch] text-sm leading-relaxed text-school-muted">
          Pilih jenis nilai dan tingkat kelas, lalu simpan file .xlsx. Riwayat dan pemulihan ada di bawahnya.
        </p>
      </section>

      <LockedBanner
        session={activeSession}
        onUnlock={onUnlockSession}
        detail="Export Excel (.xlsx) dan inspeksi riwayat audit tetap aktif 100%. Tombol Pulihkan (Undo) dinonaktifkan sementara sesi terkunci."
      />

      {/* Export options */}
      <div className="relative">
        <section className="relative rounded-2xl bg-school-navy text-white p-5 sm:p-7 space-y-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-3.5 min-w-0">
              <span className="grid w-11 h-11 rounded-2xl place-items-center bg-school-yellow text-school-navy shrink-0">
                <FileSpreadsheet className="w-5 h-5" strokeWidth={2.5} />
              </span>
              <div className="min-w-0">
                <h2 className="text-lg sm:text-xl font-extrabold leading-tight break-words">
                  Export Rekap Nilai — {activeSession.name}
                </h2>
                <p className="mt-1 text-xs sm:text-sm text-white/75">
                  Pilih versi nilai dan tingkat kelas yang ingin dimasukkan ke dalam 1 file Excel.
                </p>
              </div>
            </div>

            {onGoToConversion && (
              <button
                type="button"
                onClick={onGoToConversion}
                className="self-start inline-flex items-center gap-1.5 px-3.5 py-2 min-h-[38px] rounded-full text-xs font-extrabold bg-white/10 hover:bg-white/20 text-school-yellow border border-school-yellow/40 transition-colors shrink-0"
              >
                <SlidersHorizontal className="w-3.5 h-3.5" strokeWidth={2.4} />
                <span>Atur Konversi</span>
                <ArrowRight className="w-3.5 h-3.5" strokeWidth={2.5} />
              </button>
            )}
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            {[
              ["CONVERTED", "Nilai Konversi", "Satu sheet nilai konversi per tingkat"],
              ["REAL", "Nilai Real", "Satu sheet nilai asli CBT per tingkat"],
              ["BOTH", "Keduanya (Konversi + Real)", "Dua sheet nilai per tingkat"],
            ].map(([mode, title, desc]) => {
              const active = exportMode === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setExportMode(mode)}
                  className={`p-4 text-left rounded-2xl border-2 transition-colors ${
                    active
                      ? "bg-school-yellow text-school-navy border-school-yellow"
                      : "bg-school-navy-2 text-white border-white/15 hover:border-white/40"
                  }`}
                >
                  <p className="text-sm font-extrabold">{title}</p>
                  <p className={`mt-1 text-xs ${active ? "text-school-navy/80 font-bold" : "text-white/70"}`}>
                    {desc}
                  </p>
                </button>
              );
            })}
          </div>

          <div className="flex flex-col gap-5 pt-4 border-t border-white/15 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-wrap items-center gap-3 sm:gap-4 text-xs sm:text-sm font-bold">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-white/65 uppercase text-[11px] tracking-[0.06em]">Tingkat</span>
                {GRADES.map((g) => {
                  const checked = selectedGrades.includes(g);
                  return (
                    <button
                      key={g}
                      type="button"
                      onClick={() => toggleGrade(g)}
                      className={`px-3 py-1.5 min-h-[36px] rounded-full text-xs font-extrabold border transition-colors ${
                        checked
                          ? "bg-white text-school-navy border-white"
                          : "bg-transparent text-white/60 border-white/25 hover:border-white/50"
                      }`}
                    >
                      KELAS {g}
                    </button>
                  );
                })}
              </div>

              <label className="inline-flex items-center gap-2 cursor-pointer text-white/90 min-h-[36px]">
                <input
                  type="checkbox"
                  checked={highlightTu}
                  onChange={(e) => setHighlightTu(e.target.checked)}
                  className="w-4 h-4 accent-school-yellow rounded"
                />
                <span>Tandai sel TU</span>
              </label>

              <div className="inline-flex items-center gap-2 min-h-[36px]">
                <label className="inline-flex items-center gap-2 cursor-pointer text-white/90">
                  <input
                    type="checkbox"
                    checked={highlightEmpty}
                    onChange={(e) => setHighlightEmpty(e.target.checked)}
                    className="w-4 h-4 accent-school-yellow rounded"
                  />
                  <span>Ganti warna sel kosong</span>
                </label>
                <span
                  title={`Warna sel kosong: ${emptyCellColor}`}
                  className="w-4 h-4 rounded border border-white/40 shrink-0"
                  style={{ backgroundColor: emptyCellColor }}
                />
                {onGoToDisplaySettings && (
                  <button
                    type="button"
                    onClick={onGoToDisplaySettings}
                    className="text-[11px] font-extrabold text-school-yellow underline underline-offset-2 hover:text-white"
                  >
                    Ubah warna
                  </button>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <PrimaryPill
                type="button"
                icon={Download}
                loading={Boolean(exporting && exporting !== "TU_ONLY")}
                disabled={Boolean(exporting)}
                onClick={() => handleExport(exportMode)}
                className="w-full sm:w-auto justify-center min-h-[44px] shrink-0"
              >
                {exporting && exporting !== "TU_ONLY" ? "Membuat Excel..." : "Export Excel (.xlsx)"}
              </PrimaryPill>
              <button
                type="button"
                disabled={Boolean(exporting)}
                onClick={() => handleExport("TU_ONLY")}
                className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-full border border-white/30 px-4 text-xs font-extrabold text-white hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-school-yellow disabled:opacity-45 sm:w-auto"
              >
                <Download className="h-4 w-4" />
                {exporting === "TU_ONLY" ? "Membuat Rekap TU..." : "Export TU Saja"}
              </button>
            </div>
          </div>

          <p className="text-xs text-white/75">
            Rekap TU ikut setiap ekspor. Sinkronisasi TU ikut jika file ketidakhadiran sudah diunggah.
          </p>

          {hasNewerChanges && lastGradesExport && (
            <div className="flex items-start gap-2.5 px-4 py-3 rounded-2xl bg-school-yellow/15 border border-school-yellow/45 text-school-yellow-tint text-xs sm:text-sm font-semibold">
              <AlertTriangle className="w-4 h-4 text-school-yellow mt-0.5 shrink-0" strokeWidth={2.5} />
              <span>
                Ada perubahan data sesi sejak ekspor nilai terakhir (
                <strong className="text-school-yellow">
                  {formatJakartaRelative(lastGradesExport.created_at, nowMs)}
                </strong>
                ). Disarankan export ulang agar file Excel Anda memuat data terbaru.
              </span>
            </div>
          )}

          {lastExport && (
            <div
              title={lastExport.saved_path || lastExport.filename}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-2xl bg-emerald-400/15 border border-emerald-400/30 text-emerald-100 text-xs sm:text-sm font-semibold"
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <CheckCircle2 className="w-4 h-4 text-emerald-300 shrink-0" strokeWidth={2.5} />
                <div className="min-w-0">
                  <p className="truncate">
                    Terakhir di-export: <strong className="font-mono">{lastExport.filename}</strong> (
                    {formatBytes(lastExport.bytes_written)})
                  </p>
                  {lastExport.saved_path && (
                    <p className="text-[11px] text-emerald-100/75 font-mono truncate">
                      {lastExport.saved_path}
                    </p>
                  )}
                </div>
              </div>
              {lastExport.mode === "desktop" && lastExport.saved_path && (
                <button
                  type="button"
                  onClick={() => revealExportedFile(lastExport.saved_path)}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-school-yellow text-school-navy text-xs font-extrabold hover:bg-school-yellow-hover shrink-0"
                >
                  <FolderOpen className="w-3.5 h-3.5" strokeWidth={2.5} />
                  <span>Buka Folder File</span>
                </button>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Audit Log & Snapshots Grid */}
      <div className="grid gap-6 lg:grid-cols-12 items-start">
        {/* Audit Log Batches & Export History */}
        <section className="lg:col-span-7 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-base font-extrabold text-school-navy flex items-center gap-2">
              <History className="w-4 h-4" strokeWidth={2.5} />
              <span>Riwayat &amp; Audit Log</span>
            </h2>

            <div className="inline-flex p-1 rounded-full bg-school-paper border border-school-line">
              {[
                ["import", "Import", batches.length],
                ["export", "Export", exportLogs.length],
              ].map(([key, lbl, count]) => {
                const active = historyTab === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setHistoryTab(key)}
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-extrabold transition-colors ${
                      active
                        ? "bg-school-navy text-white"
                        : "text-school-muted hover:text-school-navy"
                    }`}
                  >
                    <span>{lbl}</span>
                    <span
                      className={`px-1.5 py-0.2 rounded-full text-[10px] font-extrabold tabular-nums ${
                        active
                          ? "bg-school-yellow text-school-navy"
                          : "bg-white text-school-muted border border-school-line"
                      }`}
                    >
                      {count}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {historyTab === "import" ? (
            batches.length === 0 ? (
              <p className="p-5 rounded-xl bg-school-paper text-sm text-school-muted">
                Belum ada riwayat upload CBT atau import Master pada sesi ini.
              </p>
            ) : (
              <ul className="space-y-3">
                {batches.map((b) => {
                  const isOpen = expandedBatchId === b.id;
                  return (
                    <li key={b.id} className="border border-school-line rounded-xl overflow-hidden">
                      <button
                        type="button"
                        onClick={() => setExpandedBatchId(isOpen ? null : b.id)}
                        className="w-full px-4 py-3.5 text-left bg-white hover:bg-school-paper/50 flex items-center justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-extrabold text-school-navy">
                              Batch #{b.id}
                            </span>
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold ${
                                b.batch_type === "CBT_XLS"
                                  ? "bg-school-navy text-school-yellow"
                                  : "bg-school-yellow-tint text-school-navy"
                              }`}
                            >
                              {b.batch_type === "CBT_XLS" ? "CBT .xls" : "Master .xlsx"}
                            </span>
                            <span
                              title={formatJakartaFull(b.created_at, { withSeconds: true })}
                              className="text-xs text-school-muted tabular-nums flex items-center gap-1"
                            >
                              <Clock className="w-3 h-3" />
                              {formatJakartaRelative(b.created_at, nowMs)}
                            </span>
                          </div>
                          <p className="mt-1 text-xs font-semibold text-school-muted tabular-nums">
                            {b.file_count} file · {b.matched_count} cocok ·{" "}
                            <strong className="text-emerald-700">{b.updated_followup} susulan</strong> ·{" "}
                            {b.preserved_count} dipertahankan · {b.new_tu_count} TU
                          </p>
                        </div>
                        {isOpen ? (
                          <ChevronUp className="w-4 h-4 text-school-muted shrink-0" />
                        ) : (
                          <ChevronDown className="w-4 h-4 text-school-muted shrink-0" />
                        )}
                      </button>

                      {isOpen && (
                        <div className="px-4 py-3 bg-school-paper border-t border-school-line space-y-2 text-xs">
                          {b.files.map((f) => (
                            <div
                              key={f.id}
                              className="p-2.5 rounded-lg bg-white border border-school-line flex flex-wrap items-center justify-between gap-2"
                            >
                              <div className="min-w-0">
                                <p className="font-mono font-bold text-school-navy truncate">
                                  {f.filename}
                                </p>
                                <p className="text-[11px] text-school-muted">
                                  KELAS {f.detected_grade || "?"} ·{" "}
                                  {f.summary?.mapped_subject_name || f.detected_subject || f.summary?.sheet_name || "—"}
                                </p>
                              </div>
                              {f.summary?.total_rows !== undefined && (
                                <span className="font-mono text-[11px] font-bold text-school-muted tabular-nums">
                                  {f.summary.total_rows} baris · +{f.summary.updated_followup || 0} susulan
                                </span>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )
          ) : exportLogs.length === 0 ? (
            <p className="p-5 rounded-xl bg-school-paper text-sm text-school-muted">
              Belum ada riwayat export <code className="font-mono text-xs">.xlsx</code> pada sesi ini. Klik{" "}
              <strong className="text-school-navy">Export Excel (.xlsx)</strong> di atas untuk menyimpan file pertama.
            </p>
          ) : (
            <ul className="space-y-2.5 max-h-[28rem] overflow-y-auto pr-1">
              {exportLogs.map((exp, idx) => {
                const meta = EXPORT_MODE_META[exp.export_mode] || EXPORT_MODE_META.CONVERTED;
                return (
                  <li
                    key={exp.id}
                    className={`p-3.5 rounded-xl border transition-colors ${
                      idx === 0
                        ? "bg-school-yellow-tint/45 border-school-yellow/80"
                        : "bg-school-paper/50 border-school-line"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold ${meta.cls}`}>
                            {meta.label}
                          </span>
                          {idx === 0 && (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-emerald-50 border border-emerald-200 text-emerald-800">
                              Terbaru
                            </span>
                          )}
                          <span
                            title={formatJakartaFull(exp.created_at, { withSeconds: true })}
                            className="text-xs text-school-muted tabular-nums inline-flex items-center gap-1"
                          >
                            <Clock className="w-3 h-3" />
                            {formatJakartaRelative(exp.created_at, nowMs)}
                          </span>
                        </div>
                        <p className="mt-1.5 text-xs sm:text-[13px] font-mono font-bold text-school-navy break-all">
                          {exp.filename}
                        </p>
                        <p className="mt-0.5 text-[11px] font-semibold text-school-muted tabular-nums">
                          {exp.sheet_names.length} sheet ({exp.sheet_names.join(", ")}) ·{" "}
                          <span className="font-mono">{formatBytes(exp.bytes_size)}</span>
                        </p>
                        {exp.saved_path && (
                          <p
                            title={exp.saved_path}
                            className="mt-0.5 text-[11px] font-mono text-school-muted/85 truncate"
                          >
                            {exp.saved_path}
                          </p>
                        )}
                      </div>

                      {exp.saved_path && (
                        <div className="shrink-0">
                          {exp.file_exists === false ? (
                            <span
                              title="File tidak lagi ada di lokasi penyimpanan semula"
                              className="inline-flex items-center px-2.5 py-1 rounded-full bg-school-paper border border-school-line text-[11px] font-bold text-school-muted"
                            >
                              File dipindah/dihapus
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => handleRevealHistoryFile(exp.saved_path)}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-extrabold bg-white border-2 border-school-line text-school-navy hover:border-school-navy transition-colors"
                            >
                              <FolderOpen className="w-3.5 h-3.5" strokeWidth={2.5} />
                              <span>Buka Folder</span>
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Snapshots / Undo */}
        <section className="lg:col-span-5 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-4">
          <div>
            <h2 className="text-base font-extrabold text-school-navy flex items-center gap-2">
              <RotateCcw className="w-4 h-4" strokeWidth={2.5} />
              Snapshot & Undo ({snapshots.length})
            </h2>
            <p className="mt-0.5 text-xs text-school-muted">
              Otomatis tersimpan sebelum setiap merge. Aturan konversi & riwayat audit tetap terjaga saat Undo.
            </p>
          </div>

          {snapshots.length === 0 ? (
            <p className="p-5 rounded-xl bg-school-paper text-sm text-school-muted">
              Belum ada snapshot. Snapshot dibuat otomatis saat Anda melakukan merge nilai.
            </p>
          ) : (
            <ul className="space-y-2.5 max-h-[28rem] overflow-y-auto pr-1">
              {snapshots.map((snap) => (
                <li
                  key={snap.id}
                  className="p-3.5 rounded-xl border border-school-line bg-school-paper/50 flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <p className="text-xs font-extrabold text-school-navy truncate">
                      #{snap.id} · {snap.label}
                    </p>
                    <p
                      title={formatJakartaFull(snap.created_at, { withSeconds: true })}
                      className="mt-0.5 text-[11px] text-school-muted tabular-nums"
                    >
                      <span>{formatJakartaRelative(snap.created_at, nowMs)}</span>
                      <span className="mx-1.5">·</span>
                      <span className="font-mono">{formatBytes(snap.payload_bytes)}</span>
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={isLocked}
                    onClick={() => !isLocked && setRestoreTarget(snap)}
                    title={
                      isLocked
                        ? "Buka kunci sesi terlebih dahulu untuk memulihkan snapshot"
                        : "Pulihkan kondisi data sebelum batch ini"
                    }
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-extrabold bg-white border-2 border-school-line text-school-navy hover:border-school-navy disabled:opacity-40 disabled:cursor-not-allowed transition-colors shrink-0"
                  >
                    <RotateCcw className="w-3.5 h-3.5" strokeWidth={2.5} />
                    <span>Pulihkan</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <ConfirmModal
        open={Boolean(restoreTarget)}
        title={`Pulihkan Snapshot #${restoreTarget?.id || ""}?`}
        description={restoreTarget?.label}
        consequences={[
          "Data siswa, mapel, dan nilai pada sesi ini kembali ke kondisi saat snapshot dibuat",
          "Safety snapshot otomatis dibuat terlebih dahulu agar aksi Undo ini bisa dibatalkan (Redo)",
          "Aturan konversi yang masih valid & riwayat audit log tetap aman tidak terhapus",
        ]}
        confirmLabel="Pulihkan (Undo)"
        tone="warning"
        busy={restoring}
        onClose={() => setRestoreTarget(null)}
        onConfirm={handleConfirmRestore}
      />
    </div>
  );
}
