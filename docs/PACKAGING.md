# Installing NookFM on Arch, paru, and a local AUR-style repository

There are two PKGBUILDs and they do different jobs.

| File | Use it when |
| --- | --- |
| `packaging/arch/PKGBUILD` | You already have the repository cloned and want to build the package from that working copy. |
| `packaging/aur/PKGBUILD` | You want paru or pacman to fetch the branch from git themselves. This is the one a local repository serves. |

## With paru, straight from the folder

```bash
cd packaging/aur
paru -Bi .            # builds, installs and tracks it as a package
```

`paru -Bi .` reads `PKGBUILD` and `.SRCINFO` from the current folder, so it works
without publishing anything. The package is named `nookfm-git`, provides and
conflicts with `nookfm`, and `pkgver()` puts the commit count in the version so
`paru -Syu` notices new commits on the branch.

## As a local AUR-style repository

```bash
cd packaging/aur
./make-local-repo.sh            # builds, then adds the package to ./repo
sudo pacman -Sy                 # after adding the stanza printed by the script
paru -S nookfm-git
```

The script prints the exact `/etc/pacman.conf` block:

```
[nookfm-local]
SigLevel = Optional TrustAll
Server = file:///path/to/packaging/aur/repo
```

`make-local-repo.sh --install` also installs the built package in one go. To
rebuild after pulling new commits, run the script again: `repo-add --remove`
replaces the old entry, so `pacman -Syu` upgrades instead of complaining about a
downgrade.

## Optional tools

None of these are required to start the app; each one turns on a feature:

```bash
sudo pacman -S fd ripgrep zoxide ffmpeg imagemagick poppler libreoffice-fresh \
               pandoc mpv sshfs gvfs 7zip unrar udisks2 qt6-wayland
```

The app detects what is present and says so in Settings, so a bare install still
opens folders, previews, converts text documents and manages git.

## What gets installed

- `python -m installer` puts the Python package in `/usr/lib/python3.*/site-packages`
- `/usr/share/applications/nookfm.desktop`
- `/usr/share/icons/hicolor/scalable/apps/nookfm.svg`
- `/usr/share/doc/nookfm-git/README.md` and `TESTER-CHECKLIST.md`

Nothing is written to the user's home during install; settings and thumbnails go
to `~/.config/nookfm` and `~/.local/share/nookfm` on first run.
