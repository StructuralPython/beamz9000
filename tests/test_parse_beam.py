"""parse_beam, and one beam's mapping (e.g. a `to_beamz()` dict) wherever a Beam works."""

import pytest

import beamz9000 as bz
from beamz9000 import units
from beamz9000.scheme import _has_quantity_strs

PLAIN = {
    "spans": [3.0, 3.0],
    "supports": ["pin", "roller", "roller"],
    "loads": [{"dist": {"x1": 0.0, "x2": 6.0, "case": "D", "w": 2.0}},
              {"point": {"p": 10.0, "x": 3.0, "case": "L", "label": "J0.1-3"}}],
    "results": ["forces", "reactions"],
}
IMPERIAL = {
    "spans": ["10 ft", "10 ft"],
    "supports": ["pin", "roller", "roller"],
    "loads": [{"dist": {"x1": "0 ft", "x2": "20 ft", "case": "D", "w": "0.2 kip/ft"}}],
    "results": ["forces", "reactions"],
}


def test_parse_beam_reads_plain_numbers_and_quantities():
    assert bz.parse_beam(PLAIN).spans == [3.0, 3.0]
    beam = bz.parse_beam(IMPERIAL)  # No environment named: "structural".
    assert units.label(beam.spans[0]) == "10 ft"
    assert units.si(beam.length) == pytest.approx(20 * 0.3048)


def test_parse_beam_takes_a_beam_and_an_environment_key():
    beam = bz.parse_beam(PLAIN)
    assert bz.parse_beam(beam) is beam
    assert units.label(bz.parse_beam({**IMPERIAL, "_environment": "structural"}).spans[0]) == "10 ft"
    assert units.label(bz.parse_beam(IMPERIAL, environment="structural").spans[0]) == "10 ft"


@pytest.mark.parametrize("data", [PLAIN, IMPERIAL])
def test_a_beam_mapping_works_wherever_a_beam_does(data, tmp_path):
    spec = bz.from_scheme(data)
    assert [d.kind for d in spec.diagrams] == ["shear", "moment"]
    assert bz.as_spec(data).nodes == spec.nodes
    assert bz.draw(data, tmp_path / "b.svg").read_text().startswith("<")
    assert bz.draw({"B1": data}, tmp_path / "s.svg").exists()  # A scheme's mapping, too.


def test_a_scheme_with_quantities_defaults_to_structural():
    scheme = bz.parse_scheme({"B1": IMPERIAL})
    assert scheme.environment == "structural"
    assert units.label(scheme["B1"].spans[0]) == "10 ft"
    assert bz.parse_scheme({"B1": PLAIN}).environment is None  # Nothing to parse: no environment.
    assert bz.parse_scheme({"B1": IMPERIAL}, environment="structural").environment == "structural"


def test_mixing_up_a_beam_and_a_scheme_says_which_to_use():
    with pytest.raises(ValueError, match=r"this is one beam.*use parse_beam\(data\)"):
        bz.parse_scheme(PLAIN)
    with pytest.raises(ValueError, match=r"this is a scheme of beams keyed by id.*use parse_scheme"):
        bz.parse_beam({"B1": PLAIN})
    with pytest.raises(ValueError, match=r"a beam needs `spans`"):
        bz.parse_beam({"loads": []})
    with pytest.raises(TypeError, match=r"a beam is a mapping"):
        bz.parse_beam([3.0, 3.0])


def test_an_unknown_unit_says_to_check_it():
    with pytest.raises(ValueError, match=r"'fts' is not a unit in environment 'structural'. Did you mean"):
        bz.parse_beam({**IMPERIAL, "spans": ["10 fts", "10 ft"]})


@pytest.mark.parametrize("value, found", [
    ("10 ft", True), ("-0.2 kip/ft", True), ("1e3 mm", True), (".5 m", True),
    ("pin", False), ("J0.1-3", False), ("CB3.0", False), (3.0, False), ("L", False),
])
def test_quantity_strs_are_spotted(value, found):
    assert _has_quantity_strs({"a": [value]}) is found
