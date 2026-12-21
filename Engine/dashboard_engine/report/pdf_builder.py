"""Trusted-template PDF builder — no user HTML, plain escaped text only."""

from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def build_screening_pdf(payload: dict[str, Any]) -> bytes:
    """Render a screening report PDF from a validated job payload.

    Expected keys: job_id, tenant_id, generated_at, aoi, result (evidence,
    context_summary, disclaimer), sources_note.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
        title=_safe(payload.get("title") or "Report territoriale predittivo"),
        author="Dashboard Area Comunale",
    )
    styles = _styles()
    story: list[Any] = []

    result_early = payload.get("result") or {}
    ctx_early = result_early.get("context_summary") or {}
    badge = _safe(ctx_early.get("data_maturity_badge") or "Screening (proxy)")

    story.append(Paragraph("Dashboard Area Comunale", styles["brand"]))
    story.append(Paragraph("Report predittivo di screening territoriale", styles["h1"]))
    story.append(Paragraph(f"Maturità dati: <b>{badge}</b>", styles["body"]))
    story.append(Spacer(1, 0.3 * cm))

    meta = [
        ["Job ID", _safe(payload.get("job_id"))],
        ["Tenant", _safe(payload.get("tenant_id"))],
        ["Generato", _safe(payload.get("generated_at"))],
        ["Dati live", "sì" if payload.get("live") else "no (fallback/offline)"],
        ["Badge maturità", badge],
    ]
    story.append(_table(meta, col_widths=[4 * cm, 12 * cm]))
    story.append(Spacer(1, 0.5 * cm))

    result = payload.get("result") or {}
    ctx = result.get("context_summary") or {}
    story.append(Paragraph("1. Contesto analitico", styles["h2"]))
    story.append(
        Paragraph(
            "Valori elaborati dal software a partire dalle fonti collegate "
            "(Open-Meteo, Planetary Computer Sentinel-2 / COP DEM). "
            "Indici EO da preview a bassa risoluzione: screening, non certificazione. "
            "Hotspot = NASA FIRMS ufficiale; KBDI/Fosberg = screening (non FWI EFFIS/CEMS). "
            "Erosione costiera = MNDWI CoastSat-like (preview) × mare mosso Open-Meteo. "
            "Deflusso/accumuli = TWI/HAND/flow/depressioni DEM × SCS-CN (ERA5/OM).",
            styles["body"],
        )
    )
    story.append(Spacer(1, 0.2 * cm))
    ctx_rows = [
        ["Campo", "Valore"],
        ["Lon / Lat", f"{_fmt(ctx.get('lon'))} / {_fmt(ctx.get('lat'))}"],
        ["Area AOI (km²)", _fmt(ctx.get("area_km2"))],
        ["T max (°C)", _fmt(ctx.get("tmax_c"))],
        ["Pioggia (mm)", _fmt(ctx.get("rain_mm"))],
        ["Vento (km/h)", _fmt(ctx.get("wind_kmh"))],
        ["CDI EDO (ufficiale)", _safe(_cdi_label(ctx))],
        ["NDVI monitoraggio (proxy/preview)", _fmt(ctx.get("ndvi"))],
        ["dNDVI (proxy)", _fmt(ctx.get("ndvi_delta"))],
        ["NDVI z-score (proxy)", _fmt(ctx.get("ndvi_zscore"))],
        ["VCI (proxy)", _fmt(ctx.get("vci"))],
        ["NDWI (proxy/preview)", _fmt(ctx.get("ndwi"))],
        ["NBR (proxy/preview)", _fmt(ctx.get("nbr"))],
        ["Chl-a CMEMS monitoraggio (mg/m³)", _fmt(ctx.get("chl_a_mg_m3"))],
        ["Chl-a Med BGC forecast (mg/m³)", _fmt(ctx.get("chl_a_forecast_mg_m3"))],
        ["Incendi in corso FIRMS (ufficiale)", _safe(_fire_proxy_label(ctx))],
        ["KBDI / Fosberg (proxy)", _safe(_fire_weather_label(ctx))],
        ["Aree incendiate EFFIS (ufficiale)", _safe(_burn_effis_label(ctx))],
        ["EGMS vel. media (mm/anno)", _fmt(ctx.get("egms_velocity"))],
        ["Spostamento terreno (EGMS×pioggia)", _safe(_ground_motion_label(ctx))],
        ["Erosione costiera (MNDWI×mare)", _safe(_coast_label(ctx))],
        ["MNDWI / dMNDWI (proxy/preview)", _safe(_mndwi_label(ctx))],
        ["Hs max 7g Open-Meteo (m)", _fmt(_coast_wave_max(ctx))],
        ["Deflusso/accumuli (TWI×SCS-CN)", _safe(_runoff_label(ctx))],
        ["TWI max / HAND min (m)", _safe(_twi_hand_label(ctx))],
        ["SCS-CN Q (mm)", _fmt(_scs_runoff_mm(ctx))],
        ["Pioggia ERA5 recente 7g (mm)", _fmt(_era5_rain_7d(ctx))],
        ["Quota media DEM (proxy/preview, m)", _fmt(ctx.get("elevation_mean_m_approx"))],
        ["Isoipse suggerite (m)", _safe(ctx.get("isoipse_m_suggested"))],
        ["Fonti", _safe(_sources_line(ctx.get("sources") or {}))],
    ]
    story.append(_table(ctx_rows, header=True, col_widths=[6 * cm, 10 * cm]))
    story.append(Spacer(1, 0.35 * cm))
    prov = ctx.get("layers_provenance") or []
    if prov:
        story.append(Paragraph("Provenienza layer", styles["h2"]))
        prov_rows = [["Layer", "Tipo", "Fonte", "CRS", "Unità"]]
        for row in prov:
            prov_rows.append(
                [
                    _safe(row.get("layer")),
                    _safe(row.get("tipo")),
                    _safe(row.get("fonte")),
                    _safe(row.get("crs")),
                    _safe(row.get("unita")),
                ]
            )
        story.append(
            _table(
                prov_rows,
                header=True,
                col_widths=[3.8 * cm, 1.8 * cm, 5.2 * cm, 2.4 * cm, 2.8 * cm],
            )
        )
    story.extend(_meteo_story(ctx, styles))
    story.append(Spacer(1, 0.45 * cm))

    story.append(Paragraph("2. Evidenze predittive", styles["h2"]))
    evidence = result.get("evidence") or []
    if not evidence:
        story.append(
            Paragraph(
                "Nessuna evidenza sopra soglia per le regole di screening attuali.",
                styles["body"],
            )
        )
    else:
        ev_rows = [["ID", "Modulo", "Livello", "Lon", "Lat", "Sintesi"]]
        for e in evidence:
            ev_rows.append(
                [
                    _safe(e.get("id")),
                    _safe(e.get("module")),
                    _safe(e.get("level")),
                    _fmt(e.get("lon")),
                    _fmt(e.get("lat")),
                    _safe(e.get("summary")),
                ]
            )
        story.append(
            _table(
                ev_rows,
                header=True,
                col_widths=[1.6 * cm, 2.2 * cm, 1.8 * cm, 2 * cm, 2 * cm, 6.4 * cm],
            )
        )
    story.append(Spacer(1, 0.45 * cm))

    errors = ctx.get("partial_errors") or []
    story.append(Paragraph("3. Completezza fonti", styles["h2"]))
    if errors:
        err_rows = [["Connettore", "Errore"]]
        for err in errors:
            err_rows.append([_safe(err.get("connector")), _safe(err.get("error"))])
        story.append(_table(err_rows, header=True, col_widths=[5 * cm, 11 * cm]))
    else:
        story.append(
            Paragraph(
                "Nessun errore parziale registrato sui connettori di questo job.",
                styles["body"],
            )
        )
    story.append(Spacer(1, 0.45 * cm))

    story.append(Paragraph("4. Disclaimer", styles["h2"]))
    disclaimer = result.get("disclaimer") or (
        "Screening predittivo: non sostituisce piani di protezione civile "
        "né perizie certificate."
    )
    story.append(Paragraph(_safe(disclaimer), styles["body"]))
    story.append(Spacer(1, 0.6 * cm))
    story.append(
        Paragraph(
            "Perimetro connettori: ISTAT catalog/cache, Open-Meteo (forecast/archive/marine), "
            "EDO/CEMS CDI ufficiale (SPI×SMA×FAPAR), CMEMS Chl-a ufficiale "
            "(Ocean Colour L3/L4 + Med MFC BGC forecast), Planetary Computer "
            "(S2 NDVI/dNDVI/VCI/z-score preview, NDWI/NBR, S1 SAR), NASA FIRMS, "
            "KBDI/Fosberg proxy≠FWI, "
            "EFFIS Burnt Areas, COP DEM preview (+ Tinitaly file se analysis-ready), "
            "EGMS×ERA5/Open-Meteo se CSV EGMS caricato, OSM. "
            "Preview PNG non entrano in analitiche ufficiali; FWI solo se EFFIS/CEMS ufficiale.",
            styles["small"],
        )
    )

    doc.build(story)
    return buffer.getvalue()


def _meteo_story(ctx: dict[str, Any], styles: dict[str, ParagraphStyle]) -> list[Any]:
    """Forecast table and year-to-date highlights, same fields as the HTML panel."""
    panel = ctx.get("meteo_panel") if isinstance(ctx.get("meteo_panel"), dict) else None
    if not panel:
        return []
    story: list[Any] = [Paragraph("Meteo · previsioni e storico da inizio anno", styles["h2"])]
    story.append(
        Paragraph(
            "Open-Meteo (REALE). Previsioni giornaliere usate insieme agli indici; "
            "lo storico parte dal 1° gennaio. Screening, non bollettino ufficiale.",
            styles["body"],
        )
    )
    today = str(panel.get("today") or "")
    days = panel.get("days") if isinstance(panel.get("days"), list) else []
    forecast = [d for d in days if isinstance(d, dict) and str(d.get("t") or "") >= today][:8]
    if forecast:
        rows = [["Data", "Tmin", "Tmax", "Pioggia mm", "Vento km/h", "Umidità %", "Sole h"]]
        for d in forecast:
            sun = d.get("sunshine_duration")
            sun_h = None if sun is None else round(float(sun) / 3600, 1)
            rows.append(
                [
                    _safe(str(d.get("t") or "")[5:]),
                    _wx(d.get("temperature_2m_min")),
                    _wx(d.get("temperature_2m_max")),
                    _wx(d.get("precipitation_sum"), 1),
                    _wx(d.get("wind_speed_10m_max")),
                    _wx(d.get("relative_humidity_2m_mean")),
                    _wx(sun_h, 1),
                ]
            )
        story.append(
            _table(
                rows,
                header=True,
                col_widths=[2.2 * cm, 1.8 * cm, 1.8 * cm, 2.4 * cm, 2.6 * cm, 2.4 * cm, 2.8 * cm],
            )
        )
        story.append(Spacer(1, 0.25 * cm))
    hi = panel.get("highlights") if isinstance(panel.get("highlights"), dict) else {}
    if hi:
        story.append(Paragraph("Eventi salienti da inizio anno", styles["h2"]))
        hi_rows = [
            ["Giorno più caldo", _hi_temp(hi.get("hottest"))],
            ["Giorno più freddo (min)", _hi_temp(hi.get("coldest"))],
            ["Giorni con Tmax ≥ 35 °C", _safe(hi.get("hot_days_35c"))],
            ["Giorno più piovoso", _hi_rain(hi.get("wettest"))],
            [
                "Pioggia totale / giorni piovosi",
                f"{_safe(hi.get('rain_total_mm'))} mm / {_safe(hi.get('rainy_days'))}",
            ],
            [
                "Periodo secco più lungo",
                f"{_safe(hi.get('dry_spell_days'))} giorni (fino al {_dm(hi.get('dry_spell_end'))})",
            ],
            ["Raffica massima", _hi_gust(hi.get("max_gust"))],
            ["Giorni con raffiche ≥ 60 km/h", _safe(hi.get("gust_days_60"))],
        ]
        story.append(_table(hi_rows, col_widths=[7 * cm, 9 * cm]))
    return story


def _wx(value: Any, digits: int = 0) -> str:
    if value is None:
        return "n/d"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "n/d"
    return f"{n:.{digits}f}"


def _dm(value: Any) -> str:
    text = "" if value is None else str(value)
    if len(text) >= 10 and text[4] == "-":
        return f"{text[8:10]}/{text[5:7]}"
    return "n/d"


def _cardinal(deg: Any) -> str:
    try:
        n = float(deg)
    except (TypeError, ValueError):
        return ""
    names = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
    return names[round(n / 45) % 8]


def _hi_temp(row: Any) -> str:
    if not isinstance(row, dict) or row.get("c") is None:
        return "n/d"
    return f"{_wx(row.get('c'), 1)} °C · {_dm(row.get('t'))}"


def _hi_rain(row: Any) -> str:
    if not isinstance(row, dict) or row.get("mm") is None:
        return "n/d"
    return f"{_wx(row.get('mm'), 1)} mm · {_dm(row.get('t'))}"


def _hi_gust(row: Any) -> str:
    if not isinstance(row, dict) or row.get("kmh") is None:
        return "n/d"
    card = _cardinal(row.get("dir"))
    extra = f" {card}" if card else ""
    return f"{_wx(row.get('kmh'))} km/h{extra} · {_dm(row.get('t'))}"


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "brand": ParagraphStyle(
            "brand",
            parent=base["Normal"],
            fontSize=11,
            textColor=colors.HexColor("#0f766e"),
            alignment=TA_LEFT,
            spaceAfter=2,
        ),
        "h1": ParagraphStyle(
            "h1",
            parent=base["Heading1"],
            fontSize=16,
            textColor=colors.HexColor("#12302d"),
            spaceAfter=8,
            alignment=TA_CENTER,
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=base["Heading2"],
            fontSize=12,
            textColor=colors.HexColor("#0e7490"),
            spaceBefore=4,
            spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "body",
            parent=base["Normal"],
            fontSize=9,
            leading=12,
            alignment=TA_JUSTIFY,
        ),
        "small": ParagraphStyle(
            "small",
            parent=base["Normal"],
            fontSize=8,
            textColor=colors.HexColor("#5b7572"),
            leading=10,
        ),
    }


def _table(
    rows: list[list[str]],
    *,
    header: bool = False,
    col_widths: list[float] | None = None,
) -> Table:
    # Wrap long cells as Paragraphs for word wrap without HTML injection
    wrapped: list[list[Any]] = []
    cell_style = ParagraphStyle(
        "cell",
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#12302d"),
    )
    for r_i, row in enumerate(rows):
        wrapped.append([Paragraph(_safe(c), cell_style) for c in row])
        if header and r_i == 0:
            for p in wrapped[0]:
                p.style = ParagraphStyle(
                    "cellh",
                    fontSize=8,
                    leading=10,
                    textColor=colors.white,
                    fontName="Helvetica-Bold",
                )

    table = Table(wrapped, colWidths=col_widths, repeatRows=1 if header else 0)
    style_cmds: list[tuple] = [
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d5e4e1")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style_cmds.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")))
    table.setStyle(TableStyle(style_cmds))
    return table


def _safe(value: Any) -> str:
    text = "" if value is None else str(value)
    text = _CTRL.sub("", text)
    # ReportLab Paragraph uses a small XML subset — escape manually
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _fmt(value: Any) -> str:
    if value is None:
        return "n/d"
    if isinstance(value, float):
        return f"{value:.4g}"
    return _safe(value)


def _sources_line(sources: dict[str, Any]) -> str:
    if not sources:
        return "n/d"
    return ", ".join(f"{k}={v}" for k, v in sources.items())


def _fire_proxy_label(ctx: dict[str, Any]) -> str:
    fire = ctx.get("fire_hotspots") or {}
    if not isinstance(fire, dict):
        return "n/d"
    src = str(fire.get("source") or "")
    if fire.get("hotspot_signal"):
        n = fire.get("count") or 0
        frp = fire.get("frp_sum_mw")
        return f"{n} hotspot · FRP {frp if frp is not None else 'n/d'} MW ({src})"
    return f"assente ({src or 'n/d'})"


def _fire_weather_label(ctx: dict[str, Any]) -> str:
    wx = ctx.get("fire_weather") or {}
    if not isinstance(wx, dict) or not wx:
        return "n/d"
    return (
        f"KBDI={_fmt(wx.get('kbdi'))} · FFWI={_fmt(wx.get('ffwi'))} · "
        f"mFFWI={_fmt(wx.get('mffwi'))} · {wx.get('danger_level') or 'n/d'}"
    )


def _burn_effis_label(ctx: dict[str, Any]) -> str:
    burn = ctx.get("burn") or {}
    if not isinstance(burn, dict):
        return "n/d"
    src = str(burn.get("source") or "")
    if not src.startswith("effis"):
        return _safe(burn.get("source") or "n/d")
    n = burn.get("count")
    ha = burn.get("area_ha_sum")
    return f"{n or 0} perimetri · {ha if ha is not None else 'n/d'} ha ({src})"


def _cdi_label(ctx: dict[str, Any]) -> str:
    cdi = ctx.get("cdi") or {}
    if not isinstance(cdi, dict):
        return "n/d"
    src = str(cdi.get("source") or "")
    if not src.startswith("edo"):
        return _safe(cdi.get("source") or "n/d")
    code = cdi.get("cdi_code") or cdi.get("cdi_class")
    label = cdi.get("cdi_label") or ""
    return f"{code} — {label} ({src})".strip(" —")


def _ground_motion_label(ctx: dict[str, Any]) -> str:
    gm = ctx.get("ground_motion") or {}
    if not isinstance(gm, dict) or not gm:
        return "n/d"
    mon = gm.get("monitoring") if isinstance(gm.get("monitoring"), dict) else {}
    pred = gm.get("predictive") if isinstance(gm.get("predictive"), dict) else {}
    return (
        f"sev={gm.get('severity')} · mon={'si' if mon.get('active') else 'no'} · "
        f"pred={'si' if pred.get('active') else 'no'}"
    )


def _coast_payload(ctx: dict[str, Any]) -> dict[str, Any]:
    coast = ctx.get("coast") if isinstance(ctx.get("coast"), dict) else {}
    if coast:
        return coast
    coast = ctx.get("coastal_erosion") if isinstance(ctx.get("coastal_erosion"), dict) else {}
    return coast if isinstance(coast, dict) else {}


def _coast_label(ctx: dict[str, Any]) -> str:
    coast = _coast_payload(ctx)
    if not coast:
        return "n/d"
    corr = coast.get("correlation") if isinstance(coast.get("correlation"), dict) else {}
    return (
        f"sev={corr.get('severity')} · mon={'si' if corr.get('monitoring_active') else 'no'} · "
        f"pred={'si' if corr.get('predictive_active') else 'no'}"
    )


def _mndwi_label(ctx: dict[str, Any]) -> str:
    coast = _coast_payload(ctx)
    mon = coast.get("monitoring") if isinstance(coast.get("monitoring"), dict) else {}
    mndwi = mon.get("mndwi", ctx.get("mndwi"))
    dmndwi = mon.get("dmndwi", ctx.get("dmndwi"))
    if mndwi is None and dmndwi is None:
        return "n/d"
    return f"MNDWI={_fmt(mndwi)} · dMNDWI={_fmt(dmndwi)}"


def _coast_wave_max(ctx: dict[str, Any]) -> Any:
    coast = _coast_payload(ctx)
    pred = coast.get("predictive") if isinstance(coast.get("predictive"), dict) else {}
    if pred.get("wave_height_max_7d_m") is not None:
        return pred.get("wave_height_max_7d_m")
    marine = ctx.get("marine") if isinstance(ctx.get("marine"), dict) else {}
    return marine.get("wave_height_max_m")


def _runoff_payload(ctx: dict[str, Any]) -> dict[str, Any]:
    runoff = ctx.get("runoff") if isinstance(ctx.get("runoff"), dict) else {}
    if runoff:
        return runoff
    runoff = ctx.get("water_runoff") if isinstance(ctx.get("water_runoff"), dict) else {}
    return runoff if isinstance(runoff, dict) else {}


def _runoff_label(ctx: dict[str, Any]) -> str:
    runoff = _runoff_payload(ctx)
    if not runoff:
        return "n/d"
    corr = runoff.get("correlation") if isinstance(runoff.get("correlation"), dict) else {}
    return (
        f"sev={corr.get('severity')} · mon={'si' if corr.get('monitoring_active') else 'no'} · "
        f"pred={'si' if corr.get('predictive_active') else 'no'}"
    )


def _twi_hand_label(ctx: dict[str, Any]) -> str:
    runoff = _runoff_payload(ctx)
    mon = runoff.get("monitoring") if isinstance(runoff.get("monitoring"), dict) else {}
    twi = mon.get("twi") if isinstance(mon.get("twi"), dict) else {}
    hand = mon.get("hand") if isinstance(mon.get("hand"), dict) else {}
    twi_v = twi.get("max", ctx.get("twi_max"))
    hand_v = hand.get("min_m", ctx.get("hand_min_m"))
    if twi_v is None and hand_v is None:
        return "n/d"
    return f"TWI={_fmt(twi_v)} · HAND={_fmt(hand_v)}"


def _scs_runoff_mm(ctx: dict[str, Any]) -> Any:
    if ctx.get("scs_runoff_mm") is not None:
        return ctx.get("scs_runoff_mm")
    runoff = _runoff_payload(ctx)
    pred = runoff.get("predictive") if isinstance(runoff.get("predictive"), dict) else {}
    return pred.get("runoff_mm")


def _era5_rain_7d(ctx: dict[str, Any]) -> Any:
    hydro = ctx.get("era5_hydro") if isinstance(ctx.get("era5_hydro"), dict) else {}
    rain = hydro.get("rain") if isinstance(hydro.get("rain"), dict) else {}
    return rain.get("recent_7d_mm")


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()
