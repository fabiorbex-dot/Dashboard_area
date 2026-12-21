"""YAML/JSON sidecars next to layer files."""

from __future__ import annotations

import json
from pathlib import Path

from dashboard_engine.provenance.meta import LayerMeta

_YAML_KEYS = ("layer", "tipo", "fonte", "data_riferimento", "crs", "unita", "note")


def sidecar_path(layer_path: str | Path) -> Path:
    p = Path(layer_path)
    return p.with_suffix(p.suffix + ".yaml")


def write_layer_meta(layer_path: str | Path, meta: LayerMeta) -> Path:
    """Write mandatory provenance sidecar as YAML (JSON-compatible subset)."""
    path = Path(layer_path)
    if not path.parent.is_dir():
        raise ValueError("parent directory missing")
    data = meta.model_dump(mode="json")
    # Stable key order for human review
    ordered = {k: data.get(k) for k in _YAML_KEYS if k in data and data.get(k) is not None}
    text = _to_simple_yaml(ordered)
    out = sidecar_path(path)
    out.write_text(text, encoding="utf-8")
    # Also JSON twin for machine consumers
    path.with_suffix(path.suffix + ".json").write_text(
        json.dumps(ordered, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return out


def load_layer_meta(layer_path: str | Path) -> LayerMeta | None:
    path = Path(layer_path)
    yaml_p = sidecar_path(path)
    json_p = path.with_suffix(path.suffix + ".json")
    raw: dict | None = None
    if yaml_p.is_file():
        raw = _from_simple_yaml(yaml_p.read_text(encoding="utf-8"))
    elif json_p.is_file():
        raw = json.loads(json_p.read_text(encoding="utf-8"))
    if not raw:
        return None
    return LayerMeta.model_validate(raw)


def require_layer_meta(layer_path: str | Path) -> LayerMeta:
    meta = load_layer_meta(layer_path)
    if meta is None:
        raise ValueError(f"metadati provenienza mancanti per {layer_path}")
    return meta


def _to_simple_yaml(data: dict) -> str:
    lines = ["# Layer provenance — obbligatorio", "# tipo: proxy | ufficiale | preview"]
    for key, value in data.items():
        if value is None:
            continue
        if isinstance(value, str) and ("#" in value or ":" in value or "\n" in value):
            escaped = value.replace('"', '\\"')
            lines.append(f'{key}: "{escaped}"')
        else:
            lines.append(f"{key}: {value}")
    return "\n".join(lines) + "\n"


def _from_simple_yaml(text: str) -> dict:
    out: dict = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if ":" not in s:
            continue
        key, _, rest = s.partition(":")
        key = key.strip()
        val = rest.strip()
        if val.startswith('"') and val.endswith('"'):
            val = val[1:-1].replace('\\"', '"')
        out[key] = val
    return out
