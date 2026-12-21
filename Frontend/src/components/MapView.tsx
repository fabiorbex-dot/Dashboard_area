import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Evidence, MapLayerSpec } from "../api/types";
import { pcTileTemplate } from "../pcTiles";

export type MapHotspot = {
  lon: number;
  lat: number;
  label: string;
  why?: string;
  kind?: string;
};

/** DEM hydrology overlay (HTML drawTerr / drawCont): flow, pits, isoipse. */
export type HydroMapOverlay = {
  /** data:image/png;base64,… cyan flow + blue depressions (HTML pitUrl) */
  overlayPng?: string | null;
  /** Leaflet [[south,west],[north,east]] */
  overlayBounds?: number[][] | null;
  flowLines?: number[][][];
  /** Isoipse: elev + segments [[lon,lat],…] */
  contours?: Array<{
    elev: number;
    major?: boolean;
    segments: number[][][];
  }>;
  pits?: Array<{
    lon: number;
    lat: number;
    depth?: number;
    ha?: number;
    catchHa?: number;
    z?: number | null;
  }>;
  twiHotspots?: Array<{
    lon: number;
    lat: number;
    twi?: number;
    hand_m?: number | null;
    flow_acc?: number;
    z?: number | null;
  }>;
};

type Props = {
  evidence: Evidence[];
  hotspots?: MapHotspot[];
  /** When set (Deflusso), draw cyan flow lines + accumulation markers. */
  hydroOverlay?: HydroMapOverlay | null;
  aoiRing?: number[][] | null;
  /** All ISTAT exterior rings (MultiPolygon / isole). */
  aoiRings?: number[][][] | null;
  bbox?: number[] | null;
  mapLayers?: Record<string, MapLayerSpec> | null;
  overlayLayer?: string | null;
  /** Panoramica: icone HTML degli alert, senza raster degli indici. */
  alertIcons?: boolean;
  areaLabel?: string;
  viewLabel?: string;
  statusChip?: string;
  statusKind?: "ok" | "ld" | "er" | "";
  evidenceOn: boolean;
  onToggleEvidence: () => void;
  onPrint: () => void;
  printBusy?: boolean;
  printDisabled?: boolean;
};

const NARDO: [number, number] = [40.178, 18.03];

type ClipTilesOptions = L.TileLayerOptions & { rings?: number[][][] };

/** Tile layer that clips each tile to AOI rings (HTML ClipTiles). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const ClipTiles = L.TileLayer.extend({
  createTile(this: L.TileLayer, coords: L.Coords, done: L.DoneCallback) {
    const size = this.getTileSize();
    const canvas = document.createElement("canvas");
    canvas.width = size.x;
    canvas.height = size.y;
    const im = new Image();
    im.crossOrigin = "anonymous";
    const rings: number[][][] =
      ((this.options as ClipTilesOptions).rings as number[][][]) || [];
    const map = (this as unknown as { _map?: L.Map })._map;
    im.onload = () => {
      const ctx = canvas.getContext("2d");
      if (!ctx || !map) {
        done(undefined, canvas);
        return;
      }
      ctx.beginPath();
      rings.forEach((ring) => {
        ring.forEach((p, i) => {
          const lon = Number(p[0]);
          const lat = Number(p[1]);
          if (!Number.isFinite(lon) || !Number.isFinite(lat)) return;
          const pt = map.project(L.latLng(lat, lon), coords.z);
          const X = pt.x - coords.x * size.x;
          const Y = pt.y - coords.y * size.y;
          if (i === 0) ctx.moveTo(X, Y);
          else ctx.lineTo(X, Y);
        });
        ctx.closePath();
      });
      ctx.clip();
      ctx.drawImage(im, 0, 0, size.x, size.y);
      done(undefined, canvas);
    };
    im.onerror = () => done(undefined, canvas);
    im.src = this.getTileUrl(coords);
    return canvas;
  },
});

export function MapView({
  evidence,
  hotspots = [],
  hydroOverlay = null,
  aoiRing = null,
  aoiRings = null,
  mapLayers = null,
  overlayLayer = "ndvi",
  alertIcons = false,
  areaLabel = "Area: intero comune",
  viewLabel = "Panoramica",
  statusChip = "",
  statusKind = "",
  evidenceOn,
  onToggleEvidence,
  onPrint,
  printBusy = false,
  printDisabled = false,
}: Props) {
  const mapRef = useRef<L.Map | null>(null);
  const aoiLayerRef = useRef<L.FeatureGroup | null>(null);
  const indexLayerRef = useRef<L.Layer | null>(null);
  const hydroLayerRef = useRef<L.LayerGroup | null>(null);
  const hotLayerRef = useRef<L.LayerGroup | null>(null);
  const elRef = useRef<HTMLDivElement | null>(null);
  const [overlayNote, setOverlayNote] = useState<string>("");
  const [hydroNote, setHydroNote] = useState<string>("");

  const allRingsLonLat = useMemo(() => {
    const src =
      Array.isArray(aoiRings) && aoiRings.length
        ? aoiRings
        : aoiRing
          ? [aoiRing]
          : [];
    return src.map(normalizeRing).filter((r) => r.length >= 3);
  }, [aoiRing, aoiRings]);
  const ringLonLat = allRingsLonLat[0] || [];
  const ringLatLngGroups = useMemo(
    () =>
      allRingsLonLat.map((ring) =>
        ring.map(([lon, lat]) => [lat, lon] as L.LatLngExpression),
      ),
    [allRingsLonLat],
  );
  const layerSpec =
    overlayLayer && mapLayers && typeof mapLayers[overlayLayer] === "object"
      ? mapLayers[overlayLayer]
      : null;

  useEffect(() => {
    if (!elRef.current || mapRef.current) return;
    const map = L.map(elRef.current, { zoomControl: true }).setView(NARDO, 11);
    // Fixed stack (no LayerGroup.bringToFront: it crashes on divIcon markers).
    // basemap tilePane 200 < index 250 < hydro 450 < AOI 480 < markerPane 600 (pits + alerts).
    map.createPane("indexPane");
    const indexPane = map.getPane("indexPane");
    if (indexPane) indexPane.style.zIndex = "250";
    map.createPane("hydroPane");
    const hydroPane = map.getPane("hydroPane");
    if (hydroPane) {
      hydroPane.style.zIndex = "450";
      hydroPane.style.pointerEvents = "none";
    }
    map.createPane("aoiPane");
    const aoiPane = map.getPane("aoiPane");
    if (aoiPane) aoiPane.style.zIndex = "480";
    L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 19, attribution: "Esri World Imagery" },
    ).addTo(map);
    hydroLayerRef.current = L.layerGroup().addTo(map);
    hotLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      aoiLayerRef.current = null;
      indexLayerRef.current = null;
      hydroLayerRef.current = null;
      hotLayerRef.current = null;
    };
  }, []);

  // 1) Limite comunale/provinciale ISTAT (tutti gli anelli esterni)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (aoiLayerRef.current) {
      map.removeLayer(aoiLayerRef.current);
      aoiLayerRef.current = null;
    }
    if (!ringLatLngGroups.length) return;
    const group = L.featureGroup();
    ringLatLngGroups.forEach((latlngs) => {
      L.polygon(latlngs, {
        color: "#0f766e",
        weight: 3,
        dashArray: "6 4",
        fill: false,
        interactive: false,
        pane: "aoiPane",
      })
        .bindTooltip(areaLabel || "Limite ISTAT")
        .addTo(group);
    });
    group.addTo(map);
    aoiLayerRef.current = group;
    map.fitBounds(group.getBounds(), { padding: [30, 30], maxZoom: 13 });
  }, [ringLatLngGroups, areaLabel]);

  // 2) Indice PC in tile ritagliati sul ring (come HTML drawReal/ClipTiles)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (indexLayerRef.current) {
      map.removeLayer(indexLayerRef.current);
      indexLayerRef.current = null;
    }

    if (alertIcons) {
      setOverlayNote("");
      return;
    }
    if (!evidenceOn) {
      setOverlayNote("Colori dell'indice nascosti (mappa base).");
      return;
    }
    const hasScene = Boolean(layerSpec?.mosaic_search_id || layerSpec?.item_id);
    if (!layerSpec || !hasScene || !overlayLayer || allRingsLonLat.length < 1) {
      setOverlayNote(
        layerSpec && !hasScene
          ? "Indice: scena S2 non disponibile (offline / senza item STAC)."
          : allRingsLonLat.length < 1
            ? "In attesa del limite AOI per ritagliare l'indice."
            : "",
      );
      return;
    }

    const spec = layerSpec;
    const url = pcTileTemplate(spec);
    try {
      // ClipTiles is a Leaflet class extension (same pattern as HTML mockup).
      const LayerCtor = ClipTiles as unknown as new (
        u: string,
        o?: ClipTilesOptions,
      ) => L.TileLayer;
      const layer = new LayerCtor(url, {
        maxZoom: 18,
        opacity: 0.92,
        attribution: "Microsoft Planetary Computer",
        rings: allRingsLonLat,
        pane: "indexPane",
      });
      layer.addTo(map);
      indexLayerRef.current = layer;
      const label = spec.label || overlayLayer.toUpperCase();
      const coverage = spec.mosaic_search_id
        ? "mosaico multi-scena (AOI completa)"
        : "singola scena S2";
      setOverlayNote(
        `${label} · Screening (proxy/preview) · ${coverage} · ritaglio confine ISTAT · Planetary Computer`,
      );
    } catch {
      setOverlayNote("Impossibile caricare i tile dell'indice.");
    }
  }, [alertIcons, evidenceOn, layerSpec, overlayLayer, allRingsLonLat]);

  // 3) DEM hydrology: isoipse + overlay depressioni/deflusso (HTML drawCont/drawTerr)
  useEffect(() => {
    const layer = hydroLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    setHydroNote("");
    if (!evidenceOn || !hydroOverlay) return;

    let nContours = 0;
    let nLines = 0;
    const hasRaster = Boolean(
      hydroOverlay.overlayPng &&
        Array.isArray(hydroOverlay.overlayBounds) &&
        hydroOverlay.overlayBounds.length >= 2,
    );

    // Raster overlay first (cyan flow + blue pit fill), under vectors
    if (hasRaster) {
      const b = hydroOverlay.overlayBounds as number[][];
      const southWest = L.latLng(Number(b[0][0]), Number(b[0][1]));
      const northEast = L.latLng(Number(b[1][0]), Number(b[1][1]));
      L.imageOverlay(String(hydroOverlay.overlayPng), L.latLngBounds(southWest, northEast), {
        opacity: 0.9,
        interactive: false,
        pane: "hydroPane",
      }).addTo(layer);
    }

    // White isoipse (maestre più spesse + etichetta quota)
    const contours = Array.isArray(hydroOverlay.contours)
      ? hydroOverlay.contours
      : [];
    for (const c of contours) {
      if (!c || !Array.isArray(c.segments)) continue;
      const major = Boolean(c.major);
      const elev = Number(c.elev);
      const segsLatLng: L.LatLngExpression[][] = [];
      for (const seg of c.segments) {
        if (!Array.isArray(seg) || seg.length < 2) continue;
        const latlngs: L.LatLngExpression[] = [];
        for (const p of seg) {
          if (!Array.isArray(p) || p.length < 2) continue;
          const lon = Number(p[0]);
          const lat = Number(p[1]);
          if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
          latlngs.push([lat, lon]);
        }
        if (latlngs.length >= 2) segsLatLng.push(latlngs);
      }
      if (!segsLatLng.length) continue;
      nContours += 1;
      L.polyline(segsLatLng, {
        color: "#ffffff",
        weight: major ? 1.8 : 0.8,
        opacity: major ? 1 : 0.75,
        interactive: false,
        pane: "hydroPane",
      }).addTo(layer);
      if (major && Number.isFinite(elev) && segsLatLng[0]?.[0]) {
        const mid = segsLatLng[Math.floor(segsLatLng.length * 0.25)]?.[0];
        if (mid) {
          L.marker(mid, {
            interactive: false,
            keyboard: false,
            pane: "hydroPane",
            icon: L.divIcon({
              className: "ctl",
              html: `${elev} m`,
              iconSize: [34, 14],
            }),
          }).addTo(layer);
        }
      }
    }

    // Vector flow lines (fallback / reinforce raster)
    const lines = Array.isArray(hydroOverlay.flowLines)
      ? hydroOverlay.flowLines
      : [];
    if (!hasRaster) {
      for (const line of lines) {
        if (!Array.isArray(line) || line.length < 2) continue;
        const latlngs: L.LatLngExpression[] = [];
        for (const p of line) {
          if (!Array.isArray(p) || p.length < 2) continue;
          const lon = Number(p[0]);
          const lat = Number(p[1]);
          if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
          latlngs.push([lat, lon]);
        }
        if (latlngs.length < 2) continue;
        nLines += 1;
        L.polyline(latlngs, {
          color: "#06b6d4",
          weight: 2.2,
          opacity: 0.92,
          interactive: false,
          pane: "hydroPane",
        }).addTo(layer);
      }
    } else {
      nLines = lines.length;
    }

    const pits = Array.isArray(hydroOverlay.pits) ? hydroOverlay.pits : [];
    for (const pit of pits) {
      if (
        !pit ||
        typeof pit.lon !== "number" ||
        typeof pit.lat !== "number" ||
        !Number.isFinite(pit.lon) ||
        !Number.isFinite(pit.lat)
      ) {
        continue;
      }
      const depth = Number(pit.depth || 0);
      const catchHa = Number(pit.catchHa || 0);
      const ha = Number(pit.ha || 0);
      const tip =
        `Depressione del terreno: profondità ${depth.toFixed(1)} m` +
        (catchHa > 0 ? ` · bacino ~${catchHa.toFixed(0)} ha` : "") +
        (ha > 0 ? ` · area ${ha.toFixed(1)} ha` : "") +
        (pit.z != null ? ` · quota ${Number(pit.z).toFixed(0)} m` : "") +
        " (DEM Copernicus 30 m)";
      const m = L.circleMarker([pit.lat, pit.lon], {
        radius: 7 + Math.min(depth, 5),
        color: "#1e3a8a",
        weight: 2,
        fillColor: depth >= 3 ? "#1d4ed8" : "#3b82f6",
        fillOpacity: 0.75,
        pane: "markerPane",
      });
      m.bindTooltip(tip, { sticky: true, opacity: 0.95 });
      m.bindPopup(`<b>Accumulo / depressione</b><br/>${escapeHtml(tip)}`);
      layer.addLayer(m);
    }

    const twiPts = Array.isArray(hydroOverlay.twiHotspots)
      ? hydroOverlay.twiHotspots
      : [];
    for (const hs of twiPts) {
      if (
        !hs ||
        typeof hs.lon !== "number" ||
        typeof hs.lat !== "number" ||
        !Number.isFinite(hs.lon) ||
        !Number.isFinite(hs.lat)
      ) {
        continue;
      }
      const tip =
        `Hotspot TWI / deflusso` +
        (hs.twi != null ? `: TWI ${Number(hs.twi).toFixed(1)}` : "") +
        (hs.hand_m != null ? ` · HAND ${Number(hs.hand_m).toFixed(1)} m` : "") +
        (hs.flow_acc != null
          ? ` · accumulo ${Number(hs.flow_acc).toFixed(0)} celle`
          : "") +
        " (DEM)";
      const m = L.circleMarker([hs.lat, hs.lon], {
        radius: 6,
        color: "#0e7490",
        weight: 1.5,
        fillColor: "#22d3ee",
        fillOpacity: 0.7,
        pane: "markerPane",
      });
      m.bindTooltip(tip, { sticky: true, opacity: 0.95 });
      m.bindPopup(`<b>Deflusso concentrato</b><br/>${escapeHtml(tip)}`);
      layer.addLayer(m);
    }

    if (hasRaster || nContours || nLines || pits.length) {
      setHydroNote(
        `<br/><span style="color:#fff;text-shadow:0 0 2px #000">—</span> isoipse DEM` +
          (nContours ? ` (${nContours} livelli)` : "") +
          ` · <span style="color:#2563eb">■</span> depressioni ≥ 1 m (più scuro = più profonda)` +
          ` · <span style="color:#06b6d4">■</span> linee di deflusso concentrato (DEM Copernicus 30 m)` +
          (pits.length ? ` · ${pits.length} accumuli` : ""),
      );
    }
  }, [evidenceOn, hydroOverlay]);

  // 4) Alert / convergenze (cerchi rossi + fumetto al passaggio mouse)
  useEffect(() => {
    const layer = hotLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!evidenceOn) return;

    const fromEvidence = evidence
      .filter((ev) => ev.active)
      .map((ev) => ({
        lon: ev.lon,
        lat: ev.lat,
        label: `${ev.module} · ${ev.level}`,
        why: ev.summary,
        kind: ev.level,
        module: ev.module,
        level: ev.level,
      }));

    const fromHot = hotspots.map((h) => ({
      lon: h.lon,
      lat: h.lat,
      label: h.label,
      why: h.why || h.label,
      kind: h.kind || "hot",
      module: h.kind || "",
      level: "ALTA",
    }));

    const placed = spiderfy(alertIcons ? fromEvidence : [...fromEvidence, ...fromHot]);
    placed.forEach((p) => {
      const tipBody = p.why || p.label;
      const tip = `<b>${escapeHtml(p.label)}</b><br/>${escapeHtml(tipBody)}`;
      if (alertIcons) {
        const sym = panoSymbol(p.module || "", tipBody);
        if (!sym) return;
        const sz = sym.size;
        const marker = L.marker([p.lat, p.lon], {
          pane: "markerPane",
          icon: L.divIcon({
            className: "pico-wrap",
            html: `<div class="pico" style="width:${sz}px;height:${sz}px"><span class="halo"></span>${PANO_SVG[sym.key]}</div>`,
            iconSize: [sz, sz],
            iconAnchor: [sz / 2, sz / 2],
          }),
        });
        marker.bindTooltip(tip, { sticky: true, opacity: 0.95, direction: "top" });
        marker.bindPopup(tip);
        layer.addLayer(marker);
        return;
      }
      const high = p.level === "ALTA";
      const mid = p.level === "MEDIA";
      const marker = L.circleMarker([p.lat, p.lon], {
        radius: high ? 11 : mid ? 9 : 7,
        color: "#7f1d1d",
        weight: 2,
        fillColor: high ? "#ef4444" : mid ? "#f97316" : "#fbbf24",
        fillOpacity: 0.85,
        pane: "markerPane",
      });
      marker.bindTooltip(tip, { sticky: true, opacity: 0.95, direction: "top" });
      marker.bindPopup(tip);
      layer.addLayer(marker);
    });
  }, [alertIcons, evidence, evidenceOn, hotspots]);

  const alertCount =
    evidence.filter((e) => e.active).length + (evidenceOn && !alertIcons ? hotspots.length : 0);
  const legendAlerts = alertIcons
    ? panoLegendHtml(evidence, evidenceOn)
    : evidenceOn && alertCount
      ? `<br/><span style="color:#ef4444">●</span> cerchio rosso = alert / convergenza (${alertCount}) · passa il mouse per il dettaglio`
      : evidenceOn
        ? "<br/>Nessun alert rosso sul job corrente (restano depressioni/linee se DEM ok)"
        : "";

  return (
    <div className="card map-card" id="mapw">
      <div id="bar">
        <span className="chip t">{viewLabel}</span>
        {statusChip ? (
          <span className={`chip t ${statusKind}`}>{statusChip}</span>
        ) : null}
        <span className="chip t">{areaLabel}</span>
      </div>
      <div id="map" ref={elRef} />
      <div
        id="leg"
        dangerouslySetInnerHTML={{
          __html: `<b>${escapeHtml(viewLabel)}</b><br/>${
            alertIcons
              ? "Mappa base, senza colore degli indici."
              : overlayNote
                ? escapeHtml(overlayNote)
                : "In attesa di analisi per limite e indici."
          }${alertIcons ? "" : hydroNote}${legendAlerts}<br/><small>Non sostituisce piani di protezione civile.</small>`,
        }}
      />
      <button
        id="evb"
        type="button"
        className={evidenceOn ? "on" : ""}
        onClick={onToggleEvidence}
      >
        Evidenza indice: {evidenceOn ? "ON" : "OFF"}
      </button>
      <button
        id="prb"
        type="button"
        title="Genera il report PDF (mappa, layer, dati)"
        disabled={printDisabled || printBusy}
        onClick={onPrint}
      >
        {printBusy ? "…" : "print"}
      </button>
    </div>
  );
}

function normalizeRing(ring: number[][] | null | undefined): number[][] {
  if (!Array.isArray(ring) || ring.length < 3) return [];
  const out: number[][] = [];
  for (const p of ring) {
    if (!Array.isArray(p) || p.length < 2) continue;
    const lon = Number(p[0]);
    const lat = Number(p[1]);
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
    out.push([lon, lat]);
  }
  return out.length >= 3 ? out : [];
}

/** Offset coincident points so stacked alerts are all visible. */
function spiderfy<T extends { lon: number; lat: number }>(
  pts: T[],
): T[] {
  const groups = new Map<string, T[]>();
  for (const p of pts) {
    if (!Number.isFinite(p.lon) || !Number.isFinite(p.lat)) continue;
    const key = `${p.lon.toFixed(4)},${p.lat.toFixed(4)}`;
    const g = groups.get(key) || [];
    g.push(p);
    groups.set(key, g);
  }
  const out: T[] = [];
  for (const g of groups.values()) {
    if (g.length === 1) {
      out.push(g[0]);
      continue;
    }
    const n = g.length;
    const radiusDeg = 0.004 + Math.min(n, 12) * 0.0006;
    g.forEach((p, i) => {
      const ang = (2 * Math.PI * i) / n - Math.PI / 2;
      out.push({
        ...p,
        lon: p.lon + Math.cos(ang) * radiusDeg,
        lat: p.lat + Math.sin(ang) * radiusDeg * 0.75,
      });
    });
  }
  return out;
}

const dashes = (fill: string) =>
  `<svg viewBox="0 0 24 24" width="28" height="28"><rect x="3" y="5.5" width="18" height="5" rx="2.5" fill="${fill}" stroke="#064e3b" stroke-width="1.2"/><rect x="3" y="13.5" width="18" height="5" rx="2.5" fill="${fill}" stroke="#064e3b" stroke-width="1.2"/></svg>`;

/** Icone panoramica (HTML IC.*). */
const PANO_SVG = {
  flame:
    '<svg viewBox="0 0 24 24" width="28" height="28"><path d="M12 2c1 4-5 6-5 12a5 5 0 0 0 10 0c0-3-2-5-3-7-.5 2-1.500 3-2 3 .5-3 .5-5 0-8z" fill="#f97316" stroke="#7c2d12" stroke-width="1.200"/><path d="M12 13c1.500 1.500 2.500 2.500 2.500 4a2.500 2.500 0 0 1-5 0c0-1.500 1-2.500 2.500-4z" fill="#fde047"/></svg>',
  dot: "<i></i>",
  drops:
    '<svg viewBox="0 0 24 24" width="28" height="28"><path d="M8 3C8 3 2.500 10 2.500 14a5.500 5.500 0 0 0 11 0C13.500 10 8 3 8 3z" fill="#7dd3fc" stroke="#0369a1" stroke-width="1.200"/><path d="M17 8C17 8 12.500 13.500 12.500 16.500a4.500 4.500 0 0 0 9 0C21.500 13.500 17 8 17 8z" fill="#bae6fd" stroke="#0369a1" stroke-width="1.200"/></svg>',
  leaf: '<svg viewBox="0 0 24 24" width="28" height="28"><path d="M4 20C4 10 11 4 21 3C21 13 15 20 4 20Z" fill="#92400e" stroke="#451a03" stroke-width="1.200"/><path d="M5 19L16 8" stroke="#fcd9a8" stroke-width="1.300" fill="none"/></svg>',
  poly: '<svg viewBox="0 0 24 24" width="28" height="28"><path d="M4 7l9-3 7 6-3 9-10 1z" fill="#ef444433" stroke="#dc2626" stroke-width="2.200"/></svg>',
  chH: dashes("#22c55e"),
  chL: dashes("#7dd3fc"),
  ast: '<svg viewBox="0 0 24 24" width="28" height="28"><g stroke="#fff" stroke-width="5.500" stroke-linecap="round"><path d="M12 3v18M3 12h18M5.500 5.500l13 13M18.500 5.500l-13 13"/></g><g stroke="#dc2626" stroke-width="2.800" stroke-linecap="round"><path d="M12 3v18M3 12h18M5.500 5.500l13 13M18.500 5.500l-13 13"/></g></svg>',
} as const;

type PanoKey = keyof typeof PANO_SVG;

const PANO_ROWS: [PanoKey, string][] = [
  ["flame", "incendio in corso"],
  ["dot", "area incendiata"],
  ["drops", "accumulo d'acqua"],
  ["leaf", "vegetazione secca"],
  ["poly", "movimento del suolo"],
  ["chH", "clorofilla alta"],
  ["chL", "clorofilla bassa"],
  ["ast", "erosione costiera"],
];

function panoSymbol(module: string, summary: string): { key: PanoKey; size: number } | null {
  switch (module) {
    case "fire":
      return { key: "flame", size: 28 };
    case "nbr":
      return { key: "dot", size: 14 };
    case "ndwi":
    case "runoff":
    case "meteo_history":
      return { key: "drops", size: 28 };
    case "ndvi":
    case "ndvi_delta":
    case "vci":
    case "cdi":
      return { key: "leaf", size: 28 };
    case "egms":
      return { key: "poly", size: 28 };
    case "chl":
      return /bass/i.test(summary) ? { key: "chL", size: 28 } : { key: "chH", size: 28 };
    case "coast":
      return { key: "ast", size: 24 };
    default:
      return null;
  }
}

function panoLegendHtml(evidence: Evidence[], on: boolean): string {
  if (!on) return "<br/>Alert nascosti.";
  const counts: Partial<Record<PanoKey, number>> = {};
  for (const e of evidence) {
    if (!e.active) continue;
    const sym = panoSymbol(e.module, e.summary);
    if (!sym) continue;
    counts[sym.key] = (counts[sym.key] || 0) + 1;
  }
  const shown = PANO_ROWS.filter(([k]) => counts[k]);
  const body = shown.length
    ? shown
        .map(([k, label]) => `<span class="lgi">${PANO_SVG[k]}</span> ${label}: ${counts[k]}`)
        .join("<br/>")
    : "Nessun alert sulle bande.";
  return `<br/><b>Solo alert</b><br/>${body}<br/><span class="halo leg-halo"></span> alone rosso = alert attivo`;
}

function escapeHtml(s: string): string {
  return s
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
