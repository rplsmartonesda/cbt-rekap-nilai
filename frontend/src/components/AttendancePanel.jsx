import { useEffect, useState } from "react";
import { ClipboardCheck, Upload } from "lucide-react";
import { applyAttendance, getAttendancePreview, uploadAttendance } from "../lib/api";

const STATUSES = {
  MATCHED: ["Cocok", "bg-emerald-50 text-emerald-800"],
  CBT_ONLY: ["TU hanya di CBT", "bg-sky-50 text-sky-800"],
  FILE_ONLY: ["Absen hanya di file", "bg-amber-50 text-amber-900"],
  REVIEW: ["Perlu dicek", "bg-rose-50 text-rose-800"],
};
const PAGE_SIZE = 25;
const fieldClass = "min-h-9 rounded-lg border border-school-line px-2.5 text-xs font-semibold text-school-navy";
const buttonClass = "min-h-9 rounded-lg border border-school-line px-3 text-xs font-extrabold text-school-navy disabled:opacity-40";

export default function AttendancePanel({ sessionId, isLocked, isActive, dataVersion, onChange, onNotify }) {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [grade, setGrade] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState(new Set());

  useEffect(() => {
    if (!open || !isActive) return undefined;
    let cancelled = false;
    setLoading(true);
    setError("");
    getAttendancePreview(sessionId)
      .then((result) => {
        if (cancelled) return;
        setPreview(result);
        setSelected(new Set());
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [open, isActive, sessionId, dataVersion]);

  const handleUpload = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      setPreview(await uploadAttendance(sessionId, file));
      setSelected(new Set());
      setPage(0);
      onNotify({ tone: "success", title: "Preview ketidakhadiran siap diperiksa" });
      await onChange(sessionId);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleApply = async () => {
    setBusy(true);
    setError("");
    try {
      const { applied } = await applyAttendance(sessionId, preview.revision, [...selected]);
      setSelected(new Set());
      onNotify({ tone: "success", title: `${applied} status TU diterapkan` });
      await onChange(sessionId);
    } catch (err) {
      if (err.status === 409) {
        setSelected(new Set());
        try {
          setPreview(await getAttendancePreview(sessionId));
        } catch {
          setPreview(null);
        }
      }
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const toggleRow = (key) => {
    setSelected((previous) => {
      const next = new Set(previous);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };
  const needle = query.trim().toLowerCase();
  const rows = preview?.rows.filter((row) =>
    (!status || row.status === status) && (!grade || row.grade === grade)
    && (!needle || [row.name, row.code, row.class_name, row.subject].some((value) => value.toLowerCase().includes(needle)))
  ) ?? [];
  const lastPage = Math.max(0, Math.ceil(rows.length / PAGE_SIZE) - 1);
  const currentPage = Math.min(page, lastPage);
  const pageStart = currentPage * PAGE_SIZE;
  const pending = loading || busy;

  return (
    <section className="rounded-2xl border border-school-line bg-white">
      <button type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm font-extrabold text-school-navy">
        <span className="flex items-center gap-2"><ClipboardCheck className="h-4 w-4" /> Sinkronisasi Ketidakhadiran</span>
        <span className="text-xs text-school-muted">{open ? "Tutup" : "Buka"}</span>
      </button>
      {open && (
        <div className="space-y-3 border-t border-school-line p-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            {preview ? (
              <div className="min-w-0">
                <div className="break-all font-extrabold text-school-navy">{preview.filename}</div>
                <p className="text-xs text-school-muted">
                  {preview.sheet_count} sheet · {preview.student_count} baris siswa · tanggal mengikuti jadwal di file
                </p>
              </div>
            ) : <p className="text-school-muted">{loading ? "Memuat preview…" : "Unggah rekap ketidakhadiran (.xlsx) untuk mencocokkan status TU."}</p>}
            {!isLocked && (
              <label className={`inline-flex min-h-9 items-center gap-2 rounded-lg border border-school-line px-3 text-xs font-extrabold text-school-navy focus-within:ring-2 focus-within:ring-school-yellow ${pending ? "opacity-40" : "cursor-pointer hover:bg-school-paper"}`}>
                <Upload className="h-4 w-4" />
                {busy ? "Memproses…" : preview ? "Ganti file Excel" : "Unggah file Excel"}
                <input type="file" accept=".xlsx" onChange={handleUpload} disabled={pending} className="sr-only" />
              </label>
            )}
          </div>
          {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 font-semibold text-rose-800">{error}</p>}
          {preview && (
            <>
              <div className="flex flex-wrap items-center gap-2">
                {Object.entries(STATUSES).map(([key, [label, color]]) => (
                  <button key={key} type="button" aria-pressed={status === key} onClick={() => { setStatus(status === key ? "" : key); setPage(0); }}
                    className={`rounded-full px-3 py-1.5 text-xs font-bold ${color} ${status === key ? "ring-2 ring-current" : ""}`}>
                    {label} · {preview.counts[key]}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select aria-label="Tingkat ketidakhadiran" className={fieldClass} value={grade}
                  onChange={(event) => { setGrade(event.target.value); setPage(0); }}>
                  <option value="">Semua Tingkat</option>
                  {["X", "XI", "XII"].map((item) => <option key={item} value={item}>Kelas {item}</option>)}
                </select>
                <input aria-label="Cari pada hasil ketidakhadiran" placeholder="Cari nama, kelas, atau mapel"
                  className={`${fieldClass} min-w-0 flex-1 sm:max-w-xs`} value={query}
                  onChange={(event) => { setQuery(event.target.value); setPage(0); }} />
                {!isLocked && (
                  <button type="button" onClick={handleApply} disabled={pending || !selected.size}
                    className="min-h-9 rounded-lg bg-school-navy px-3 text-xs font-extrabold text-white disabled:opacity-40 sm:ml-auto">
                    {selected.size ? `Terapkan ${selected.size} TU` : "Terapkan TU"}
                  </button>
                )}
              </div>
              {rows.length ? (
                <>
                  <div className="max-h-[420px] overflow-auto rounded-xl border border-school-line">
                    <table className="w-full min-w-[720px] text-left text-xs text-school-navy">
                      <thead className="sticky top-0 bg-school-paper">
                        <tr>
                          {!isLocked && <th scope="col" className="p-2.5">Pilih</th>}
                          <th scope="col" className="p-2.5">Siswa</th>
                          <th scope="col" className="p-2.5">Mapel dan Tanggal</th>
                          <th scope="col" className="p-2.5">Hasil</th>
                          <th scope="col" className="p-2.5">Keterangan</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-school-line">
                        {rows.slice(pageStart, pageStart + PAGE_SIZE).map((row, index) => (
                          <tr key={pageStart + index}>
                            {!isLocked && (
                              <td className="p-2.5">
                                {row.selection_key && (
                                  <input type="checkbox" className="h-4 w-4 accent-school-navy"
                                    aria-label={`Terapkan TU untuk ${row.name}, ${row.subject}`}
                                    checked={selected.has(row.selection_key)} disabled={pending}
                                    onChange={() => toggleRow(row.selection_key)} />
                                )}
                              </td>
                            )}
                            <td className="p-2.5">
                              <div className="font-bold">{row.name}</div>
                              <div className="text-school-muted">{[row.class_name, row.code].filter(Boolean).join(" · ")}</div>
                            </td>
                            <td className="p-2.5">
                              <div className="font-bold">{row.subject || "Absensi harian"}</div>
                              <div className="text-school-muted">{row.date.split("-").reverse().join("/")}</div>
                            </td>
                            <td className="p-2.5">
                              <span className={`whitespace-nowrap rounded-full px-2 py-1 font-bold ${STATUSES[row.status][1]}`}>{row.status_label}</span>
                            </td>
                            <td className="p-2.5">
                              <div>{row.reason}</div>
                              {(row.mark || row.note) && <div className="mt-0.5 text-school-muted">{[row.mark, row.note].filter(Boolean).join(" · ")}</div>}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-school-muted">
                    <span>{pageStart + 1}–{Math.min(pageStart + PAGE_SIZE, rows.length)} dari {rows.length} hasil</span>
                    <div className="flex gap-2">
                      <button type="button" className={buttonClass} disabled={!currentPage} onClick={() => setPage(currentPage - 1)}>Sebelumnya</button>
                      <button type="button" className={buttonClass} disabled={currentPage === lastPage} onClick={() => setPage(currentPage + 1)}>Berikutnya</button>
                    </div>
                  </div>
                </>
              ) : <p className="rounded-lg bg-school-paper px-3 py-2 text-school-muted">Tidak ada hasil untuk ditampilkan.</p>}
            </>
          )}
        </div>
      )}
    </section>
  );
}
