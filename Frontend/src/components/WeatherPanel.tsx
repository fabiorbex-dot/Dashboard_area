import { useEffect, useMemo, useRef, useState } from "react";
import { Chart, type ChartConfiguration, type ChartDataset } from "chart.js/auto";
import type { MeteoDay, MeteoNow } from "../hooks/useOpenMeteo";

type Props = {
  now: MeteoNow | null;
  days: MeteoDay[];
  today: string;
  archiveOk: boolean;
  error: string | null;
  loading: boolean;
  selected: string | null;
  onSelect: (t: string | null) => void;
};

type Tab = "temp" | "prec" | "vento" | "umid" | "cielo";

const TABS: [Tab, string][] = [
  ["temp", "Temperatura"],
  ["prec", "Precipitazioni"],
  ["vento", "Venti"],
  ["umid", "Umidità"],
  ["cielo", "Sole / nuvolosità"],
];

export function WeatherPanel({
  now,
  days,
  today,
  archiveOk,
  error,
  loading,
  selected,
  onSelect,
}: Props) {
  const [tab, setTab] = useState<Tab>("temp");
  const year = (today || days[0]?.t || "").slice(0, 4);
  const todayRow = days.find((d) => d.t === today) || null;
  const forecast = days.filter((d) => d.t > today).slice(0, 7);
  const history = useMemo(() => days.filter((d) => d.t <= today), [days, today]);
  const hi = useMemo(() => highlights(history), [history]);
  const skyNow = todayRow
    ? sky(todayRow.cloud_cover_mean, todayRow.precipitation_sum)
    : (["", "n/d"] as [string, string]);
  const tempNow = Number.isFinite(now?.temperature_2m)
    ? Math.round(now!.temperature_2m)
    : todayRow
      ? fx(todayRow.temperature_2m_max)
      : "n/d";

  if (loading) {
    return (
      <div id="wx" className="card">
        <span className="note">Caricamento meteo…</span>
      </div>
    );
  }
  if (error || !days.length) {
    return (
      <div id="wx" className="card">
        <h3>Meteo storico e previsioni</h3>
        <p className="note">
          {error || "Dati non raggiungibili (Open-Meteo offline): riprova con la connessione attiva."}
        </p>
      </div>
    );
  }

  return (
    <div id="wx" className="card">
      <div className="wx-head">
        <h3>
          Meteo · oggi {dm(today)}, previsioni a 7 giorni e storico dal 01/01/{year}
        </h3>
        <span className="tag real">REALE · Open-Meteo</span>
      </div>
      <div className="wxg">
        <div className="today">
          <div className="big">
            {skyNow[0]}
            <b>{tempNow}°C</b>
            <span>{skyNow[1]}</span>
          </div>
          <ul className="kv">
            <li>
              <span>Temperatura min / max</span>
              <b>
                {fx(todayRow?.temperature_2m_min)} / {fx(todayRow?.temperature_2m_max)} °C
              </b>
            </li>
            <li>
              <span>Vento</span>
              <b>
                {now && Number.isFinite(now.wind_speed_10m)
                  ? `ora ${Math.round(now.wind_speed_10m)} km/h · `
                  : ""}
                max {fx(todayRow?.wind_speed_10m_max)} km/h{" "}
                {cardinal(todayRow?.wind_direction_10m_dominant)} · raffiche{" "}
                {fx(todayRow?.wind_gusts_10m_max)}
              </b>
            </li>
            <li>
              <span>Precipitazioni oggi</span>
              <b>{fx(todayRow?.precipitation_sum, 1)} mm</b>
            </li>
            <li>
              <span>Umidità</span>
              <b>
                {now && Number.isFinite(now.relative_humidity_2m)
                  ? Math.round(now.relative_humidity_2m)
                  : fx(todayRow?.relative_humidity_2m_mean)}
                %
              </b>
            </li>
            <li>
              <span>Cielo</span>
              <b>
                {skyNow[1]} · nuvolosità {fx(todayRow?.cloud_cover_mean)}% · sole{" "}
                {hours(todayRow?.sunshine_duration)} h
              </b>
            </li>
          </ul>
        </div>
        <div className="days">
          {forecast.map((d) => {
            const [ic, lab] = sky(d.cloud_cover_mean, d.precipitation_sum);
            const sel = selected === d.t;
            const when = new Date(`${d.t}T12:00:00`).toLocaleDateString("it-IT", {
              weekday: "short",
            });
            return (
              <button
                key={d.t}
                type="button"
                className={`day${sel ? " sel" : ""}`}
                onClick={() => onSelect(sel ? null : d.t)}
              >
                <b>
                  {when} {dm(d.t)}
                </b>
                <span className="ic">{ic}</span>
                <small>{lab}</small>
                <div>
                  <b>{fx(d.temperature_2m_max)}°</b> / {fx(d.temperature_2m_min)}°
                </div>
                <small>🌧 {fx(d.precipitation_sum, 1)} mm</small>
                <small>
                  💨 {fx(d.wind_speed_10m_max)} km/h {cardinal(d.wind_direction_10m_dominant)}
                </small>
                <small>💧 {fx(d.relative_humidity_2m_mean)}%</small>
                <small>☀ {hours(d.sunshine_duration)} h sole</small>
              </button>
            );
          })}
        </div>
      </div>
      <div className="wxg2">
        <div>
          <div className="wx-tabs">
            {TABS.map(([k, label]) => (
              <button
                key={k}
                type="button"
                className={`chip${tab === k ? " on" : ""}`}
                onClick={() => setTab(k)}
              >
                {label}
              </button>
            ))}
          </div>
          <HistoryChart tab={tab} days={history} />
          {!archiveOk ? (
            <p className="note">Storico annuale incompleto: Open-Meteo archive non raggiungibile.</p>
          ) : null}
        </div>
        <div>
          <h3>Eventi salienti da inizio anno</h3>
          <ul className="kv">
            {hi.hottest ? (
              <li>
                <span>Giorno più caldo</span>
                <b>
                  {hi.hottest.c.toFixed(1)} °C · {dm(hi.hottest.t)}
                </b>
              </li>
            ) : null}
            {hi.coldest ? (
              <li>
                <span>Giorno più freddo (min)</span>
                <b>
                  {hi.coldest.c.toFixed(1)} °C · {dm(hi.coldest.t)}
                </b>
              </li>
            ) : null}
            <li>
              <span>Giorni con Tmax ≥ 35 °C</span>
              <b>{hi.hotDays}</b>
            </li>
            {hi.wettest ? (
              <li>
                <span>Giorno più piovoso</span>
                <b>
                  {hi.wettest.mm.toFixed(1)} mm · {dm(hi.wettest.t)}
                </b>
              </li>
            ) : null}
            <li>
              <span>Pioggia totale / giorni piovosi</span>
              <b>
                {Math.round(hi.rainTotal)} mm / {hi.rainyDays}
              </b>
            </li>
            <li>
              <span>Periodo secco più lungo</span>
              <b>
                {hi.drySpell} giorni (fino al {hi.dryEnd ? dm(hi.dryEnd) : "n/d"})
              </b>
            </li>
            {hi.gust ? (
              <li>
                <span>Raffica massima</span>
                <b>
                  {Math.round(hi.gust.kmh)} km/h {cardinal(hi.gust.dir)} · {dm(hi.gust.t)}
                </b>
              </li>
            ) : null}
            <li>
              <span>Giorni con raffiche ≥ 60 km/h</span>
              <b>{hi.gustDays}</b>
            </li>
          </ul>
        </div>
      </div>
    </div>
  );
}

/** Chart.js, same series and hover as the HTML hist() chart. */
function HistoryChart({ tab, days }: { tab: Tab; days: MeteoDay[] }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const chartRef = useRef<Chart | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !days.length) return;
    chartRef.current?.destroy();
    chartRef.current = new Chart(canvas, chartConfig(tab, days));
    return () => {
      chartRef.current?.destroy();
      chartRef.current = null;
    };
  }, [tab, days]);

  return (
    <div className="wx-chart">
      <canvas ref={canvasRef} />
    </div>
  );
}

function chartConfig(tab: Tab, days: MeteoDay[]): ChartConfiguration {
  const labels = days.map((d) => dm(d.t));
  const col = (pick: (d: MeteoDay) => number | null) => days.map(pick);
  const datasets = seriesDatasets(tab, col);
  const dual = datasets.some((d) => "yAxisID" in d && d.yAxisID === "y1");
  const grid = { display: true, color: "rgba(18,48,45,.14)", drawTicks: false };
  return {
    type: tab === "prec" || tab === "cielo" ? "bar" : "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 700, easing: "easeOutQuart" },
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          labels: { boxWidth: 10, boxHeight: 10, color: "#12302d", font: { size: 11 } },
        },
        tooltip: {
          mode: "index",
          intersect: false,
          callbacks: {
            label(item) {
              const raw = item.parsed.y;
              const name = item.dataset.label || "";
              if (raw == null || Number.isNaN(raw)) return `${name}: n/d`;
              const digits = /pioggia|cumulata|sole/i.test(name) ? 1 : 0;
              return `${name}: ${raw.toFixed(digits)}`;
            },
          },
        },
      },
      scales: {
        x: {
          grid,
          ticks: { maxTicksLimit: 14, maxRotation: 0, color: "#5b7572", font: { size: 10 } },
          border: { color: "#d5e4e1" },
        },
        y: {
          grid,
          ticks: { color: "#5b7572", font: { size: 10 } },
          border: { color: "#d5e4e1" },
          beginAtZero: tab === "prec" || tab === "cielo",
        },
        ...(dual
          ? {
              y1: {
                position: "right" as const,
                grid: { drawOnChartArea: false, display: true, color: "rgba(18,48,45,.08)" },
                ticks: { color: "#5b7572", font: { size: 10 } },
                border: { color: "#d5e4e1" },
              },
            }
          : {}),
      },
    },
  };
}

function seriesDatasets(
  tab: Tab,
  col: (pick: (d: MeteoDay) => number | null) => (number | null)[],
): ChartDataset<"bar" | "line">[] {
  const line = (
    label: string,
    data: (number | null)[],
    color: string,
    extra?: { yAxisID?: "y1"; fill?: boolean },
  ): ChartDataset<"line"> => ({
    type: "line",
    label,
    data,
    borderColor: color,
    backgroundColor: extra?.fill ? "rgba(8,145,178,.12)" : color,
    yAxisID: extra?.yAxisID,
    fill: Boolean(extra?.fill),
    pointRadius: 0,
    pointHoverRadius: 4,
    borderWidth: 1.6,
    tension: 0.25,
    spanGaps: true,
  });
  if (tab === "temp") {
    return [
      line("Tmax °C", col((d) => d.temperature_2m_max), "#dc2626"),
      line("Tmin °C", col((d) => d.temperature_2m_min), "#2563eb"),
    ];
  }
  if (tab === "prec") {
    let cum = 0;
    const cumulative = col((d) => d.precipitation_sum).map((v) => {
      cum += v || 0;
      return Math.round(cum * 10) / 10;
    });
    return [
      {
        type: "bar",
        label: "Pioggia giornaliera (mm)",
        data: col((d) => d.precipitation_sum),
        backgroundColor: "#3896dc",
        borderWidth: 0,
      },
      line("Cumulata (mm)", cumulative, "#0f766e", { yAxisID: "y1" }),
    ];
  }
  if (tab === "vento") {
    return [
      line("Vento max (km/h)", col((d) => d.wind_speed_10m_max), "#0e7490"),
      line("Raffiche (km/h)", col((d) => d.wind_gusts_10m_max), "#94a3b8"),
    ];
  }
  if (tab === "umid") {
    return [
      line("Umidità media (%)", col((d) => d.relative_humidity_2m_mean), "#0891b2", { fill: true }),
    ];
  }
  return [
    {
      type: "bar",
      label: "Ore di sole",
      data: col((d) => (d.sunshine_duration == null ? null : +(d.sunshine_duration / 3600).toFixed(1))),
      backgroundColor: "#fbbf24",
      borderWidth: 0,
    },
    line("Nuvolosità (%)", col((d) => d.cloud_cover_mean), "#64748b", { yAxisID: "y1" }),
  ];
}

function highlights(days: MeteoDay[]) {
  const pick = (key: keyof MeteoDay, better: (a: number, b: number) => boolean) => {
    let best: MeteoDay | null = null;
    for (const d of days) {
      const v = d[key];
      if (typeof v !== "number") continue;
      const prev = best ? (best[key] as number) : null;
      if (best == null || prev == null || better(v, prev)) best = d;
    }
    return best;
  };
  const hot = pick("temperature_2m_max", (a, b) => a > b);
  const cold = pick("temperature_2m_min", (a, b) => a < b);
  const wet = pick("precipitation_sum", (a, b) => a > b);
  const gust = pick("wind_gusts_10m_max", (a, b) => a > b);
  let rainTotal = 0;
  let rainyDays = 0;
  let hotDays = 0;
  let gustDays = 0;
  let best = 0;
  let run = 0;
  let dryEnd: string | null = null;
  for (const d of days) {
    const rain = d.precipitation_sum || 0;
    rainTotal += rain;
    if (rain >= 1) {
      rainyDays += 1;
      run = 0;
    } else {
      run += 1;
      if (run > best) {
        best = run;
        dryEnd = d.t;
      }
    }
    if (d.temperature_2m_max != null && d.temperature_2m_max >= 35) hotDays += 1;
    if (d.wind_gusts_10m_max != null && d.wind_gusts_10m_max >= 60) gustDays += 1;
  }
  return {
    hottest: hot ? { t: hot.t, c: hot.temperature_2m_max as number } : null,
    coldest: cold ? { t: cold.t, c: cold.temperature_2m_min as number } : null,
    wettest: wet ? { t: wet.t, mm: wet.precipitation_sum as number } : null,
    gust: gust
      ? { t: gust.t, kmh: gust.wind_gusts_10m_max as number, dir: gust.wind_direction_10m_dominant }
      : null,
    rainTotal,
    rainyDays,
    hotDays,
    gustDays,
    drySpell: best,
    dryEnd,
  };
}

function dm(t: string): string {
  return t.length >= 10 ? `${t.slice(8)}/${t.slice(5, 7)}` : t;
}

function fx(x: number | null | undefined, n = 0): string {
  if (x == null || Number.isNaN(x)) return "n/d";
  return x.toFixed(n);
}

function hours(seconds: number | null | undefined): string {
  if (seconds == null || Number.isNaN(seconds)) return "n/d";
  return (seconds / 3600).toFixed(1);
}

function cardinal(deg: number | null | undefined): string {
  if (deg == null || Number.isNaN(deg)) return "";
  return ["N", "NE", "E", "SE", "S", "SO", "O", "NO"][Math.round(deg / 45) % 8];
}

function sky(cloud: number | null, precip: number | null): [string, string] {
  if ((precip ?? 0) >= 1) return ["🌧️", "Pioggia"];
  const c = cloud ?? 100;
  if (c < 20) return ["☀️", "Sereno"];
  if (c < 45) return ["🌤️", "Poco nuvoloso"];
  if (c < 75) return ["⛅", "Nuvoloso"];
  return ["☁️", "Coperto"];
}
