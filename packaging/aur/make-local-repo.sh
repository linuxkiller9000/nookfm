#!/usr/bin/env bash
# Build nookfm-git and put it in a local pacman repository, so paru and pacman
# can install and upgrade it like any other package.
#
#   ./make-local-repo.sh                 build and add to ./repo
#   ./make-local-repo.sh --install       also install it right away
#   REPO_DIR=/srv/nookfm-repo ./make-local-repo.sh
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="${REPO_DIR:-${here}/repo}"
do_install=0
[[ "${1:-}" == "--install" ]] && do_install=1

for tool in makepkg repo-add; do
  if ! command -v "${tool}" >/dev/null 2>&1; then
    echo "error: ${tool} not found. On Arch: pacman -S base-devel pacman-contrib" >&2
    exit 1
  fi
done

cd "${here}"
rm -f ./*.pkg.tar.zst
makepkg -f --noconfirm
pkg_file="$(ls -1 ./*.pkg.tar.zst | head -n1)"

mkdir -p "${repo_dir}"
cp -f "${pkg_file}" "${repo_dir}/"
repo-add --remove "${repo_dir}/nookfm-local.db.tar.gz" "${repo_dir}/${pkg_file##*/}"

cat <<CONF

Package built: ${pkg_file}
Repository:    ${repo_dir}

Add it to /etc/pacman.conf:

  [nookfm-local]
  SigLevel = Optional TrustAll
  Server = file://${repo_dir}

Then:

  sudo pacman -Sy
  paru -S nookfm-git          # or: sudo pacman -S nookfm-git

CONF

if [[ "${do_install}" == "1" ]]; then
  sudo pacman -U --noconfirm "${pkg_file}"
fi
