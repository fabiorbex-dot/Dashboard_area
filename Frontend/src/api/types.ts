export type Role = "admin" | "ente" | "privato" | "viewer";

export type ModuleInfo = { id: string; description: string };

export type Evidence = {
  id: string;
  module: string;
  level: "BASSA" | "MEDIA" | "ALTA" | string;
  lon: number;
  lat: number;
  summary: string;
  active: boolean;
};

/** Preview index descriptor from context_summary.map_layers (tipo: preview). */
export type MapLayerSpec = {
  item_id?: string | null;
  /** PC mosaic search id — full AOI / multi-MGRS tile coverage. */
  mosaic_search_id?: string | null;
  collection?: string;
  bbox?: number[];
  expression?: string;
  rescale?: string;
  colormap_name?: string;
  label?: string;
  tipo?: string;
  fonte?: string;
};

export type JobStatus = {
  id: string;
  status: string;
  aoi?: Record<string, unknown>;
  result?: {
    context_summary?: Record<string, unknown>;
    engine?: Record<string, unknown>;
    disclaimer?: string;
  };
  evidence?: Evidence[];
  report?: { available: boolean; sha256?: string | null; generated_at?: string | null };
  error?: string;
};

export type ReportLink = {
  job_id: string;
  download_path: string;
  expires_in_seconds: number;
  sha256?: string | null;
};
