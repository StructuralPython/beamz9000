"""Display units for results: a beam's `results: units`."""

import pydantic
import pytest

import beamz9000 as bz
from beamz9000 import analysis, units
from beamz9000.results import results_dict

pytest.importorskip("pycba_tools")

CANTILEVER = {
    "spans": ["3000 mm"],
    "cantilever": "right",
    "node_labels": ["A", "B"],
    "e": "200 GPa",
    "i": "300e6 mm**4",
    "loads": [
        {"dist": {"w": "4 kN/m", "case": "D"}},
        {"point": {"p": "10 kN", "loc": "L", "angle": 30, "case": "L"}},
    ],
}


def cantilever(result_units=None, diagrams=("moment", "deflection", "reactions")):
    results = {"diagrams": list(diagrams)}
    if result_units is not None:
        results["units"] = result_units
    return bz.parse_scheme({"_environment": "structural", "C": {**CANTILEVER, "results": results}})["C"]


def reaction_labels(beam) -> dict:
    return {r.key: r.label for r in bz.spec.from_scheme(beam).reactions}


def as_dict(beam) -> dict:
    return results_dict(beam, analysis.analyze(beam, list(beam.results.diagrams)))


# --- Derived units --------------------------------------------------------------------


@pytest.mark.parametrize("force, length, moment, pressure, line_load", [
    ("kN", "m", "kN·m", "kPa", "kN/m"),
    ("kN", "mm", "kN·mm", "GPa", "kN/mm"),
    ("N", "mm", "N·mm", "MPa", "N/mm"),
    ("kip", "ft", "kip·ft", "ksf", "kip/ft"),
    ("lb", "in", "lb·in", "psi", "lb/in"),
    ("kN", "ft", "kN·ft", "kN/ft²", "kN/ft"),
])
def test_moment_and_pressure_come_from_force_and_distance(force, length, moment, pressure, line_load):
    assert units.derived_units(force, length) == {"moment": moment, "pressure": pressure, "line_load": line_load}
    f, l = units.RESULT_UNITS["force"][force], units.RESULT_UNITS["length"][length]
    assert units.RESULT_UNITS["moment"][moment] == pytest.approx(f * l)
    assert units.RESULT_UNITS["pressure"][pressure] == pytest.approx(f / l**2)
    assert units.RESULT_UNITS["line_load"][line_load] == pytest.approx(f / l)


@pytest.mark.parametrize("force, moment, pressure", [
    ("kip", "kip·ft", "ksf"), ("lb", "lb·ft", "psf"), ("lbf", "lbf·ft", "lbf/ft²"),
    ("kN", "kN·m", "kPa"), ("N", "N·m", "Pa"), ("MN", "MN·m", "MPa"),
])
def test_a_missing_force_distance_follows_the_force(force, moment, pressure):
    chosen = {"force": "kN", "moment": "kN·m", "length": "mm", "pressure": "kPa", "line_load": "kN/m"}
    out = units.apply_result_units(chosen, {"force": force})
    assert (out["moment"], out["pressure"]) == (moment, pressure)


def test_only_force_distance_keeps_the_schemes_force():
    chosen = {"force": "kip", "moment": "kip·ft", "length": "in", "pressure": "psf", "line_load": "kip/ft"}
    assert units.apply_result_units(chosen, {"force_distance": "in"})["moment"] == "kip·in"


def test_only_deflection_keeps_moments_and_pressures():
    chosen = {"force": "kN", "moment": "kN·m", "length": "mm", "pressure": "kPa", "line_load": "kN/m"}
    assert units.apply_result_units(chosen, {"deflection": "m"}) == {**chosen, "length": "m"}


def test_kip_on_a_metric_beam_gives_kip_ft():
    d = as_dict(cantilever({"force": "kip"}))
    assert d["units"]["moment"] == "kip·ft"
    assert d["moment"]["D"]["min"] == pytest.approx(-18 / 1.3558179, rel=1e-4)  # −18 kN·m


# --- Labels and the results variable --------------------------------------------------------


def test_without_units_nothing_changes():
    assert reaction_labels(cantilever()) == {"D": "↑ 12 kN  ↺ 18 kN·m", "L": "↑ 8.66 kN  ← 5 kN  ↺ 26 kN·m"}


def test_units_change_the_drawn_labels():
    beam = cantilever({"force": "kN", "force_distance": "mm"})
    assert reaction_labels(beam) == {"D": "↑ 12 kN  ↺ 18000 kN·mm", "L": "↑ 8.66 kN  ← 5 kN  ↺ 25981 kN·mm"}
    moment = next(d for d in bz.spec.from_scheme(beam).diagrams if d.kind == "moment")
    assert {p.label for p in moment.peaks} == {"0 kN·mm", "−18000 kN·mm", "−25981 kN·mm"}


def test_units_change_the_results_variable():
    default, custom = as_dict(cantilever()), as_dict(cantilever({"force": "N", "deflection": "m", "force_distance": "mm"}))
    assert custom["units"] == {"force": "N", "moment": "N·mm", "deflection": "m", "rotation": "rad", "x": "mm"}
    assert custom["reactions"]["by_node"][0]["D"]["Fy"] == pytest.approx(
        1e3 * default["reactions"]["by_node"][0]["D"]["Fy"])
    assert custom["moment"]["D"]["min"] == pytest.approx(1e6 * default["moment"]["D"]["min"])
    assert custom["deflection"]["D"]["min"] == pytest.approx(1e-3 * default["deflection"]["D"]["min"])
    assert custom["moment"]["D"]["x_min"] == default["moment"]["D"]["x_min"]  # x keeps the span unit (mm).


def test_soil_pressure_follows_force_and_distance():
    from test_foundation import footing

    beam = footing(results={"diagrams": ["pressure"], "units": {"force": "kip", "force_distance": "ft"}})
    (diagram,) = bz.spec.from_scheme(beam).diagrams
    # 371 kPa, as in test_pressure_diagram_and_units.
    assert [p.label for p in diagram.peaks] == [f"{371 / 47.880259:.2f} ksf", "0 ksf"]
    per_length = footing({"kf": [None, "2.5 MN/m**2"]},
                         results={"diagrams": ["pressure"], "units": {"force_distance": "mm"}})
    (diagram,) = bz.spec.from_scheme(per_length).diagrams
    assert diagram.peaks[0].label == "0.186 kN/mm"  # 186 kN/m


# --- Mistakes ---------------------------------------------------------------------------


@pytest.mark.parametrize("given, message", [
    ({"moment": "kN·m"}, "takes force, deflection, force_distance, not 'moment'"),
    ({"force": "kg"}, "`units: force` is one of N, kN"),
    ({"deflection": "kN"}, "`units: deflection` is one of mm, cm, m, in, ft"),
    ("kN", "`units` is a mapping"),
])
def test_bad_units_are_explained(given, message):
    with pytest.raises(pydantic.ValidationError, match=message):
        cantilever(given)


def test_a_beam_in_plain_numbers_takes_no_units():
    with pytest.raises(pydantic.ValidationError, match="needs a beam written with units"):
        bz.parse_scheme({"B": {"spans": [3000], "results": {"diagrams": ["moment"], "units": {"force": "kN"}}}})
