"""The `_beam` block's help (its docstring, shown by ymprint's `_help: _beam`)."""

import inspect
import textwrap

import pytest

pytest.importorskip("ymprint")
pytest.importorskip("pycba_tools")
pymupdf = pytest.importorskip("pymupdf")

# ymprint's help panel hard-wraps preformatted text at about 67 characters on
# a Letter or A4 page; stay under it so nothing wraps mid-word.
PANEL_WIDTH = 64


def _help() -> list[str]:
    from beamz9000.ymprint import beam_block

    return inspect.getdoc(beam_block).splitlines()


def _example() -> str:
    lines = _help()
    start = lines.index("      _beam_b1:")
    end = next(i for i in range(start, len(lines)) if lines[i].strip().startswith("Or from a file"))
    return textwrap.dedent("\n".join(lines[start:end]))


def test_help_fits_the_help_panel():
    long = [line for line in _help() if len(line) > PANEL_WIDTH]
    assert long == []


def test_help_names_every_block_key():
    from beamz9000.ymprint import BeamBlock

    text = "\n".join(_help())
    assert [k for k in BeamBlock.model_fields if f"{k}:" not in text] == []


def test_help_example_renders(tmp_path):
    from beamz9000.ymprint import app

    body = textwrap.indent(_example(), "    ").lstrip()
    src = tmp_path / "doc.yaml"
    src.write_text(f"Everything:\n  - {body}\n  - \"A: {{{{ b1.reactions.max[0].Fy | round(1) }}}} {{{{ b1.units.force }}}}\"\n")
    out = tmp_path / "out.pdf"
    app.render(src, out, base_dir=tmp_path, discover_config=False)
    text = "".join(p.get_text() for p in pymupdf.open(out))
    assert "Beam B1, factored loads" in text
    assert "A: " in text and " kN" in text
