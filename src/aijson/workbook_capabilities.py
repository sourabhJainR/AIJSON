"""Static adapter capability declarations and cross-format loss matrix."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

ADAPTER_CAPABILITIES: dict[str, dict[str, Any]] = {
    "xlsx": {
        "read": True, "write": True, "streaming": False, "optional_extra": "xlsx",
        "features": {"typed_values": "preserved", "formula_source": "preserved",
                     "styles": "preserved", "conditional_formatting": "preserved",
                     "tables": "preserved", "charts": "preserved_as_chart_xml",
                     "images": "preserved_as_media", "opaque_parts": "byte_preserved_if_unchanged"},
    },
    "ods": {
        "read": True, "write": True, "streaming": False, "optional_extra": "ods",
        "features": {"typed_values": "preserved", "dates": "preserved",
                     "formula_source": "transformed_or_reported", "styles": "partial",
                     "conditional_formatting": "unsupported", "tables": "partial",
                     "charts": "unsupported", "images": "unsupported", "drawings": "unsupported",
                     "data_validation": "unsupported", "defined_names": "unsupported"},
    },
    "xls": {
        "read": True, "write": True, "streaming": False, "optional_extra": "xls",
        "features": {"typed_values": "preserved", "formula_source": "text_only",
                     "styles": "unsupported", "conditional_formatting": "unsupported", "tables": "unsupported",
                     "charts": "unsupported", "images": "unsupported", "data_validation": "unsupported",
                     "defined_names": "unsupported", "macros": "unsupported"},
    },
    "csv": {
        "read": True, "write": True, "streaming": True, "optional_extra": None,
        "features": {"typed_values": "inferred_or_flattened", "formula_source": "text_only",
                     "styles": "unsupported", "conditional_formatting": "unsupported", "tables": "unsupported",
                     "charts": "unsupported", "images": "unsupported", "data_validation": "unsupported",
                     "defined_names": "unsupported", "multiple_sheets": "unsupported"},
    },
    "tsv": {
        "read": True, "write": True, "streaming": True, "optional_extra": None,
        "features": {"typed_values": "inferred_or_flattened", "formula_source": "text_only",
                     "styles": "unsupported", "multiple_sheets": "unsupported"},
    },
    "html": {
        "read": True, "write": True, "streaming": False, "optional_extra": None,
        "features": {"typed_values": "text_or_inferred", "formula_source": "text_only",
                     "styles": "unsupported", "conditional_formatting": "unsupported", "tables": "unsupported",
                     "charts": "unsupported", "images": "unsupported", "data_validation": "unsupported",
                     "defined_names": "unsupported", "active_content": "suppressed"},
    },
    "google-sheets-v4": {
        "read": True, "write": True, "streaming": False, "optional_extra": None,
        "features": {"typed_values": "scalar_subset", "formula_source": "preserved",
                     "grid_properties": "preserved", "formatting": "partial", "conditional_formatting": "unsupported",
                     "tables": "partial", "charts": "unsupported", "images": "unsupported",
                     "data_validation": "unsupported", "defined_names": "unsupported",
                     "transport": "host_injected"},
    },
}


def adapter_capabilities() -> dict[str, dict[str, Any]]:
    """Return a detached description of adapter scope and optional dependencies."""
    return deepcopy(ADAPTER_CAPABILITIES)


def conversion_loss_matrix(source_format: str, target_format: str) -> dict[str, Any]:
    """Compare source and target format support without pretending unsupported fidelity."""
    source = ADAPTER_CAPABILITIES.get(source_format.casefold())
    target = ADAPTER_CAPABILITIES.get(target_format.casefold())
    if source is None or target is None:
        raise ValueError("unknown adapter format")
    features = sorted(set(source["features"]) | set(target["features"]))
    comparison = {}
    for feature in features:
        source_support = source["features"].get(feature, "not_applicable")
        target_support = target["features"].get(feature, "not_applicable")
        if source_support == target_support:
            status = "same_declared_capability"
        elif target_support == "unsupported":
            status = "loss_expected"
        elif target_support in {"partial", "text_only", "scalar_subset",
                                "inferred_or_flattened", "transformed_or_reported"}:
            status = "transformation_or_partial_fidelity"
        elif source_support == "not_applicable":
            status = "target_only"
        else:
            status = "requires_runtime_conversion_report"
        comparison[feature] = {
            "source": source_support, "target": target_support, "status": status,
        }
    return {"source_format": source_format.casefold(),
            "target_format": target_format.casefold(), "features": comparison}
