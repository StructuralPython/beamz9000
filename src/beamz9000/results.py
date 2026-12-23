"""
A beam's analysis results as a plain dict, in the units its scheme uses, for
reports and templates (the ymprint `_beam` block puts it in the document's
variables under the beam's name)::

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
        "moment": {...}, "axial": {...}, "deflection": {"SLS": [...]},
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
  and is left out without it.
- Everything but `model` is plain numbers, strings, lists and dicts.
"""

from __future__ import annotations

from typing import Optional

from beamz9000 import units
from beamz9000.analysis import AnalysisResult
from beamz9000.scheme import Beam

UNCASED_KEY = "uncased"
QUANTITIES = ("shear", "moment", "deflection", "rotation", "pressure", "axial")


def results_dict(beam: Beam, result: AnalysisResult) -> dict:
    """Returns 'result', the analysis of 'beam', as a plain dict in the scheme's units (see the module)."""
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
    """The `arrays` of a result: the stations and each array quantity's values, by combination."""
    from beamz9000.scheme import ARRAY_QUANTITIES

    # `arrays: <n>`: the evenly spaced stations; `arrays: true`: the analysis stations.
    curves = result.array_curves or [c for c in result.curves if c.quantity in ARRAY_QUANTITIES]
    out: dict = {"x": [x(v, tidy=False) for v in curves[0].x] if curves else []}
    for q in ARRAY_QUANTITIES:
        by_case = {_key(c.case): [value(v, q) for v in c.y] for c in curves if c.quantity == q}
        if by_case:
            out[q] = by_case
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
