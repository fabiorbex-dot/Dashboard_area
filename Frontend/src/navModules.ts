/** Sidebar groups aligned to HTML mockup, mapped to engine module ids. */

export type NavItem = {
  id: string;
  label: string;
  src: string;
  /** Engine modules to focus; null = panoramica (all) */
  modules: string[] | null;
};

export type NavGroup = {
  title: string;
  items: NavItem[];
};

export const NAV_GROUPS: NavGroup[] = [
  {
    title: "",
    items: [
      {
        id: "panoramica",
        label: "Panoramica",
        src: "tutti gli alert · screening",
        modules: null,
      },
    ],
  },
  {
    title: "EMERGENZE",
    items: [
      {
        id: "fire",
        label: "Incendi in corso",
        src: "FIRMS + KBDI/Fosberg",
        modules: ["fire"],
      },
      {
        id: "nbr",
        label: "Area incendiata",
        src: "EFFIS BA · NBR S2",
        modules: ["nbr"],
      },
      {
        id: "runoff",
        label: "Deflusso e accumuli",
        src: "TWI/HAND/flow · SCS-CN",
        modules: ["runoff", "ndwi"],
      },
    ],
  },
  {
    title: "VEGETAZIONE",
    items: [
      {
        id: "ndvi",
        label: "Vegetazione · NDVI",
        src: "S2 NDVI / VCI / dNDVI",
        modules: ["ndvi", "ndvi_delta", "vci"],
      },
      {
        id: "cdi",
        label: "Siccità · CDI",
        src: "EDO/CEMS ufficiale",
        modules: ["cdi"],
      },
    ],
  },
  {
    title: "RADAR · TERRENO",
    items: [
      {
        id: "egms",
        label: "Spostamento terreno",
        src: "EGMS × ERA5/OM",
        modules: ["egms"],
      },
    ],
  },
  {
    title: "ACQUE COSTIERE",
    items: [
      {
        id: "chl",
        label: "Clorofilla acque",
        src: "CMEMS Chl-a",
        modules: ["chl"],
      },
      {
        id: "coast",
        label: "Erosione costiera",
        src: "MNDWI CoastSat-like × mare",
        modules: ["coast"],
      },
    ],
  },
];

export function findNavItem(id: string): NavItem {
  for (const g of NAV_GROUPS) {
    const hit = g.items.find((x) => x.id === id);
    if (hit) return hit;
  }
  return NAV_GROUPS[0].items[0];
}

/** Map sidebar view → backend map-overlay layer key (preview PNG). */
export function overlayLayerForNav(navId: string): string | null {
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
    case "panoramica":
      return null;
    case "ndvi":
    case "cdi":
    case "chl":
    default:
      return "ndvi";
  }
}
