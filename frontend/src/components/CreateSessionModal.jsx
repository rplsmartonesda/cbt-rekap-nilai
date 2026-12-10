import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronDown, FolderPlus, Plus, X } from "lucide-react";
import PrimaryPill from "./PrimaryPill";
import { createSession } from "../lib/api";

/**
 * Quick Create Session modal matching the Navy + Yellow Backing dialog system.
 * Accessible from any page via BrandHeader dropdown or SessionsPage.
 */
export default function CreateSessionModal({
  open,
  onClose,
  onCreated,
  onNotify,
}) {
  const [name, setName] = useState("");
  const [showOptional, setShowOptional] = useState(false);
  const [academicYear, setAcademicYear] = useState("");
  const [semester, setSemester] = useState("");
  const [setActive, setSetActive] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const nameInputRef = useRef(null);
  const submittingRef = useRef(false);
  submittingRef.current = submitting;

  useEffect(() => {
    if (!open) return;
    // Reset fresh state whenever opened
    setName("");
    setShowOptional(false);
    setAcademicYear("");
    setSemester("");
    setSetActive(true);
    setErrorMsg("");

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const focusTimer = setTimeout(() => {
      nameInputRef.current?.focus();
    }, 30);

    const onKey = (e) => {
      if (e.key === "Escape" && !submittingRef.current) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(focusTimer);
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onClose]);

  if (!open) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName || submitting) return;

    setSubmitting(true);
    setErrorMsg("");
    try {
      const payload = {
        name: trimmedName,
        academic_year: showOptional && academicYear.trim() ? academicYear.trim() : null,
        semester: showOptional && semester.trim() ? semester.trim() : null,
        set_active: setActive,
      };
      const created = await createSession(payload);
      onNotify?.({
        tone: "success",
        title: "Sesi ujian berhasil dibuat",
        message: setActive
          ? `"${created.name}" sekarang aktif dan siap digunakan.`
          : `"${created.name}" tersimpan di daftar sesi ujian.`,
      });
      onClose();
      await onCreated?.(created, setActive);
    } catch (err) {
      setErrorMsg(err.message || "Gagal membuat sesi ujian.");
      onNotify?.({
        tone: "error",
        title: "Gagal membuat sesi",
        message: err.message,
      });
    } finally {
      setSubmitting(false);
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-3 sm:p-6 overflow-y-auto">
      {/* Backdrop */}
      <button
        type="button"
        aria-label="Tutup"
        tabIndex={-1}
        onClick={() => !submitting && onClose()}
        className="fixed inset-0 cursor-default bg-school-navy/70 backdrop-blur-[3px] animate-backdrop-in"
      />

      <div className="relative w-full max-w-[29rem] my-auto animate-dialog-in">
        {/* Signature yellow backing */}
        <div
          aria-hidden
          className="hidden sm:block pointer-events-none absolute -top-2.5 -right-2.5 w-32 h-24 rounded-[26px] bg-school-yellow"
        />

        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-session-modal-title"
          className="relative max-h-[90vh] overflow-y-auto bg-white rounded-[24px] shadow-[0_28px_60px_-20px_rgba(11,27,51,0.55)] border border-school-line/40"
        >
          {/* Navy Header */}
          <div className="relative px-6 pt-5 pb-5 text-white bg-school-navy">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              aria-label="Tutup"
              className="absolute grid w-8 h-8 transition-colors rounded-full top-4 right-4 place-items-center text-white/70 hover:text-white hover:bg-white/10 disabled:opacity-40"
            >
              <X className="w-4 h-4" strokeWidth={2.5} />
            </button>

            <div className="flex items-start gap-3.5 pr-8">
              <span className="grid w-10 h-10 rounded-full place-items-center bg-school-yellow text-school-navy shrink-0 mt-0.5">
                <FolderPlus className="w-4 h-4" strokeWidth={2.5} />
              </span>
              <div className="min-w-0">
                <h3
                  id="create-session-modal-title"
                  className="text-lg font-extrabold leading-snug tracking-[-0.015em]"
                >
                  Buat Sesi Ujian Baru
                </h3>
                <p className="mt-1 text-[13.5px] leading-relaxed text-white/75">
                  Data siswa, nilai, dan aturan konversi tersimpan terpisah per sesi di SQLite lokal.
                </p>
              </div>
            </div>
          </div>

          {/* White Form Body */}
          <form onSubmit={handleSubmit} className="px-6 py-5 space-y-4">
            <div>
              <label
                htmlFor="create-session-name"
                className="block text-[11px] font-extrabold uppercase tracking-[0.07em] text-school-muted mb-1.5"
              >
                Nama Sesi / Event <span className="text-rose-600">*</span>
              </label>
              <input
                ref={nameInputRef}
                id="create-session-name"
                type="text"
                required
                disabled={submitting}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Contoh: PAS Ganjil 26/27"
                className="w-full px-3.5 py-2.5 text-sm font-semibold bg-white border-2 rounded-xl border-school-line text-school-navy placeholder:text-school-muted/55 focus:outline-none focus:border-school-yellow disabled:opacity-60"
              />
            </div>

            {/* Collapsible Optional Academic Year & Semester */}
            <div className="rounded-xl border border-school-line/80 bg-school-paper/60 overflow-hidden">
              <button
                type="button"
                onClick={() => setShowOptional((v) => !v)}
                aria-expanded={showOptional}
                className="w-full flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs font-extrabold text-school-navy hover:bg-school-paper transition-colors"
              >
                <span className="inline-flex items-center gap-1.5">
                  <Plus
                    className={`w-3.5 h-3.5 text-school-navy transition-transform duration-200 ${
                      showOptional ? "rotate-45" : ""
                    }`}
                    strokeWidth={2.75}
                  />
                  <span>Info Tahun Ajaran &amp; Semester (opsional)</span>
                </span>
                <ChevronDown
                  className={`w-3.5 h-3.5 text-school-muted transition-transform duration-200 ${
                    showOptional ? "rotate-180" : ""
                  }`}
                  strokeWidth={2.5}
                />
              </button>

              {showOptional && (
                <div className="px-3.5 pb-3.5 pt-2 border-t border-school-line/70 grid grid-cols-1 sm:grid-cols-2 gap-3 bg-white">
                  <div>
                    <label
                      htmlFor="create-session-ay"
                      className="block text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1"
                    >
                      Tahun Ajaran
                    </label>
                    <input
                      id="create-session-ay"
                      type="text"
                      disabled={submitting}
                      value={academicYear}
                      onChange={(e) => setAcademicYear(e.target.value)}
                      placeholder="Mis. 2026/2027"
                      className="w-full px-3 py-2 text-sm font-semibold bg-white border-2 rounded-xl border-school-line text-school-navy placeholder:text-school-muted/55 focus:outline-none focus:border-school-yellow disabled:opacity-60"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="create-session-sem"
                      className="block text-[11px] font-extrabold uppercase tracking-[0.06em] text-school-muted mb-1"
                    >
                      Semester
                    </label>
                    <select
                      id="create-session-sem"
                      disabled={submitting}
                      value={semester}
                      onChange={(e) => setSemester(e.target.value)}
                      className="w-full px-3 py-2 text-sm font-semibold bg-white border-2 rounded-xl border-school-line text-school-navy focus:outline-none focus:border-school-yellow disabled:opacity-60"
                    >
                      <option value="">— Kosong —</option>
                      <option value="Ganjil">Ganjil</option>
                      <option value="Genap">Genap</option>
                    </select>
                  </div>
                </div>
              )}
            </div>

            {/* Activate immediately checkbox */}
            <label className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl bg-school-paper/70 border border-school-line/80 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={setActive}
                disabled={submitting}
                onChange={(e) => setSetActive(e.target.checked)}
                className="w-4 h-4 rounded accent-school-navy"
              />
              <span className="text-xs font-bold text-school-navy">
                Langsung aktifkan sesi setelah dibuat
              </span>
            </label>

            {errorMsg && (
              <p className="text-xs font-bold text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2">
                {errorMsg}
              </p>
            )}

            <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5 pt-1">
              <button
                type="button"
                onClick={onClose}
                disabled={submitting}
                className="w-full sm:w-auto px-5 py-2.5 min-h-[44px] text-xs sm:text-sm font-extrabold transition-colors bg-white border-2 rounded-full border-school-line text-school-navy hover:border-school-navy/40 disabled:opacity-50"
              >
                Batal
              </button>
              <PrimaryPill
                type="submit"
                loading={submitting}
                disabled={!name.trim() || submitting}
                className="w-full sm:w-auto justify-center min-h-[44px]"
              >
                {submitting
                  ? "Menyimpan..."
                  : setActive
                  ? "Buat & Aktifkan"
                  : "Buat Sesi"}
              </PrimaryPill>
            </div>
          </form>
        </div>
      </div>
    </div>,
    document.body,
  );
}
