"""Export current Cursor agent transcript to a readable PDF."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRANSCRIPT = Path.home() / (
    ".cursor/projects/c-Workspace-Dashboard-Area-Comunale/agent-transcripts/"
    "c72e60f9-3d8e-495e-b2c1-191f6e4f884b/"
    "c72e60f9-3d8e-495e-b2c1-191f6e4f884b.jsonl"
)

USER_RE = re.compile(r"<user_query>\s*(.*?)\s*</user_query>", re.DOTALL | re.IGNORECASE)
TS_RE = re.compile(r"<timestamp>\s*(.*?)\s*</timestamp>", re.DOTALL | re.IGNORECASE)
TAG_RE = re.compile(r"</?[a-zA-Z0-9_:-]+>")


def extract_text_parts(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    chunks: list[str] = []
    if isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                t = part.get("text") or ""
                if t.strip():
                    chunks.append(t)
    return "\n".join(chunks)


def clean_user(text: str) -> tuple[str | None, str]:
    ts_m = TS_RE.search(text)
    ts = ts_m.group(1).strip() if ts_m else None
    uq = USER_RE.search(text)
    body = uq.group(1).strip() if uq else TAG_RE.sub("", text).strip()
    return ts, body


def clean_assistant(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    text = TAG_RE.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > 6000:
        text = text[:6000] + "\n\n[… testo assistente troncato per leggibilità PDF …]"
    return text


def esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def load_turns(transcript: Path) -> list[dict]:
    turns: list[dict] = []
    pending: list[str] = []

    def flush() -> None:
        if not pending:
            return
        merged = clean_assistant("\n\n".join(pending))
        pending.clear()
        if not merged:
            return
        if turns and turns[-1]["role"] == "assistant":
            turns[-1]["text"] = clean_assistant(turns[-1]["text"] + "\n\n" + merged)
        else:
            turns.append({"role": "assistant", "text": merged, "ts": None})

    with transcript.open(encoding="utf-8") as fh:
        for line in fh:
            obj = json.loads(line)
            role = obj.get("role")
            if role not in {"user", "assistant"}:
                continue
            raw = extract_text_parts(obj.get("message") or {})
            if not raw.strip():
                continue
            if role == "user":
                flush()
                ts, body = clean_user(raw)
                if body:
                    turns.append({"role": "user", "text": body, "ts": ts})
            else:
                cleaned = clean_assistant(raw)
                if cleaned:
                    pending.append(cleaned)
    flush()
    return turns


def build_pdf(turns: list[dict], out: Path) -> None:
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleIT",
        parent=styles["Title"],
        fontSize=16,
        leading=20,
        spaceAfter=12,
    )
    meta_style = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor="#444444",
        spaceAfter=8,
    )
    user_h = ParagraphStyle(
        "UserH",
        parent=styles["Heading2"],
        fontSize=12,
        textColor="#0B3D91",
        spaceBefore=14,
        spaceAfter=6,
    )
    asst_h = ParagraphStyle(
        "AsstH",
        parent=styles["Heading2"],
        fontSize=12,
        textColor="#1B5E20",
        spaceBefore=10,
        spaceAfter=6,
    )
    body = ParagraphStyle(
        "BodyIT",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        alignment=TA_JUSTIFY,
        spaceAfter=6,
    )
    note = ParagraphStyle(
        "Note",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor="#666666",
    )

    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
        title="Export chat — Dashboard Area Comunale",
        author="Cursor Agent",
    )
    story: list = []
    story.append(Paragraph("Export chat — Dashboard Area Comunale", title_style))
    story.append(
        Paragraph(
            f"Generato: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}<br/>"
            "Sorgente: transcript locale Cursor (sessione progetto)<br/>"
            f"Turni esportati: {len(turns)} "
            "(testo utente/assistente; tool calls omessi)",
            meta_style,
        )
    )
    story.append(
        Paragraph(
            "Nota: ricostruzione dal transcript locale. "
            "Non è l’export nativo UI; messaggi lunghi possono essere truncati.",
            note,
        )
    )
    story.append(Spacer(1, 8))

    for i, turn in enumerate(turns, start=1):
        if turn["role"] == "user":
            label = f"Utente #{i}"
            if turn.get("ts"):
                label += f" — {turn['ts']}"
            story.append(Paragraph(esc(label), user_h))
        else:
            story.append(Paragraph(esc(f"Assistente #{i}"), asst_h))
        story.append(Paragraph(esc(turn["text"]), body))

    doc.build(story)


def main() -> int:
    transcript = DEFAULT_TRANSCRIPT
    if not transcript.is_file():
        print(f"transcript non trovato: {transcript}")
        return 1
    out_dir = ROOT / "Storage" / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = out_dir / f"chat_Dashboard_Area_Comunale_{stamp}.pdf"
    turns = load_turns(transcript)
    build_pdf(turns, out)
    print(out)
    print(f"turns={len(turns)} bytes={out.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
