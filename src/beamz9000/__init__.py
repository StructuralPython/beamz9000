"""
beamz9000: beam free-body diagrams from a simple YAML scheme.

The pipeline is: scheme YAML -> `scheme.Beam` (pydantic, validated) ->
`spec.BeamSpec` (engine-neutral floats) -> shapely-based graphics elements ->
a renderer (matplotlib, SVG).

    import beamz9000 as bz
    bz.draw("examples/beam_scheme.yaml", "B1.png")
    r = bz.analyze("examples/analysis.yaml", "floor_beam")   # its BeamResults
"""

from __future__ import annotations

import pathlib
from typing import Optional, Union

from beamz9000.diagram import DARK_BACKGROUND, Layout, as_spec, beam_diagram
from beamz9000.drawing import Drawing
from beamz9000.graphics.elements import Group, Shape, Text
from beamz9000.render import MatplotlibRenderer, SVGRenderer
from beamz9000.results import BeamResults, ResultNode, analyze
from beamz9000.scheme import Beam, Scheme, load_scheme, parse_beam, parse_scheme
from beamz9000.spec import BeamSpec, from_scheme

__version__ = "0.17.0"  # flit builds the package with this version; bump it for a release.


def draw(obj, path: Optional[Union[str, pathlib.Path]] = None, layout: Optional[Layout] = None,
         beam_id: Optional[str] = None, renderer=None,
         jupyter_display: bool = False) -> Union[pathlib.Path, Drawing]:
    """
    Draws the free-body diagram of 'obj' (a scheme file path, Scheme, Beam,
    one beam's mapping such as a `to_beamz()` dict, BeamSpec, or an
    already-built diagram Group) to 'path', and returns the path. The suffix
    picks the format: .svg uses the native SVGRenderer, anything else (png,
    pdf, ...) the MatplotlibRenderer, unless 'renderer' is given.

    Without 'path', returns a `Drawing` instead, which shows inline in a
    Jupyter notebook as the last expression of a cell (and has `.save(path)`
    and `.svg`). With 'jupyter_display', the diagram is also displayed inline
    right away, e.g. in a loop or with 'path' (this needs IPython):

        bz.draw(beam)                                   # last line of a cell
        bz.draw(beam, "B1.png", jupyter_display=True)   # save and show

    A renderer with a `height` sets the output's exact size, and the diagram
    is arranged to fill it (see `beam_diagram`'s 'aspect'). With
    `layout.font_size_pt`, text is that many points high in the output.

    With `layout.theme="dark"`, the diagram has light lines and text (see
    `beam_diagram`) on a DARK_BACKGROUND background, unless 'renderer' sets
    its own background: `SVGRenderer(background=None)` is transparent, for a
    page that is already dark.

        bz.draw(beam, "B1.svg", bz.Layout(theme="dark"))
    """
    if path is not None:
        path = pathlib.Path(path)
    if renderer is None:
        svg = path is None or path.suffix.lower() == ".svg"
        renderer = SVGRenderer() if svg else MatplotlibRenderer()
    if layout is not None and layout.theme == "dark" and "background" not in renderer.model_fields_set:
        renderer = renderer.model_copy(update={"background": DARK_BACKGROUND})
    if isinstance(obj, Group):
        diagram = obj
    else:
        diagram = beam_diagram(obj, layout, beam_id, aspect=renderer.aspect, margin=renderer.margin,
                               width=renderer.width_pt)
    drawing = Drawing(diagram, renderer)
    if jupyter_display:
        drawing.show()
    if path is None:
        return drawing
    return renderer.save(diagram, path)


__all__ = [
    "Beam", "BeamResults", "BeamSpec", "Drawing", "Group", "Layout", "MatplotlibRenderer", "SVGRenderer", "Scheme",
    "ResultNode", "Shape", "Text", "analyze", "as_spec", "beam_diagram", "draw", "from_scheme", "load_scheme", "parse_beam", "parse_scheme",
]
