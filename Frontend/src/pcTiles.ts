import type { MapLayerSpec } from "./api/types";

const PC = "https://planetarycomputer.microsoft.com/api";

/** Build Planetary Computer tile URL template for a map layer spec. */
export function pcTileTemplate(spec: MapLayerSpec): string {
  const expr = encodeURIComponent(spec.expression || "");
  const rescale = spec.rescale || "0,1";
  const cmap = encodeURIComponent(spec.colormap_name || "viridis");
  const render =
    `assets=B02&asset_as_band=true&expression=${expr}` +
    `&rescale=${rescale}&colormap_name=${cmap}&format=png`;
  // Mosaic search covers the full AOI (multi-MGRS); single item is fallback.
  if (spec.mosaic_search_id) {
    const sid = encodeURIComponent(String(spec.mosaic_search_id));
    return `${PC}/data/v1/mosaic/${sid}/tiles/WebMercatorQuad/{z}/{x}/{y}@1x?${render}`;
  }
  const coll = encodeURIComponent(spec.collection || "sentinel-2-l2a");
  const item = encodeURIComponent(String(spec.item_id || ""));
  return (
    `${PC}/data/v1/item/tiles/WebMercatorQuad/{z}/{x}/{y}@1x` +
    `?collection=${coll}&item=${item}&${render}`
  );
}
