#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_DIR="${SCRIPT_DIR}/packaging/arch"
PKGBUILD_PATH="${PKG_DIR}/PKGBUILD"
SRCINFO_PATH="${PKG_DIR}/.SRCINFO"
APPIMAGE_BUILDER="${SCRIPT_DIR}/packaging/appimage/build_appimage.sh"

# Ensure PyO3 ABI3 extension compiles on Python 3.14+ across all build backends
export PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1

MODE="install"
PARU_EXTRA_ARGS=()
APPIMAGE_ARGS=()

usage() {
  cat <<'EOF'
Usage: ./build.sh [OPTIONS]

Build and install NookFM on Arch Linux via paru (AUR), or build a portable AppImage.

Options:
  --update          Fast Python-only update of an existing system/venv install (skips Rust recompile)
  --py-only         Alias for --update
  --pkg-only        Build the Arch package locally (makepkg) without installing it
  --appimage        Build a standalone portable AppImage in dist/
  --appdir-only     Used with --appimage: assemble portable AppDir without appimagetool
  --download-tool   Used with --appimage: auto-download appimagetool if missing
  --all             Build portable AppImage AND install Arch AUR package via paru
  --srcinfo         Regenerate packaging/arch/.SRCINFO using makepkg --printsrcinfo
  --check           Validate repository layout, Cargo ABI3 config, PKGBUILD & AppImage builder
  --dry-run         Alias for --check
  --noconfirm       Pass --noconfirm to paru
  -h, --help        Show this help message

Default behavior (no flags):
  Runs `paru -Bi ./packaging/arch` as a normal user (with PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1).
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --update|--py-only)
      MODE="update"
      shift
      ;;
    --pkg-only)
      MODE="pkg-only"
      shift
      ;;
    --appimage)
      MODE="appimage"
      shift
      ;;
    --all)
      MODE="all"
      shift
      ;;
    --appdir-only|--download-tool)
      APPIMAGE_ARGS+=("$1")
      shift
      ;;
    --srcinfo)
      MODE="srcinfo"
      shift
      ;;
    --check|--dry-run)
      MODE="check"
      shift
      ;;
    --noconfirm)
      PARU_EXTRA_ARGS+=(--noconfirm)
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: Unknown option '$1'" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ ! -f "${PKGBUILD_PATH}" ]]; then
  echo "Error: PKGBUILD not found at ${PKGBUILD_PATH}" >&2
  exit 1
fi

if [[ "${MODE}" == "update" ]]; then
  echo "Applying fast Python-only update to installed NookFM (preserving compiled Rust core)..."
  TARGET_DIR="$(
    cd /tmp && python3 - <<'PY'
import pathlib, sys
import nookfm
p = pathlib.Path(nookfm.__file__).resolve().parent
print(p)
PY
  )"
  if [[ -z "${TARGET_DIR}" || ! -d "${TARGET_DIR}" ]]; then
    echo "Error: NookFM does not appear to be installed in system/active Python yet. Run ./build.sh first." >&2
    exit 1
  fi
  if [[ "${TARGET_DIR}" == "${SCRIPT_DIR}/nookfm" ]]; then
    echo "Error: Active Python imported nookfm from the repo itself (${TARGET_DIR}); nothing to update." >&2
    exit 1
  fi
  echo "  Target site-packages : ${TARGET_DIR}"
  SYNC_CMD='
    set -e
    src="$1"
    dst="$2"
    find "$src" -type f \( -name "*.py" -o -name "*.desktop" -o -name "*.svg" \) | while read -r f; do
      rel="${f#$src/}"
      install -Dm644 "$f" "$dst/$rel"
    done
    python3 -m compileall -q -f "$dst"
  '
  if [[ -w "${TARGET_DIR}" ]]; then
    bash -c "${SYNC_CMD}" _ "${SCRIPT_DIR}/nookfm" "${TARGET_DIR}"
  else
    sudo bash -c "${SYNC_CMD}" _ "${SCRIPT_DIR}/nookfm" "${TARGET_DIR}"
  fi
  echo "Fast update complete! Existing Rust extension (_nookfm_rs) preserved."
  exit 0
fi

if [[ "${MODE}" == "check" ]]; then
  echo "NookFM AUR & Portable AppImage Build Dry-Run Check"
  echo "  Repository root : ${SCRIPT_DIR}"
  echo "  PYO3 ABI3 Flag  : PYO3_USE_ABI3_FORWARD_COMPATIBILITY=${PYO3_USE_ABI3_FORWARD_COMPATIBILITY}"
  echo "  Cargo config    : $( [[ -f "${SCRIPT_DIR}/.cargo/config.toml" ]] && echo "OK (.cargo/config.toml)" || echo "missing" )"
  echo "  AUR package dir : ${PKG_DIR}"
  echo "  PKGBUILD        : ${PKGBUILD_PATH}"
  echo "  .SRCINFO        : $( [[ -f "${SRCINFO_PATH}" ]] && echo "${SRCINFO_PATH}" || echo "missing" )"
  bash -n "${PKGBUILD_PATH}"
  bash -n "${APPIMAGE_BUILDER}"
  echo "  Script syntax   : OK"
  if command -v paru >/dev/null 2>&1; then
    echo "  paru binary     : $(command -v paru)"
  else
    echo "  paru binary     : NOT FOUND (install paru on Arch Linux to build/install AUR)"
  fi
  echo "  Planned AUR cmd : PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1 paru -Bi ${PKG_DIR}${PARU_EXTRA_ARGS:+ ${PARU_EXTRA_ARGS[*]}}"
  "${APPIMAGE_BUILDER}" --check
  exit 0
fi

if [[ "${MODE}" == "appimage" ]]; then
  exec "${APPIMAGE_BUILDER}" "${APPIMAGE_ARGS[@]}"
fi

if [[ "${MODE}" == "all" ]]; then
  "${APPIMAGE_BUILDER}" "${APPIMAGE_ARGS[@]}"
fi

if [[ "${EUID}" -eq 0 ]]; then
  echo "Error: Do not run ./build.sh as root for AUR/makepkg. makepkg and paru must be run as a regular user." >&2
  exit 1
fi

if [[ "${MODE}" == "srcinfo" ]]; then
  if ! command -v makepkg >/dev/null 2>&1; then
    echo "Error: makepkg not found (Arch Linux base-devel required)." >&2
    exit 1
  fi
  (cd "${PKG_DIR}" && makepkg --printsrcinfo > "${SRCINFO_PATH}")
  echo "Updated ${SRCINFO_PATH}"
  exit 0
fi

if [[ "${MODE}" == "pkg-only" ]]; then
  if ! command -v makepkg >/dev/null 2>&1; then
    echo "Error: makepkg not found (Arch Linux base-devel required)." >&2
    exit 1
  fi
  echo "Building NookFM package without installing (makepkg -f --clean)..."
  (cd "${PKG_DIR}" && makepkg -f --clean)
  exit 0
fi

if ! command -v paru >/dev/null 2>&1; then
  echo "Error: 'paru' is not installed or not in PATH." >&2
  echo "Install paru on Arch Linux first (https://github.com/Morganamilo/paru), or run:" >&2
  echo "  ./build.sh --pkg-only      # build .pkg.tar.zst locally" >&2
  echo "  ./build.sh --appimage      # build portable AppImage" >&2
  exit 1
fi

echo "Building and installing NookFM local AUR package via paru (Python 3.14+ ABI3 enabled)..."
exec paru -Bi "${PKG_DIR}" "${PARU_EXTRA_ARGS[@]}"
