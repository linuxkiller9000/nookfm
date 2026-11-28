# Installing & Running NookFM on Arch Linux

## 1. Required Packages

```bash
sudo pacman -S python pyside6 xdg-utils
```

For native Wayland support under **Niri**:

```bash
sudo pacman -S qt6-wayland
```

*(If `qt6-wayland` is unavailable, NookFM runs automatically via XWayland without requiring Niri config changes.)*

## 2. Optional Feature Utilities (Install Only What You Want)

| Feature | Arch Package(s) |
|---|---|
| `s-search` fast filename & content search | `sudo pacman -S fd ripgrep` |
| `zoxide` smart directory jumping | `sudo pacman -S zoxide` |
| `side-view` inline audio/video player | `sudo pacman -S mpv` |
| `ffc` video/audio conversion & video thumbnails | `sudo pacman -S ffmpeg` |
| `ffc` image conversion | `sudo pacman -S imagemagick python-pillow` |
| `side-view` & `ffc` PDF support | `sudo pacman -S poppler` |
| `ffc` office document conversion | `sudo pacman -S libreoffice-fresh pandoc` |
| `7z` & `rar` archive tools | `sudo pacman -S 7zip unrar` |
| Removable drive mount / safe eject | `sudo pacman -S udisks2 glib2` |
| XFCE terminal integration | `sudo pacman -S xfce4-terminal` |

## 3. Running in Development Mode

```bash
chmod +x scripts/nookfm.sh
./scripts/nookfm.sh
# or open a specific folder:
./scripts/nookfm.sh ~/Documents
```

Check detected system tools without starting the GUI:

```bash
python3 -m nookfm --diagnostics
```

## 4. Building & Installing as a Local AUR Package (`paru`)

Run the root build script as your normal user (do not run as `root` — `paru` prompts for `sudo` when installing):

```bash
./build.sh
```

This invokes `paru -Bi ./packaging/arch`, compiling the Rust core extension (`_nookfm_rs`) alongside the Python package and installing `nookfm`, `/usr/share/applications/nookfm.desktop`, and `/usr/share/icons/hicolor/scalable/apps/nookfm.svg`.

Useful alternatives:

```bash
./build.sh --check                    # Validate PKGBUILD, Cargo ABI3 config & paths (dry-run)
./build.sh --pkg-only                 # Build locally with makepkg without installing
./build.sh --appimage --download-tool # Build standalone portable dist/NookFM-*.AppImage
(cd packaging/arch && makepkg -si)    # Direct makepkg workflow
```

To run the portable AppImage without touching host config (`~/.config/nookfm`):

```bash
./dist/NookFM-2.1.0-x86_64.AppImage --portable
```

## 5. Uninstalling

If installed with `pacman`/`makepkg`:

```bash
sudo pacman -Rns nookfm
```

To also remove user configuration, cache, and SQLite task history:

```bash
rm -rf ~/.config/nookfm ~/.local/share/nookfm ~/.cache/nookfm ~/.local/state/nookfm
```
