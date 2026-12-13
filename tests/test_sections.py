"""`sections`: a varying EI along the beam (issue #45), analysed by pycba only."""

import math

import pytest

import beamz9000 as bz
from beamz9000 import analysis, units
from beamz9000.json_schema import beam_schema

pytest.importorskip("pycba_tools")


def beam(**extra):
    data = {"spans": ["6 m"], "cantilever": "right", "e": "200 GPa", "i": "1e-4 m**4",
            "loads": [{"type": "point", "p": "10 kN", "loc": "L"}]}
    return bz.parse_beam({**data, **extra})


def tip(b) -> float:
    curve = analysis.analyze(b, ["deflection"]).curve("deflection", None)
    return abs(curve.y[-1])


# --- the scheme ---------------------------------------------------------------------


def test_issue_example_resolves():
    b = bz.parse_beam({
        "spans": ["2.5 m", "8 m"], "cantilever": "left", "e": "33 GPa", "i": "2.25e-3 m**4",
        "sections": [
            {"loc1": "0 m", "loc2": "2.5 m", "i1": "1.3e-3 m**4", "i2": "7.6e-3 m**4"},
            {"loc1": "2.5 m", "loc2": "4 m", "i1": "7.6e-3 m**4", "i2": "2.25e-3 m**4"},
            {"loc1": "7 m", "loc2": "9 m", "i": "1.04e-2 m**4"},
        ],
    })
    s = b.resolved_sections
    assert [units.si(r.x1) for r in s] == pytest.approx([0, 2.5, 7])
    assert units.si(s[0].ei1) == pytest.approx(33e9 * 1.3e-3)
    assert units.si(s[2].ei1) == units.si(s[2].ei2)


def test_span_locations_and_defaults():
    b = bz.parse_beam({"spans": ["4 m", "6 m"], "e": "200 GPa", "i": "1e-4 m**4",
                       "sections": [{"span_loc1": [1, "1 m"], "ei": "50000 kN*m**2"}]})
    (s,) = b.resolved_sections
    assert units.si(s.x1) == pytest.approx(5.0) and units.si(s.x2) == pytest.approx(10.0)


def test_depth_gives_a_cubic():
    b = beam(sections=[{"depth1": "200 mm", "depth2": "400 mm", "width": "100 mm"}])
    (s,) = b.resolved_sections
    assert s.cubic
    e = 200e9
    assert units.si(s.ei1) == pytest.approx(e * 0.1 * 0.2 ** 3 / 12)
    assert s.ei_at(3.0) == pytest.approx(e * 0.1 * 0.3 ** 3 / 12)  # mid-depth 300 mm


@pytest.mark.parametrize("section, message", [
    ({"i": "1e-4 m**4", "ei": "1 kN*m**2"}, "one way"),
    ({"i1": "1e-4 m**4"}, "give `i2` too"),
    ({"depth": "300 mm"}, "needs its `width`"),
    ({"i": "1e-4 m**4", "width": "1 m"}, "`width` goes with `depth`"),
    ({"i": "-1e-4 m**4"}, "must be positive"),
    ({"i": "1e-4 m**4", "i1": "1e-4 m**4"}, "not both"),
    ({"loc1": "4 m", "loc2": "2 m", "i": "1e-4 m**4"}, "end after it starts"),
    ({"loc2": "9 m", "i": "1e-4 m**4"}, "off the beam"),
    ({"i": "1e-4 m**4", "mag": 3}, "mag"),
])
def test_bad_sections(section, message):
    with pytest.raises(ValueError, match=message):
        beam(sections=[section])


def test_overlap_is_an_error():
    with pytest.raises(ValueError, match="sections 0 and 1 overlap"):
        beam(sections=[{"loc1": "0 m", "loc2": "3 m", "i": "2e-4 m**4"}, {"loc1": "2 m", "i": "3e-4 m**4"}])


def test_side_by_side_is_fine():
    b = beam(sections=[{"loc1": "0 m", "loc2": "3 m", "i": "2e-4 m**4"}, {"loc1": "3 m", "i": "3e-4 m**4"}])
    assert len(b.resolved_sections) == 2


def test_i_needs_the_beams_e():
    with pytest.raises(ValueError, match="needs the beam's modulus `e`"):
        bz.parse_beam({"spans": ["6 m"], "ei": "20000 kN*m**2", "sections": [{"i": "1e-4 m**4"}]})


def test_units_must_match_the_beam():
    with pytest.raises(ValueError):
        bz.parse_beam({"spans": ["6 m"], "e": "200 GPa", "i": "1e-4 m**4", "sections": [{"loc1": 2, "i": 1e-4}]})


def test_no_sections_is_unchanged():
    assert beam().resolved_sections == []
    assert beam(sections=None).sections == []


# --- the analysis --------------------------------------------------------------------


def test_cantilever_step_matches_closed_form():
    # Tip load P on a cantilever: EI1 over the first a, EI2 over the rest.
    P, L, a, e = 10e3, 6.0, 2.0, 200e9
    i1, i2 = 3e-4, 1e-4
    exact = P / (3 * e * i1) * (L ** 3 - (L - a) ** 3) + P / (3 * e * i2) * (L - a) ** 3
    b = beam(sections=[{"loc2": f"{a} m", "i": f"{i1} m**4"}])
    # pycba solves the nodes exactly but draws the curve by integrating M/EI over
    # 500 evenly spaced points, which don't fall on the step: 0.06 % here.
    assert tip(b) == pytest.approx(exact, rel=1e-3)


def test_cantilever_taper_matches_integral():
    # Linear I from 3e-4 at the root to 1e-4 at the tip: δ = P ∫ (L - x)² / EI(x) dx.
    P, L, e = 10e3, 6.0, 200e9
    n = 200000
    total = 0.0
    for k in range(n):
        x = (k + 0.5) * L / n
        total += (L - x) ** 2 / (e * (3e-4 + (1e-4 - 3e-4) * x / L))
    exact = P * total * L / n
    b = beam(sections=[{"i1": "3e-4 m**4", "i2": "1e-4 m**4"}])
    assert tip(b) == pytest.approx(exact, rel=1e-5)


def test_depth_taper_matches_integral():
    P, L, e, w = 10e3, 6.0, 200e9, 0.1
    n = 200000
    total = 0.0
    for k in range(n):
        x = (k + 0.5) * L / n
        d = 0.4 + (0.2 - 0.4) * x / L
        total += (L - x) ** 2 / (e * w * d ** 3 / 12)
    exact = P * total * L / n
    b = beam(sections=[{"depth1": "400 mm", "depth2": "200 mm", "width": "100 mm"}])
    assert tip(b) == pytest.approx(exact, rel=1e-5)


def test_a_section_over_the_whole_beam_equals_a_prismatic_one():
    assert tip(beam(sections=[{"i": "2e-4 m**4"}])) == pytest.approx(tip(beam(i="2e-4 m**4")), rel=1e-9)


def test_indeterminate_reactions_follow_the_stiffness():
    # Only the left span loaded: the right span resists the middle joint's rotation
    # in proportion to its stiffness, so a stiffer right span takes more moment.
    data = {"spans": ["6 m", "6 m"], "supports": ["fixed", "roller", "fixed"], "e": "200 GPa", "i": "1e-4 m**4",
            "loads": [{"type": "dist", "w": "20 kN/m", "span_loc2": 0}]}
    prismatic = analysis.analyze(bz.parse_beam(data))
    stiff_right = analysis.analyze(bz.parse_beam({**data, "sections": [{"span_loc1": 0, "i": "4e-4 m**4"}]}))
    far = lambda r: abs(r.reaction(2, None).mz)
    # Moment distribution: the far end gets half the moment carried into the right span,
    # whose share at the joint is 4k / (4k + 4k) prismatic and 16k / (4k + 16k) here.
    fem = 20e3 * 36 / 12
    assert far(prismatic) == pytest.approx(fem * 0.5 * 0.5, rel=1e-6)
    assert far(stiff_right) == pytest.approx(fem * 0.8 * 0.5, rel=1e-6)
    total = sum(stiff_right.reaction(n, None).fy for n in range(3))
    assert total == pytest.approx(120e3, rel=1e-9)


def test_against_pynite_split_into_members():
    pynite = pytest.importorskip("Pynite")
    data = {"spans": ["6 m", "6 m"], "supports": ["fixed", "roller", "fixed"], "e": "200 GPa", "i": "1e-4 m**4",
            "loads": [{"type": "dist", "w": "20 kN/m"}],
            "sections": [{"loc1": "1.5 m", "loc2": "4.5 m", "i": "4e-4 m**4"}]}
    ours = analysis.analyze(bz.parse_beam(data))
    # The same beam in Pynite, a member per change of I (exact for steps).
    m = pynite.FEModel3D()
    m.add_material("s", 200e9, 80e9, 0.3, 1.0)
    xs = [0, 1.5, 4.5, 6, 12]
    for k, x in enumerate(xs):
        m.add_node(f"N{k}", x, 0, 0)
        m.def_support(f"N{k}", False, False, True, True, False, False)
    for k, (a, b) in enumerate(zip(xs, xs[1:])):
        i = 4e-4 if 1.5 <= a < 4.5 else 1e-4
        m.add_section(f"S{k}", 1.0, i, i, i)
        m.add_member(f"M{k}", f"N{k}", f"N{k + 1}", "s", f"S{k}")
        m.add_member_dist_load(f"M{k}", "Fy", -20e3, -20e3, case="D")
    for node, fixed in (("N0", True), ("N3", False), ("N4", True)):
        m.def_support(node, True, True, True, True, False, fixed)
    m.add_load_combo("D", {"D": 1.0})
    m.analyze(check_statics=False)
    for ours_node, theirs in ((0, "N0"), (1, "N3"), (2, "N4")):
        assert ours.reaction(ours_node, None).fy == pytest.approx(m.nodes[theirs].RxnFY["D"], rel=1e-4)


# --- engines and export -----------------------------------------------------------------


def test_pynite_is_refused():
    with pytest.raises(ValueError, match="need the pycba engine"):
        analysis.analyze(beam(sections=[{"i": "2e-4 m**4"}]), engine="pynite")


def test_auto_picks_pycba():
    assert analysis.analyze(beam(sections=[{"i": "2e-4 m**4"}]), engine="auto").engine == "pycba"


def test_not_on_a_foundation():
    b = bz.parse_beam({"spans": ["4 m"], "e": "30 GPa", "i": "1e-3 m**4", "supports": ["free", "free"],
                       "foundation": {"ks": "20 MN/m**3", "width": "1 m"},
                       "loads": [{"type": "point", "p": "100 kN", "loc": "2 m"}],
                       "sections": [{"loc2": "1 m", "i": "2e-3 m**4"}]})
    with pytest.raises(ValueError, match="foundation"):
        analysis.analyze(b)


def test_model_dict_says_why_not():
    with pytest.raises(ValueError, match="no varying EI"):
        analysis.model_dict(beam(sections=[{"i": "2e-4 m**4"}]))


def test_schema_lists_sections():
    props = beam_schema()["properties"]["sections"]["items"]["properties"]
    assert {"loc1", "x1", "span_loc1", "i", "i1", "i2", "ei", "ei1", "depth", "depth1", "width"} <= set(props)


def test_ymprint_block_help_mentions_sections():
    import inspect

    from beamz9000.ymprint import beam_block

    assert "sections: [section, ...]" in inspect.getdoc(beam_block)
