"""Layer provenance, naming rules, and analysis-ready raster gate."""

from dashboard_engine.provenance.meta import (
    LayerMeta,
    LayerTipo,
    maturity_badge,
    meta_to_dict,
)
from dashboard_engine.provenance.naming import (
    assert_qualified_layer_stem,
    build_layer_filename,
    suggest_layer_id,
)
from dashboard_engine.provenance.raster_gate import is_analysis_ready
from dashboard_engine.provenance.sidecar import (
    load_layer_meta,
    require_layer_meta,
    write_layer_meta,
)

__all__ = [
    "LayerMeta",
    "LayerTipo",
    "assert_qualified_layer_stem",
    "build_layer_filename",
    "is_analysis_ready",
    "load_layer_meta",
    "maturity_badge",
    "meta_to_dict",
    "require_layer_meta",
    "suggest_layer_id",
    "write_layer_meta",
]
