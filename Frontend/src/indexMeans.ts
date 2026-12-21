/**
 * Monthly index means on the AOI, same path as the HTML (`LD.land`):
 * clearest Sentinel-2 L2A scene per month (cloud < 60) and Planetary Computer
 * item statistics. Screening proxy, not an official product.
 */

const PC = "https://planetarycomputer.microsoft.com/api";
const S2 = "sentinel-2-l2a";
const ASSETS = ["B03", "B04", "B08", "B8A", "B11", "B12"] as const;

export type MeanKey = "ndvi" | "ndwi" | "nbr" | "mndwi";

export type BandPack = {
  b03: number;
  b04: number;
  b08: number;
  b8a: number;
  b11: number;
  b12: number;
};

type GeoPoly = {
  type: "Polygon" | "MultiPolygon";
  coordinates: number[][][] | number[][][][];
};

const cache = new Map<string, (BandPack | null)[]>();

export function meanKeyFor(navId: string): MeanKey | null {
  switch (navId) {
    case "runoff":
      return "ndwi";
    case "nbr":
    case "fire":
      return "nbr";
    case "coast":
      return "mndwi";
    case "egms":
      return null;
    default:
      return "ndvi";
  }
}

export const MEAN_LABEL: Record<MeanKey, string> = {
  ndvi: "NDVI medio",
  ndwi: "NDWI medio",
  nbr: "NBR medio",
  mndwi: "MNDWI medio",
};

export function bandsCacheKey(lat: number, lon: number, rings: number[][][] | null): string {
  if (!rings?.length) return `${lat.toFixed(4)},${lon.toFixed(4)}|pt`;
  const n = rings.reduce((a, r) => a + r.length, 0);
  const p = rings[0]?.[0];
  const q = rings[0]?.[rings[0].length - 1];
  return `${lat.toFixed(4)},${lon.toFixed(4)}|${rings.length}:${n}:${p?.[0] ?? ""}:${p?.[1] ?? ""}:${q?.[0] ?? ""}`;
}

export function cachedBands(key: string): (BandPack | null)[] | undefined {
  return cache.get(key);
}

export function indexFromBands(pack: BandPack | null, key: MeanKey): number | null {
  if (!pack) return null;
  const pair =
    key === "ndvi"
      ? [pack.b08, pack.b04]
      : key === "ndwi"
        ? [pack.b03, pack.b08]
        : key === "nbr"
          ? [pack.b8a, pack.b12]
          : [pack.b03, pack.b11];
  const v = (pair[0] - pair[1]) / (pair[0] + pair[1]);
  return Number.isFinite(v) ? Math.round(v * 1000) / 1000 : null;
}

export async function loadMonthlyBands(opts: {
  lat: number;
  lon: number;
  rings: number[][][] | null;
  months: { key: number }[];
  signal: AbortSignal;
  onProgress: (done: number, total: number, packs: (BandPack | null)[]) => void;
}): Promise<void> {
  const { lat, lon, rings, months, signal, onProgress } = opts;
  const key = bandsCacheKey(lat, lon, rings);
  const hit = cache.get(key);
  if (hit && hit.length === months.length) {
    onProgress(months.length, months.length, hit);
    return;
  }
  const geom = geometryOf(rings, lat, lon);
  const packs: (BandPack | null)[] = months.map(() => null);
  let done = 0;
  const jobs = months.map((month, i) => async () => {
    if (signal.aborted) return;
    try {
      packs[i] = await monthBands(geom, month.key, signal);
    } catch {
      packs[i] = null;
    }
    done += 1;
    if (!signal.aborted) onProgress(done, months.length, packs.slice());
  });
  await pool(4, jobs, signal);
  if (!signal.aborted) cache.set(key, packs.slice());
}

function geometryOf(rings: number[][][] | null, lat: number, lon: number): GeoPoly {
  const closed = (rings || [])
    .filter((r) => Array.isArray(r) && r.length >= 3)
    .map((r) => closeRing(r.map((p) => [Number(p[0]), Number(p[1])])))
    .filter((r) => r.length >= 4);
  const nPts = closed.reduce((n, r) => n + r.length, 0);
  if (closed.length && nPts > 0 && nPts <= 1200) {
    if (closed.length === 1) return { type: "Polygon", coordinates: [closed[0]] };
    return { type: "MultiPolygon", coordinates: closed.map((r) => [r]) };
  }
  if (closed.length) {
    let x0 = Infinity;
    let y0 = Infinity;
    let x1 = -Infinity;
    let y1 = -Infinity;
    for (const ring of closed) {
      for (const p of ring) {
        x0 = Math.min(x0, p[0]);
        x1 = Math.max(x1, p[0]);
        y0 = Math.min(y0, p[1]);
        y1 = Math.max(y1, p[1]);
      }
    }
    return {
      type: "Polygon",
      coordinates: [
        [
          [x0, y0],
          [x1, y0],
          [x1, y1],
          [x0, y1],
          [x0, y0],
        ],
      ],
    };
  }
  const d = 0.04;
  return {
    type: "Polygon",
    coordinates: [
      [
        [lon - d, lat - d],
        [lon + d, lat - d],
        [lon + d, lat + d],
        [lon - d, lat + d],
        [lon - d, lat - d],
      ],
    ],
  };
}

function closeRing(ring: number[][]): number[][] {
  const first = ring[0];
  const last = ring[ring.length - 1];
  if (first[0] === last[0] && first[1] === last[1]) return ring;
  return [...ring, [first[0], first[1]]];
}

async function monthBands(geom: GeoPoly, monthKey: number, parent: AbortSignal): Promise<BandPack | null> {
  const signal = AbortSignal.any([parent, AbortSignal.timeout(50000)]);
  const feature = await searchScene(geom, monthRange(monthKey), signal);
  if (!feature) return null;
  const baseline = parseFloat(String(feature.properties?.["s2:processing_baseline"] || "5"));
  const off = baseline >= 4 ? 1000 : 0;
  const qs = ASSETS.map((a) => `assets=${a}`).join("&");
  const stat = await postJson(
    `${PC}/data/v1/item/statistics?collection=${S2}&item=${encodeURIComponent(feature.id)}&${qs}`,
    { type: "Feature", properties: {}, geometry: geom },
    signal,
  );
  const table = statsTable(stat);
  const refl = (name: string) => {
    const k = Object.keys(table).find((x) => x === name || x.startsWith(`${name}_`));
    if (!k || typeof table[k]?.mean !== "number") return NaN;
    const raw = table[k].mean;
    return raw > 20 ? (raw - off) / 10000 : raw;
  };
  const pack: BandPack = {
    b03: refl("B03"),
    b04: refl("B04"),
    b08: refl("B08"),
    b8a: refl("B8A"),
    b11: refl("B11"),
    b12: refl("B12"),
  };
  if (Object.values(pack).some((v) => !Number.isFinite(v))) return null;
  return pack;
}

type StacFeature = {
  id: string;
  geometry?: { type?: string; coordinates?: unknown };
  properties?: Record<string, unknown>;
};

async function searchScene(geom: GeoPoly, datetime: string, signal: AbortSignal): Promise<StacFeature | null> {
  const big = roughKm2(geom) > 400;
  const body = {
    collections: [S2],
    intersects: geom,
    datetime,
    query: { "eo:cloud_cover": { lt: 60 } },
    sortby: [{ field: "eo:cloud_cover", direction: "asc" }],
    limit: big ? 12 : 1,
  };
  const j = (await postJson(`${PC}/stac/v1/search`, body, signal)) as { features?: StacFeature[] };
  const features = j.features || [];
  if (!features.length) return null;
  if (!big || features.length < 2) return features[0];
  const samples = samplePoints(geom, 12);
  let best = features[0];
  let bestScore = -1;
  for (const f of features) {
    const cloud = Number(f.properties?.["eo:cloud_cover"]);
    const cover = samples.length
      ? samples.filter((p) => inFeature(f.geometry, p[0], p[1])).length / samples.length
      : 1;
    const clarity = Number.isFinite(cloud) ? Math.max(0.05, (100 - cloud) / 100) : 1;
    const score = cover * clarity;
    if (score > bestScore) {
      bestScore = score;
      best = f;
    }
  }
  return best;
}

function samplePoints(geom: GeoPoly, n: number): number[][] {
  const rings = exteriorRings(geom);
  const xs: number[] = [];
  const ys: number[] = [];
  rings.forEach((r) =>
    r.forEach((p) => {
      xs.push(p[0]);
      ys.push(p[1]);
    }),
  );
  if (!xs.length) return [];
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const y0 = Math.min(...ys);
  const y1 = Math.max(...ys);
  const out: number[][] = [];
  for (let a = 0; a < n; a++) {
    for (let b = 0; b < n; b++) {
      const x = x0 + ((a + 0.5) / n) * (x1 - x0);
      const y = y0 + ((b + 0.5) / n) * (y1 - y0);
      if (rings.some((r) => pip(x, y, r))) out.push([x, y]);
    }
  }
  return out;
}

function inFeature(geom: StacFeature["geometry"], x: number, y: number): boolean {
  if (!geom || geom.type === "Polygon") {
    const ring = (geom?.coordinates as number[][][] | undefined)?.[0];
    return !!ring && pip(x, y, ring);
  }
  if (geom.type === "MultiPolygon") {
    const polys = geom.coordinates as number[][][][];
    return polys.some((p) => pip(x, y, p[0]));
  }
  return false;
}

function exteriorRings(geom: GeoPoly): number[][][] {
  if (geom.type === "Polygon") return [geom.coordinates[0] as number[][]];
  return (geom.coordinates as number[][][][]).map((p) => p[0]);
}

function roughKm2(geom: GeoPoly): number {
  const rings = exteriorRings(geom);
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const ring of rings) {
    for (const p of ring) {
      x0 = Math.min(x0, p[0]);
      x1 = Math.max(x1, p[0]);
      y0 = Math.min(y0, p[1]);
      y1 = Math.max(y1, p[1]);
    }
  }
  const lat = (y0 + y1) / 2;
  const kmx = (x1 - x0) * 111.32 * Math.cos((lat * Math.PI) / 180);
  const kmy = (y1 - y0) * 110.54;
  return Math.abs(kmx * kmy);
}

function pip(x: number, y: number, ring: number[][]): boolean {
  let c = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [a, b] = ring[i];
    const [d, e] = ring[j];
    if (b > y !== e > y && x < ((d - a) * (y - b)) / (e - b) + a) c = !c;
  }
  return c;
}

function monthRange(key: number): string {
  const y = Math.floor(key / 12);
  const m = key % 12;
  const a = new Date(Date.UTC(y, m, 1));
  const b = new Date(Date.UTC(y, m + 1, 1));
  return `${a.toISOString().slice(0, 19)}Z/${b.toISOString().slice(0, 19)}Z`;
}

function statsTable(j: unknown): Record<string, { mean?: number }> {
  const o = j as { properties?: { statistics?: Record<string, { mean?: number }> }; statistics?: Record<string, { mean?: number }> };
  if (o?.properties?.statistics) return o.properties.statistics;
  if (o?.statistics) return o.statistics;
  return (j || {}) as Record<string, { mean?: number }>;
}

async function postJson(url: string, body: unknown, signal: AbortSignal): Promise<unknown> {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

async function pool(n: number, jobs: Array<() => Promise<void>>, signal: AbortSignal): Promise<void> {
  let k = 0;
  await Promise.all(
    Array.from({ length: n }, async () => {
      while (k < jobs.length && !signal.aborted) {
        const job = jobs[k++];
        await job();
      }
    }),
  );
}
