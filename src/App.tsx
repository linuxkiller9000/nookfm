import { useEffect, useState } from 'react';
import {
  Folder,
  Search,
  Eye,
  RefreshCw,
  Activity,
  Palette,
  Compass,
  Puzzle,
  Terminal,
  ShieldCheck,
  Keyboard,
} from 'lucide-react';
import { ViewProcessMonitor } from './components/ViewProcessMonitor';
import { MediaPreviewPlayer } from './components/MediaPreviewPlayer';
import { ShortcutOverlayModal } from './components/ShortcutOverlayModal';
import { AppearanceLayoutsStudio } from './components/AppearanceLayoutsStudio';

interface ThemePreview {
  name: string;
  isDark: boolean;
  bgWindow: string;
  bgSidebar: string;
  bgSurface: string;
  accent: string;
  textPrimary: string;
  textMuted: string;
  textOnAccent: string;
  border: string;
  description: string;
}

const NICE_L_THEMES: ThemePreview[] = [
  {
    name: 'Nook Dark',
    isDark: true,
    bgWindow: '#0e131b',
    bgSidebar: '#121823',
    bgSurface: '#151c28',
    accent: '#38bdf8',
    textPrimary: '#e6edf7',
    textMuted: '#8b9cb8',
    textOnAccent: '#07111a',
    border: '#232d40',
    description: 'Deep navy and graphite canvas with crisp cyan-blue accents.',
  },
  {
    name: 'Nook Light',
    isDark: false,
    bgWindow: '#f3f5f8',
    bgSidebar: '#eaeef4',
    bgSurface: '#ffffff',
    accent: '#2563eb',
    textPrimary: '#141b26',
    textMuted: '#5b6b80',
    textOnAccent: '#ffffff',
    border: '#d7dee8',
    description: 'Warm daylight paper palette with cobalt blue clarity.',
  },
  {
    name: 'Midnight',
    isDark: true,
    bgWindow: '#07080d',
    bgSidebar: '#0b0d14',
    bgSurface: '#0f121b',
    accent: '#818cf8',
    textPrimary: '#eef2ff',
    textMuted: '#8895b8',
    textOnAccent: '#090915',
    border: '#1d2233',
    description: 'High-contrast obsidian surfaces with electric indigo accents.',
  },
  {
    name: 'Graphite',
    isDark: true,
    bgWindow: '#1c1d1f',
    bgSidebar: '#212225',
    bgSurface: '#25272a',
    accent: '#f59e0b',
    textPrimary: '#eceef0',
    textMuted: '#9ba0aa',
    textOnAccent: '#1b1407',
    border: '#34363b',
    description: 'Neutral carbon-gray workstation theme with amber highlights.',
  },
  {
    name: 'Arctic',
    isDark: false,
    bgWindow: '#e9f1f5',
    bgSidebar: '#dfeaf0',
    bgSurface: '#f7fbfd',
    accent: '#0891b2',
    textPrimary: '#0f2430',
    textMuted: '#4c6d7e',
    textOnAccent: '#ffffff',
    border: '#c5d8e2',
    description: 'Crisp frost-blue light workspace with glacial teal accents.',
  },
  {
    name: 'Minimal',
    isDark: true,
    bgWindow: '#121212',
    bgSidebar: '#121212',
    bgSurface: '#161616',
    accent: '#d4d4d8',
    textPrimary: '#f0f0f0',
    textMuted: '#949494',
    textOnAccent: '#111111',
    border: '#262626',
    description: 'Ultra-clean low-chrome dark slate with quiet borders.',
  },
  {
    name: 'Compact',
    isDark: true,
    bgWindow: '#111618',
    bgSidebar: '#151b1e',
    bgSurface: '#182024',
    accent: '#10b981',
    textPrimary: '#e4ecee',
    textMuted: '#889fa7',
    textOnAccent: '#041912',
    border: '#253137',
    description: 'Dense 1366x768 power-user layout with emerald accents.',
  },
  {
    name: 'Classic',
    isDark: false,
    bgWindow: '#e8e8e8',
    bgSidebar: '#dfdfdf',
    bgSurface: '#ffffff',
    accent: '#2b6cb0',
    textPrimary: '#1e1e1e',
    textMuted: '#5e5e5e',
    textOnAccent: '#ffffff',
    border: '#c8c8c8',
    description: 'Familiar crisp desktop XFCE-inspired neutral light theme.',
  },
];

const MODULES = [
  {
    name: 's-search',
    path: 'nookfm/search/',
    icon: Search,
    summary: 'Async filename (fd) and content (rg) search with bounded Python fallbacks, regex/size/date filters, saved searches, and cancellation.',
  },
  {
    name: 'side-view',
    path: 'nookfm/previews/',
    icon: Eye,
    summary: 'Hardware-accelerated ffmpeg keyframe thumbnails, cached image/PDF previews, 64 KiB bounded text/Markdown, and async folder sizes.',
  },
  {
    name: 'ffc & batch actions',
    path: 'nookfm/ui/dialogs/batch_actions.py',
    icon: RefreshCw,
    summary: 'Dedicated native PySide6 Batch Actions dialogue (Ctrl+B) for bulk rename, bulk move, bulk copy, symlink, chmod + ffc offline converter and matching-folder Extract Here.',
  },
  {
    name: 'view-process & overview',
    path: 'nookfm/tasks/',
    icon: Activity,
    summary: 'Overview Copy/Cut/Delete + custom (+) shortcuts alongside separated active Activity and persistent History tabs.',
  },
  {
    name: 'nice-l',
    path: 'nookfm/design/',
    icon: Palette,
    summary: 'Design token system, 8 distinct themes with synchronized Fusion QPalette & QSS, custom overrides, and reduced-motion helpers.',
  },
  {
    name: 'zoxide & shortcuts',
    path: 'nookfm/navigation/',
    icon: Compass,
    summary: 'First-class native zoxide frecency jumper (Ctrl+J) plus custom file, folder, and shell command shortcuts in the left sidebar.',
  },
];

export default function App() {
  const [selectedTheme, setSelectedTheme] = useState<ThemePreview>(NICE_L_THEMES[0]);
  const [hotkeyOpen, setHotkeyOpen] = useState(false);
  const [statusNote, setStatusNote] = useState<string | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    root.style.colorScheme = selectedTheme.isDark ? 'dark' : 'light';
    root.style.setProperty('--nook-bg', selectedTheme.bgWindow);
    root.style.setProperty('--nook-fg', selectedTheme.textPrimary);
    root.style.setProperty('--nook-border', selectedTheme.border);
    document.body.style.backgroundColor = selectedTheme.bgWindow;
    document.body.style.color = selectedTheme.textPrimary;
  }, [selectedTheme]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inField =
        target !== null &&
        (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable);

      if (e.key === 'Escape' && hotkeyOpen) {
        e.preventDefault();
        setHotkeyOpen(false);
        return;
      }
      if (e.key === 'F1' || ((e.ctrlKey || e.metaKey) && e.key === '/')) {
        e.preventDefault();
        setHotkeyOpen((v) => !v);
        return;
      }
      if (e.key === '?' && !inField) {
        e.preventDefault();
        setHotkeyOpen((v) => !v);
        return;
      }
      if ((e.ctrlKey || e.metaKey) && ['s', 'j', 'b'].includes(e.key.toLowerCase())) {
        e.preventDefault();
        const k = e.key.toLowerCase();
        const label =
          k === 'j'
            ? 'Ctrl+J · Zoxide Quick Jump'
            : k === 'b'
              ? 'Ctrl+B · Batch Actions (Rename / Move / Copy)'
              : 'Ctrl+S · s-search Drawer';
        setStatusNote(`${label} active in native PySide6 NookFM`);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [hotkeyOpen]);

  useEffect(() => {
    if (!statusNote) return;
    const id = window.setTimeout(() => setStatusNote(null), 2600);
    return () => window.clearTimeout(id);
  }, [statusNote]);

  const handleTriggerHotkey = (id: string) => {
    if (id === 'quick_preview') {
      document.getElementById('media-preview-section')?.scrollIntoView({ behavior: 'smooth' });
    } else if (id === 'search_alt' || id === 'search') {
      setStatusNote('Ctrl+S / Ctrl+F opens the async fd + ripgrep s-search drawer in desktop NookFM.');
    } else if (id === 'zoxide_jump') {
      setStatusNote('Ctrl+J opens the native zoxide Quick Jump modal in desktop NookFM.');
    } else {
      setStatusNote(`Shortcut "${id}" is bound globally in desktop NookFM.`);
    }
  };

  return (
    <div
      className="min-h-screen transition-colors duration-200"
      style={{
        backgroundColor: selectedTheme.bgWindow,
        color: selectedTheme.textPrimary,
      }}
    >
      <div className="mx-auto max-w-6xl px-6 py-8">
        <header
          className="mb-8 flex flex-col justify-between gap-4 rounded-xl border p-6 md:flex-row md:items-center"
          style={{
            backgroundColor: selectedTheme.bgSurface,
            borderColor: selectedTheme.border,
          }}
        >
          <div className="flex items-start gap-4">
            <div
              className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl"
              style={{ backgroundColor: selectedTheme.accent, color: selectedTheme.textOnAccent }}
            >
              <Folder className="h-6 w-6" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight">NookFM</h1>
              <p className="mt-1 text-sm" style={{ color: selectedTheme.textMuted }}>
                100% Native Python + PySide6 (Qt6 C++) Linux file manager — zero Electron or Chromium runtime — engineered for Arch Linux (XFCE &amp; Niri/Wayland) on Intel i3-M 370 / 6 GB RAM / 1366x768.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
            <button
              type="button"
              onClick={() => setHotkeyOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 font-sans font-semibold transition"
              style={{
                borderColor: selectedTheme.accent,
                backgroundColor: selectedTheme.bgSidebar,
                color: selectedTheme.accent,
              }}
            >
              <Keyboard className="h-3.5 w-3.5" />
              Hotkeys (?)
            </button>
            <span
              className="rounded-md border px-3 py-1.5"
              style={{ borderColor: selectedTheme.border, backgroundColor: selectedTheme.bgSidebar }}
            >
              ./scripts/nookfm.sh
            </span>
            <span
              className="rounded-md border px-3 py-1.5"
              style={{ borderColor: selectedTheme.border, backgroundColor: selectedTheme.bgSidebar }}
            >
              python3 -m nookfm --diagnostics
            </span>
          </div>
        </header>

        {statusNote && (
          <div
            className="mb-4 rounded-lg border px-4 py-2 text-xs font-medium"
            style={{
              backgroundColor: selectedTheme.bgSurface,
              borderColor: selectedTheme.accent,
              color: selectedTheme.textPrimary,
            }}
          >
            {statusNote}
          </div>
        )}

        <section className="mb-8">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold uppercase tracking-wider" style={{ color: selectedTheme.textMuted }}>
              nice-l Design System Presets (8 Distinct Themes)
            </h2>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
            {NICE_L_THEMES.map((theme) => {
              const active = theme.name === selectedTheme.name;
              return (
                <button
                  key={theme.name}
                  type="button"
                  onClick={() => setSelectedTheme(theme)}
                  className="rounded-lg border p-3 text-left transition"
                  style={{
                    backgroundColor: theme.bgSurface,
                    color: theme.textPrimary,
                    borderColor: active ? selectedTheme.accent : theme.border,
                    boxShadow: active ? `0 0 0 1px ${selectedTheme.accent}` : 'none',
                  }}
                >
                  <div className="mb-2 flex items-center gap-1.5">
                    <span className="h-3 w-3 rounded-full" style={{ backgroundColor: theme.accent }} />
                    <span className="h-3 w-3 rounded-full border" style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }} />
                  </div>
                  <div className="text-xs font-semibold">{theme.name}</div>
                </button>
              );
            })}
          </div>
          <p className="mt-2 text-xs" style={{ color: selectedTheme.textMuted }}>
            Active preview: <strong style={{ color: selectedTheme.textPrimary }}>{selectedTheme.name}</strong> — {selectedTheme.description}
          </p>
        </section>

        <section className="mb-8 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {MODULES.map((mod) => {
            const Icon = mod.icon;
            return (
              <div
                key={mod.name}
                className="rounded-xl border p-5"
                style={{
                  backgroundColor: selectedTheme.bgSurface,
                  borderColor: selectedTheme.border,
                }}
              >
                <div className="mb-2 flex items-center justify-between">
                  <div className="flex items-center gap-2 font-semibold">
                    <Icon className="h-4 w-4" style={{ color: selectedTheme.accent }} />
                    <span>{mod.name}</span>
                  </div>
                  <code className="text-xs" style={{ color: selectedTheme.textMuted }}>
                    {mod.path}
                  </code>
                </div>
                <p className="text-sm leading-relaxed" style={{ color: selectedTheme.textMuted }}>
                  {mod.summary}
                </p>
              </div>
            );
          })}
        </section>

        <AppearanceLayoutsStudio theme={selectedTheme} />

        <MediaPreviewPlayer theme={selectedTheme} />

        <ViewProcessMonitor theme={selectedTheme} />

        <section className="grid gap-4 md:grid-cols-3">
          <div
            className="rounded-xl border p-5"
            style={{ backgroundColor: selectedTheme.bgSurface, borderColor: selectedTheme.border }}
          >
            <div className="mb-2 flex items-center gap-2 font-semibold">
              <Terminal className="h-4 w-4" style={{ color: selectedTheme.accent }} />
              <span>Arch Linux Launch</span>
            </div>
            <pre
              className="overflow-x-auto rounded-lg p-3 text-xs"
              style={{ backgroundColor: selectedTheme.bgWindow, border: `1px solid ${selectedTheme.border}` }}
            >
{`sudo pacman -S python pyside6 xdg-utils
# Optional tools (ffmpeg hw-accel thumbnails, search, archives):
sudo pacman -S ffmpeg fd ripgrep zoxide \\
  imagemagick poppler 7zip udisks2 qt6-wayland
./scripts/nookfm.sh`}
            </pre>
          </div>

          <div
            className="rounded-xl border p-5"
            style={{ backgroundColor: selectedTheme.bgSurface, borderColor: selectedTheme.border }}
          >
            <div className="mb-2 flex items-center gap-2 font-semibold">
              <Puzzle className="h-4 w-4" style={{ color: selectedTheme.accent }} />
              <span>Plugin API v1.0</span>
            </div>
            <p className="text-sm leading-relaxed" style={{ color: selectedTheme.textMuted }}>
              Install modules under <code className="text-xs">~/.local/share/nookfm/plugins/</code> with a{' '}
              <code className="text-xs">plugin.json</code> manifest. Supports context menus, sidebars, settings, previews, conversion engines, metadata, search, shortcuts, and themes with exception isolation.
            </p>
          </div>

          <div
            className="rounded-xl border p-5"
            style={{ backgroundColor: selectedTheme.bgSurface, borderColor: selectedTheme.border }}
          >
            <div className="mb-2 flex items-center gap-2 font-semibold">
              <ShieldCheck className="h-4 w-4" style={{ color: selectedTheme.accent }} />
              <span>Safety &amp; Verification</span>
            </div>
            <p className="text-sm leading-relaxed" style={{ color: selectedTheme.textMuted }}>
              Argument-array subprocesses, path-traversal and archive-bomb guards, FreeDesktop Trash restore, original-preserving temporary conversion staging, and verified Python test suite in <code className="text-xs">tests/</code>.
            </p>
          </div>
        </section>
      </div>

      <ShortcutOverlayModal
        open={hotkeyOpen}
        theme={selectedTheme}
        onClose={() => setHotkeyOpen(false)}
        onTriggerAction={handleTriggerHotkey}
      />
    </div>
  );
}
