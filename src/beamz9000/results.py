"""
A beam's analysis results, in the units its scheme uses, the same in Python
and in a ymprint document. In Python, `beam.analyze()` (or `bz.analyze`)
returns a BeamResults, read by attribute or by key, with numpy arrays; the
`_beam` block puts its `to_dict()`, plain dicts and lists, in the document's
variables under the beam's name. Either way the paths are the same, so
`$b1.arrays.moment.ULS1` in a document is `r.arrays.moment.ULS1` in Python::

    {
      "engine": "pycba",
      "units": {"force": "kN", "moment": "kN·m", "deflection": "mm", "rotation": "rad", "x": "m"},
      "cases": ["D", "L"],
      "combos": {"forces": ["ULS1", "ULS2"], "deflections": ["SLS"]},
      "reactions": {
        "max": [{"Fy": 40.1, "Mz": 0.0, "Fx": 0.0}, ...],     # one per support, in node order
        "min": [{...}, ...],
        "by_node": [{"D": {"Fy": 9.6, "Mz": 0.0, "Fx": 0.0}, "ULS1": {...}, ...}, ...],
        "envelopes": {"Uplift": {"max": [...], "min": [...]}},
      },
      "moment": {"ULS1": {"max": 21.5, "x_max": 4.2, "min": -12.6, "x_min": 1.6}, ...,
                 "envelope": {...}, "envelopes": {"Pattern": {...}}},
      "arrays": {                                           # with `arrays` in `results`
        "x": [0.0, 0.025, ...],                             # the stations, in units.x
        "shear": {"ULS1": [21.6, 21.5, ...], "ULS2": [...]},  # one value per station
        "moment": {"ULS1": [...], ..., "envelope": {"max": [...], "min": [...]},
                   "envelopes": {"Pattern": {"max": [...], "min": [...]}}},
        "axial": {...}, "deflection": {"SLS": [...], "envelope": {...}},
      },
      "model": <the analysed CBAModel or FEModel3D>
    }

- `units` is None for a scheme in plain numbers; the values are then in its
  own consistent units. A beam's `results: units` (force, deflection,
  force_distance) picks them instead of the scheme's. A beam on a foundation adds `pressure` (e.g. kPa, or
  kN/m for a foundation without a `width`).
- Reactions are lists with one entry per support, left to right:
  `reactions.max[0].Fy` is the first support's largest factored Fy and
  `reactions.by_node[0].D.Fy` its Fy in case D. Loads without a case are
  under `uncased`.
- Each result asked for under `results` (shear, moment, deflection, rotation,
  pressure, axial)
  lists each load case, or, when its group has load combinations, each
  combination plus their `envelope`. Reactions list each case and each force
  combination under `by_node`, and their `max` and `min`.
- Each of the beam's named `envelopes` that applies to a result (its
  combinations are force combinations for shear, moment, reactions,
  pressure and axial; deflection combinations for deflection and rotation)
  is under that result's `envelopes`, by name.
- With `arrays` listed under `results`, `arrays` holds the values of shear,
  moment, axial force and deflection at every station the beam was analysed
  at (or, with `arrays: <n>`, e.g. `results: [{arrays: 1000}, forces]`, at n
  evenly spaced stations, both ends included), one list per load combination (each load case, for a group without
  combinations), in the same units as the rest. `arrays.x` is the station of
  each value, so `arrays.moment.ULS1[i]` is the moment at `arrays.x[i]`. The
  values are as computed, not rounded. Deflection needs the beam's stiffness
  and is left out without it. Like the other results, each quantity with
  combinations has their `envelope`, and each named envelope that applies is
  under `envelopes`: the max and min at each station.
- In the block's variable (and `to_dict()`), everything but `model` is plain
  numbers, strings, lists and dicts. In a BeamResults, the arrays are numpy
  arrays, so `r.arrays.x[r.arrays.moment.ULS1.argmax()]` is where the
  moment is largest.
"""

from __future__ import annotations

import pathlib
from collections.abc import Mapping
from typing import Optional

import numpy as np

from beamz9000 import units
from beamz9000.analysis import AnalysisResult
from beamz9000.scheme import Beam

UNCASED_KEY = "uncased"
QUANTITIES = ("shear", "moment", "deflection", "rotation", "pressure", "axial")


def results_dict(beam: Beam, result: AnalysisResult) -> dict:
    """Returns 'result', the analysis of 'beam', as a plain dict in the scheme's units (see the module)."""
    return BeamResults(beam, result).to_dict()


def analyze(obj, beam_id: Optional[str] = None, **results) -> "BeamResults":
    """
    Analyses a beam as its `results:` ask, as the ymprint `_beam` block does,
    and returns its BeamResults. 'obj' is a scheme Beam, one beam's mapping
    (see `parse_beam`), a Scheme or its mapping, or a path to a scheme file; a
    scheme with several beams needs 'beam_id'.

    Each keyword sets the `results:` key of the same name for this analysis,
    over the scheme's own::

        r = bz.analyze("beams.yaml", "B1", arrays=1000, units={"force": "kip"})
        r.arrays.moment["ULS1"]          # a numpy array, in kip·ft

    Without an analysis engine installed, raises ImportError naming the
    extra to install.
    """
    from beamz9000 import analysis

    beam = _as_beam(obj, beam_id)
    if results:
        beam = _with_results(beam, results)
    raw = analysis.analyze(beam, beam.results.quantities, beam.results.engine,
                           array_points=beam.results.array_points)
    return BeamResults(beam, raw)


class ResultNode(Mapping):
    """
    A read-only branch of a beam's results, read by key or by attribute:
    `node["moment"]["ULS1"]["max"]` is `node.moment.ULS1.max`. Names that
    aren't Python identifiers (e.g. a combination `1.4D`) are read by key.
    """

    __slots__ = ("_data",)

    def __init__(self, data: dict):
        object.__setattr__(self, "_data", data)

    def __getitem__(self, key):
        return _wrap(self._data[key])

    def __iter__(self):
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self[name]
        except KeyError:
            raise AttributeError(
                f"no result {name!r} here; there are {', '.join(map(str, self._data)) or 'none'}"
            ) from None

    def __setattr__(self, name, value):
        raise AttributeError("results are read-only")

    def __dir__(self):
        return sorted({*super().__dir__(), *(k for k in self._data if isinstance(k, str) and k.isidentifier())})

    def __repr__(self) -> str:
        return f"{type(self).__name__}({', '.join(map(str, self._data))})"

    def to_dict(self) -> dict:
        """This branch as plain dicts, lists and floats (numpy arrays as lists)."""
        return _plain(self._data)


class BeamResults(ResultNode):
    """
    A beam's analysis results, with the same paths as the `_beam` block's
    variable (see the module), read by attribute or by key::

        r = beam.analyze()                # or bz.analyze(beam)
        r.moment.ULS1.max                 # in the scheme's units
        r.reactions.max[0].Fy
        r.arrays.moment.ULS1              # numpy arrays along the beam, at r.arrays.x
        r.arrays.moment.envelope.max

    `to_dict()` is exactly the block's variable: plain numbers, lists and
    dicts, but for `model`. `raw` is the AnalysisResult it was made from, in
    SI units, and `beam` the scheme Beam.
    """

    __slots__ = ("beam", "raw")

    def __init__(self, beam: Beam, result: AnalysisResult):
        super().__init__(_build(beam, result))
        object.__setattr__(self, "beam", beam)
        object.__setattr__(self, "raw", result)

    def __repr__(self) -> str:
        d = self._data
        return f"BeamResults(engine={d['engine']!r}, cases={d['cases']!r}, combos={d['combos']!r})"


def _wrap(value):
    if isinstance(value, dict):
        return ResultNode(value)
    if isinstance(value, list):
        return [_wrap(v) for v in value]
    return value


def _plain(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _as_beam(obj, beam_id: Optional[str]) -> Beam:
    from beamz9000.scheme import Scheme, is_beam_data, load_scheme, parse_beam, parse_scheme

    if is_beam_data(obj):
        obj = parse_beam(obj)
    if isinstance(obj, Beam):
        return obj
    if isinstance(obj, (str, pathlib.Path)):
        obj = load_scheme(obj)
    if isinstance(obj, dict):
        obj = parse_scheme(obj)
    if isinstance(obj, Scheme):
        if beam_id is None:
            if len(obj.beams) != 1:
                raise ValueError(f"the scheme has {len(obj.beams)} beams; name one with beam_id")
            beam_id = next(iter(obj.beams))
        return obj[beam_id]
    raise TypeError(f"cannot analyse a {type(obj).__name__}")


def _with_results(beam: Beam, overrides: dict) -> Beam:
    """'beam' with its `results:` keys set by 'overrides'."""
    from beamz9000.scheme import Results

    merged = {**beam.results.model_dump(), **overrides}
    # `results` must ask for something; analysing for reactions alone is fine here.
    asks = bool(merged.get("diagrams")) or any(
        merged.get(k) not in (None, False) for k in ("reactions", "arrays"))
    if asks:
        results = Results.model_validate(merged)
    else:
        results = Results.model_validate({**merged, "reactions": True}).model_copy(update={"reactions": False})
    beam = beam.model_copy(update={"results": results})
    beam._check_result_combos()
    return beam


def _build(beam: Beam, result: AnalysisResult) -> dict:
    """The results of 'beam' (see the module), with the arrays as numpy arrays."""
    from beamz9000.spec import _diagram_units, _result_units

    shown = _result_units(beam)
    kind_of = _diagram_units(beam)
    kind_of["deflection"] = "length"
    x_unit = units.unit_of(beam.spans[0]) if shown is not None else None
    if x_unit not in units.RESULT_UNITS["length"]:
        x_unit = None if shown is None else "m"

    def value(v: float, kind: str, tidy: bool = True) -> float:
        unit = None if shown is None or kind == "rotation" else shown[kind]
        factor = units.RESULT_UNITS.get(kind, {}).get(unit, 1.0) if unit else 1.0
        return _tidy(v / factor) if tidy else float(v / factor)

    def x(v: float, tidy: bool = True) -> float:
        v = v / units.RESULT_UNITS["length"][x_unit] if x_unit else v
        return _tidy(v) if tidy else float(v)

    supports = sorted({r.node for r in result.reactions})
    reactions: dict = {"by_node": [{} for _ in supports]}
    for r in result.reactions:
        reactions["by_node"][supports.index(r.node)][_key(r.case)] = {
            "Fy": value(r.fy, "force"), "Mz": value(r.mz, "moment"), "Fx": value(r.fx, "force"),
        }

    def extremes(envs) -> dict:
        out = {"max": [None] * len(supports), "min": [None] * len(supports)}
        for env in envs:
            for i, role in enumerate(("max", "min")):
                out[role][supports.index(env.node)] = {
                    "Fy": value(env.fy[i], "force"), "Mz": value(env.mz[i], "moment"),
                    "Fx": value(env.fx[i], "force")}
        return out

    if result.combos_for("reactions"):
        reactions.update(extremes(result.reaction_envelopes()))
    named = result.named_envelopes("reactions")
    if named:
        reactions["envelopes"] = {name: extremes(result.reaction_envelopes(name)) for name in named}

    out = {
        "engine": result.engine,
        "units": None if shown is None else {
            "force": shown["force"], "moment": shown["moment"], "deflection": shown["length"],
            "rotation": "rad", "x": x_unit,
            # A beam on a foundation: its soil pressure (or reaction per length).
            **({"pressure": shown[kind_of["pressure"]]} if beam.foundation is not None else {}),
        },
        "cases": [_key(c) for c in result.cases],
        "combos": {group: list(names) for group, names in result.combos.items()},
        "reactions": reactions,
    }
    for q in QUANTITIES:
        curves = [c for c in result.curves if c.quantity == q]
        if not curves:
            continue
        entry = {}
        for c in curves:
            entry[_key(c.case)] = _extremes(c.x, c.y, lambda v: value(v, kind_of[q]), x)
        envelope = result.envelope(q)
        if envelope is not None:
            hi = _extremes(envelope.x, envelope.max, lambda v: value(v, kind_of[q]), x)
            lo = _extremes(envelope.x, envelope.min, lambda v: value(v, kind_of[q]), x)
            entry["envelope"] = {"max": hi["max"], "x_max": hi["x_max"], "min": lo["min"], "x_min": lo["x_min"]}
        for name in result.named_envelopes(q):
            env = result.envelope(q, name)
            if env is None:
                continue
            hi = _extremes(env.x, env.max, lambda v: value(v, kind_of[q]), x)
            lo = _extremes(env.x, env.min, lambda v: value(v, kind_of[q]), x)
            entry.setdefault("envelopes", {})[name] = {
                "max": hi["max"], "x_max": hi["x_max"], "min": lo["min"], "x_min": lo["x_min"]}
        out[q] = entry
    if beam.results.arrays:
        out["arrays"] = _arrays(result, lambda v, q: value(v, kind_of[q], tidy=False), x)
    out["model"] = result.model
    return out


def _arrays(result: AnalysisResult, value, x) -> dict:
    """
    The `arrays` of a result: the stations and each array quantity's values,
    by combination, with the `envelope` of its group's combinations and its
    named `envelopes` (each a max and a min at every station), as numpy arrays.
    """
    from beamz9000.scheme import ARRAY_QUANTITIES

    # `arrays: <n>`: the evenly spaced stations; `arrays: true`: the analysis stations.
    curves = result.array_curves or [c for c in result.curves if c.quantity in ARRAY_QUANTITIES]
    out: dict = {"x": _frozen([x(v, tidy=False) for v in curves[0].x] if curves else [])}
    for q in ARRAY_QUANTITIES:
        entry: dict = {_key(c.case): _frozen([value(v, q) for v in c.y])
                       for c in curves if c.quantity == q}
        if not entry:
            continue
        envelope = _array_envelope(entry, result.combos_for(q))
        if envelope is not None:
            entry["envelope"] = envelope
        for name, combos in result.named_envelopes(q).items():
            env = _array_envelope(entry, combos)
            if env is not None:
                entry.setdefault("envelopes", {})[name] = env
        out[q] = entry
    return out


def _array_envelope(by_case: dict, combos) -> Optional[dict]:
    """The max and min, at each station, over the arrays of 'combos'; None without any."""
    ys = [by_case[c] for c in combos if isinstance(by_case.get(c), np.ndarray)]
    if not ys:
        return None
    stacked = np.vstack(ys)
    return {"max": _frozen(stacked.max(axis=0)), "min": _frozen(stacked.min(axis=0))}


def _frozen(values) -> np.ndarray:
    """'values' as a read-only float array, so a result can't be changed by accident."""
    out = np.array(values, dtype=float)
    out.flags.writeable = False
    return out


def _key(case: Optional[str]) -> str:
    return UNCASED_KEY if case is None else case


def _extremes(xs, ys, value, x) -> dict:
    i_max = max(range(len(ys)), key=lambda j: ys[j])
    i_min = min(range(len(ys)), key=lambda j: ys[j])
    return {"max": value(ys[i_max]), "x_max": x(xs[i_max]), "min": value(ys[i_min]), "x_min": x(xs[i_min])}


def _tidy(v: float) -> float:
    """'v' to 6 significant figures, with round-off and -0 as 0."""
    v = float(f"{v:.6g}")
    return 0.0 if abs(v) < 1e-12 else v
