#!/usr/bin/env bash
# Build CBT Rekap Nilai.app (PyInstaller), run headless --verify-frozen check,
# and package drag-and-drop macOS Apple Silicon DMG using built-in hdiutil.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKEND_DIR="${REPO_ROOT}/backend"
DIST_DIR="${REPO_ROOT}/dist"
RELEASE_DIR="${REPO_ROOT}/release"
WORK_DIR="${SCRIPT_DIR}/build"
VENV_PY="${BACKEND_DIR}/.venv/bin/python"
VENV_PYINST="${BACKEND_DIR}/.venv/bin/pyinstaller"

if [[ ! -x "${VENV_PYINST}" ]]; then
  echo "ERROR: PyInstaller tidak ditemukan di ${VENV_PYINST}" >&2
  exit 1
fi

RAW_VERSION="${1:-}"
if [[ -z "${RAW_VERSION}" ]]; then
  RAW_VERSION="$(PYTHONPATH="${BACKEND_DIR}" "${VENV_PY}" -c 'from app.config import APP_VERSION; print(APP_VERSION)')"
fi
CLEAN_VERSION="${RAW_VERSION#v}"
CLEAN_VERSION="${CLEAN_VERSION#V}"

echo "=== CBT Rekap Nilai macOS Build Pipeline (v${CLEAN_VERSION}) ==="

rm -rf "${DIST_DIR}/CBTRekapNilai" "${DIST_DIR}/CBT Rekap Nilai.app" "${WORK_DIR}"
"${VENV_PYINST}" --noconfirm --clean \
  --distpath "${DIST_DIR}" \
  --workpath "${WORK_DIR}" \
  "${SCRIPT_DIR}/cbt_rekap_nilai.spec"

APP_BUNDLE="${DIST_DIR}/CBT Rekap Nilai.app"
APP_BINARY="${APP_BUNDLE}/Contents/MacOS/CBTRekapNilai"

if [[ ! -x "${APP_BINARY}" ]]; then
  echo "ERROR: Binary .app tidak ditemukan di ${APP_BINARY}" >&2
  exit 1
fi

echo "[Verify] Menjalankan headless frozen verification (--verify-frozen)..."
VERIFY_DATA_DIR="$(mktemp -d)"
DMG_STAGE="$(mktemp -d)"
trap 'rm -rf "${VERIFY_DATA_DIR}" "${DMG_STAGE}"' EXIT

CBT_REKAP_DATA_DIR="${VERIFY_DATA_DIR}" "${APP_BINARY}" --verify-frozen
if [[ ! -f "${VERIFY_DATA_DIR}/cbt_rekap_nilai.db" ]]; then
  echo "ERROR: Database SQLite tidak terinisialisasi saat --verify-frozen" >&2
  exit 1
fi

mkdir -p "${RELEASE_DIR}"
DMG_PATH="${RELEASE_DIR}/CBT-Rekap-Nilai-${CLEAN_VERSION}-macos-arm64.dmg"
rm -f "${DMG_PATH}"

echo "[DMG] Menyiapkan staging drag-and-drop (/Applications symlink)..."
cp -R "${APP_BUNDLE}" "${DMG_STAGE}/"
ln -s /Applications "${DMG_STAGE}/Applications"

echo "[DMG] Membuat ${DMG_PATH} dengan hdiutil..."
hdiutil create \
  -volname "CBT Rekap Nilai" \
  -srcfolder "${DMG_STAGE}" \
  -ov \
  -format UDZO \
  "${DMG_PATH}"

echo "=== macOS DMG selesai dibuat: ${DMG_PATH} ==="
ls -lh "${DMG_PATH}"
