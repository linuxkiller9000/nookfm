import { useEffect, useMemo, useRef, useState } from 'react';
import { Keyboard, Search, X } from 'lucide-react';
import type { MonitorTheme } from './ViewProcessMonitor';

export interface HotkeyEntry {
  id: string;
  category: 'Navigation' | 'Search & Filter' | 'View & Preview' | 'Files & Operations' | 'Tools & System';
  label: string;
  description: string;
  keys: string;
}

export const NOOK_SHORTCUTS: HotkeyEntry[] = [
  {
    id: 'zoxide_jump',
    category: 'Navigation',
    label: 'Zoxide Quick Jump',
    description: 'Jump to frecent directories via native zoxide index',
    keys: 'Ctrl+J',
  },
  {
    id: 'focus_location',
    category: 'Navigation',
    label: 'Focus Location Bar',
    description: 'Switch to editable path bar or type z:<query>',
    keys: 'Ctrl+L',
  },
  {
    id: 'back',
    category: 'Navigation',
    label: 'Back / Forward / Up',
    description: 'Navigate tab directory history or parent folder',
    keys: 'Alt+Left / Alt+Right / Alt+Up',
  },
  {
    id: 'new_tab',
    category: 'Navigation',
    label: 'New Tab / Close Tab',
    description: 'Open or close directory tabs cleanly',
    keys: 'Ctrl+T / Ctrl+W',
  },
  {
    id: 'search_alt',
    category: 'Search & Filter',
    label: 's-search (Primary)',
    description: 'Toggle async fd + ripgrep filename & content search drawer',
    keys: 'Ctrl+S',
  },
  {
    id: 'search',
    category: 'Search & Filter',
    label: 's-search (Alt)',
    description: 'Alternate binding for s-search drawer',
    keys: 'Ctrl+F',
  },
  {
    id: 'quick_preview',
    category: 'View & Preview',
    label: 'side-view Quick Preview',
    description: 'Open lightweight quick preview modal via hw-accelerated ffmpeg thumbnails',
    keys: 'Space',
  },
  {
    id: 'toggle_hidden',
    category: 'View & Preview',
    label: 'Toggle Hidden Files',
    description: 'Show or hide dotfiles in all 6 file views',
    keys: 'Ctrl+H',
  },
  {
    id: 'refresh',
    category: 'View & Preview',
    label: 'Refresh View',
    description: 'Reload active directory listing',
    keys: 'Ctrl+R / F5',
  },
  {
    id: 'copy_cut_paste',
    category: 'Files & Operations',
    label: 'Copy / Cut / Paste',
    description: 'Standard clipboard operations (also Drag & Drop anywhere)',
    keys: 'Ctrl+C / Ctrl+X / Ctrl+V',
  },
  {
    id: 'rename_delete',
    category: 'Files & Operations',
    label: 'Rename / Trash / Permanent Delete',
    description: 'Rename or move items to FreeDesktop Trash',
    keys: 'F2 / Del / Shift+Del',
  },
  {
    id: 'batch_actions',
    category: 'Files & Operations',
    label: 'Batch Actions Dialog',
    description: 'Open dedicated PySide6 Batch Actions dialog (bulk rename, move, copy, chmod)',
    keys: 'Ctrl+B',
  },
  {
    id: 'new_folder',
    category: 'Files & Operations',
    label: 'New Folder',
    description: 'Create directory in active folder',
    keys: 'Ctrl+Shift+N',
  },
  {
    id: 'open_converter',
    category: 'Tools & System',
    label: 'Open ffc Converter',
    description: 'Launch Universal Offline Conversion Center',
    keys: 'Ctrl+Shift+C',
  },
  {
    id: 'open_terminal',
    category: 'Tools & System',
    label: 'Open Terminal',
    description: 'Open XFCE/Wayland terminal in current folder',
    keys: 'F4',
  },
  {
    id: 'shortcut_overlay',
    category: 'Tools & System',
    label: 'Keyboard Shortcut Overlay',
    description: 'Toggle this NookFM global hotkey overlay',
    keys: '? / F1 / Ctrl+/',
  },
];

interface ShortcutOverlayModalProps {
  open: boolean;
  theme: MonitorTheme;
  onClose: () => void;
  onTriggerAction: (id: string) => void;
}

export function ShortcutOverlayModal({ open, theme, onClose, onTriggerAction }: ShortcutOverlayModalProps) {
  const [query, setQuery] = useState('');
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) {
      setQuery('');
      return;
    }
    const id = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => window.clearTimeout(id);
  }, [open]);

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase();
    const map = new Map<string, HotkeyEntry[]>();
    for (const item of NOOK_SHORTCUTS) {
      if (q) {
        const hay = `${item.category} ${item.label} ${item.description} ${item.keys}`.toLowerCase();
        if (!hay.includes(q)) continue;
      }
      const list = map.get(item.category) ?? [];
      list.push(item);
      map.set(item.category, list);
    }
    return Array.from(map.entries());
  }, [query]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="NookFM Global Keyboard Shortcuts"
      onClick={onClose}
    >
      <div
        className="flex max-h-[85vh] w-full max-w-3xl flex-col rounded-2xl border p-5 shadow-2xl"
        style={{
          backgroundColor: theme.bgSurface,
          borderColor: theme.border,
          color: theme.textPrimary,
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-lg font-bold">
              <Keyboard className="h-5 w-5" style={{ color: theme.accent }} />
              <span>NookFM Global Keyboard Shortcuts</span>
            </div>
            <p className="mt-0.5 text-xs" style={{ color: theme.textMuted }}>
              Environment: Arch Linux (XFCE &amp; Niri/Wayland) · Click a shortcut to highlight its section in preview
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-medium transition"
            style={{
              backgroundColor: theme.bgWindow,
              borderColor: theme.border,
              color: theme.textPrimary,
            }}
          >
            <span>Esc</span>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        <div
          className="mb-4 flex items-center gap-2 rounded-lg border px-3 py-2"
          style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }}
        >
          <Search className="h-4 w-4 shrink-0" style={{ color: theme.textMuted }} />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter shortcuts (e.g. Ctrl+J, Ctrl+S, ffmpeg, search)..."
            className="w-full bg-transparent text-sm outline-none"
            style={{ color: theme.textPrimary }}
          />
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto pr-1">
          {grouped.length === 0 ? (
            <div className="py-10 text-center text-sm" style={{ color: theme.textMuted }}>
              No shortcuts match &ldquo;{query}&rdquo;.
            </div>
          ) : (
            grouped.map(([category, items]) => (
              <div key={category}>
                <div
                  className="mb-2 text-[11px] font-bold uppercase tracking-wider"
                  style={{ color: theme.accent }}
                >
                  {category}
                </div>
                <div className="grid gap-2 sm:grid-cols-2">
                  {items.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        onTriggerAction(item.id);
                        onClose();
                      }}
                      className="flex items-center justify-between gap-3 rounded-lg border p-3 text-left transition hover:opacity-95"
                      style={{
                        backgroundColor: theme.bgWindow,
                        borderColor: theme.border,
                        color: theme.textPrimary,
                      }}
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-semibold">{item.label}</div>
                        <div className="mt-0.5 text-[11px] leading-snug" style={{ color: theme.textMuted }}>
                          {item.description}
                        </div>
                      </div>
                      <kbd
                        className="shrink-0 rounded border px-2 py-1 font-mono text-[11px] font-semibold"
                        style={{
                          backgroundColor: theme.bgSidebar,
                          borderColor: theme.border,
                          color: theme.accent,
                        }}
                      >
                        {item.keys}
                      </kbd>
                    </button>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
