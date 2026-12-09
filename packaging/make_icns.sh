#!/usr/bin/env bash
# Convert frontend/public/LOGO-ANTARTIKA.png to multi-resolution packaging/app_icon.icns
# using built-in macOS utilities (sips + iconutil).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SRC_PNG="${REPO_ROOT}/frontend/public/LOGO-ANTARTIKA.png"
OUT_ICNS="${SCRIPT_DIR}/app_icon.icns"

if [[ ! -f "${SRC_PNG}" ]]; then
  echo "ERROR: Logo sumber tidak ditemukan di ${SRC_PNG}" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

ICONSET_DIR="${TMP_DIR}/app_icon.iconset"
mkdir -p "${ICONSET_DIR}"

# Normalize source image to PNG format first so sips resizing always preserves alpha
BASE_PNG="${TMP_DIR}/base.png"
sips -s format png "${SRC_PNG}" --out "${BASE_PNG}" >/dev/null

declare -a SIZES=(
  "16 icon_16x16.png"
  "32 icon_16x16@2x.png"
  "32 icon_32x32.png"
  "64 icon_32x32@2x.png"
  "128 icon_128x128.png"
  "256 icon_128x128@2x.png"
  "256 icon_256x256.png"
  "512 icon_256x256@2x.png"
  "512 icon_512x512.png"
  "1024 icon_512x512@2x.png"
)

for entry in "${SIZES[@]}"; do
  px="${entry%% *}"
  fname="${entry#* }"
  sips -z "${px}" "${px}" "${BASE_PNG}" --out "${ICONSET_DIR}/${fname}" >/dev/null
done

iconutil -c icns "${ICONSET_DIR}" -o "${OUT_ICNS}"
echo "app_icon.icns berhasil dibuat: ${OUT_ICNS}"
