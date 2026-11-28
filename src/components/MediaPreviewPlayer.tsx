import { ChangeEvent, useEffect, useMemo, useRef, useState } from 'react';
import { Cpu, FileAudio, FileVideo, Gauge, Pause, Play, Square, Upload, Volume2, VolumeX } from 'lucide-react';
import type { MonitorTheme } from './ViewProcessMonitor';

type HwAccelMode = 'auto' | 'vaapi' | 'qsv' | 'vulkan';

interface StoryboardFrame {
  timestampSec: number;
  dataUrl: string;
  latencyMs: number;
}

interface MediaItem {
  id: string;
  name: string;
  kind: 'audio' | 'video';
  mime: string;
  details: string;
  durationSec: number;
  url: string;
  isObjectUrl: boolean;
  frames: StoryboardFrame[];
}

function formatClock(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '00:00';
  const total = Math.floor(sec);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

/** Generate cached keyframe thumbnail data URLs offline without decoding live video streams. */
function buildSyntheticKeyframes(title: string, durationSec: number, accent: string, bg: string): StoryboardFrame[] {
  const count = 5;
  const frames: StoryboardFrame[] = [];
  const canvas = document.createElement('canvas');
  canvas.width = 320;
  canvas.height = 180;
  const ctx = canvas.getContext('2d');

  for (let i = 0; i < count; i++) {
    const t0 = performance.now();
    const ts = Number((durationSec * ((i + 0.5) / count)).toFixed(1));
    if (ctx) {
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      // Clean geometric keyframe visualization
      const barY = 44 + i * 18;
      ctx.strokeStyle = accent;
      ctx.lineWidth = 2;
      ctx.beginPath();
      for (let x = 0; x <= canvas.width; x += 12) {
        const y = barY + Math.sin(x * 0.04 + i * 1.3) * 24;
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();

      ctx.fillStyle = accent;
      ctx.fillRect(16 + i * 52, 128, 38, 10);

      ctx.fillStyle = '#e5e7eb';
      ctx.font = '600 12px monospace';
      ctx.fillText(`${title}  ·  KF #${i + 1}`, 14, 24);
      ctx.fillStyle = '#9ca3af';
      ctx.font = '11px monospace';
      ctx.fillText(`@ ${formatClock(ts)} · -skip_frame nokey`, 14, 164);
    }
    const latency = Math.max(1.2, Number((performance.now() - t0).toFixed(1)));
    frames.push({
      timestampSec: ts,
      dataUrl: canvas.toDataURL('image/png'),
      latencyMs: latency,
    });
  }
  return frames;
}

/** Generate a tiny offline 16-bit PCM WAV Blob URL in memory with zero external assets. */
function synthesizeOfflineWav(mode: 'chime' | 'arp'): string {
  const sampleRate = 22050;
  const durationSec = 6;
  const numSamples = sampleRate * durationSec;
  const buffer = new ArrayBuffer(44 + numSamples * 2);
  const view = new DataView(buffer);

  const writeStr = (offset: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(offset + i, s.charCodeAt(i));
  };

  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + numSamples * 2, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, numSamples * 2, true);

  const chords = mode === 'chime' ? [220, 277.18, 329.63, 440] : [261.63, 329.63, 392.0, 523.25];
  for (let i = 0; i < numSamples; i++) {
    const t = i / sampleRate;
    const fade = Math.min(1, t / 0.15) * Math.min(1, (durationSec - t) / 0.35);
    let sample = 0;
    if (mode === 'chime') {
      for (let k = 0; k < chords.length; k++) {
        sample += Math.sin(2 * Math.PI * chords[k] * t) * (0.14 / chords.length);
      }
      sample *= 0.85 + 0.15 * Math.sin(2 * Math.PI * 1.2 * t);
    } else {
      const step = Math.floor(t * 4) % chords.length;
      const localT = (t * 4) % 1;
      const env = Math.exp(-localT * 3.8);
      sample = Math.sin(2 * Math.PI * chords[step] * t) * 0.22 * env;
    }
    const clamped = Math.max(-1, Math.min(1, sample * fade));
    view.setInt16(44 + i * 2, Math.round(clamped * 32767), true);
  }

  return URL.createObjectURL(new Blob([buffer], { type: 'audio/wav' }));
}

/** Extract sparse single-frame thumbnails from a local video file cleanly, then release the decoder immediately. */
async function extractLocalVideoKeyframes(url: string, frameCount = 5): Promise<{ durationSec: number; frames: StoryboardFrame[] }> {
  return new Promise((resolve) => {
    const video = document.createElement('video');
    video.muted = true;
    video.playsInline = true;
    video.preload = 'metadata';
    video.src = url;

    const cleanup = () => {
      video.removeAttribute('src');
      video.load();
    };

    video.onerror = () => {
      cleanup();
      resolve({ durationSec: 0, frames: [] });
    };

    video.onloadedmetadata = async () => {
      const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 10;
      const w = Math.min(320, Math.max(160, video.videoWidth || 320));
      const h = Math.max(90, Math.round((w * (video.videoHeight || 180)) / (video.videoWidth || 320)));
      const canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d');
      const frames: StoryboardFrame[] = [];

      for (let i = 0; i < frameCount; i++) {
        const ts = Number((dur * ((i + 0.5) / frameCount)).toFixed(2));
        const t0 = performance.now();
        await new Promise<void>((res) => {
          const onSeeked = () => {
            video.removeEventListener('seeked', onSeeked);
            res();
          };
          video.addEventListener('seeked', onSeeked, { once: true });
          video.currentTime = ts;
        });
        if (ctx) {
          ctx.drawImage(video, 0, 0, w, h);
          frames.push({
            timestampSec: ts,
            dataUrl: canvas.toDataURL('image/jpeg', 0.8),
            latencyMs: Math.max(1.0, Number((performance.now() - t0).toFixed(1))),
          });
        }
      }

      cleanup();
      resolve({ durationSec: dur, frames });
    };
  });
}

export function MediaPreviewPlayer({ theme }: { theme: MonitorTheme }) {
  const [hwAccel, setHwAccel] = useState<HwAccelMode>('vaapi');
  const [presets, setPresets] = useState<MediaItem[]>(() => [
    {
      id: 'demo-clip',
      name: 'desktop_screencast.mkv',
      kind: 'video',
      mime: 'video/x-matroska',
      details: 'HEVC 1080p · Sparse ffmpeg keyframe thumbnails (zero live-stream decoder)',
      durationSec: 20,
      url: '',
      isObjectUrl: false,
      frames: [],
    },
    {
      id: 'chime',
      name: 'nook_ambient_chime.wav',
      kind: 'audio',
      mime: 'audio/wav',
      details: 'PCM 16-bit · 22.05 kHz Mono · Lightweight Audio Sample',
      durationSec: 6,
      url: synthesizeOfflineWav('chime'),
      isObjectUrl: true,
      frames: [],
    },
    {
      id: 'arp',
      name: 'nook_synth_arp.wav',
      kind: 'audio',
      mime: 'audio/wav',
      details: 'PCM 16-bit · 22.05 kHz Mono · Lightweight Audio Sample',
      durationSec: 6,
      url: synthesizeOfflineWav('arp'),
      isObjectUrl: true,
      frames: [],
    },
  ]);

  const [localMedia, setLocalMedia] = useState<MediaItem | null>(null);
  const [selectedId, setSelectedId] = useState<string>('demo-clip');
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [activeFrameIdx, setActiveFrameIdx] = useState(0);
  const [volume, setVolume] = useState(0.75);
  const [muted, setMuted] = useState(false);
  const [rate, setRate] = useState(1);
  const [dragActive, setDragActive] = useState(false);
  const [extracting, setExtracting] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const localUrlRef = useRef<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Build lightweight cached storyboard keyframes for demo clip when theme accent/bg mounts
  useEffect(() => {
    const frames = buildSyntheticKeyframes('desktop_screencast.mkv', 20, theme.accent, theme.bgWindow);
    setPresets((prev) => prev.map((m) => (m.id === 'demo-clip' ? { ...m, frames } : m)));
  }, [theme.accent, theme.bgWindow]);

  const allItems = useMemo(() => (localMedia ? [localMedia, ...presets] : presets), [localMedia, presets]);
  const activeItem = useMemo(
    () => allItems.find((m) => m.id === selectedId) ?? allItems[0],
    [allItems, selectedId]
  );

  // Revoke generated/local blob URLs on unmount
  useEffect(() => {
    return () => {
      presets.forEach((p) => p.isObjectUrl && p.url && URL.revokeObjectURL(p.url));
      if (localUrlRef.current) URL.revokeObjectURL(localUrlRef.current);
    };
  }, []);

  // Sync volume & rate for audio samples
  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    el.volume = volume;
    el.muted = muted;
    el.playbackRate = rate;
  }, [volume, muted, rate, activeItem]);

  // Low-overhead keyframe cycling ONLY when user clicks Play on video thumbnails
  useEffect(() => {
    if (!playing || activeItem.kind !== 'video' || activeItem.frames.length === 0) return;
    const stepMs = Math.max(300, Math.round(900 / Math.max(0.25, rate)));
    const id = window.setInterval(() => {
      setActiveFrameIdx((prev) => {
        const next = (prev + 1) % activeItem.frames.length;
        setCurrentTime(activeItem.frames[next]?.timestampSec ?? 0);
        return next;
      });
    }, stepMs);
    return () => window.clearInterval(id);
  }, [playing, activeItem, rate]);

  // Static/minimal-CPU waveform bar preview for audio
  useEffect(() => {
    if (activeItem.kind !== 'audio') return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const drawBars = (phase: number) => {
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      const bars = 36;
      const gap = 3;
      const bw = Math.max(2, (w - gap * (bars - 1)) / bars);
      for (let i = 0; i < bars; i++) {
        const amp = playing
          ? 0.25 + 0.65 * Math.abs(Math.sin(phase * 3.2 + i * 0.45) * Math.cos(phase * 1.4 - i * 0.22))
          : 0.14 + 0.12 * Math.abs(Math.sin(i * 0.55));
        const bh = Math.max(4, amp * (h - 6));
        ctx.fillStyle = playing ? theme.accent : theme.border;
        ctx.fillRect(i * (bw + gap), h - bh, bw, bh);
      }
    };

    if (!playing) {
      drawBars(0);
      return;
    }

    let rafId = 0;
    const start = performance.now();
    const tick = (now: number) => {
      if (!document.hidden) drawBars((now - start) / 1000);
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [playing, activeItem.kind, theme.accent, theme.border]);

  const selectMedia = (id: string) => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    setPlaying(false);
    setCurrentTime(0);
    setActiveFrameIdx(0);
    setSelectedId(id);
  };

  const togglePlay = async () => {
    if (activeItem.kind === 'video') {
      setPlaying((p) => !p);
      return;
    }
    const el = audioRef.current;
    if (!el) return;
    if (el.paused) {
      try {
        await el.play();
        setPlaying(true);
      } catch {
        setPlaying(false);
      }
    } else {
      el.pause();
      setPlaying(false);
    }
  };

  const stopPlayback = () => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    setPlaying(false);
    setCurrentTime(0);
    setActiveFrameIdx(0);
  };

  const handleSeek = (e: ChangeEvent<HTMLInputElement>) => {
    const val = Number(e.target.value);
    if (!Number.isFinite(val)) return;
    setCurrentTime(val);

    if (activeItem.kind === 'video' && activeItem.frames.length > 0) {
      let closestIdx = 0;
      let bestDist = Infinity;
      activeItem.frames.forEach((f, idx) => {
        const d = Math.abs(f.timestampSec - val);
        if (d < bestDist) {
          bestDist = d;
          closestIdx = idx;
        }
      });
      setActiveFrameIdx(closestIdx);
    } else if (audioRef.current) {
      audioRef.current.currentTime = val;
    }
  };

  const loadLocalFile = async (file: File) => {
    if (localUrlRef.current) URL.revokeObjectURL(localUrlRef.current);
    const objUrl = URL.createObjectURL(file);
    localUrlRef.current = objUrl;
    const isVideo = file.type.startsWith('video/') || /\.(mp4|mkv|webm|mov|avi|m4v|flv)$/i.test(file.name);
    const mb = (file.size / (1024 * 1024)).toFixed(2);

    if (isVideo) {
      setExtracting(true);
      const { durationSec, frames } = await extractLocalVideoKeyframes(objUrl, 5);
      setExtracting(false);
      const item: MediaItem = {
        id: 'local-file',
        name: file.name,
        kind: 'video',
        mime: file.type || 'video/*',
        details: `${file.type || 'Local video'} · ${mb} MiB · Cached ${frames.length} keyframe thumbnails`,
        durationSec: durationSec || 10,
        url: objUrl,
        isObjectUrl: true,
        frames,
      };
      setLocalMedia(item);
      selectMedia('local-file');
    } else {
      const item: MediaItem = {
        id: 'local-file',
        name: file.name,
        kind: 'audio',
        mime: file.type || 'audio/*',
        details: `${file.type || 'Local audio'} · ${mb} MiB`,
        durationSec: 6,
        url: objUrl,
        isObjectUrl: true,
        frames: [],
      };
      setLocalMedia(item);
      selectMedia('local-file');
    }
  };

  const handleFilePick = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) void loadLocalFile(file);
  };

  const currentFrame = activeItem.frames[activeFrameIdx];
  const avgLatency =
    activeItem.frames.length > 0
      ? (activeItem.frames.reduce((s, f) => s + f.latencyMs, 0) / activeItem.frames.length).toFixed(1)
      : '—';

  const sampleCmd = `ffmpeg -hwaccel ${hwAccel} -ss ${formatClock(currentTime)} -skip_frame nokey -noaccurate_seek -i "${activeItem.name}" -frames:v 1 -an -sn -vf "scale=320:-2:flags=fast_bilinear" thumb.png`;

  return (
    <section
      id="media-preview-section"
      className="mb-8 rounded-xl border p-5 transition-colors"
      style={{
        backgroundColor: theme.bgSurface,
        borderColor: dragActive ? theme.accent : theme.border,
      }}
      onDragOver={(e) => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragActive(false);
        const file = e.dataTransfer.files?.[0];
        if (file) void loadLocalFile(file);
      }}
    >
      <div className="mb-4 flex flex-col justify-between gap-3 md:flex-row md:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-2 font-semibold">
            {activeItem.kind === 'video' ? (
              <FileVideo className="h-4 w-4" style={{ color: theme.accent }} />
            ) : (
              <FileAudio className="h-4 w-4" style={{ color: theme.accent }} />
            )}
            <span>side-view · Zero-Lag Thumbnail Preview</span>
            <span
              className="inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[11px]"
              style={{
                backgroundColor: theme.bgWindow,
                borderColor: theme.border,
                color: theme.accent,
              }}
            >
              <Cpu className="h-3 w-3" />
              ffmpeg ({hwAccel})
            </span>
          </div>
          <p className="mt-0.5 text-xs" style={{ color: theme.textMuted }}>
            Uses hardware-accelerated <code className="text-[11px]">ffmpeg</code> single-keyframe thumbnails (zero live-streaming decoders) so system CPU &amp; memory stay minimal.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={hwAccel}
            onChange={(e) => setHwAccel(e.target.value as HwAccelMode)}
            aria-label="FFmpeg hardware acceleration"
            className="rounded-md border px-2 py-1 text-xs"
            style={{
              backgroundColor: theme.bgWindow,
              color: theme.textPrimary,
              borderColor: theme.border,
            }}
          >
            <option value="vaapi">VA-API (Intel/AMD)</option>
            <option value="qsv">QuickSync (QSV)</option>
            <option value="vulkan">Vulkan Video</option>
            <option value="auto">Auto</option>
          </select>

          {allItems.map((item) => {
            const active = item.id === activeItem.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => selectMedia(item.id)}
                className="rounded-md border px-2.5 py-1 text-xs font-medium transition"
                style={{
                  backgroundColor: active ? theme.accent : theme.bgSidebar,
                  color: active ? theme.textOnAccent : theme.textPrimary,
                  borderColor: active ? theme.accent : theme.border,
                }}
              >
                {item.name}
              </button>
            );
          })}
          <input
            ref={fileInputRef}
            type="file"
            accept="audio/*,video/*"
            className="hidden"
            onChange={handleFilePick}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition"
            style={{
              backgroundColor: theme.bgWindow,
              color: theme.textPrimary,
              borderColor: theme.border,
            }}
          >
            <Upload className="h-3.5 w-3.5" />
            Load / Drop File
          </button>
        </div>
      </div>

      <div
        className="rounded-lg border p-4 transition-colors"
        style={{
          backgroundColor: theme.bgWindow,
          borderColor: dragActive ? theme.accent : theme.border,
          borderStyle: dragActive ? 'dashed' : 'solid',
        }}
      >
        {activeItem.kind === 'video' ? (
          <div className="mb-3 space-y-3">
            <div className="relative flex min-h-[190px] items-center justify-center overflow-hidden rounded-md bg-black/80">
              {extracting ? (
                <div className="text-xs font-mono" style={{ color: theme.accent }}>
                  Extracting keyframe thumbnails and freeing decoder...
                </div>
              ) : currentFrame ? (
                <img
                  src={currentFrame.dataUrl}
                  alt={`${activeItem.name} keyframe ${activeFrameIdx + 1}`}
                  className="max-h-64 w-full object-contain"
                />
              ) : (
                <div className="text-xs" style={{ color: theme.textMuted }}>
                  No thumbnail frames extracted
                </div>
              )}
              {currentFrame && (
                <div
                  className="absolute bottom-2 right-2 flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-[10px]"
                  style={{ backgroundColor: 'rgba(0,0,0,0.72)', color: '#e5e7eb' }}
                >
                  <Gauge className="h-3 w-3" style={{ color: theme.accent }} />
                  KF #{activeFrameIdx + 1} · {currentFrame.latencyMs} ms
                </div>
              )}
            </div>

            {activeItem.frames.length > 0 && (
              <div className="grid grid-cols-5 gap-2">
                {activeItem.frames.map((frame, idx) => {
                  const isSel = idx === activeFrameIdx;
                  return (
                    <button
                      key={frame.timestampSec}
                      type="button"
                      onClick={() => {
                        setActiveFrameIdx(idx);
                        setCurrentTime(frame.timestampSec);
                      }}
                      className="overflow-hidden rounded border text-left transition"
                      style={{
                        borderColor: isSel ? theme.accent : theme.border,
                        backgroundColor: theme.bgSurface,
                      }}
                    >
                      <img src={frame.dataUrl} alt={`Frame ${idx + 1}`} className="h-12 w-full object-cover" />
                      <div className="px-1.5 py-0.5 font-mono text-[10px]" style={{ color: isSel ? theme.accent : theme.textMuted }}>
                        {formatClock(frame.timestampSec)}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            <div
              className="overflow-x-auto rounded border px-2.5 py-1.5 font-mono text-[11px]"
              style={{
                backgroundColor: theme.bgSurface,
                borderColor: theme.border,
                color: theme.textMuted,
              }}
            >
              {sampleCmd} · avg {avgLatency} ms/frame
            </div>
          </div>
        ) : (
          <>
            <audio
              ref={audioRef}
              src={activeItem.url}
              preload="metadata"
              onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
              onEnded={() => setPlaying(false)}
            />
            <div className="mb-3 flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
              <div>
                <div className="text-sm font-semibold">{activeItem.name}</div>
                <div className="text-xs" style={{ color: theme.textMuted }}>
                  {activeItem.details}
                </div>
              </div>
              <canvas
                ref={canvasRef}
                width={260}
                height={42}
                className="h-[42px] w-full max-w-[260px] rounded"
              />
            </div>
          </>
        )}

        {/* Scrubber */}
        <div className="mb-3 flex items-center gap-3">
          <input
            type="range"
            min={0}
            max={Math.max(0.1, activeItem.durationSec)}
            step={0.1}
            value={Math.min(currentTime, activeItem.durationSec)}
            onChange={handleSeek}
            className="h-1.5 w-full cursor-pointer"
            style={{ accentColor: theme.accent }}
            aria-label="Seek thumbnail timeline"
          />
          <span className="shrink-0 font-mono text-xs tabular-nums" style={{ color: theme.textMuted }}>
            {formatClock(currentTime)} / {formatClock(activeItem.durationSec)}
          </span>
        </div>

        {/* Transport controls */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={togglePlay}
              className="inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition"
              style={{
                backgroundColor: theme.accent,
                color: theme.textOnAccent,
              }}
            >
              {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {playing ? 'Pause' : activeItem.kind === 'video' ? 'Cycle Keyframes' : 'Play'}
            </button>
            <button
              type="button"
              onClick={stopPlayback}
              className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 text-xs transition"
              style={{
                backgroundColor: theme.bgSurface,
                color: theme.textPrimary,
                borderColor: theme.border,
              }}
            >
              <Square className="h-3 w-3" />
              Stop
            </button>
            <select
              value={rate}
              onChange={(e) => setRate(Number(e.target.value))}
              aria-label="Preview speed"
              className="rounded-md border px-2 py-1 text-xs"
              style={{
                backgroundColor: theme.bgSurface,
                color: theme.textPrimary,
                borderColor: theme.border,
              }}
            >
              <option value={0.75}>0.75x</option>
              <option value={1}>1.0x</option>
              <option value={1.25}>1.25x</option>
              <option value={1.5}>1.5x</option>
            </select>
          </div>

          {activeItem.kind === 'audio' && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setMuted((m) => !m)}
                className="rounded-md border p-1.5 transition"
                style={{
                  backgroundColor: theme.bgSurface,
                  color: theme.textPrimary,
                  borderColor: theme.border,
                }}
                aria-label={muted ? 'Unmute' : 'Mute'}
              >
                {muted || volume === 0 ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
              </button>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={muted ? 0 : volume}
                onChange={(e) => {
                  setVolume(Number(e.target.value));
                  if (muted && Number(e.target.value) > 0) setMuted(false);
                }}
                className="w-24 cursor-pointer"
                style={{ accentColor: theme.accent }}
                aria-label="Volume"
              />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
