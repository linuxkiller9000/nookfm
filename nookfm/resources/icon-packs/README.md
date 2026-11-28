# MonoSlate Icon Theme (Dark & Light)

A minimalist, non-colorful monochrome Linux icon theme built to the freedesktop.org Icon Theme Specification for **GTK3 / GTK4** and **Qt5 / Qt6** desktops (including Wayland compositors like niri/Hyprland/Sway, GNOME, KDE Plasma, XFCE, and LXQt).

## Included Variants
- **MonoSlate-Dark** — Neutral silver/off-white glyphs on dark charcoal surfaces (for dark themes).
- **MonoSlate-Light** — Neutral charcoal/ink glyphs on soft ash surfaces (for light themes).

## Coverage (Per Variant)
- **Unique SVG icons:** 410
- **Symlink aliases (GTK, Qt/KDE, Flatpak reverse-DNS IDs):** 1310
- **Total icon entries per variant:** 1720
- **Categories:** `apps`, `places` (folders), `mimetypes` (files), `devices`, `actions` (with `-symbolic`), `status` (with `-symbolic`), `categories`, `emblems`.

## Quick Install
```bash
tar -xzf MonoSlate-Icon-Theme.tar.gz
cd MonoSlate-Icon-Theme
./install.sh
```

To install system-wide (requires sudo):
```bash
sudo ./install.sh /usr/share/icons
```

## Applying the Theme
- **GTK (Wayland / niri / Sway / GNOME):**
  - `gsettings set org.gnome.desktop.interface icon-theme 'MonoSlate-Dark'`
  - Or set `gtk-icon-theme-name=MonoSlate-Dark` in `~/.config/gtk-3.0/settings.ini` and `~/.config/gtk-4.0/settings.ini` (or via `nwg-look`).
- **Qt (qt5ct / qt6ct / KDE Plasma):**
  - Select **MonoSlate-Dark** (or **MonoSlate-Light**) in `qt5ct` / `qt6ct` (with `QT_QPA_PLATFORMTHEME=qt6ct` or `qt5ct`), or in KDE System Settings -> Icons.
