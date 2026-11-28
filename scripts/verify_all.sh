#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

echo "[1/4] Python bytecode compilation check..."
python3 -m py_compile $(find nookfm tests -name '*.py')

echo "[2/4] Shell script syntax checks..."
bash -n build.sh scripts/build_rust.sh scripts/nookfm.sh packaging/arch/PKGBUILD packaging/appimage/build_appimage.sh
./build.sh --check

echo "[3/4] Running NookFM unit tests..."
python3 -m unittest discover -s tests -v

echo "[4/4] Running headless CLI diagnostics..."
python3 -m nookfm --diagnostics

echo "All NookFM verification checks completed cleanly."
