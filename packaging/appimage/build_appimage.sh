#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
TOOLS_DIR="${SCRIPT_DIR}/tools"
BUILD_WORK_DIR="${REPO_ROOT}/build/appimage"
APPDIR="${BUILD_WORK_DIR}/NookFM.AppDir"
DIST_DIR="${REPO_ROOT}/dist"

export PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1

ARCH="${ARCH:-$(uname -m)}"
VERSION="$(python3 - <<PY
import re
from pathlib import Path
txt = (Path("${REPO_ROOT}") / "nookfm" / "__init__.py").read_text(encoding="utf-8")
m = re.search(r'__version__\s*=\s*"([^"]+)"', txt)
print(m.group(1) if m else "2.4.3")
PY
)"

OUTPUT_APPIMAGE="${DIST_DIR}/NookFM-${VERSION}-${ARCH}.AppImage"
APPDIR_ONLY=0
DOWNLOAD_TOOL=0
CHECK_ONLY=0

usage() {
  cat <<'EOF'
Usage: ./packaging/appimage/build_appimage.sh [OPTIONS]

Build a standalone, portable NookFM AppImage (bundling Python, PySide6/Qt6, and native Rust _nookfm_rs).

Options:
  --appdir-only     Assemble portable AppDir only (skip packing .AppImage)
  --download-tool   Auto-download official appimagetool if missing locally
  --output PATH     Custom output .AppImage path
  --check           Validate paths/assets/environment without building (dry-run)
  -h, --help        Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --appdir-only)
      APPDIR_ONLY=1
      shift
      ;;
    --download-tool)
      DOWNLOAD_TOOL=1
      shift
      ;;
    --output)
      OUTPUT_APPIMAGE="$2"
      shift 2
      ;;
    --check|--dry-run)
      CHECK_ONLY=1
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

DESKTOP_SRC="${REPO_ROOT}/packaging/xdg/nookfm.desktop"
ICON_SRC="${REPO_ROOT}/packaging/xdg/nookfm.svg"
[[ -f "${DESKTOP_SRC}" ]] || DESKTOP_SRC="${REPO_ROOT}/nookfm/resources/nookfm.desktop"
[[ -f "${ICON_SRC}" ]] || ICON_SRC="${REPO_ROOT}/nookfm/resources/icons/nookfm.svg"

find_appimagetool() {
  if command -v appimagetool >/dev/null 2>&1; then
    command -v appimagetool
    return 0
  fi
  local candidate="${TOOLS_DIR}/appimagetool-${ARCH}.AppImage"
  if [[ -x "${candidate}" ]]; then
    echo "${candidate}"
    return 0
  fi
  return 1
}

if [[ "${CHECK_ONLY}" -eq 1 ]]; then
  echo "NookFM Portable AppImage Dry-Run Check"
  echo "  Repository root : ${REPO_ROOT}"
  echo "  Version / Arch  : ${VERSION} / ${ARCH}"
  echo "  PYO3 ABI3 Flag  : PYO3_USE_ABI3_FORWARD_COMPATIBILITY=${PYO3_USE_ABI3_FORWARD_COMPATIBILITY}"
  echo "  Desktop file    : ${DESKTOP_SRC}"
  echo "  SVG Icon        : ${ICON_SRC}"
  echo "  AppDir target   : ${APPDIR}"
  echo "  AppImage target : ${OUTPUT_APPIMAGE}"
  if tool_bin="$(find_appimagetool)"; then
    echo "  appimagetool    : ${tool_bin}"
  else
    echo "  appimagetool    : NOT FOUND (pass --download-tool or install appimagetool)"
  fi
  exit 0
fi

echo "==> Building NookFM v${VERSION} (${ARCH}) portable AppDir..."
rm -rf "${BUILD_WORK_DIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/lib" "${APPDIR}/usr/plugins" \
         "${APPDIR}/usr/share/applications" "${APPDIR}/usr/share/icons/hicolor/scalable/apps" \
         "${DIST_DIR}"

# Step 1: Build native Rust extension with Python 3.14+ ABI3 compatibility
export PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1
if command -v cargo >/dev/null 2>&1; then
  "${REPO_ROOT}/scripts/build_rust.sh" || true
else
  echo "Warning: cargo not found; AppImage will bundle pure-Python fallback core." >&2
fi

# Step 2: Copy Python interpreter, libpython, stdlib, PySide6/shiboken6, Qt6 libs & plugins, and nookfm package
PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_BIN="$(python3 -c 'import sys; print(sys.executable)')"
PY_STDLIB="$(python3 -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"
SITE_DIR="${APPDIR}/usr/lib/python${PY_VER}/site-packages"
mkdir -p "${SITE_DIR}"
ln -sfn "python${PY_VER}" "${APPDIR}/usr/lib/python"

cp -L "${PY_BIN}" "${APPDIR}/usr/bin/python3"
chmod +x "${APPDIR}/usr/bin/python3"

# Bundle libpython if dynamically linked
python3 - <<PY
import re, shutil, subprocess
from pathlib import Path

lib_dir = Path("${APPDIR}/usr/lib")
py_bin = "${PY_BIN}"
try:
    out = subprocess.check_output(["ldd", py_bin], text=True)
    for line in out.splitlines():
        m = re.search(r"=>\s+(/\S+)\s+\(", line)
        if not m:
            continue
        src = Path(m.group(1))
        if src.name.startswith("libpython") and src.exists():
            shutil.copy2(src, lib_dir / src.name)
except Exception as exc:
    print(f"Note: skipped ldd libpython check: {exc}")
PY

# Bundle Python stdlib cleanly (omit heavy test/idlelib/tkinter/ensurepip caches)
echo "==> Bundling Python ${PY_VER} runtime & stdlib..."
mkdir -p "${APPDIR}/usr/lib/python${PY_VER}"
python3 - <<PY
import shutil
from pathlib import Path

src_std = Path("${PY_STDLIB}")
dst_std = Path("${APPDIR}/usr/lib/python${PY_VER}")
ignore = shutil.ignore_patterns("__pycache__", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages")
for item in src_std.iterdir():
    if item.name in {"site-packages", "__pycache__", "test", "idlelib", "tkinter", "turtledemo", "ensurepip"}:
        continue
    target = dst_std / item.name
    if item.is_dir():
        shutil.copytree(item, target, ignore=ignore, dirs_exist_ok=True, symlinks=False)
    else:
        shutil.copy2(item, target)
PY

# Install nookfm (prefer wheel built with maturin/build so Rust .so is included cleanly)
WHEEL_TMP="${BUILD_WORK_DIR}/wheel"
mkdir -p "${WHEEL_TMP}"
if python3 -m build --help >/dev/null 2>&1; then
  echo "==> Building NookFM wheel (PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1)..."
  (cd "${REPO_ROOT}" && python3 -m build --wheel --no-isolation --outdir "${WHEEL_TMP}")
  python3 -m zipfile -e "${WHEEL_TMP}"/*.whl "${SITE_DIR}"
else
  echo "==> Copying nookfm package directly into AppDir site-packages..."
  cp -a "${REPO_ROOT}/nookfm" "${SITE_DIR}/"
fi

# Bundle PySide6, shiboken6, PIL (if present) and Qt6 libraries + plugins
echo "==> Bundling PySide6 / Qt6 runtime libraries and plugins..."
python3 - <<PY
import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

site_dir = Path("${SITE_DIR}")
lib_dir = Path("${APPDIR}/usr/lib")
plugin_dir = Path("${APPDIR}/usr/plugins")

for pkg_name in ("shiboken6", "PySide6", "PIL"):
    spec = importlib.util.find_spec(pkg_name)
    if spec is None or not spec.submodule_search_locations:
        if pkg_name in ("shiboken6", "PySide6"):
            print(f"Warning: {pkg_name} not found in host Python; AppImage will require host {pkg_name} unless installed before build.")
        continue
    src_pkg = Path(list(spec.submodule_search_locations)[0])
    dst_pkg = site_dir / pkg_name
    shutil.copytree(
        src_pkg,
        dst_pkg,
        ignore=shutil.ignore_patterns("__pycache__", "Qt/qml", "examples", "doc", "*.a"),
        dirs_exist_ok=True,
        symlinks=False,
    )

# Collect Qt6 / Shiboken / PySide shared libs via ldd across PySide6 .so files
skip_prefixes = (
    "libc.so", "libm.so", "libdl.so", "libpthread.so", "librt.so", "libstdc++.so",
    "libgcc_s.so", "ld-linux", "libGL", "libEGL", "libvulkan", "libdrm",
    "libX11", "libxcb", "libwayland-client", "libwayland-cursor", "libwayland-egl",
)
copy_prefixes = ("libQt6", "libpyside6", "libshiboken6", "libicu", "libdouble-conversion", "libb2", "libpcre2-16", "libmd4c")

pyside_dir = site_dir / "PySide6"
if pyside_dir.is_dir():
    for so_file in list(pyside_dir.glob("*.so"))[:12]:
        try:
            out = subprocess.check_output(["ldd", str(so_file)], text=True)
        except Exception:
            continue
        for line in out.splitlines():
            m = re.search(r"=>\s+(/\S+)\s+\(", line)
            if not m:
                continue
            src = Path(m.group(1))
            if not src.exists():
                continue
            if any(src.name.startswith(p) for p in skip_prefixes):
                continue
            if any(src.name.startswith(p) for p in copy_prefixes):
                dst = lib_dir / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)

# Copy essential Qt6 plugins (Wayland + XCB + SVG/Image formats)
qt_plugin_candidates = [
    pyside_dir / "Qt" / "plugins",
    Path("/usr/lib/qt6/plugins"),
    Path("/usr/lib64/qt6/plugins"),
]
needed_plugin_subdirs = (
    "platforms",
    "wayland-shell-integration",
    "wayland-decoration-client",
    "wayland-graphics-integration-client",
    "xcbglintegrations",
    "imageformats",
    "iconengines",
    "tls",
    "platformthemes",
)
for cand in qt_plugin_candidates:
    if cand.is_dir():
        for sub in needed_plugin_subdirs:
            sub_src = cand / sub
            if sub_src.is_dir():
                shutil.copytree(sub_src, plugin_dir / sub, dirs_exist_ok=True, symlinks=False)
        break
PY

# Step 3: Install launcher wrapper, AppRun, desktop file & icon
cat > "${APPDIR}/usr/bin/nookfm" <<'EOF'
#!/usr/bin/env bash
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
exec "${HERE}/AppRun" "$@"
EOF
chmod +x "${APPDIR}/usr/bin/nookfm"

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export PYTHONHOME="${HERE}/usr"
export PYTHONPATH="${HERE}/usr/lib/python/site-packages${PYTHONPATH:+:${PYTHONPATH}}"
export LD_LIBRARY_PATH="${HERE}/usr/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
export QT_PLUGIN_PATH="${HERE}/usr/plugins${QT_PLUGIN_PATH:+:${QT_PLUGIN_PATH}}"
export PATH="${HERE}/usr/bin:${PATH}"
export NOOKFM_APPIMAGE=1
export NOOKFM_APPDIR="${HERE}"

if [[ -n "${WAYLAND_DISPLAY:-}" && -z "${QT_QPA_PLATFORM:-}" ]]; then
  export QT_QPA_PLATFORM="wayland;xcb"
fi

# Enable portable sidecar home automatically if "<Name>.AppImage.home" folder exists alongside the AppImage
if [[ -n "${APPIMAGE:-}" && -d "${APPIMAGE}.home" && -z "${NOOKFM_PORTABLE_DIR:-}" ]]; then
  export NOOKFM_PORTABLE_DIR="${APPIMAGE}.home"
fi

exec "${HERE}/usr/bin/python3" -m nookfm "$@"
EOF
chmod +x "${APPDIR}/AppRun"

cp -f "${DESKTOP_SRC}" "${APPDIR}/nookfm.desktop"
cp -f "${DESKTOP_SRC}" "${APPDIR}/usr/share/applications/nookfm.desktop"
cp -f "${ICON_SRC}" "${APPDIR}/nookfm.svg"
cp -f "${ICON_SRC}" "${APPDIR}/.DirIcon"
cp -f "${ICON_SRC}" "${APPDIR}/usr/share/icons/hicolor/scalable/apps/nookfm.svg"

if [[ "${APPDIR_ONLY}" -eq 1 ]]; then
  echo "Portable AppDir assembled at: ${APPDIR}"
  echo "Run directly with: ${APPDIR}/AppRun"
  exit 0
fi

APPIMAGETOOL=""
if tool_found="$(find_appimagetool)"; then
  APPIMAGETOOL="${tool_found}"
elif [[ "${DOWNLOAD_TOOL}" -eq 1 ]]; then
  mkdir -p "${TOOLS_DIR}"
  TOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${ARCH}.AppImage"
  APPIMAGETOOL="${TOOLS_DIR}/appimagetool-${ARCH}.AppImage"
  echo "==> Downloading appimagetool from ${TOOL_URL}..."
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "${TOOL_URL}" -o "${APPIMAGETOOL}"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "${APPIMAGETOOL}" "${TOOL_URL}"
  else
    echo "Error: Neither curl nor wget found to download appimagetool." >&2
    exit 1
  fi
  chmod +x "${APPIMAGETOOL}"
else
  echo "Error: 'appimagetool' not found." >&2
  echo "Options:" >&2
  echo "  1) Re-run with auto-download: ./build.sh --appimage --download-tool" >&2
  echo "  2) Install on Arch Linux:     paru -S appimagetool-bin" >&2
  echo "  3) Use assembled AppDir now:  ${APPDIR}/AppRun" >&2
  exit 1
fi

echo "==> Packing portable AppImage -> ${OUTPUT_APPIMAGE}"
ARCH="${ARCH}" APPIMAGE_EXTRACT_AND_RUN=1 "${APPIMAGETOOL}" "${APPDIR}" "${OUTPUT_APPIMAGE}"
chmod +x "${OUTPUT_APPIMAGE}"
echo "Success! Portable AppImage created at: ${OUTPUT_APPIMAGE}"
echo "Run with: ${OUTPUT_APPIMAGE}  (or pass --portable for isolated sidecar config/data)"
