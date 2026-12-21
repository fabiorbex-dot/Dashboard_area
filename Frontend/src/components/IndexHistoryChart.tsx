import { useEffect, useMemo, useRef, useState } from "react";
import { Chart, type ChartConfiguration, type ChartDataset } from "chart.js/auto";
import {
  MEAN_LABEL,
  bandsCacheKey,
  cachedBands,
  indexFromBands,
  loadMonthlyBands,
  meanKeyFor,
  type BandPack,
  type MeanKey,
} from "../indexMeans";

const N = 25;

type Month = { key: number; label: string };

type Props = {
  navId: string;
  title: string;
  ctx: Record<string, unknown>;
  lat: number;
  lon: number;
  rings: number[][][] | null;
};

/** Central band: 25-month mean curve + monthly rain, same chart as the HTML. */
export function IndexHistoryChart({ navId, title, ctx, lat, lon, rings }: Props) {
  const months = useMemo(() => lastMonths(N), []);
  const [rain, setRain] = useState<(number | null)[]>(() => months.map(() => null));
  const [packs, setPacks] = useState<(BandPack | null)[]>(() => months.map(() => null));
  const [meanDone, setMeanDone] = useState(0);
  const [idx, setIdx] = useState(N - 1);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const chartRef = useRef<Chart | null>(null);
  const idxRef = useRef(idx);
  idxRef.current = idx;
  const ringsRef = useRef(rings);
  ringsRef.current = rings;
  const ringsKey = useMemo(() => bandsCacheKey(lat, lon, rings), [lat, lon, rings]);
  const meanKey = meanKeyFor(navId);
  const series = useMemo(
    () => indexSeries(meanKey, ctx, packs),
    [meanKey, ctx, packs],
  );
  const seriesRef = useRef(series);
  seriesRef.current = series;
  const seriesKey = `${series.label}|${series.values.map((v) => (v == null ? "" : v)).join(",")}`;

  useEffect(() => {
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
    let cancelled = false;
    (async () => {
      const sums = await monthlyRain(lat, lon, months);
      if (!cancelled) setRain(sums);
    })();
    return () => {
      cancelled = true;
    };
  }, [lat, lon, months]);

  useEffect(() => {
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || !meanKey) {
      setPacks(months.map(() => null));
      setMeanDone(months.length);
      return;
    }
    const hit = cachedBands(ringsKey);
    if (hit && hit.length === months.length) {
      setPacks(hit);
      setMeanDone(months.length);
      return;
    }
    const ac = new AbortController();
    setMeanDone(0);
    setPacks(months.map(() => null));
    void loadMonthlyBands({
      lat,
      lon,
      rings: ringsRef.current,
      months,
      signal: ac.signal,
      onProgress: (done, _total, next) => {
        setPacks(next);
        setMeanDone(done);
      },
    }).catch(() => {
      if (!ac.signal.aborted) setMeanDone(months.length);
    });
    return () => ac.abort();
  }, [lat, lon, ringsKey, months, meanKey]);

  useEffect(() => {
    setIdx(N - 1);
  }, [lat, lon]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    chartRef.current?.destroy();
    chartRef.current = new Chart(
      canvas,
      chartConfig(months, rain, seriesRef.current, idxRef.current, (i) => setIdx(i)),
    );
    return () => {
      chartRef.current?.destroy();
      chartRef.current = null;
    };
  }, [months]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const bar = chart.data.datasets[0];
    const line = chart.data.datasets[1];
    bar.data = rain;
    if (line && line.type === "line") {
      line.data = series.values;
      line.label = series.label;
      applyPointStyle(line, series.values.length, idx);
    }
    const y = chart.options.scales?.y;
    if (y && "title" in y && y.title && typeof y.title === "object") y.title.text = series.label;
    chart.update();
  }, [rain, seriesKey, idx]);

  const loadingMean = !!meanKey && meanDone < months.length;

  const monthLabel = months[idx]?.label ?? "";
  const partial = idx === months.length - 1 ? " (parziale)" : "";

  return (
    <div id="bot" className="card">
      <div id="bh">
        <b id="bt">
          {title} · storico {N} mesi
          {loadingMean ? <span className="note"> · media {meanDone}/{N}</span> : null}
        </b>
        <input
          id="sl"
          type="range"
          min={0}
          max={N - 1}
          value={idx}
          onChange={(e) => setIdx(Number(e.target.value))}
        />
        <b id="bm">
          {monthLabel}
          {partial}
        </b>
      </div>
      <div id="cw">
        <canvas ref={canvasRef} />
      </div>
    </div>
  );
}

function chartConfig(
  months: Month[],
  rain: (number | null)[],
  series: { label: string; values: (number | null)[]; digits: number },
  idx: number,
  onPick: (index: number) => void,
): ChartConfiguration {
  const grid = { display: true, color: "rgba(18,48,45,.14)", drawTicks: false };
  const datasets: ChartDataset<"bar" | "line">[] = [
    {
      type: "bar",
      label: "Pioggia mensile (mm)",
      data: rain,
      backgroundColor: "rgba(56,150,220,.35)",
      yAxisID: "y1",
      order: 2,
      borderWidth: 0,
    },
    {
      type: "line",
      label: series.label,
      data: series.values,
      borderColor: "#0f766e",
      backgroundColor: "rgba(15,118,110,.12)",
      fill: true,
      tension: 0.3,
      spanGaps: true,
      yAxisID: "y",
      order: 1,
      borderWidth: 1.6,
      clip: false,
      pointRadius: series.values.map((_, j) => (j === idx ? 7 : 2)),
      pointHoverRadius: series.values.map((_, j) => (j === idx ? 9 : 5)),
      pointBackgroundColor: "#0f766e",
      pointBorderColor: "#ffffff",
      pointBorderWidth: series.values.map((_, j) => (j === idx ? 2 : 0)),
    },
  ];
  return {
    type: "bar",
    data: { labels: months.map((m) => m.label), datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 700, easing: "easeOutQuart" },
      interaction: { mode: "index", intersect: false },
      onClick(_event, elements) {
        if (elements.length) onPick(elements[0].index);
      },
      plugins: {
        legend: { labels: { boxWidth: 10, boxHeight: 10, color: "#12302d", font: { size: 11 } } },
        tooltip: {
          mode: "index",
          intersect: false,
          callbacks: {
            label(item) {
              const raw = item.parsed.y;
              const name = item.dataset.label || "";
              if (raw == null || Number.isNaN(raw)) return `${name}: n/d`;
              const digits = name.startsWith("Pioggia") ? 1 : series.digits;
              return `${name}: ${raw.toFixed(digits)}`;
            },
          },
        },
      },
      scales: {
        x: {
          grid,
          ticks: { maxRotation: 0, maxTicksLimit: 13, color: "#5b7572", font: { size: 10 } },
          border: { color: "#d5e4e1" },
        },
        y: {
          position: "left",
          grid,
          title: { display: true, text: series.label, color: "#0f766e", font: { size: 11 } },
          ticks: { color: "#5b7572", font: { size: 10 } },
          border: { color: "#d5e4e1" },
        },
        y1: {
          position: "right",
          title: { display: true, text: "mm", color: "#3896dc", font: { size: 11 } },
          grid: { drawOnChartArea: false, color: "rgba(18,48,45,.08)" },
          ticks: { color: "#5b7572", font: { size: 10 } },
          border: { color: "#d5e4e1" },
          beginAtZero: true,
        },
      },
    },
  };
}

function lastMonths(n: number): Month[] {
  const now = new Date();
  return Array.from({ length: n }, (_, i) => {
    const d = new Date(now.getFullYear(), now.getMonth() - (n - 1) + i, 1);
    return {
      key: d.getFullYear() * 12 + d.getMonth(),
      label: `${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getFullYear()).slice(2)}`,
    };
  });
}

async function monthlyRain(lat: number, lon: number, months: Month[]): Promise<(number | null)[]> {
  const first = months[0];
  const start = monthStart(first.key);
  const end = new Date(Date.now() - 5 * 864e5).toISOString().slice(0, 10);
  const url =
    `https://archive-api.open-meteo.com/v1/archive?latitude=${lat}&longitude=${lon}` +
    `&start_date=${start}&end_date=${end}&daily=precipitation_sum&timezone=Europe%2FRome`;
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(20000) });
    if (!r.ok) return months.map(() => null);
    const j = (await r.json()) as { daily?: { time?: string[]; precipitation_sum?: (number | null)[] } };
    const times = j.daily?.time || [];
    const prec = j.daily?.precipitation_sum || [];
    const sums = new Map<number, number>();
    times.forEach((t, i) => {
      const key = Number(t.slice(0, 4)) * 12 + (Number(t.slice(5, 7)) - 1);
      sums.set(key, (sums.get(key) || 0) + Number(prec[i] || 0));
    });
    return months.map((m) => (sums.has(m.key) ? Math.round((sums.get(m.key) || 0) * 10) / 10 : null));
  } catch {
    return months.map(() => null);
  }
}

function monthStart(key: number): string {
  const y = Math.floor(key / 12);
  const m = (key % 12) + 1;
  return `${y}-${String(m).padStart(2, "0")}-01`;
}

function indexSeries(
  key: MeanKey | null,
  ctx: Record<string, unknown>,
  packs: (BandPack | null)[],
): { label: string; values: (number | null)[]; digits: number } {
  if (!key) {
    const values = packs.map(() => null as number | null);
    const last = values.length - 1;
    if (last >= 0) values[last] = num(ctx.egms_velocity);
    return { label: "Spostamento verticale (mm/anno)", values, digits: 2 };
  }
  const values = packs.map((pack) => indexFromBands(pack, key));
  const scene = sceneScalar(key, ctx);
  const last = values.length - 1;
  if (scene != null && last >= 0) values[last] = Math.round(scene * 1000) / 1000;
  return { label: MEAN_LABEL[key], values, digits: 3 };
}

/** Mean of the scene drawn in the viewer: it replaces the last month and is the large point. */
function sceneScalar(key: MeanKey, ctx: Record<string, unknown>): number | null {
  if (key === "ndvi") return num(ctx.ndvi);
  if (key === "ndwi") return num(ctx.ndwi);
  if (key === "nbr") return num(ctx.nbr);
  const coast = (ctx.coast || ctx.coastal_erosion || {}) as Record<string, unknown>;
  const mon = (coast.monitoring || {}) as Record<string, unknown>;
  return num(mon.mndwi ?? ctx.mndwi);
}

function applyPointStyle(
  line: { pointRadius?: unknown; pointHoverRadius?: unknown; pointBorderWidth?: unknown },
  n: number,
  idx: number,
) {
  line.pointRadius = Array.from({ length: n }, (_, j) => (j === idx ? 7 : 2));
  line.pointHoverRadius = Array.from({ length: n }, (_, j) => (j === idx ? 9 : 5));
  line.pointBorderWidth = Array.from({ length: n }, (_, j) => (j === idx ? 2 : 0));
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}
