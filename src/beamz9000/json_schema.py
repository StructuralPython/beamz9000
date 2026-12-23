"""
JSON Schemas for beams as they are written: one beam's mapping (an inline `beam:`
in a `_beam` block, or one entry in a scheme file) and a whole scheme file.

The pydantic models in `beamz9000.scheme` describe a beam after it is normalized
(loads tagged with `type`, aliases resolved), so their own schemas would reject
what authors write. These follow the input forms instead, for editors: they are
strict about key names and fixed choices (the typos an editor should catch) and
lenient about quantities, which are numbers or strings such as "4.5 m".
"""

from __future__ import annotations

from typing import Any

QUANTITY = {"type": ["number", "string"], "description": "A number, or a quantity such as 4.5 m."}
_NULLABLE_QUANTITY = {"type": ["number", "string", "null"]}
LOCATION = {
    "type": ["number", "string"],
    "description": "From the left end; negative from the right end; L is the right end.",
}
SPAN_LOCATION = {
    "if": {"type": "array"},
    "then": {
        "type": "array",
        "prefixItems": [
            {"type": "integer", "title": "span", "description": "The span, from 0."},
            {"type": ["number", "string"], "title": "offset", "description": "Into the span; negative from its end; S is its end."},
        ],
        "minItems": 2,
        "maxItems": 2,
    },
    "else": {"type": "integer", "description": "A span index alone: the end of that span."},
    "description": "[span index, offset], or a span index alone.",
}

_LOAD_COMMON = {
    "case": {"type": ["string", "null"], "description": "Load case; none means already factored."},
    "label": {"type": ["string", "null"], "description": "Replaces the drawn magnitude."},
}
_EXTENT = {
    "loc1": LOCATION, "x1": LOCATION, "loc2": LOCATION, "x2": LOCATION,
    "span_loc1": SPAN_LOCATION, "span_loc2": SPAN_LOCATION,
}
_AT = {"loc": LOCATION, "x": LOCATION, "span_loc": SPAN_LOCATION}


def _body(properties: dict, *, one_of: tuple[str, ...] = (), what: str = "") -> dict:
    body: dict[str, Any] = {
        "type": "object",
        "properties": {**properties, **_LOAD_COMMON},
        "additionalProperties": False,
    }
    if one_of:
        body["anyOf"] = [{"required": [name]} for name in one_of]
        body["errorMessage"] = f"Give the {what}: {', '.join(one_of)}."  # VS Code shows this
    return body


LOAD_BODIES = {
    "point": _body(
        {**_AT, "p": QUANTITY, "mag": QUANTITY, "magnitude": QUANTITY,
         "angle": {"type": "number", "minimum": -90, "maximum": 90, "description": "Degrees from vertical."},
         "alpha": {"type": "number", "minimum": -90, "maximum": 90}},
        one_of=("p", "mag", "magnitude"), what="force",
    ),
    "moment": _body(
        {**_AT, "m": QUANTITY, "mag": QUANTITY, "magnitude": QUANTITY},
        one_of=("m", "mag", "magnitude"), what="moment",
    ),
    "dist": _body(
        {**_EXTENT, "w": QUANTITY, "mag": QUANTITY, "magnitude": QUANTITY,
         "mag1": QUANTITY, "mag2": QUANTITY},
        one_of=("w", "mag", "magnitude", "mag1"), what="line load",
    ),
    "pressure": _body(
        {**_EXTENT, "q": QUANTITY, "mag": QUANTITY, "magnitude": QUANTITY,
         "occupancy": {"type": "string"},
         "trib_width": QUANTITY, "trib": QUANTITY, "trib_width1": QUANTITY, "trib_width2": QUANTITY},
        one_of=("q", "mag", "magnitude", "occupancy"), what="pressure or occupancy",
    ),
}

LOAD = {
    "description": "{point: {...}}, {moment: {...}}, {dist: {...}} or {pressure: {...}}.",
    "type": "object",
    "if": {"required": ["type"]},
    # The tagged form, {type: point, p: ...}, as the models write it.
    "then": {"properties": {"type": {"enum": list(LOAD_BODIES)}}},
    "else": {
        "properties": LOAD_BODIES,
        "additionalProperties": False,
        "minProperties": 1,
        "maxProperties": 1,
    },
}

SUPPORT_TYPES = ["pin", "roller", "fixed", "free", "spring", "rotational_spring"]
SUPPORT_ALIASES = ["pinned", "hinge", "fix", "none", "v_spring", "vertical_spring",
                   "m_spring", "rot_spring"]
SUPPORT = {
    "description": "pin, roller, fixed, free, spring or rotational_spring; a spring may take "
                   "a stiffness: {spring: 12 kN/mm}.",
    "if": {"type": "object"},
    "then": {
        "if": {"required": ["type"]},
        "then": {
            "properties": {"type": {"enum": SUPPORT_TYPES + SUPPORT_ALIASES}, "k": QUANTITY},
            "additionalProperties": False,
        },
        "else": {
            "propertyNames": {"enum": ["spring", "rotational_spring", *SUPPORT_ALIASES[4:]]},
            "additionalProperties": QUANTITY,
            "minProperties": 1,
            "maxProperties": 1,
        },
    },
    "else": {"type": "string", "enum": SUPPORT_TYPES + SUPPORT_ALIASES},
}

RESULT_NAMES = ["forces", "shear", "moment", "deflection", "deflections", "rotation", "rotations",
                "pressure", "soil_pressure", "axial", "axial_force", "reactions", "arrays"]
_NAMES = {"type": "string", "enum": RESULT_NAMES}
_RESULTS_MAP = {
    "type": "object",
    "properties": {
        "diagrams": {
            "if": {"type": "array"}, "then": {"items": _NAMES}, "else": _NAMES,
            "description": "forces (shear and moment), shear, moment, deflection, rotation, "
                           "pressure, axial; reactions and arrays may be listed here too.",
        },
        "reactions": {"type": "boolean", "description": "Draw each support's reactions under it."},
        "arrays": {
            "if": {"type": "boolean"}, "then": {},
            "else": {"type": "integer", "minimum": 2},
            "description": "Keep shear, moment, axial force and deflection at each station, for each "
                           "load combination, in the results (`arrays`, stations as `x`): true for "
                           "the analysis stations, or a number of evenly spaced points, e.g. 1000.",
        },
        "engine": {"enum": ["pycba", "pynite", "auto"], "default": "pycba"},
        "combos": {
            "if": {"type": "array"}, "then": {"items": {"type": "string"}, "minItems": 1},
            "else": {"type": "string"},
            "description": "The load combinations to show; all if not given.",
        },
        "units": {
            "type": "object",
            "properties": {
                "force": {"type": "string", "description": "e.g. kN"},
                "deflection": {"type": "string", "description": "e.g. mm"},
                "force_distance": {"type": "string", "description": "The length in moments and pressures, e.g. m."},
            },
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}
RESULTS = {
    "description": "What to analyse and draw: a list of names, or a mapping.",
    "if": {"type": "object"},
    "then": _RESULTS_MAP,
    "else": {
        "if": {"type": "array"},
        "then": {
            "type": "array",
            "items": {
                "if": {"type": "object"},
                "then": {**_RESULTS_MAP, "minProperties": 1, "maxProperties": 1},
                "else": _NAMES,
            },
        },
        "else": _NAMES,
    },
}

_MODULUS = {
    "if": {"type": "array"},
    "then": {"type": "array", "items": _NULLABLE_QUANTITY, "minItems": 2, "maxItems": 2},
    "else": QUANTITY,
    "description": "[tension, compression], e.g. [null, 5 MPa/m]; one value is the same both ways.",
}
_COMBOS = {
    "type": ["object", "array"],
    "description": "{name: {case: factor}}, e.g. ULS2: {D: 1.25, L: 1.5}; or forces: {...} and deflections: {...}.",
}


SECTION = {
    "type": "object",
    "properties": {
        **_EXTENT,
        "i": {**QUANTITY, "description": "Second moment of area over the section, e.g. 1.04e-2 m**4."},
        "i1": {**QUANTITY, "description": "I at the start, varying linearly to i2."},
        "i2": QUANTITY,
        "ei": {**QUANTITY, "description": "Flexural stiffness over the section, instead of i."},
        "ei1": {**QUANTITY, "description": "EI at the start, varying linearly to ei2."},
        "ei2": QUANTITY,
        "depth": {**QUANTITY, "description": "Depth of a rectangular section, with width: I = width · depth³ / 12."},
        "depth1": {**QUANTITY, "description": "Depth at the start, varying linearly to depth2 (a straight taper)."},
        "depth2": QUANTITY,
        "width": {**QUANTITY, "description": "Width of the rectangular section, with depth."},
    },
    "additionalProperties": False,
    "anyOf": [{"required": [k]} for k in ("i", "i1", "ei", "ei1", "depth", "depth1")],
    "errorMessage": "Give the section's stiffness: i, ei or depth (or i1/i2, ei1/ei2, depth1/depth2).",
    "description": "A region with its own stiffness, placed like a distributed load.",
}


def beam_schema(*, inline: bool = False) -> dict:
    """
    The schema of one beam's mapping. With 'inline' (under a `_beam` block's
    `beam:`), it may also give its `id`.
    """
    properties: dict[str, Any] = {
        "spans": {"type": "array", "items": QUANTITY, "minItems": 1, "description": "Span lengths, left to right."},
        "cantilever": {"enum": ["left", "right", "both", None], "description": "Ends that are free."},
        "e": {**_NULLABLE_QUANTITY, "description": "Modulus of elasticity, e.g. 200 GPa."},
        "i": {**_NULLABLE_QUANTITY, "description": "Second moment of area, e.g. 300e6 mm**4."},
        "ei": {**_NULLABLE_QUANTITY, "description": "Flexural stiffness, instead of e and i."},
        "g": {**_NULLABLE_QUANTITY, "description": "Shear modulus, with a: Timoshenko elements (pycba only)."},
        "a": {**_NULLABLE_QUANTITY, "description": "Shear area, with g: Timoshenko elements (pycba only)."},
        "ga": {**_NULLABLE_QUANTITY, "description": "Shear rigidity, instead of g and a (pycba only)."},
        "depth": {**_NULLABLE_QUANTITY, "description": "Draws the beam as a rectangle to scale."},
        "supports": {
            "if": {"type": "array"},
            "then": {"type": "array", "items": SUPPORT},
            "else": {
                "type": ["object", "null"],
                "propertyNames": {"pattern": r"^\d+$"},
                "additionalProperties": SUPPORT,
            },
            "description": "One per node, or {node index: support} for the nodes that differ.",
        },
        "node_labels": {
            "if": {"type": "array"},
            "then": {"type": "array", "items": {"type": ["string", "null"]}},
            "else": {"enum": ["auto", None]},
            "description": "auto for A, B, C, ..., or one label per node.",
        },
        "labels": {"description": "Another name for node_labels."},
        "loads": {"type": ["array", "null"], "items": LOAD},
        "sections": {
            "type": ["array", "null"],
            "items": SECTION,
            "description": "Regions with their own stiffness (a haunch, a taper, a step), in place of i or ei; pycba engine only.",
        },
        "occupancies": {
            "type": ["object", "array"],
            "description": "{name: {case: pressure}}, e.g. residential: {D: 1.5 kPa, L: 1.9 kPa}.",
        },
        "load_combos": _COMBOS,
        "envelopes": {
            "type": ["object", "array", "null"],
            "additionalProperties": {"type": ["array", "string"], "items": {"type": "string"}},
            "description": "{name: [load combination, ...]}, e.g. Total: [SLS1, SLS2]; each drawn and reported on its own.",
        },
        "foundation": {
            "type": ["object", "null"],
            "properties": {"ks": _MODULUS, "kf": _MODULUS, "width": QUANTITY},
            "additionalProperties": False,
            "description": "An elastic (Winkler) foundation under the whole beam.",
        },
        "results": RESULTS,
        "display": {
            "type": ["object", "null"],
            "properties": {"legend": {"enum": ["auto", "right", "top", "none", True, False]}},
            "additionalProperties": False,
        },
        "_environment": {"type": "string", "description": "The forallpeople environment for quantities."},
    }
    if inline:
        properties["id"] = {"type": "string", "description": "The beam's id: names its results."}
    return {
        "type": "object",
        "properties": properties,
        "required": ["spans"],
        "additionalProperties": False,
    }


def scheme_schema() -> dict:
    """The schema of a scheme file: beams keyed by id, and optionally `_environment`."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "beamz9000 scheme",
        "type": "object",
        "properties": {"_environment": {"type": "string"}},
        "additionalProperties": beam_schema(),
    }
