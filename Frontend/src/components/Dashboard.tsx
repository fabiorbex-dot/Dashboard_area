import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as api from "../api/client";
import type { Evidence, JobStatus, ModuleInfo } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { useOpenMeteo } from "../hooks/useOpenMeteo";
import { NAV_GROUPS, findNavItem, overlayLayerForNav } from "../navModules";
import type { MapLayerSpec } from "../api/types";
import { EvidenceList } from "./EvidenceList";
import { MapView, type HydroMapOverlay, type MapHotspot } from "./MapView";
import { IndexHistoryChart } from "./IndexHistoryChart";
import { RainSpark } from "./RainSpark";
import { WeatherPanel } from "./WeatherPanel";

/** AOI ISTAT: province pugliesi (A→Z) + comuni case-study (A→Z). Centroids = ring ISTAT. */
type IstatOption = {
  code: string;
  label: string;
  group: "provincia" | "comune";
  lon: number;
  lat: number;
};

const ISTAT_OPTIONS: IstatOption[] = [
  { code: "272", label: "Bari (BA) · Città metropolitana 272", group: "provincia", lon: 16.8027, lat: 40.89104 },
  { code: "110", label: "BAT (BT) · provincia 110", group: "provincia", lon: 16.16585, lat: 41.15196 },
  { code: "74", label: "Brindisi (BR) · provincia 74", group: "provincia", lon: 17.72473, lat: 40.59207 },
  { code: "71", label: "Foggia (FG) · provincia 71", group: "provincia", lon: 15.49154, lat: 41.50175 },
  { code: "75", label: "Lecce (LE) · provincia 75", group: "provincia", lon: 18.11036, lat: 40.20346 },
  { code: "73", label: "Taranto (TA) · provincia 73", group: "provincia", lon: 17.24071, lat: 40.55651 },
  { code: "075031", label: "Gallipoli (LE) · comune 075031", group: "comune", lon: 18.0118, lat: 40.04213 },
  { code: "075035", label: "Lecce (LE) · comune 075035", group: "comune", lon: 18.14659, lat: 40.39943 },
  { code: "075052", label: "Nardò (LE) · comune 075052", group: "comune", lon: 17.93704, lat: 40.25296 },
];

export function Dashboard() {
  const { user, logout } = useAuth();
  const [modules, setModules] = useState<ModuleInfo[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [navId, setNavId] = useState("panoramica");
  const [istat, setIstat] = useState("075052");
  const istatOpt = ISTAT_OPTIONS.find((o) => o.code === istat) || ISTAT_OPTIONS[ISTAT_OPTIONS.length - 1];
  const meteo = useOpenMeteo(istatOpt.lat, istatOpt.lon);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [printBusy, setPrintBusy] = useState(false);
  const [toggleBusy, setToggleBusy] = useState<string | null>(null);
  const [evidenceOn, setEvidenceOn] = useState(true);
  const [meteoDay, setMeteoDay] = useState<string | null>(null);
  const [areaOpen, setAreaOpen] = useState(false);
  const areaMenuRef = useRef<HTMLDivElement | null>(null);

  const nav = findNavItem(navId);
  const areaShort = istatOpt.label.split(" · ")[0] || istatOpt.label;

  useEffect(() => {
    if (!areaOpen) return;
    const onDoc = (ev: MouseEvent) => {
      if (!areaMenuRef.current?.contains(ev.target as Node)) setAreaOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [areaOpen]);

  useEffect(() => {
    api
      .fetchModules()
      .then((m) => {
        setModules(m);
        setSelected(m.map((x) => x.id));
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Moduli non disponibili"));
  }, []);

  const pollJob = useCallback(async (id: string) => {
    const j = await api.getJob(id);
    setJob(j);
    if (j.evidence) setEvidence(j.evidence);
    return j;
  }, []);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    let timer: number | undefined;

    const tick = async () => {
      try {
        const j = await pollJob(jobId);
        if (cancelled) return;
        if (j.status === "queued" || j.status === "running") {
          timer = window.setTimeout(tick, 1500);
        } else if (j.status === "completed") {
          setInfo("Analisi completata. Usa print per il report PDF.");
          setBusy(false);
        } else if (j.status === "failed") {
          setError(j.error || "Job fallito");
          setBusy(false);
        }
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Errore polling");
          setBusy(false);
        }
      }
    };

    setBusy(true);
    void tick();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [jobId, pollJob]);

  function selectNav(id: string) {
    setNavId(id);
    const item = findNavItem(id);
    if (item.modules == null) {
      setSelected(modules.map((m) => m.id));
    } else {
      const known = new Set(modules.map((m) => m.id));
      const next = item.modules.filter((m) => known.has(m));
      setSelected(next.length ? next : item.modules);
    }
  }

  async function startAnalysis() {
    setError(null);
    setInfo(null);
    setEvidence([]);
    setJob(null);
    try {
      const body = {
        kind: "istat",
        istat_code: istat,
        modules: selected.length ? selected : modules.map((m) => m.id),
        label: ISTAT_OPTIONS.find((o) => o.code === istat)?.label,
      };
      const created = await api.createJob(body);
      setJobId(created.job_id);
      setInfo(`Job avviato: ${created.job_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Creazione job fallita");
    }
  }

  async function onToggle(id: string, active: boolean) {
    if (!jobId) return;
    setToggleBusy(id);
    try {
      const updated = await api.setEvidenceActive(jobId, id, active);
      setEvidence((prev) => prev.map((e) => (e.id === id ? updated : e)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Toggle evidenza fallito");
    } finally {
      setToggleBusy(null);
    }
  }

  async function printReport() {
    if (!jobId || job?.status !== "completed") {
      setError("Completa prima un'analisi: il print genera il report PDF del job.");
      return;
    }
    setPrintBusy(true);
    setError(null);
    try {
      let link;
      try {
        link = await api.getReportLink(jobId);
      } catch {
        link = await api.createReport(jobId);
      }
      window.open(link.download_path, "_blank", "noopener,noreferrer");
      setInfo("Report PDF generato (cartella Download / finestra report).");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Report non disponibile");
    } finally {
      setPrintBusy(false);
    }
  }

  const ctx = (job?.result?.context_summary || {}) as Record<string, unknown>;
  const live = Boolean(ctx.live);
  const maturityBadge =
    typeof ctx.data_maturity_badge === "string"
      ? ctx.data_maturity_badge
      : "Screening (proxy)";
  const maturityClass =
    ctx.data_maturity === "ufficiale"
      ? "badge badge-official"
      : ctx.data_maturity === "misto"
        ? "badge badge-mixed"
        : "badge badge-proxy";

  const filteredEvidence = useMemo(() => {
    if (!nav.modules) return evidence;
    const set = new Set(nav.modules);
    return evidence.filter((e) => set.has(e.module));
  }, [evidence, nav]);

  const kpis = useMemo(() => buildKpis(ctx, navId), [ctx, navId]);

  const statusChip =
    job?.status === "completed"
      ? live
        ? "REALE · connettori live"
        : "OFFLINE · fallback"
      : busy
        ? "Analisi in corso…"
        : job?.status === "failed"
          ? "Job fallito"
          : "In attesa di analisi";
  const statusKind =
    job?.status === "completed" ? "ok" : busy ? "ld" : job?.status === "failed" ? "er" : "";

  const areaLabel = ISTAT_OPTIONS.find((o) => o.code === istat)?.label || "Area comunale";
  const aoiRing = Array.isArray(ctx.aoi_ring) ? (ctx.aoi_ring as number[][]) : null;
  const aoiRings = Array.isArray(ctx.aoi_rings)
    ? (ctx.aoi_rings as number[][][])
    : aoiRing
      ? [aoiRing]
      : null;
  const mapLayers =
    ctx.map_layers && typeof ctx.map_layers === "object"
      ? (ctx.map_layers as Record<string, MapLayerSpec>)
      : null;
  const overlayLayer = overlayLayerForNav(navId);
  const mapHotspots = useMemo(
    () => collectHotspots(ctx, navId),
    [ctx, navId],
  );
  const hydroOverlay = useMemo(
    () => buildHydroOverlay(ctx, navId),
    [ctx, navId],
  );

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>Territorio Comunale</h1>
          <small>
            Puglia · {istatOpt.label} · {user?.email} ({user?.role})
          </small>
        </div>
        <div className="header-actions">
          <div className="area-wrap" ref={areaMenuRef}>
            <button
              type="button"
              className="header-chip"
              aria-expanded={areaOpen}
              aria-haspopup="listbox"
              onClick={() => setAreaOpen((v) => !v)}
            >
              Selezione area · {areaShort}
            </button>
            {areaOpen ? (
              <div className="area-menu" role="listbox" aria-label="Selezione area">
                <p>Province / Città metropolitana</p>
                {ISTAT_OPTIONS.filter((o) => o.group === "provincia").map((o) => (
                  <button
                    key={o.code}
                    type="button"
                    role="option"
                    aria-selected={o.code === istat}
                    className={o.code === istat ? "on" : ""}
                    onClick={() => {
                      setIstat(o.code);
                      setAreaOpen(false);
                    }}
                  >
                    {o.label}
                  </button>
                ))}
                <p>Comuni</p>
                {ISTAT_OPTIONS.filter((o) => o.group === "comune").map((o) => (
                  <button
                    key={o.code}
                    type="button"
                    role="option"
                    aria-selected={o.code === istat}
                    className={o.code === istat ? "on" : ""}
                    onClick={() => {
                      setIstat(o.code);
                      setAreaOpen(false);
                    }}
                  >
                    {o.label}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
          <button
            type="button"
            className="header-chip"
            disabled={busy || selected.length === 0}
            onClick={() => void startAnalysis()}
          >
            {busy ? "Elaborazione…" : "Avvia analisi"}
          </button>
          <button type="button" className="btn btn-ghost" onClick={logout}>
            Esci
          </button>
        </div>
      </header>

      <main className="dash-main">
        <nav id="side" className="card">
          {NAV_GROUPS.map((g) => (
            <div key={g.title || "root"}>
              {g.title ? <h4>{g.title}</h4> : null}
              {g.items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={navId === item.id ? "on" : ""}
                  onClick={() => selectNav(item.id)}
                >
                  {item.label}
                  <span className="src">{item.src}</span>
                </button>
              ))}
            </div>
          ))}

          {info || error ? <h4>JOB</h4> : null}
          {info ? <p className="ok">{info}</p> : null}
          {error ? <p className="error">{error}</p> : null}
          <p className="note">
            Fonti recenti conservate (FIRMS, CDI, CMEMS, EGMS, costa MNDWI, runoff
            SCS-CN). Print = report PDF server-side del job.
          </p>
        </nav>

        <MapView
          evidence={filteredEvidence}
          hotspots={mapHotspots}
          hydroOverlay={hydroOverlay}
          aoiRing={aoiRing}
          aoiRings={aoiRings}
          mapLayers={mapLayers}
          overlayLayer={overlayLayer}
          alertIcons={navId === "panoramica"}
          areaLabel={areaLabel}
          viewLabel={nav.label}
          statusChip={statusChip}
          statusKind={statusKind}
          evidenceOn={evidenceOn}
          onToggleEvidence={() => setEvidenceOn((v) => !v)}
          onPrint={() => void printReport()}
          printBusy={printBusy}
          printDisabled={busy}
        />

        <aside id="right">
          <div className="card">
            <h3>
              Meteo AOI{" "}
              <span className={`tag${meteo.now ? " real" : ""}`}>
                {meteo.loading
                  ? "…"
                  : meteo.now
                    ? "REALE · Open-Meteo"
                    : "NON DISPONIBILE"}
              </span>
              <div className="note" style={{ marginTop: 4 }}>
                Centroide {istatOpt.lat.toFixed(3)}°N {istatOpt.lon.toFixed(3)}°E
              </div>
            </h3>
            {meteo.now ? (
              <>
                <div className="w" id="wnow">
                  <b>{Math.round(meteo.now.temperature_2m)}°C</b>
                  <span>
                    Vento {Math.round(meteo.now.wind_speed_10m)} km/h (
                    {Math.round(meteo.now.wind_direction_10m)}°)
                  </span>
                  <span>Umidità {Math.round(meteo.now.relative_humidity_2m)}%</span>
                </div>
                <div style={{ height: 70 }}>
                  <RainSpark values={meteo.now.precipitation_48h} />
                </div>
                <div className="note">Pioggia oraria prevista, 48 h</div>
              </>
            ) : (
              <p className="note">{meteo.error || "Caricamento…"}</p>
            )}
          </div>

          <div className="card">
            <h3>Alert integrati (meteo × satellite)</h3>
            <EvidenceList
              evidence={filteredEvidence}
              busyId={toggleBusy}
              onToggle={onToggle}
            />
          </div>

          <div className="card">
            <h3 id="kt">Indicatori · {nav.label}</h3>
            {job?.status === "completed" ? (
              <p className={maturityClass} title="Maturità dati">
                {maturityBadge}
              </p>
            ) : null}
            <div className="k" id="kp">
              {kpis.map((k) => (
                <div key={k.label}>
                  <b>{k.value}</b>
                  <span>{k.label}</span>
                </div>
              ))}
            </div>
            <p className="note">
              Stato job: <strong>{job?.status || "—"}</strong>
              {jobId ? ` · ${jobId.slice(0, 8)}…` : ""}
            </p>
          </div>
        </aside>

        <IndexHistoryChart
          navId={navId}
          title={nav.label}
          ctx={ctx}
          lat={istatOpt.lat}
          lon={istatOpt.lon}
          rings={aoiRings}
        />

        <WeatherPanel
          now={meteo.now}
          days={meteo.days}
          today={meteo.today}
          archiveOk={meteo.archiveOk}
          error={meteo.error}
          loading={meteo.loading}
          selected={meteoDay}
          onSelect={setMeteoDay}
        />
      </main>
    </div>
  );
}

function fmt(v: unknown): string {
  if (v == null || v === "") return "n/d";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : v.toFixed(2);
  return String(v);
}

function buildKpis(
  ctx: Record<string, unknown>,
  navId: string,
): { label: string; value: string }[] {
  const cdi = (ctx.cdi || {}) as Record<string, unknown>;
  const fire = (ctx.fire_hotspots || {}) as Record<string, unknown>;
  const fireWx = (ctx.fire_weather || {}) as Record<string, unknown>;
  const coast = (ctx.coast || ctx.coastal_erosion || {}) as Record<string, unknown>;
  const coastMon = (coast.monitoring || {}) as Record<string, unknown>;
  const coastPred = (coast.predictive || {}) as Record<string, unknown>;
  const runoff = (ctx.runoff || ctx.water_runoff || {}) as Record<string, unknown>;
  const runMon = (runoff.monitoring || {}) as Record<string, unknown>;
  const runPred = (runoff.predictive || {}) as Record<string, unknown>;
  const twi = (runMon.twi || {}) as Record<string, unknown>;

  const common = [
    { label: "T max °C", value: fmt(ctx.tmax_c) },
    { label: "Pioggia mm", value: fmt(ctx.rain_mm) },
  ];

  if (navId === "fire") {
    return [
      {
        label: "FIRMS hotspot",
        value: fire.hotspot_signal ? String(fire.count ?? "si") : "0",
      },
      { label: "KBDI", value: fmt(fireWx.kbdi) },
      { label: "Fosberg/FFWI", value: fmt(fireWx.ffwi) },
      ...common,
    ];
  }
  if (navId === "nbr") {
    const burn = (ctx.burn || {}) as Record<string, unknown>;
    return [
      { label: "EFFIS perimetri", value: fmt(burn.count) },
      { label: "Area ha", value: fmt(burn.area_ha_sum) },
      { label: "NBR (proxy)", value: fmt(ctx.nbr) },
      ...common,
    ];
  }
  if (navId === "runoff") {
    return [
      { label: "TWI max", value: fmt(twi.max ?? ctx.twi_max) },
      { label: "SCS-CN Q mm", value: fmt(runPred.runoff_mm ?? ctx.scs_runoff_mm) },
      { label: "NDWI", value: fmt(ctx.ndwi) },
      ...common,
    ];
  }
  if (navId === "ndvi") {
    return [
      { label: "NDVI", value: fmt(ctx.ndvi) },
      { label: "dNDVI", value: fmt(ctx.ndvi_delta) },
      { label: "VCI", value: fmt(ctx.vci) },
      ...common,
    ];
  }
  if (navId === "cdi") {
    return [
      {
        label: "CDI EDO",
        value:
          typeof cdi.cdi_code === "string" ? String(cdi.cdi_code) : fmt(cdi.cdi_class),
      },
      { label: "Severità", value: fmt(cdi.cdi_severity) },
      { label: "NDVI", value: fmt(ctx.ndvi) },
      ...common,
    ];
  }
  if (navId === "egms") {
    return [
      { label: "EGMS mm/anno", value: fmt(ctx.egms_velocity) },
      { label: "Quota DEM m", value: fmt(ctx.elevation_mean_m_approx) },
      ...common,
    ];
  }
  if (navId === "chl") {
    return [
      { label: "Chl-a CMEMS", value: fmt(ctx.chl_a_mg_m3) },
      { label: "Chl-a forecast", value: fmt(ctx.chl_a_forecast_mg_m3) },
      ...common,
    ];
  }
  if (navId === "coast") {
    return [
      { label: "MNDWI costa", value: fmt(coastMon.mndwi ?? ctx.mndwi) },
      { label: "dMNDWI", value: fmt(coastMon.dmndwi ?? ctx.dmndwi) },
      {
        label: "Hs max 7g",
        value: fmt(coastPred.wave_height_max_7d_m),
      },
      ...common,
    ];
  }
  return [
    {
      label: "CDI EDO",
      value:
        typeof cdi.cdi_code === "string" ? String(cdi.cdi_code) : fmt(cdi.cdi_class),
    },
    { label: "NDVI", value: fmt(ctx.ndvi) },
    { label: "Chl-a CMEMS", value: fmt(ctx.chl_a_mg_m3) },
    { label: "TWI max", value: fmt(twi.max ?? ctx.twi_max) },
    { label: "MNDWI costa", value: fmt(coastMon.mndwi ?? ctx.mndwi) },
    { label: "EGMS mm/anno", value: fmt(ctx.egms_velocity) },
    ...common,
  ];
}

/** Geolocated red-alert points (FIRMS, costa). DEM pits/TWI go to hydroOverlay. */
function collectHotspots(ctx: Record<string, unknown>, navId: string): MapHotspot[] {
  const out: MapHotspot[] = [];
  const want = (k: string) =>
    navId === "panoramica" ||
    navId === k ||
    (navId === "runoff" && (k === "runoff" || k === "ndwi")) ||
    (navId === "nbr" && k === "fire");

  const fire = (ctx.fire_hotspots || {}) as Record<string, unknown>;
  if (want("fire")) {
    for (const ev of (fire.events as Record<string, unknown>[]) || []) {
      if (!ev || typeof ev.lon !== "number" || typeof ev.lat !== "number") continue;
      out.push({
        lon: ev.lon,
        lat: ev.lat,
        label: "Incendio in corso (FIRMS)",
        why:
          ev.frp != null
            ? `FRP ${Number(ev.frp).toFixed(0)} MW`
            : "Hotspot FIRMS",
        kind: "fire",
      });
    }
  }

  const coast = (ctx.coast || ctx.coastal_erosion || {}) as Record<string, unknown>;
  const sp = (coast.sample_point || {}) as Record<string, unknown>;
  if (want("coast") && typeof sp.lon === "number" && typeof sp.lat === "number") {
    out.push({
      lon: sp.lon,
      lat: sp.lat,
      label: "Monitoraggio costa",
      why: "MNDWI / erosione (proxy)",
      kind: "coast",
    });
  }

  return out.slice(0, 80);
}

/** Flow lines + depressions for Deflusso (HTML drawTerr). Panoramica mostra solo le icone alert. */
function buildHydroOverlay(
  ctx: Record<string, unknown>,
  navId: string,
): HydroMapOverlay | null {
  if (navId !== "runoff") return null;

  const dem = (ctx.dem || {}) as Record<string, unknown>;
  const hydro = (dem.hydro || {}) as Record<string, unknown>;
  const runoff = (ctx.runoff || ctx.water_runoff || {}) as Record<string, unknown>;
  const mon = (runoff.monitoring || {}) as Record<string, unknown>;
  const pitsBlock = (mon.closed_depressions || {}) as Record<string, unknown>;

  const flowLinesRaw =
    (ctx.flow_lines as number[][][]) ||
    (mon.flow_lines as number[][][]) ||
    (dem.flow_lines as number[][][]) ||
    (hydro.flow_lines as number[][][]) ||
    [];
  const contoursRaw =
    (ctx.contours as HydroMapOverlay["contours"]) ||
    (mon.contours as HydroMapOverlay["contours"]) ||
    (dem.contours as HydroMapOverlay["contours"]) ||
    (hydro.contours as HydroMapOverlay["contours"]) ||
    [];
  const overlayPng =
    (ctx.hydro_overlay_png as string | null) ||
    (mon.hydro_overlay_png as string | null) ||
    (dem.hydro_overlay_png as string | null) ||
    (hydro.hydro_overlay_png as string | null) ||
    null;
  const overlayBounds =
    (ctx.hydro_overlay_bounds as number[][] | null) ||
    (mon.hydro_overlay_bounds as number[][] | null) ||
    (dem.hydro_overlay_bounds as number[][] | null) ||
    (hydro.hydro_overlay_bounds as number[][] | null) ||
    null;
  const pitsRaw =
    (pitsBlock.pits as Record<string, unknown>[]) ||
    (ctx.dem_pits as Record<string, unknown>[]) ||
    (hydro.dem_pits as Record<string, unknown>[]) ||
    [];
  const twiRaw =
    (mon.hotspots as Record<string, unknown>[]) ||
    (hydro.hotspots as Record<string, unknown>[]) ||
    [];

  const flowLines = Array.isArray(flowLinesRaw)
    ? flowLinesRaw.filter((ln) => Array.isArray(ln) && ln.length >= 2).slice(0, 200)
    : [];
  const contours = Array.isArray(contoursRaw)
    ? contoursRaw
        .filter((c) => c && Array.isArray(c.segments) && c.segments.length > 0)
        .slice(0, 120)
    : [];
  const pits = (Array.isArray(pitsRaw) ? pitsRaw : [])
    .filter(
      (p) =>
        p &&
        typeof p.lon === "number" &&
        typeof p.lat === "number" &&
        Number.isFinite(p.lon) &&
        Number.isFinite(p.lat),
    )
    .slice(0, 60)
    .map((p) => ({
      lon: p.lon as number,
      lat: p.lat as number,
      depth: p.depth != null ? Number(p.depth) : undefined,
      ha: p.ha != null ? Number(p.ha) : undefined,
      catchHa: p.catchHa != null ? Number(p.catchHa) : undefined,
      z: p.z != null ? Number(p.z) : null,
    }));
  const twiHotspots = (Array.isArray(twiRaw) ? twiRaw : [])
    .filter(
      (h) =>
        h &&
        typeof h.lon === "number" &&
        typeof h.lat === "number" &&
        Number.isFinite(h.lon) &&
        Number.isFinite(h.lat),
    )
    .slice(0, 12)
    .map((h) => ({
      lon: h.lon as number,
      lat: h.lat as number,
      twi: h.twi != null ? Number(h.twi) : undefined,
      hand_m: h.hand_m != null ? Number(h.hand_m) : null,
      flow_acc: h.flow_acc != null ? Number(h.flow_acc) : undefined,
      z: h.z != null ? Number(h.z) : null,
    }));

  if (
    !overlayPng &&
    !flowLines.length &&
    !contours.length &&
    !pits.length &&
    !twiHotspots.length
  ) {
    return null;
  }
  return {
    overlayPng,
    overlayBounds,
    flowLines,
    contours,
    pits,
    twiHotspots,
  };
}
