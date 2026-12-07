"""
A drawn diagram that shows itself in Jupyter: what `beamz9000.draw` returns
when it is not given a path.
"""

from __future__ import annotations

import pathlib
import re
from typing import Union

from beamz9000.graphics.elements import Group
from beamz9000.render import MatplotlibRenderer, SVGRenderer


class Drawing:
    """
    A free-body diagram and the renderer it was arranged for. In a Jupyter
    notebook it shows inline as the last expression of a cell: as SVG, or as
    PNG when the renderer is a MatplotlibRenderer. `.save(path)` writes it to
    a file, and `.svg` is its SVG text.
    """

    def __init__(self, diagram: Group, renderer):
        self.diagram = diagram
        self.renderer = renderer

    @property
    def _inline_renderer(self):
        """The renderer for inline display: SVG unless the renderer makes images (matplotlib)."""
        if isinstance(self.renderer, (SVGRenderer, MatplotlibRenderer)):
            return self.renderer
        return SVGRenderer()

    @property
    def svg(self) -> str:
        """The diagram as SVG text."""
        renderer = self.renderer if isinstance(self.renderer, SVGRenderer) else SVGRenderer()
        return renderer.to_string(self.diagram)

    def _repr_mimebundle_(self, include=None, exclude=None):
        # One format only, so a notebook keeps a single copy of the image.
        renderer = self._inline_renderer
        if isinstance(renderer, MatplotlibRenderer):
            return {"image/png": renderer.to_bytes(self.diagram, format="png")}
        return {"image/svg+xml": _fit_width(renderer.to_string(self.diagram))}

    def save(self, path: Union[str, pathlib.Path]) -> pathlib.Path:
        """
        Saves the diagram to 'path' with its renderer; an SVGRenderer
        diagram saved to another suffix (png, pdf, ...) uses matplotlib.
        """
        path = pathlib.Path(path)
        renderer = self.renderer
        if isinstance(renderer, SVGRenderer) and path.suffix.lower() != ".svg":
            renderer = MatplotlibRenderer()
        return renderer.save(self.diagram, path)

    def show(self) -> None:
        """Displays the diagram inline in a Jupyter notebook (needs IPython)."""
        try:
            from IPython.display import display
        except ImportError as err:
            raise ImportError(
                "showing a diagram inline needs IPython, as in a Jupyter notebook: "
                "pip install ipython (or save it to a file with a path)"
            ) from err
        display(self)

    def __repr__(self) -> str:
        return f"<beamz9000 Drawing ({type(self.renderer).__name__}); save it with .save(path)>"


def _fit_width(svg: str) -> str:
    """
    'svg' made to fit the width it is shown in: 100% wide, but no wider than
    its own width, and as tall as its viewBox makes it. Shown at a fixed
    width, a drawing wider than a notebook's output area is cut off.
    """
    m = re.match(r'(<svg\b[^>]*?) width="([^"]+)" height="([^"]+)"', svg)
    if m is None:
        return svg
    head, width, _ = m.groups()
    return f'{head} width="100%" style="max-width:{width}px;height:auto"' + svg[m.end():]
