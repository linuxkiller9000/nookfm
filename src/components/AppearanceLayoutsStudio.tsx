import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  ChevronRight,
  Compass,
  EyeOff,
  FileText,
  Folder,
  FolderOpen,
  Home,
  Keyboard,
  LayoutTemplate,
  MousePointerClick,
  PanelRight,
  Plus,
  RefreshCw,
  Search,
  Settings,
  Sliders,
  X,
} from 'lucide-react';

interface ThemeTokens {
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
}

type LayoutId = 'classic' | 'zen_sidebar' | 'zen_single' | 'zen_compact' | 'zen_clean';
type TopbarKey =
  | 'nav_buttons'
  | 'location_bar'
  | 'view_switcher'
  | 'hidden_toggle'
  | 'zoxide'
  | 'search'
  | 'convert'
  | 'batch'
  | 'hotkeys'
  | 'inspector'
  | 'settings';

type HoverMode = 'single_click_only' | 'always' | 'off';

const LAYOUT_OPTIONS: Array<{
  id: LayoutId;
  name: string;
  tagline: string;
  description: string;
  verticalTabs: boolean;
  autoHideTop: boolean;
  framed: boolean;
}> = [
  {
    id: 'classic',
    name: 'Classic (Default)',
    tagline: 'Top Toolbar + Horizontal Tabs',
    description: 'Original NookFM layout with full top toolbar and collapsible horizontal tab strip.',
    verticalTabs: false,
    autoHideTop: false,
    framed: false,
  },
  {
    id: 'zen_sidebar',
    name: 'Zen Vertical Tabs',
    tagline: 'Vertical Tab Rail + Top Bar',
    description: 'Moves open tabs into the left sidebar rail while keeping the full top address bar.',
    verticalTabs: true,
    autoHideTop: false,
    framed: false,
  },
  {
    id: 'zen_single',
    name: 'Zen Single Toolbar',
    tagline: 'Slim Chrome + Vertical Tabs',
    description: 'Combines vertical tab management with a compressed single toolbar for 1366x768 displays.',
    verticalTabs: true,
    autoHideTop: false,
    framed: false,
  },
  {
    id: 'zen_compact',
    name: 'Zen Compact Mode',
    tagline: 'Auto-Hiding Top Chrome',
    description: 'Hides top chrome until mouse hovers the top reveal edge; vertical tabs remain tidy in sidebar.',
    verticalTabs: true,
    autoHideTop: true,
    framed: false,
  },
  {
    id: 'zen_clean',
    name: 'Zen Floating Canvas',
    tagline: 'Framed Rounded Panes',
    description: 'Surrounds the file explorer canvas with clean gutters and rounded surface borders.',
    verticalTabs: false,
    autoHideTop: false,
    framed: true,
  },
];

const TOPBAR_LABELS: Array<{ key: TopbarKey; label: string }> = [
  { key: 'nav_buttons', label: 'Back / Fwd / Up / Home / Refresh' },
  { key: 'location_bar', label: 'Location & Breadcrumbs' },
  { key: 'view_switcher', label: 'View Mode Switcher' },
  { key: 'hidden_toggle', label: 'Show Hidden (.*)' },
  { key: 'zoxide', label: 'Zoxide Jump (z)' },
  { key: 'search', label: 's-search' },
  { key: 'convert', label: 'ffc Converter' },
  { key: 'batch', label: 'Batch Actions' },
  { key: 'hotkeys', label: 'Shortcuts (?)' },
  { key: 'inspector', label: 'Inspector Toggle' },
  { key: 'settings', label: 'Settings Gear' },
];

const SAMPLE_ENTRIES = [
  { name: 'Documents', kind: 'folder' as const, meta: 'Folder · 14 items' },
  { name: 'Downloads', kind: 'folder' as const, meta: 'Folder · 9 items' },
  { name: 'nookfm-notes.md', kind: 'file' as const, meta: '4.2 KiB · Markdown' },
  { name: 'arch-rice.png', kind: 'file' as const, meta: '812 KiB · PNG Image' },
  { name: 'demo-clip.mp4', kind: 'file' as const, meta: '18.4 MiB · MP4 Video' },
  { name: 'backup.tar.zst', kind: 'file' as const, meta: '6.1 MiB · Archive' },
];

export function AppearanceLayoutsStudio({ theme }: { theme: ThemeTokens }) {
  const [settingsQuery, setSettingsQuery] = useState('');
  const [layoutId, setLayoutId] = useState<LayoutId>('classic');
  const [autoCollapseSingleTab, setAutoCollapseSingleTab] = useState(true);
  const [showBreadcrumbs, setShowBreadcrumbs] = useState(true);
  const [clickMode, setClickMode] = useState<'double' | 'single'>('single');
  const [hoverMode, setHoverMode] = useState<HoverMode>('single_click_only');
  const [hoverDelayMs, setHoverDelayMs] = useState(180);

  const [topbarElements, setTopbarElements] = useState<Record<TopbarKey, boolean>>({
    nav_buttons: true,
    location_bar: true,
    view_switcher: true,
    hidden_toggle: true,
    zoxide: true,
    search: true,
    convert: true,
    batch: true,
    hotkeys: true,
    inspector: true,
    settings: true,
  });

  // Live workspace simulation state
  const [tabs, setTabs] = useState<Array<{ id: number; title: string; path: string }>>([
    { id: 1, title: 'Home', path: '/home/nook' },
    { id: 2, title: 'Downloads', path: '/home/nook/Downloads' },
  ]);
  const [activeTabId, setActiveTabId] = useState(1);
  const [windowClosed, setWindowClosed] = useState(false);
  const [tabStripHovered, setTabStripHovered] = useState(false);
  const [zenTopHovered, setZenTopHovered] = useState(false);
  const [selectedNames, setSelectedNames] = useState<string[]>(['nookfm-notes.md']);
  const [lastOpened, setLastOpened] = useState<string | null>(null);
  const hoverTimerRef = useRef<number | null>(null);
  const nextTabIdRef = useRef(3);

  const activeLayout = useMemo(
    () => LAYOUT_OPTIONS.find((l) => l.id === layoutId) ?? LAYOUT_OPTIONS[0],
    [layoutId],
  );

  const hoverSelectActive =
    hoverMode === 'always' || (hoverMode === 'single_click_only' && clickMode === 'single');

  const isSingleTabCollapsed = autoCollapseSingleTab && tabs.length <= 1 && !tabStripHovered;

  useEffect(() => {
    return () => {
      if (hoverTimerRef.current !== null) window.clearTimeout(hoverTimerRef.current);
    };
  }, []);

  const normalizedQuery = settingsQuery.trim().toLowerCase();
  const matchesSetting = (keywords: string) =>
    !normalizedQuery || keywords.toLowerCase().includes(normalizedQuery);

  const toggleTopbarElement = (key: TopbarKey) => {
    setTopbarElements((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const applyTopbarPreset = (minimal: boolean) => {
    setTopbarElements({
      nav_buttons: true,
      location_bar: true,
      view_switcher: !minimal,
      hidden_toggle: !minimal,
      zoxide: !minimal,
      search: !minimal,
      convert: !minimal,
      batch: !minimal,
      hotkeys: !minimal,
      inspector: !minimal,
      settings: true,
    });
  };

  const handleAddTab = () => {
    const id = nextTabIdRef.current++;
    const folder = id % 2 === 0 ? 'Projects' : 'Pictures';
    setTabs((prev) => [...prev, { id, title: folder, path: `/home/nook/${folder}` }]);
    setActiveTabId(id);
  };

  const handleCloseTab = (id: number) => {
    if (tabs.length <= 1) {
      setWindowClosed(true);
      setTabStripHovered(false);
      return;
    }
    setTabs((prev) => {
      const remaining = prev.filter((t) => t.id !== id);
      if (activeTabId === id && remaining.length > 0) {
        setActiveTabId(remaining[0].id);
      }
      return remaining;
    });
  };

  const handleReopenWindow = () => {
    setTabs([{ id: nextTabIdRef.current++, title: 'Home', path: '/home/nook' }]);
    setWindowClosed(false);
    setTabStripHovered(false);
  };

  const handleItemHover = (name: string) => {
    if (!hoverSelectActive) return;
    if (hoverTimerRef.current !== null) window.clearTimeout(hoverTimerRef.current);
    if (hoverDelayMs <= 0) {
      setSelectedNames([name]);
      return;
    }
    hoverTimerRef.current = window.setTimeout(() => {
      setSelectedNames([name]);
    }, hoverDelayMs);
  };

  const handleItemLeave = () => {
    if (hoverTimerRef.current !== null) {
      window.clearTimeout(hoverTimerRef.current);
      hoverTimerRef.current = null;
    }
  };

  const handleItemClick = (name: string, ctrlOrShift: boolean) => {
    if (clickMode === 'single') {
      if (ctrlOrShift) {
        setSelectedNames((prev) =>
          prev.includes(name) ? prev.filter((n) => n !== name) : [...prev, name],
        );
      } else {
        setSelectedNames([name]);
        setLastOpened(`Opened "${name}" via single-click`);
      }
    } else {
      setSelectedNames([name]);
    }
  };

  const handleItemDoubleClick = (name: string) => {
    if (clickMode === 'double') {
      setLastOpened(`Opened "${name}" via double-click`);
    }
  };

  const activeTab = tabs.find((t) => t.id === activeTabId) ?? tabs[0];
  const showTopChrome = !activeLayout.autoHideTop || zenTopHovered;

  return (
    <section
      className="mb-8 rounded-xl border p-6"
      style={{ backgroundColor: theme.bgSurface, borderColor: theme.border }}
    >
      <div className="mb-5 flex flex-col justify-between gap-3 border-b pb-4 md:flex-row md:items-center" style={{ borderColor: theme.border }}>
        <div>
          <div className="flex items-center gap-2 text-base font-semibold">
            <LayoutTemplate className="h-4 w-4" style={{ color: theme.accent }} />
            <span>Appearance Layouts, Searchable Settings &amp; Single-Tab Behavior</span>
          </div>
          <p className="mt-1 text-xs" style={{ color: theme.textMuted }}>
            Search across Appearance &amp; Click settings, switch between Classic and Zen-inspired layouts, toggle top bar elements, test single-tab collapse &amp; close-to-exit, and hover-select items in single-click mode.
          </p>
        </div>

        <div className="relative w-full md:w-80">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5" style={{ color: theme.textMuted }} />
          <input
            type="text"
            value={settingsQuery}
            onChange={(e) => setSettingsQuery(e.target.value)}
            placeholder="Search settings (layout, zen, top bar, hover)..."
            className="w-full rounded-lg border py-1.5 pl-8 pr-8 text-xs focus:outline-none"
            style={{
              backgroundColor: theme.bgWindow,
              borderColor: normalizedQuery ? theme.accent : theme.border,
              color: theme.textPrimary,
            }}
          />
          {settingsQuery && (
            <button
              type="button"
              onClick={() => setSettingsQuery('')}
              className="absolute right-2.5 top-2 rounded p-0.5"
              style={{ color: theme.textMuted }}
              aria-label="Clear settings search"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Searchable Settings Controls */}
        <div className="space-y-4 lg:col-span-5">
          {matchesSetting('layout classic zen vertical single compact floating workspace') && (
            <div className="rounded-lg border p-3.5" style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }}>
              <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold">
                <Sliders className="h-3.5 w-3.5" style={{ color: theme.accent }} />
                <span>Appearance · Workspace Layout</span>
              </div>
              <div className="space-y-1.5">
                {LAYOUT_OPTIONS.map((opt) => {
                  const selected = opt.id === layoutId;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setLayoutId(opt.id)}
                      className="flex w-full items-center justify-between rounded-md border px-2.5 py-2 text-left text-xs transition"
                      style={{
                        backgroundColor: selected ? theme.bgSurface : 'transparent',
                        borderColor: selected ? theme.accent : theme.border,
                      }}
                    >
                      <span className="font-medium">{opt.name}</span>
                      <span style={{ color: theme.textMuted }}>{opt.tagline}</span>
                    </button>
                  );
                })}
              </div>
              <p className="mt-2 text-xs leading-relaxed" style={{ color: theme.textMuted }}>
                {activeLayout.description}
              </p>
            </div>
          )}

          {matchesSetting('top bar toolbar elements breadcrumbs navigation zoxide search ffc batch hotkeys inspector settings') && (
            <div className="rounded-lg border p-3.5" style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }}>
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="text-xs font-semibold">Appearance · Top Bar Elements</span>
                <div className="flex items-center gap-1.5 text-xs">
                  <button
                    type="button"
                    onClick={() => applyTopbarPreset(false)}
                    className="rounded border px-2 py-0.5"
                    style={{ borderColor: theme.border, color: theme.textPrimary }}
                  >
                    All
                  </button>
                  <button
                    type="button"
                    onClick={() => applyTopbarPreset(true)}
                    className="rounded border px-2 py-0.5"
                    style={{ borderColor: theme.border, color: theme.textPrimary }}
                  >
                    Minimal
                  </button>
                </div>
              </div>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {TOPBAR_LABELS.map((item) => (
                  <label key={item.key} className="flex cursor-pointer items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={topbarElements[item.key]}
                      onChange={() => toggleTopbarElement(item.key)}
                    />
                    <span className="truncate">{item.label}</span>
                  </label>
                ))}
              </div>
              <label className="mt-2.5 flex cursor-pointer items-center gap-2 border-t pt-2 text-xs" style={{ borderColor: theme.border }}>
                <input
                  type="checkbox"
                  checked={showBreadcrumbs}
                  onChange={(e) => setShowBreadcrumbs(e.target.checked)}
                />
                <span>Clickable breadcrumb pills (uncheck for sleek path bar)</span>
              </label>
            </div>
          )}

          {matchesSetting('single tab collapse hover close app click mode select delay') && (
            <div className="rounded-lg border p-3.5 space-y-2.5" style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }}>
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                <MousePointerClick className="h-3.5 w-3.5" style={{ color: theme.accent }} />
                <span>Tabs &amp; Single-Click Hover Selection</span>
              </div>

              <label className="flex cursor-pointer items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={autoCollapseSingleTab}
                  onChange={(e) => setAutoCollapseSingleTab(e.target.checked)}
                />
                <span>Auto-collapse when 1 tab remains (hover to reveal, close exits)</span>
              </label>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
                <span style={{ color: theme.textMuted }}>Open Items On:</span>
                <div className="flex items-center gap-1 rounded-md border p-0.5" style={{ borderColor: theme.border }}>
                  {(['double', 'single'] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setClickMode(m)}
                      className="rounded px-2.5 py-1 text-xs font-medium capitalize"
                      style={{
                        backgroundColor: clickMode === m ? theme.accent : 'transparent',
                        color: clickMode === m ? theme.textOnAccent : theme.textMuted,
                      }}
                    >
                      {m} click
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span style={{ color: theme.textMuted }}>Hover Select:</span>
                <select
                  value={hoverMode}
                  onChange={(e) => setHoverMode(e.target.value as HoverMode)}
                  className="rounded border px-2 py-1 text-xs"
                  style={{ backgroundColor: theme.bgSurface, borderColor: theme.border, color: theme.textPrimary }}
                >
                  <option value="single_click_only">Single-Click Mode Only</option>
                  <option value="always">Always Select on Hover</option>
                  <option value="off">Off (Click Only)</option>
                </select>
              </div>

              <div className="text-xs">
                <div className="mb-1 flex items-center justify-between">
                  <span style={{ color: theme.textMuted }}>Hover Delay</span>
                  <span className="font-mono tabular-nums">{hoverDelayMs} ms</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={600}
                  step={30}
                  value={hoverDelayMs}
                  onChange={(e) => setHoverDelayMs(Number(e.target.value))}
                  className="w-full"
                />
              </div>
            </div>
          )}

          {normalizedQuery &&
            !matchesSetting('layout classic zen vertical single compact floating workspace') &&
            !matchesSetting('top bar toolbar elements breadcrumbs navigation zoxide search ffc batch hotkeys inspector settings') &&
            !matchesSetting('single tab collapse hover close app click mode select delay') && (
              <div className="rounded-lg border p-4 text-xs" style={{ borderColor: theme.border, color: theme.textMuted }}>
                No matching settings for &ldquo;{settingsQuery}&rdquo;. Try &ldquo;zen&rdquo;, &ldquo;top bar&rdquo;, &ldquo;hover&rdquo;, or &ldquo;tab&rdquo;.
              </div>
            )}
        </div>

        {/* Right: Live Interactive NookFM Workspace Mockup */}
        <div className="lg:col-span-7">
          <div
            className="flex h-full min-h-[380px] flex-col overflow-hidden rounded-xl border"
            style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }}
          >
            {windowClosed ? (
              <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
                <p className="text-sm font-semibold">NookFM Closed (Last Tab Closed)</p>
                <p className="max-w-sm text-xs" style={{ color: theme.textMuted }}>
                  Closing the sole remaining unpinned tab exits the window gracefully while saving your session location.
                </p>
                <button
                  type="button"
                  onClick={handleReopenWindow}
                  className="rounded-md px-4 py-2 text-xs font-semibold"
                  style={{ backgroundColor: theme.accent, color: theme.textOnAccent }}
                >
                  Reopen NookFM Window
                </button>
              </div>
            ) : (
              <>
                {/* Auto-hiding hover sensor strip in Zen Compact mode */}
                {activeLayout.autoHideTop && !showTopChrome && (
                  <div
                    onMouseEnter={() => setZenTopHovered(true)}
                    className="flex h-2.5 w-full cursor-pointer items-center justify-center border-b transition-colors"
                    style={{ backgroundColor: theme.bgSidebar, borderColor: theme.accent }}
                    title="Hover top edge to reveal Zen Compact toolbar"
                  >
                    <span className="h-0.5 w-14 rounded" style={{ backgroundColor: theme.accent }} />
                  </div>
                )}

                {/* Controlled Top Toolbar */}
                {showTopChrome && (
                  <div
                    onMouseLeave={() => activeLayout.autoHideTop && setZenTopHovered(false)}
                    className="flex flex-wrap items-center gap-1.5 border-b px-2.5"
                    style={{
                      backgroundColor: theme.bgSidebar,
                      borderColor: theme.border,
                      paddingTop: activeLayout.id === 'zen_single' || activeLayout.id === 'zen_compact' ? '4px' : '7px',
                      paddingBottom: activeLayout.id === 'zen_single' || activeLayout.id === 'zen_compact' ? '4px' : '7px',
                    }}
                  >
                    {topbarElements.nav_buttons && (
                      <div className="flex items-center gap-1" style={{ color: theme.textMuted }}>
                        <ArrowLeft className="h-3.5 w-3.5" />
                        <ArrowRight className="h-3.5 w-3.5" />
                        <ArrowUp className="h-3.5 w-3.5" />
                        <Home className="h-3.5 w-3.5" />
                        <RefreshCw className="h-3.5 w-3.5" />
                      </div>
                    )}

                    {topbarElements.location_bar && (
                      <div
                        className="flex min-w-[140px] flex-1 items-center gap-1 rounded border px-2 py-1 text-xs"
                        style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }}
                      >
                        {showBreadcrumbs ? (
                          <div className="flex items-center gap-0.5 truncate">
                            <span>/</span>
                            <ChevronRight className="h-3 w-3 opacity-60" />
                            <span>home</span>
                            <ChevronRight className="h-3 w-3 opacity-60" />
                            <span className="font-medium">{activeTab?.title ?? 'Home'}</span>
                          </div>
                        ) : (
                          <span className="font-mono text-[11px]">{activeTab?.path ?? '/home/nook'}</span>
                        )}
                      </div>
                    )}

                    {topbarElements.view_switcher && (
                      <span className="rounded border px-1.5 py-0.5 text-[11px]" style={{ borderColor: theme.border, color: theme.textMuted }}>
                        Grid · List
                      </span>
                    )}
                    {topbarElements.hidden_toggle && <EyeOff className="h-3.5 w-3.5" style={{ color: theme.textMuted }} />}
                    {topbarElements.zoxide && <Compass className="h-3.5 w-3.5" style={{ color: theme.textMuted }} />}
                    {topbarElements.search && <Search className="h-3.5 w-3.5" style={{ color: theme.textMuted }} />}
                    {topbarElements.convert && (
                      <span className="text-[11px] font-medium" style={{ color: theme.textMuted }}>
                        ffc
                      </span>
                    )}
                    {topbarElements.batch && (
                      <span className="text-[11px] font-medium" style={{ color: theme.textMuted }}>
                        Batch
                      </span>
                    )}
                    {topbarElements.hotkeys && <Keyboard className="h-3.5 w-3.5" style={{ color: theme.textMuted }} />}
                    {topbarElements.inspector && <PanelRight className="h-3.5 w-3.5" style={{ color: theme.textMuted }} />}
                    {topbarElements.settings && <Settings className="h-3.5 w-3.5" style={{ color: theme.accent }} />}
                  </div>
                )}

                {/* Horizontal Tab Strip (for non-vertical layouts) */}
                {!activeLayout.verticalTabs && showTopChrome && (
                  <div
                    onMouseEnter={() => setTabStripHovered(true)}
                    onMouseLeave={() => setTabStripHovered(false)}
                    className="border-b transition-all"
                    style={{ backgroundColor: theme.bgSidebar, borderColor: theme.border }}
                  >
                    {isSingleTabCollapsed ? (
                      <div
                        className="flex h-2.5 w-full cursor-pointer items-center justify-center"
                        title="1 tab collapsed — hover to reveal tab bar"
                      >
                        <span className="h-0.5 w-14 rounded" style={{ backgroundColor: theme.textMuted }} />
                      </div>
                    ) : (
                      <div className="flex items-center gap-1 px-2 py-1">
                        {tabs.map((tab) => {
                          const active = tab.id === activeTabId;
                          return (
                            <div
                              key={tab.id}
                              onClick={() => setActiveTabId(tab.id)}
                              className="flex cursor-pointer items-center gap-2 rounded-t border-b-2 px-2.5 py-1 text-xs"
                              style={{
                                backgroundColor: active ? theme.bgSurface : 'transparent',
                                borderBottomColor: active ? theme.accent : 'transparent',
                                color: active ? theme.textPrimary : theme.textMuted,
                              }}
                            >
                              <span>{tab.title}</span>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleCloseTab(tab.id);
                                }}
                                aria-label={`Close ${tab.title}`}
                                className="rounded p-0.5 hover:opacity-80"
                              >
                                <X className="h-3 w-3" />
                              </button>
                            </div>
                          );
                        })}
                        <button
                          type="button"
                          onClick={handleAddTab}
                          className="ml-1 rounded p-1"
                          style={{ color: theme.textMuted }}
                          title="New Tab"
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {/* Main 3-Pane Explorer Stage */}
                <div
                  className={`flex flex-1 gap-0 ${activeLayout.framed ? 'p-2.5 gap-2' : ''}`}
                  style={{ backgroundColor: theme.bgWindow }}
                >
                  {/* Left Sidebar (+ Vertical Tabs Rail in Zen modes) */}
                  <aside
                    className={`w-44 shrink-0 border-r p-2 text-xs ${activeLayout.framed ? 'rounded-lg border' : ''}`}
                    style={{ backgroundColor: theme.bgSidebar, borderColor: theme.border }}
                  >
                    {activeLayout.verticalTabs && (
                      <div
                        onMouseEnter={() => setTabStripHovered(true)}
                        onMouseLeave={() => setTabStripHovered(false)}
                        className="mb-2 border-b pb-2"
                        style={{ borderColor: theme.border }}
                      >
                        {isSingleTabCollapsed ? (
                          <div className="flex h-4 cursor-pointer items-center justify-between px-1 text-[11px]" style={{ color: theme.textMuted }}>
                            <span>tabs · hover</span>
                            <span>1</span>
                          </div>
                        ) : (
                          <>
                            <div className="mb-1 flex items-center justify-between px-1 text-[10px] font-semibold uppercase tracking-wider" style={{ color: theme.textMuted }}>
                              <span>Tabs</span>
                              <button type="button" onClick={handleAddTab} title="New Tab">
                                <Plus className="h-3 w-3" />
                              </button>
                            </div>
                            <div className="space-y-1">
                              {tabs.map((tab) => {
                                const active = tab.id === activeTabId;
                                return (
                                  <div
                                    key={tab.id}
                                    onClick={() => setActiveTabId(tab.id)}
                                    className="flex cursor-pointer items-center justify-between rounded border px-2 py-1"
                                    style={{
                                      backgroundColor: active ? theme.bgSurface : 'transparent',
                                      borderColor: active ? theme.accent : 'transparent',
                                    }}
                                  >
                                    <span className="truncate">{tab.title}</span>
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        handleCloseTab(tab.id);
                                      }}
                                    >
                                      <X className="h-3 w-3" />
                                    </button>
                                  </div>
                                );
                              })}
                            </div>
                          </>
                        )}
                      </div>
                    )}

                    <div className="space-y-1">
                      <div className="px-1 text-[10px] font-semibold uppercase tracking-wider" style={{ color: theme.textMuted }}>
                        Places
                      </div>
                      {['Home', 'Documents', 'Downloads', 'Pictures'].map((place) => (
                        <div key={place} className="flex items-center gap-1.5 rounded px-1.5 py-1" style={{ color: theme.textPrimary }}>
                          <Folder className="h-3.5 w-3.5" style={{ color: theme.accent }} />
                          <span>{place}</span>
                        </div>
                      ))}
                    </div>
                  </aside>

                  {/* Center File Grid supporting Hover-Select in Single-Click mode */}
                  <div
                    className={`flex flex-1 flex-col justify-between p-3 ${activeLayout.framed ? 'rounded-lg border' : ''}`}
                    style={{ backgroundColor: theme.bgSurface, borderColor: theme.border }}
                  >
                    <div>
                      <div className="mb-2 flex items-center justify-between text-[11px]" style={{ color: theme.textMuted }}>
                        <span>
                          {hoverSelectActive
                            ? `Hover an item (${hoverDelayMs} ms) to select · Click to open · Ctrl+Click multi-select`
                            : 'Click to select · Double-click to open'}
                        </span>
                        <span className="font-mono tabular-nums">{selectedNames.length} selected</span>
                      </div>

                      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                        {SAMPLE_ENTRIES.map((item) => {
                          const isSelected = selectedNames.includes(item.name);
                          return (
                            <div
                              key={item.name}
                              onMouseEnter={() => handleItemHover(item.name)}
                              onMouseLeave={handleItemLeave}
                              onClick={(e) => handleItemClick(item.name, e.ctrlKey || e.shiftKey)}
                              onDoubleClick={() => handleItemDoubleClick(item.name)}
                              className={`rounded-lg border p-2.5 transition ${clickMode === 'single' ? 'cursor-pointer' : 'cursor-default'}`}
                              style={{
                                backgroundColor: isSelected ? theme.bgWindow : 'transparent',
                                borderColor: isSelected ? theme.accent : theme.border,
                              }}
                            >
                              <div className="mb-1 flex items-center gap-1.5 text-xs font-medium">
                                {item.kind === 'folder' ? (
                                  <FolderOpen className="h-4 w-4 shrink-0" style={{ color: theme.accent }} />
                                ) : (
                                  <FileText className="h-4 w-4 shrink-0" style={{ color: theme.textMuted }} />
                                )}
                                <span className="truncate">{item.name}</span>
                              </div>
                              <div className="text-[11px]" style={{ color: theme.textMuted }}>
                                {item.meta}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    <div className="mt-3 flex items-center justify-between border-t pt-2 text-[11px]" style={{ borderColor: theme.border, color: theme.textMuted }}>
                      <span>
                        {lastOpened ?? `Selected: ${selectedNames.join(', ') || 'None'}`}
                      </span>
                      <span className="font-mono">
                        {activeLayout.name} · {tabs.length} tab{tabs.length === 1 ? '' : 's'}
                      </span>
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
