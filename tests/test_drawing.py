"""draw() without a path, and jupyter_display: a Drawing that shows inline in Jupyter."""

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
    assert drawing.svg == data["image/svg+xml"]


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


def test_two_inline_drawings_dont_share_pattern_ids():
    import re

    def ids(trib):
        beam = {"spans": ["4 m"], "loads": [{"pressure": {"q": "2 kPa", "trib": trib, "case": "D"}}]}
        svg = bz.draw(beam).svg
        found = set(re.findall(r'id="([^"]+)"', svg))
        assert found and all(f"url(#{i})" in svg or i.startswith("bz") for i in found)
        return found

    assert not ids("3 m") & ids("1.5 m")
    assert ids("3 m") == ids("3 m")  # The same drawing: the same SVG.
