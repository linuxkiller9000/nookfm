import { useEffect, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import { Activity, Cpu, HardDrive, MemoryStick, Pause, Play } from 'lucide-react';

export interface MonitorTheme {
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

interface TelemetryPoint {
  timestamp: number;
  cpu: number;      // 0..100 %
  ram: number;      // 0..100 % (of 6.0 GiB)
  diskIo: number;   // 0..100 % (normalized to 120 MB/s SATA II peak)
  diskMbps: number; // actual MB/s
  ramGb: number;    // actual GiB used
}

type WorkloadProfile = 'idle' | 'copy' | 'search' | 'convert';
type SeriesKey = 'cpu' | 'ram' | 'diskIo';

const WORKLOAD_PROFILES: Record<
  WorkloadProfile,
  { label: string; cpuBase: number; ramBase: number; diskBase: number; jitter: number; note: string }
> = {
  idle: {
    label: 'Idle Browse',
    cpuBase: 8,
    ramBase: 26,
    diskBase: 4,
    jitter: 4,
    note: 'os.scandir + signal-driven UI (zero polling timers, ~1.56 GiB / 6.0 GiB)',
  },
  copy: {
    label: 'Batch Copy (2 workers)',
    cpuBase: 24,
    ramBase: 31,
    diskBase: 68,
    jitter: 10,
    note: '256 KiB chunked I/O across 2 bounded view-process workers',
  },
  search: {
    label: 's-search (fd + rg)',
    cpuBase: 46,
    ramBase: 34,
    diskBase: 42,
    jitter: 12,
    note: 'Async fd + ripgrep streaming with debounced cancellation',
  },
  convert: {
    label: 'ffc Encode (1 worker)',
    cpuBase: 74,
    ramBase: 41,
    diskBase: 28,
    jitter: 9,
    note: 'Single-job FFmpeg concurrency limit preserves UI responsiveness',
  },
};

const MAX_POINTS = 60;
const TOTAL_RAM_GB = 6.0;
const MAX_DISK_MBPS = 120.0;
const CHART_HEIGHT = 240;
const MARGIN = { top: 14, right: 16, bottom: 26, left: 42 };

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function nextSample(prev: TelemetryPoint | undefined, profile: WorkloadProfile, now: number): TelemetryPoint {
  const cfg = WORKLOAD_PROFILES[profile];
  const smooth = (prior: number, target: number, spread: number) => {
    const wave = (Math.random() - 0.48) * spread;
    return clamp(prior * 0.55 + (target + wave) * 0.45, 1, 99);
  };

  const cpu = smooth(prev?.cpu ?? cfg.cpuBase, cfg.cpuBase, cfg.jitter * 1.4);
  const ram = smooth(prev?.ram ?? cfg.ramBase, cfg.ramBase, cfg.jitter * 0.35);
  const diskIo = smooth(prev?.diskIo ?? cfg.diskBase, cfg.diskBase, cfg.jitter * 1.6);

  return {
    timestamp: now,
    cpu: Number(cpu.toFixed(1)),
    ram: Number(ram.toFixed(1)),
    diskIo: Number(diskIo.toFixed(1)),
    diskMbps: Number(((diskIo / 100) * MAX_DISK_MBPS).toFixed(1)),
    ramGb: Number(((ram / 100) * TOTAL_RAM_GB).toFixed(2)),
  };
}

function buildInitialSeries(profile: WorkloadProfile): TelemetryPoint[] {
  const now = Date.now();
  const points: TelemetryPoint[] = [];
  for (let i = MAX_POINTS - 1; i >= 0; i--) {
    const ts = now - i * 1000;
    points.push(nextSample(points[points.length - 1], profile, ts));
  }
  return points;
}

interface ChartRefs {
  innerW: number;
  innerH: number;
  x: d3.ScaleTime<number, number>;
  y: d3.ScaleLinear<number, number>;
  xAxisG: d3.Selection<SVGGElement, unknown, null, undefined>;
  seriesNodes: Record<
    SeriesKey,
    {
      area: d3.Selection<SVGPathElement, unknown, null, undefined>;
      line: d3.Selection<SVGPathElement, unknown, null, undefined>;
      dot: d3.Selection<SVGCircleElement, unknown, null, undefined>;
      areaGen: d3.Area<TelemetryPoint>;
      lineGen: d3.Line<TelemetryPoint>;
    }
  >;
}

export function ViewProcessMonitor({ theme }: { theme: MonitorTheme }) {
  const [profile, setProfile] = useState<WorkloadProfile>('idle');
  const [running, setRunning] = useState(true);
  const [tabVisible, setTabVisible] = useState(() => (typeof document === 'undefined' ? true : !document.hidden));
  const [visible, setVisible] = useState({ cpu: true, ram: true, diskIo: true });
  const [data, setData] = useState<TelemetryPoint[]>(() => buildInitialSeries('idle'));
  const [hoverPoint, setHoverPoint] = useState<TelemetryPoint | null>(null);
  const [chartWidth, setChartWidth] = useState(760);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dataRef = useRef<TelemetryPoint[]>(data);
  const chartRefs = useRef<ChartRefs | null>(null);

  dataRef.current = data;

  const seriesColors = useMemo(
    () => ({
      cpu: theme.accent,
      ram: theme.isDark ? '#34d399' : '#059669',
      diskIo: theme.isDark ? '#f59e0b' : '#d97706',
    }),
    [theme.accent, theme.isDark]
  );

  // Pause background sampling automatically when tab is hidden
  useEffect(() => {
    const onVisibility = () => setTabVisible(!document.hidden);
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, []);

  // Responsive SVG width via ResizeObserver (thresholded to avoid subpixel layout churn)
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const updateWidth = () => {
      const w = Math.floor(el.clientWidth);
      if (w > 240) {
        setChartWidth((prev) => (Math.abs(prev - w) >= 4 ? w : prev));
      }
    };
    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Real-time 1 Hz simulated view-process telemetry stream (paused when hidden or user-paused)
  useEffect(() => {
    if (!running || !tabVisible) return;
    const id = window.setInterval(() => {
      setData((prev) => {
        const next = nextSample(prev[prev.length - 1], profile, Date.now());
        return [...prev.slice(-(MAX_POINTS - 1)), next];
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [running, tabVisible, profile]);

  // Build static SVG DOM structure only when dimensions, theme, or visible series change
  useEffect(() => {
    const svgEl = svgRef.current;
    if (!svgEl) return;

    const innerW = Math.max(120, chartWidth - MARGIN.left - MARGIN.right);
    const innerH = CHART_HEIGHT - MARGIN.top - MARGIN.bottom;

    const svg = d3.select(svgEl);
    svg.selectAll('*').remove();
    svg.attr('viewBox', `0 0 ${chartWidth} ${CHART_HEIGHT}`);

    const g = svg.append('g').attr('transform', `translate(${MARGIN.left},${MARGIN.top})`);

    const x = d3.scaleTime().range([0, innerW]);
    const y = d3.scaleLinear().domain([0, 100]).range([innerH, 0]);

    // Horizontal gridlines
    g.append('g')
      .selectAll('line')
      .data([0, 25, 50, 75, 100])
      .join('line')
      .attr('x1', 0)
      .attr('x2', innerW)
      .attr('y1', (d) => y(d))
      .attr('y2', (d) => y(d))
      .attr('stroke', theme.border)
      .attr('stroke-dasharray', '3,3')
      .attr('stroke-opacity', 0.8);

    const xAxisG = g.append('g').attr('transform', `translate(0,${innerH})`);
    const yAxisG = g.append('g').call(
      d3
        .axisLeft<number>(y)
        .tickValues([0, 25, 50, 75, 100])
        .tickFormat((d) => `${d}%`)
    );
    yAxisG.selectAll('path, line').attr('stroke', theme.border);
    yAxisG.selectAll('text').attr('fill', theme.textMuted).style('font-size', '10px');

    const seriesMeta: Array<{ key: SeriesKey; color: string; strokeWidth: number }> = [
      { key: 'cpu', color: seriesColors.cpu, strokeWidth: 2.2 },
      { key: 'ram', color: seriesColors.ram, strokeWidth: 2.0 },
      { key: 'diskIo', color: seriesColors.diskIo, strokeWidth: 2.0 },
    ];

    const seriesNodes = {} as ChartRefs['seriesNodes'];

    seriesMeta.forEach(({ key, color, strokeWidth }) => {
      const areaGen = d3
        .area<TelemetryPoint>()
        .x((d) => x(new Date(d.timestamp)))
        .y0(innerH)
        .y1((d) => y(d[key]))
        .curve(d3.curveMonotoneX);

      const lineGen = d3
        .line<TelemetryPoint>()
        .x((d) => x(new Date(d.timestamp)))
        .y((d) => y(d[key]))
        .curve(d3.curveMonotoneX);

      const area = g
        .append('path')
        .attr('fill', color)
        .attr('fill-opacity', 0.1)
        .style('display', visible[key] ? '' : 'none');

      const line = g
        .append('path')
        .attr('fill', 'none')
        .attr('stroke', color)
        .attr('stroke-width', strokeWidth)
        .style('display', visible[key] ? '' : 'none');

      const dot = g
        .append('circle')
        .attr('r', 3.5)
        .attr('fill', color)
        .style('display', visible[key] ? '' : 'none');

      seriesNodes[key] = { area, line, dot, areaGen, lineGen };
    });

    const focusLine = g
      .append('line')
      .attr('y1', 0)
      .attr('y2', innerH)
      .attr('stroke', theme.textMuted)
      .attr('stroke-dasharray', '2,2')
      .style('opacity', 0);

    const bisect = d3.bisector<TelemetryPoint, number>((d) => d.timestamp).left;

    g.append('rect')
      .attr('width', innerW)
      .attr('height', innerH)
      .attr('fill', 'transparent')
      .style('cursor', 'crosshair')
      .on('mousemove', (event: MouseEvent) => {
        const pts = dataRef.current;
        if (!pts.length) return;
        const [mx] = d3.pointer(event);
        const hoveredTs = x.invert(mx).getTime();
        const idx = bisect(pts, hoveredTs, 1);
        const d0 = pts[idx - 1];
        const d1 = pts[idx];
        const chosen = !d1 ? d0 : !d0 ? d1 : hoveredTs - d0.timestamp > d1.timestamp - hoveredTs ? d1 : d0;
        if (!chosen) return;
        focusLine
          .attr('x1', x(new Date(chosen.timestamp)))
          .attr('x2', x(new Date(chosen.timestamp)))
          .style('opacity', 0.75);
        setHoverPoint(chosen);
      })
      .on('mouseleave', () => {
        focusLine.style('opacity', 0);
        setHoverPoint(null);
      });

    chartRefs.current = { innerW, innerH, x, y, xAxisG, seriesNodes };
  }, [chartWidth, theme, seriesColors, visible]);

  // Incremental data update on 1 Hz ticks without destroying/rebuilding SVG nodes
  useEffect(() => {
    const refs = chartRefs.current;
    if (!refs || data.length < 2) return;

    const xExtent = d3.extent(data, (d) => new Date(d.timestamp)) as [Date, Date];
    refs.x.domain(xExtent);

    const xAxis = d3
      .axisBottom<Date>(refs.x)
      .ticks(6)
      .tickFormat(d3.timeFormat('%H:%M:%S'));

    refs.xAxisG.call(xAxis);
    refs.xAxisG.selectAll('path, line').attr('stroke', theme.border);
    refs.xAxisG.selectAll('text').attr('fill', theme.textMuted).style('font-size', '10px');

    const last = data[data.length - 1];
    (['cpu', 'ram', 'diskIo'] as SeriesKey[]).forEach((key) => {
      if (!visible[key]) return;
      const node = refs.seriesNodes[key];
      node.area.datum(data).attr('d', node.areaGen);
      node.line.datum(data).attr('d', node.lineGen);
      node.dot.attr('cx', refs.x(new Date(last.timestamp))).attr('cy', refs.y(last[key]));
    });
  }, [data, chartWidth, theme, visible]);

  const activePoint = hoverPoint ?? data[data.length - 1];

  return (
    <section
      className="mb-8 rounded-xl border p-5"
      style={{
        backgroundColor: theme.bgSurface,
        borderColor: theme.border,
      }}
    >
      <div className="mb-4 flex flex-col justify-between gap-3 md:flex-row md:items-center">
        <div>
          <div className="flex items-center gap-2 font-semibold">
            <Activity className="h-4 w-4" style={{ color: theme.accent }} />
            <span>view-process · Real-Time Resource Monitor (Simulated)</span>
          </div>
          <p className="mt-0.5 text-xs" style={{ color: theme.textMuted }}>
            {WORKLOAD_PROFILES[profile].note} · Hardware target: Intel i3-M 370 (2C/4T) · 6.0 GiB RAM
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(Object.keys(WORKLOAD_PROFILES) as WorkloadProfile[]).map((key) => {
            const active = profile === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setProfile(key)}
                className="rounded-md border px-2.5 py-1 text-xs font-medium transition"
                style={{
                  backgroundColor: active ? theme.accent : theme.bgSidebar,
                  color: active ? theme.textOnAccent : theme.textPrimary,
                  borderColor: active ? theme.accent : theme.border,
                }}
              >
                {WORKLOAD_PROFILES[key].label}
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => setRunning((r) => !r)}
            className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition"
            style={{
              backgroundColor: theme.bgWindow,
              color: theme.textPrimary,
              borderColor: theme.border,
            }}
          >
            {running ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            {running ? 'Pause' : 'Resume'}
          </button>
        </div>
      </div>

      {/* Live metric summary & series toggles */}
      <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <button
          type="button"
          onClick={() => setVisible((v) => ({ ...v, cpu: !v.cpu }))}
          className="flex items-center justify-between rounded-lg border px-3.5 py-2.5 text-left transition"
          style={{
            backgroundColor: theme.bgSidebar,
            borderColor: visible.cpu ? seriesColors.cpu : theme.border,
            opacity: visible.cpu ? 1 : 0.5,
          }}
        >
          <div className="flex items-center gap-2.5">
            <Cpu className="h-4 w-4" style={{ color: seriesColors.cpu }} />
            <div>
              <div className="text-xs" style={{ color: theme.textMuted }}>
                CPU Load (i3-M 370)
              </div>
              <div className="text-base font-bold tabular-nums">{activePoint.cpu.toFixed(1)}%</div>
            </div>
          </div>
          <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: seriesColors.cpu }} />
        </button>

        <button
          type="button"
          onClick={() => setVisible((v) => ({ ...v, ram: !v.ram }))}
          className="flex items-center justify-between rounded-lg border px-3.5 py-2.5 text-left transition"
          style={{
            backgroundColor: theme.bgSidebar,
            borderColor: visible.ram ? seriesColors.ram : theme.border,
            opacity: visible.ram ? 1 : 0.5,
          }}
        >
          <div className="flex items-center gap-2.5">
            <MemoryStick className="h-4 w-4" style={{ color: seriesColors.ram }} />
            <div>
              <div className="text-xs" style={{ color: theme.textMuted }}>
                RAM Footprint
              </div>
              <div className="text-base font-bold tabular-nums">
                {activePoint.ramGb.toFixed(2)} GiB{' '}
                <span className="text-xs font-normal" style={{ color: theme.textMuted }}>
                  ({activePoint.ram.toFixed(1)}%)
                </span>
              </div>
            </div>
          </div>
          <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: seriesColors.ram }} />
        </button>

        <button
          type="button"
          onClick={() => setVisible((v) => ({ ...v, diskIo: !v.diskIo }))}
          className="flex items-center justify-between rounded-lg border px-3.5 py-2.5 text-left transition"
          style={{
            backgroundColor: theme.bgSidebar,
            borderColor: visible.diskIo ? seriesColors.diskIo : theme.border,
            opacity: visible.diskIo ? 1 : 0.5,
          }}
        >
          <div className="flex items-center gap-2.5">
            <HardDrive className="h-4 w-4" style={{ color: seriesColors.diskIo }} />
            <div>
              <div className="text-xs" style={{ color: theme.textMuted }}>
                Disk I/O Throughput
              </div>
              <div className="text-base font-bold tabular-nums">
                {activePoint.diskMbps.toFixed(1)} MB/s{' '}
                <span className="text-xs font-normal" style={{ color: theme.textMuted }}>
                  ({activePoint.diskIo.toFixed(0)}%)
                </span>
              </div>
            </div>
          </div>
          <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: seriesColors.diskIo }} />
        </button>
      </div>

      {/* D3 Multi-Line Chart (incremental path updates, zero DOM tear-down on ticks) */}
      <div
        ref={containerRef}
        className="w-full overflow-hidden rounded-lg border p-2"
        style={{ backgroundColor: theme.bgWindow, borderColor: theme.border }}
      >
        <svg ref={svgRef} className="block h-[240px] w-full select-none" />
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs" style={{ color: theme.textMuted }}>
        <span>
          {hoverPoint
            ? `Inspecting sample @ ${new Date(hoverPoint.timestamp).toLocaleTimeString()}`
            : `Rolling 60s window · ${running && tabVisible ? 'Live 1 Hz stream (incremental SVG)' : 'Stream paused'}`}
        </span>
        <span>Click metric cards above to toggle individual D3 series</span>
      </div>
    </section>
  );
}
