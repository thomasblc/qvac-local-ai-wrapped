#!/usr/bin/env python3
"""Regenerate schema/wrapped.schema.json from the vocabularies in wrapped.py.

Run after changing a vocabulary (families, runtimes, tools...). The schema is
the contract: wrapped.py validates against it and the template trusts it.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import wrapped as w  # noqa: E402

COUNT = {"type": "integer", "minimum": 0, "maximum": 1000000000000}


def obj(props, required=None):
    return {"type": "object", "additionalProperties": False,
            "required": required if required is not None else list(props), "properties": props}


schema = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": w.SCHEMA_ID,
    "title": "Local AI Wrapped 2026 data",
    "description": "Aggregates of local AI use only. No paths, file names, names, emails, URLs, keys, "
                   "prompts or free text: every string comes from a fixed list.",
    **obj({
        "schema": {"const": w.SCHEMA_ID},
        "year": {"type": "integer", "minimum": 2026, "maximum": 2026},
        "generated": {"type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}$", "maxLength": 10},
        "collector": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$", "maxLength": 12},
        "persona": {"enum": w.PERSONAS},
        "local_models": obj({
            "measured": {"type": "boolean"},
            "count": COUNT,
            "gb": {"type": "number", "minimum": 0, "maximum": 1000000},
            "families": {"type": "array", "maxItems": 3, "items": obj({
                "name": {"enum": w.FAMILY_NAMES},
                "count": COUNT,
            })},
            "runtimes": {"type": "array", "maxItems": len(w.RUNTIMES), "uniqueItems": True,
                         "items": {"enum": w.RUNTIMES}},
        }),
        "local_inference": obj({
            "measured": {"type": "boolean"},
            "sessions": COUNT,
            "requests": COUNT,
            "tokens": COUNT,
            "tools": {"type": "array", "maxItems": len(w.TOOLS), "uniqueItems": True, "items": {"enum": w.TOOLS}},
        }),
        "kept_local": obj({
            "measured": {"type": "boolean"},
            "tokens": COUNT,
            "text_mb": {"type": "number", "minimum": 0, "maximum": 100000000},
        }),
        "qvac": obj({
            "measured": {"type": "boolean"},
            "projects": COUNT,
            "engines": {"type": "array", "maxItems": len(w.ENGINE_NAMES), "uniqueItems": True,
                        "items": {"enum": w.ENGINE_NAMES}},
            "fabric": {"type": "boolean"},
            "cli": {"type": "boolean"},
            "fabric_source": {"type": "boolean"},
        }),
        "rhythm": obj({
            "measured": {"type": "boolean"},
            "active_days": {"type": "integer", "minimum": 0, "maximum": 366},
            "longest_streak": {"type": "integer", "minimum": 0, "maximum": 366},
            "peak_hour": {"type": ["integer", "null"], "minimum": 0, "maximum": 23},
            "busiest_month": {"type": ["integer", "null"], "minimum": 1, "maximum": 12},
            "weekly": {"type": "array", "minItems": 53, "maxItems": 53,
                       "items": {"type": "integer", "minimum": 0, "maximum": 7}},
        }),
        "sources": {"type": "array", "maxItems": len(w.SOURCES), "uniqueItems": True,
                    "items": {"enum": w.SOURCES}},
    }),
}

out = ROOT / "schema" / "wrapped.schema.json"
out.write_text(json.dumps(schema, indent=2) + "\n")
print("Wrote", out)
