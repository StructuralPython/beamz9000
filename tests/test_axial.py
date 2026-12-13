"""Angled point loads: their horizontal components, the horizontal reactions and the axial force."""

import math
import warnings

import numpy as np
import pytest

import beamz9000 as bz
from beamz9000 import analysis
from beamz9000.graphics.elements import Text, flatten
from beamz9000.results import results_dict
from beamz9000.scheme import Results
from beamz9000.spec import from_scheme

ENGINES = ["pycba", "pynite"]


def _beam(spans, supports, loads, **fields):
    return bz.parse_beam({"spans": spans, "supports": supports, "loads": loads, **fields})


def _point(p, loc, angle, case="D"):
    return {"point": {"p": p, "loc": loc, "angle": angle, "case": case}}


def _axial_at(result, case, x):
    """The axial force at 'x', which should sit clear of any load (the curve steps there)."""
    c = result.curve("axial", case)
    return float(np.interp(x, c.x, c.y))


def _total(result, case, attr):
    return sum(getattr(r, attr) for r in result.reactions if r.case == case)


# --- The horizontal component --------------------------------------------------------


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("angle", [0, 15, 30, 45, -45, 60, -75, 90, -90])
def test_horizontal_component_of_an_angled_load(engine, angle):
    """A load P at 'angle' from vertical: P sin(angle) to the right, P cos(angle) down."""
    p = 10.0
    beam = _beam([8], ["pin", "roller"], [_point(p, 3, angle)])
    result = analysis.analyze(beam, ["axial"], engine)
    h, v = p * math.sin(math.radians(angle)), p * math.cos(math.radians(angle))
    # The pin takes all the horizontal load, against the load; the roller none.
    assert result.reaction(0, "D").fx == pytest.approx(-h, abs=1e-9)
    assert result.reaction(1, "D").fx == 0.0
    # The vertical component alone reaches the engine: reactions in the ratio of the span.
    assert result.reaction(0, "D").fy == pytest.approx(v * 5 / 8, abs=1e-9)
    assert result.reaction(1, "D").fy == pytest.approx(v * 3 / 8, abs=1e-9)
    # Between the pin and the load the beam carries the horizontal component (tension when
    # the load leans away from the pin); beyond the load, nothing.
    assert _axial_at(result, "D", 1.5) == pytest.approx(h, abs=1e-9)
    assert _axial_at(result, "D", 6.0) == pytest.approx(0.0, abs=1e-9)


@pytest.mark.parametrize("engine", ENGINES)
def test_horizontal_reactions_balance_the_loads(engine):
    loads = [_point(20, 1.5, 30), _point(12, 5, -45), _point(-8, 7, 0), _point(6, 10, 60)]
    beam = _beam([3, 5, 2], ["roller", "pin", "roller", "free"], loads)
    result = analysis.analyze(beam, ["axial"], engine)
    h = sum(p * math.sin(math.radians(a)) for p, a in [(20, 30), (12, -45), (-8, 0), (6, 60)])
    v = sum(p * math.cos(math.radians(a)) for p, a in [(20, 30), (12, -45), (-8, 0), (6, 60)])
    assert _total(result, "D", "fx") == pytest.approx(-h)
    assert _total(result, "D", "fy") == pytest.approx(v)
    assert result.reaction(1, "D").fx == pytest.approx(-h)  # The pin, at node 1.


def test_horizontal_component_with_units():
    beam = bz.parse_scheme({"_environment": "structural", "B": {
        "spans": ["6 m"], "supports": ["pin", "roller"],
        "loads": [{"point": {"p": "10 kN", "loc": "2 m", "angle": 30, "case": "L"}}],
        "results": ["axial", "reactions"],
    }})["B"]
    result = analysis.analyze(beam, ["axial"])
    assert result.reaction(0, "L").fx == pytest.approx(-5e3)  # SI newtons.
    out = results_dict(beam, result)
    assert out["reactions"]["by_node"][0]["L"]["Fx"] == pytest.approx(-5.0)  # kN.
    assert out["axial"]["L"]["max"] == pytest.approx(5.0)
    assert out["units"]["force"] == "kN"


# --- The axial force -------------------------------------------------------------------


def test_axial_left_of_the_restraint_is_compression_for_a_rightward_load():
    beam = _beam([10], ["roller", "pin"], [_point(10, 4, 30)])
    result = analysis.analyze(beam, ["axial"])
    assert _axial_at(result, "D", 2) == 0.0
    assert _axial_at(result, "D", 7) == pytest.approx(-5.0)  # Pushed into the pin.
    assert result.reaction(1, "D").fx == pytest.approx(-5.0)


def test_axial_on_a_cantilever_left_of_the_pin():
    beam = _beam([2, 6], ["free", "pin", "roller"], [_point(10, 0, -90), _point(4, 5, 90)])
    result = analysis.analyze(beam, ["axial"])
    # The tip load pulls left, away from the pin at x = 2: tension over the cantilever.
    assert _axial_at(result, "D", 1) == pytest.approx(10.0)
    # Right of the pin, the load at 5 pulls right, away from it: tension up to the load.
    assert _axial_at(result, "D", 3) == pytest.approx(4.0)
    assert _axial_at(result, "D", 7) == pytest.approx(0.0)
    assert result.reaction(1, "D").fx == pytest.approx(10 - 4)


def test_a_load_on_the_restraint_goes_straight_into_it():
    beam = _beam([4, 4], ["roller", "pin", "roller"], [_point(10, 4, 90)])
    result = analysis.analyze(beam, ["axial"])
    assert np.allclose(result.curve("axial", "D").y, 0.0)
    assert result.reaction(1, "D").fx == pytest.approx(-10.0)


def test_axial_steps_at_each_load():
    beam = _beam([10], ["pin", "roller"], [_point(10, 2, 90), _point(10, 6, -30)])
    result = analysis.analyze(beam, ["axial"])
    assert _axial_at(result, "D", 1) == pytest.approx(10 - 5)
    assert _axial_at(result, "D", 4) == pytest.approx(-5)
    assert _axial_at(result, "D", 8) == pytest.approx(0)


def test_axial_without_angled_loads_is_zero():
    beam = _beam([6], ["pin", "roller"], [{"dist": {"w": 2, "case": "D"}}, _point(5, 3, 0)])
    result = analysis.analyze(beam, ["axial", "shear"])
    assert np.allclose(result.curve("axial", "D").y, 0.0)
    assert all(r.fx == 0.0 for r in result.reactions)


def test_axial_by_load_case():
    beam = _beam([10], ["pin", "roller"], [_point(10, 5, 30, "D"), _point(4, 5, -90, "L")])
    result = analysis.analyze(beam, ["axial"])
    assert _axial_at(result, "D", 2) == pytest.approx(5.0)
    assert _axial_at(result, "L", 2) == pytest.approx(-4.0)


def test_axial_combinations_and_envelope():
    beam = _beam([10], ["pin", "roller"], [_point(10, 5, 30, "D"), _point(4, 5, -90, "L")],
                 load_combos={"ULS1": {"D": 1.4}, "ULS2": {"D": 0.9, "L": 1.5}})
    result = analysis.analyze(beam, ["axial"])
    assert _axial_at(result, "ULS1", 2) == pytest.approx(1.4 * 5)
    assert _axial_at(result, "ULS2", 2) == pytest.approx(0.9 * 5 - 1.5 * 4)
    env = result.envelope("axial")
    i = int(np.argmin(np.abs(np.array(env.x) - 2)))
    assert env.max[i] == pytest.approx(7.0)
    assert env.min[i] == pytest.approx(-1.5)
    # The horizontal reactions combine the same way.
    assert result.reaction(0, "ULS2").fx == pytest.approx(-(0.9 * 5 - 1.5 * 4))


def test_engines_agree_on_axial():
    loads = [_point(20, 1.5, 30), _point(12, 5, -45), _point(6, 10, 90)]
    beam = _beam([3, 5, 2], ["roller", "pin", "roller", "free"], loads)
    a, b = (analysis.analyze(beam, ["axial"], e) for e in ENGINES)
    assert a.curve("axial", "D").x == b.curve("axial", "D").x
    assert np.allclose(a.curve("axial", "D").y, b.curve("axial", "D").y)


def test_axial_matches_pynites_frame_analysis():
    """Pynite models axial stiffness: its own axial force (compression positive) agrees with the statics."""
    pytest.importorskip("pynite_tools")
    loads = [_point(20, 1, 30), _point(8, 6, -45), _point(4, 10, 90)]
    beam = _beam([3, 5, 2], ["roller", "pin", "roller", "free"], loads)
    result = analysis.analyze(beam, ["axial"], "pynite")
    curve = result.curve("axial", "D")
    member = result.model.members[analysis.MEMBER]
    pynite = np.array([member.axial(x, "D") for x in curve.x])
    assert np.allclose(-pynite, curve.y, atol=1e-9)


# --- Supports --------------------------------------------------------------------------


def test_angled_load_without_a_horizontal_restraint_raises():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Rollers alone: the stability warning.
        beam = _beam([6], ["roller", "roller"], [_point(10, 3, 30)])
    with pytest.raises(ValueError, match="no support restrains it horizontally"):
        analysis.analyze(beam, ["shear"])


def test_vertical_loads_on_rollers_still_analyse():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        beam = _beam([6], ["roller", "roller"], [_point(10, 3, 0)])
    result = analysis.analyze(beam, ["shear", "axial"])
    assert _total(result, "D", "fy") == pytest.approx(10.0)


def test_two_horizontal_restraints_warn_and_the_first_takes_it():
    beam = _beam([6], ["pin", "pin"], [_point(10, 3, 30)])
    with pytest.warns(UserWarning, match=r"nodes \[0, 1\].*the first \(node 0\)"):
        result = analysis.analyze(beam, ["axial"])
    assert result.reaction(0, "D").fx == pytest.approx(-5.0)
    assert result.reaction(1, "D").fx == 0.0


@pytest.mark.parametrize("supports", [["fixed", "free"], [{"rotational_spring": 1000}, "roller"]])
def test_fixed_and_rotational_spring_restrain_horizontally(supports):
    beam = _beam([6], supports, [_point(10, 5, -60)], ei=1e4)
    result = analysis.analyze(beam, ["axial"])
    h = 10 * math.sin(math.radians(-60))
    assert result.reaction(0, "D").fx == pytest.approx(-h)
    assert _axial_at(result, "D", 3) == pytest.approx(h)  # Leans left, toward the wall: compression.


# --- Scheme and drawing ------------------------------------------------------------------


@pytest.mark.parametrize("value, diagrams", [
    (["axial"], ["axial"]),
    (["forces", "axial_force"], ["shear", "moment", "axial"]),
    ({"diagrams": ["axial"], "reactions": True}, ["axial"]),
])
def test_axial_result_names(value, diagrams):
    assert Results.model_validate(value).diagrams == diagrams


def test_forces_leaves_axial_out():
    assert "axial" not in Results.model_validate(["forces"]).diagrams


def test_axial_diagram_is_drawn():
    beam = _beam([10], ["pin", "roller"], [_point(10, 5, 30)], results=["forces", "axial", "reactions"])
    spec = from_scheme(beam)
    assert [d.kind for d in spec.diagrams] == ["shear", "moment", "axial"]
    (axial,) = [d for d in spec.diagrams if d.kind == "axial"]
    assert axial.title == "Axial"
    texts = [e.text for e in flatten(bz.beam_diagram(spec)) if isinstance(e, Text)]
    assert "Axial" in texts
    assert any("← 5" in t for t in texts)  # The pin's horizontal reaction.
