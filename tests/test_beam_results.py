"""BeamResults: `beam.analyze()` and `bz.analyze`, with the same paths as the `_beam` block's variable."""

import json
import pathlib

import numpy as np
import pytest

import beamz9000 as bz
from beamz9000 import analysis
from beamz9000.results import BeamResults, ResultNode, results_dict

pytest.importorskip("pycba_tools")

EXAMPLES = pathlib.Path(__file__).parents[1] / "examples"
PAGE = {"frames": {"all_pages": {"width": 400, "height": 600}}}


def _beam(name="factored_floor_beam"):
    return bz.load_scheme(EXAMPLES / "analysis.yaml")[name]


def _same(a, b):
    """'a' and 'b' are equal, floats to round-off (the model left out)."""
    if isinstance(a, dict):
        assert isinstance(b, dict) and list(a) == list(b)
        for k in a:
            if k != "model":
                _same(a[k], b[k])
    elif isinstance(a, list):
        assert isinstance(b, list) and len(a) == len(b)
        for x, y in zip(a, b):
            _same(x, y)
    elif isinstance(a, float):
        assert b == pytest.approx(a, rel=1e-12, abs=1e-12)
    else:
        assert a == b


def test_paths_read_by_attribute_or_by_key():
    r = _beam().analyze()
    assert isinstance(r, BeamResults)
    assert r.moment.ULS1.max == r["moment"]["ULS1"]["max"]
    assert r.reactions.max[0].Fy == r["reactions"]["max"][0]["Fy"]
    assert r.units.force == "kN"
    assert isinstance(r.moment, ResultNode) and "ULS1" in dir(r.moment)
    with pytest.raises(AttributeError, match="no result 'ULS9'"):
        r.moment.ULS9
    with pytest.raises(AttributeError, match="read-only"):
        r.moment = 1


def test_the_beams_results_settings_are_used_and_keywords_override_them():
    beam = _beam()
    assert set(beam.analyze()) == set(results_dict(beam, analysis.analyze(beam, beam.results.quantities)))
    assert "arrays" not in beam.analyze()
    r = beam.analyze(arrays=50, units={"force": "N"})
    assert len(r.arrays.x) == 50
    assert r.units.force == "N" and r.units.moment == "N·m"
    assert r.moment.ULS1.max == pytest.approx(1000 * beam.analyze().moment.ULS1.max, rel=1e-5)
    assert beam.results.arrays is False  # The beam itself is unchanged.
    with pytest.raises(ValueError, match="takes diagrams"):
        beam.analyze(diagram=["forces"])
    with pytest.raises(ValueError, match="not one of the `load_combos`"):
        beam.analyze(combos=["ULS9"])


def test_a_beam_without_results_gives_its_reactions():
    beam = bz.parse_beam({"spans": [4.0], "loads": [{"dist": {"w": 2.0}}]})
    r = beam.analyze()
    assert r.reactions.by_node[0].uncased.Fy == pytest.approx(4.0)
    assert set(beam.analyze(engine="pycba")) == set(r)


def test_the_functional_interface_takes_what_draw_takes():
    path = EXAMPLES / "analysis.yaml"
    a = bz.analyze(path, "cantilever")
    assert a.reactions.by_node[0].D.Fy == pytest.approx(12.0)
    _same(bz.analyze(bz.load_scheme(path), "cantilever").to_dict(), a.to_dict())
    _same(bz.analyze(bz.load_scheme(path)["cantilever"]).to_dict(), a.to_dict())
    m = bz.analyze({"spans": [4.0], "loads": [{"dist": {"w": 2.0}}], "results": ["moment"]})
    assert m.moment.uncased.max == pytest.approx(4.0, rel=1e-4)
    with pytest.raises(ValueError, match="name one with beam_id"):
        bz.analyze(path)
    with pytest.raises(TypeError, match="cannot analyse"):
        bz.analyze(3)


def test_arrays_are_numpy_in_python_and_lists_in_the_dict():
    r = _beam().analyze(arrays=200)
    assert isinstance(r.arrays.x, np.ndarray) and r.arrays.x.shape == (200,)
    m = r.arrays.moment.ULS1
    assert isinstance(m, np.ndarray) and m.shape == (200,)
    assert r.arrays.x[m.argmax()] == pytest.approx(r.moment.ULS1.x_max, abs=12.6 / 199)
    with pytest.raises(ValueError, match="read-only"):
        m[0] = 0.0
    d = r.to_dict()
    assert isinstance(d["arrays"]["x"], list) and isinstance(d["arrays"]["moment"]["ULS1"], list)
    json.dumps({k: v for k, v in d.items() if k != "model"})


def test_array_envelopes_over_the_combinations():
    r = _beam().analyze(arrays=True)
    m = r.arrays.moment
    assert list(m) == ["ULS1", "ULS2", "ULS3", "envelope"]
    combos = np.vstack([m.ULS1, m.ULS2, m.ULS3])
    np.testing.assert_array_equal(m.envelope.max, combos.max(axis=0))
    np.testing.assert_array_equal(m.envelope.min, combos.min(axis=0))
    assert m.envelope.max.max() == pytest.approx(r.moment.envelope.max, rel=1e-5)
    assert list(r.arrays.deflection) == ["SLS", "envelope"]
    np.testing.assert_array_equal(r.arrays.deflection.envelope.min, r.arrays.deflection.SLS)


def test_named_envelopes_in_the_arrays():
    r = _beam("deflection_envelopes").analyze(arrays=True)
    d = r.arrays.deflection
    assert set(d.envelopes) == {"Total", "Live"}
    live = np.vstack([d.LL1, d.LL2])
    np.testing.assert_array_equal(d.envelopes.Live.min, live.min(axis=0))
    assert d.envelopes.Total.min.min() == pytest.approx(r.deflection.envelopes.Total.min, rel=1e-5)


def test_a_group_without_combinations_has_no_array_envelope():
    r = bz.analyze({"spans": [4.0], "loads": [{"dist": {"w": 2.0}}], "results": ["arrays"]})
    assert list(r.arrays.moment) == ["uncased"]


def test_raw_and_model():
    r = _beam().analyze()
    assert isinstance(r.raw, analysis.AnalysisResult)
    assert r.model is r.raw.model
    assert r.beam.results.diagrams


@pytest.mark.parametrize("name", ["floor_beam", "cantilever", "on_springs", "factored_floor_beam",
                                  "on_foundation", "deflection_envelopes"])
def test_python_and_the_block_give_the_same_results(tmp_path, name):
    pytest.importorskip("ymprint")
    from beamz9000.ymprint import beam_block

    (tmp_path / "analysis.yaml").write_text((EXAMPLES / "analysis.yaml").read_text())
    context = {**PAGE, "base_dir": str(tmp_path), "vars": {}}
    beam_block("_beam", {"scheme": "analysis.yaml", "beam": name}, context)
    block = context["vars"][name]
    _same(block, _beam(name).analyze().to_dict())
    beam = _beam(name)
    raw = analysis.analyze(beam, beam.results.quantities, beam.results.engine)
    _same(block, results_dict(beam, raw))
