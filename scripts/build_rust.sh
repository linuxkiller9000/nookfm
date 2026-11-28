#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MANIFEST="${REPO_ROOT}/rust/nookfm_rs/Cargo.toml"

if ! command -v cargo >/dev/null 2>&1; then
  echo "Error: cargo/rustc not found. Install Rust on Arch Linux with:" >&2
  echo "  sudo pacman -S rust" >&2
  exit 1
fi

export PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1

if command -v maturin >/dev/null 2>&1; then
  echo "Building NookFM Rust core via maturin (release)..."
  (cd "${REPO_ROOT}" && maturin develop --release -m "${MANIFEST}")
else
  echo "maturin not found; building native .so directly with cargo --release..."
  cargo build --release --manifest-path "${MANIFEST}"
  SO_SRC="${REPO_ROOT}/rust/nookfm_rs/target/release/lib_nookfm_rs.so"
  if [[ ! -f "${SO_SRC}" ]]; then
    SO_SRC="$(find "${REPO_ROOT}/rust/nookfm_rs/target/release" -maxdepth 1 -name 'lib*nookfm_rs*.so' | head -n 1 || true)"
  fi
  if [[ -z "${SO_SRC}" || ! -f "${SO_SRC}" ]]; then
    echo "Error: compiled shared library not found under rust/nookfm_rs/target/release" >&2
    exit 1
  fi
  cp -f "${SO_SRC}" "${REPO_ROOT}/nookfm/_nookfm_rs.so"
  echo "Installed native extension to ${REPO_ROOT}/nookfm/_nookfm_rs.so"
fi

PYTHONPATH="${REPO_ROOT}${PYTHONPATH:+:${PYTHONPATH}}" python3 - <<'PY'
from nookfm.core.rust_bridge import rust_backend_status
st = rust_backend_status()
print("NookFM Rust Core:", "ACTIVE" if st.active else f"INACTIVE ({st.fallback_reason})")
if st.active:
    print(f"  module={st.name} v{st.version} arch={st.target_arch} features={len(st.features)}")
PY
