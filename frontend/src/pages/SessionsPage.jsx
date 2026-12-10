import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Check,
  FileSpreadsheet,
  FolderKanban,
  FolderPlus,
  Link2,
  Lock,
  Pencil,
  Plus,
  Trash2,
  Unlock,
  Upload,
  X,
} from "lucide-react";
import Highlight from "../components/Highlight";
import PrimaryPill from "../components/PrimaryPill";
import ConfirmModal from "../components/ConfirmModal";
import LockedBanner from "../components/LockedBanner";
import {
  activateSession,
  commitMasterUpload,
  deleteAlias,
  deleteSession,
  listAliases,
  listSubjects,
  previewMasterUpload,
  renameSubject,
  reorderSubjects,
} from "../lib/api";

const GRADES = ["X", "XI", "XII"];

export default function SessionsPage({
  sessions,
  activeSession,
  overview,
  isActive = true,
  dataVersion = 0,
  embedded = false,
  onRefreshAll,
  onOpenCreateSession,
  onRequestLockToggle,
  onNotify,
  onGoToTab,
}) {
  const isLocked = Boolean(activeSession?.is_locked);

  // Delete session modal
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);

  // Master .xlsx import state
  const masterInputRef = useRef(null);
  const masterDragCounter = useRef(0);
  const [isDraggingMaster, setIsDraggingMaster] = useState(false);
  const [masterPreview, setMasterPreview] = useState(null);
  const [masterLoading, setMasterLoading] = useState(false);
  const [includeMasterScores, setIncludeMasterScores] = useState(false);
  const [masterCommitting, setMasterCommitting] = useState(false);

  // Subjects & Aliases management
  const [subjectGrade, setSubjectGrade] = useState("X");
  const [subjects, setSubjects] = useState([]);
  const [aliases, setAliases] = useState([]);
  const [editingSubjectId, setEditingSubjectId] = useState(null);
  const [editingSubjectName, setEditingSubjectName] = useState("");
  const [subjectBusy, setSubjectBusy] = useState(false);

  const loadSubjectsAndAliases = useCallback(async () => {
    if (!activeSession) {
      setSubjects([]);
      setAliases([]);
      return;
    }
    try {
      const [subjs, als] = await Promise.all([
        listSubjects(activeSession.id, subjectGrade),
        listAliases(activeSession.id),
      ]);
      setSubjects(subjs);
      setAliases(als);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal memuat mapel", message: err.message });
    }
  }, [activeSession?.id, subjectGrade, onNotify]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!isActive) return;
    loadSubjectsAndAliases();
  }, [isActive, dataVersion, loadSubjectsAndAliases]);

  // Reset master preview when switching sessions
  useEffect(() => {
    setMasterPreview(null);
    setIncludeMasterScores(false);
  }, [activeSession?.id]);

  const handleActivate = async (sid) => {
    try {
      await activateSession(sid);
      await onRefreshAll(sid);
      onNotify({ tone: "info", title: "Sesi aktif diganti" });
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal mengganti sesi", message: err.message });
    }
  };

  const handleConfirmDeleteSession = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await deleteSession(deleteTarget.id);
      onNotify({
        tone: "success",
        title: "Sesi dihapus",
        message: `Sesi "${deleteTarget.name}" telah dihapus dari database lokal.`,
      });
      setDeleteTarget(null);
      await onRefreshAll();
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal menghapus sesi", message: err.message });
    } finally {
      setDeleting(false);
    }
  };

  const processMasterFile = async (file) => {
    if (!file || !activeSession) return;
    if (!file.name.toLowerCase().endsWith(".xlsx")) {
      onNotify({
        tone: "warning",
        title: "Format file tidak sesuai",
        message: "Seret atau pilih file Master Excel berformat .xlsx.",
      });
      return;
    }
    setMasterLoading(true);
    setMasterPreview(null);
    try {
      const prev = await previewMasterUpload(activeSession.id, file);
      setMasterPreview(prev);
      setIncludeMasterScores(false);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal membaca Master .xlsx", message: err.message });
    } finally {
      setMasterLoading(false);
    }
  };

  const handleSelectMasterFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    await processMasterFile(file);
  };

  const handleMasterDragEnter = (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (!activeSession || masterLoading) return;
    masterDragCounter.current += 1;
    setIsDraggingMaster(true);
  };

  const handleMasterDragOver = (e) => {
    e.preventDefault();
    e.stopPropagation();
  };

  const handleMasterDragLeave = (e) => {
    e.preventDefault();
    e.stopPropagation();
    masterDragCounter.current = Math.max(0, masterDragCounter.current - 1);
    if (masterDragCounter.current === 0) {
      setIsDraggingMaster(false);
    }
  };

  const handleMasterDrop = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    masterDragCounter.current = 0;
    setIsDraggingMaster(false);
    if (!activeSession || masterLoading) return;
    const dropped = e.dataTransfer?.files?.[0];
    if (dropped) {
      await processMasterFile(dropped);
    }
  };

  const handleCommitMaster = async () => {
    if (!masterPreview || !activeSession) return;
    setMasterCommitting(true);
    try {
      const res = await commitMasterUpload(activeSession.id, {
        preview_token: masterPreview.preview_token,
        include_scores: includeMasterScores,
      });
      setMasterPreview(null);
      onNotify({
        tone: "success",
        title: "Master .xlsx berhasil di-import",
        message: `${res.students_imported} siswa & ${res.subjects_imported} mapel tersimpan${
          includeMasterScores ? ` (${res.scores_imported} nilai master di-bypass).` : "."
        }`,
      });
      await onRefreshAll(activeSession.id);
      await loadSubjectsAndAliases();
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal import Master", message: err.message });
    } finally {
      setMasterCommitting(false);
    }
  };

  const handleMoveSubject = async (index, direction) => {
    if (!activeSession || subjectBusy) return;
    const targetIdx = index + direction;
    if (targetIdx < 0 || targetIdx >= subjects.length) return;
    const nextOrder = [...subjects];
    const [moved] = nextOrder.splice(index, 1);
    nextOrder.splice(targetIdx, 0, moved);
    setSubjects(nextOrder);
    setSubjectBusy(true);
    try {
      await reorderSubjects(
        activeSession.id,
        subjectGrade,
        nextOrder.map((s) => s.id),
      );
      onNotify({ tone: "success", title: "Urutan kolom mapel diperbarui" });
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal mengubah urutan", message: err.message });
      await loadSubjectsAndAliases();
    } finally {
      setSubjectBusy(false);
    }
  };

  const handleSaveRename = async (subjId) => {
    if (!activeSession || !editingSubjectName.trim()) return;
    setSubjectBusy(true);
    try {
      await renameSubject(activeSession.id, subjId, editingSubjectName.trim());
      setEditingSubjectId(null);
      await loadSubjectsAndAliases();
      onNotify({ tone: "success", title: "Nama mapel diperbarui" });
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal mengubah nama mapel", message: err.message });
    } finally {
      setSubjectBusy(false);
    }
  };

  const handleDeleteAlias = async (aliasId) => {
    if (!activeSession) return;
    try {
      await deleteAlias(activeSession.id, aliasId);
      await loadSubjectsAndAliases();
      onNotify({ tone: "info", title: "Alias mapel dihapus" });
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal menghapus alias", message: err.message });
    }
  };

  const gradeStats = overview?.grades || [];

  return (
    <div className={embedded ? "space-y-6" : "space-y-8 animate-view-enter"}>
      {/* Page Hero + Stat Strip */}
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          {embedded ? (
            <h2 className="text-xl sm:text-2xl font-extrabold leading-tight tracking-[-0.02em] text-school-navy">
              Sesi Ujian, Master &amp; Mapel
            </h2>
          ) : (
            <h1 className="text-[clamp(1.85rem,3.6vw,2.75rem)] font-extrabold leading-[1.06] tracking-[-0.03em] text-school-navy">
              Sesi Ujian &amp; <Highlight>Master</Highlight>
            </h1>
          )}
          <p className="mt-1.5 max-w-[60ch] text-xs sm:text-sm leading-relaxed text-school-muted">
            Kelola event ujian di database lokal, import struktur siswa dari Master Excel
            (opsional), atau langsung mulai upload batch <code className="font-mono text-xs bg-school-navy/[0.07] px-1.5 py-0.5 rounded">.xls</code> CBT.
          </p>
        </div>

        {activeSession && (
          <PrimaryPill type="button" onClick={() => onGoToTab("upload")} className="self-start sm:self-auto">
            Lanjut Upload CBT (.xls)
          </PrimaryPill>
        )}
      </section>

      {/* Read-Only Banner when active session is locked */}
      <LockedBanner
        session={activeSession}
        onUnlock={(s) => onRequestLockToggle?.(s, "unlock")}
      />

      {/* Hairline Stat Strip for Active Session */}
      {activeSession && overview && (
        <section className="p-5 bg-white border rounded-2xl border-school-line shadow-[0_10px_28px_-22px_rgba(11,27,51,0.35)]">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-school-line">
            <div>
              <span className="text-[11px] font-extrabold uppercase tracking-[0.08em] text-school-muted">
                Ringkasan Sesi Aktif
              </span>
              <h2 className="text-lg font-extrabold text-school-navy">
                {activeSession.name}
                {activeSession.academic_year ? ` · ${activeSession.academic_year}` : ""}
                {activeSession.semester ? ` (${activeSession.semester})` : ""}
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs font-bold text-school-muted tabular-nums">
              <span className="px-3 py-1 rounded-full bg-school-paper border border-school-line">
                {overview.conversion_rules_count} aturan konversi
              </span>
              <span className="px-3 py-1 rounded-full bg-school-paper border border-school-line">
                {overview.batches_count} riwayat import
              </span>
              <span className="px-3 py-1 rounded-full bg-school-paper border border-school-line">
                {overview.snapshots_count} snapshot undo
              </span>
              {onRequestLockToggle && (
                <button
                  type="button"
                  onClick={() =>
                    onRequestLockToggle(activeSession, isLocked ? "unlock" : "lock")
                  }
                  className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border font-extrabold transition-colors ${
                    isLocked
                      ? "bg-school-navy border-school-navy text-school-yellow hover:bg-school-navy-2"
                      : "bg-school-yellow-tint border-school-yellow text-school-navy hover:bg-school-yellow"
                  }`}
                >
                  {isLocked ? (
                    <>
                      <Unlock className="w-3.5 h-3.5" strokeWidth={2.5} />
                      <span>Buka Kunci</span>
                    </>
                  ) : (
                    <>
                      <Lock className="w-3.5 h-3.5" strokeWidth={2.5} />
                      <span>Selesaikan &amp; Kunci</span>
                    </>
                  )}
                </button>
              )}
            </div>
          </div>

          <dl className="grid grid-cols-1 gap-4 pt-4 sm:grid-cols-3 sm:gap-0 sm:divide-x divide-school-line">
            {gradeStats.map((g) => (
              <div key={g.grade_level} className="sm:px-5 first:sm:pl-0 last:sm:pr-0">
                <dt className="flex items-center justify-between text-xs font-extrabold uppercase tracking-[0.08em] text-school-muted">
                  <span>KELAS {g.grade_level}</span>
                  <span className="font-mono text-school-navy tabular-nums">
                    {g.completion_pct}% terisi
                  </span>
                </dt>
                <dd className="mt-1.5 flex items-baseline gap-3">
                  <span className="text-2xl font-extrabold text-school-navy tabular-nums">
                    {g.student_count}
                  </span>
                  <span className="text-xs font-semibold text-school-muted tabular-nums">
                    siswa · {g.subject_count} mapel · {g.tu_count} TU
                  </span>
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {/* Row 1: Saved Sessions List (or Empty State) + Import Master .xlsx */}
      {sessions.length === 0 ? (
        <section className="p-8 sm:p-10 bg-white border rounded-2xl border-school-line shadow-[0_10px_28px_-22px_rgba(11,27,51,0.35)] text-center flex flex-col items-center max-w-2xl mx-auto">
          <span className="grid w-14 h-14 rounded-2xl place-items-center bg-school-navy text-school-yellow shadow-sm">
            <FolderPlus className="w-7 h-7" strokeWidth={2.25} />
          </span>
          <h2 className="mt-4 text-xl font-extrabold text-school-navy">
            Belum Ada Sesi Ujian
          </h2>
          <p className="mt-2 max-w-[46ch] text-sm leading-relaxed text-school-muted">
            Buat sesi ujian pertama Anda (misalnya <strong className="text-school-navy">PAS Ganjil 26/27</strong>)
            untuk mulai menyimpan daftar siswa, upload nilai CBT <code className="font-mono text-xs bg-school-navy/[0.07] px-1.5 py-0.5 rounded">.xls</code>,
            dan export Master Excel secara offline.
          </p>
          <div className="mt-6">
            <PrimaryPill type="button" icon={Plus} onClick={onOpenCreateSession}>
              Buat Sesi Ujian Pertama
            </PrimaryPill>
          </div>
        </section>
      ) : (
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Saved Sessions List */}
        <section className="lg:col-span-5 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="grid w-9 h-9 rounded-full place-items-center bg-school-navy text-school-yellow shrink-0">
                <FolderKanban className="w-4 h-4" strokeWidth={2.5} />
              </span>
              <div className="min-w-0">
                <h2 className="text-base font-extrabold text-school-navy">
                  Daftar Sesi Tersimpan ({sessions.length})
                </h2>
                <p className="text-xs text-school-muted">
                  Pilih sesi aktif atau kunci sesi yang sudah final.
                </p>
              </div>
            </div>

            <PrimaryPill
              type="button"
              size="sm"
              icon={Plus}
              onClick={onOpenCreateSession}
            >
              Sesi Baru
            </PrimaryPill>
          </div>

          <ul className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
            {sessions.map((s) => {
              const isCurrent = activeSession?.id === s.id;
              return (
                <li
                  key={s.id}
                  className={`flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl border transition-colors ${
                    isCurrent
                      ? "bg-school-yellow-tint/70 border-school-yellow"
                      : "bg-school-paper/60 border-school-line"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <p className="text-sm font-extrabold text-school-navy truncate">
                        {s.name}
                      </p>
                      {s.is_locked && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-school-navy text-school-yellow text-[10px] font-extrabold shrink-0">
                          <Lock className="w-2.5 h-2.5" strokeWidth={2.75} />
                          <span>Selesai · Terkunci</span>
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-school-muted tabular-nums">
                      {s.student_count} siswa · {s.subject_count} mapel
                      {s.academic_year ? ` · ${s.academic_year}` : ""}
                      {s.semester ? ` (${s.semester})` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {isCurrent ? (
                      <span className="px-2.5 py-1 text-[11px] font-extrabold rounded-full bg-school-navy text-school-yellow">
                        Aktif
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handleActivate(s.id)}
                        className="px-3 py-1 text-xs font-extrabold rounded-full bg-white border border-school-line text-school-navy hover:border-school-navy/40"
                      >
                        Aktifkan
                      </button>
                    )}
                    {onRequestLockToggle && (
                      <button
                        type="button"
                        onClick={() =>
                          onRequestLockToggle(s, s.is_locked ? "unlock" : "lock")
                        }
                        className={`inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-extrabold rounded-full border transition-colors ${
                          s.is_locked
                            ? "bg-school-yellow-tint border-school-yellow text-school-navy hover:bg-school-yellow"
                            : "bg-white border-school-line text-school-navy hover:border-school-navy/40"
                        }`}
                      >
                        {s.is_locked ? (
                          <>
                            <Unlock className="w-3 h-3" strokeWidth={2.5} />
                            <span>Buka Kunci</span>
                          </>
                        ) : (
                          <>
                            <Lock className="w-3 h-3" strokeWidth={2.5} />
                            <span>Selesaikan &amp; Kunci</span>
                          </>
                        )}
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={s.is_locked}
                      onClick={() => !s.is_locked && setDeleteTarget(s)}
                      title={
                        s.is_locked
                          ? "Buka kunci terlebih dahulu untuk menghapus"
                          : "Hapus sesi"
                      }
                      className={`p-1.5 rounded-full transition-colors ${
                        s.is_locked
                          ? "text-school-muted/35 cursor-not-allowed"
                          : "text-school-muted hover:text-rose-700 hover:bg-rose-50"
                      }`}
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>

        {/* Right: Import Master .xlsx */}
        <section className="lg:col-span-7 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <span className="grid w-9 h-9 rounded-full place-items-center bg-school-yellow text-school-navy shrink-0">
                <FileSpreadsheet className="w-4 h-4" strokeWidth={2.5} />
              </span>
              <div>
                <h2 className="text-base font-extrabold text-school-navy">
                  Import dari Master Excel (.xlsx) — Opsional
                </h2>
                <p className="text-xs text-school-muted">
                  Tarik daftar siswa & urutan kolom mapel dari file Master sebelumnya (sheet KELAS X, XI, XII).
                </p>
              </div>
            </div>

            <input
              ref={masterInputRef}
              type="file"
              accept=".xlsx"
              onChange={handleSelectMasterFile}
              className="hidden"
            />
            <button
              type="button"
              disabled={!activeSession || masterLoading || isLocked}
              onClick={() => masterInputRef.current?.click()}
              className="inline-flex items-center gap-2 px-4 py-2 text-xs font-extrabold rounded-full bg-school-navy text-white hover:bg-school-navy-2 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              <Upload className="w-3.5 h-3.5 text-school-yellow" strokeWidth={2.5} />
              <span>{masterLoading ? "Menganalisis..." : "Pilih File Master .xlsx"}</span>
            </button>
          </div>

          {!activeSession ? (
            <div className="p-5 rounded-2xl bg-school-paper border border-school-line text-sm text-school-muted">
              Buat atau pilih sesi ujian terlebih dahulu sebelum meng-import Master Excel.
            </div>
          ) : isLocked ? (
            <div className="p-5 rounded-2xl bg-school-paper border border-school-line text-sm text-school-muted flex items-center gap-3">
              <Lock className="w-4 h-4 text-school-navy shrink-0" strokeWidth={2.5} />
              <span>
                Import Master `.xlsx` dinonaktifkan karena sesi sedang berstatus{" "}
                <strong className="text-school-navy">Selesai · Terkunci</strong>.
              </span>
            </div>
          ) : !masterPreview ? (
            <div
              role="button"
              tabIndex={0}
              onClick={() => !masterLoading && masterInputRef.current?.click()}
              onKeyDown={(e) => {
                if ((e.key === "Enter" || e.key === " ") && !masterLoading) {
                  e.preventDefault();
                  masterInputRef.current?.click();
                }
              }}
              onDragEnter={handleMasterDragEnter}
              onDragOver={handleMasterDragOver}
              onDragLeave={handleMasterDragLeave}
              onDrop={handleMasterDrop}
              className={`p-5 rounded-2xl border-2 border-dashed transition-all cursor-pointer space-y-3 ${
                isDraggingMaster
                  ? "border-school-yellow bg-school-yellow-tint/60 ring-4 ring-school-yellow/30"
                  : "border-school-line bg-school-paper/70 hover:border-school-navy/40 hover:bg-school-paper"
              }`}
            >
              <div className="flex items-center gap-3">
                <span
                  className={`grid w-10 h-10 rounded-xl place-items-center shrink-0 transition-colors ${
                    isDraggingMaster
                      ? "bg-school-yellow text-school-navy"
                      : "bg-white border border-school-line text-school-navy"
                  }`}
                >
                  <Upload className="w-4 h-4" strokeWidth={2.5} />
                </span>
                <div>
                  <p className="text-sm font-extrabold text-school-navy">
                    {masterLoading
                      ? "Menganalisis struktur Master .xlsx..."
                      : isDraggingMaster
                        ? "Lepaskan file Master .xlsx di sini"
                        : "Seret & lepas file Master .xlsx di sini, atau klik untuk memilih"}
                  </p>
                  <p className="text-xs text-school-muted">
                    Otomatis membaca sheet KELAS X, KELAS XI, dan KELAS XII beserta deteksi anomali.
                  </p>
                </div>
              </div>

              <ul className="list-disc pl-5 space-y-1 text-xs text-school-muted pt-2 border-t border-school-line/70">
                <li>
                  Secara default hanya <strong>daftar siswa + urutan kolom mapel</strong> yang di-import agar nilai real tetap murni dari <code className="font-mono">.xls</code> CBT.
                </li>
                <li>
                  Tidak punya Master .xlsx? Langsung ke tab <strong>Upload CBT</strong> — daftar siswa akan terbentuk otomatis.
                </li>
              </ul>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 rounded-xl bg-school-paper border border-school-line">
                <div>
                  <p className="text-sm font-extrabold text-school-navy font-mono">
                    {masterPreview.filename}
                  </p>
                  <p className="text-xs text-school-muted tabular-nums">
                    Total {masterPreview.total_students} siswa terdeteksi pada{" "}
                    {masterPreview.sheets.length} sheet
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setMasterPreview(null)}
                  className="text-xs font-bold text-school-muted hover:text-school-navy"
                >
                  Batal
                </button>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                {masterPreview.sheets.map((sh) => (
                  <div
                    key={sh.grade_level}
                    className="p-3.5 rounded-xl border border-school-line bg-white"
                  >
                    <p className="text-xs font-extrabold uppercase tracking-[0.08em] text-school-muted">
                      {sh.sheet_name}
                    </p>
                    <p className="mt-1 text-xl font-extrabold text-school-navy tabular-nums">
                      {sh.student_count} <span className="text-xs font-bold text-school-muted">siswa</span>
                    </p>
                    <p className="text-xs text-school-muted tabular-nums">
                      {sh.subject_count} mapel · {sh.scored_cell_count} sel nilai
                    </p>
                    {sh.anomaly_counts.total > 0 && (
                      <p className="mt-2 inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-800 text-[11px] font-extrabold tabular-nums">
                        <AlertTriangle className="w-3 h-3" />
                        {sh.anomaly_counts.participant_code} kode anomali
                      </p>
                    )}
                  </div>
                ))}
              </div>

              {masterPreview.total_anomalies > 0 && (
                <div className="p-4 rounded-2xl bg-school-yellow-tint border border-school-yellow/80 text-school-navy text-xs sm:text-sm space-y-1.5">
                  <p className="font-extrabold flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" strokeWidth={2.5} />
                    Terdeteksi {masterPreview.total_anomalies} anomali data pada Master Excel
                  </p>
                  <p className="leading-relaxed">
                    Misalnya kode peserta non-numerik (seperti <code className="font-mono font-bold">2026TU942</code>) atau nama kelas terkorupsi <code className="font-mono font-bold">TU</code>. Tenang — fitur <strong>Auto-Heal</strong> akan memperbaikinya otomatis saat file <code className="font-mono">.xls</code> CBT di-merge!
                  </p>
                </div>
              )}

              <label className="flex items-start gap-2.5 p-3 rounded-xl border border-school-line bg-school-paper/60 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeMasterScores}
                  onChange={(e) => setIncludeMasterScores(e.target.checked)}
                  className="mt-0.5 w-4 h-4 accent-school-navy rounded"
                />
                <span className="text-xs sm:text-sm leading-snug text-school-navy">
                  <strong>Ikut bawa nilai eksisting dari Master</strong> (ditandai{" "}
                  <code className="font-mono text-xs">MASTER_IMPORT</code> & otomatis{" "}
                  <em>bypass</em> konversi agar tidak terkonversi ganda sampai diganti file CBT).
                </span>
              </label>

              <div className="flex justify-end">
                <PrimaryPill
                  type="button"
                  loading={masterCommitting}
                  disabled={masterCommitting}
                  onClick={handleCommitMaster}
                >
                  {masterCommitting ? "Meng-import..." : "Import Master ke Sesi"}
                </PrimaryPill>
              </div>
            </div>
          )}
        </section>
      </div>
      )}

      {/* Row 2: Subject Order & Alias Manager */}
      {activeSession && (
        <section className="p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-extrabold text-school-navy">
                Urutan Kolom Mapel & Kamus Alias Sesi
              </h2>
              <p className="text-xs text-school-muted">
                Urutan mapel di sini menentukan urutan kolom saat Export Excel `.xlsx`.
              </p>
            </div>
            <div className="inline-flex p-1 rounded-full bg-school-paper border border-school-line">
              {GRADES.map((g) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => setSubjectGrade(g)}
                  className={`px-3.5 py-1.5 text-xs font-extrabold rounded-full transition-colors ${
                    subjectGrade === g
                      ? "bg-school-navy text-white"
                      : "text-school-muted hover:text-school-navy"
                  }`}
                >
                  KELAS {g}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-12">
            {/* Subject List */}
            <div className="lg:col-span-7">
              {subjects.length === 0 ? (
                <p className="p-4 rounded-xl bg-school-paper text-sm text-school-muted">
                  Belum ada mapel di KELAS {subjectGrade}. Upload file CBT atau Import Master terlebih dahulu.
                </p>
              ) : (
                <ul className="divide-y divide-school-line border border-school-line rounded-xl overflow-hidden max-h-80 overflow-y-auto">
                  {subjects.map((subj, idx) => {
                    const isEditing = editingSubjectId === subj.id;
                    return (
                      <li
                        key={subj.id}
                        className="flex items-center justify-between gap-3 px-3.5 py-2.5 bg-white hover:bg-school-paper/60"
                      >
                        <div className="flex items-center gap-3 min-w-0 flex-1">
                          <span className="w-6 text-center font-mono text-xs font-bold text-school-muted tabular-nums">
                            {idx + 1}
                          </span>
                          {isEditing ? (
                            <div className="flex items-center gap-1.5 flex-1">
                              <input
                                type="text"
                                autoFocus
                                value={editingSubjectName}
                                onChange={(e) => setEditingSubjectName(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === "Enter") handleSaveRename(subj.id);
                                  if (e.key === "Escape") setEditingSubjectId(null);
                                }}
                                className="flex-1 px-2.5 py-1 text-sm font-bold border-2 rounded-lg border-school-yellow focus:outline-none"
                              />
                              <button
                                type="button"
                                onClick={() => handleSaveRename(subj.id)}
                                className="p-1.5 rounded-lg bg-school-navy text-school-yellow"
                                title="Simpan"
                              >
                                <Check className="w-3.5 h-3.5" strokeWidth={3} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingSubjectId(null)}
                                className="p-1.5 rounded-lg bg-school-paper text-school-muted"
                                title="Batal"
                              >
                                <X className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          ) : (
                            <div className="min-w-0">
                              <p className="text-sm font-extrabold text-school-navy truncate">
                                {subj.display_name}
                              </p>
                              <p className="text-[11px] text-school-muted tabular-nums">
                                {subj.scored_count} bernilai · {subj.tu_count} TU
                              </p>
                            </div>
                          )}
                        </div>

                        {!isEditing && (
                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              disabled={subjectBusy || isLocked}
                              onClick={() => {
                                setEditingSubjectId(subj.id);
                                setEditingSubjectName(subj.display_name);
                              }}
                              title={isLocked ? "Sesi terkunci" : "Ubah nama kolom"}
                              className="p-1.5 rounded-lg text-school-muted hover:text-school-navy hover:bg-school-paper disabled:opacity-30 disabled:cursor-not-allowed"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={idx === 0 || subjectBusy || isLocked}
                              onClick={() => handleMoveSubject(idx, -1)}
                              title={isLocked ? "Sesi terkunci" : "Geser naik"}
                              className="p-1.5 rounded-lg text-school-muted hover:text-school-navy hover:bg-school-paper disabled:opacity-30 disabled:cursor-not-allowed"
                            >
                              <ArrowUp className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={idx === subjects.length - 1 || subjectBusy || isLocked}
                              onClick={() => handleMoveSubject(idx, 1)}
                              title={isLocked ? "Sesi terkunci" : "Geser turun"}
                              className="p-1.5 rounded-lg text-school-muted hover:text-school-navy hover:bg-school-paper disabled:opacity-30 disabled:cursor-not-allowed"
                            >
                              <ArrowDown className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* Aliases List */}
            <div className="lg:col-span-5">
              <div className="flex items-center gap-2 mb-2.5">
                <Link2 className="w-4 h-4 text-school-navy" strokeWidth={2.5} />
                <h3 className="text-xs font-extrabold uppercase tracking-[0.08em] text-school-muted">
                  Alias Mapel Tersimpan ({aliases.length})
                </h3>
              </div>
              {aliases.length === 0 ? (
                <p className="p-4 rounded-xl bg-school-paper text-xs sm:text-sm text-school-muted">
                  Alias otomatis tercatat setiap kali Anda melakukan merge file `.xls` (mis.{" "}
                  <code className="font-mono">B. INDONESIA → INDONESIA</code>).
                </p>
              ) : (
                <ul className="divide-y divide-school-line border border-school-line rounded-xl overflow-hidden max-h-80 overflow-y-auto">
                  {aliases.map((al) => (
                    <li
                      key={al.id}
                      className="flex items-center justify-between gap-2 px-3.5 py-2.5 bg-white text-xs"
                    >
                      <div className="min-w-0">
                        <span className="inline-block px-1.5 py-0.5 mr-1.5 rounded bg-school-paper font-extrabold text-school-navy">
                          {al.grade_level}
                        </span>
                        <span className="font-mono font-bold text-school-muted">
                          {al.raw_name_norm}
                        </span>
                        <span className="mx-1.5 text-school-muted">→</span>
                        <span className="font-extrabold text-school-navy">
                          {al.subject_display_name}
                        </span>
                      </div>
                      <button
                        type="button"
                        disabled={isLocked}
                        onClick={() => !isLocked && handleDeleteAlias(al.id)}
                        title={isLocked ? "Sesi terkunci" : "Hapus alias"}
                        className="p-1 rounded text-school-muted hover:text-rose-700 hover:bg-rose-50 disabled:opacity-30 disabled:cursor-not-allowed"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </section>
      )}

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title={`Hapus Sesi "${deleteTarget?.name || ""}"?`}
        description="Seluruh data siswa, nilai, aturan konversi, dan snapshot pada sesi ini akan dihapus permanen."
        consequences={[
          "Data sesi ini tidak dapat dikembalikan setelah dihapus",
          "Sesi ujian lain tidak terpengaruh",
        ]}
        confirmLabel="Hapus Sesi"
        tone="danger"
        busy={deleting}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleConfirmDeleteSession}
      />
    </div>
  );
}
