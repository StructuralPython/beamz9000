"""draw() without a path, and jupyter_display: a Drawing that shows inline in Jupyter."""

import re
import sys

import pytest

import beamz9000 as bz

BEAM = {"spans": ["4 m", "3 m"], "loads": [{"dist": {"w": "4.5 kN/m", "case": "D"}}]}


def _format(obj) -> dict:
    """The mime bundle IPython would display for 'obj'."""
    from IPython.core.formatters import DisplayFormatter

    data, _ = DisplayFormatter().format(obj)
    return data


def test_draw_without_a_path_returns_a_drawing_that_shows_as_svg():
    drawing = bz.draw(BEAM)
    assert isinstance(drawing, bz.Drawing)
    data = _format(drawing)
    assert data["image/svg+xml"].startswith("<svg")
    assert "image/png" not in data  # One copy of the image only.
    assert drawing.svg.split(">", 1)[1] == data["image/svg+xml"].split(">", 1)[1]  # Fitted to the width.


def test_a_matplotlib_renderer_shows_as_png():
    data = _format(bz.draw(BEAM, renderer=bz.MatplotlibRenderer()))
    assert data["image/png"][:8] == b"\x89PNG\r\n\x1a\n"
    assert "image/svg+xml" not in data


def test_a_drawing_saves_to_any_format(tmp_path):
    drawing = bz.draw(BEAM)
    assert drawing.save(tmp_path / "b.svg").read_text().startswith("<svg")
    assert drawing.save(tmp_path / "b.png").read_bytes()[:4] == b"\x89PNG"


def test_jupyter_display_shows_it_and_still_saves(monkeypatch, tmp_path):
    import IPython.display

    shown = []
    monkeypatch.setattr(IPython.display, "display", shown.append)
    path = bz.draw(BEAM, tmp_path / "b.png", jupyter_display=True)
    assert path == tmp_path / "b.png" and path.exists()
    assert len(shown) == 1 and isinstance(shown[0], bz.Drawing)
    assert isinstance(shown[0].renderer, bz.MatplotlibRenderer)  # Shown as it was saved.
    drawing = bz.draw(BEAM, jupyter_display=True)
    assert shown[-1] is drawing


def test_jupyter_display_without_ipython_says_so(monkeypatch):
    monkeypatch.setitem(sys.modules, "IPython", None)
    monkeypatch.setitem(sys.modules, "IPython.display", None)
    with pytest.raises(ImportError, match="needs IPython"):
        bz.draw(BEAM, jupyter_display=True)


def test_draw_with_a_path_returns_the_path(tmp_path):
    assert bz.draw(BEAM, tmp_path / "b.svg") == tmp_path / "b.svg"


def test_inline_svg_fits_the_output_width():
    drawing = bz.draw(BEAM)
    inline = _format(drawing)["image/svg+xml"]
    width, height = re.search(r'<svg[^>]* width="([^"]+)" height="([^"]+)"', drawing.svg).groups()
    head = re.match(r"<svg[^>]*>", inline).group(0)
    assert 'width="100%"' in head and f"max-width:{width}px" in head and "height:auto" in head
    assert f'height="{height}"' not in head and "viewBox=" in head
    # Only the inline copy changes: the rest of the SVG, and .svg, are as drawn.
    assert inline.split(">", 1)[1] == drawing.svg.split(">", 1)[1]
    assert f'width="{width}"' in drawing.svg


def test_hatch_pattern_ids_are_the_same_in_every_drawing():
    def ids(trib):
        beam = {"spans": ["4 m"], "loads": [{"pressure": {"q": "2 kPa", "trib": trib, "case": "D"}}]}
        return set(re.findall(r'<pattern id="([^"]+)"', bz.draw(beam).svg))

    assert ids("3 m") == ids("1.5 m") == {"hatch0"}


def test_an_id_prefix_goes_before_every_id():
    beam = {"spans": ["4 m"], "loads": [{"pressure": {"q": "2 kPa", "trib": "3 m", "case": "D"},},
                                        {"pressure": {"q": "3 kPa", "trib": "1 m", "case": "L"}}]}
    svg = bz.draw(beam, renderer=bz.SVGRenderer(id_prefix="b1-")).svg
    ids = set(re.findall(r'id="([^"]+)"', svg))
    assert ids == {"b1-hatch0", "b1-hatch1"}
    assert all(f"url(#{i})" in svg for i in ids)
    assert "url(#hatch" not in svg


def test_an_id_prefix_must_make_valid_ids():
    with pytest.raises(ValueError):
        bz.SVGRenderer(id_prefix="1b")
    with pytest.raises(ValueError):
        bz.SVGRenderer(id_prefix='a" onload="x')
