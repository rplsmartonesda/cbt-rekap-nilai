import { Fragment, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileSpreadsheet,
  Sparkles,
  UploadCloud,
  X,
} from "lucide-react";
import PrimaryPill from "../components/PrimaryPill";
import LockedBanner from "../components/LockedBanner";
import { commitCbtUpload, previewCbtUpload, repreviewCbtStaged } from "../lib/api";
import { formatJakartaFull } from "../lib/time";

const GRADES = ["X", "XI", "XII"];

const MATCH_SOURCE_LABEL = {
  user_override: { text: "Pilihan Anda", cls: "bg-school-navy text-school-yellow" },
  saved_alias: { text: "Alias Tersimpan", cls: "bg-emerald-50 text-emerald-800 border border-emerald-200" },
  exact: { text: "Cocok Persis", cls: "bg-emerald-50 text-emerald-800 border border-emerald-200" },
  default_alias: { text: "Auto Alias", cls: "bg-school-yellow-tint text-school-navy border border-school-yellow/60" },
  new_subject: { text: "Kolom Baru", cls: "bg-sky-50 text-sky-900 border border-sky-200" },
  unresolved: { text: "Perlu Dipilih", cls: "bg-rose-50 text-rose-800 border border-rose-200" },
};

export default function UploadMergePage({
  activeSession,
  isActive = true,
  dataVersion = 0,
  onDraftChange,
  onRefreshAll,
  onUnlockSession,
  onNotify,
  onGoToTab,
}) {
  const isLocked = Boolean(activeSession?.is_locked);
  const fileInputRef = useRef(null);
  const dragCounterRef = useRef(0);
  const repreviewRequestRef = useRef(0);
  const lastSyncedDataVersionRef = useRef(dataVersion);
  const [isDragging, setIsDragging] = useState(false);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [committing, setCommitting] = useState(false);

  const [preview, setPreview] = useState(null);
  const [commitResult, setCommitResult] = useState(null);
  const [overridesMap, setOverridesMap] = useState({}); // { [input_index]: { grade_level?, target_subject_id?, new_subject_name? } }
  const [options, setOptions] = useState({
    add_new_students: true,
    auto_heal_codes: true,
    overwrite_manual: false,
  });
  const [expandedFile, setExpandedFile] = useState(null);

  // Reset staged preview only when switching to a different session
  useEffect(() => {
    setPreview(null);
    setCommitResult(null);
    setOverridesMap({});
    setExpandedFile(null);
    lastSyncedDataVersionRef.current = dataVersion;
  }, [activeSession?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Report uncommitted draft file count to App (for NavPillBar badge & close warning)
  useEffect(() => {
    onDraftChange?.(preview?.total_files || 0);
  }, [preview?.total_files, onDraftChange]);

  // If DB changed on another tab (e.g. subject renamed/imported) while a preview is staged,
  // silently refresh the dry-run preview when returning to this tab without losing user overrides.
  useEffect(() => {
    if (!isActive || !activeSession || !preview?.preview_token) {
      return;
    }
    if (lastSyncedDataVersionRef.current === dataVersion) {
      return;
    }
    lastSyncedDataVersionRef.current = dataVersion;
    const overridesList = Object.entries(overridesMap).map(([idx, ov]) => ({
      input_index: Number(idx),
      ...ov,
    }));
    repreviewCbtStaged(activeSession.id, {
      preview_token: preview.preview_token,
      overrides: overridesList,
      ...options,
    })
      .then((fresh) => setPreview(fresh))
      .catch(() => {
        // Keep existing preview visible if staging token expired; commit will notify clearly
      });
  }, [isActive, dataVersion]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!activeSession) {
    return (
      <div className="p-8 bg-white border rounded-2xl border-school-line text-center">
        <p className="text-base font-extrabold text-school-navy">Belum ada sesi ujian aktif.</p>
        <p className="mt-1 text-sm text-school-muted">
          Buat atau pilih sesi di Pengaturan → Sesi, Master &amp; Mapel terlebih dahulu.
        </p>
      </div>
    );
  }

  const buildOverridesList = (mapObj) =>
    Object.entries(mapObj).map(([idx, ov]) => ({
      input_index: Number(idx),
      ...ov,
    }));

  const handleFilesSelected = async (fileList) => {
    const arr = Array.from(fileList || []).filter((f) => f.name.toLowerCase().endsWith(".xls"));
    if (arr.length === 0) {
      onNotify({
        tone: "warning",
        title: "Format file tidak sesuai",
        message: "Pilih minimal 1 file hasil unduhan CBT berformat .xls.",
      });
      return;
    }

    repreviewRequestRef.current += 1;
    setLoadingPreview(true);
    setCommitResult(null);
    setOverridesMap({});
    setExpandedFile(null);
    try {
      const data = await previewCbtUpload(activeSession.id, arr, options);
      setPreview(data);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal memproses file .xls", message: err.message });
    } finally {
      setLoadingPreview(false);
    }
  };

  const triggerRepreview = async (nextOverridesMap, nextOptions) => {
    if (!preview?.preview_token) return;
    const requestId = ++repreviewRequestRef.current;
    setLoadingPreview(true);
    try {
      const data = await repreviewCbtStaged(activeSession.id, {
        preview_token: preview.preview_token,
        overrides: buildOverridesList(nextOverridesMap),
        ...nextOptions,
      });
      if (requestId === repreviewRequestRef.current) setPreview(data);
    } catch (err) {
      if (requestId === repreviewRequestRef.current) {
        onNotify({ tone: "error", title: "Gagal memperbarui preview", message: err.message });
      }
    } finally {
      if (requestId === repreviewRequestRef.current) setLoadingPreview(false);
    }
  };

  const handleOptionChange = (key, value) => {
    const next = { ...options, [key]: value };
    setOptions(next);
    if (preview?.preview_token) {
      triggerRepreview(overridesMap, next);
    }
  };

  const handleFileGradeChange = (inputIndex, newGrade) => {
    const nextMap = {
      ...overridesMap,
      [inputIndex]: {
        grade_level: newGrade,
        target_subject_id: null,
        new_subject_name: null,
      },
    };
    setOverridesMap(nextMap);
    triggerRepreview(nextMap, options);
  };

  const handleFileSubjectChange = (fileItem, value) => {
    const idx = fileItem.input_index;
    const prevGrade = overridesMap[idx]?.grade_level || fileItem.grade_level;
    let nextOv;
    if (value === "__NEW__") {
      nextOv = {
        grade_level: prevGrade,
        target_subject_id: null,
        new_subject_name: fileItem.mapped_subject_name || fileItem.detected_subject || "MAPEL BARU",
      };
    } else {
      nextOv = {
        grade_level: prevGrade,
        target_subject_id: Number(value),
        new_subject_name: null,
      };
    }
    const nextMap = { ...overridesMap, [idx]: nextOv };
    setOverridesMap(nextMap);
    triggerRepreview(nextMap, options);
  };

  const handleNewSubjectNameChange = (fileItem, value) => {
    const idx = fileItem.input_index;
    repreviewRequestRef.current += 1;
    setLoadingPreview(true);
    setOverridesMap((current) => ({
      ...current,
      [idx]: {
        grade_level: current[idx]?.grade_level || fileItem.grade_level,
        target_subject_id: null,
        new_subject_name: value,
      },
    }));
  };

  const hasInvalidSubjectName = Object.values(overridesMap).some(
    (override) => override.new_subject_name !== null && !override.new_subject_name?.trim(),
  );

  const handleCommit = async () => {
    if (isLocked || !preview?.preview_token || !preview.can_commit || committing || loadingPreview || hasInvalidSubjectName) return;
    setCommitting(true);
    try {
      const res = await commitCbtUpload(activeSession.id, {
        preview_token: preview.preview_token,
        overrides: buildOverridesList(overridesMap),
        ...options,
      });
      setCommitResult(res);
      setPreview(null);
      setOverridesMap({});
      onNotify({
        tone: "success",
        title: "Merge nilai berhasil disimpan!",
        message: `${res.total_files} file · ${res.total_new_scored} nilai baru · ${res.total_updated_score} nilai diperbarui · ${res.total_updated_followup} susulan. Snapshot Undo tersimpan.`,
      });
      await onRefreshAll(activeSession.id);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal menyimpan merge", message: err.message });
    } finally {
      setCommitting(false);
    }
  };

  return (
    <div className="space-y-6 animate-view-enter">
      {/* Hero */}
      <section className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-[clamp(1.6rem,2.6vw,2.15rem)] font-extrabold leading-tight tracking-[-0.03em] text-school-navy">
            Unggah Nilai CBT
          </h1>
          <p className="mt-1.5 max-w-[64ch] text-sm leading-relaxed text-school-muted">
            Pilih file .xls hasil CBT. Periksa pratinjau tingkat, mapel, dan perubahan nilai sebelum menyimpan.
          </p>
        </div>
      </section>

      {/* Read-Only Banner when locked */}
      <LockedBanner
        session={activeSession}
        onUnlock={onUnlockSession}
        detail="Upload dan merge file .xls CBT dinonaktifkan sementara sesi terkunci. Buka kunci sesi terlebih dahulu jika ada ujian susulan atau revisi."
      />

      {/* File selection is the primary action on this page. */}
      <div className={`relative ${isLocked ? "opacity-55 pointer-events-none select-none" : ""}`}>
        <section
          role="button"
          tabIndex={0}
          onClick={() => !loadingPreview && !committing && fileInputRef.current?.click()}
          onKeyDown={(e) => {
            if ((e.key === "Enter" || e.key === " ") && !loadingPreview && !committing) {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          onDragEnter={(e) => {
            e.preventDefault();
            e.stopPropagation();
            dragCounterRef.current += 1;
            setIsDragging(true);
          }}
          onDragOver={(e) => {
            e.preventDefault();
            e.stopPropagation();
          }}
          onDragLeave={(e) => {
            e.preventDefault();
            e.stopPropagation();
            dragCounterRef.current = Math.max(0, dragCounterRef.current - 1);
            if (dragCounterRef.current === 0) setIsDragging(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            e.stopPropagation();
            dragCounterRef.current = 0;
            setIsDragging(false);
            if (!loadingPreview && !committing) {
              handleFilesSelected(e.dataTransfer?.files);
            }
          }}
          className={`relative rounded-2xl border border-school-line bg-white p-4 text-school-navy cursor-pointer transition-colors sm:p-6 ${
            isDragging ? "border-school-yellow bg-school-yellow-tint" : "hover:border-school-navy/35"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".xls"
            onChange={(e) => {
              handleFilesSelected(e.target.files);
              e.target.value = "";
            }}
            className="hidden"
          />

          <div
            className={`flex flex-col items-start justify-between gap-5 rounded-xl border-2 border-dashed p-4 transition-colors sm:flex-row sm:items-center sm:p-5 ${
              isDragging ? "border-school-yellow bg-white" : "border-school-line bg-school-paper/45"
            }`}
          >
            <div className="flex items-start gap-4">
              <span className="grid w-12 h-12 rounded-2xl place-items-center bg-school-yellow text-school-navy shrink-0">
                <UploadCloud className="w-6 h-6" strokeWidth={2.5} />
              </span>
              <div>
                <h2 className="text-lg sm:text-xl font-extrabold leading-tight">
                  {loadingPreview
                    ? "Membaca file dan menyiapkan pratinjau..."
                    : isDragging
                      ? "Lepaskan file di sini"
                      : "Seret file .xls ke sini"}
                </h2>
                <p className="mt-1 text-sm text-school-muted">
                  Bisa memilih beberapa file sekaligus. Hasilnya ditampilkan untuk diperiksa sebelum disimpan.
                </p>
              </div>
            </div>

            <PrimaryPill
              type="button"
              loading={loadingPreview}
              disabled={isLocked || loadingPreview || committing}
              onClick={(e) => {
                e.stopPropagation();
                if (!isLocked) fileInputRef.current?.click();
              }}
              className="shrink-0"
            >
              {isLocked ? "Sesi Terkunci" : loadingPreview ? "Memproses..." : "Pilih File .xls"}
            </PrimaryPill>
          </div>
        </section>
      </div>

      {/* Commit Success Banner */}
      {commitResult && !preview && (
        <section className="p-6 bg-emerald-50 border-2 border-emerald-200 rounded-2xl space-y-4 animate-dialog-in">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <CheckCircle2 className="w-6 h-6 text-emerald-700 mt-0.5 shrink-0" strokeWidth={2.5} />
              <div>
                <h3 className="text-lg font-extrabold text-emerald-950">
                  Batch #{commitResult.batch_id} Berhasil Di-Merge!
                </h3>
                <p className="text-sm text-emerald-900">
                  Snapshot Undo <strong className="font-mono">#{commitResult.snapshot_id}</strong> otomatis tersimpan sebelum perubahan diterapkan.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <PrimaryPill type="button" onClick={() => onGoToTab("recap")}>
                Buka Tabel Rekap Nilai
              </PrimaryPill>
              <button
                type="button"
                aria-label="Tutup ringkasan"
                onClick={() => setCommitResult(null)}
                className="p-2 rounded-full text-emerald-800/70 hover:text-emerald-950 hover:bg-emerald-200/60 transition-colors"
              >
                <X className="w-4 h-4" strokeWidth={2.5} />
              </button>
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-6 pt-3 border-t border-emerald-200">
            {[
              ["File", commitResult.total_files],
              ["Nilai Baru", commitResult.total_new_scored],
              ["Susulan (TU→Nilai)", commitResult.total_updated_followup],
              ["Nilai Dipertahankan", commitResult.total_preserved],
              ["Baru TU", commitResult.total_new_tu],
              ["Auto-Heal Kode", commitResult.total_code_heals],
            ].map(([lbl, val]) => (
              <div key={lbl} className="bg-white/80 rounded-xl p-3 border border-emerald-200/80">
                <dt className="text-[11px] font-bold uppercase tracking-[0.06em] text-emerald-900/70">
                  {lbl}
                </dt>
                <dd className="mt-0.5 text-xl font-extrabold text-emerald-950 tabular-nums">
                  {val}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {/* Dry-Run Preview Panel */}
      {preview && (
        <section className="space-y-6">
          {/* Aggregate Impact Strip */}
          <div className="p-5 bg-white border rounded-2xl border-school-line">
            <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-school-line">
              <div>
                <span className="text-[11px] font-extrabold uppercase tracking-[0.08em] text-school-muted">
                  Simulasi Dry-Run (Belum Menyimpan ke Database)
                </span>
                <h2 className="text-lg font-extrabold text-school-navy">
                  Ringkasan Dampak Merge ({preview.total_files} File)
                </h2>
              </div>
              <button
                type="button"
                onClick={() => {
                  setPreview(null);
                  setOverridesMap({});
                }}
                className="px-4 py-1.5 text-xs font-extrabold rounded-full border border-school-line text-school-muted hover:text-school-navy"
              >
                Batalkan Preview
              </button>
            </div>

            <dl className="grid grid-cols-2 gap-3 pt-4 sm:grid-cols-3 lg:grid-cols-7">
              {[
                ["Cocok", preview.total_matched, "text-school-navy"],
                ["Nilai Baru", preview.total_new_scored, "text-emerald-700"],
                ["Update Susulan", preview.total_updated_followup, "text-emerald-700"],
                ["Dipertahankan", preview.total_preserved + preview.total_preserved_manual, "text-school-navy"],
                ["Baru TU", preview.total_new_tu, "text-rose-700"],
                ["Siswa Baru", preview.total_new_students, "text-sky-800"],
                ["Auto-Heal Kode", preview.total_code_heals, "text-amber-700"],
              ].map(([label, val, color]) => (
                <div
                  key={label}
                  className="p-3 rounded-xl bg-school-paper border border-school-line/80"
                >
                  <dt className="text-[11px] font-extrabold uppercase tracking-[0.05em] text-school-muted">
                    {label}
                  </dt>
                  <dd className={`mt-1 text-2xl font-extrabold tabular-nums ${color}`}>{val}</dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Per-File Mapping & Inspection (Desktop Table + Mobile Stacked Cards) */}
          <div className="bg-white border rounded-2xl border-school-line overflow-hidden">
            <div className="px-4 sm:px-5 py-3.5 bg-school-paper border-b border-school-line flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-extrabold text-school-navy flex items-center gap-2">
                <FileSpreadsheet className="w-4 h-4 shrink-0" />
                <span>Verifikasi Deteksi File &amp; Mapping Mapel</span>
              </h3>
              <span className="text-xs font-semibold text-school-muted">
                Pilih kolom yang ada atau tulis nama kolom baru
              </span>
            </div>

            {/* Mobile Stacked Cards (< md) */}
            <div className="md:hidden divide-y divide-school-line">
              {preview.files.map((f) => {
                const gradeSubjects =
                  (f.grade_level && preview.subjects_by_grade?.[f.grade_level]) || [];
                const badge = MATCH_SOURCE_LABEL[f.subject_match_source] || MATCH_SOURCE_LABEL.unresolved;
                const selectVal = overridesMap[f.input_index]?.new_subject_name != null
                  ? "__NEW__"
                  : gradeSubjects.some((subject) => subject.id === f.mapped_subject_id)
                    ? String(f.mapped_subject_id)
                    : "__NEW__";
                const isOpen = expandedFile === f.input_index;
                const hasNotes =
                  f.warnings?.length > 0 ||
                  f.errors?.length > 0 ||
                  f.ambiguous_count > 0 ||
                  f.code_heal_count > 0;

                return (
                  <div
                    key={f.input_index}
                    className={`p-4 space-y-3 transition-colors ${
                      isOpen ? "bg-school-yellow-tint/35" : "bg-white"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-mono text-xs font-bold text-school-navy break-all">
                          {f.filename}
                        </p>
                        <p className="mt-0.5 text-[11px] text-school-muted tabular-nums">
                          {f.cbt_exported_at
                            ? `Unduh CBT: ${formatJakartaFull(f.cbt_exported_at, { naiveAsJakarta: true })}`
                            : "Tanpa timestamp"}
                        </p>
                      </div>
                      <span
                        className={`shrink-0 px-2 py-0.5 rounded-full text-[10px] font-extrabold ${badge.cls}`}
                      >
                        {badge.text}
                      </span>
                    </div>

                    {f.errors?.map((er) => (
                      <p key={er} className="text-xs font-bold text-rose-700">
                        {er}
                      </p>
                    ))}

                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      <div>
                        <label className="block text-[10px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                          Tingkat
                        </label>
                        <select
                          value={f.grade_level || ""}
                          onChange={(e) => handleFileGradeChange(f.input_index, e.target.value)}
                          className="w-full px-3 py-2 min-h-[42px] text-xs font-extrabold rounded-xl border border-school-line bg-white text-school-navy focus:outline-none focus:border-school-yellow"
                        >
                          {!f.grade_level && <option value="">Pilih...</option>}
                          {GRADES.map((g) => (
                            <option key={g} value={g}>
                              KELAS {g}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-[10px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                          Mapel Tujuan ({f.detected_subject || "—"})
                        </label>
                        <select
                          value={selectVal}
                          disabled={!f.grade_level || loadingPreview}
                          onChange={(e) => handleFileSubjectChange(f, e.target.value)}
                          className="w-full px-3 py-2 min-h-[42px] text-xs font-bold rounded-xl border-2 border-school-line bg-white text-school-navy focus:outline-none focus:border-school-yellow"
                        >
                          <option value="__NEW__">
                            + Tulis nama kolom baru
                          </option>
                          {gradeSubjects.map((sb) => (
                            <option key={sb.id} value={String(sb.id)}>
                              {sb.display_name}
                            </option>
                          ))}
                        </select>
                        {selectVal === "__NEW__" && (
                          <input
                            type="text"
                            maxLength={100}
                            value={overridesMap[f.input_index]?.new_subject_name ?? f.mapped_subject_name ?? f.detected_subject ?? ""}
                            onChange={(e) => handleNewSubjectNameChange(f, e.target.value)}
                            onBlur={() => triggerRepreview(overridesMap, options)}
                            aria-label={`Nama kolom baru untuk ${f.filename}`}
                            placeholder="Tulis nama kolom"
                            className="mt-2 w-full rounded-xl border border-school-line px-3 py-2 text-xs font-semibold text-school-navy focus:border-school-yellow focus:outline-none"
                          />
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px] font-bold tabular-nums">
                        <span className="px-2 py-0.5 rounded-full bg-school-paper border border-school-line text-school-navy">
                          {f.total_rows} baris
                        </span>
                        <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700">
                          +{f.updated_followup} susulan
                        </span>
                        <span className="px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-700">
                          {f.new_tu} TU
                        </span>
                      </div>

                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => setExpandedFile(isOpen ? null : f.input_index)}
                        className={`inline-flex items-center gap-1 px-3 py-1.5 min-h-[36px] rounded-full text-xs font-bold border transition-colors ${
                          isOpen
                            ? "bg-school-navy border-school-navy text-school-yellow"
                            : hasNotes
                              ? "bg-school-yellow-tint border-school-yellow text-school-navy"
                              : "bg-school-paper border-school-line text-school-muted"
                        }`}
                      >
                        {hasNotes && <Sparkles className="w-3 h-3" />}
                        <span>{isOpen ? "Tutup" : "Lihat Detail"}</span>
                        {isOpen ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                      </button>
                    </div>

                    {isOpen && (
                      <div className="p-3.5 rounded-xl bg-school-paper border border-school-yellow/70 space-y-2.5 text-xs">
                        <div className="flex flex-wrap gap-1.5 font-bold tabular-nums">
                          <span className="px-2 py-0.5 rounded-full bg-white border border-school-line text-school-navy">
                            Cocok Kode: {f.matched_by_code}
                          </span>
                          <span className="px-2 py-0.5 rounded-full bg-white border border-school-line text-school-navy">
                            Fallback Nama: {f.matched_by_name}
                          </span>
                          <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800">
                            Nilai Baru: {f.new_scored}
                          </span>
                          <span className="px-2 py-0.5 rounded-full bg-white border border-school-line text-school-navy">
                            Dipertahankan: {f.preserved_count}
                          </span>
                          <span className="px-2 py-0.5 rounded-full bg-white border border-school-line text-sky-800">
                            Siswa Baru: {f.new_student_count}
                          </span>
                          {f.ambiguous_count > 0 && (
                            <span className="px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-800">
                              Konflik Ambigu: {f.ambiguous_count}
                            </span>
                          )}
                        </div>

                        {!hasNotes && (!f.new_students || f.new_students.length === 0) && (
                          <p className="inline-flex items-center gap-1.5 text-emerald-800 font-semibold">
                            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={2.5} />
                            <span>File bersih tanpa peringatan maupun konflik nama.</span>
                          </p>
                        )}

                        {f.warnings?.length > 0 && (
                          <div className="p-2.5 rounded-xl bg-school-yellow-tint border border-school-yellow text-school-navy space-y-1">
                            {f.warnings.map((w, i) => (
                              <p key={i} className="font-semibold flex items-start gap-1.5">
                                <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                                <span>{w}</span>
                              </p>
                            ))}
                          </div>
                        )}

                        {f.code_heals?.length > 0 && (
                          <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-950">
                            <p className="font-extrabold">
                              Auto-Heal: {f.code_heal_count} kode &amp; {f.class_heal_count} kelas korup.
                            </p>
                          </div>
                        )}

                        {f.ambiguous_rows?.length > 0 && (
                          <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-950">
                            <p className="font-extrabold">
                              {f.ambiguous_count} baris konflik nama kembar dilewati otomatis.
                            </p>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Desktop Table (>= md) */}
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-b border-school-line text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted bg-white">
                    <th className="px-4 py-3">File & Waktu Unduh</th>
                    <th className="px-3 py-3">Tingkat</th>
                    <th className="px-3 py-3">Mapel Terdeteksi</th>
                    <th className="px-3 py-3">Mapel Tujuan (Kolom Excel)</th>
                    <th className="px-3 py-3 text-right">Baris</th>
                    <th className="px-3 py-3 text-right">Susulan</th>
                    <th className="px-3 py-3 text-right">TU</th>
                    <th className="px-3 py-3 text-center">Detail</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-school-line">
                  {preview.files.map((f) => {
                    const gradeSubjects =
                      (f.grade_level && preview.subjects_by_grade?.[f.grade_level]) || [];
                    const badge = MATCH_SOURCE_LABEL[f.subject_match_source] || MATCH_SOURCE_LABEL.unresolved;
                    const selectVal = overridesMap[f.input_index]?.new_subject_name != null
                      ? "__NEW__"
                      : gradeSubjects.some((subject) => subject.id === f.mapped_subject_id)
                        ? String(f.mapped_subject_id)
                        : "__NEW__";
                    const isOpen = expandedFile === f.input_index;
                    const hasNotes =
                      f.warnings?.length > 0 ||
                      f.errors?.length > 0 ||
                      f.ambiguous_count > 0 ||
                      f.code_heal_count > 0;

                    return (
                      <Fragment key={f.input_index}>
                        <tr
                          className={`align-top transition-colors ${
                            isOpen ? "bg-school-yellow-tint/45" : "hover:bg-school-paper/40"
                          }`}
                        >
                          <td className="px-4 py-3">
                            <p className="font-mono text-xs font-bold text-school-navy break-all">
                              {f.filename}
                            </p>
                            <p className="mt-0.5 text-[11px] text-school-muted tabular-nums">
                              {f.cbt_exported_at
                                ? `Unduh CBT: ${formatJakartaFull(f.cbt_exported_at, { naiveAsJakarta: true })}`
                                : "Tanpa timestamp"}
                            </p>
                            {f.errors?.map((er) => (
                              <p key={er} className="mt-1 text-xs font-bold text-rose-700">
                                {er}
                              </p>
                            ))}
                          </td>

                          <td className="px-3 py-3">
                            <select
                              value={f.grade_level || ""}
                              onChange={(e) => handleFileGradeChange(f.input_index, e.target.value)}
                              className="px-2.5 py-1.5 text-xs font-extrabold rounded-lg border border-school-line bg-white text-school-navy focus:outline-none focus:border-school-yellow"
                            >
                              {!f.grade_level && <option value="">Pilih...</option>}
                              {GRADES.map((g) => (
                                <option key={g} value={g}>
                                  KELAS {g}
                                </option>
                              ))}
                            </select>
                          </td>

                          <td className="px-3 py-3">
                            <p className="font-bold text-school-navy">{f.detected_subject || "—"}</p>
                            <span
                              className={`inline-block mt-1 px-2 py-0.5 rounded-full text-[10px] font-extrabold ${badge.cls}`}
                            >
                              {badge.text}
                            </span>
                          </td>

                          <td className="px-3 py-3 min-w-[210px]">
                            <select
                              value={selectVal}
                              disabled={!f.grade_level || loadingPreview}
                              onChange={(e) => handleFileSubjectChange(f, e.target.value)}
                              className="w-full px-2.5 py-1.5 text-xs font-bold rounded-lg border-2 border-school-line bg-white text-school-navy focus:outline-none focus:border-school-yellow"
                            >
                              <option value="__NEW__">
                                + Tulis nama kolom baru
                              </option>
                              {gradeSubjects.map((sb) => (
                                <option key={sb.id} value={String(sb.id)}>
                                  {sb.display_name}
                                </option>
                              ))}
                            </select>
                            {selectVal === "__NEW__" && (
                              <input
                                type="text"
                                maxLength={100}
                                value={overridesMap[f.input_index]?.new_subject_name ?? f.mapped_subject_name ?? f.detected_subject ?? ""}
                                onChange={(e) => handleNewSubjectNameChange(f, e.target.value)}
                                onBlur={() => triggerRepreview(overridesMap, options)}
                                aria-label={`Nama kolom baru untuk ${f.filename}`}
                                placeholder="Tulis nama kolom"
                                className="mt-2 w-full rounded-lg border border-school-line px-2.5 py-1.5 text-xs font-semibold text-school-navy focus:border-school-yellow focus:outline-none"
                              />
                            )}
                          </td>

                          <td className="px-3 py-3 text-right font-mono text-xs font-bold tabular-nums">
                            {f.total_rows}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-xs font-bold text-emerald-700 tabular-nums">
                            {f.updated_followup}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-xs font-bold text-rose-700 tabular-nums">
                            {f.new_tu}
                          </td>
                          <td className="px-3 py-3 text-center">
                            <button
                              type="button"
                              aria-expanded={isOpen}
                              onClick={() => setExpandedFile(isOpen ? null : f.input_index)}
                              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-bold border transition-colors ${
                                isOpen
                                  ? "bg-school-navy border-school-navy text-school-yellow"
                                  : hasNotes
                                    ? "bg-school-yellow-tint border-school-yellow text-school-navy hover:bg-school-yellow/60"
                                    : "bg-school-paper border-school-line text-school-muted hover:text-school-navy hover:border-school-navy/40"
                              }`}
                            >
                              {hasNotes && <Sparkles className="w-3 h-3" />}
                              <span>{isOpen ? "Tutup" : "Lihat"}</span>
                              {isOpen ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                            </button>
                          </td>
                        </tr>

                        {/* Inline Expandable Detail Row directly below the clicked file */}
                        {isOpen && (
                          <tr className="bg-school-paper/90">
                            <td colSpan={8} className="p-0">
                              <div className="px-5 py-4 border-l-4 border-school-yellow space-y-3 text-xs animate-view-enter">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <p className="font-extrabold text-school-navy">
                                    Rincian Simulasi Merge — <span className="font-mono">{f.filename}</span>
                                  </p>
                                  <span className="text-[11px] font-bold text-school-muted">
                                    Target: KELAS {f.grade_level || "?"} · {f.mapped_subject_name || f.detected_subject || "—"}
                                  </span>
                                </div>

                                <div className="flex flex-wrap gap-2 font-bold tabular-nums">
                                  <span className="px-2.5 py-1 rounded-full bg-white border border-school-line text-school-navy">
                                    Cocok Kode: {f.matched_by_code}
                                  </span>
                                  <span className="px-2.5 py-1 rounded-full bg-white border border-school-line text-school-navy">
                                    Fallback Nama: {f.matched_by_name}
                                  </span>
                                  <span className="px-2.5 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800">
                                    Nilai Baru: {f.new_scored}
                                  </span>
                                  <span className="px-2.5 py-1 rounded-full bg-white border border-school-line text-school-navy">
                                    Nilai Berubah: {f.updated_score}
                                  </span>
                                  <span className="px-2.5 py-1 rounded-full bg-white border border-school-line text-school-navy">
                                    Nilai Dipertahankan: {f.preserved_count}
                                  </span>
                                  <span className="px-2.5 py-1 rounded-full bg-white border border-school-line text-school-muted">
                                    Tidak Berubah: {f.unchanged}
                                  </span>
                                  <span className="px-2.5 py-1 rounded-full bg-white border border-school-line text-school-muted">
                                    Manual Dijaga: {f.preserved_manual}
                                  </span>
                                  <span className="px-2.5 py-1 rounded-full bg-white border border-school-line text-sky-800">
                                    Siswa Baru: {f.new_student_count}
                                  </span>
                                  <span
                                    className={`px-2.5 py-1 rounded-full border ${
                                      f.ambiguous_count > 0
                                        ? "bg-rose-50 border-rose-200 text-rose-800"
                                        : "bg-white border-school-line text-school-muted"
                                    }`}
                                  >
                                    Konflik Ambigu: {f.ambiguous_count}
                                  </span>
                                </div>

                                {!hasNotes && (!f.new_students || f.new_students.length === 0) && (
                                  <p className="inline-flex items-center gap-1.5 text-emerald-800 font-semibold">
                                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={2.5} />
                                    <span>File bersih — tidak ada peringatan, anomali kode, maupun konflik nama kembar.</span>
                                  </p>
                                )}

                                {f.warnings?.length > 0 && (
                                  <div className="p-3 rounded-xl bg-school-yellow-tint border border-school-yellow text-school-navy space-y-1">
                                    {f.warnings.map((w, i) => (
                                      <p key={i} className="font-semibold flex items-start gap-1.5">
                                        <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                                        <span>{w}</span>
                                      </p>
                                    ))}
                                  </div>
                                )}

                                {f.code_heals?.length > 0 && (
                                  <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-950">
                                    <p className="font-extrabold">
                                      Auto-Heal siap memperbaiki {f.code_heal_count} kode peserta &amp;{" "}
                                      {f.class_heal_count} nama kelas korup (contoh 5 pertama):
                                    </p>
                                    <ul className="mt-1.5 space-y-0.5 font-mono">
                                      {f.code_heals.slice(0, 5).map((h, i) => (
                                        <li key={i}>
                                          {h.full_name}: {h.old_code} → <strong>{h.new_code}</strong>
                                          {h.new_class ? ` (${h.old_class} → ${h.new_class})` : ""}
                                        </li>
                                      ))}
                                    </ul>
                                  </div>
                                )}

                                {f.ambiguous_rows?.length > 0 && (
                                  <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-950">
                                    <p className="font-extrabold">
                                      Baris Konflik / Nama Kembar (dilewati agar tidak salah menimpa):
                                    </p>
                                    <ul className="mt-1.5 space-y-0.5 font-mono">
                                      {f.ambiguous_rows.slice(0, 10).map((a, i) => (
                                        <li key={i}>
                                          Baris {a.row_number}: {a.full_name} (kode file: {a.participant_code}, kandidat DB:{" "}
                                          {a.candidate_codes.join(", ")})
                                        </li>
                                      ))}
                                    </ul>
                                  </div>
                                )}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Options + Primary Commit CTA */}
          <div className="p-5 bg-white border rounded-2xl border-school-line flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-wrap gap-4 text-xs sm:text-sm font-semibold text-school-navy">
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={options.add_new_students}
                  onChange={(e) => handleOptionChange("add_new_students", e.target.checked)}
                  className="w-4 h-4 accent-school-navy rounded"
                />
                <span>Tambah siswa baru otomatis</span>
              </label>
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={options.auto_heal_codes}
                  onChange={(e) => handleOptionChange("auto_heal_codes", e.target.checked)}
                  className="w-4 h-4 accent-school-navy rounded"
                />
                <span>Auto-perbaiki kode/kelas korup</span>
              </label>
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={options.overwrite_manual}
                  onChange={(e) => handleOptionChange("overwrite_manual", e.target.checked)}
                  className="w-4 h-4 accent-school-navy rounded"
                />
                <span>Timpa nilai edit manual</span>
              </label>
            </div>

            <PrimaryPill
              type="button"
              loading={committing}
              disabled={isLocked || !preview.can_commit || committing || loadingPreview || hasInvalidSubjectName}
              onClick={handleCommit}
              className="w-full sm:w-auto justify-center min-h-[44px] shrink-0"
            >
              {committing ? "Menyimpan Merge..." : "Simpan & Merge Nilai"}
            </PrimaryPill>
          </div>
        </section>
      )}
    </div>
  );
}
