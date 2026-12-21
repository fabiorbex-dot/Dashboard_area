import { useEffect, useState } from "react";

export type MeteoNow = {
  temperature_2m: number;
  wind_speed_10m: number;
  wind_direction_10m: number;
  relative_humidity_2m: number;
  precipitation_48h: number[];
};

export type MeteoDay = {
  t: string;
  temperature_2m_max: number | null;
  temperature_2m_min: number | null;
  precipitation_sum: number | null;
  wind_speed_10m_max: number | null;
  wind_gusts_10m_max: number | null;
  wind_direction_10m_dominant: number | null;
  relative_humidity_2m_mean: number | null;
  cloud_cover_mean: number | null;
  sunshine_duration: number | null;
};

const DAY_KEYS = [
  "temperature_2m_max",
  "temperature_2m_min",
  "precipitation_sum",
  "wind_speed_10m_max",
  "wind_gusts_10m_max",
  "wind_direction_10m_dominant",
  "relative_humidity_2m_mean",
  "cloud_cover_mean",
  "sunshine_duration",
] as const;

const DAILY = DAY_KEYS.join(",");

type State = {
  now: MeteoNow | null;
  days: MeteoDay[];
  today: string;
  archiveOk: boolean;
  error: string | null;
  loading: boolean;
  lat: number;
  lon: number;
};

/** Open-Meteo for the selected AOI centroid: current, year-to-date, 7-day forecast. */
export function useOpenMeteo(lat: number, lon: number): State {
  const [state, setState] = useState<State>({
    now: null,
    days: [],
    today: romeToday(),
    archiveOk: false,
    error: null,
    loading: true,
    lat,
    lon,
  });

  useEffect(() => {
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
    let cancelled = false;
    const today = romeToday();
    setState((s) => ({ ...s, loading: true, error: null, lat, lon, today }));
    (async () => {
      try {
        const year = today.slice(0, 4);
        const archiveEnd = shiftDate(today, -7);
        const current =
          "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m";
        const hourlyUrl =
          `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}` +
          `&current=${current}&hourly=precipitation&forecast_days=2&timezone=Europe%2FRome`;
        const dailyUrl =
          `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}` +
          `&current=${current}&daily=${DAILY}&past_days=10&forecast_days=8&timezone=Europe%2FRome`;
        const archiveUrl =
          archiveEnd >= `${year}-01-01`
            ? `https://archive-api.open-meteo.com/v1/archive?latitude=${lat}&longitude=${lon}` +
              `&start_date=${year}-01-01&end_date=${archiveEnd}&daily=${DAILY}&timezone=Europe%2FRome`
            : null;
        const [hourly, daily, archive] = await Promise.all([
          fetchJson(hourlyUrl),
          fetchJson(dailyUrl),
          archiveUrl ? fetchJson(archiveUrl) : Promise.resolve(null),
        ]);
        if (cancelled) return;
        if (!hourly && !daily && !archive) {
          setState({
            loading: false,
            now: null,
            days: [],
            today,
            archiveOk: false,
            error: "Open-Meteo non raggiungibile",
            lat,
            lon,
          });
          return;
        }
        const cur = (daily?.current || hourly?.current || {}) as Record<string, number>;
        const precip = ((hourly?.hourly || {}) as { precipitation?: (number | null)[] })
          .precipitation;
        const days = mergeDays(rowsFrom(archive?.daily), rowsFrom(daily?.daily));
        setState({
          loading: false,
          error: null,
          lat,
          lon,
          today,
          archiveOk: Boolean(archive && rowsFrom(archive.daily).length),
          now: {
            temperature_2m: Number(cur.temperature_2m ?? NaN),
            wind_speed_10m: Number(cur.wind_speed_10m ?? NaN),
            wind_direction_10m: Number(cur.wind_direction_10m ?? NaN),
            relative_humidity_2m: Number(cur.relative_humidity_2m ?? NaN),
            precipitation_48h: (precip || []).slice(0, 48).map((x) => Number(x || 0)),
          },
          days,
        });
      } catch {
        if (!cancelled) {
          setState({
            loading: false,
            now: null,
            days: [],
            today: romeToday(),
            archiveOk: false,
            error: "Open-Meteo non raggiungibile",
            lat,
            lon,
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [lat, lon]);

  return state;
}

function romeToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Rome" }).format(new Date());
}

function shiftDate(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function rowsFrom(daily: unknown): MeteoDay[] {
  if (!daily || typeof daily !== "object") return [];
  const d = daily as Record<string, unknown>;
  const times = (d.time || []) as string[];
  return times.map((t, i) => {
    const row = { t: String(t).slice(0, 10) } as MeteoDay;
    for (const key of DAY_KEYS) {
      const series = d[key];
      row[key] = Array.isArray(series) ? num(series[i]) : null;
    }
    return row;
  });
}

function mergeDays(archive: MeteoDay[], forecast: MeteoDay[]): MeteoDay[] {
  const map = new Map<string, MeteoDay>();
  for (const row of [...archive, ...forecast]) {
    const prev = map.get(row.t);
    if (!prev) {
      map.set(row.t, { ...row });
      continue;
    }
    const next = { ...prev };
    for (const key of DAY_KEYS) {
      if (row[key] != null) next[key] = row[key];
    }
    map.set(row.t, next);
  }
  return [...map.values()].sort((a, b) => (a.t < b.t ? -1 : 1));
}

async function fetchJson(url: string): Promise<Record<string, unknown> | null> {
  const r = await fetch(url, { signal: AbortSignal.timeout(20000) });
  if (!r.ok) return null;
  return (await r.json()) as Record<string, unknown>;
}

function num(v: unknown): number | null {
  if (v == null || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}
