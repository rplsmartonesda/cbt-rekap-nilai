# CBT Rekap Nilai — SMK Antartika 1 Sidoarjo

Aplikasi desktop **100% offline** untuk **Windows & macOS (Apple Silicon)** guna mengotomasi rekap nilai ujian CBT sekolah (All in One CBT `.xls` → database lokal SQLite → konversi non-destruktif → Export Master `.xlsx`).

---

## Fitur Utama

- **Manajemen Sesi Ujian Lokal (SQLite)**: Data tersimpan permanen di `%LOCALAPPDATA%\cbt-rekap-nilai` (Windows) atau `~/Library/Application Support/cbt-rekap-nilai` (macOS) saat produksi (atau `backend/data/` saat dev) sehingga proktor tidak perlu upload ulang master setiap hari.
- **Import Master `.xlsx` (Opsional)**: Tarik struktur siswa & urutan mapel dari Master Excel sebelumnya, lengkap dengan deteksi anomali kode peserta/kelas.
- **Batch Upload Multi-File `.xls` CBT & Smart Merge**:
  - Auto-detect tingkat kelas (`X`, `XI`, `XII`), nama mapel, waktu unduh CBT, dan normalisasi `Kode Peserta`.
  - Membedakan 3 keadaan secara tegas: **Nilai Real**, **`TU`** (ada di CBT, nilai kosong), dan **Kosong** (bukan mapel / beda jurusan).
  - **Ujian Susulan & Proteksi Nilai**: `TU → Nilai` diperbarui otomatis, nilai lama tidak pernah tertimpa menjadi `TU`, edit manual terlindungi, dan fitur **Auto-Heal** memperbaiki kode peserta/kelas korup.
  - **Preview Dry-Run + Audit Log + Undo Snapshot** otomatis sebelum setiap merge.
  - Nilai Agama Islam dan Kristen otomatis masuk ke satu kolom **AGAMA** per kelas. Sesi lama dengan kolom terpisah dirapikan saat aplikasi versi baru dibuka, setelah membuat snapshot.
- **Konversi Nilai Non-Destruktif (`Decimal` `ROUND_HALF_UP`)**:
  - 3 lapis hierarki: **Override Per Mapel > Per Tingkat (`X`/`XI`/`XII`) > Global**.
  - 3 mode: **Real**, **Clamp Min-Max**, dan **Skala Linear / Katrol Proporsional** (dengan live simulator & opsi `zero_as_tu`).
  - Editor **Semua kelas sekaligus** menerapkan satu mode ke X, XI, XII; batas bawah/atas dan perlakuan nilai 0 sebagai TU dapat dibedakan per kelas. Ketiga aturan disimpan bersama dalam satu transaksi.
- **Rekap Nilai interaktif**: Pilih sel, baris, atau kolom; gunakan Shift/Ctrl untuk rentang dan pilihan tambahan; atur latar, warna teks, dan huruf tebal; pindahkan baris naik/turun atau kolom kiri/kanan. Layar penuh memprioritaskan tabel, dan Enter atau klik ganda membuka edit nilai. Format serta urutan tersimpan per sesi dan dipulihkan melalui snapshot.
- **Rekap TU dan sinkronisasi ketidakhadiran**. Buka **Rekap Nilai → Sinkronisasi Ketidakhadiran** dan unggah workbook `.xlsx` yang memuat Nama, Kelas, serta tanggal dan mapel ujian. Preview menunjukkan kecocokan dan selisih. Pilih baris yang dapat diubah ke TU lalu klik **Terapkan TU**. Total TU mengikuti status yang tersimpan di CBT.
- **Export TU Saja**. Buat file Rekap Nilai TU untuk tingkat yang dipilih. File memuat siswa yang punya status TU tersimpan, tanda `1` pada mapel terkait, dan rumus jumlah per siswa serta per mapel. Opsi **Tandai sel TU** aktif secara default pada ekspor nilai.
- **Export Excel `.xlsx` sesuai Master terbaru**. Ekspor memuat sheet nilai per tingkat, **Rekap TU**, serta **Sinkronisasi TU** jika file ketidakhadiran sudah diunggah. Mode `BOTH` menyertakan nilai konversi dan real. Header, lebar kolom, dan style dasar mengikuti template Master `DAFTAR NILAI UJIAN PAS GANJIL 2627-TERBARU.xlsx`. Ekspor memakai data sesi beserta format dan urutan dari Rekap Nilai. Pengaturan Tampilan & Warna Sel dapat mengganti warna sel tanpa nilai di tabel rekap dan ekspor.
- **In-App Auto-Updater via GitHub Releases**: Repo rilis `rplsmartonesda/cbt-rekap-nilai` sudah menjadi sumber bawaan, dengan opsi override untuk build lain. Cek pembaruan saat ada internet, verifikasi checksum **SHA-256** sebelum memasang installer, dan tetap dapat digunakan saat offline.

---

## Arsitektur Singkat

- **Backend**: Python 3.13 + FastAPI + Uvicorn (ephemeral loopback port) + PyWebView (`edgechromium` WebView2 di Windows, `cocoa` WKWebView di macOS) + `xlrd` (`ignore_workbook_corruption=True`) + `openpyxl` + `sqlite3` (tanpa `pandas`/`numpy`).
- **Frontend**: React 18 + Vite + Tailwind CSS + font lokal bundled (`@fontsource/plus-jakarta-sans` & `@fontsource/jetbrains-mono`, **0 CDN**), ter-build ke `backend/static/`.

---

## Menjalankan Mode Development

### 1. Setup Sekali Saja
```powershell
# Backend virtual environment
python -m venv backend\.venv
.\backend\.venv\Scripts\pip.exe install -r backend\requirements-dev.txt

# Frontend dependencies & build awal
cd frontend
npm install
npm run build
cd ..
```

### 2. Mode Desktop Langsung (PyWebView + FastAPI)
```powershell
.\backend\.venv\Scripts\python.exe backend\run_desktop.py
```

### 3. Mode Dev dengan Hot-Reload (2 Terminal)
```powershell
# Terminal 1 — FastAPI API (port 8000)
.\backend\.venv\Scripts\python.exe backend\run_dev_api.py

# Terminal 2 — Vite HMR (port 5173, proxy /api -> 127.0.0.1:8000)
cd frontend
npm run dev
```

### 4. Menjalankan Unit & Integration Tests
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v

# Simulasi mode CI (tanpa sample_data/)
$env:CBT_REKAP_SKIP_SAMPLE_DATA = "1"
.\.venv\Scripts\pytest.exe -v
Remove-Item Env:CBT_REKAP_SKIP_SAMPLE_DATA
```

---

## Build Lokal Windows (1 Perintah)

Jalankan dari root folder `cbt-rekap-nilai/`:

```powershell
.\packaging\build.ps1 -Version 0.1.7
```

Pipeline `build.ps1` otomatis menjalankan:
1. Membuat `packaging/app_icon.ico` dari logo sekolah.
2. Build frontend offline (`frontend/` → `backend/static/`).
3. Menjalankan seluruh `pytest` quality gate.
4. Build PyInstaller `--onedir` ke `dist/CBTRekapNilai/CBTRekapNilai.exe`.
5. Menjalankan **frozen smoke test** (`CBTRekapNilai.exe --smoke-close-after 2.0`).
6. Menghasilkan `release/CBT-Rekap-Nilai-<versi>-portable.zip`.
7. Jika **Inno Setup 6** terpasang di mesin lokal, sekaligus menghasilkan `release/Setup-CBT-Rekap-Nilai-<versi>.exe` dan `release/latest.json`.

---

## Instalasi di macOS (Apple Silicon)

1. Unduh file **`CBT-Rekap-Nilai-<versi>-macos-arm64.dmg`** dari halaman **GitHub Releases**.
2. Buka file `.dmg`, lalu seret ikon **CBT Rekap Nilai** ke folder **Applications**.
3. **Pembukaan Pertama (Gatekeeper macOS):** Karena ini adalah aplikasi internal sekolah yang tidak ditandatangani *Apple Developer Notarization*, macOS mungkin menampilkan peringatan *"CBT Rekap Nilai cannot be opened because the developer cannot be verified"* saat pertama kali dibuka:
   - Klik **Done / Cancel** pada pop-up peringatan,
   - Buka **System Settings → Privacy & Security**,
   - Gulir ke bagian **Security**, lalu klik tombol **Open Anyway** di samping pesan *CBT Rekap Nilai*,
   - Konfirmasi **Open** (cukup dilakukan 1x saat instalasi pertama).
4. Database ujian tersimpan aman di `~/Library/Application Support/cbt-rekap-nilai/cbt_rekap_nilai.db` dan tidak akan terhapus saat Anda memperbarui versi aplikasi lewat `.dmg` terbaru.

---

## Rilis Otomatis via GitHub Actions & Aktivasi Auto-Update

Workflow [`.github/workflows/release.yml`](.github/workflows/release.yml) otomatis menjalankan build paralel **Windows (`windows-latest`)** dan **macOS Apple Silicon (`macos-latest`)**, menyuntikkan versi rilis serta alamat repo `${{ github.repository }}` ke dalam binary, menjalankan `--verify-frozen`, lalu menerbitkan 1 **GitHub Release** berisi:
- `Setup-CBT-Rekap-Nilai-<versi>.exe` (Installer Windows non-admin)
- `CBT-Rekap-Nilai-<versi>-portable.zip` (Versi portabel Windows siap ekstrak)
- `CBT-Rekap-Nilai-<versi>-macos-arm64.dmg` (Disk image drag-and-drop macOS Apple Silicon)
- `latest.json` (Manifest multi-platform Windows + macOS beserta checksum SHA-256 untuk fitur Auto-Update di aplikasi proktor)

Langkah merilis versi baru:
```powershell
git init                      # jika baru pertama kali inisialisasi repo
git add .
git commit -m "Release v0.1.0"
git remote add origin https://github.com/<owner>/<repo>.git
git push -u origin main

# Picu build & rilis otomatis Windows + macOS di GitHub Actions
git tag v0.1.0
git push origin v0.1.0
```

Setelah rilis pertama terbit, seluruh perangkat proktor (Windows maupun macOS) akan otomatis mendeteksi pembaruan berikutnya setiap kali Anda mendorong tag baru (`v0.1.1`, `v0.2.0`, dst.) saat terhubung ke internet—tanpa mengganggu data ujian lokal.
