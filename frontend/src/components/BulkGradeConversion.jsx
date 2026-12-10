import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Info } from "lucide-react";
import PrimaryPill from "./PrimaryPill";
import { saveGradeRulesBulk } from "../lib/api";

const GRADES = ["X", "XI", "XII"];
const MODES = [
  ["REAL", "Nilai asli", "Tampilkan nilai asli dengan pembulatan."],
  ["CLAMP", "Batasi nilai", "Nilai di bawah/atas batas dipotong."],
  ["LINEAR", "Skala linear", "Rentang nilai asli dipetakan ke batas tujuan."],
];

function initialDraft(rules) {
  const globalRule = rules.find((rule) => rule.scope === "GLOBAL");
  const byGrade = Object.fromEntries(
    GRADES.map((grade) => [
      grade,
      rules.find((rule) => rule.scope === "GRADE" && rule.grade_level === grade) || globalRule,
    ]),
  );
  const base = byGrade.X || byGrade.XI || byGrade.XII;
  return {
    shared: {
      mode: base?.mode || "REAL",
      decimal_places: base?.decimal_places ?? 0,
      zero_as_tu: Boolean(base?.zero_as_tu),
      min_real_override: base?.min_real_override ?? "",
      max_real_override: base?.max_real_override ?? "",
    },
    targets: Object.fromEntries(
      GRADES.map((grade) => [
        grade,
        {
          min_target: byGrade[grade]?.min_target ?? "80",
          max_target: byGrade[grade]?.max_target ?? "90",
        },
      ]),
    ),
    gradeTu: Object.fromEntries(GRADES.map((grade) => [grade, Boolean(byGrade[grade]?.zero_as_tu)])),
    tuPerGrade: new Set(GRADES.map((grade) => Boolean(byGrade[grade]?.zero_as_tu))).size > 1,
    mixedSettings: new Set(
      GRADES.map((grade) => {
        const rule = byGrade[grade];
        return JSON.stringify([
          rule?.mode || "REAL",
          rule?.decimal_places ?? 0,
          rule?.min_real_override ?? "",
          rule?.max_real_override ?? "",
        ]);
      }),
    ).size > 1,
  };
}

function parseNumber(value) {
  const clean = String(value).trim().replace(",", ".");
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(clean)) return null;
  const number = Number(clean);
  return Number.isFinite(number) ? number : null;
}

export default function BulkGradeConversion({
  activeSession,
  rules,
  isLocked,
  onSaved,
  onNotify,
}) {
  const dirtyRef = useRef(false);
  const sessionRef = useRef(activeSession.id);
  const [shared, setShared] = useState(() => initialDraft(rules).shared);
  const [targets, setTargets] = useState(() => initialDraft(rules).targets);
  const [gradeTu, setGradeTu] = useState(() => initialDraft(rules).gradeTu);
  const [tuPerGrade, setTuPerGrade] = useState(() => initialDraft(rules).tuPerGrade);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const current = useMemo(() => initialDraft(rules), [rules]);
  const subjectOverrides = rules.filter((rule) => rule.scope === "SUBJECT").length;

  useEffect(() => {
    if (sessionRef.current !== activeSession.id) {
      sessionRef.current = activeSession.id;
      dirtyRef.current = false;
    }
    if (dirtyRef.current) return;
    setShared(current.shared);
    setTargets(current.targets);
    setGradeTu(current.gradeTu);
    setTuPerGrade(current.tuPerGrade);
  }, [activeSession.id, current]);

  const changeShared = (patch) => {
    dirtyRef.current = true;
    setError("");
    setShared((prev) => ({ ...prev, ...patch }));
  };

  const changeTarget = (grade, key, value) => {
    dirtyRef.current = true;
    setError("");
    setTargets((prev) => ({
      ...prev,
      [grade]: { ...prev[grade], [key]: value },
    }));
  };

  const handleSave = async (event) => {
    event.preventDefault();
    if (saving || isLocked) return;
    if (shared.mode !== "REAL") {
      for (const grade of GRADES) {
        const minimum = parseNumber(targets[grade].min_target);
        const maximum = parseNumber(targets[grade].max_target);
        if (minimum === null || maximum === null || minimum > maximum) {
          setError(`Periksa batas KELAS ${grade}: isi angka yang valid, dengan batas bawah ≤ batas atas.`);
          return;
        }
      }
    }
    if (shared.mode === "LINEAR") {
      const { min_real_override: realMin, max_real_override: realMax } = shared;
      if ((realMin.trim() && parseNumber(realMin) === null) || (realMax.trim() && parseNumber(realMax) === null)) {
        setError("Rentang nilai asli manual harus berupa angka yang valid.");
        return;
      }
      if (realMin.trim() && realMax.trim() && parseNumber(realMin) > parseNumber(realMax)) {
        setError("Batas bawah nilai asli tidak boleh melebihi batas atasnya.");
        return;
      }
    }

    setSaving(true);
    setError("");
    try {
      await saveGradeRulesBulk(activeSession.id, {
        mode: shared.mode,
        decimal_places: Number(shared.decimal_places),
        zero_as_tu: Boolean(shared.zero_as_tu),
        min_real_override: shared.mode === "LINEAR" ? shared.min_real_override.trim() || null : null,
        max_real_override: shared.mode === "LINEAR" ? shared.max_real_override.trim() || null : null,
        targets: GRADES.map((grade) => ({
          grade_level: grade,
          min_target: shared.mode === "REAL" ? null : targets[grade].min_target.trim(),
          max_target: shared.mode === "REAL" ? null : targets[grade].max_target.trim(),
          zero_as_tu: tuPerGrade ? gradeTu[grade] : null,
        })),
      });
      dirtyRef.current = false;
      await onSaved();
      onNotify({
        tone: "success",
        title: "Aturan X, XI, XII disimpan",
        message: "Mode sama; batas nilai dan aturan TU tiap kelas mengikuti isian Anda.",
      });
    } catch (err) {
      setError(err.message);
      onNotify({ tone: "error", title: "Gagal menyimpan aturan semua kelas", message: err.message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSave} className="space-y-5 rounded-2xl border border-school-line bg-white p-5 sm:p-6">
      <div>
        <h3 className="text-lg font-extrabold text-school-navy">Satu mode untuk semua kelas</h3>
        <p className="mt-1 text-sm leading-relaxed text-school-muted">
          Pilih mode sekali. Batas nilai dan aturan TU dapat disesuaikan per kelas.
        </p>
      </div>

      {current.mixedSettings && (
        <p className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-relaxed text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          Mode atau pengaturan umum kelas saat ini berbeda. Menyimpan di sini akan menyamakannya untuk X, XI, dan XII.
        </p>
      )}

      <fieldset>
        <legend className="mb-2 text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted">Mode konversi bersama</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {MODES.map(([mode, label, detail]) => (
            <button
              key={mode}
              type="button"
              aria-pressed={shared.mode === mode}
              onClick={() => changeShared({ mode })}
              className={`rounded-xl border-2 p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-school-yellow ${
                shared.mode === mode
                  ? "border-school-navy bg-school-navy text-white"
                  : "border-school-line text-school-navy hover:border-school-navy/40"
              }`}
            >
              <span className="block text-xs font-extrabold">{label}</span>
              <span className={`mt-1 block text-[11px] leading-snug ${shared.mode === mode ? "text-white/75" : "text-school-muted"}`}>
                {detail}
              </span>
            </button>
          ))}
        </div>
      </fieldset>

      {shared.mode !== "REAL" ? (
        <fieldset>
          <legend className="mb-2 text-xs font-extrabold uppercase tracking-[0.06em] text-school-muted">Batas nilai per kelas</legend>
          <div className="space-y-2">
            {GRADES.map((grade) => (
              <div key={grade} className="grid grid-cols-2 gap-2 rounded-xl border border-school-line bg-school-paper p-3 sm:grid-cols-[90px_1fr_1fr] sm:items-end">
                <p className="col-span-2 self-center text-sm font-extrabold text-school-navy sm:col-span-1">KELAS {grade}</p>
                <label className="min-w-0 text-[11px] font-bold text-school-muted">
                  Batas bawah
                  <input
                    type="text"
                    inputMode="decimal"
                    required
                    value={targets[grade].min_target}
                    onChange={(event) => changeTarget(grade, "min_target", event.target.value)}
                    className="mt-1 min-h-[42px] w-full rounded-lg border border-school-line bg-white px-3 font-mono text-sm font-bold text-school-navy focus:outline-none focus:ring-2 focus:ring-school-yellow"
                  />
                </label>
                <label className="min-w-0 text-[11px] font-bold text-school-muted">
                  Batas atas
                  <input
                    type="text"
                    inputMode="decimal"
                    required
                    value={targets[grade].max_target}
                    onChange={(event) => changeTarget(grade, "max_target", event.target.value)}
                    className="mt-1 min-h-[42px] w-full rounded-lg border border-school-line bg-white px-3 font-mono text-sm font-bold text-school-navy focus:outline-none focus:ring-2 focus:ring-school-yellow"
                  />
                </label>
              </div>
            ))}
          </div>
        </fieldset>
      ) : (
        <p className="rounded-xl bg-school-paper p-3 text-xs text-school-muted">Mode nilai asli tidak memakai batas bawah atau atas.</p>
      )}

      {shared.mode === "LINEAR" && (
        <details className="rounded-xl border border-school-line bg-school-paper p-3">
          <summary className="cursor-pointer text-xs font-extrabold text-school-navy">Rentang nilai asli manual (opsional)</summary>
          <p className="mt-2 text-xs leading-relaxed text-school-muted">Biarkan kosong agar batas asli dihitung otomatis dari nilai setiap mapel.</p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <label className="text-[11px] font-bold text-school-muted">
              Minimum asli
              <input type="text" inputMode="decimal" value={shared.min_real_override} onChange={(event) => changeShared({ min_real_override: event.target.value })} placeholder="Otomatis" className="mt-1 w-full rounded-lg border border-school-line bg-white px-3 py-2 font-mono text-xs text-school-navy focus:outline-none focus:ring-2 focus:ring-school-yellow" />
            </label>
            <label className="text-[11px] font-bold text-school-muted">
              Maksimum asli
              <input type="text" inputMode="decimal" value={shared.max_real_override} onChange={(event) => changeShared({ max_real_override: event.target.value })} placeholder="Otomatis" className="mt-1 w-full rounded-lg border border-school-line bg-white px-3 py-2 font-mono text-xs text-school-navy focus:outline-none focus:ring-2 focus:ring-school-yellow" />
            </label>
          </div>
        </details>
      )}

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="mb-1.5 text-xs font-extrabold text-school-muted">Pembulatan hasil</p>
          <div className="inline-flex rounded-xl border border-school-line bg-school-paper p-1">
            {[0, 1, 2].map((count) => (
              <button key={count} type="button" aria-pressed={Number(shared.decimal_places) === count} onClick={() => changeShared({ decimal_places: count })} className={`rounded-lg px-3 py-2 text-xs font-extrabold ${Number(shared.decimal_places) === count ? "bg-school-navy text-school-yellow" : "text-school-muted hover:text-school-navy"}`}>
                {count === 0 ? "Bulat" : `${count} desimal`}
              </button>
            ))}
          </div>
        </div>
      </div>

      <fieldset className="space-y-3 rounded-xl border border-school-line p-3 sm:p-4">
        <legend className="px-1 text-xs font-extrabold text-school-muted">Perlakuan nilai 0 (TU)</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2 text-xs font-bold text-school-navy">
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input type="radio" name="tuScope" checked={!tuPerGrade} onChange={() => { dirtyRef.current = true; setTuPerGrade(false); }} className="accent-school-navy" />
            Sama untuk semua kelas
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input type="radio" name="tuScope" checked={tuPerGrade} onChange={() => { dirtyRef.current = true; setTuPerGrade(true); }} className="accent-school-navy" />
            Atur per kelas
          </label>
        </div>
        {tuPerGrade ? (
          <div className="grid gap-2 sm:grid-cols-3">
            {GRADES.map((grade) => (
              <label key={grade} className="inline-flex min-h-[40px] cursor-pointer items-center gap-2 rounded-lg bg-school-paper px-3 text-xs font-bold text-school-navy">
                <input type="checkbox" checked={gradeTu[grade]} onChange={(event) => { dirtyRef.current = true; setGradeTu((prev) => ({ ...prev, [grade]: event.target.checked })); }} className="h-4 w-4 accent-school-navy" />
                KELAS {grade}: 0 = TU
              </label>
            ))}
          </div>
        ) : (
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-bold text-school-navy">
            <input type="checkbox" checked={shared.zero_as_tu} onChange={(event) => changeShared({ zero_as_tu: event.target.checked })} className="h-4 w-4 accent-school-navy" />
            Anggap nilai 0 sebagai TU
          </label>
        )}
      </fieldset>

      {subjectOverrides > 0 && (
        <p className="flex items-start gap-2 rounded-xl bg-school-paper p-3 text-xs leading-relaxed text-school-muted">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          {subjectOverrides} aturan khusus mapel tetap berlaku dan didahulukan dari aturan kelas.
        </p>
      )}
      {error && <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs font-bold text-rose-800">{error}</p>}
      <PrimaryPill type="submit" loading={saving} disabled={isLocked || saving} className="w-full">
        {isLocked ? "Sesi terkunci" : saving ? "Menyimpan..." : "Terapkan ke X, XI, XII"}
      </PrimaryPill>
    </form>
  );
}
