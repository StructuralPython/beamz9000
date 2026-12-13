"""The `_beam` block's schema, and the JSON Schemas of beams as written."""
import copy
import pathlib
import textwrap

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from ruamel.yaml import YAML

from beamz9000.json_schema import beam_schema, scheme_schema
from beamz9000.scheme import parse_beam, parse_scheme

ymprint = pytest.importorskip("ymprint")
from beamz9000.ymprint import BeamBlock, beam_block  # noqa: E402

ROOT = pathlib.Path(__file__).parents[1]
SCHEMES = sorted(ROOT.glob("examples/*.yaml"))


def load(path):
    return YAML(typ="safe").load(path.read_text())


def docstring_example() -> dict:
    doc = beam_block.__doc__
    start = doc.rindex("\n", 0, doc.index("_beam_b1:\n")) + 1
    end = doc.rindex("\n", 0, doc.index("Or from a file"))
    return YAML(typ="safe").load(textwrap.dedent(doc[start:end]))


def test_the_block_declares_its_schema():
    assert beam_block.ym_schema is BeamBlock


@pytest.mark.parametrize("path", SCHEMES, ids=lambda p: p.name)
def test_the_example_schemes_are_valid(path):
    data = load(path)
    parse_scheme(copy.deepcopy(data))  # the parser accepts it ...
    errors = list(Draft202012Validator(scheme_schema()).iter_errors(data))
    assert not errors, best_match(iter(errors)).message  # ... and so does the schema


def test_the_docstring_example_is_valid():
    document = {"Beam": [docstring_example()]}
    errors = list(Draft202012Validator(ymprint.Ymprint().json_schema()).iter_errors(document))
    assert not errors, best_match(iter(errors)).message


@pytest.mark.parametrize("block, where, message", [
    ({"beam": {"spans": ["4 m"], "spams": 1}}, "beam", "('spams' was unexpected)"),
    ({"beam": {"spans": ["4 m"], "loads": [{"dsit": {"w": 1}}]}}, "beam/loads/0", "('dsit' was unexpected)"),
    ({"beam": {"spans": ["4 m"], "loads": [{"point": {"p": 1, "lco": 2}}]}}, "beam/loads/0/point", "('lco' was unexpected)"),
    ({"beam": {"spans": ["4 m"], "supports": ["pin", "rollr"]}}, "beam/supports/1", "'rollr' is not one of"),
    ({"beam": {"spans": ["4 m"], "results": ["forces", "deflecton"]}}, "beam/results/1", "'deflecton' is not one of"),
    ({"beam": {"spans": ["4 m"], "results": {"diagrams": ["forces"], "engine": "fem"}}}, "beam/results/engine", "'fem'"),
    ({"beam": {"loads": []}}, "beam", "'spans' is a required property"),
    ({"beam": "B1", "legend": "bottom"}, "legend", "'bottom' is not one of"),
    ({"beam": "B1", "height": "sixty"}, "height", "'sixty' does not match"),
])
def test_a_mistake_gets_one_error_where_it_is(block, where, message):
    errors = list(Draft202012Validator(ymprint.Ymprint().json_schema()).iter_errors({"X": {"_beam": block}}))
    assert len(errors) == 1, [e.message for e in errors]
    assert "/".join(map(str, errors[0].absolute_path)) == f"X/_beam/{where}"
    assert message in errors[0].message


@pytest.mark.parametrize("beam", [
    {"spans": [4.5, 2.5], "cantilever": "right", "loads": [{"dist": {"w": 2.5}}]},
    {"spans": ["6 m"], "supports": {0: "fixed", 1: {"spring": "5 kN/mm"}}, "node_labels": "auto"},
    {"spans": ["6 m"], "loads": [{"type": "point", "p": "10 kN", "x": "3 m"}], "results": "forces"},
    {"spans": ["6 m"], "loads": [{"moment": {"m": "5 kN*m", "span_loc": [0, "S"]}}],
     "results": [{"diagrams": ["moment"]}, {"reactions": True}]},
    {"spans": ["6 m"], "foundation": {"ks": [None, "5 MPa/m"], "width": "600 mm"}, "results": ["pressure"],
     "supports": ["free", "free"]},
    {"spans": ["4 m", "4 m"], "occupancies": [{"office": {"D": "1 kPa", "L": "2.4 kPa"}}],
     "loads": [{"pressure": {"occupancy": "office", "trib": "3 m"}}],
     "load_combos": [{"ULS": {"D": 1.25, "L": 1.5}}], "display": {"legend": False}},
])
def test_valid_beams_are_valid_to_both(beam):
    parse_beam(copy.deepcopy(beam))
    errors = list(Draft202012Validator(beam_schema()).iter_errors(beam))
    assert not errors, best_match(iter(errors)).message
