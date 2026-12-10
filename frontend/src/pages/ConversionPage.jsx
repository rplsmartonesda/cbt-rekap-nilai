import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Info, RotateCcw, SlidersHorizontal, Sparkles, Trash2 } from "lucide-react";
import Highlight from "../components/Highlight";
import PrimaryPill from "../components/PrimaryPill";
import ConfirmModal from "../components/ConfirmModal";
import LockedBanner from "../components/LockedBanner";
import BulkGradeConversion from "../components/BulkGradeConversion";
import {
  deleteConversionRule,
  getConversions,
  previewConversionSimulator,
  saveConversionRule,
} from "../lib/api";

const GRADES = ["X", "XI", "XII"];

const EMPTY_FORM = {
  mode: "REAL",
  min_target: "80",
  max_target: "90",
  min_real_override: "",
  max_real_override: "",
  decimal_places: 0,
  zero_as_tu: false,
};

function ruleToForm(rule) {
  if (!rule) return { ...EMPTY_FORM };
  return {
    mode: rule.mode || "REAL",
    min_target: rule.min_target ?? "80",
    max_target: rule.max_target ?? "90",
    min_real_override: rule.min_real_override ?? "",
    max_real_override: rule.max_real_override ?? "",
    decimal_places: rule.decimal_places ?? 0,
    zero_as_tu: Boolean(rule.zero_as_tu),
  };
}

export default function ConversionPage({
  activeSession,
  isActive = true,
  dataVersion = 0,
  embedded = false,
  onRefreshAll,
  onUnlockSession,
  onNotify,
}) {
  const isLocked = Boolean(activeSession?.is_locked);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [editorView, setEditorView] = useState("bulk");

  // Scope selection: GLOBAL | GRADE | SUBJECT
  const [scope, setScope] = useState("GLOBAL");
  const [selectedGrade, setSelectedGrade] = useState("X");
  const [selectedSubjectId, setSelectedSubjectId] = useState(null);

  const [form, setForm] = useState({ ...EMPTY_FORM });
  const formDirtyRef = useRef(false);
  const lastScopeKeyRef = useRef("");
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);

  // Live Preview Simulator
  const [simGrade, setSimGrade] = useState("X");
  const [simSubjectId, setSimSubjectId] = useState(null);
  const [simResult, setSimResult] = useState(null);
  const [simLoading, setSimLoading] = useState(false);

  const updateForm = useCallback((updater) => {
    formDirtyRef.current = true;
    setForm(updater);
  }, []);

  const loadConversions = useCallback(async () => {
    if (!activeSession) {
      setData(null);
      return;
    }
    setLoading(true);
    try {
      const res = await getConversions(activeSession.id);
      setData(res);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal memuat aturan konversi", message: err.message });
    } finally {
      setLoading(false);
    }
  }, [activeSession?.id, onNotify]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    formDirtyRef.current = false;
    lastScopeKeyRef.current = "";
    setDeleteTarget(null);
  }, [activeSession?.id]);

  useEffect(() => {
    if (!isActive) return;
    loadConversions();
  }, [isActive, dataVersion, loadConversions]);

  const rules = data?.rules || [];
  const subjectsAll = data?.effective_by_subject || [];

  const subjectsForSelectedGrade = useMemo(
    () => subjectsAll.filter((s) => s.grade_level === selectedGrade),
    [subjectsAll, selectedGrade],
  );

  const subjectsForSimGrade = useMemo(
    () => subjectsAll.filter((s) => s.grade_level === simGrade),
    [subjectsAll, simGrade],
  );

  // Keep selectedSubjectId valid
  useEffect(() => {
    if (subjectsForSelectedGrade.length === 0) {
      setSelectedSubjectId(null);
    } else if (!subjectsForSelectedGrade.some((s) => s.subject_id === selectedSubjectId)) {
      setSelectedSubjectId(subjectsForSelectedGrade[0].subject_id);
    }
  }, [subjectsForSelectedGrade, selectedSubjectId]);

  // Keep simulator subject synced
  useEffect(() => {
    if (scope === "SUBJECT" && selectedSubjectId) {
      setSimGrade(selectedGrade);
      setSimSubjectId(selectedSubjectId);
      return;
    }
    if (scope === "GRADE") {
      setSimGrade(selectedGrade);
    }
  }, [scope, selectedGrade, selectedSubjectId]);

  useEffect(() => {
    if (subjectsForSimGrade.length === 0) {
      setSimSubjectId(null);
    } else if (!subjectsForSimGrade.some((s) => s.subject_id === simSubjectId)) {
      setSimSubjectId(subjectsForSimGrade[0].subject_id);
    }
  }, [subjectsForSimGrade, simSubjectId]);

  // Find explicit stored rule for current scope selection
  const currentStoredRule = useMemo(() => {
    if (scope === "GLOBAL") {
      return rules.find((r) => r.scope === "GLOBAL") || null;
    }
    if (scope === "GRADE") {
      return rules.find((r) => r.scope === "GRADE" && r.grade_level === selectedGrade) || null;
    }
    return rules.find((r) => r.scope === "SUBJECT" && r.subject_id === selectedSubjectId) || null;
  }, [rules, scope, selectedGrade, selectedSubjectId]);

  // Populate form whenever scope/selection changes or when not dirty with user draft edits
  useEffect(() => {
    const scopeKey = `${activeSession?.id || ""}:${scope}:${selectedGrade}:${selectedSubjectId || ""}`;
    if (lastScopeKeyRef.current !== scopeKey) {
      lastScopeKeyRef.current = scopeKey;
      formDirtyRef.current = false;
    } else if (formDirtyRef.current) {
      return;
    }

    if (currentStoredRule) {
      setForm(ruleToForm(currentStoredRule));
    } else if (scope === "SUBJECT" && selectedSubjectId) {
      const subj = subjectsAll.find((s) => s.subject_id === selectedSubjectId);
      setForm(ruleToForm(subj?.effective_rule));
    } else if (scope === "GRADE") {
      const globalRule = rules.find((r) => r.scope === "GLOBAL");
      setForm(ruleToForm(globalRule));
    } else {
      setForm({ ...EMPTY_FORM });
    }
  }, [activeSession?.id, currentStoredRule, scope, selectedGrade, selectedSubjectId, rules, subjectsAll]);

  // Live debounced simulator preview against current draft form (only when tab is active)
  useEffect(() => {
    if (!isActive || editorView !== "advanced" || !activeSession || !simSubjectId) {
      if (!simSubjectId) setSimResult(null);
      return;
    }
    // Skip invalid drafts while typing
    if (form.mode !== "REAL" && (!form.min_target.trim() || !form.max_target.trim())) {
      return;
    }

    const timer = setTimeout(async () => {
      setSimLoading(true);
      try {
        const res = await previewConversionSimulator(activeSession.id, {
          subject_id: simSubjectId,
          mode: form.mode,
          min_target: form.mode === "REAL" ? null : form.min_target.trim(),
          max_target: form.mode === "REAL" ? null : form.max_target.trim(),
          min_real_override:
            form.mode === "LINEAR" && form.min_real_override.trim()
              ? form.min_real_override.trim()
              : null,
          max_real_override:
            form.mode === "LINEAR" && form.max_real_override.trim()
              ? form.max_real_override.trim()
              : null,
          decimal_places: Number(form.decimal_places),
          zero_as_tu: Boolean(form.zero_as_tu),
          sample_limit: 10,
        });
        setSimResult(res);
      } catch {
        // Ignore transient invalid input while user is mid-typing
      } finally {
        setSimLoading(false);
      }
    }, 240);

    return () => clearTimeout(timer);
  }, [isActive, editorView, activeSession, simSubjectId, form]);

  const handleSaveRule = async (e) => {
    e.preventDefault();
    if (!activeSession || saving) return;
    if (scope === "SUBJECT" && !selectedSubjectId) return;

    setSaving(true);
    try {
      await saveConversionRule(activeSession.id, {
        scope,
        grade_level: scope === "GRADE" ? selectedGrade : null,
        subject_id: scope === "SUBJECT" ? selectedSubjectId : null,
        mode: form.mode,
        min_target: form.mode === "REAL" ? null : form.min_target.trim(),
        max_target: form.mode === "REAL" ? null : form.max_target.trim(),
        min_real_override:
          form.mode === "LINEAR" && form.min_real_override.trim()
            ? form.min_real_override.trim()
            : null,
        max_real_override:
          form.mode === "LINEAR" && form.max_real_override.trim()
            ? form.max_real_override.trim()
            : null,
        decimal_places: Number(form.decimal_places),
        zero_as_tu: Boolean(form.zero_as_tu),
      });
      formDirtyRef.current = false;
      onNotify({
        tone: "success",
        title: "Aturan konversi disimpan",
        message: "Nilai konversi di Tabel Rekap & Export langsung menyesuaikan secara non-destruktif.",
      });
      await loadConversions();
      await onRefreshAll(activeSession.id);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal menyimpan aturan", message: err.message });
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmDeleteRule = async () => {
    if (!deleteTarget || !activeSession) return;
    setDeleting(true);
    try {
      await deleteConversionRule(activeSession.id, deleteTarget.id);
      formDirtyRef.current = false;
      setDeleteTarget(null);
      onNotify({ tone: "info", title: "Override aturan dihapus (kembali ke aturan turunan)" });
      await loadConversions();
      await onRefreshAll(activeSession.id);
    } catch (err) {
      onNotify({ tone: "error", title: "Gagal menghapus aturan", message: err.message });
    } finally {
      setDeleting(false);
    }
  };

  if (!activeSession) {
    return (
      <div className="p-8 bg-white border rounded-2xl border-school-line text-center">
        <p className="text-base font-extrabold text-school-navy">Belum ada sesi ujian aktif.</p>
      </div>
    );
  }

  return (
    <div className={embedded ? "space-y-6" : "space-y-8 animate-view-enter"}>
      <section>
        {embedded ? (
          <h2 className="text-xl sm:text-2xl font-extrabold leading-tight tracking-[-0.02em] text-school-navy">
            Aturan Konversi Nilai
          </h2>
        ) : (
          <h1 className="text-[clamp(1.85rem,3.6vw,2.75rem)] font-extrabold leading-[1.06] tracking-[-0.03em] text-school-navy">
            Aturan <Highlight>Konversi</Highlight> Nilai
          </h1>
        )}
        <p className="mt-1.5 max-w-[68ch] text-xs sm:text-sm leading-relaxed text-school-muted">
          Nilai asli tetap tersimpan. Rekap dan Excel menampilkan hasil sesuai aturan yang Anda pilih.
          Aturan khusus mapel didahulukan dari aturan kelas.
        </p>
      </section>

      <LockedBanner
        session={activeSession}
        onUnlock={onUnlockSession}
        detail="Penyimpanan dan penghapusan aturan konversi dinonaktifkan karena sesi terkunci. Anda tetap dapat melihat aturan aktif dan mencoba Live Preview Simulator."
      />

      <nav aria-label="Cara mengatur konversi" className="grid gap-2 rounded-2xl border border-school-line bg-white p-2 sm:grid-cols-2">
        <button
          type="button"
          aria-current={editorView === "bulk" ? "page" : undefined}
          onClick={() => setEditorView("bulk")}
          className={`rounded-xl px-4 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-school-yellow ${editorView === "bulk" ? "bg-school-navy text-white" : "text-school-navy hover:bg-school-paper"}`}
        >
          <span className="block text-sm font-extrabold">Semua kelas sekaligus</span>
          <span className={`mt-0.5 block text-xs ${editorView === "bulk" ? "text-white/70" : "text-school-muted"}`}>Satu mode, batas nilai per kelas</span>
        </button>
        <button
          type="button"
          aria-current={editorView === "advanced" ? "page" : undefined}
          onClick={() => setEditorView("advanced")}
          className={`rounded-xl px-4 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-school-yellow ${editorView === "advanced" ? "bg-school-navy text-white" : "text-school-navy hover:bg-school-paper"}`}
        >
          <span className="block text-sm font-extrabold">Aturan khusus &amp; simulasi</span>
          <span className={`mt-0.5 block text-xs ${editorView === "advanced" ? "text-white/70" : "text-school-muted"}`}>Atur satu kelas atau mapel</span>
        </button>
      </nav>

      <div className={editorView === "bulk" ? "" : "hidden"}>
        {data ? (
          <BulkGradeConversion
            activeSession={activeSession}
            rules={rules}
            isLocked={isLocked}
            onSaved={async () => {
              await loadConversions();
              await onRefreshAll(activeSession.id);
            }}
            onNotify={onNotify}
          />
        ) : (
          <div className="rounded-2xl border border-school-line bg-white p-6 text-sm text-school-muted">
            {loading ? "Memuat aturan konversi..." : "Aturan konversi belum tersedia."}
          </div>
        )}
      </div>
      <div className={editorView === "advanced" ? "" : "hidden"}>
      <div className="grid gap-6 lg:grid-cols-12 items-start">
        {/* Left: Rule Editor */}
        <section className="lg:col-span-6 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-5">
          {/* Scope Selector */}
          <div>
            <p className="text-xs font-extrabold uppercase tracking-[0.08em] text-school-muted mb-2">
              1. Pilih Cakupan Aturan
            </p>
            <div className="grid grid-cols-3 gap-1.5 p-1 rounded-2xl bg-school-paper border border-school-line">
              {[
                ["GLOBAL", "Global"],
                ["GRADE", "Per Tingkat"],
                ["SUBJECT", "Override Mapel"],
              ].map(([sc, lbl]) => (
                <button
                  key={sc}
                  type="button"
                  onClick={() => setScope(sc)}
                  className={`py-2 px-3 rounded-xl text-xs sm:text-sm font-extrabold transition-colors ${
                    scope === sc
                      ? "bg-school-navy text-white"
                      : "text-school-muted hover:text-school-navy"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {/* Grade Picker (when GRADE or SUBJECT) */}
          {scope !== "GLOBAL" && (
            <div className="flex flex-wrap items-center gap-2">
              {GRADES.map((g) => {
                const hasGradeOverride = rules.some((r) => r.scope === "GRADE" && r.grade_level === g);
                return (
                  <button
                    key={g}
                    type="button"
                    onClick={() => setSelectedGrade(g)}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-extrabold border transition-colors ${
                      selectedGrade === g
                        ? "bg-school-navy text-school-yellow border-school-navy"
                        : "bg-white text-school-navy border-school-line hover:border-school-navy/40"
                    }`}
                  >
                    <span>KELAS {g}</span>
                    {hasGradeOverride && (
                      <span className="w-2 h-2 rounded-full bg-school-yellow ring-1 ring-school-navy" />
                    )}
                  </button>
                );
              })}
            </div>
          )}

          {/* Subject Picker (when SUBJECT) */}
          {scope === "SUBJECT" && (
            <div>
              <label className="block text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1.5">
                Pilih Mapel KELAS {selectedGrade}
              </label>
              {subjectsForSelectedGrade.length === 0 ? (
                <p className="p-3 rounded-xl bg-school-paper text-xs text-school-muted">
                  Belum ada mapel di KELAS {selectedGrade}.
                </p>
              ) : (
                <select
                  value={selectedSubjectId ?? ""}
                  onChange={(e) => setSelectedSubjectId(Number(e.target.value))}
                  className="w-full px-3.5 py-2.5 text-sm font-bold rounded-xl border-2 border-school-line bg-white text-school-navy focus:outline-none focus:border-school-yellow"
                >
                  {subjectsForSelectedGrade.map((sb) => {
                    const isOverridden = sb.effective_rule.scope === "SUBJECT";
                    return (
                      <option key={sb.subject_id} value={sb.subject_id}>
                        {sb.display_name} — {isOverridden ? "★ Override Khusus" : `Turunan (${sb.effective_rule.scope})`}
                      </option>
                    );
                  })}
                </select>
              )}
            </div>
          )}

          {/* Current Rule Status Pill */}
          <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-school-paper border border-school-line text-xs">
            <span className="font-bold text-school-navy flex items-center gap-1.5">
              <SlidersHorizontal className="w-3.5 h-3.5" />
              {currentStoredRule ? (
                <span>
                  Status: <strong className="text-emerald-800">Aturan khusus tersimpan</strong> ({currentStoredRule.mode})
                </span>
              ) : (
                <span className="text-school-muted">
                  Status: Belum ada override khusus (mengikuti aturan turunan)
                </span>
              )}
            </span>
            {currentStoredRule && (
              <button
                type="button"
                disabled={isLocked}
                onClick={() => !isLocked && setDeleteTarget(currentStoredRule)}
                title={isLocked ? "Buka kunci sesi terlebih dahulu" : "Reset override"}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-rose-50 border border-rose-200 text-rose-800 font-extrabold hover:bg-rose-100 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <RotateCcw className="w-3 h-3" />
                Reset Override
              </button>
            )}
          </div>

          {/* Form Parameters */}
          <form onSubmit={handleSaveRule} className="space-y-4">
            <div>
              <p className="text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted mb-2">
                2. Mode Konversi
              </p>
              <div className="grid gap-2 sm:grid-cols-3">
                {[
                  ["REAL", "Real", "Apa adanya + pembulatan"],
                  ["CLAMP", "Clamp Min-Max", "Potong bawah & atas"],
                  ["LINEAR", "Skala Linear", "Katrol proporsional"],
                ].map(([m, title, desc]) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => updateForm((prev) => ({ ...prev, mode: m }))}
                    className={`p-3 text-left rounded-xl border-2 transition-colors ${
                      form.mode === m
                        ? "bg-school-navy text-white border-school-navy"
                        : "bg-white text-school-navy border-school-line hover:border-school-navy/40"
                    }`}
                  >
                    <p className="text-xs font-extrabold">{title}</p>
                    <p
                      className={`mt-0.5 text-[11px] ${
                        form.mode === m ? "text-white/75" : "text-school-muted"
                      }`}
                    >
                      {desc}
                    </p>
                  </button>
                ))}
              </div>
            </div>

            {form.mode !== "REAL" && (
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                    Batas Bawah (Min Target)
                  </label>
                  <input
                    type="text"
                    required
                    value={form.min_target}
                    onChange={(e) => updateForm((p) => ({ ...p, min_target: e.target.value }))}
                    placeholder="80"
                    className="w-full px-3.5 py-2 font-mono text-sm font-bold rounded-xl border-2 border-school-line focus:outline-none focus:border-school-yellow"
                  />
                </div>
                <div>
                  <label className="block text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                    Batas Atas (Max Target)
                  </label>
                  <input
                    type="text"
                    required
                    value={form.max_target}
                    onChange={(e) => updateForm((p) => ({ ...p, max_target: e.target.value }))}
                    placeholder="90"
                    className="w-full px-3.5 py-2 font-mono text-sm font-bold rounded-xl border-2 border-school-line focus:outline-none focus:border-school-yellow"
                  />
                </div>
              </div>
            )}

            {form.mode === "LINEAR" && (
              <div className="p-3.5 rounded-xl bg-school-paper border border-school-line space-y-2">
                <p className="text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted">
                  Rentang Real Manual (Opsional — Kosongkan untuk Auto Min/Max Aktual)
                </p>
                <div className="grid grid-cols-2 gap-3">
                  <input
                    type="text"
                    value={form.min_real_override}
                    onChange={(e) => updateForm((p) => ({ ...p, min_real_override: e.target.value }))}
                    placeholder="Auto (Min aktual)"
                    className="w-full px-3 py-1.5 font-mono text-xs font-bold rounded-lg border border-school-line bg-white focus:outline-none focus:border-school-yellow"
                  />
                  <input
                    type="text"
                    value={form.max_real_override}
                    onChange={(e) => updateForm((p) => ({ ...p, max_real_override: e.target.value }))}
                    placeholder="Auto (Max aktual)"
                    className="w-full px-3 py-1.5 font-mono text-xs font-bold rounded-lg border border-school-line bg-white focus:outline-none focus:border-school-yellow"
                  />
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
              <div>
                <span className="block text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1">
                  Angka Desimal (ROUND_HALF_UP)
                </span>
                <div className="inline-flex p-1 rounded-full bg-school-paper border border-school-line">
                  {[0, 1, 2].map((dp) => (
                    <button
                      key={dp}
                      type="button"
                      onClick={() => updateForm((p) => ({ ...p, decimal_places: dp }))}
                      className={`px-3 py-1 text-xs font-extrabold rounded-full tabular-nums ${
                        Number(form.decimal_places) === dp
                          ? "bg-school-navy text-school-yellow"
                          : "text-school-muted hover:text-school-navy"
                      }`}
                    >
                      {dp === 0 ? "Bulat (0)" : `${dp} Desimal`}
                    </button>
                  ))}
                </div>
              </div>

              <label className="inline-flex items-center gap-2 text-xs sm:text-sm font-bold text-school-navy cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.zero_as_tu}
                  onChange={(e) => updateForm((p) => ({ ...p, zero_as_tu: e.target.checked }))}
                  className="w-4 h-4 accent-school-navy rounded"
                />
                <span>Anggap nilai real 0 sebagai TU</span>
              </label>
            </div>

            <PrimaryPill
              type="submit"
              loading={saving}
              disabled={isLocked || saving || (scope === "SUBJECT" && !selectedSubjectId)}
              className="w-full"
            >
              {isLocked ? "Sesi Terkunci (Read-Only)" : saving ? "Menyimpan..." : "Simpan Aturan Konversi"}
            </PrimaryPill>
          </form>

          {/* Summary of Active Stored Rules */}
          {rules.length > 0 && (
            <div className="pt-4 border-t border-school-line">
              <p className="text-xs font-extrabold uppercase tracking-[0.08em] text-school-muted mb-2">
                Aturan Aktif Tersimpan ({rules.length})
              </p>
              <ul className="space-y-1.5 max-h-48 overflow-y-auto">
                {rules.map((r) => {
                  const subjName =
                    r.subject_id &&
                    subjectsAll.find((s) => s.subject_id === r.subject_id)?.display_name;
                  return (
                    <li
                      key={r.id}
                      className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-school-paper text-xs"
                    >
                      <div className="min-w-0">
                        <span className="font-extrabold text-school-navy">
                          {r.scope === "GLOBAL"
                            ? "GLOBAL"
                            : r.scope === "GRADE"
                              ? `KELAS ${r.grade_level}`
                              : `KELAS ${r.grade_level} · ${subjName || `#${r.subject_id}`}`}
                        </span>
                        <span className="ml-2 font-mono text-school-muted">
                          {r.mode}
                          {r.min_target !== null ? ` [${r.min_target}–${r.max_target}]` : ""} · dp={r.decimal_places}
                          {r.zero_as_tu ? " · 0→TU" : ""}
                        </span>
                      </div>
                      <button
                        type="button"
                        disabled={isLocked}
                        onClick={() => !isLocked && setDeleteTarget(r)}
                        title={isLocked ? "Sesi terkunci" : "Hapus aturan"}
                        className="p-1 text-school-muted hover:text-rose-700 disabled:opacity-30 disabled:cursor-not-allowed"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>

        {/* Right: Live Preview Simulator */}
        <section className="lg:col-span-6 p-5 sm:p-6 bg-white border rounded-2xl border-school-line space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <span className="grid w-8 h-8 rounded-full place-items-center bg-school-yellow text-school-navy">
                <Sparkles className="w-4 h-4" strokeWidth={2.5} />
              </span>
              <div>
                <h2 className="text-base font-extrabold text-school-navy">
                  Live Preview Simulator
                </h2>
                <p className="text-xs text-school-muted">
                  Uji dampak rumus secara langsung sebelum menyimpan.
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <select
                value={simGrade}
                onChange={(e) => setSimGrade(e.target.value)}
                className="px-2.5 py-1.5 text-xs font-extrabold rounded-lg border border-school-line bg-school-paper text-school-navy"
              >
                {GRADES.map((g) => (
                  <option key={g} value={g}>
                    KELAS {g}
                  </option>
                ))}
              </select>
              <select
                value={simSubjectId ?? ""}
                onChange={(e) => setSimSubjectId(Number(e.target.value))}
                disabled={subjectsForSimGrade.length === 0}
                className="px-2.5 py-1.5 text-xs font-bold rounded-lg border border-school-line bg-white text-school-navy max-w-[180px]"
              >
                {subjectsForSimGrade.length === 0 ? (
                  <option value="">Belum ada mapel</option>
                ) : (
                  subjectsForSimGrade.map((s) => (
                    <option key={s.subject_id} value={s.subject_id}>
                      {s.display_name}
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>

          {!simResult ? (
            <div className="p-8 rounded-2xl bg-school-paper text-center text-sm text-school-muted">
              {loading || simLoading
                ? "Menghitung simulasi..."
                : "Upload nilai CBT terlebih dahulu untuk melihat simulasi konversi."}
            </div>
          ) : (
            <>
              <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="p-3 rounded-xl bg-school-paper border border-school-line">
                  <dt className="text-[11px] font-extrabold uppercase text-school-muted">
                    Rentang Real
                  </dt>
                  <dd className="mt-1 font-mono text-base font-extrabold text-school-navy tabular-nums">
                    {simResult.actual_min_real ?? "—"} – {simResult.actual_max_real ?? "—"}
                  </dd>
                </div>
                <div className="p-3 rounded-xl bg-school-navy text-white">
                  <dt className="text-[11px] font-extrabold uppercase text-school-yellow">
                    Rentang Hasil
                  </dt>
                  <dd className="mt-1 font-mono text-base font-extrabold tabular-nums">
                    {simResult.min_converted ?? "—"} – {simResult.max_converted ?? "—"}
                  </dd>
                </div>
                <div className="p-3 rounded-xl bg-rose-50 border border-rose-200">
                  <dt className="text-[11px] font-extrabold uppercase text-rose-800">Total TU</dt>
                  <dd className="mt-1 font-mono text-base font-extrabold text-rose-900 tabular-nums">
                    {simResult.tu_count}
                    {simResult.zero_as_tu_count > 0 && (
                      <span className="ml-1 text-[11px] font-bold">
                        (+{simResult.zero_as_tu_count} dari 0)
                      </span>
                    )}
                  </dd>
                </div>
                <div className="p-3 rounded-xl bg-sky-50 border border-sky-200">
                  <dt className="text-[11px] font-extrabold uppercase text-sky-900">Bypass</dt>
                  <dd className="mt-1 font-mono text-base font-extrabold text-sky-950 tabular-nums">
                    {simResult.bypass_count}
                  </dd>
                </div>
              </dl>

              {simResult.bypass_count > 0 && (
                <div className="flex items-start gap-2.5 p-3.5 rounded-xl bg-school-yellow-tint border border-school-yellow text-xs text-school-navy leading-relaxed">
                  <Info className="w-4 h-4 mt-0.5 shrink-0 text-school-navy" strokeWidth={2.5} />
                  <span>
                    Terdapat <strong className="font-mono">{simResult.bypass_count}</strong> nilai bawaan Master (<code className="font-mono">MASTER_IMPORT</code>) yang otomatis melewati konversi agar tidak terkonversi ganda. Upload file <code className="font-mono">.xls</code> CBT untuk melihat simulasi konversi pada mapel ini.
                  </span>
                </div>
              )}

              <div className="border border-school-line rounded-xl overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-school-paper border-b border-school-line text-[11px] font-extrabold uppercase tracking-[0.05em] text-school-muted">
                      <th className="px-3 py-2.5">Siswa (Sampel Rentang)</th>
                      <th className="px-3 py-2.5 text-right">Real</th>
                      <th className="px-3 py-2.5 text-right">Hasil</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-school-line">
                    {simResult.samples.map((s) => (
                      <tr key={s.student_id} className="hover:bg-school-paper/40">
                        <td className="px-3 py-2">
                          <p className="font-bold text-school-navy truncate max-w-[230px]">
                            {s.full_name}
                          </p>
                          <p className="text-[11px] text-school-muted font-mono">
                            {s.participant_code} · {s.class_name}
                          </p>
                        </td>
                        <td className="px-3 py-2 text-right font-mono font-bold text-school-muted tabular-nums">
                          {s.score_real ?? "TU"}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {s.is_tu ? (
                            <span className="px-2 py-0.5 rounded bg-rose-50 border border-rose-200 text-rose-800 font-extrabold">
                              TU
                            </span>
                          ) : (
                            <span className="font-mono font-extrabold text-school-navy tabular-nums">
                              {s.converted_display}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      </div>
      </div>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Hapus Override Aturan Konversi?"
        description="Mapel atau tingkat terkait akan otomatis kembali mengikuti aturan di atasnya (Tingkat / Global / Real)."
        confirmLabel="Hapus Aturan"
        tone="danger"
        busy={deleting}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleConfirmDeleteRule}
      />
    </div>
  );
}
