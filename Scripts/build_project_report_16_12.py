"""Slide PDF: stato del progetto Dashboard Area Comunale al 18 dicembre 2026.

Output: C:\\Workspace\\Report progetto 16_12.pdf
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.colors import Color, white
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

OUT = Path(r"C:\Workspace\Report progetto 16_12.pdf")
ASSETS = Path(__file__).resolve().parent / "report_assets"
W, H = 960.0, 540.0

TEAL = Color(15 / 255, 118 / 255, 110 / 255)
INK = Color(18 / 255, 48 / 255, 45 / 255)
MUTED = Color(91 / 255, 117 / 255, 114 / 255)
LINE = Color(213 / 255, 228 / 255, 225 / 255)
CARD = Color(247 / 255, 251 / 255, 250 / 255)
CODE_BG = Color(236 / 255, 244 / 255, 242 / 255)
AMBER = Color(146 / 255, 64 / 255, 14 / 255)
RED = Color(153 / 255, 27 / 255, 27 / 255)


def _fonts() -> None:
    pdfmetrics.registerFont(TTFont("Segoe", r"C:\Windows\Fonts\segoeui.ttf"))
    pdfmetrics.registerFont(TTFont("SegoeBold", r"C:\Windows\Fonts\segoeuib.ttf"))
    pdfmetrics.registerFont(TTFont("Consolas", r"C:\Windows\Fonts\consola.ttf"))


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = word if not cur else f"{cur} {word}"
        if pdfmetrics.stringWidth(trial, font, size) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def _mix(a: Color, b: Color, t: float) -> Color:
    return Color(a.red + (b.red - a.red) * t, a.green + (b.green - a.green) * t, a.blue + (b.blue - a.blue) * t)


def _ramp(name: str, t: float) -> Color:
    t = min(1.0, max(0.0, t))
    if name == "ndwi":
        dry, mid, wet = Color(0.62, 0.32, 0.22), Color(0.96, 0.95, 0.90), Color(0.12, 0.35, 0.70)
    elif name == "heat":
        dry, mid, wet = Color(0.98, 0.90, 0.45), Color(0.90, 0.45, 0.12), Color(0.70, 0.12, 0.10)
    elif name == "chl":
        dry, mid, wet = Color(0.93, 0.95, 0.78), Color(0.45, 0.72, 0.28), Color(0.05, 0.35, 0.18)
    elif name == "egms":
        dry, mid, wet = Color(0.70, 0.15, 0.12), Color(0.92, 0.92, 0.90), Color(0.15, 0.35, 0.62)
    else:
        dry, mid, wet = Color(0.75, 0.18, 0.14), Color(0.95, 0.82, 0.22), Color(0.12, 0.52, 0.28)
    if t < 0.5:
        return _mix(dry, mid, t / 0.5)
    return _mix(mid, wet, (t - 0.5) / 0.5)


class Deck:
    def __init__(self, path: Path, total: int) -> None:
        self.c = canvas.Canvas(str(path), pagesize=(W, H))
        self.c.setTitle("Report progetto 16_12")
        self.c.setAuthor("Dashboard Area Comunale")
        self.page = 0
        self.total = total
        self.need_break = False

    def new(self, kicker: str, title: str) -> float:
        if self.need_break:
            self.c.showPage()
        self.need_break = True
        self.page += 1
        c = self.c
        c.setFillColor(Color(244 / 255, 247 / 255, 246 / 255))
        c.rect(0, 0, W, H, fill=1, stroke=0)
        c.setFillColor(TEAL)
        c.rect(0, H - 36, W, 36, fill=1, stroke=0)
        c.setFillColor(white)
        c.setFont("Segoe", 9)
        c.drawString(28, H - 23, "Dashboard Area Comunale  ·  Report progetto")
        c.drawRightString(W - 28, H - 23, f"{self.page}  /  {self.total}")
        c.setFillColor(TEAL)
        c.setFont("Segoe", 9)
        c.drawString(28, H - 58, kicker.upper())
        c.setFillColor(INK)
        c.setFont("SegoeBold", 20)
        c.drawString(28, H - 84, title)
        return H - 108

    def bullets(
        self,
        y: float,
        items: list[str],
        *,
        size: float = 11,
        width: float = 900,
        x: float = 28,
    ) -> float:
        c = self.c
        for item in items:
            lines = wrap(item, "Segoe", size, width - 16)
            c.setFillColor(TEAL)
            c.circle(x + 6, y + 3, 2.2, fill=1, stroke=0)
            c.setFillColor(INK)
            c.setFont("Segoe", size)
            for line in lines:
                c.drawString(x + 16, y, line)
                y -= size + 3
            y -= 5
        return y

    def picture(self, path: Path, x: float, y: float, w: float, h: float, caption: str) -> None:
        c = self.c
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.roundRect(x, y, w, h, 6, fill=1, stroke=1)
        c.drawImage(
            ImageReader(str(path)),
            x + 5,
            y + 16,
            w - 10,
            h - 22,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )
        c.setFillColor(MUTED)
        c.setFont("Segoe", 7)
        c.drawString(x + 8, y + 5, caption)

    def exhibit(self, x: float, y: float, w: float, h: float, path: Path, title: str, text: str) -> None:
        c = self.c
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.roundRect(x, y, w, h, 6, fill=1, stroke=1)
        c.setFillColor(TEAL)
        c.setFont("SegoeBold", 8)
        c.drawString(x + 8, y + h - 13, title)
        c.setFillColor(INK)
        c.setFont("Segoe", 7.5)
        lines = wrap(text, "Segoe", 7.5, w - 16)[:2]
        yy = y + h - 24
        for line in lines:
            c.drawString(x + 8, yy, line)
            yy -= 9
        img_h = h - 18 - 10 * len(lines) - 14
        c.drawImage(
            ImageReader(str(path)),
            x + 6,
            y + 6,
            w - 12,
            max(20, img_h),
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )

    def flow(self, y: float, nodes: list[tuple[str, str]], foot: str) -> float:
        """Horizontal schema. y is the top of the boxes."""
        c = self.c
        n = len(nodes)
        gap = 16
        width = 904
        box_w = (width - gap * (n - 1)) / n
        box_h = 58
        bottom = y - box_h
        for i, (title, sub) in enumerate(nodes):
            x = 28 + i * (box_w + gap)
            c.setFillColor(white)
            c.setStrokeColor(TEAL)
            c.setLineWidth(1)
            c.roundRect(x, bottom, box_w, box_h, 5, fill=1, stroke=1)
            c.setFillColor(TEAL)
            c.setFont("SegoeBold", 8)
            c.drawString(x + 6, bottom + box_h - 14, title)
            c.setFillColor(INK)
            c.setFont("Segoe", 7)
            for j, line in enumerate(wrap(sub, "Segoe", 7, box_w - 12)[:3]):
                c.drawString(x + 6, bottom + box_h - 26 - j * 9, line)
            if i < n - 1:
                mid = bottom + box_h / 2
                x1 = x + box_w + 2
                x2 = x + box_w + gap - 6
                c.setStrokeColor(TEAL)
                c.setFillColor(TEAL)
                c.setLineWidth(1.6)
                c.line(x1, mid, x2, mid)
                arrow = c.beginPath()
                arrow.moveTo(x2 + 5, mid)
                arrow.lineTo(x2 - 1, mid + 3.5)
                arrow.lineTo(x2 - 1, mid - 3.5)
                arrow.close()
                c.drawPath(arrow, fill=1, stroke=0)
        c.setFillColor(INK)
        c.setFont("Segoe", 8)
        foot_y = bottom - 14
        for line in wrap(foot, "Segoe", 8, 900):
            c.drawString(28, foot_y, line)
            foot_y -= 11
        return foot_y - 4

    def lanes(self, y: float, cards: list[tuple[str, list[str]]]) -> float:
        c = self.c
        n = len(cards)
        gap = 12
        width = 904
        box_w = (width - gap * (n - 1)) / n
        box_h = 108
        bottom = y - box_h
        for i, (title, lines) in enumerate(cards):
            x = 28 + i * (box_w + gap)
            c.setFillColor(white)
            c.setStrokeColor(LINE)
            c.roundRect(x, bottom, box_w, box_h, 6, fill=1, stroke=1)
            c.setFillColor(TEAL)
            c.rect(x, bottom + box_h - 4, box_w, 4, fill=1, stroke=0)
            c.setFont("SegoeBold", 9)
            c.drawString(x + 8, bottom + box_h - 18, title)
            c.setFillColor(INK)
            c.setFont("Segoe", 7.5)
            yy = bottom + box_h - 34
            for line in lines:
                for part in wrap(line, "Segoe", 7.5, box_w - 16):
                    c.drawString(x + 8, yy, part)
                    yy -= 10
                yy -= 3
        return bottom - 6

    def working_range(
        self,
        y: float,
        *,
        title: str,
        lo: float,
        hi: float,
        span: tuple[float, float],
        ticks: list[tuple[float, str]],
        note: str,
        ramp: str = "ndvi",
        width: float = 904,
        x: float = 28,
    ) -> float:
        c = self.c
        block = 68
        bottom = y - block
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.roundRect(x, bottom, width, block, 6, fill=1, stroke=1)
        c.setFillColor(TEAL)
        c.setFont("SegoeBold", 8)
        c.drawString(x + 8, bottom + block - 12, title)
        bar_x = x + 8
        bar_w = width - 16
        bar_y = bottom + 28
        bar_h = 12
        steps = 56
        for i in range(steps):
            t = i / (steps - 1)
            c.setFillColor(_ramp(ramp, t))
            c.rect(bar_x + bar_w * i / steps, bar_y, bar_w / steps + 0.6, bar_h, fill=1, stroke=0)
        a = min(max(span[0], lo), hi)
        b = min(max(span[1], lo), hi)
        xa = bar_x + (a - lo) / (hi - lo) * bar_w
        xb = bar_x + (b - lo) / (hi - lo) * bar_w
        c.setStrokeColor(INK)
        c.setLineWidth(1.8)
        c.rect(xa, bar_y - 2, max(4, xb - xa), bar_h + 4, fill=0, stroke=1)
        c.setFillColor(INK)
        c.setFont("Segoe", 7)
        for val, lab in ticks:
            tx = bar_x + (min(max(val, lo), hi) - lo) / (hi - lo) * bar_w
            c.drawCentredString(tx, bar_y + bar_h + 1, lab)
        c.setFillColor(MUTED)
        c.setFont("Segoe", 7)
        c.drawString(x + 8, bottom + 6, note[:150])
        return bottom - 6

    def class_chips(
        self,
        y: float,
        *,
        title: str,
        cells: list[tuple[str, str, bool]],
        note: str,
        width: float = 904,
        x: float = 28,
    ) -> float:
        c = self.c
        block = 72
        bottom = y - block
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.roundRect(x, bottom, width, block, 6, fill=1, stroke=1)
        c.setFillColor(TEAL)
        c.setFont("SegoeBold", 8)
        c.drawString(x + 8, bottom + block - 12, title)
        n = len(cells)
        gap = 6
        chip_w = (width - 16 - gap * (n - 1)) / n
        chip_y = bottom + 26
        for i, (code, name, active) in enumerate(cells):
            cx = x + 8 + i * (chip_w + gap)
            c.setFillColor(TEAL if active else CARD)
            c.setStrokeColor(TEAL if active else LINE)
            c.roundRect(cx, chip_y, chip_w, 22, 4, fill=1, stroke=1)
            c.setFillColor(white if active else INK)
            c.setFont("SegoeBold", 8)
            c.drawCentredString(cx + chip_w / 2, chip_y + 11, code)
            c.setFillColor(INK)
            c.setFont("Segoe", 6.5)
            c.drawCentredString(cx + chip_w / 2, chip_y - 9, name)
        c.setFillColor(MUTED)
        c.setFont("Segoe", 7)
        c.drawString(x + 8, bottom + 5, note[:155])
        return bottom - 6

    def code(self, y: float, rows: list[tuple[str, str]]) -> None:
        c = self.c
        line_h = 12
        box_h = 14 + len(rows) * line_h + 6
        top = 16 + box_h
        c.setFillColor(CODE_BG)
        c.roundRect(28, 14, W - 56, box_h, 6, fill=1, stroke=0)
        c.setFillColor(TEAL)
        c.rect(28, 14, 4, box_h, fill=1, stroke=0)
        yy = top - 14
        for ref, snippet in rows:
            c.setFillColor(TEAL)
            c.setFont("Consolas", 7.5)
            c.drawString(40, yy, ref)
            c.setFillColor(INK)
            c.setFont("Consolas", 7.5)
            c.drawString(268, yy, snippet)
            yy -= line_h
        if y < top + 6:
            raise RuntimeError(f"slide {self.page} overlaps code (y={y:.0f}, top={top:.0f})")

    def save(self) -> None:
        self.c.save()


def slide_cover(d: Deck) -> None:
    c = d.c
    c.setFillColor(TEAL)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Segoe", 12)
    c.drawString(48, 400, "SAAS  ·  EO  ×  DEM  ×  METEO  ×  STORICO")
    c.setFont("SegoeBold", 32)
    c.drawString(48, 350, "Report progetto")
    c.setFont("Segoe", 15)
    c.drawString(48, 316, "Dashboard Area Comunale  —  stato al 18 dicembre 2026")
    c.setFont("Segoe", 12)
    y = 260
    for line in (
        "Finalità del software e cosa deve restituire",
        "Sicurezza di esercizio e SAST, nel dettaglio",
        "Struttura, fonti e perché sono affidabili (o proxy)",
        "Una slide per indice: formula, incrocio, punto sul viewer",
        "Come il software genera il report PDF",
    ):
        c.drawString(48, y, line)
        y -= 22
    c.setFont("Segoe", 10)
    c.drawString(48, 48, "Caso studio Puglia  ·  Nardò e province  ·  Report progetto 16_12")
    c.drawRightString(W - 48, 48, f"1  /  {d.total}")
    d.page = 1
    d.need_break = False
    d.c.showPage()


def slide_purpose(d: Deck) -> None:
    y = d.new("Finalità", "Cosa deve fare il software")
    y = d.bullets(
        y,
        [
            "Sull’area ISTAT accende i moduli richiesti (lista vuota = tutti e tredici), incrocia indice, meteo, morfologia e storico, e restituisce un punto. Non è un’allerta di protezione civile: soglie ipotesi 2026.12.1.",
            "Il punto si accende e si spegne, non si cancella. Il PDF si genera sul server, con numeri, evidenze, meteo e badge di maturità.",
        ],
        size=10.5,
    )
    steps = [
        ("1 · Fonti", "ISTAT, Sentinel, DEM, meteo, FIRMS, EFFIS, CDI, CMEMS.", ASSETS / "schema_fonte_meteo.png"),
        ("2 · Cache", "ISTAT, DEM e scena restano se sono ancora validi.", None),
        ("3 · Elaborazione", "Indici, idrografia e incrocio con le soglie.", ASSETS / "schema_mappa.png"),
        ("4 · Viewer", "Punti, livello, ON/OFF e curve di 25 mesi.", ASSETS / "schema_alert.png"),
        ("5 · PDF", "Template del server, badge e link firmato.", ASSETS / "pdf_testata.png"),
    ]
    c = d.c
    n = len(steps)
    gap = 14
    box_w = (904 - gap * (n - 1)) / n
    box_h = 168
    top = y - 2
    bottom = top - box_h
    for i, (title, sub, img) in enumerate(steps):
        x = 28 + i * (box_w + gap)
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.roundRect(x, bottom, box_w, box_h, 6, fill=1, stroke=1)
        c.setFillColor(TEAL)
        c.setFont("SegoeBold", 8)
        c.drawString(x + 6, bottom + box_h - 14, title)
        c.setFillColor(INK)
        c.setFont("Segoe", 6.5)
        yy = bottom + box_h - 26
        for line in wrap(sub, "Segoe", 6.5, box_w - 12)[:2]:
            c.drawString(x + 6, yy, line)
            yy -= 8
        if img is not None:
            c.drawImage(
                ImageReader(str(img)),
                x + 5,
                bottom + 6,
                box_w - 10,
                108,
                preserveAspectRatio=True,
                anchor="c",
                mask="auto",
            )
        else:
            c.setFillColor(CARD)
            c.roundRect(x + 8, bottom + 18, box_w - 16, 78, 4, fill=1, stroke=0)
            c.setFillColor(TEAL)
            c.setFont("SegoeBold", 8)
            c.drawCentredString(x + box_w / 2, bottom + 62, "reference/")
            c.setFillColor(INK)
            c.setFont("Segoe", 6.5)
            for j, line in enumerate(("istat · hydro", "scenes", "il resto si rilegge")):
                c.drawCentredString(x + box_w / 2, bottom + 48 - j * 10, line)
        if i < n - 1:
            mid = bottom + box_h / 2
            x1 = x + box_w + 2
            x2 = x + box_w + gap - 5
            c.setStrokeColor(TEAL)
            c.setFillColor(TEAL)
            c.setLineWidth(1.4)
            c.line(x1, mid, x2, mid)
            arrow = c.beginPath()
            arrow.moveTo(x2 + 4, mid)
            arrow.lineTo(x2 - 1, mid + 3)
            arrow.lineTo(x2 - 1, mid - 3)
            arrow.close()
            c.drawPath(arrow, fill=1, stroke=0)
    d.code(
        bottom - 4,
        [
            ("modules.py  8–22", "ALL_MODULES: 13 id, da fire a meteo_history"),
            ("processor.py  35–61", "contesto → fusion → evidenze → PDF"),
            ("evidence.py  1", "upsert by stable_id, toggle active, never delete"),
        ],
    )


def slide_output(d: Deck) -> None:
    y = d.new("Finalità", "Cosa compare sul viewer")
    y = d.bullets(
        y,
        [
            "Panoramica: satellite di sfondo, nessun colore di indice, icone di tutti i moduli accesi. La curva sotto è l’NDVI medio, come serie di contesto. I punti sono tutti.",
            "Ogni altra funzione usa lo stesso schema: un colore in mappa, una curva di 25 mesi, e solo i punti di quella funzione. Le slide dopo le spiegano una per una.",
            "Ogni punto ha livello BASSA, MEDIA o ALTA, una frase e la coordinata. Il passaggio del mouse è la sintesi; ON/OFF non lo elimina.",
            "In basso, meteo di oggi, 7 giorni e storico da gennaio: gli stessi numeri entrano nel PDF.",
        ],
        size=11,
        width=520,
    )
    d.picture(
        ASSETS / "viewer_mappa.png",
        575,
        168,
        355,
        230,
        "Software · Gallipoli, Panoramica: soli punti, senza raster di indice",
    )
    d.code(
        y,
        [
            ("fusion.py  106–128", "add() crea il punto solo se il modulo è acceso"),
            ("fusion.py  480–483", "id stabile = hash di modulo, coordinate e frase"),
            ("build_context.py  344–372", "espressione tile NDVI, NDWI, NBR, MNDWI"),
        ],
    )


def slide_functions(d: Deck) -> None:
    y = d.new("Finalità", "Le altre funzioni")
    c = d.c
    rows = [
        ("Incendi in corso", "Colore NBR sulla scena", "NBR medio", "Un punto per hotspot FIRMS"),
        ("Area incendiata", "Colore NBR sulla scena", "NBR medio", "Perimetri EFFIS e hotspot"),
        ("Deflusso", "NDWI, isoipse, depressioni, flusso", "NDWI medio", "Gocce di accumulo e punto NDWI"),
        ("Vegetazione", "Colore NDVI sulla scena", "NDVI medio, ultimo = scena", "NDVI, dNDVI e VCI"),
        ("Siccità · CDI", "Colore NDVI: il CDI non è un tile", "NDVI medio", "Punto CDI; la classe è nei riquadri"),
        ("Spostamento", "Satellite, nessun colore ottico", "mm/anno, non curve di bande", "Il punto EGMS"),
        ("Clorofilla", "Colore NDVI di contesto", "NDVI medio", "Punto Chl-a; i mg/m³ nei riquadri"),
        ("Costa", "Colore MNDWI sulla scena", "MNDWI medio", "Il campione di costa"),
    ]
    headers = ("Funzione", "Mappa", "Curva dei 25 mesi", "Punti")
    xs = (36, 175, 430, 640)
    yy = 400
    c.setFillColor(TEAL)
    c.rect(28, yy, 904, 16, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("SegoeBold", 8)
    for x, h in zip(xs, headers, strict=True):
        c.drawString(x, yy + 4, h)
    yy -= 28
    c.setFont("Segoe", 8)
    for i, row in enumerate(rows):
        if i % 2 == 0:
            c.setFillColor(CARD)
            c.rect(28, yy - 6, 904, 26, fill=1, stroke=0)
        c.setFillColor(TEAL)
        c.setFont("SegoeBold", 8)
        c.drawString(xs[0], yy, row[0])
        c.setFillColor(INK)
        c.setFont("Segoe", 8)
        for x, cell in zip(xs[1:], row[1:], strict=True):
            c.drawString(x, yy, cell)
        yy -= 28
    c.setFillColor(MUTED)
    c.setFont("Segoe", 8)
    c.drawString(28, yy + 8, "Meteo e storico pioggia non colorano la mappa: alzano i punti delle altre funzioni, più vento e anomalia di pioggia.")
    d.code(
        yy,
        [
            ("navModules.ts  107–125", "runoff→ndwi, fire/nbr→nbr, coast→mndwi, egms e panoramica→nessuno"),
            ("indexMeans.ts  29–42", "stessa scelta per la curva; CDI e clorofilla restano su NDVI"),
            ("Dashboard.tsx  349 e 611", "icone alert solo in Panoramica; isoipse e flusso solo in Deflusso"),
        ],
    )


def _function_rows(d: Deck, rows: list[tuple[str, str, str]]) -> None:
    c = d.c
    top = 408
    row_h = (top - 22) / len(rows)
    for i, (img, title, text) in enumerate(rows):
        y = top - (i + 1) * row_h
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        img_w = 168
        c.roundRect(28, y + 3, img_w, row_h - 6, 5, fill=1, stroke=1)
        c.drawImage(
            ImageReader(str(ASSETS / img)),
            31,
            y + 6,
            img_w - 6,
            row_h - 12,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )
        tx = 28 + img_w + 12
        c.setFillColor(TEAL)
        c.setFont("SegoeBold", 10)
        c.drawString(tx, y + row_h - 16, title)
        c.setFillColor(INK)
        c.setFont("Segoe", 8)
        yy = y + row_h - 30
        for line in wrap(text, "Segoe", 8, 900 - tx):
            c.drawString(tx, yy, line)
            yy -= 10


def slide_fn_a(d: Deck) -> None:
    d.new("Finalità", "Cosa fa ogni funzione · Panoramica e emergenze")
    _function_rows(
        d,
        [
            (
                "map_panoramica.png",
                "Panoramica",
                "Raccoglie tutti gli alert accesi e li mette sul satellite con l’icona del modulo. Non colora nessun indice. La curva sotto resta l’NDVI medio, come contesto. Nel job di Nardò del 21 dicembre si vedono CDI warning, costa, perimetri EFFIS e gli accumuli.",
            ),
            (
                "map_fire.png",
                "Incendi in corso",
                "Colora la scena con il NBR e la curva è l’NBR medio. Il punto nasce da un hotspot FIRMS, oppure se KBDI o Fosberg sono alti insieme al meteo secco o allo stress di vegetazione. Qui FIRMS è 0, KBDI 119,50 e Fosberg 20,23: nessun punto, le soglie non scattano.",
            ),
            (
                "map_nbr.png",
                "Area incendiata",
                "Stesso colore NBR. Il punto lo decide EFFIS: 32 perimetri, 0 ha, livello BASSA perché temperatura 16,40 °C e pioggia 9,20 mm non sono le condizioni secche. Il NBR 0,26 resta un proxy di riserva, usato solo se EFFIS non ha perimetri.",
            ),
            (
                "map_runoff.png",
                "Deflusso e accumuli",
                "Colora l’NDWI e disegna isoipse, depressioni e linee di flusso. Ogni goccia è una depressione o un hotspot di TWI, con la sua coordinata. Il punto unisce quella morfologia allo SCS-CN. La curva sotto è l’NDWI medio.",
            ),
        ],
    )


def slide_fn_b(d: Deck) -> None:
    d.new("Finalità", "Cosa fa ogni funzione · vegetazione, suolo e costa")
    _function_rows(
        d,
        [
            (
                "map_ndvi.png",
                "Vegetazione · NDVI",
                "Colora l’NDVI della scena e la curva è l’NDVI medio; l’ultimo punto è la scena in mappa. Qui NDVI 0,42, dNDVI 0,01, VCI 100: sopra le soglie, quindi nessun alert di vegetazione. Sotto 0,30 nascerebbe il punto NDVI.",
            ),
            (
                "map_cdi.png",
                "Siccità · CDI",
                "Il CDI non ha un tile di bande: la mappa resta l’NDVI di contesto, e la classe sta nei riquadri. Qui EDO dice warning, severità 3, punto MEDIA. Warning e alert contano anche come stress per l’incendio. La classe 4 sarebbe recovery e non alzerebbe il punto.",
            ),
            (
                "map_egms.png",
                "Spostamento terreno",
                "Nessun colore ottico: solo il confine. La velocità arriva dal CSV EGMS, incrociata con la pioggia ERA5. In questo job il CSV non c’è: il riquadro dice n/d, la curva non ha la serie in mm/anno e non nasce un punto. La quota DEM 13,30 m resta visibile.",
            ),
            (
                "map_chl.png",
                "Clorofilla acque",
                "La Chl-a non è una banda Sentinel-2: la mappa mostra l’NDVI di contesto, i mg/m³ stanno nei riquadri. Qui osservato 0,38 e forecast 0,16, sotto 1,0: nessun punto. Da 1,0 il valore è elevato, da 2,5 è un bloom.",
            ),
            (
                "map_coast.png",
                "Erosione costiera",
                "Colora l’MNDWI e la curva è l’MNDWI medio. Il punto unisce MNDWI o dMNDWI al mare dei 7 giorni. Qui MNDWI −0,15, dMNDWI +0,07, Hs massima 2,36 m: il punto è MEDIA.",
            ),
        ],
    )


def slide_sec_session(d: Deck) -> None:
    y = d.new("Sicurezza", "Sessione, segreti e cosa non finisce nei log")
    y = d.bullets(
        y,
        [
            "Login: JWT HS256. L’access dura 15 minuti, il refresh 7 giorni. Il browser conserva entrambi e, alla scadenza, rinnova da solo.",
            "Se anche il refresh non vale, i token si cancellano e si torna al login con «Sessione scaduta. Accedi di nuovo.»",
            "La chiave di firma sta in SECRET_KEY (SecretStr, minimo 32 caratteri). Non compare nel repr e non si stampa nei log.",
            "I log di accesso non registrano il body di login e refresh. Un filtro toglie password, token e SECRET_KEY da qualunque messaggio.",
            "Il ruolo (admin, ente, privato, viewer) e il tenant stanno nel token. Un claim incompleto è rifiutato, non degradato.",
            "Questo non è il SAST: è il controllo che gira mentre qualcuno usa il software.",
        ],
    )
    y = d.flow(
        y - 4,
        [
            ("1 · Login", "Emette access da 15 minuti e refresh da 7 giorni."),
            ("2 · Chiamata", "Verifica firma, scadenza, tipo, ruolo e tenant."),
            ("3 · Scaduto", "Un solo refresh. Se risponde, la chiamata si ritenta."),
            ("4 · Rifiutato", "Cancella i token e torna al login con il messaggio."),
        ],
        "I log non registrano il body di login e refresh. Un filtro toglie password, token e SECRET_KEY da qualunque messaggio.",
    )
    d.code(
        y,
        [
            ("config.py  43–46", "secret_key SecretStr; access 15 min; refresh 7 giorni; HS256"),
            ("security.py  34–41", "create_token scrive exp e iat; il tipo è access o refresh"),
            ("security.py  54–64", "decode_token: firma, scadenza e campi obbligatori, altrimenti invalid token"),
            ("middleware.py  19–20", "login e refresh: il body non si logga"),
        ],
    )


def slide_sec_edge(d: Deck) -> None:
    y = d.new("Sicurezza", "Rete, area, quota e download del PDF")
    y = d.bullets(
        y,
        [
            "Ogni chiamata esterna passa da un controllo: solo HTTPS, porta 443, host in allowlist. IP nudi, localhost e metadata cloud sono rifiutati.",
            "L’elenco è in configurazione: Planetary Computer, Open-Meteo, OSM, EFFIS, EDO, CMEMS, FIRMS, confini ISTAT. Un host nuovo non esce finché non è scritto lì.",
            "L’area non può superare 8 000 km² né 5 000 vertici. Oltre 50 job al giorno per tenant la richiesta si ferma. Il rate limit è 120 richieste al minuto per IP.",
            "Le risposte portano nosniff, niente frame, niente geolocalizzazione/camera, CSP default-src none. HSTS solo in produzione.",
            "Il PDF non si scarica con un URL permanente. Il link è un JWT di tipo report_download, valido 300 secondi, e la risposta non va in cache.",
            "Il PDF è un template fidato: il testo utente è escapato. Non si inietta HTML nel documento.",
        ],
    )
    d.code(
        y,
        [
            ("ssrf.py  26–53", "assert_safe_outbound_url: schema, porta, IP, allowlist"),
            ("config.py  57–61", "max_aoi_area_km2 8000; max_jobs_per_tenant_day 50; rate 120/min"),
            ("middleware.py  26–36", "header di sicurezza su ogni risposta"),
            ("signed_urls.py  14–21", "token di download: scadenza = storage_signed_url_ttl_seconds"),
        ],
    )


def slide_sast(d: Deck) -> None:
    y = d.new("Sicurezza · SAST", "Cosa controlla il codice prima del rilascio")
    y = d.bullets(
        y,
        [
            "Il SAST non firma i token e non sceglie le fonti. Legge i sorgenti e fallisce la build se trova un difetto previsto dalle regole.",
            "In locale, Scripts/run_sast_local.ps1: Ruff su Backend, Engine, Workers, Cache, Storage, Database, Tests e Scripts.",
            "Poi Bandit, solo severità alta e critica (-ll). Esclude test e .venv e salta B101 (gli assert dei test).",
            "pip-audit cerca CVE nelle dipendenze Python. pytest gira con i connettori live spenti, così il controllo non dipende da Internet.",
            "Sul frontend: npm audit blocca le vulnerabilità high, poi la build di produzione.",
            "In CI si aggiunge Semgrep con le regole OWASP Top 10, il pacchetto Python e Infrastructure/semgrep/rules.yml. In locale Semgrep non è obbligatorio.",
        ],
    )
    d.code(
        y,
        [
            ("run_sast_local.ps1  21–24", "ruff check; bandit -r … -ll; pip-audit; pytest -q"),
            ("sast.yml  24–39", "stessi controlli più Semgrep p/owasp-top-ten e p/python"),
            ("sast.yml  47", "USE_LIVE_CONNECTORS=false durante pytest"),
            ("pyproject.toml  78–80", "Bandit: exclude Tests e .venv; skips B101"),
        ],
    )


def slide_structure(d: Deck) -> None:
    y = d.new("Struttura", "Chi parla con chi")
    c = d.c
    flow = [
        (28, 300, 160, 48, "Frontend", "Vite · React"),
        (226, 300, 168, 48, "Backend", "FastAPI · JWT"),
        (600, 300, 140, 48, "Worker", "coda del job"),
        (778, 300, 154, 48, "Engine", "fusion e PDF"),
    ]
    stores = [
        (226, 198, 146, 42, "Database", "Postgres / SQLite"),
        (386, 198, 146, 42, "Cache", "Redis o memoria"),
        (546, 198, 146, 42, "Storage", "file sotto Storage/"),
    ]
    c.setStrokeColor(TEAL)
    c.setLineWidth(1.3)
    c.line(188, 324, 226, 324)
    c.line(394, 324, 600, 324)
    c.line(740, 324, 778, 324)
    c.line(310, 300, 310, 240)
    c.line(299, 240, 619, 240)
    for x, yy, w, h, title, sub in flow + stores:
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.roundRect(x, yy, w, h, 6, fill=1, stroke=1)
        c.setFillColor(TEAL)
        c.setFont("SegoeBold", 11)
        c.drawString(x + 8, yy + h - 20, title)
        c.setFillColor(MUTED)
        c.setFont("Segoe", 8)
        c.drawString(x + 8, yy + 8, sub)
    y = 172
    y = d.bullets(
        y,
        [
            "Il browser non chiama le fonti di calcolo. Esce il worker, e solo verso host già in allowlist.",
            "In locale la coda sta nel processo API. In produzione è Redis. Il PDF finisce in Storage, non nel browser.",
        ],
        size=11,
    )
    d.code(
        y,
        [
            ("analysis.py  67–75", "coda memory: task nell’API; altrimenti enqueue Redis"),
            ("processor.py  35–37", "running → build_analysis_context → fuse_evidence"),
            ("build_context.py  723–730", "_guard: un connettore in errore diventa partial_errors"),
        ],
    )


def slide_sources(d: Deck) -> None:
    y = d.new("Fonti", "Affidabilità: ufficiale, proxy, o solo upload")
    c = d.c
    rows = [
        ("ISTAT confini", "Ufficiale", "Geometria amministrativa. Una volta in locale, non si riscarica."),
        ("NASA FIRMS", "Ufficiale NRT", "Hotspot VIIRS/MODIS. È l’incendio in corso, non un FWI."),
        ("EFFIS aree bruciate", "Ufficiale CEMS", "Perimetri WFS. Sostituisce il MODIS MCD64A1 del brief."),
        ("CDI EDO", "Ufficiale CEMS", "SPI × SMA × FAPAR. Il raster WCS è categorico, non un float da ricalcolare."),
        ("Chl-a CMEMS", "Ufficiale", "Ocean Colour L4 (se manca, L3) e forecast Med BGC."),
        ("EGMS", "Ufficiale, via CSV", "Stesso prodotto CLMS. L’archivio live chiede un token che non c’è."),
        ("Sentinel-2 / DEM", "Proxy, preview", "Scene PC a risoluzione di screening. Non è il COG pieno né il CLMS."),
        ("KBDI, Fosberg, SCS-CN", "Proxy derivato", "Conti locali su Open-Meteo/ERA5. Non sono prodotti certificati."),
        ("Open-Meteo", "Operativo, non bollettino", "Forecast e archivio reali. Non è il bollettino di protezione civile."),
    ]
    yy = 400
    c.setFillColor(TEAL)
    c.rect(28, yy, 904, 18, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("SegoeBold", 8)
    c.drawString(36, yy + 4, "Fonte")
    c.drawString(220, yy + 4, "Affidabilità")
    c.drawString(390, yy + 4, "Perché")
    yy -= 20
    c.setFont("Segoe", 8)
    for i, (a, b, reason) in enumerate(rows):
        if i % 2 == 0:
            c.setFillColor(CARD)
            c.rect(28, yy - 3, 904, 18, fill=1, stroke=0)
        c.setFillColor(INK)
        c.drawString(36, yy, a)
        c.setFillColor(TEAL)
        c.drawString(220, yy, b)
        c.setFillColor(INK)
        c.drawString(390, yy, reason)
        yy -= 18
    d.code(
        118,
        [
            ("raster_gate.py  11", "is_analysis_ready: PNG e uint8 non entrano nelle statistiche"),
            ("eo_indices.py  271–283", "NDVI: source planetary-computer-s2-preview, tipo preview"),
            ("effis_burnt.py  1", "EFFIS sostituisce il proxy MODIS MCD64A1"),
        ],
    )


def slide_why(d: Deck) -> None:
    y = d.new("Fonti", "Perché non si usano più le fonti del brief")
    y = d.bullets(
        y,
        [
            "Il Copernicus Browser mostra le scene, non è un’API su cui calcolare un numero ripetibile. Le scene ottiche arrivano da Planetary Computer, già ritagliate sull’area.",
            "FWI si riserva al prodotto EFFIS/CEMS. Il brief lo usava per gli incendi in corso: al suo posto ci sono gli hotspot FIRMS e, come previsione meteo del combustibile, KBDI e Fosberg, etichettati proxy.",
            "L’NDVI ufficiale CLMS a 300 m chiede un login CDSE. Senza quella credenziale la serie resta Sentinel-2 di screening, e il badge lo dice.",
            "NDCI sul mare del brief è sostituito dalla clorofilla CMEMS, che è il prodotto marino ufficiale, osservato e previsto.",
            "L’archivio EGMS live chiede EU Login. Il CSV caricato è lo stesso prodotto ufficiale, non un indice inventato.",
            "Tinitaly non ha uno stream. Il DEM di calcolo è Copernicus GLO-30. Tinitaly entra solo se qualcuno carica il file ed è analysis-ready.",
        ],
    )
    d.code(
        y,
        [
            ("fire_weather.py  1–8", "KBDI e Fosberg non sono FWI EFFIS"),
            ("edo_drought.py  1–4", "CDI ufficiale, coverage cdiad, fpanv, smian"),
            ("egms.py  1–5", "CSV in Storage perché l’Archive API vuole il token CLMS"),
            ("cmems_chl.py  1–5", "Ocean Colour + forecast BGC 006_014"),
        ],
    )


def slide_timing(d: Deck) -> None:
    y = d.new("Cache e tempi", "Cosa resta in locale e quando si aggiorna")
    y = d.bullets(
        y,
        [
            "ISTAT: al primo successo si scrive reference/istat/{codice}.geojson e i job dopo non richiamano la rete.",
            "DEM, isoipse, depressioni e linee di flusso: reference/hydro, riusati solo se l’algoritmo è ancora cop30-1100-acc200-iso5-v1. Il suolo non ha uno storico.",
            "Scena Sentinel-2 (NDVI, NDWI, NBR, MNDWI) e Sentinel-1: reference/scenes. Si tiene la scena finché non ne esiste una più recente; per la S2 il filtro è copertura nuvolosa sotto 40.",
            "A ogni job, senza quella cache: meteo, FIRMS (24 h e 48 h), EFFIS, CDI, CMEMS, ERA5. Se una fonte cade, le altre restano e l’errore finisce nel PDF.",
            "Il grafico dei 25 mesi non è nel job. Il Python conserva al massimo 8 scene NDVI per calcolare delta, z-score e VCI.",
        ],
    )
    y = d.lanes(
        y - 2,
        [
            (
                "Caso ISTAT",
                [
                    "ISTAT: se reference/istat/{codice}.geojson c’è, la rete non si chiama.",
                    "Il confine, una volta scritto, resta.",
                ],
            ),
            (
                "Caso DEM e scena",
                [
                    "DEM e idrografia: si riusano se l’algoritmo è cop30-1100-acc200-iso5-v1.",
                    "Scena S2: si tiene finché non ne esiste una più nuova, con nuvole sotto 40.",
                ],
            ),
            (
                "Caso operativo",
                [
                    "Meteo, FIRMS (24 h e 48 h), EFFIS, CDI, CMEMS, ERA5.",
                    "Se una fonte cade, le altre restano e l’errore va nel PDF.",
                ],
            ),
        ],
    )
    d.code(
        y,
        [
            ("istat.py  48–64", "prima il file locale; l’API confini solo se manca"),
            ("dem.py  29 e 174–176", "se l’algo della cache non coincide, non si usa"),
            ("scene_pin.py  37–55", "S2 riusata se non c’è una scena più nuova, cloud < 40"),
            ("eo_indices.py  238–239", "sample_ids = ultime 8 scene, non 25 mesi"),
        ],
    )


def slide_ndvi(d: Deck) -> None:
    y = d.new("Indice · NDVI", "Vegetazione sulla scena in mappa")
    y = d.bullets(
        y,
        [
            "Formula delle bande: (B08 − B04) / (B08 + B04). B08 è il vicino infrarosso, B04 il rosso. Nel tile Planetary Computer ogni banda porta un offset 1000, che nel numeratore si cancella e nel denominatore vale 2000: l’espressione scritta nel software è (B08−B04)/(B08+B04−2000).",
            "Affidabilità: proxy di screening su Sentinel-2 L2A. Non è l’NDVI ufficiale CLMS, che chiederebbe un login CDSE. Il badge resta Screening (proxy).",
            "Il numero del punto è lo scalare dell’ultima scena pulita, la stessa appesa nel viewer. La serie usata dal job è di al massimo 8 scene, non i 25 mesi del grafico.",
            "Incrocio: il punto NDVI nasce solo se il valore è sotto 0,30 e non c’è già un punto incendio. Il livello è BASSA. Il meteo non alza questo punto: entra nel dNDVI, nel VCI e nell’incendio.",
            "Lo stesso NDVI, se scende sotto 0,25, conta come stress di vegetazione per il punto incendio.",
        ],
        size=11,
    )
    y = d.working_range(
        y,
        title="Range NDVI  ·  il tratto sotto la barra è dove nasce il punto",
        lo=-1,
        hi=1,
        span=(-1, 0.30),
        ticks=[(-1, "−1"), (0, "0"), (0.30, "0,30"), (1, "+1")],
        note="Scala −1…+1. Il viewer colora 0…0,9. Punto NDVI sotto 0,30; sotto 0,25 entra anche nell’incendio.",
        ramp="ndvi",
    )
    d.code(
        y,
        [
            ("eo_indices.py  242", "sample (B08-B04)/(B08+B04-2000)"),
            ("build_context.py  344", "stessa espressione nel layer del viewer"),
            ("fusion.py  232–234", "NDVI < 0,30 e nessun punto fire → BASSA"),
            ("thresholds.py  17–18", "ndvi_low 0,25 per l’incendio; ndvi_stress 0,30 per il punto NDVI"),
        ],
    )


def slide_dndvi(d: Deck) -> None:
    y = d.new("Indice · dNDVI", "Calo rispetto alla scena precedente")
    y = d.bullets(
        y,
        [
            "Non ha bande proprie. Usa due volte la formula dell’NDVI: dNDVI = NDVI dell’ultima scena − NDVI della scena precedente, sulle ultime scene pulite (massimo 8) dell’ultimo anno.",
            "Affidabilità: sempre proxy Sentinel-2. Un calo misura il cambiamento tra due scene di screening, non un trend CLMS certificato.",
            "Incrocio: il punto è un modulo a sé, ndvi_delta. Si accende se il delta è minore o uguale a −0,15. Il livello è MEDIA, senza altri termini.",
            "Non guarda pioggia, vento o CDI. Quegli incroci stanno sul VCI e sull’incendio. Qui conta solo il salto tra le due scene.",
            "Sul viewer la frase riporta il delta e la dicitura proxy S2, sulla stessa coordinata dell’NDVI.",
        ],
    )
    y = d.working_range(
        y,
        title="Range dNDVI  ·  il tratto marcato accende il punto MEDIA",
        lo=-1,
        hi=1,
        span=(-1, -0.15),
        ticks=[(-1, "−1"), (-0.15, "−0,15"), (0, "0"), (1, "+1")],
        note="Calo di almeno 0,15 rispetto alla scena precedente. Sopra −0,15 il punto non si accende.",
        ramp="ndvi",
    )
    d.code(
        y,
        [
            ("eo_indices.py  248–252", "ndvi_delta = ultima − precedente, se ci sono almeno 2 scene"),
            ("fusion.py  236–240", "delta ≤ −0,15 → modulo ndvi_delta, livello MEDIA"),
            ("thresholds.py  19", "ndvi_delta_drop = −0,15"),
            ("modules.py  13 e 55", "ndvi_delta è un modulo distinto dall’NDVI"),
        ],
    )


def slide_vci(d: Deck) -> None:
    y = d.new("Indice · VCI e z-score", "Quanto la scena è anomala nella sua serie")
    y = d.bullets(
        y,
        [
            "Stesse bande dell’NDVI, lette sulla serie. VCI di Kogan: 100 × (NDVI − minimo della serie) / (massimo − minimo). Se massimo e minimo coincidono, il software mette 50.",
            "Lo z-score è (NDVI − media) / scarto, e si calcola solo se le scene sono almeno 3. Sotto le 3 resta assente e non accende il punto da solo.",
            "Affidabilità: proxy. La serie è corta (fino a 8 scene), quindi VCI e z non sono una climatologia.",
            "Incrocio con il meteo: il punto del modulo vci nasce se VCI ≤ 35 oppure z ≤ −1. Se scattano entrambi, oppure se pioggia < 1 mm e temperatura ≥ 33 °C, il livello è MEDIA. Altrimenti BASSA.",
            "È l’unico dei tre punti di vegetazione in cui il meteo secco e caldo alza il livello.",
        ],
    )
    y = d.working_range(
        y,
        title="Range VCI  ·  il tratto marcato è la soglia del punto",
        lo=0,
        hi=100,
        span=(0, 35),
        ticks=[(0, "0"), (35, "35"), (100, "100")],
        note="Il punto nasce a VCI ≤ 35, oppure se lo z-score è ≤ −1. Lo z è uno scarto, non questa scala.",
        ramp="ndvi",
    )
    d.code(
        y,
        [
            ("eo_indices.py  254–266", "z-score se n ≥ 3; VCI 100×(NDVI−min)/(max−min)"),
            ("fusion.py  243–255", "VCI ≤ 35 o z ≤ −1; MEDIA se entrambi o dry_meteo"),
            ("fusion.py  132", "dry_meteo = pioggia < 1 mm e Tmax ≥ 33 °C"),
            ("thresholds.py  20–21", "ndvi_zscore_low −1; vci_low 35"),
        ],
    )


def slide_ndwi(d: Deck) -> None:
    y = d.new("Indice · acqua", "NDWI e pioggia prevista")
    y = d.bullets(
        y,
        [
            "Formula: (B03 − B08) / (B03 + B08), con lo stesso offset: (B03−B08)/(B03+B08−2000).",
            "Affidabilità: proxy Sentinel-2. Misura l’acqua in superficie sulla scena appesa, non un modello di piena.",
            "Il punto nasce solo se l’NDWI supera −0,05 e la pioggia prevista è almeno 15 mm. A 30 mm il livello diventa ALTA, altrimenti MEDIA.",
            "Non basta l’indice da solo: senza pioggia il punto non si accende. La morfologia degli accumuli sta nel modulo di deflusso, non qui.",
            "Sul grafico la curva «NDWI medio» è la media mensile della stessa combinazione di bande, e l’ultimo punto è la scena nel viewer.",
        ],
        size=11,
        width=560,
    )
    y = d.working_range(
        y,
        title="Range NDWI  ·  il tratto marcato è l’acqua che può diventare punto",
        lo=-1,
        hi=1,
        span=(-0.05, 1),
        ticks=[(-1, "−1"), (-0.05, "−0,05"), (1, "+1")],
        note="Punto solo sopra −0,05 e con pioggia ≥ 15 mm. Il viewer colora −0,6…0,4.",
        ramp="ndwi",
        width=540,
    )
    d.picture(
        ASSETS / "curva_ndwi.png",
        600,
        150,
        330,
        200,
        "Software · storico: media dell’indice e pioggia mensile",
    )
    d.code(
        y,
        [
            ("build_context.py  352", "tile NDWI (B03-B08)/(B03+B08-2000)"),
            ("fusion.py  257–259", "NDWI > −0,05 e pioggia ≥ 15 mm; ALTA se ≥ 30"),
            ("thresholds.py  33–35", "ndwi_wet, rain_flood_mm, rain_flood_high_mm"),
        ],
    )


def slide_nbr(d: Deck) -> None:
    y = d.new("Indice · area bruciata", "EFFIS ufficiale e NBR di riserva")
    y = d.bullets(
        y,
        [
            "La fonte che decide il punto è EFFIS/CEMS: perimetri di area bruciata via WFS. È dato ufficiale, storico e near-real-time.",
            "Il NBR Sentinel-2, (B8A − B12) / (B8A + B12), resta un proxy. Si usa solo se EFFIS non ha perimetri e il NBR scende sotto 0,10.",
            "Incrocio: con perimetri EFFIS, il meteo alza il livello. Secco e almeno 33 °C, più vento da 30 km/h → ALTA. Solo secco, o più di 50 ha, → MEDIA. Altrimenti BASSA.",
            "Il punto sta sul centroide del primo perimetro, non sul baricentro dell’intera provincia.",
            "Perché il cambio: il MODIS MCD64A1 del brief è un proxy. EFFIS è il prodotto europeo delle aree bruciate.",
        ],
    )
    y = d.working_range(
        y,
        title="Range NBR proxy  ·  il tratto marcato è la riserva, se EFFIS è vuoto",
        lo=-1,
        hi=1,
        span=(-1, 0.10),
        ticks=[(-1, "−1"), (0.10, "0,10"), (1, "+1")],
        note="Sotto 0,10 e senza perimetri EFFIS nasce un punto MEDIA. Il viewer colora −0,3…0,8.",
        ramp="ndvi",
    )
    d.code(
        y,
        [
            ("effis_burnt.py  1 e 32–33", "WFS EFFIS sull’intersezione con il bbox dell’area"),
            ("build_context.py  360", "NBR proxy (B8A-B12)/(B8A+B12-2000)"),
            ("fusion.py  211–229", "EFFIS × meteo secco/ventoso; NBR basso solo in assenza di perimetri"),
            ("thresholds.py  22–24 e 38", "tmax 33 °C, vento 30 km/h, pioggia secca < 1 mm, NBR 0,10"),
        ],
    )


def slide_fire(d: Deck) -> None:
    y = d.new("Indice · incendi in corso", "FIRMS ufficiale più KBDI e Fosberg")
    y = d.bullets(
        y,
        [
            "Monitoraggio: NASA FIRMS, VIIRS NOAA-20/21, Suomi-NPP e MODIS, finestre Europa 24 h e 48 h. Ogni hotspot può diventare un punto, con la sua coordinata.",
            "Predittivo: KBDI (siccità del combustibile da temperatura massima e pioggia ERA5) e Fosberg/mFFWI da temperatura, umidità e vento delle ore successive. Non sono il FWI EFFIS.",
            "Fosberg, in sintesi: umidità di equilibrio del combustibile fine da T e UR, poi η × √(1 + vento²) / 0,3002, con T in °F e vento in mph.",
            "Il punto si accende se c’è un hotspot oppure se KBDI o Fosberg sono alti e, insieme, il tempo è secco-caldo-ventoso oppure la vegetazione è già in stress: NDVI sotto 0,25, oppure CDI in warning o alert (severità interna ≥ 3, non la classe 3 da sola).",
            "ALTA se l’hotspot ha FRP totale ≥ 50 MW, oppure l’indice meteo è molto alto (KBDI ≥ 600 o Fosberg ≥ 50), oppure il tempo è già secco, caldo e ventoso. MEDIA se c’è l’hotspot, o l’indice è molto alto, o la previsione coincide con lo stress. Altrimenti BASSA.",
        ],
        size=10.5,
    )
    y = d.working_range(
        y,
        title="Range KBDI  ·  da 400 il meteo dell’incendio è alto, da 600 molto alto",
        lo=0,
        hi=800,
        span=(400, 800),
        ticks=[(0, "0"), (400, "400"), (600, "600"), (800, "800")],
        note="Fosberg è un’altra scala: ≥ 30 alto, ≥ 50 molto alto. Il solo hotspot accende comunque il punto.",
        ramp="heat",
    )
    d.code(
        y,
        [
            ("firms_hotspots.py  29–34", "CSV Europa 48 h e 24 h, VIIRS e MODIS"),
            ("fire_weather.py  163–170", "fosberg_ffwi_celsius"),
            ("fusion.py  149–171", "hotspot oppure (KBDI/Fosberg alti × meteo o vegetazione)"),
            ("thresholds.py  22–30", "33 °C, 30 km/h, pioggia < 1 mm, FRP 50, KBDI 400/600"),
        ],
    )


def slide_cdi(d: Deck) -> None:
    y = d.new("Indice · siccità", "CDI EDO, prodotto ufficiale")
    y = d.bullets(
        y,
        [
            "Non è una formula di bande. EDO ha già incrociato SPI, anomalia di umidità del suolo e anomalia FAPAR. Il software legge il risultato da WCS, coverage cdiad, con i compagni fpanv e smian.",
            "Il GeoTIFF è categorico, uint8. Le classi del factsheet sono 0 nessuna, 1 watch, 2 warning, 3 alert, 4 recovery, 5 e 6 recuperi temporanei. Non si ricalcola un numero continuo.",
            "La classe 4 non è la più grave: è il recovery. Il software la traduce in una severità interna: alert → 4, warning → 3, watch → 2, recovery → 0. Solo watch, warning e alert sono siccità attiva.",
            "Affidabilità: ufficiale EDO/CEMS. L’unico termine locale è il meteo: pioggia sotto 1 mm e temperatura almeno 33 °C.",
            "Punto solo se la fonte è EDO e la siccità è attiva. Severità 4, oppure 3 con quel meteo → ALTA. Severità 3, oppure 2 con quel meteo → MEDIA. Altrimenti BASSA. Warning e alert (severità ≥ 3) contano anche come stress per l’incendio.",
        ],
        size=10.5,
    )
    y = d.class_chips(
        y,
        title="Classi CDI  ·  in evidenza quelle che accendono il punto",
        cells=[
            ("0", "nessuna", False),
            ("1", "watch", True),
            ("2", "warning", True),
            ("3", "alert", True),
            ("4", "recovery", False),
            ("5", "suolo", False),
            ("6", "vegetaz.", False),
        ],
        note="Solo watch, warning e alert sono siccità attiva. La classe 4 è il recovery e non alza il livello.",
    )
    d.code(
        y,
        [
            ("edo_drought.py  34–51", "classi 0–6; siccità attiva solo 1, 2, 3"),
            ("edo_drought.py  51 e 111", "rank: alert 4, warning 3, watch 2, recovery 0"),
            ("fusion.py  131–147", "punto se ufficiale e attiva; il meteo alza rank 2 e 3"),
            ("thresholds.py  22–24", "tmax 33 °C e pioggia secca < 1 mm"),
        ],
    )


def slide_chl(d: Deck) -> None:
    y = d.new("Indice · clorofilla marina", "Chl-a CMEMS, non più l’NDCI")
    y = d.bullets(
        y,
        [
            "Non è un rapporto di bande Sentinel-2. È la clorofilla-a in mg/m³: Ocean Colour del Mediterraneo, L4 se c’è, altrimenti L3, più il forecast del modello biogeochimico MEDSEA 006_014.",
            "Affidabilità: ufficiale CMEMS. L’NDCI del brief (B05−B04)/(B05+B04) non entra più nel calcolo.",
            "Si guarda il picco tra osservato e previsto. Sopra 1,0 mg/m³ è elevato; da 2,5 è un bloom. Conta anche un aumento del forecast di almeno 0,4 che porti il previsto sopra 1,0.",
            "Incrocio: mare calmo (onda ≤ 0,8 m) o temperatura ≥ 24 °C alzano un bloom ad ALTA. Bloom da solo, o elevato con forecast in crescita, → MEDIA. Solo elevato → BASSA.",
            "Il punto usa la coordinata del campione di monitoraggio, non il centro dell’intera provincia.",
        ],
    )
    y = d.working_range(
        y,
        title="Range clorofilla  ·  da 1 mg/m³ il valore è elevato, da 2,5 è un bloom",
        lo=0,
        hi=4,
        span=(1.0, 4),
        ticks=[(0, "0"), (1, "1"), (2.5, "2,5"), (4, "4")],
        note="Bloom con mare ≤ 0,8 m o T ≥ 24 °C → ALTA. Bloom da solo, o elevato in crescita, → MEDIA.",
        ramp="chl",
    )
    d.code(
        y,
        [
            ("cmems_chl.py  1–5", "Ocean Colour L4/L3 e forecast BGC 006_014"),
            ("fusion.py  261–276", "picco obs/forecast, mare calmo, T, incremento del forecast"),
            ("thresholds.py  39–44", "1,0 e 2,5 mg/m³, +0,4, 24 °C, onda calma 0,8 m"),
        ],
    )


def slide_egms(d: Deck) -> None:
    y = d.new("Indice · suolo", "EGMS ufficiale per la velocità, ERA5 per la pioggia")
    y = d.bullets(
        y,
        [
            "Non c’è una formula di bande. La velocità verticale, in mm/anno, arriva dal CSV EGMS: è il prodotto InSAR ufficiale CLMS, caricato perché l’archivio live chiede un token.",
            "Il Sentinel-1 in dB (10·log10 della retrodiffusione VV) resta un proxy a parte e non sostituisce la velocità EGMS.",
            "L’incrocio predittivo è la velocità negativa con la pioggia: 7 giorni ≥ 25 mm, 30 giorni ≥ 80 mm, un giorno ≥ 40 mm, forecast ≥ 15 mm, oppure suolo ERA5-Land sopra 0,35.",
            "Sul viewer: severità 4 → ALTA; severità almeno 2, o il predittivo attivo, → MEDIA; altrimenti BASSA. Il punto preferisce l’hotspot EGMS, non il solo baricentro.",
            "Senza il pacchetto completo, una media ≤ −3 mm/anno è MEDIA e ≤ −8 è ALTA.",
        ],
    )
    y = d.working_range(
        y,
        title="Range velocità EGMS  ·  il tratto marcato è l’abbassamento che apre il punto",
        lo=-20,
        hi=5,
        span=(-20, -3),
        ticks=[(-20, "−20"), (-8, "−8"), (-3, "−3"), (0, "0"), (5, "+5")],
        note="mm/anno. ≤ −3 MEDIA, ≤ −8 ALTA, se manca il pacchetto. Il negativo è abbassamento.",
        ramp="egms",
    )
    d.code(
        y,
        [
            ("egms.py  1–9", "CSV ufficiale; la previsione è velocità × pioggia ERA5"),
            ("fusion.py  301–329", "severità e driver del predittivo; fallback sulla media"),
            ("thresholds.py  47–54", "−3 e −8 mm/anno; soglie di pioggia e suolo"),
        ],
    )


def slide_runoff(d: Deck) -> None:
    y = d.new("Indice · deflusso", "Morfologia del DEM e formula SCS-CN")
    y = d.bullets(
        y,
        [
            "Monitoraggio, dal Copernicus DEM a circa 30 m: depressioni chiuse (priority-flood, profondità da 1 m), accumulo D8 con soglia 200 celle, TWI, HAND, linee di flusso, isoipse ogni 5 m.",
            "Predittivo: SCS-CN. S = 25400/CN − 254, Ia = 0,2·S, Q = (P − Ia)² / (P − Ia + S) se P supera Ia. Il CN di partenza è un proxy: non c’è la carta di uso del suolo. Lo stato antecedente di umidità arriva da ERA5.",
            "Affidabilità: il DEM è preview; TWI, HAND e Q sono calcoli di screening, non un modello di piena certificato.",
            "Il punto si accende se monitoraggio o predittivo sono attivi. Severità 4, o 3 con i due insieme, → ALTA. Severità 2 o incrocio → MEDIA.",
            "Dove: una goccia per depressione e una per hotspot di TWI, così il viewer mostra il luogo, non solo il centro dell’area.",
        ],
        size=10.5,
        width=560,
    )
    y = d.working_range(
        y,
        title="Range depressione  ·  metri. Il tratto marcato è la soglia legacy del punto",
        lo=0,
        hi=6,
        span=(2, 6),
        ticks=[(0, "0"), (1, "1 m"), (2, "2 m"), (4, "4 m"), (6, "6 m")],
        note="≥ 2 m MEDIA, ≥ 4 m ALTA. Nel pacchetto completo decidono TWI, HAND e Q (10 mm / 25 mm).",
        ramp="heat",
        width=540,
    )
    d.picture(
        ASSETS / "viewer_mappa.png",
        600,
        145,
        330,
        210,
        "Software · gocce = accumuli; il confine è l’area ISTAT",
    )
    d.code(
        y,
        [
            ("hydrology.py  17–24", "pit 1 m, accumulo 200 celle, isoipse 5 / 25 m"),
            ("water_runoff.py  220–228", "scs_runoff_mm: Q = (P−Ia)²/(P−Ia+S)"),
            ("fusion.py  331–380", "un punto per depressione e per hotspot TWI"),
        ],
    )


def slide_coast(d: Deck) -> None:
    y = d.new("Indice · costa", "MNDWI tipo CoastSat e mare Open-Meteo")
    y = d.bullets(
        y,
        [
            "Formula: (B03 − B11) / (B03 + B11), in tile (B03−B11)/(B03+B11−2000). È il verde meno l’infrarosso a onde corte, il rapporto che separa acqua e terra emersa.",
            "Il monitoraggio confronta l’MNDWI della scena attuale con una scena più vecchia (dMNDWI). È un metodo nello stile di CoastSat, non il dataset CoastSat italiano.",
            "Affidabilità: proxy Sentinel-2. Il predittivo è l’altezza d’onda Open-Meteo, massima sui 7 giorni.",
            "Il punto unisce i due. Severità alta, o media con i driver insieme, → ALTA o MEDIA. Senza il pacchetto costa, un’onda da 2 m basta per un punto MEDIA.",
            "La coordinata è il campione di costa, spostato verso il mare rispetto al centro del comune.",
        ],
    )
    y = d.working_range(
        y,
        title="Range MNDWI  ·  il viewer colora −0,6…0,6; l’onda alta apre il punto legacy",
        lo=-1,
        hi=1,
        span=(-0.6, 0.6),
        ticks=[(-1, "−1"), (-0.6, "−0,6"), (0.6, "0,6"), (1, "+1")],
        note="Il tratto è la scala colorata in mappa. Senza il pacchetto costa, un’onda ≥ 2 m dà un punto MEDIA.",
        ramp="ndwi",
    )
    d.code(
        y,
        [
            ("coastal_erosion.py  1–10", "MNDWI CoastSat-like × mare mosso"),
            ("coastal_erosion.py  325–326", "(B03-B11)/(B03+B11-2000)"),
            ("fusion.py  427–461", "dMNDWI o MNDWI × Hs; fallback onda ≥ 2 m"),
            ("thresholds.py  56", "wave_high_m = 2"),
        ],
    )


def slide_meteo(d: Deck) -> None:
    y = d.new("Meteo", "Non è un indice: è il termine con cui gli altri si incrociano")
    y = d.bullets(
        y,
        [
            "Open-Meteo, dati reali: oggi, 7 giorni e archivio dal 1° gennaio fino a oggi meno 7 giorni, fuso Europe/Rome. Non è un bollettino ufficiale.",
            "Tre numeri entrano in quasi tutte le regole: temperatura massima, pioggia, vento. L’onda entra in costa e clorofilla. ERA5 entra in KBDI, suolo e SCS-CN.",
            "Punti propri del meteo: vento da 50 km/h → MEDIA. Pioggia di oggi vicina al massimo giornaliero dello storico recente, e comunque ≥ 15 mm → MEDIA.",
            "Gli eventi da inizio anno (giorno più caldo, più piovoso, raffica, periodo secco) sono gli stessi che il PDF ristampa.",
        ],
        size=11,
        width=560,
    )
    d.picture(
        ASSETS / "pannello_meteo.png",
        600,
        145,
        330,
        210,
        "Software · previsioni, cumulata e eventi da inizio anno",
    )
    d.code(
        y,
        [
            ("meteo.py  230–234", "archivio da 1 gennaio a oggi−7; forecast 8 giorni"),
            ("fusion.py  424–425", "vento ≥ 50 km/h → evidenza meteo"),
            ("fusion.py  466–471", "pioggia vicina al massimo dello storico"),
            ("pdf_builder.py  210–218", "lo stesso pannello viene riscritto nel PDF"),
        ],
    )


def slide_pdf(d: Deck) -> None:
    y = d.new("Report", "Come il software genera il PDF")
    y = d.bullets(
        y,
        [
            "Il PDF non è un’esportazione della pagina. Nasce sul server, da un template, quando il job è completed.",
            "Sequenza: il worker chiude analisi e fusion, poi generate_job_pdf. Se in quel momento Open-Meteo risponde, il pannello meteo nel PDF è riletto; se no, resta la copia del job.",
            "build_screening_pdf scrive, in ordine: testata e badge di maturità (Screening proxy o Dato ufficiale), tabella del contesto, provenienza di ogni layer, meteo, tabella evidenze, errori parziali delle fonti, disclaimer.",
            "Il testo che arriva dal job è ripulito dai caratteri di controllo. Non si incolla HTML dell’utente.",
            "Il file va in Storage con uno SHA-256. Il pulsante print riceve un link firmato, valido 300 secondi, non un file pubblico.",
            "Se il job non è finito, il print non inventa il documento: la API risponde che il report non è pronto.",
        ],
        size=10.5,
    )
    d.code(
        y,
        [
            ("processor.py  57–61", "a job completato chiama generate_job_pdf"),
            ("reports.py  21–48", "rilegge il meteo, costruisce il PDF, salva chiave e SHA-256"),
            ("pdf_builder.py  26–53", "template A4: badge, meta, niente HTML utente"),
            ("pdf_builder.py  138–184", "sezioni 2 evidenze, 3 completezza fonti, 4 disclaimer"),
            ("analysis.py  255–267", "download_path con token; expires_in_seconds dal TTL"),
        ],
    )


def slide_pdf_pages(d: Deck) -> None:
    d.new("Report", "Pagine del PDF che il software ha generato")
    c = d.c
    c.setFillColor(INK)
    c.setFont("Segoe", 9)
    intro = (
        "Estratti di un report reale del 15 dicembre 2026, area di circa 2 426 km². "
        "Non è l’esportazione della schermata: è il template del server."
    )
    c.drawString(28, 418, intro)
    cards = [
        (
            28,
            214,
            ASSETS / "pdf_testata.png",
            "Testata e badge",
            "Dice se il job è live e se i dati sono ufficiali, proxy o misti. Qui il badge è misto.",
        ),
        (
            492,
            214,
            ASSETS / "pdf_contesto.png",
            "1. Contesto analitico",
            "I numeri da cui nascono i punti. NDVI e z-score sono proxy; il CDI è ufficiale.",
        ),
        (
            28,
            18,
            ASSETS / "pdf_evidenze.png",
            "2. Evidenze predittive",
            "Le stesse righe del viewer: modulo, livello, coordinate e la frase dell’incrocio.",
        ),
        (
            492,
            18,
            ASSETS / "pdf_chiusura.png",
            "3 e 4. Fonti e disclaimer",
            "Se una fonte cade resta il nome. Qui il pannello meteo è mancato; il resto del PDF c’è.",
        ),
    ]
    for x, y, path, title, text in cards:
        d.exhibit(x, y, 440, 186, path, title, text)


def slide_viewer(d: Deck) -> None:
    y = d.new("Dal numero al punto", "Come si legge l’elenco sul viewer")
    y = d.bullets(
        y,
        [
            "Ogni riga è un EvidencePoint: modulo, livello, frase, longitudine e latitudine. L’id è l’hash di questi campi, così due depressioni vicine restano due punti.",
            "La frase dice già l’incrocio: per esempio NDVI basso e «proxy S2», oppure EFFIS con i perimetri, oppure TWI e SCS-CN insieme.",
            "ON/OFF cambia solo active. Al giro successivo upsert_evidence tiene quello stato.",
            "La Panoramica non colora il raster: mostra questi punti, con l’icona del modulo, sul satellite di sfondo.",
        ],
        size=11,
        width=520,
    )
    d.picture(
        ASSETS / "viewer_evidenze.png",
        575,
        150,
        355,
        240,
        "Software · Gallipoli: EFFIS, NDVI proxy e dNDVI, con livello e ON",
    )
    d.code(
        y,
        [
            ("fusion.py  15–24", "EvidencePoint: id, lon, lat, level, module, summary, active"),
            ("evidence.py  22 e 57", "insert o update; se la riga c’è, active si conserva"),
            ("analysis.py  31", "il body del PATCH accende o spegne, non cancella"),
        ],
    )


def main() -> None:
    slides = [
        slide_cover,
        slide_purpose,
        slide_output,
        slide_functions,
        slide_fn_a,
        slide_fn_b,
        slide_sec_session,
        slide_sec_edge,
        slide_sast,
        slide_structure,
        slide_sources,
        slide_why,
        slide_timing,
        slide_ndvi,
        slide_dndvi,
        slide_vci,
        slide_ndwi,
        slide_nbr,
        slide_fire,
        slide_cdi,
        slide_chl,
        slide_egms,
        slide_runoff,
        slide_coast,
        slide_meteo,
        slide_pdf,
        slide_pdf_pages,
        slide_viewer,
    ]
    _fonts()
    d = Deck(OUT, len(slides))
    for fn in slides:
        fn(d)
    d.save()
    print(f"{OUT}  pages={d.page}")


if __name__ == "__main__":
    main()
