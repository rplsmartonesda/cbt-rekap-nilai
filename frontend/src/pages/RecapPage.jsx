import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Bold, Edit3, Eraser, Maximize2, Minimize2, Plus, RefreshCw, Search, SlidersHorizontal, X } from "lucide-react";
import PrimaryPill from "../components/PrimaryPill";
import LockedBanner from "../components/LockedBanner";
import AttendancePanel from "../components/AttendancePanel";
import { createSubject, getGradeRecap, manualEditScore, moveRecapRows, reorderSubjects, saveRecapStyles } from "../lib/api";
import { isDarkHexColor } from "../lib/colors";

const GRADES = ["X", "XI", "XII"];
const BACKGROUND_PRESETS = ["#FFFFFF", "#FCE7F3", "#FEF08A", "#DCFCE7", "#DBEAFE", "#E2E8F0"];
const TEXT_PRESETS = ["#0B1B33", "#BE123C", "#166534", "#1D4ED8"];
const emptySelection = () => ({ scope: null, studentIds: [], subjectIds: [], cells: [], anchor: null, focus: null });

function visibleStyle(formatting, studentId, subjectId) {
  const style = {};
  const sources = [
    subjectId != null ? formatting?.columns?.[String(subjectId)] : null,
    studentId != null ? formatting?.rows?.[String(studentId)] : null,
    studentId != null && subjectId != null ? formatting?.cells?.[`${studentId}:${subjectId}`] : null,
  ];
  sources.forEach((source) => {
    if (source) Object.entries(source).forEach(([key, value]) => { if (value != null) style[key] = value; });
  });
  if (style.background_color && !style.text_color && isDarkHexColor(style.background_color)) {
    style.text_color = "#FFFFFF";
  }
  return style;
}

function cssStyle(style, fallbackBackground) {
  return {
    backgroundColor: style.background_color || fallbackBackground,
    color: style.text_color,
    fontWeight: style.bold === true ? 700 : style.bold === false ? 400 : undefined,
  };
}

export default function RecapPage({
  activeSession,
  overview,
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
  const highlightEmpty = Boolean(displayPrefs?.highlight_empty_cells);
  const emptyCellColor = displayPrefs?.empty_cell_color || "#F1F5F9";
  const emptyDashClass =
    highlightEmpty && isDarkHexColor(emptyCellColor)
      ? "text-white/55 select-none"
      : "text-school-muted/40 select-none";
  const [grade, setGrade] = useState("X");
  const [viewMode, setViewMode] = useState("CONVERTED"); // CONVERTED | REAL
  const [classFilter, setClassFilter] = useState("");
  const [searchText, setSearchText] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [showNewSubject, setShowNewSubject] = useState(false);
  const [newSubjectName, setNewSubjectName] = useState("");
  const [savingSubject, setSavingSubject] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [selection, setSelection] = useState(emptySelection);
  const [savingFormat, setSavingFormat] = useState(false);
  const [movingRows, setMovingRows] = useState(false);
  const [customBackground, setCustomBackground] = useState("#FCE7F3");
  const [customText, setCustomText] = useState("#BE123C");
  const gridRef = useRef(null);

  // Manual cell edit modal state
  const [editCell, setEditCell] = useState(null); // { student, subject, cell }
  const [editAction, setEditAction] = useState("SET_SCORE");
  const [editValue, setEditValue] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQ(searchText.trim()), 200);
    return () => clearTimeout(t);
  }, [searchText]);

  // Reset filters on session switch, reset class filter on grade switch
  useEffect(() => {
    setClassFilter("");
    setSearchText("");
    setDebouncedQ("");
    setEditCell(null);
    setShowNewSubject(false);
    setNewSubjectName("");
    setSelection(emptySelection());
  }, [activeSession?.id]);

  useEffect(() => {
    setClassFilter("");
    setShowNewSubject(false);
    setNewSubjectName("");
    setSelection(emptySelection());
  }, [grade]);

  useEffect(() => {
    setSelection(emptySelection());
  }, [classFilter, debouncedQ]);

  useEffect(() => {
    if (!isActive) setFullscreen(false);
  }, [isActive]);

  useEffect(() => {
    if (!fullscreen) return undefined;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onEscape = (event) => {
      if (event.key === "Escape" && !editCell) setFullscreen(false);
    };
    window.addEventListener("keydown", onEscape);
    return () => {
      document.body.style.overflow = oldOverflow;
      window.removeEventListener("keydown", onEscape);
    };
  }, [fullscreen, editCell]);

  const handleCreateSubject = async (event) => {
    event.preventDefault();
    const name = newSubjectName.trim();
    if (!name || savingSubject || isLocked || !activeSession) return;
    setSavingSubject(true);
    try {
      await createSubject(activeSession.id, grade, name);
      setShowNewSubject(false);
      setNewSubjectName("");
      onNotify({ tone: "success", title: `Kolom ${name} ditambahkan ke KELAS ${grade}` });
      await loadRecap();
      await onRefreshAll(activeSession.id);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal menambah kolom", message: err.message });
    } finally {
      setSavingSubject(false);
    }
  };

  const loadRecap = useCallback(async () => {
    if (!activeSession) {
      setData(null);
      return;
    }
    setLoading(true);
    try {
      const res = await getGradeRecap(activeSession.id, grade, {
        view_mode: viewMode,
        class_name: classFilter || undefined,
        q: debouncedQ || undefined,
      });
      setData(res);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal memuat rekap nilai", message: err.message });
    } finally {
      setLoading(false);
    }
  }, [activeSession?.id, grade, viewMode, classFilter, debouncedQ, onNotify]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!isActive) return;
    loadRecap();
  }, [isActive, dataVersion, loadRecap]);

  // Escape key & scroll lock for Manual Edit Modal
  useEffect(() => {
    if (!editCell) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => {
      if (e.key === "Escape" && !savingEdit) setEditCell(null);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [editCell, savingEdit]);

  const openEditModal = (student, subject, cell) => {
    if (isLocked) return;
    setEditCell({ student, subject, cell });
    if (!cell) {
      setEditAction("SET_SCORE");
      setEditValue("");
    } else if (cell.is_tu) {
      setEditAction("SET_TU");
      setEditValue(cell.real_value || "");
    } else {
      setEditAction("SET_SCORE");
      setEditValue(cell.real_value || cell.display_value || "");
    }
  };

  const handleSaveManual = async (e) => {
    e.preventDefault();
    if (!editCell || !activeSession || savingEdit) return;
    setSavingEdit(true);
    try {
      await manualEditScore(activeSession.id, {
        student_id: editCell.student.student_id,
        subject_id: editCell.subject.id,
        action: editAction,
        score_real: editAction === "SET_SCORE" ? editValue.trim() : null,
      });
      setEditCell(null);
      onNotify({ tone: "success", title: "Sel nilai diperbarui secara manual" });
      await loadRecap();
      await onRefreshAll(activeSession.id);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal menyimpan edit manual", message: err.message });
    } finally {
      setSavingEdit(false);
    }
  };

  const selectCell = (rowIndex, columnIndex, event = {}) => {
    if (!data?.rows[rowIndex] || !data?.subjects[columnIndex]) return;
    const cell = { student_id: data.rows[rowIndex].student_id, subject_id: data.subjects[columnIndex].id };
    setSelection((previous) => {
      if (event.shiftKey && previous.scope === "CELL" && previous.anchor) {
        const firstRow = Math.min(previous.anchor.row, rowIndex);
        const lastRow = Math.max(previous.anchor.row, rowIndex);
        const firstColumn = Math.min(previous.anchor.column, columnIndex);
        const lastColumn = Math.max(previous.anchor.column, columnIndex);
        const cells = [];
        for (let row = firstRow; row <= lastRow; row += 1) {
          for (let column = firstColumn; column <= lastColumn; column += 1) {
            cells.push({ student_id: data.rows[row].student_id, subject_id: data.subjects[column].id });
          }
        }
        return { scope: "CELL", cells, studentIds: [], subjectIds: [], anchor: previous.anchor, focus: { row: rowIndex, column: columnIndex } };
      }
      if ((event.ctrlKey || event.metaKey) && previous.scope === "CELL") {
        const key = `${cell.student_id}:${cell.subject_id}`;
        const exists = previous.cells.some((item) => `${item.student_id}:${item.subject_id}` === key);
        return {
          ...previous,
          cells: exists ? previous.cells.filter((item) => `${item.student_id}:${item.subject_id}` !== key) : [...previous.cells, cell],
          anchor: { row: rowIndex, column: columnIndex },
          focus: { row: rowIndex, column: columnIndex },
        };
      }
      return { scope: "CELL", cells: [cell], studentIds: [], subjectIds: [], anchor: { row: rowIndex, column: columnIndex }, focus: { row: rowIndex, column: columnIndex } };
    });
    gridRef.current?.focus({ preventScroll: true });
  };

  const selectRow = (rowIndex, event = {}) => {
    if (!data?.rows[rowIndex]) return;
    const id = data.rows[rowIndex].student_id;
    setSelection((previous) => {
      if (event.shiftKey && previous.scope === "ROW" && previous.anchor) {
        const start = Math.min(previous.anchor.row, rowIndex);
        const end = Math.max(previous.anchor.row, rowIndex);
        return { scope: "ROW", studentIds: data.rows.slice(start, end + 1).map((row) => row.student_id), subjectIds: [], cells: [], anchor: previous.anchor };
      }
      if ((event.ctrlKey || event.metaKey) && previous.scope === "ROW") {
        return { ...previous, studentIds: previous.studentIds.includes(id) ? previous.studentIds.filter((item) => item !== id) : [...previous.studentIds, id], anchor: { row: rowIndex } };
      }
      return { scope: "ROW", studentIds: [id], subjectIds: [], cells: [], anchor: { row: rowIndex } };
    });
    gridRef.current?.focus({ preventScroll: true });
  };

  const selectColumn = (columnIndex, event = {}) => {
    if (!data?.subjects[columnIndex]) return;
    const id = data.subjects[columnIndex].id;
    setSelection((previous) => {
      if (event.shiftKey && previous.scope === "COLUMN" && previous.anchor) {
        const start = Math.min(previous.anchor.column, columnIndex);
        const end = Math.max(previous.anchor.column, columnIndex);
        return { scope: "COLUMN", subjectIds: data.subjects.slice(start, end + 1).map((subject) => subject.id), studentIds: [], cells: [], anchor: previous.anchor };
      }
      if ((event.ctrlKey || event.metaKey) && previous.scope === "COLUMN") {
        return { ...previous, subjectIds: previous.subjectIds.includes(id) ? previous.subjectIds.filter((item) => item !== id) : [...previous.subjectIds, id], anchor: { column: columnIndex } };
      }
      return { scope: "COLUMN", subjectIds: [id], studentIds: [], cells: [], anchor: { column: columnIndex } };
    });
    gridRef.current?.focus({ preventScroll: true });
  };

  const selectionCount = selection.scope === "ROW" ? selection.studentIds.length
    : selection.scope === "COLUMN" ? selection.subjectIds.length : selection.cells.length;

  const applyFormatting = async (changes) => {
    if (!selectionCount || selectionCount > 5000 || savingFormat || isLocked) return;
    setSavingFormat(true);
    try {
      await saveRecapStyles(activeSession.id, {
        grade_level: grade,
        scope: selection.scope,
        student_ids: selection.studentIds,
        subject_ids: selection.subjectIds,
        cells: selection.cells,
        ...changes,
      });
      await loadRecap();
    } catch (error) {
      onNotify({ tone: "error", title: "Gagal menyimpan format", message: error.message });
    } finally {
      setSavingFormat(false);
    }
  };

  const moveSelectedRows = async (direction) => {
    if (selection.scope !== "ROW" || !selection.studentIds.length || movingRows || classFilter || debouncedQ || isLocked) return;
    setMovingRows(true);
    try {
      const result = await moveRecapRows(activeSession.id, { grade_level: grade, student_ids: selection.studentIds, direction });
      if (result.moved) {
        setSelection((current) => ({ ...current, anchor: null }));
        await loadRecap();
      }
    } catch (error) {
      onNotify({ tone: "error", title: "Gagal memindahkan baris", message: error.message });
    } finally {
      setMovingRows(false);
    }
  };

  const moveSelectedColumns = async (direction) => {
    if (selection.scope !== "COLUMN" || !selection.subjectIds.length || movingRows || isLocked || !data) return;
    const ordered = data.subjects.map((subject) => subject.id);
    const before = ordered.join(",");
    const selected = new Set(selection.subjectIds);
    const indices = direction === "LEFT" ? [...ordered.keys()].slice(1) : [...ordered.keys()].slice(0, -1).reverse();
    for (const index of indices) {
      if (direction === "LEFT" && selected.has(ordered[index]) && !selected.has(ordered[index - 1])) {
        [ordered[index - 1], ordered[index]] = [ordered[index], ordered[index - 1]];
      } else if (direction === "RIGHT" && selected.has(ordered[index]) && !selected.has(ordered[index + 1])) {
        [ordered[index], ordered[index + 1]] = [ordered[index + 1], ordered[index]];
      }
    }
    if (ordered.join(",") === before) return;
    setMovingRows(true);
    try {
      await reorderSubjects(activeSession.id, grade, ordered);
      setSelection((current) => ({ ...current, anchor: { column: ordered.indexOf(current.subjectIds[0]) } }));
      await loadRecap();
    } catch (error) {
      onNotify({ tone: "error", title: "Gagal memindahkan kolom", message: error.message });
    } finally {
      setMovingRows(false);
    }
  };

  const editSelectedCell = () => {
    if (selection.scope !== "CELL" || selection.cells.length !== 1 || isLocked) return;
    const target = selection.cells[0];
    const row = data?.rows.find((item) => item.student_id === target.student_id);
    const subject = data?.subjects.find((item) => item.id === target.subject_id);
    if (row && subject) openEditModal(row, subject, row.cells[String(subject.id)]);
  };

  const handleGridKeyDown = (event) => {
    if (event.target !== gridRef.current || selection.scope !== "CELL" || !selection.cells.length) return;
    if (event.key === "Enter") {
      event.preventDefault();
      editSelectedCell();
      return;
    }
    const offsets = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
    const offset = offsets[event.key];
    if (!offset) return;
    const current = selection.cells[selection.cells.length - 1];
    const rowIndex = selection.focus?.row ?? data.rows.findIndex((row) => row.student_id === current.student_id);
    const columnIndex = selection.focus?.column ?? data.subjects.findIndex((subject) => subject.id === current.subject_id);
    const nextRow = Math.max(0, Math.min(data.rows.length - 1, rowIndex + offset[0]));
    const nextColumn = Math.max(0, Math.min(data.subjects.length - 1, columnIndex + offset[1]));
    event.preventDefault();
    selectCell(nextRow, nextColumn, { shiftKey: event.shiftKey });
    const cellKey = `${data.rows[nextRow].student_id}:${data.subjects[nextColumn].id}`;
    requestAnimationFrame(() => gridRef.current?.querySelector(`[data-cell-key="${cellKey}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" }));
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

  const gradeCounts = Object.fromEntries(
    (overview?.grades || []).map((g) => [g.grade_level, g.student_count]),
  );
  const selectedCellKeys = new Set(selection.cells.map((cell) => `${cell.student_id}:${cell.subject_id}`));
  const selectedRows = new Set(selection.studentIds);
  const selectedColumns = new Set(selection.subjectIds);

  const pageContent = (
    <div className={fullscreen
      ? "fixed inset-0 z-[80] space-y-4 overflow-y-auto bg-school-paper px-4 py-4 text-school-navy sm:px-6"
      : "space-y-6 animate-view-enter"}>
      {/* Header & Grade Segmented Tabs */}
      <section className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-[clamp(1.6rem,2.6vw,2.15rem)] font-extrabold leading-tight tracking-[-0.03em] text-school-navy">
            Rekap Nilai
          </h1>
          <p className={`mt-2 text-sm text-school-muted ${fullscreen ? "hidden" : ""}`}>
            {isLocked
              ? "Mode Arsip Read-Only: Anda tetap dapat memfilter, mencari siswa, dan melihat perbandingan Nilai Real & Konversi."
              : "Pilih sel, baris, atau kolom untuk menata warna dan urutan. Klik dua kali sel untuk mengubah nilai."}
          </p>
        </div>

        {/* Grade Pill Tabs */}
        <div className="flex flex-wrap items-center gap-2 sm:self-start">
        <div className="grid grid-cols-3 sm:inline-flex w-full sm:w-auto p-1 bg-white border rounded-full border-school-line">
          {GRADES.map((g) => {
            const active = grade === g;
            return (
              <button
                key={g}
                type="button"
                disabled={savingFormat || movingRows}
                onClick={() => setGrade(g)}
                className={`inline-flex items-center justify-center gap-1.5 sm:gap-2 px-2.5 sm:px-4 py-2 min-h-[40px] rounded-full text-xs sm:text-sm font-extrabold transition-colors ${
                  active
                    ? "bg-school-navy text-white"
                    : "text-school-muted hover:text-school-navy hover:bg-school-paper"
                }`}
              >
                <span className="truncate">KELAS {g}</span>
                <span
                  className={`text-[10px] sm:text-[11px] px-1.5 sm:px-2 py-0.5 rounded-full font-extrabold tabular-nums ${
                    active ? "bg-school-yellow text-school-navy" : "bg-school-paper text-school-muted"
                  }`}
                >
                  {gradeCounts[g] ?? 0}
                </span>
              </button>
            );
          })}
        </div>
        <button
          type="button"
          onClick={() => setFullscreen((value) => !value)}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-full border border-school-line bg-white px-4 text-xs font-extrabold text-school-navy hover:border-school-navy/40 focus-visible:outline-2 focus-visible:outline-school-yellow"
          aria-label={fullscreen ? "Keluar dari tampilan penuh rekap" : "Buka tampilan penuh rekap"}
        >
          {fullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          {fullscreen ? "Keluar layar penuh" : "Layar penuh"}
        </button>
        </div>
      </section>

      {/* Read-Only Banner when locked */}
      <LockedBanner
        session={activeSession}
        onUnlock={onUnlockSession}
        detail="Edit manual sel nilai dinonaktifkan selama sesi terkunci. Filter kelas, pencarian, dan toggle Real/Konversi tetap aktif penuh."
      />

      {!fullscreen && (
        <AttendancePanel
          key={activeSession.id}
          sessionId={activeSession.id}
          isLocked={isLocked}
          isActive={isActive}
          dataVersion={dataVersion}
          onChange={onRefreshAll}
          onNotify={onNotify}
        />
      )}

      {!isLocked && !fullscreen && (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => setShowNewSubject((open) => !open)}
            className="inline-flex items-center gap-2 rounded-full border border-school-line bg-white px-4 py-2 text-sm font-extrabold text-school-navy hover:border-school-yellow"
          >
            <Plus className="h-4 w-4" /> Tambah Kolom KELAS {grade}
          </button>
          {showNewSubject && (
            <form onSubmit={handleCreateSubject} className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
              <input
                autoFocus
                type="text"
                maxLength={100}
                value={newSubjectName}
                onChange={(event) => setNewSubjectName(event.target.value)}
                placeholder="Nama mapel baru"
                aria-label="Nama kolom baru"
                className="min-w-0 flex-1 rounded-xl border border-school-line bg-white px-3 py-2 text-sm text-school-navy focus:border-school-yellow focus:outline-none sm:w-56"
              />
              <button
                type="submit"
                disabled={!newSubjectName.trim() || savingSubject}
                className="rounded-xl bg-school-navy px-4 py-2 text-sm font-extrabold text-white disabled:opacity-50"
              >
                {savingSubject ? "Menyimpan..." : "Tambah"}
              </button>
            </form>
          )}
        </div>
      )}

      {/* Toolbar: View Mode Toggle + Quick Jump + Class Filter + Search */}
      <section className="p-3.5 bg-white border rounded-2xl border-school-line flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center">
          {/* View Mode Segmented Pill + Quick Jump to Conversion Settings */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex flex-1 sm:flex-none p-1 rounded-full bg-school-paper border border-school-line">
              {[
                ["CONVERTED", "Nilai Konversi"],
                ["REAL", "Nilai Real"],
              ].map(([mode, lbl]) => {
                const active = viewMode === mode;
                return (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => setViewMode(mode)}
                    className={`flex-1 sm:flex-none px-3.5 py-1.5 min-h-[36px] text-xs font-extrabold rounded-full transition-colors ${
                      active ? "bg-school-navy text-school-yellow" : "text-school-muted hover:text-school-navy"
                    }`}
                  >
                    {lbl}
                  </button>
                );
              })}
            </div>

            {onGoToConversion && !fullscreen && (
              <button
                type="button"
                onClick={onGoToConversion}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 min-h-[38px] rounded-full text-xs font-extrabold text-school-navy bg-school-yellow-tint border border-school-yellow/80 hover:bg-school-yellow/60 transition-colors shrink-0"
              >
                <SlidersHorizontal className="w-3.5 h-3.5" strokeWidth={2.4} />
                <span>Atur Konversi</span>
                <ArrowRight className="w-3.5 h-3.5" strokeWidth={2.5} />
              </button>
            )}
          </div>

          {/* Class Filter */}
          <select
            value={classFilter}
            onChange={(e) => setClassFilter(e.target.value)}
            className="w-full sm:w-auto px-3.5 py-2 min-h-[40px] text-xs sm:text-sm font-bold rounded-full border border-school-line bg-white text-school-navy focus:outline-none focus:border-school-yellow"
          >
            <option value="">Semua Kelas ({data?.classes?.length || 0})</option>
            {(data?.classes || []).map((cls) => (
              <option key={cls} value={cls}>
                {cls}
              </option>
            ))}
          </select>

          {/* Search */}
          <div className="relative w-full sm:w-64">
            <Search className="w-4 h-4 text-school-muted absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Cari nama / kode peserta..."
              className="w-full pl-9 pr-8 py-2 min-h-[40px] text-xs sm:text-sm font-semibold rounded-full border border-school-line bg-white text-school-navy placeholder:text-school-muted/70 focus:outline-none focus:border-school-yellow"
            />
            {searchText && (
              <button
                type="button"
                aria-label="Hapus pencarian"
                onClick={() => {
                  setSearchText("");
                  setDebouncedQ("");
                }}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 rounded-full text-school-muted hover:text-school-navy hover:bg-school-paper"
              >
                <X className="w-3.5 h-3.5" strokeWidth={2.5} />
              </button>
            )}
          </div>
        </div>

        <div className="flex items-center justify-between lg:justify-end gap-3 text-xs font-bold text-school-muted tabular-nums">
          <span>
            Menampilkan <strong className="text-school-navy">{data?.filtered_students ?? 0}</strong> /{" "}
            {data?.total_students ?? 0} siswa
          </span>
          <button
            type="button"
            onClick={loadRecap}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 min-h-[36px] rounded-full border border-school-line bg-school-paper text-school-navy hover:border-school-navy/40 shrink-0"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Muat Ulang</span>
          </button>
        </div>
      </section>

      {/* Selection and formatting tools stay close to the matrix. */}
      <section className="rounded-2xl border border-school-line bg-white p-3.5 sm:p-4" aria-label="Alat penataan rekap">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-sm font-extrabold text-school-navy">
              {selectionCount ? `${selectionCount} ${selection.scope === "ROW" ? "baris" : selection.scope === "COLUMN" ? "kolom" : "sel"} dipilih` : "Pilih bagian tabel untuk ditata"}
            </p>
            <p className="mt-0.5 text-xs text-school-muted">Klik sel, nomor baris, atau judul mapel. Shift memilih rentang; Ctrl menambah pilihan.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={editSelectedCell} disabled={isLocked || selection.scope !== "CELL" || selection.cells.length !== 1}
              className="inline-flex items-center gap-1.5 rounded-xl border border-school-line px-3 py-2 text-xs font-bold text-school-navy hover:bg-school-paper disabled:cursor-not-allowed disabled:opacity-40">
              <Edit3 className="h-3.5 w-3.5" /> Edit nilai
            </button>
            {selection.scope === "ROW" && <button type="button" onClick={() => moveSelectedRows("UP")} disabled={isLocked || movingRows || !selectionCount || Boolean(classFilter || debouncedQ)}
              title={classFilter || debouncedQ ? "Hapus filter untuk mengatur urutan seluruh tingkat" : "Pindah satu baris ke atas"}
              className="inline-flex items-center gap-1 rounded-xl border border-school-line px-3 py-2 text-xs font-bold text-school-navy hover:bg-school-paper disabled:cursor-not-allowed disabled:opacity-40">
              <ArrowUp className="h-3.5 w-3.5" /> Naik
            </button>}
            {selection.scope === "ROW" && <button type="button" onClick={() => moveSelectedRows("DOWN")} disabled={isLocked || movingRows || !selectionCount || Boolean(classFilter || debouncedQ)}
              title={classFilter || debouncedQ ? "Hapus filter untuk mengatur urutan seluruh tingkat" : "Pindah satu baris ke bawah"}
              className="inline-flex items-center gap-1 rounded-xl border border-school-line px-3 py-2 text-xs font-bold text-school-navy hover:bg-school-paper disabled:cursor-not-allowed disabled:opacity-40">
              <ArrowDown className="h-3.5 w-3.5" /> Turun
            </button>}
            {selection.scope === "COLUMN" && <button type="button" onClick={() => moveSelectedColumns("LEFT")} disabled={isLocked || movingRows || !selectionCount}
              className="inline-flex items-center gap-1 rounded-xl border border-school-line px-3 py-2 text-xs font-bold text-school-navy hover:bg-school-paper disabled:opacity-40"><ArrowLeft className="h-3.5 w-3.5" /> Kiri</button>}
            {selection.scope === "COLUMN" && <button type="button" onClick={() => moveSelectedColumns("RIGHT")} disabled={isLocked || movingRows || !selectionCount}
              className="inline-flex items-center gap-1 rounded-xl border border-school-line px-3 py-2 text-xs font-bold text-school-navy hover:bg-school-paper disabled:opacity-40"><ArrowRight className="h-3.5 w-3.5" /> Kanan</button>}
            <button type="button" onClick={() => setSelection(emptySelection())} disabled={!selectionCount}
              className="rounded-xl border border-school-line px-3 py-2 text-xs font-bold text-school-muted hover:bg-school-paper disabled:opacity-40">Batal pilih</button>
          </div>
        </div>
        {selectionCount > 0 && !isLocked && (
          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3 border-t border-school-line pt-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-xs font-bold text-school-muted">Latar</span>
              {BACKGROUND_PRESETS.map((color) => (
                <button key={color} type="button" onClick={() => applyFormatting({ background_color: color })} disabled={savingFormat || selectionCount > 5000}
                  aria-label={`Warna latar ${color}`} title={color}
                  className="h-7 w-7 rounded-md border border-school-navy/20 ring-offset-2 hover:ring-2 hover:ring-school-yellow focus-visible:ring-2 focus-visible:ring-school-yellow disabled:opacity-40"
                  style={{ backgroundColor: color }} />
              ))}
              <input type="color" value={customBackground} onChange={(event) => setCustomBackground(event.target.value)} aria-label="Pilih warna latar khusus" className="h-8 w-9 cursor-pointer rounded border border-school-line bg-white p-0.5" />
              <button type="button" onClick={() => applyFormatting({ background_color: customBackground })} disabled={savingFormat || selectionCount > 5000}
                aria-label="Terapkan warna latar khusus"
                className="rounded-lg border border-school-line px-2 py-1.5 text-[11px] font-bold text-school-navy hover:bg-school-paper disabled:opacity-40">Terapkan</button>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-xs font-bold text-school-muted">Teks</span>
              {TEXT_PRESETS.map((color) => (
                <button key={color} type="button" onClick={() => applyFormatting({ text_color: color })} disabled={savingFormat || selectionCount > 5000}
                  aria-label={`Warna teks ${color}`} title={color}
                  className="h-7 w-7 rounded-full border border-school-navy/20 ring-offset-2 hover:ring-2 hover:ring-school-yellow focus-visible:ring-2 focus-visible:ring-school-yellow disabled:opacity-40"
                  style={{ backgroundColor: color }} />
              ))}
              <input type="color" value={customText} onChange={(event) => setCustomText(event.target.value)} aria-label="Pilih warna teks khusus" className="h-8 w-9 cursor-pointer rounded border border-school-line bg-white p-0.5" />
              <button type="button" onClick={() => applyFormatting({ text_color: customText })} disabled={savingFormat || selectionCount > 5000}
                aria-label="Terapkan warna teks khusus"
                className="rounded-lg border border-school-line px-2 py-1.5 text-[11px] font-bold text-school-navy hover:bg-school-paper disabled:opacity-40">Terapkan</button>
            </div>
            <button type="button" onClick={() => applyFormatting({ bold: true })} disabled={savingFormat || selectionCount > 5000}
              className="inline-flex items-center gap-1 rounded-lg border border-school-line px-2.5 py-1.5 text-xs font-bold text-school-navy hover:bg-school-paper disabled:opacity-40"><Bold className="h-4 w-4" /> Tebal</button>
            <button type="button" onClick={() => applyFormatting({ bold: false })} disabled={savingFormat || selectionCount > 5000}
              className="rounded-lg border border-school-line px-2.5 py-1.5 text-xs font-bold text-school-navy hover:bg-school-paper disabled:opacity-40">Normal</button>
            <button type="button" onClick={() => applyFormatting({ clear: true })} disabled={savingFormat || selectionCount > 5000}
              className="inline-flex items-center gap-1 rounded-lg border border-school-line px-2.5 py-1.5 text-xs font-bold text-school-muted hover:bg-school-paper disabled:opacity-40"><Eraser className="h-4 w-4" /> Hapus format</button>
            <span className="text-[11px] text-school-muted" role="status">{savingFormat ? "Menyimpan format..." : selectionCount > 5000 ? "Pilih maksimal 5.000 sel sekaligus." : "Perubahan langsung tersimpan untuk ekspor."}</span>
          </div>
        )}
      </section>

      {/* Legend */}
      <div className={`flex flex-wrap items-center gap-4 text-xs font-semibold text-school-muted px-1 ${fullscreen ? "hidden" : ""}`}>
        <span className="inline-flex items-center gap-1.5">
          <span className="px-2 py-0.5 rounded-md bg-rose-50 border border-rose-200 text-rose-800 font-extrabold text-[11px]">
            TU
          </span>
          Tidak Ujian (ada di CBT, nilai kosong)
        </span>
        <span className="inline-flex items-center gap-1.5">
          {highlightEmpty ? (
            <span
              className="w-4 h-4 rounded border border-black/15 inline-grid place-items-center font-mono text-[10px]"
              style={{ backgroundColor: emptyCellColor }}
            >
              <span className={emptyDashClass}>—</span>
            </span>
          ) : (
            <span className="font-mono text-school-muted/60">—</span>
          )}
          <span>Kosong (bukan mapel / beda jurusan)</span>
          {onGoToDisplaySettings && (
            <button
              type="button"
              onClick={onGoToDisplaySettings}
              className="underline decoration-school-navy/40 underline-offset-2 text-school-navy font-extrabold hover:text-school-navy-2"
            >
              {highlightEmpty ? "Ubah warna" : "Warnai"}
            </button>
          )}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-school-yellow ring-1 ring-school-navy" />
          Edit Manual
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-sky-500" />
          Bypass Master Import
        </span>
      </div>

      {/* Data-Dense Sticky Matrix Table */}
      <section className="bg-white border rounded-2xl border-school-line overflow-hidden shadow-[0_12px_32px_-24px_rgba(11,27,51,0.35)]">
        {!data || data.rows.length === 0 ? (
          <div className="p-10 text-center text-sm text-school-muted">
            {loading
              ? "Memuat data rekap..."
              : `Belum ada data siswa yang cocok pada KELAS ${grade}.`}
          </div>
        ) : (
          <div ref={gridRef} tabIndex={0} onKeyDown={handleGridKeyDown} aria-label="Tabel rekap nilai, gunakan panah untuk berpindah sel dan Enter untuk edit"
            className={`overflow-auto recap-scroll focus:outline-none ${fullscreen ? "max-h-[calc(100dvh-22rem)] min-h-[45vh]" : "max-h-[65vh]"}`}>
            <table className={`w-max min-w-full border-collapse ${fullscreen ? "text-sm" : "text-xs sm:text-[13px]"}`}>
              <thead className="sticky top-0 z-20">
                <tr className="bg-school-navy text-white">
                  <th className="hidden sm:table-cell sticky left-0 z-30 bg-school-navy w-12 min-w-[3rem] px-2.5 py-3 text-center font-extrabold border-r border-white/10">
                    <button type="button" title="Pilih semua baris yang terlihat" onClick={() => setSelection({ scope: "ROW", studentIds: data.rows.map((row) => row.student_id), subjectIds: [], cells: [], anchor: { row: 0 } })}
                      className="rounded px-1 hover:bg-white/20 focus-visible:outline-2 focus-visible:outline-school-yellow">No</button>
                  </th>
                  <th className="hidden sm:table-cell sticky left-12 z-30 bg-school-navy w-28 min-w-[7rem] px-3 py-3 text-left font-extrabold border-r border-white/10">
                    Kode Peserta
                  </th>
                  <th className="sticky left-0 sm:left-[10rem] z-30 bg-school-navy w-[152px] min-w-[140px] max-w-[160px] sm:w-56 sm:min-w-[14rem] sm:max-w-[14rem] px-2.5 sm:px-3 py-3 text-left font-extrabold border-r border-white/15 shadow-[4px_0_12px_-6px_rgba(0,0,0,0.4)]">
                    Nama Lengkap
                  </th>
                  <th className={`px-3 py-3 text-left font-extrabold border-r border-white/10 min-w-[9rem] sm:min-w-[10.5rem] ${fullscreen ? "hidden sm:table-cell" : ""}`}>
                    Kelas
                  </th>
                  <th scope="col" title="Jumlah status TU yang tersimpan per mapel"
                    className="min-w-[5rem] border-r border-white/10 px-3 py-3 text-center font-extrabold">
                    Total TU
                  </th>
                  {data.subjects.map((sb, columnIndex) => (
                    <th
                      key={sb.id}
                      title={`${sb.display_name} · Mode: ${sb.effective_rule.mode} (${sb.effective_rule.scope})`}
                      onClick={(event) => selectColumn(columnIndex, event)}
                      style={cssStyle(visibleStyle(data.formatting, null, sb.id))}
                      className={`px-3 py-2.5 text-center font-extrabold border-r border-white/10 min-w-[6.5rem] max-w-[9rem] cursor-pointer hover:ring-2 hover:ring-inset hover:ring-school-yellow ${selection.scope === "COLUMN" && selectedColumns.has(sb.id) ? "ring-2 ring-inset ring-school-yellow" : ""}`}
                    >
                      <div className="leading-tight truncate">{sb.display_name}</div>
                      <div className="mt-0.5 text-[10px] font-mono font-bold opacity-80">
                        {sb.effective_rule.mode === "REAL"
                          ? "REAL"
                          : `${sb.effective_rule.mode} ${sb.effective_rule.min_target}-${sb.effective_rule.max_target}`}
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>

              <tbody className="divide-y divide-school-line">
                {data.rows.map((row, rowIndex) => (
                  <tr key={row.student_id} className="group hover:bg-school-yellow-tint/35">
                    <td style={cssStyle(visibleStyle(data.formatting, row.student_id, null), selection.scope === "ROW" && selectedRows.has(row.student_id) ? "#FFF3B0" : undefined)}
                      className="hidden sm:table-cell sticky left-0 z-10 bg-white group-hover:bg-[#FFFBE6] w-12 min-w-[3rem] px-2.5 py-2 text-center font-mono text-school-muted tabular-nums border-r border-school-line">
                      <button type="button" onClick={(event) => selectRow(rowIndex, event)} title="Pilih baris; Shift memilih rentang, Ctrl menambah"
                        className="min-h-7 min-w-7 rounded hover:bg-school-yellow/40 focus-visible:outline-2 focus-visible:outline-school-yellow">{row.no}</button>
                    </td>
                    <td style={cssStyle(visibleStyle(data.formatting, row.student_id, null))} className="hidden sm:table-cell sticky left-12 z-10 bg-white group-hover:bg-[#FFFBE6] w-28 min-w-[7rem] px-3 py-2 font-mono font-bold text-school-navy tabular-nums border-r border-school-line">
                      {row.participant_code}
                    </td>
                    <td onClick={(event) => selectRow(rowIndex, event)} title="Pilih baris"
                      style={cssStyle(visibleStyle(data.formatting, row.student_id, null))}
                      className="sticky left-0 sm:left-[10rem] z-10 bg-white group-hover:bg-[#FFFBE6] w-[152px] min-w-[140px] max-w-[160px] sm:w-56 sm:min-w-[14rem] sm:max-w-[14rem] px-2.5 sm:px-3 py-2 font-bold text-school-navy border-r border-school-line shadow-[4px_0_10px_-8px_rgba(11,27,51,0.3)] cursor-pointer">
                      <div className="truncate leading-snug">{row.full_name}</div>
                      <div className="sm:hidden mt-0.5 text-[10px] font-mono font-semibold text-school-muted tabular-nums truncate">
                        {row.participant_code}
                      </div>
                    </td>
                    <td style={cssStyle(visibleStyle(data.formatting, row.student_id, null))} className={`px-3 py-2 text-school-muted whitespace-nowrap border-r border-school-line ${fullscreen ? "hidden sm:table-cell" : ""}`}>
                      {row.class_label_raw}
                    </td>
                    <td title={row.tu_subjects.join(", ")}
                      style={cssStyle(visibleStyle(data.formatting, row.student_id, null))}
                      className={`border-r border-school-line px-3 py-2 text-center font-bold tabular-nums ${row.tu_count ? "text-rose-800" : "text-school-muted"}`}>
                      {row.tu_count}
                    </td>

                    {data.subjects.map((sb, columnIndex) => {
                      const cell = row.cells[String(sb.id)];
                      const tooltip = !cell
                        ? `${sb.display_name}: Kosong (tidak mengikuti / klik untuk isi manual)`
                        : `${sb.display_name} · Tampil: ${cell.display_value} | Real: ${
                            cell.real_value ?? "TU"
                          } | Sumber: ${cell.source_type}${cell.is_bypassed ? " (Bypass Konversi)" : ""}`;
                      const formatted = visibleStyle(data.formatting, row.student_id, sb.id);
                      const selected = selection.scope === "CELL" && selectedCellKeys.has(`${row.student_id}:${sb.id}`);
                      const columnSelected = selection.scope === "COLUMN" && selectedColumns.has(sb.id);
                      const rowSelected = selection.scope === "ROW" && selectedRows.has(row.student_id);

                      return (
                        <td
                          key={sb.id}
                          data-cell-key={`${row.student_id}:${sb.id}`}
                          title={tooltip}
                          onClick={(event) => selectCell(rowIndex, columnIndex, event)}
                          onDoubleClick={() => !isLocked && openEditModal(row, sb, cell)}
                          style={cssStyle(formatted, !cell && highlightEmpty ? emptyCellColor : undefined)}
                          className={`px-2 py-1.5 text-center border-r border-school-line/70 transition-colors relative ${
                            "cursor-cell hover:bg-school-yellow/25"
                          } ${selected ? "outline outline-2 -outline-offset-2 outline-school-yellow" : rowSelected || columnSelected ? "ring-1 ring-inset ring-school-yellow/60" : ""}`}
                        >
                          {!cell ? (
                            <span className={emptyDashClass} style={{ color: formatted.text_color }}>—</span>
                          ) : cell.is_tu ? (
                            <span style={{ backgroundColor: formatted.background_color ? "transparent" : undefined, color: formatted.text_color, fontWeight: formatted.bold === false ? 400 : undefined }}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-rose-50 border border-rose-200 text-rose-800 font-extrabold text-[11px]">
                              TU
                              {cell.source_type === "MANUAL" && (
                                <span className="w-1.5 h-1.5 rounded-full bg-school-navy" />
                              )}
                            </span>
                          ) : (
                            <span style={{ color: formatted.text_color, fontWeight: formatted.bold === false ? 400 : undefined }}
                              className="inline-flex items-center gap-1 font-mono font-bold text-school-navy tabular-nums">
                              <span>{cell.display_value}</span>
                              {cell.source_type === "MANUAL" && (
                                <span
                                  aria-label="Edit manual"
                                  className="w-1.5 h-1.5 rounded-full bg-school-yellow ring-1 ring-school-navy"
                                />
                              )}
                              {cell.is_bypassed && (
                                <span
                                  aria-label="Bypass Master"
                                  className="w-1.5 h-1.5 rounded-full bg-sky-500"
                                />
                              )}
                            </span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Manual Edit Modal (rendered via portal into document.body) */}
      {editCell &&
        createPortal(
          <div className="fixed inset-0 z-[100] flex items-center justify-center p-3 sm:p-6 overflow-y-auto">
            <button
              type="button"
              aria-label="Tutup"
              onClick={() => !savingEdit && setEditCell(null)}
              className="fixed inset-0 bg-school-navy/70 backdrop-blur-[3px] animate-backdrop-in cursor-default"
            />
            <div className="relative w-full max-w-md my-auto animate-dialog-in">
              <div
                aria-hidden
                className="hidden sm:block pointer-events-none absolute -top-2.5 -right-2.5 w-32 h-24 rounded-[26px] bg-school-yellow"
              />
              <div className="relative bg-white rounded-[24px] max-h-[90vh] overflow-y-auto shadow-[0_28px_60px_-20px_rgba(11,27,51,0.55)] border border-school-line/40">
                <div className="px-5 sm:px-6 py-4 sm:py-5 bg-school-navy text-white flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-bold uppercase tracking-[0.08em] text-school-yellow flex items-center gap-1.5">
                      <Edit3 className="w-3.5 h-3.5" />
                      Edit Manual Nilai
                    </p>
                    <h3 className="mt-1 text-base sm:text-lg font-extrabold leading-tight break-words">
                      {editCell.student.full_name}
                    </h3>
                    <p className="text-xs text-white/75 font-mono truncate">
                      {editCell.student.participant_code} · {editCell.subject.display_name}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setEditCell(null)}
                    className="p-2 rounded-full text-white/70 hover:text-white hover:bg-white/10 shrink-0"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <form onSubmit={handleSaveManual} className="p-5 sm:p-6 space-y-4">
                  {editCell.cell && (
                    <p className="text-xs font-semibold text-school-muted bg-school-paper px-3.5 py-2.5 rounded-xl border border-school-line">
                      Nilai saat ini:{" "}
                      <strong className="text-school-navy font-mono">
                        {editCell.cell.real_value ?? "TU"}
                      </strong>{" "}
                      (Sumber: <span className="font-mono">{editCell.cell.source_type}</span>)
                    </p>
                  )}

                  <div className="grid grid-cols-3 gap-2">
                    {[
                      ["SET_SCORE", "Set Nilai"],
                      ["SET_TU", "Set TU"],
                      ["CLEAR", "Kosongkan"],
                    ].map(([act, lbl]) => (
                      <button
                        key={act}
                        type="button"
                        onClick={() => setEditAction(act)}
                        className={`py-2.5 px-2.5 min-h-[44px] text-xs font-extrabold rounded-xl border-2 transition-colors ${
                          editAction === act
                            ? "bg-school-navy text-school-yellow border-school-navy"
                            : "bg-white text-school-navy border-school-line hover:border-school-navy/40"
                        }`}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>

                  {editAction === "SET_SCORE" && (
                    <div>
                      <label className="block text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                        Nilai Real (Angka Desimal Diperbolehkan)
                      </label>
                      <input
                        type="text"
                        inputMode="decimal"
                        required
                        autoFocus
                        value={editValue}
                        onChange={(e) => setEditValue(e.target.value)}
                        placeholder="Contoh: 82.5"
                        className="w-full px-4 py-2.5 min-h-[44px] font-mono text-base font-bold rounded-xl border-2 border-school-yellow bg-white text-school-navy focus:outline-none"
                      />
                      <p className="mt-1 text-[11px] text-school-muted">
                        Nilai disimpan sebagai Nilai Real bersumber <code className="font-mono">MANUAL</code> (terlindungi dari timpa otomatis saat upload `.xls` berikutnya).
                      </p>
                    </div>
                  )}

                  <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-2">
                    <button
                      type="button"
                      onClick={() => setEditCell(null)}
                      disabled={savingEdit}
                      className="w-full sm:w-auto px-5 py-2.5 min-h-[44px] text-xs font-extrabold rounded-full border-2 border-school-line text-school-navy hover:border-school-navy/40"
                    >
                      Batal
                    </button>
                    <PrimaryPill
                      type="submit"
                      loading={savingEdit}
                      disabled={savingEdit || (editAction === "SET_SCORE" && !editValue.trim())}
                      className="w-full sm:w-auto justify-center min-h-[44px]"
                    >
                      Simpan Perubahan
                    </PrimaryPill>
                  </div>
                </form>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
  return fullscreen ? createPortal(pageContent, document.body) : pageContent;
}
