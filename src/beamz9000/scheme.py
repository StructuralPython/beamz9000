"""
Pydantic models for the beam scheme YAML format.

A scheme file maps beam ids to beam definitions. Values may be plain numbers
(any consistent unit system) or, when the file names a forallpeople environment
with `_environment: structural` (for example), quantity strs like "4500 mm"::

    _environment: structural
    B1:
      spans: [4500 mm, 2500 mm]
      cantilever: right
      loads:
        - point: {p: 15 kN, span_loc: [1, 1250 mm], case: L}
        - dist: {mag: 2.5 kN/m, case: D}

Conventions
-----------
- Locations are measured from the left end of the beam.
- A negative `loc` is measured back from the right end, and `L`
  means the right end. A negative span offset is measured back from the end of
  that span, and `S` means the end of the span.
- `span_loc: [i, offset]` locates a point within span i (0-based). A bare
  integer `span_loc: i` means the end of span i.
- Positive force magnitudes act downward (gravity). Positive moments are
  counter-clockwise. A point load's `angle` (degrees from vertical) tilts its
  tail counter-clockwise about its tip when positive.
- A load without a `case` is an already-factored load.
"""

from __future__ import annotations

import difflib
import pathlib
import re
import warnings
from functools import cached_property
from typing import Annotated, Any, Literal, Optional, Union

import yaml
from pydantic import (
    AfterValidator,
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from beamz9000 import units
from beamz9000.units import Value

ENVIRONMENT_KEY = "_environment"
# The forallpeople environment quantity strs are parsed in when none is named.
DEFAULT_ENVIRONMENT = "structural"


def _kind(kind: str):
    return AfterValidator(lambda v: units.check_kind(v, kind))


# A plain number or a Physical of the named kind.
Length = Annotated[Any, _kind("length")]
Force = Annotated[Any, _kind("force")]
LineLoad = Annotated[Any, _kind("line_load")]
Pressure = Annotated[Any, _kind("pressure")]
Moment = Annotated[Any, _kind("moment")]
Modulus = Annotated[Any, _kind("modulus")]
Inertia = Annotated[Any, _kind("inertia")]
Stiffness = Annotated[Any, _kind("stiffness")]
Area = Annotated[Any, _kind("area")]
ShearRigidity = Annotated[Any, _kind("shear_rigidity")]
SubgradeModulus = Annotated[Any, _kind("subgrade_modulus")]
FoundationModulus = Annotated[Any, _kind("foundation_modulus")]


def _location(value: Any) -> Any:
    if value == "L":
        return value
    return units.check_kind(value, "length")


def _span_location(value: Any) -> Any:
    """Normalizes a span location to (span index, offset or 'S')."""
    if units.is_number(value) and int(value) == value:
        return (int(value), "S")
    if isinstance(value, (list, tuple)) and len(value) == 2:
        idx, offset = value
        if not (units.is_number(idx) and int(idx) == idx):
            raise ValueError(f"the span index in {list(value)} must be an integer")
        if offset != "S":
            offset = units.check_kind(offset, "length")
        return (int(idx), offset)
    raise ValueError(
        f"a span location is [span index, offset] or a span index alone, got {value!r}"
    )


# A global location: a length (negative from the right end) or "L".
Location = Annotated[Any, AfterValidator(_location)]
# (span index, offset or "S"); a bare index means the end of that span.
SpanLocation = Annotated[Any, AfterValidator(_span_location)]

SupportType = Literal["pin", "roller", "fixed", "free", "spring", "rotational_spring"]
_SUPPORT_ALIASES = {
    "pinned": "pin", "hinge": "pin", "fix": "fixed", "none": "free",
    "v_spring": "spring", "vertical_spring": "spring",
    "m_spring": "rotational_spring", "rot_spring": "rotational_spring",
}
Diagram = Literal["moment", "shear", "deflection", "rotation", "pressure", "axial"]


class _Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", populate_by_name=True, arbitrary_types_allowed=True
    )


def _single_key_items(value: Any, what: str) -> Any:
    """
    Merges a list of single-key mappings (`- name: {...}`) into one mapping.
    A mapping is returned as is.
    """
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        merged = {}
        for item in value:
            if not isinstance(item, dict) or len(item) != 1:
                raise ValueError(f"each item in {what} must be a single `name: ...` mapping, got {item!r}")
            (key, val), = item.items()
            if key in merged:
                raise ValueError(f"{key!r} appears twice in {what}")
            merged[key] = val
        return merged
    raise ValueError(f"{what} must be a mapping or a list of `name: ...` mappings")


# --- Loads -----------------------------------------------------------------


class _Load(_Model):
    case: Optional[str] = Field(None, description="Load case; None means already factored.")
    label: Optional[str] = Field(None, description="Overrides the drawn magnitude label.")


class _PointLike(_Load):
    loc: Optional[Location] = Field(None, validation_alias=AliasChoices("loc", "x"))
    span_loc: Optional[SpanLocation] = None

    @model_validator(mode="after")
    def _one_location(self):
        if (self.loc is None) == (self.span_loc is None):
            raise ValueError("give exactly one of `loc` (alias `x`) or `span_loc`")
        return self


class PointLoad(_PointLike):
    """
    A concentrated force. Positive acts downward. `angle` is in degrees from
    vertical: positive tilts the arrow's tail counter-clockwise about its tip.
    """

    type: Literal["point"] = "point"
    mag: Force = Field(validation_alias=AliasChoices("mag", "magnitude", "p"))
    angle: float = Field(0.0, ge=-90, le=90, validation_alias=AliasChoices("angle", "alpha"))


class MomentLoad(_PointLike):
    """A concentrated moment. Positive is counter-clockwise."""

    type: Literal["moment"] = "moment"
    mag: Moment = Field(validation_alias=AliasChoices("mag", "magnitude", "m"))


class _Region(_Model):
    """A region of the beam. With no start or end given it covers the whole beam."""

    loc1: Optional[Location] = Field(None, validation_alias=AliasChoices("loc1", "x1"))
    loc2: Optional[Location] = Field(None, validation_alias=AliasChoices("loc2", "x2"))
    span_loc1: Optional[SpanLocation] = None
    span_loc2: Optional[SpanLocation] = None

    @model_validator(mode="after")
    def _one_location_each(self):
        for n in ("1", "2"):
            if getattr(self, f"loc{n}") is not None and getattr(self, f"span_loc{n}") is not None:
                raise ValueError(f"give at most one of `loc{n}` (alias `x{n}`) or `span_loc{n}`")
        return self


class _Extent(_Region, _Load):
    """A load over a region. With no start or end given it covers the whole beam."""


def _uniform(names: tuple[str, str], *aliases: str):
    """Spreads a single uniform value (under any of 'aliases') to both 'names'."""

    def spread(data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        found = [a for a in aliases if a in data]
        if not found:
            return data
        if len(found) > 1 or any(n in data for n in names):
            raise ValueError(f"give either `{found[0]}` or `{names[0]}`/`{names[1]}`, not both")
        data = dict(data)
        value = data.pop(found[0])
        return {**data, names[0]: value, names[1]: value}

    return spread


class DistLoad(_Extent):
    """A uniform (`mag`) or linearly varying (`mag1` -> `mag2`) line load."""

    type: Literal["dist"] = "dist"
    mag1: LineLoad
    mag2: Optional[LineLoad] = None

    @model_validator(mode="before")
    @classmethod
    def _spread_uniform(cls, data):
        return _uniform(("mag1", "mag2"), "mag", "magnitude", "w")(data)

    @model_validator(mode="after")
    def _default_mag2(self):
        if self.mag2 is None:
            self.mag2 = self.mag1
        return self


class PressureLoad(_Extent):
    """
    An area load over a tributary width, giving a line load of
    mag × trib_width that may vary from trib_width1 to trib_width2.

    `mag` may name an occupancy instead of a pressure: the load then stands for
    one pressure per load case in that occupancy (or only `case`, if given).
    """

    type: Literal["pressure"] = "pressure"
    mag: Union[Pressure, str] = Field(
        validation_alias=AliasChoices("mag", "magnitude", "q", "occupancy")
    )
    trib_width1: Length
    trib_width2: Optional[Length] = None

    @model_validator(mode="before")
    @classmethod
    def _spread_uniform(cls, data):
        return _uniform(("trib_width1", "trib_width2"), "trib_width", "trib")(data)

    @model_validator(mode="after")
    def _default_trib2(self):
        if self.trib_width2 is None:
            self.trib_width2 = self.trib_width1
        return self

    @property
    def occupancy(self) -> Optional[str]:
        return self.mag if isinstance(self.mag, str) else None


def _tag_load(value: Any) -> Any:
    """Turns `{point: {...}}` into `{type: point, ...}` for the discriminated union."""
    if isinstance(value, dict) and "type" not in value and len(value) == 1:
        (kind, body), = value.items()
        return {"type": kind, **(body or {})}
    return value


Load = Annotated[
    Annotated[
        Union[PointLoad, MomentLoad, DistLoad, PressureLoad],
        Field(discriminator="type"),
    ],
    BeforeValidator(_tag_load),
]


# --- Combinations, occupancies, results -----------------------------------------


def _combo(value: Any) -> Any:
    """
    Normalizes a load combination to {case: factor}. Accepted forms:
    `{name: D, factor: 1.4}`, a list of those, or `{D: 1.25, L: 1.5}`.
    """
    if isinstance(value, dict) and set(value) == {"name", "factor"}:
        return {value["name"]: value["factor"]}
    if isinstance(value, list):
        merged = {}
        for item in value:
            merged.update(_combo(item))
        return merged
    return value


# Combination groups: each result is enveloped over one group's combinations.
COMBO_GROUPS = ("forces", "deflections")
_GROUP_ALIASES = {"forces": "forces", "force": "forces", "deflections": "deflections", "deflection": "deflections"}
def _envelope_map(value: Any) -> Any:
    """`envelopes` as {name: [combination, ...]}: a list of single-key items is read like a mapping."""
    if value is None or value == "...":
        return value
    if isinstance(value, list):
        value = _single_key_items(value, "envelopes")
    if not isinstance(value, dict):
        raise ValueError("`envelopes` is a mapping of {name: [load combination, ...]}, "
                         f"e.g. {{Total: [SLS1, SLS2]}}, not {value!r}")
    out = {}
    for name, combos in value.items():
        if isinstance(combos, str):
            combos = [combos]
        if not isinstance(combos, list) or not all(isinstance(c, str) for c in combos):
            raise ValueError(f"envelope {name!r} is a list of load combination names, not {combos!r}")
        out[str(name)] = list(dict.fromkeys(combos))
    return out


# The group each result is enveloped over.
QUANTITY_GROUP = {"shear": "forces", "moment": "forces", "reactions": "forces", "pressure": "forces", "axial": "forces",
                  "deflection": "deflections", "rotation": "deflections"}


def _combo_map(value: Any, what: str) -> dict[str, dict[str, float]]:
    return {k: _combo(v) for k, v in _single_key_items(value, what).items()}


class Section(_Region):
    """
    A region of the beam with its own stiffness, in place of the beam's `i` (or
    `ei`): constant (`i`, `ei` or `depth`) or varying linearly from end 1 to end
    2 (`i1` -> `i2`, `ei1` -> `ei2`, or `depth1` -> `depth2`, where I = width ·
    depth³ / 12 and so EI varies as the cube). Placed like a distributed load.
    Analysed by the pycba engine only.
    """

    i1: Optional[Inertia] = None
    i2: Optional[Inertia] = None
    ei1: Optional[Stiffness] = None
    ei2: Optional[Stiffness] = None
    depth1: Optional[Length] = None
    depth2: Optional[Length] = None
    width: Optional[Length] = Field(None, description="With `depth`: the width of a rectangular section.")

    @model_validator(mode="before")
    @classmethod
    def _spread_uniform(cls, data):
        for names, alias in ((("i1", "i2"), "i"), (("ei1", "ei2"), "ei"), (("depth1", "depth2"), "depth")):
            data = _uniform(names, alias)(data)
        return data

    @model_validator(mode="after")
    def _one_stiffness(self):
        given = [k for k in ("i", "ei", "depth") if getattr(self, f"{k}1") is not None or getattr(self, f"{k}2") is not None]
        if len(given) != 1:
            raise ValueError(
                "give the section's stiffness one way: `i` (or `i1` and `i2`), `ei` (or `ei1` and `ei2`), "
                "or `depth` (or `depth1` and `depth2`) with `width`"
                + (f"; got {', '.join(f'`{k}`' for k in given)}" if given else "")
            )
        kind = given[0]
        a, b = getattr(self, f"{kind}1"), getattr(self, f"{kind}2")
        if (a is None) != (b is None):
            missing = f"{kind}1" if a is None else f"{kind}2"
            raise ValueError(f"give `{missing}` too, or a single `{kind}` for a constant section")
        for v in (a, b):
            if units.si(v) <= 0:
                raise ValueError(f"`{kind}` must be positive, got {units.label(v)}")
        if kind == "depth" and self.width is None:
            raise ValueError("a section given by `depth` needs its `width` (I = width · depth³ / 12)")
        if kind != "depth" and self.width is not None:
            raise ValueError("`width` goes with `depth`; leave it out for `i` or `ei`")
        if self.width is not None and units.si(self.width) <= 0:
            raise ValueError(f"`width` must be positive, got {units.label(self.width)}")
        return self

    @property
    def kind(self) -> Literal["i", "ei", "depth"]:
        return "i" if self.i1 is not None else "ei" if self.ei1 is not None else "depth"


class ResolvedSection(_Model):
    """A section with resolved locations; `ei1`, `ei2` at its ends (EI is linear, or cubic for depth)."""

    index: int = Field(description="Position of the section in `sections`.")
    x1: Value
    x2: Value
    ei1: Value
    ei2: Value
    cubic: bool = Field(False, description="True for a section by depth: EI varies as the cube of a linear depth.")

    def ei_at(self, x: float) -> float:
        """EI (SI) at the global position x (m), inside the section."""
        x1, x2 = units.si(self.x1), units.si(self.x2)
        t = (x - x1) / (x2 - x1)
        a, b = units.si(self.ei1), units.si(self.ei2)
        if not self.cubic:
            return a + (b - a) * t
        # EI ∝ depth³, with depth linear: interpolate the cube root.
        ca, cb = a ** (1 / 3), b ** (1 / 3)
        return (ca + (cb - ca) * t) ** 3


class LoadCombos(_Model):
    """
    Load combinations by result group, each {name: {case: factor}}. `forces`
    combinations envelope reactions, shear and moment; `deflections`
    combinations envelope deflection and rotation.

    A plain list (or mapping) of combinations applies to both groups. With
    `forces:` and/or `deflections:` subkeys, each group has its own.
    """

    forces: dict[str, dict[str, float]] = Field(default_factory=dict)
    deflections: dict[str, dict[str, float]] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _groups(cls, data):
        if isinstance(data, LoadCombos) or data is None:
            return data or {}
        if isinstance(data, dict) and data and set(data) <= set(_GROUP_ALIASES):
            out = {}
            for key, value in data.items():
                group = _GROUP_ALIASES[key]
                if group in out:
                    raise ValueError(f"load_combos names {group!r} twice")
                out[group] = _combo_map(value, f"load_combos: {key}")
            return out
        combos = _combo_map(data, "load_combos")
        return {"forces": combos, "deflections": dict(combos)}

    def __bool__(self) -> bool:
        return bool(self.forces or self.deflections)

    def group(self, name: str) -> dict[str, dict[str, float]]:
        """The combinations of group 'name' (forces or deflections)."""
        return getattr(self, name)

    def for_quantity(self, quantity: str) -> dict[str, dict[str, float]]:
        """The combinations a result (shear, moment, reactions, deflection, rotation) is enveloped over."""
        return self.group(QUANTITY_GROUP[quantity])


# What may be listed under `results`, and the diagrams each one asks for.
_RESULT_NAMES = {
    "forces": ["shear", "moment"],
    "shear": ["shear"],
    "moment": ["moment"],
    "deflection": ["deflection"],
    "deflections": ["deflection"],
    "rotation": ["rotation"],
    "rotations": ["rotation"],
    "pressure": ["pressure"],
    "soil_pressure": ["pressure"],
    "axial": ["axial"],
    "axial_force": ["axial"],
    "reactions": [],  # Not a diagram: sets `reactions`.
    "arrays": [],  # Not a diagram: sets `arrays`.
}

# The results `arrays` holds, each analysed whether or not it is drawn.
ARRAY_QUANTITIES = ("shear", "moment", "axial", "deflection")
# The fewest stations `arrays: <n>` may ask for: both ends of the beam.
MIN_ARRAY_POINTS = 2
# The names that set a flag of `Results` rather than naming diagrams.
_RESULT_FLAGS = ("reactions", "arrays")


def _did_you_mean(word: Any, choices) -> str:
    """'Did you mean `x`? ' when 'word' is close to one of 'choices', else ''."""
    if not isinstance(word, str):
        return ""
    lower = {str(c).lower(): c for c in choices}
    close = difflib.get_close_matches(word.strip().lower(), list(lower), n=1, cutoff=0.6)
    return f"Did you mean `{lower[close[0]]}`? " if close else ""


_RESULTS_FORMS = (
    "`results` is a list of names, e.g. `results: [forces, deflections, reactions]` or "
    "`results: [{arrays: 1000}, forces]`, or a mapping, e.g. `results: {diagrams: [forces, "
    "deflections], reactions: true, combos: [ULS1], units: {force: kN}}`"
)


def _diagram_names(value: Any) -> Any:
    """Expands result names (`forces`, `deflections`, ...) to diagram names, in order."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return value
    out = []
    for name in value:
        key = name.strip().lower() if isinstance(name, str) else name
        if key not in _RESULT_NAMES:
            raise ValueError(
                f"unknown result {name!r}; the names are {', '.join(_RESULT_NAMES)}. "
                f"{_did_you_mean(key, _RESULT_NAMES)}To show only some load combinations, use the "
                "mapping form: `results: {diagrams: [forces], combos: [ULS1]}`"
            )
        out += [d for d in _RESULT_NAMES[key] if d not in out]
    return out


class Results(_Model):
    """
    What to analyse and draw. Anything listed means the beam is analysed:
    diagrams below the beam, the reactions under each support if `reactions`
    is listed, and, if `arrays` is listed, the values along the beam of shear,
    moment, axial force and deflection in each load combination, for reports
    (see `beamz9000.results`).
    """

    diagrams: Annotated[list[Diagram], BeforeValidator(_diagram_names)] = Field(
        default_factory=list,
        description="Diagrams to draw below the beam: forces (shear and moment), shear, "
        "moment, deflection(s), rotation(s), pressure (the soil pressure under a beam on a "
        "`foundation`).",
    )
    reactions: bool = Field(False, description="Draw each support's reactions under it.")
    arrays: Union[StrictBool, StrictInt] = Field(
        False, description="Keep the values of shear, moment, axial force and deflection at each "
        "station along the beam, for each load combination and their envelopes, in the results "
        "(`arrays`, with the stations as `x`). `true` keeps the analysis stations (evenly spaced, plus a pair either "
        "side of each support and point load); a number of points, e.g. `arrays: 1000`, keeps "
        "that many evenly spaced stations, both ends included. Nothing more is drawn.",
    )
    engine: Literal["pycba", "pynite", "auto"] = Field(
        "pycba", description="Analysis engine: pycba (the default, through pycba-tools), pynite "
        "(through pynite-tools), or auto (pycba if installed, else pynite).",
    )
    combos: Optional[list[str]] = Field(
        None, description="Combinations to show; all of them if not given."
    )
    units: dict[str, str] = Field(
        default_factory=dict,
        description="Display units for the results: `force` (e.g. kN), `deflection` (e.g. mm) and "
        "`force_distance`, the length in moment and pressure units (m gives kN·m and kPa). Any "
        "left out are chosen from the units the beam is written in.",
    )

    @field_validator("units", mode="before")
    @classmethod
    def _check_units(cls, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("`units` is a mapping, e.g. {force: kN, deflection: mm, force_distance: m}")
        out = {}
        for key, unit in value.items():
            kind = units.RESULT_UNIT_KEYS.get(key)
            if kind is None:
                raise ValueError(
                    f"`units` takes {', '.join(units.RESULT_UNIT_KEYS)}, not {key!r}"
                )
            allowed = units.RESULT_UNITS[kind]
            if not isinstance(unit, str) or unit.strip() not in allowed:
                raise ValueError(f"`units: {key}` is one of {', '.join(allowed)}, not {unit!r}")
            out[key] = unit.strip()
        return out

    @field_validator("arrays", mode="before")
    @classmethod
    def _check_arrays(cls, value):
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, int) or value < MIN_ARRAY_POINTS:
            raise ValueError(
                "`arrays` is true (the analysis stations) or a number of evenly spaced points, at "
                f"least {MIN_ARRAY_POINTS}, e.g. `arrays: 1000`; not {value!r}"
            )
        return value

    @model_validator(mode="before")
    @classmethod
    def _merge_items(cls, data):
        # `results: [forces, deflections]` names the diagrams. `- diagrams: [...]`
        # (a list of single-key items) is read like a mapping.
        if isinstance(data, Results):
            return data
        if isinstance(data, str):
            data = [data]
        if isinstance(data, list):
            if all(isinstance(item, str) for item in data):
                data = {"diagrams": data}
            elif all(isinstance(item, str) or (isinstance(item, dict) and len(item) == 1) for item in data):
                # Names and `name: value` items, e.g. `[{arrays: 1000}, forces, deflections]`:
                # the names are diagrams (or flags), listed after any `diagrams:` item.
                names = [item for item in data if isinstance(item, str)]
                data = _single_key_items([item for item in data if isinstance(item, dict)], "results")
                if names:
                    listed = data.get("diagrams", [])
                    listed = [listed] if isinstance(listed, str) else listed
                    if not isinstance(listed, list):
                        raise ValueError(f"`diagrams` is a list of names, not {listed!r}")
                    data = {**data, "diagrams": [*listed, *names]}
            else:
                raise ValueError(f"{_RESULTS_FORMS}, not a list mixing the two: {data!r}")
        if not isinstance(data, dict):
            raise ValueError(f"{_RESULTS_FORMS}, not {data!r}")
        unknown = [k for k in data if k not in cls.model_fields]
        if unknown:
            key = unknown[0]
            hint = _did_you_mean(key, cls.model_fields)
            if not hint and isinstance(key, str) and key.strip().lower() in _RESULT_NAMES:
                hint = f"`{key}` is a diagram: list it under `diagrams`. "
            elif not hint and key == "load_combos":
                hint = "Did you mean `combos`? "
            raise ValueError(f"`results` takes {', '.join(cls.model_fields)}, not `{key}`. {hint}".rstrip())
        if "diagrams" in data:
            # `reactions` and `arrays` may be listed with the diagrams.
            names = [data["diagrams"]] if isinstance(data["diagrams"], str) else data["diagrams"]
            if isinstance(names, list):
                for flag in _RESULT_FLAGS:
                    listed = [n for n in names if isinstance(n, str) and n.strip().lower() == flag]
                    if listed:
                        names = [n for n in names if n not in listed]
                        # A value given too (`arrays: 1000`) is kept.
                        data = {**data, "diagrams": names, flag: data.get(flag) or True}
        if data and not data.get("diagrams") and not any(data.get(f) is not None and data.get(f) is not False for f in _RESULT_FLAGS):
            raise ValueError(
                "`results` asks for nothing to show: name the diagrams, e.g. "
                "`results: {diagrams: [forces, deflections], ...}`, and/or `reactions: true` "
                "or `arrays: true`"
            )
        return data

    @field_validator("combos", mode="before")
    @classmethod
    def _check_combos(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"`combos` is a list of load combination names, e.g. [ULS1, SLS], not {value!r}")
        if not value:
            raise ValueError("`combos` names no combinations; leave it out to show all of them")
        return value

    @property
    def requested(self) -> bool:
        """True if anything is listed, so the beam is analysed."""
        return bool(self.diagrams) or self.reactions or bool(self.arrays)

    @property
    def array_points(self) -> Optional[int]:
        """The number of evenly spaced stations `arrays` asks for; None for the analysis stations."""
        return None if isinstance(self.arrays, bool) else self.arrays

    @property
    def quantities(self) -> list[str]:
        """The results to analyse: the diagrams, then those `arrays` adds."""
        extra = ARRAY_QUANTITIES if self.arrays else ()
        return [*self.diagrams, *(q for q in extra if q not in self.diagrams)]


# --- Resolved loads ---------------------------------------------------------


class ResolvedLoad(_Model):
    """A load with its location(s) resolved to distances from the left end."""

    kind: Literal["point", "moment", "line"]
    source: Literal["point", "moment", "dist", "pressure"]
    index: int = Field(description="Position of the source load in `loads`.")
    case: Optional[str]
    occupancy: Optional[str] = None
    x1: Value
    x2: Optional[Value] = None
    mag1: Value
    mag2: Optional[Value] = None
    label: Optional[str] = None
    pressure: Optional[Value] = Field(None, description="For pressure loads: the area load.")
    trib1: Optional[Value] = Field(None, description="For pressure loads: the tributary width at x1.")
    trib2: Optional[Value] = Field(None, description="For pressure loads: the tributary width at x2.")
    angle: float = Field(0.0, description="For point loads: degrees from vertical.")


# --- Supports -----------------------------------------------------------------


class Support(_Model):
    """
    A support at a node. Springs may give a stiffness `k`: force per length
    for a `spring`, moment per radian for a `rotational_spring`. A rotational
    spring also restrains translation, like a pin.
    """

    type: SupportType
    k: Optional[Any] = None

    @model_validator(mode="after")
    def _check_k(self):
        if self.k is not None:
            if self.type not in ("spring", "rotational_spring"):
                raise ValueError(f"only springs take a stiffness `k`, not a {self.type}")
            units.check_kind(self.k, self.type)
        return self


def _support_item(value: Any) -> Any:
    """
    Normalizes a support to {type, k}. Accepted forms: "pin", {type: spring,
    k: 5 kN/mm}, or {spring: 5 kN/mm}.
    """
    if isinstance(value, Support):
        return value
    if isinstance(value, str):
        value = {"type": value}
    elif isinstance(value, dict) and "type" not in value and len(value) == 1:
        (kind, k), = value.items()
        value = {"type": kind, "k": k}
    if isinstance(value, dict) and isinstance(value.get("type"), str):
        kind = value["type"].strip().lower()
        value = {**value, "type": _SUPPORT_ALIASES.get(kind, kind)}
    return value


SupportIn = Annotated[Support, BeforeValidator(_support_item)]


# --- Foundation -------------------------------------------------------------------


def _modulus_pair(value: Any) -> Any:
    """A modulus as [tension, compression]; one value is the same both ways."""
    if value is None or isinstance(value, (list, tuple)):
        return value
    if isinstance(value, str):
        return value  # Left for the kind check to explain.
    return [units.scale(value, -1), value]


class Foundation(_Model):
    """
    An elastic (Winkler) foundation under the whole beam, such as the soil
    under a strip footing. Give its modulus as `[tension, compression]`:

    - `ks`, a subgrade modulus (pressure per length, e.g. 5 MPa/m), with the
      beam's `width`: the beam sees ks × width;
    - or `kf`, the modulus per length of beam (force per length per length).

    The compression modulus is positive. The tension modulus is written
    negative for a foundation that also holds the beam down, or null for a
    compression-only foundation, which the beam lifts off. One value is the
    same both ways (a linear foundation). A tension modulus smaller than the
    compression modulus (e.g. [-2 MPa/m, 5 MPa/m]) needs the pycba engine.
    """

    ks: Optional[Annotated[list[Optional[SubgradeModulus]], BeforeValidator(_modulus_pair)]] = Field(
        None, description="Subgrade modulus [tension, compression], e.g. [null, 5 MPa/m]; needs `width`.",
    )
    kf: Optional[Annotated[list[Optional[FoundationModulus]], BeforeValidator(_modulus_pair)]] = Field(
        None, description="Modulus per length of beam [tension, compression], e.g. [null, 2.5 MN/m**2].",
    )
    width: Optional[Length] = Field(
        None, description="The beam's width on the foundation: needed with `ks`, and with `kf` "
        "draws the soil pressure rather than the reaction per length.",
    )

    @model_validator(mode="after")
    def _check(self):
        if (self.ks is None) == (self.kf is None):
            raise ValueError("a `foundation` takes `ks` (with `width`) or `kf`, not both")
        name = "ks" if self.ks is not None else "kf"
        pair = self.ks if self.ks is not None else self.kf
        if len(pair) != 2:
            raise ValueError(
                f"`{name}` is [tension, compression], e.g. [null, 5 MPa/m]; got {len(pair)} values"
            )
        tension, compression = pair
        if compression is None or units.si(compression) <= 0:
            raise ValueError(f"the compression modulus (the second in `{name}`) must be positive")
        if tension is not None and units.si(tension) > 0:
            raise ValueError(
                f"write the tension modulus (the first in `{name}`) as negative, e.g. "
                f"[-{units.label(compression)}, {units.label(compression)}], or null for a "
                f"compression-only foundation"
            )
        if self.ks is not None and self.width is None:
            raise ValueError("a foundation given by `ks` needs the beam's `width`")
        if self.width is not None and units.si(self.width) <= 0:
            raise ValueError(f"the foundation `width` must be positive, got {units.label(self.width)}")
        return self

    @property
    def moduli(self) -> tuple[Value, Value]:
        """(tension, compression) as moduli per length of beam; tension as a positive value, 0 for none."""
        tension, compression = self.ks if self.ks is not None else self.kf
        if self.ks is not None:
            compression = compression * self.width
            tension = None if tension is None else tension * self.width
        return (0.0 if tension is None else units.scale(tension, -1), compression)

    @property
    def compression_only(self) -> bool:
        tension = (self.ks or self.kf)[0]
        return tension is None or units.si(tension) == 0

    @property
    def linear(self) -> bool:
        tension, compression = self.ks or self.kf
        return tension is not None and units.si(tension) == -units.si(compression)

    @property
    def label(self) -> str:
        """As drawn: 'ks = 5 MPa/m, compression only', 'ks = 5 MPa/m', 'ks = 5 MPa/m in compression, 2 MPa/m in tension'."""
        name = "ks" if self.ks is not None else "kf"
        tension, compression = self.ks or self.kf
        text = f"{name} = {units.label(compression)}"
        if self.compression_only:
            return text + ", compression only"
        if self.linear:
            return text
        return f"{text} in compression, {units.magnitude_label(tension)} in tension"


# --- Beam ---------------------------------------------------------------------


class Display(_Model):
    """
    How a beam is drawn. A Layout passed to the drawing functions that sets the
    same thing wins over it.
    """

    legend: Optional[Literal["auto", "right", "top", "none"]] = Field(
        None, description="Where the legend goes: `auto`, `right`, `top` or `none` (or false).",
    )

    @field_validator("legend", mode="before")
    @classmethod
    def _legend(cls, value):
        return {False: "none", True: "auto"}.get(value, value) if isinstance(value, bool) else value


class Beam(_Model):
    """One beam: its spans, supports, stiffness, loads and what to report."""

    spans: list[Length] = Field(min_length=1)
    cantilever: Optional[Literal["left", "right", "both"]] = None
    e: Optional[Modulus] = None
    i: Optional[Inertia] = None
    ei: Optional[Stiffness] = None
    g: Optional[Modulus] = Field(None, description="Shear modulus; with `a`, makes the pycba element Timoshenko.")
    a: Optional[Area] = Field(None, description="Shear area; with `g`, makes the pycba element Timoshenko.")
    ga: Optional[ShearRigidity] = Field(None, description="Shear rigidity G·A, instead of g and a.")
    supports: Optional[Union[list[SupportIn], dict[int, SupportIn]]] = Field(
        None,
        description=(
            "Overrides the assumed supports: one per node (spans + 1), "
            "or {node index: support} for just the nodes that differ."
        ),
    )
    depth: Optional[Length] = Field(None, description="Drawn depth of the beam; a line if not given.")
    node_labels: Optional[Union[Literal["auto"], list[Optional[str]]]] = Field(
        None,
        validation_alias=AliasChoices("node_labels", "labels"),
        description="One label per node (null to skip one), or `auto` for A, B, C, ...",
    )
    loads: list[Load] = Field(default_factory=list)
    sections: list[Section] = Field(
        default_factory=list,
        description="Regions with their own stiffness, in place of the beam's `i` (or `ei`); pycba engine only.",
    )
    occupancies: dict[str, dict[str, Pressure]] = Field(default_factory=dict)
    load_combos: LoadCombos = Field(default_factory=LoadCombos)
    envelopes: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Named envelopes, each {name: [load combination, ...]}, e.g. "
        "{Total: [SLS1, SLS2], Live: [SLS_L]}: each is drawn and reported on its own.",
    )
    foundation: Optional[Foundation] = Field(
        None, description="An elastic (Winkler) foundation under the whole beam, e.g. soil under a footing.",
    )
    results: Results = Field(default_factory=Results)
    display: Display = Field(default_factory=Display, description="How the beam is drawn.")

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data):
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if "occupancies" in data:
            data["occupancies"] = _single_key_items(data["occupancies"], "occupancies")
        if data.get("loads") is None:
            data.pop("loads", None)
        if data.get("sections") is None:
            data.pop("sections", None)
        if "envelopes" in data:
            data["envelopes"] = _envelope_map(data["envelopes"])
        for key in ("supports", "e", "i", "ei", "g", "a", "ga", "envelopes", "cantilever", "results", "depth", "node_labels", "labels", "display",
                    "foundation"):
            if key in data and (data[key] is None or data[key] is ... or data[key] == "..."):
                data.pop(key)
        return data

    @model_validator(mode="after")
    def _check(self):
        for idx, span in enumerate(self.spans):
            if units.si(span) <= 0:
                raise ValueError(f"span {idx} must be positive, got {units.label(span)}")
        if self.ei is not None and (self.e is not None or self.i is not None):
            raise ValueError("give either `ei` or both `e` and `i`, not both")
        if (self.e is None) != (self.i is None):
            raise ValueError("`e` and `i` must be given together (or give `ei`)")
        if self.ga is not None and (self.g is not None or self.a is not None):
            raise ValueError("give either `ga` or both `g` and `a`, not both")
        if (self.g is None) != (self.a is None):
            raise ValueError("`g` and `a` must be given together (or give `ga`)")
        if self.shear_rigidity is not None and units.si(self.shear_rigidity) <= 0:
            raise ValueError("the shear rigidity (`g` and `a`, or `ga`) must be positive")
        self._check_supports()
        self._check_units()
        if self.results.units and not any(units.is_quantity(s) for s in self.spans):
            raise ValueError(
                "`results: units` needs a beam written with units; this one is in plain numbers, "
                "so its results are in those same units"
            )
        if self.depth is not None and units.si(self.depth) <= 0:
            raise ValueError(f"`depth` must be positive, got {units.label(self.depth)}")
        if isinstance(self.node_labels, list) and len(self.node_labels) != len(self.spans) + 1:
            raise ValueError(
                f"`node_labels` lists {len(self.node_labels)} labels but the beam has "
                f"{len(self.spans) + 1} nodes"
            )
        if self.cantilever == "both" and len(self.spans) < 3:
            raise ValueError("`cantilever: both` needs at least 3 spans")
        self._check_occupancies()
        _ = self.resolved_loads
        _ = self.resolved_sections
        if "pressure" in self.results.diagrams and self.foundation is None:
            raise ValueError("the `pressure` diagram is the soil pressure under a beam on a `foundation`; "
                             "this beam has none")
        needs_ei = [d for d in self.results.diagrams if d in ("deflection", "rotation")]
        if self.stiffness is None and needs_ei:
            raise ValueError(
                f"the {' and '.join(needs_ei)} diagram{'s need' if len(needs_ei) > 1 else ' needs'} "
                "the beam's stiffness: give `e` and `i` (e.g. `e: 200 GPa` and `i: 120e6 mm**4`) or "
                "`ei` (e.g. `ei: 24000 kN*m**2`)"
            )
        self._check_result_combos()
        self._check_envelopes()
        return self

    def _check_envelopes(self):
        """Each envelope names load combinations, all from one group (forces or deflections)."""
        known = list(dict.fromkeys([*self.load_combos.forces, *self.load_combos.deflections]))
        keys = {r.case for r in self.resolved_loads if r.case is not None} | set(self.occupancies)
        for name, combos in self.envelopes.items():
            if name in keys:
                raise ValueError(f"envelope {name!r} has the name of a load case or occupancy; rename one")
            if not combos:
                raise ValueError(f"envelope {name!r} names no load combinations")
            for combo in combos:
                if combo not in known:
                    raise ValueError(
                        f"envelope {name!r} names {combo!r}, which is not one of the `load_combos`"
                        + (f": {', '.join(known)}. {_did_you_mean(combo, known)}".rstrip() if known
                           else "; the beam has none")
                    )
            if not self.envelope_groups(name):
                raise ValueError(
                    f"envelope {name!r} mixes force and deflection combinations; "
                    "an envelope's combinations must all be in one group"
                )

    def envelope_groups(self, name: str) -> list[str]:
        """The combination groups (forces, deflections) holding every combination of envelope 'name'."""
        combos = self.envelopes[name]
        return [g for g in COMBO_GROUPS if all(c in self.load_combos.group(g) for c in combos)]

    def analyze(self, **results) -> "BeamResults":
        """
        Analyses the beam as its `results:` ask, as the ymprint `_beam` block
        does, and returns its BeamResults: the block's variable, read by
        attribute or key, with numpy arrays (see `beamz9000.results`). Each
        keyword sets the `results:` key of the same name for this analysis::

            r = beam.analyze(arrays=1000)
            r.arrays.moment.envelope.max
        """
        from beamz9000.results import analyze

        return analyze(self, **results)

    def envelopes_for(self, quantity: str) -> dict[str, list[str]]:
        """The named envelopes that apply to a result (shear, moment, reactions, deflection, ...)."""
        group = QUANTITY_GROUP[quantity]
        return {n: c for n, c in self.envelopes.items() if group in self.envelope_groups(n)}

    def _check_result_combos(self):
        """Every name in `results: combos` is one of the `load_combos`."""
        wanted = self.results.combos
        if wanted is None:
            return
        known = list(dict.fromkeys([*self.load_combos.forces, *self.load_combos.deflections]))
        if not known:
            raise ValueError(
                "`results: combos` picks among the beam's `load_combos`, and it has none; "
                "add `load_combos` or leave `combos` out"
            )
        for name in wanted:
            if name not in known:
                raise ValueError(
                    f"`results: combos` names {name!r}, which is not one of the `load_combos`: "
                    f"{', '.join(known)}. {_did_you_mean(name, known)}".rstrip()
                )

    def _check_units(self):
        """A beam must use quantities throughout or plain numbers throughout."""
        values = list(self.spans) + [self.e, self.i, self.ei, self.g, self.a, self.ga, self.depth]
        values += [s.k for s in self.support_specs]
        if self.foundation is not None:
            values += [*(self.foundation.ks or self.foundation.kf), self.foundation.width]
        for load in self.loads:
            values += [v for k, v in load if k.startswith(("mag", "loc", "trib")) and not isinstance(v, str)]
            values += [v[1] for k, v in load if k.startswith("span_loc") and v is not None]
        for section in self.sections:
            values += [v for k, v in section if k.startswith(("i", "ei", "depth", "width", "loc")) and v is not None and not isinstance(v, str)]
            values += [v[1] for k, v in section if k.startswith("span_loc") and v is not None]
        for pressures in self.occupancies.values():
            values += list(pressures.values())
        values = [v for v in values if v is not None and v not in ("L", "S")]
        has_quantity = any(units.is_quantity(v) for v in values)
        bare = [v for v in values if units.is_number(v) and v != 0]
        if has_quantity and bare:
            raise ValueError(
                f"this beam mixes quantities with plain numbers (e.g. {bare[0]!r}); "
                f"give every value a unit, or none"
            )

    def _check_supports(self):
        n_nodes = len(self.spans) + 1
        if isinstance(self.supports, list) and len(self.supports) != n_nodes:
            raise ValueError(
                f"`supports` lists {len(self.supports)} supports but the beam has {n_nodes} nodes"
            )
        if isinstance(self.supports, dict):
            bad = [k for k in self.supports if not 0 <= k < n_nodes]
            if bad:
                raise ValueError(f"`supports` names node {bad[0]} but nodes run 0 to {n_nodes - 1}")
        types = self.node_supports
        if self.supports is not None and self.cantilever is not None:
            ends = {"left": [0], "right": [-1], "both": [0, -1]}[self.cantilever]
            if any(types[e] != "free" for e in ends):
                raise ValueError(
                    f"`cantilever: {self.cantilever}` conflicts with `supports`, "
                    f"which does not leave that end free"
                )
        restrained = [t for t in types if t != "free"]
        horizontal = {"pin", "fixed", "rotational_spring"} & set(types)
        if self.foundation is None and not ("fixed" in types or (len(restrained) >= 2 and horizontal)):
            warnings.warn(f"the supports {types} do not make a stable beam", stacklevel=3)

    def _check_occupancies(self):
        for idx, load in enumerate(self.loads):
            if isinstance(load, PressureLoad) and load.occupancy is not None:
                occ = self.occupancies.get(load.occupancy)
                if occ is None:
                    raise ValueError(
                        f"load {idx} names the occupancy {load.occupancy!r}, which is not "
                        f"in `occupancies` ({', '.join(self.occupancies) or 'none given'})"
                    )
                if load.case is not None and load.case not in occ:
                    raise ValueError(
                        f"load {idx} picks case {load.case!r} from occupancy "
                        f"{load.occupancy!r}, which has only {', '.join(occ)}"
                    )

    # --- Derived geometry ---

    @property
    def length(self) -> Value:
        total = 0
        for span in self.spans:
            total = units.add(total, span)
        return total

    @property
    def nodes(self) -> list[Value]:
        """Locations of the span ends, from the left end."""
        locs = [units.scale(self.spans[0], 0)]
        for span in self.spans:
            locs.append(units.add(locs[-1], span))
        return locs

    @property
    def stiffness(self) -> Optional[Value]:
        """EI, if given directly or as `e` and `i`."""
        if self.ei is not None:
            return self.ei
        if self.e is not None and self.i is not None:
            return self.e * self.i
        return None

    @property
    def shear_rigidity(self) -> Optional[Value]:
        """GA, if given directly or as `g` and `a`: the pycba engine then uses Timoshenko elements."""
        if self.ga is not None:
            return self.ga
        if self.g is not None and self.a is not None:
            return self.g * self.a
        return None

    @property
    def node_supports(self) -> list[SupportType]:
        """The support type at each node (see `support_specs`)."""
        return [s.type for s in self.support_specs]

    @property
    def support_specs(self) -> list[Support]:
        """
        The support at each node. Unless overridden, a pin at the first
        supported node and rollers at the others, with cantilevered ends free.
        A single span with one cantilevered end is fixed at the other end. A
        beam on a `foundation` is free at every node: the foundation carries it.
        """
        if isinstance(self.supports, list):
            return list(self.supports)
        n = len(self.spans) + 1
        if self.foundation is not None:
            specs = [Support(type="free") for _ in range(n)]
            for idx, support in (self.supports or {}).items():
                specs[idx] = support
            return specs
        free = {"left": {0}, "right": {n - 1}, "both": {0, n - 1}}.get(self.cantilever, set())
        if len(self.spans) == 1 and len(free) == 1:
            types = ["free" if i in free else "fixed" for i in range(n)]
        else:
            types, pinned = [], False
            for i in range(n):
                if i in free:
                    types.append("free")
                else:
                    types.append("roller" if pinned else "pin")
                    pinned = True
        specs = [Support(type=t) for t in types]
        if isinstance(self.supports, dict):
            for idx, support in self.supports.items():
                specs[idx] = support
        return specs

    @property
    def labels(self) -> list[Optional[str]]:
        """The label at each node, or None. Auto labels run A, B, C and so on."""
        n = len(self.spans) + 1
        if self.node_labels == "auto":
            return [_letters(i) for i in range(n)]
        if self.node_labels is None:
            return [None] * n
        return list(self.node_labels)

    # --- Locations ---

    def resolve_location(self, loc: Any) -> Value:
        """Returns the distance from the left end for a global `loc`."""
        if loc == "L":
            return self.length
        if units.is_negative(loc):
            return units.add(self.length, loc)
        return loc

    def resolve_span_location(self, span_loc: tuple[int, Any]) -> Value:
        """Returns the distance from the left end for a (span index, offset)."""
        idx, offset = span_loc
        if not 0 <= idx < len(self.spans):
            raise ValueError(f"span index {idx} is out of range: the beam has {len(self.spans)} spans")
        start, span = self.nodes[idx], self.spans[idx]
        if offset == "S":
            return units.add(start, span)
        if units.is_negative(offset):
            offset = units.add(span, offset)
        if units.si(offset) > units.si(span) + 1e-9 * max(1.0, abs(units.si(span))):
            raise ValueError(
                f"offset {units.label(offset)} is beyond the end of span {idx} ({units.label(span)})"
            )
        return units.add(start, offset)

    def _resolve(self, loc, span_loc, default):
        if loc is not None:
            return self.resolve_location(loc)
        if span_loc is not None:
            return self.resolve_span_location(span_loc)
        return default

    @cached_property
    def resolved_loads(self) -> list[ResolvedLoad]:
        """
        Every load with resolved locations. A pressure load naming an occupancy
        becomes one line load per case in that occupancy.
        """
        out = []
        length = units.si(self.length)
        start, end = self.nodes[0], self.length
        for idx, load in enumerate(self.loads):
            try:
                out += self._resolve_one(idx, load, start, end)
            except ValueError as err:
                raise ValueError(f"load {idx} ({load.type}): {err}") from None
        for r in out:
            for x in (r.x1, r.x2):
                if x is not None and not -1e-9 <= units.si(x) / length <= 1 + 1e-9:
                    raise ValueError(
                        f"load {r.index} ({r.source}) at {units.label(x)} is off the beam "
                        f"(length {units.label(self.length)})"
                    )
        return out

    @cached_property
    def resolved_sections(self) -> list[ResolvedSection]:
        """Every section with resolved locations and its EI at each end, in order along the beam."""
        out = []
        length = units.si(self.length)
        for idx, section in enumerate(self.sections):
            try:
                x1 = self._resolve(section.loc1, section.span_loc1, self.nodes[0])
                x2 = self._resolve(section.loc2, section.span_loc2, self.length)
                if units.si(x2) <= units.si(x1):
                    raise ValueError(f"it must end after it starts ({units.label(x1)} to {units.label(x2)})")
                for x in (x1, x2):
                    if not -1e-9 <= units.si(x) / length <= 1 + 1e-9:
                        raise ValueError(f"{units.label(x)} is off the beam (length {units.label(self.length)})")
                ei1, ei2 = _section_ends(self, section)
            except ValueError as err:
                raise ValueError(f"section {idx}: {err}") from None
            out.append(ResolvedSection(index=idx, x1=x1, x2=x2, ei1=ei1, ei2=ei2, cubic=section.kind == "depth"))
        out.sort(key=lambda r: units.si(r.x1))
        for a, b in zip(out, out[1:]):
            if units.si(b.x1) < units.si(a.x2) - 1e-9 * max(1.0, length):
                raise ValueError(
                    f"sections {a.index} and {b.index} overlap ({units.label(a.x1)} to {units.label(a.x2)}, "
                    f"and {units.label(b.x1)} to {units.label(b.x2)}); a point of the beam has one stiffness"
                )
        if out and self.stiffness is None:
            raise ValueError("a beam with `sections` needs its own stiffness (`e` and `i`, or `ei`) for the rest of it")
        return out

    def _resolve_one(self, idx, load, start, end) -> list[ResolvedLoad]:
        common = dict(index=idx, case=load.case, label=load.label, source=load.type)
        if isinstance(load, (PointLoad, MomentLoad)):
            x = self._resolve(load.loc, load.span_loc, None)
            angle = getattr(load, "angle", 0.0)
            return [ResolvedLoad(kind=load.type, x1=x, mag1=load.mag, angle=angle, **common)]
        x1 = self._resolve(load.loc1, load.span_loc1, start)
        x2 = self._resolve(load.loc2, load.span_loc2, end)
        if units.si(x2) <= units.si(x1):
            raise ValueError(f"it must end after it starts ({units.label(x1)} to {units.label(x2)})")
        if isinstance(load, DistLoad):
            return [ResolvedLoad(kind="line", x1=x1, x2=x2, mag1=load.mag1, mag2=load.mag2, **common)]
        if load.occupancy is None:
            pressures = {load.case: load.mag}
            occupancy = None
        else:
            occ = self.occupancies[load.occupancy]
            pressures = {load.case: occ[load.case]} if load.case else dict(occ)
            occupancy = load.occupancy
        return [
            ResolvedLoad(
                kind="line", x1=x1, x2=x2,
                mag1=q * load.trib_width1, mag2=q * load.trib_width2, pressure=q,
                trib1=load.trib_width1, trib2=load.trib_width2,
                **{**common, "case": case, "occupancy": occupancy},
            )
            for case, q in pressures.items()
        ]


def _section_ends(beam: "Beam", section: Section) -> tuple[Value, Value]:
    """EI at a section's two ends."""
    a, b = (getattr(section, f"{section.kind}1"), getattr(section, f"{section.kind}2"))
    if section.kind == "ei":
        return a, b
    if beam.e is None:
        raise ValueError(
            f"a section given by `{section.kind}` needs the beam's modulus `e` "
            "(the beam has `ei`); give the section's `ei` instead, or give the beam `e` and `i`"
        )
    if section.kind == "i":
        return beam.e * a, beam.e * b
    return tuple(beam.e * section.width * d ** 3 / 12 for d in (a, b))


def _letters(i: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA, ..."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


# --- Scheme file -------------------------------------------------------------


class Scheme(_Model):
    """A scheme file: beams keyed by id, and the units environment if named."""

    environment: Optional[str] = None
    beams: dict[str, Beam]

    def __getitem__(self, beam_id: str) -> Beam:
        return self.beams[beam_id]

    def __iter__(self):
        return iter(self.beams.items())


# A str that starts with a number and then a unit, e.g. "4500 mm" or "0.2 kip/ft".
_QUANTITY_STR = re.compile(r"^\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*[A-Za-zµΩ°]")


def _has_quantity_strs(value: Any) -> bool:
    if isinstance(value, str):
        return bool(_QUANTITY_STR.match(value))
    if isinstance(value, dict):
        return any(_has_quantity_strs(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_quantity_strs(v) for v in value)
    return False


def _parse_quantities(data: Any, environment: Optional[str]) -> tuple[Any, Optional[str]]:
    """
    Returns ('data' with its quantity strs parsed, the environment used). With
    no 'environment', the default ("structural") is used if 'data' has
    quantity strs; data without any is returned as is, with no environment.
    """
    if environment is None:
        if not _has_quantity_strs(data):
            return data, None
        environment = DEFAULT_ENVIRONMENT
    import forallpeople as fp

    _use_environment(fp, environment)
    return units.keep_sources(data, fp.parse_tree(data, strict=True)), environment


def is_beam_data(data: Any) -> bool:
    """True if 'data' is one beam's mapping (it has `spans`), not a scheme of beams."""
    return isinstance(data, dict) and "spans" in data


def parse_beam(data: Union[dict, Beam], environment: Optional[str] = None) -> Beam:
    """
    Returns a Beam from one beam's mapping, e.g. the dict that loadtracer's
    `LoadTracer.to_beamz` or papermodels' `LoadedElement.to_beamz` returns::

        beam = bz.parse_beam({"spans": ["4 m", "3 m"], "loads": [...]})

    Quantity strs ("4 m", "0.2 kip/ft") are parsed in the forallpeople
    'environment', or in an `_environment` key of 'data', or else in
    "structural". A Beam is returned as is.
    """
    if isinstance(data, Beam):
        return data
    if not isinstance(data, dict):
        raise TypeError(
            "a beam is a mapping such as {spans: [4 m, 3 m], supports: [pin, roller, roller], "
            f"loads: [...]}}, not a {type(data).__name__}"
        )
    data = dict(data)
    environment = environment or data.pop(ENVIRONMENT_KEY, None)
    data.pop(ENVIRONMENT_KEY, None)
    if not is_beam_data(data):
        if data and all(is_beam_data(v) for v in data.values()):
            raise ValueError(
                "this is a scheme of beams keyed by id, not one beam; use parse_scheme(data), "
                "or parse_beam(data[beam_id])"
            )
        raise ValueError("a beam needs `spans`, e.g. {spans: [4 m, 3 m], loads: [...]}")
    data, _ = _parse_quantities(data, environment)
    return Beam.model_validate(data)


def parse_scheme(data: dict, environment: Optional[str] = None) -> Scheme:
    """
    Returns a Scheme from already-loaded YAML/JSON data: beams keyed by id.
    Quantity strs are parsed in the forallpeople environment named in
    `_environment`, or in 'environment', or else in "structural".

    For one beam's mapping (with `spans` at the top), use `parse_beam`.
    """
    if not isinstance(data, dict):
        raise ValueError("a scheme must be a mapping of beam ids to beams")
    data = dict(data)
    env = data.pop(ENVIRONMENT_KEY, None) or environment
    if is_beam_data(data):
        raise ValueError(
            "this is one beam, not a scheme of beams keyed by id; use parse_beam(data), "
            "or name it: parse_scheme({'B1': data})"
        )
    data, env = _parse_quantities(data, env)
    return Scheme(environment=env, beams=data)


def _use_environment(fp, env: str) -> None:
    """
    Loads the forallpeople environment 'env' unless it is already loaded.

    forallpeople's environment is a singleton: loading one removes the unit
    names the last load put in its namespace, so loading with top_level=False
    would take `kN` etc. out of builtins when the host (e.g. a ymprint
    `_py_preamble`) loaded them with top_level=True. A needed reload keeps the
    host's choice of namespace.
    """
    import builtins

    environment = fp.environment
    if getattr(environment, "_env_name", None) == pathlib.Path(env).stem:
        return
    top_level = getattr(environment, "push_module", None) is builtins
    environment(env, top_level=top_level)


def load_scheme(source: Union[str, pathlib.Path]) -> Scheme:
    """
    Returns a Scheme read from 'source': a path to a YAML file, or YAML text.
    """
    if isinstance(source, pathlib.Path) or (
        isinstance(source, str) and "\n" not in source and source.endswith((".yml", ".yaml"))
    ):
        text = pathlib.Path(source).read_text(encoding="utf-8")
    else:
        text = source
    return parse_scheme(yaml.safe_load(text))
