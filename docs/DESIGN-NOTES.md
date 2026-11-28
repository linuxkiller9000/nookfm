# Design notes: the VLC redesign theme

Source: Juxtopposed, "I Redesigned VLC After 25 Years" (youtu.be/ERFeOgqk324).
The palette is not published in the description; the rules below come from the
narration, and the exact hexes come from us until a Figma export arrives.

## What the design says

- One accent: traffic-cone orange. Everything else is neutral gray on near-black.
- Two-tone icons (gray + orange) where a menu icon is not clickable; a monochrome
  set everywhere else.
- Rectangular, but less sharp than old VLC. Nothing circular.
- The player is one thin control row: play/pause slightly larger, prev/next either
  side, fullscreen and settings on the right, subtitle and audio track menus at the
  bottom right, a thick seek bar, a volume control that reads as a cone.
- In fullscreen the top bar with the title appears when you hover near it.
- Settings are one clean list with an info icon per setting, grouped into a dozen
  categories, hotkeys in their own window.

## What we shipped

- `appearance.theme` = "VLC Redesign Dark" or "VLC Redesign Light" (presets in
  `nookfm/design/themes.py`), with the same token names as every other theme, so
  every colour stays configurable.
- Accent override still works: `appearance.accent_color` replaces the orange
  everywhere without touching the rest of the palette.
- Radii are softened, not round: 3 / 5 / 8 / 12.

## Atlas: the working doctrine

- Dark first. "Atlas Dark" is the default theme and every part starts on the Atlas look;
  "Classic everywhere" in Settings > Appearance puts the old interface back exactly.
- Calm, direct, no decoration for its own sake. Hairlines instead of boxes, air instead
  of borders, one accent, no gradients or shadows except the floating right panel and menus.
- Keyboard first. Ctrl+K sits in the top bar with its key printed beside it; every row
  that can be reached by a key shows the key; shortcut hints are visible, not hidden.
- Common actions are one click or one key away, and the next step is always obvious.
- Dense but not cramped: path, selection count and size, and free space stay visible at
  all times in the status bar.
- Quick filter and search are always one keystroke away (Ctrl+F filter, Ctrl+K palette).
- Sensible defaults that save clicks, and every option is still a setting.
- New looks are added to the registry in `nookfm/design/parts.py`; each part picks its
  look from that list, so nothing here is all-or-nothing.

## Still open

- Exact hexes, spacing scale, type scale and frame images need a Figma export
  (PNG or SVG) or a personal access token; the community file refuses anonymous
  fetches, and a `.fig` is a kiwi-encoded binary inside a zip that needs a parser
  plus access to the file.
- Converting `.fig` into Qt `.ui` later: there is no reliable converter. A
  realistic path is to read the node tree (colours, text styles, box geometry) and
  generate a stylesheet plus a rough widget tree, then fix it by hand. Frames as
  images are the honest fallback for pixel accuracy.
