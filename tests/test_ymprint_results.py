"""Analysis results and models in a ymprint document's variables, and exporting them."""

import json
import pathlib

import pytest

import beamz9000 as bz
from beamz9000 import analysis
from beamz9000.results import results_dict

pytest.importorskip("ymprint")
pytest.importorskip("pycba_tools")
pymupdf = pytest.importorskip("pymupdf")

EXAMPLES = pathlib.Path(__file__).parents[1] / "examples"
PAGE = {"frames": {"all_pages": {"width": 400, "height": 600}}}


def _factored():
    beam = bz.load_scheme(EXAMPLES / "analysis.yaml")["factored_floor_beam"]
    return beam, analysis.analyze(beam, list(beam.results.diagrams))


def test_results_dict_is_in_the_schemes_units():
    beam, result = _factored()
    d = results_dict(beam, result)
    assert d["engine"] == "pycba"
    assert d["units"] == {"force": "kN", "moment": "kN·m", "deflection": "mm", "rotation": "rad", "x": "m"}
    assert d["cases"] == ["D", "L"]
    assert d["combos"] == {"forces": ["ULS1", "ULS2", "ULS3"], "deflections": ["SLS"]}
    # Reactions: lists with one entry per support, left to right.
    assert set(d["reactions"]) == {"max", "min", "by_node"}
    assert len(d["reactions"]["by_node"]) == len(d["reactions"]["max"]) == len(d["reactions"]["min"]) == 4
    a = d["reactions"]["by_node"][0]
    assert a["ULS2"]["Fy"] == pytest.approx(1.25 * a["D"]["Fy"] + 1.5 * a["L"]["Fy"], rel=1e-5)
    assert d["reactions"]["max"][0]["Fy"] == max(a[c]["Fy"] for c in ("ULS1", "ULS2", "ULS3"))
    assert d["reactions"]["min"][0]["Fy"] == min(a[c]["Fy"] for c in ("ULS1", "ULS2", "ULS3"))
    # With force combinations, moment lists each combination and their envelope.
    assert set(d["moment"]) == {"ULS1", "ULS2", "ULS3", "envelope"}
    env = d["moment"]["envelope"]
    assert env["max"] == max(d["moment"][c]["max"] for c in ("ULS1", "ULS2", "ULS3"))
    assert 0 <= env["x_max"] <= 12.6
    assert set(d["deflection"]) == {"SLS", "envelope"}
    assert type(d["model"]).__name__ == "CBAModel"
    # Everything but the model is plain JSON.
    json.dumps({k: v for k, v in d.items() if k != "model"})


def test_results_dict_without_units_or_labels():
    beam = bz.parse_scheme({"B": {"spans": [4.0], "loads": [{"dist": {"w": 2.0}}], "results": ["moment", "reactions"]}})["B"]
    d = results_dict(beam, analysis.analyze(beam, ["moment"]))
    assert d["units"] is None
    assert d["cases"] == ["uncased"]
    assert d["reactions"]["by_node"][0]["uncased"]["Fy"] == pytest.approx(4.0)
    assert "max" not in d["reactions"]  # No force combinations to take the max over.
    assert d["moment"]["uncased"]["max"] == pytest.approx(4.0, rel=1e-4)  # wL²/8, sagging positive
    assert d["moment"]["uncased"]["x_max"] == pytest.approx(2.0, abs=0.02)  # Nearest station.


def test_block_puts_results_under_the_beam_id(tmp_path):
    from beamz9000.ymprint import beam_block

    (tmp_path / "analysis.yaml").write_text((EXAMPLES / "analysis.yaml").read_text())
    context = {**PAGE, "base_dir": str(tmp_path), "vars": {}}
    beam_block("_beam", {"scheme": "analysis.yaml", "beam": "factored_floor_beam"}, context)
    beam_block("_beam_c", {"scheme": "analysis.yaml", "beam": "cantilever", "namespace": "cant"}, context)
    assert set(context["vars"]) == {"factored_floor_beam", "cant"}
    assert context["vars"]["cant"]["reactions"]["by_node"][0]["D"]["Fy"] == pytest.approx(12.0)
    assert type(context["vars"]["factored_floor_beam"]["model"]).__name__ == "CBAModel"


def test_block_without_results_adds_nothing(tmp_path):
    from beamz9000.ymprint import beam_block

    context = {**PAGE, "base_dir": str(tmp_path), "vars": {}}
    beam_block("_beam_b", {"beam": {"spans": ["3 m"], "loads": [{"dist": {"w": "2 kN/m"}}]}}, context)
    assert context["vars"] == {}


def test_block_without_an_engine_draws_the_notice(tmp_path, monkeypatch):
    from beamz9000 import ymprint as block

    monkeypatch.setattr(analysis, "available_engines", lambda: [])
    seen = {}
    real = block.from_scheme
    monkeypatch.setattr(block, "from_scheme", lambda *a, **k: seen.setdefault("spec", real(*a, **k)))
    context = {**PAGE, "base_dir": str(tmp_path), "vars": {}}
    beam = {"spans": ["3 m"], "loads": [{"dist": {"w": "2 kN/m"}}], "results": ["forces"]}
    with pytest.warns(UserWarning, match="without results"):
        block.beam_block("_beam_b", {"beam": beam}, context)
    assert seen["spec"].notice[0].startswith("Results not shown")
    assert context["vars"] == {}


def test_results_are_usable_in_the_document(tmp_path):
    from beamz9000.ymprint import app

    (tmp_path / "analysis.yaml").write_text((EXAMPLES / "analysis.yaml").read_text())
    doc = {"Beam": [
        {"_beam": {"scheme": "analysis.yaml", "beam": "factored_floor_beam", "namespace": "fb"}},
        "Max reaction at B: {{ fb.reactions.max[1].Fy | round(1) }} {{ fb.units.force }}",
    ]}
    src = tmp_path / "doc.yaml"
    import yaml
    src.write_text(yaml.safe_dump(doc, allow_unicode=True))
    out = tmp_path / "out.pdf"
    app.render(src, out, base_dir=tmp_path, discover_config=False)
    text = "".join(p.get_text() for p in pymupdf.open(out))
    assert "Max reaction at B: 108.6 kN" in text


@pytest.mark.parametrize("engine", ["pycba", "pynite"])
def test_models_export_with_metadata_and_read_back(engine):
    pytest.importorskip(f"{engine}_tools")
    from ymprint import exports
    from ymprint.plugins import load_plugins

    load_plugins()  # Runs beamz9000's setup through its entry point.
    beam = bz.load_scheme(EXAMPLES / "analysis.yaml")["floor_beam"]
    model = analysis.analyze(beam, ["moment"], engine).model
    data = json.loads(exports.dumps({"model": model}))["model"]
    library = {"pycba": "pycba", "pynite": "Pynite"}[engine]
    assert data["metadata"]["library"] == library
    assert data["metadata"]["generator"] == f"{engine}-tools"
    assert data["metadata"]["library_version"] and data["metadata"]["generator_version"]
    back = json.loads(exports.dumps({"model": model}), object_hook=exports.decode_typed)["model"]
    assert type(back) is type(model)


def test_the_model_exports_by_path(tmp_path):
    from ymprint import exports
    from ymprint.plugins import load_plugins

    from beamz9000.ymprint import beam_block

    load_plugins()
    (tmp_path / "analysis.yaml").write_text((EXAMPLES / "analysis.yaml").read_text())
    context = {**PAGE, "base_dir": str(tmp_path), "vars": {}}
    beam_block("_beam", {"scheme": "analysis.yaml", "beam": "factored_floor_beam", "namespace": "fb"}, context)
    values = exports.evaluate_exports(
        {"model": "$fb.model", "Fy": "$fb.reactions.max[1].Fy"}, context["vars"], "calc.yml")
    data = json.loads(exports.dumps(values))
    assert data["model"]["metadata"]["generator"] == "pycba-tools"
    assert data["Fy"] == pytest.approx(108.56)


# --- `arrays`: the values along the beam --------------------------------------------


def _with_arrays(results):
    beam = bz.load_scheme(EXAMPLES / "analysis.yaml")["factored_floor_beam"]
    beam = beam.model_copy(update={"results": type(beam.results).model_validate(results)})
    return beam, analysis.analyze(beam, beam.results.quantities, array_points=beam.results.array_points)


def test_arrays_hold_each_quantity_by_combination():
    beam, result = _with_arrays(["arrays"])
    d = results_dict(beam, result)
    arrays = d["arrays"]
    assert set(arrays) == {"x", "shear", "moment", "axial", "deflection"}
    n = len(arrays["x"])
    assert n > 200
    assert arrays["x"] == sorted(arrays["x"])
    assert arrays["x"][0] == 0.0 and arrays["x"][-1] == pytest.approx(12.6)  # m, as the scheme
    for q in ("shear", "moment", "axial"):
        assert set(arrays[q]) == {"ULS1", "ULS2", "ULS3", "envelope"}
        assert all(len(arrays[q][c]) == n for c in ("ULS1", "ULS2", "ULS3"))
        assert len(arrays[q]["envelope"]["max"]) == len(arrays[q]["envelope"]["min"]) == n
    assert set(arrays["deflection"]) == {"SLS", "envelope"}
    assert len(arrays["deflection"]["SLS"]) == n
    # The same values the summary is taken from, in the same units.
    assert max(arrays["moment"]["ULS2"]) == pytest.approx(d["moment"]["ULS2"]["max"], rel=1e-5)
    assert min(arrays["deflection"]["SLS"]) == pytest.approx(d["deflection"]["SLS"]["min"], rel=1e-5)
    i = arrays["moment"]["ULS2"].index(max(arrays["moment"]["ULS2"]))
    assert arrays["x"][i] == pytest.approx(d["moment"]["ULS2"]["x_max"], rel=1e-5)
    json.dumps(arrays)


def test_arrays_draw_nothing_more():
    beam, _ = _with_arrays(["arrays"])
    assert beam.results.diagrams == []
    assert beam.results.requested
    assert bz.from_scheme(beam, analyze=True).diagrams == []


def test_arrays_with_diagrams_and_the_mapping_form():
    beam, result = _with_arrays({"diagrams": ["moment", "reactions", "arrays"]})
    assert beam.results.diagrams == ["moment"] and beam.results.reactions and beam.results.arrays
    assert beam.results.quantities == ["moment", "shear", "axial", "deflection"]
    beam, result = _with_arrays({"diagrams": ["forces"], "arrays": True})
    assert "arrays" in results_dict(beam, result)


def test_without_arrays_there_are_none():
    beam, result = _factored()
    assert "arrays" not in results_dict(beam, result)


def test_arrays_without_combinations_or_stiffness():
    beam = bz.parse_scheme({"B": {"spans": [4.0], "loads": [{"dist": {"w": 2.0}}], "results": ["arrays"]}})["B"]
    d = results_dict(beam, analysis.analyze(beam, beam.results.quantities))
    arrays = d["arrays"]
    # No stiffness: no deflection. No combinations: each case.
    assert set(arrays) == {"x", "shear", "moment", "axial"}
    assert set(arrays["moment"]) == {"uncased"}
    assert max(arrays["moment"]["uncased"]) == pytest.approx(4.0, rel=1e-3)
    assert arrays["shear"]["uncased"][0] == pytest.approx(4.0, rel=1e-3)


def test_arrays_with_a_number_of_points():
    beam, result = _with_arrays([{"arrays": 1000}, "forces", "deflections"])
    assert beam.results.arrays == 1000 and beam.results.array_points == 1000
    assert beam.results.diagrams == ["shear", "moment", "deflection"]
    d = results_dict(beam, result)
    arrays = d["arrays"]
    assert len(arrays["x"]) == 1000
    assert arrays["x"][0] == 0.0 and arrays["x"][-1] == pytest.approx(12.6)
    steps = [b - a for a, b in zip(arrays["x"], arrays["x"][1:])]
    assert max(steps) == pytest.approx(min(steps)) == pytest.approx(12.6 / 999)
    for q in ("shear", "moment", "axial"):
        assert all(len(arrays[q][c]) == 1000 for c in ("ULS1", "ULS2", "ULS3"))
        assert len(arrays[q]["envelope"]["max"]) == 1000
    assert len(arrays["deflection"]["SLS"]) == 1000
    # The diagrams keep the analysis stations.
    assert len(result.curve("moment", "ULS2").x) != 1000
    # Even stations can step over a peak under a point load: close, not exact.
    assert max(arrays["moment"]["ULS2"]) == pytest.approx(d["moment"]["ULS2"]["max"], rel=5e-3)


def test_arrays_listed_by_name_keep_the_analysis_stations():
    beam, result = _with_arrays(["arrays", "forces", "deflections"])
    assert beam.results.arrays is True and beam.results.array_points is None
    assert len(results_dict(beam, result)["arrays"]["x"]) == len(result.curve("moment", "ULS2").x)


@pytest.mark.parametrize("results", [
    {"arrays": 50},
    {"diagrams": ["forces", "arrays"], "arrays": 50},
    [{"arrays": 50}, {"diagrams": ["moment"]}, "shear"],
])
def test_arrays_points_in_each_form(results):
    beam, result = _with_arrays(results)
    assert beam.results.array_points == 50
    assert len(results_dict(beam, result)["arrays"]["x"]) == 50


@pytest.mark.parametrize("value", [1, 0, -5, 2.5, "many"])
def test_arrays_points_must_be_a_count(value):
    with pytest.raises(ValueError, match="number of evenly spaced points"):
        type(bz.parse_scheme({"B": {"spans": [4.0]}})["B"].results).model_validate({"arrays": value})


def test_names_and_mappings_mix_in_the_list():
    r = type(bz.parse_scheme({"B": {"spans": [4.0]}})["B"].results).model_validate(
        ["forces", {"combos": ["ULS1"]}, {"diagrams": ["deflection"]}, "reactions"])
    assert r.diagrams == ["deflection", "shear", "moment"] and r.reactions and r.combos == ["ULS1"]


def test_arrays_points_through_from_scheme():
    beam = bz.parse_scheme({"B": {"spans": [4.0], "loads": [{"dist": {"w": 2.0}}],
                                  "results": [{"arrays": 11}, "forces"]}})["B"]
    from beamz9000.spec import analyze_beam
    result, _ = analyze_beam(beam)
    arrays = results_dict(beam, result)["arrays"]
    assert arrays["x"] == pytest.approx([0.4 * i for i in range(11)])
    assert arrays["moment"]["uncased"][5] == pytest.approx(4.0, rel=1e-6)
