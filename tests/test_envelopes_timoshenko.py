"""Named envelopes, Timoshenko elements (g, a, ga) and the reactions layout."""

import warnings

import pytest

import beamz9000 as bz
from beamz9000 import analysis
from beamz9000.results import results_dict
from beamz9000.spec import from_scheme

pytest.importorskip("pycba_tools")


def _beam(**extra):
    data = {
        "spans": ["6 m", "6 m"],
        "e": "200 GPa",
        "i": "300e6 mm**4",
        "loads": [
            {"dist": {"w": "5 kN/m", "case": "D"}},
            {"dist": {"w": "8 kN/m", "case": "L", "loc1": "0 m", "loc2": "6 m"}},
            {"dist": {"w": "-3 kN/m", "case": "W"}},
        ],
        "load_combos": {
            "forces": {"ULS1": {"D": 1.4}, "ULS2": {"D": 1.25, "L": 1.5}, "UPL": {"D": 0.9, "W": 1.4}},
            "deflections": {"SLS1": {"D": 1.0, "L": 1.0}, "SLS2": {"D": 1.0, "W": 1.0}, "SLS_L": {"L": 1.0}},
        },
        "results": {"diagrams": ["moment", "deflection"], "reactions": True},
        **extra,
    }
    return bz.parse_scheme({"B": data})["B"]


ENVELOPES = {"Total": ["SLS1", "SLS2"], "Live": ["SLS_L"], "Uplift": ["UPL"]}


def test_envelopes_apply_to_their_group():
    beam = _beam(envelopes=ENVELOPES)
    assert beam.envelopes_for("deflection") == {"Total": ["SLS1", "SLS2"], "Live": ["SLS_L"]}
    assert beam.envelopes_for("moment") == {"Uplift": ["UPL"]}
    assert beam.envelopes_for("reactions") == {"Uplift": ["UPL"]}


def test_envelopes_in_the_results():
    beam = _beam(envelopes=ENVELOPES)
    d = results_dict(beam, analysis.analyze(beam, ["moment", "deflection"]))
    total = d["deflection"]["envelopes"]["Total"]
    assert total["min"] == min(d["deflection"][c]["min"] for c in ("SLS1", "SLS2"))
    assert total["max"] == max(d["deflection"][c]["max"] for c in ("SLS1", "SLS2"))
    assert d["deflection"]["envelopes"]["Live"]["min"] == d["deflection"]["SLS_L"]["min"]
    assert set(d["deflection"]["envelopes"]) == {"Total", "Live"}
    assert set(d["moment"]["envelopes"]) == {"Uplift"}
    # The group envelope is still there.
    assert "envelope" in d["deflection"]
    uplift = d["reactions"]["envelopes"]["Uplift"]
    assert uplift["min"][0]["Fy"] == d["reactions"]["by_node"][0]["UPL"]["Fy"]
    assert len(uplift["max"]) == len(d["reactions"]["by_node"]) == 3


def test_envelope_combos_are_analysed_even_when_not_shown():
    beam = _beam(envelopes={"Live": ["SLS_L"]}, results={"diagrams": ["deflection"], "combos": ["SLS1"]})
    d = results_dict(beam, analysis.analyze(beam, ["deflection"]))
    assert "SLS_L" in d["deflection"] and "SLS2" not in d["deflection"]
    assert "Live" in d["deflection"]["envelopes"]


def test_envelopes_are_drawn_with_legend_keys():
    beam = _beam(envelopes=ENVELOPES)
    spec = from_scheme(beam)
    keys = {k.name: k.kind for k in spec.keys}
    assert keys["Total"] == keys["Live"] == keys["Uplift"] == "envelope"
    assert [k.name for k in spec.keys][-3:] == ["Total", "Live", "Uplift"]  # The scheme's order.
    deflection = next(d for d in spec.diagrams if d.kind == "deflection")
    assert deflection.title == "Deflection envelopes"
    assert [(c.key, c.role) for c in deflection.curves] == [
        ("Total", "max"), ("Total", "min"), ("Live", "max"), ("Live", "min")]
    moment = next(d for d in spec.diagrams if d.kind == "moment")
    assert moment.title == "Moment envelope" and {c.key for c in moment.curves} == {"Uplift"}
    svg = bz.draw(spec).svg
    assert "Total max" in svg and "Load cases &amp; envelopes" in svg


def test_without_envelopes_nothing_changes():
    spec = from_scheme(_beam())
    assert all(k.kind == "case" for k in spec.keys)
    deflection = next(d for d in spec.diagrams if d.kind == "deflection")
    assert deflection.title == "Deflection envelope" and {c.key for c in deflection.curves} == {None}


@pytest.mark.parametrize("envelopes, match", [
    ({"Total": ["SLS9"]}, "not one of the `load_combos`"),
    ({"Mixed": ["SLS1", "UPL"]}, "mixes force and deflection"),
    ({"Empty": []}, "names no load combinations"),
    ({"D": ["SLS1"]}, "name of a load case"),
    ({"Total": "SLS1 SLS2"}, None),
])
def test_envelope_errors(envelopes, match):
    if match is None:  # A single name is read as a one-item list.
        assert _beam(envelopes={"T": "SLS1"}).envelopes == {"T": ["SLS1"]}
        return
    with pytest.raises(ValueError, match=match):
        _beam(envelopes=envelopes)


# --- Timoshenko --------------------------------------------------------------------------

def _simple(**extra):
    data = {"spans": ["4 m"], "e": "200 GPa", "i": "100e6 mm**4",
            "loads": [{"dist": {"w": "20 kN/m"}}], "results": ["deflection"], **extra}
    return bz.parse_scheme({"B": data})["B"]


def _midspan(beam, engine="pycba"):
    curve = analysis.analyze(beam, ["deflection"], engine).curves[0]
    return min(curve.y)


def test_ga_adds_shear_deflection():
    w, L, EI, GA = 20e3, 4.0, 200e9 * 100e-6, 2e8
    bending = _midspan(_simple())
    assert bending == pytest.approx(-5 * w * L**4 / (384 * EI), rel=1e-3)
    with_shear = _midspan(_simple(ga="200000 kN"))
    assert with_shear == pytest.approx(bending - w * L**2 / (8 * GA), rel=1e-3)
    # g and a give the same as their product.
    assert _midspan(_simple(g="80 GPa", a="2500 mm**2")) == pytest.approx(with_shear, rel=1e-9)


def test_ga_goes_to_the_pycba_model():
    d = analysis.model_dict(_simple(ga="200000 kN"))
    assert d["GAv"] == [pytest.approx(2e8)]
    assert "GAv" not in analysis.model_dict(_simple())


def test_ga_with_pynite_warns_and_is_ignored():
    pytest.importorskip("pynite_tools")
    plain = _midspan(_simple(), "pynite")
    with pytest.warns(UserWarning, match="only used with the pycba engine"):
        assert _midspan(_simple(ga="200000 kN"), "pynite") == pytest.approx(plain, rel=1e-9)


def test_ga_with_auto_uses_pycba():
    result = analysis.analyze(_simple(ga="200000 kN"), ["deflection"], "auto")
    assert result.engine == "pycba"


@pytest.mark.parametrize("extra, match", [
    ({"ga": "200000 kN", "g": "80 GPa", "a": "2500 mm**2"}, "either `ga` or both `g` and `a`"),
    ({"g": "80 GPa"}, "must be given together"),
    ({"a": "2500 mm**2"}, "must be given together"),
    ({"ga": "80 GPa"}, None),  # Wrong dimension.
    ({"ga": "-1 kN"}, "must be positive"),
])
def test_ga_errors(extra, match):
    with pytest.raises(ValueError, match=match):
        _simple(**extra)


def test_no_warning_without_ga():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _midspan(_simple())
