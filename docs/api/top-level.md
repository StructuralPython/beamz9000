# beamz9000

```{eval-rst}
.. autofunction:: beamz9000.draw
.. autofunction:: beamz9000.analyze
.. autoclass:: beamz9000.drawing.Drawing
   :members: save, show, svg
```

The package also re-exports {func}`~beamz9000.scheme.load_scheme`,
{func}`~beamz9000.scheme.parse_scheme`,
{func}`~beamz9000.scheme.parse_beam`, {class}`~beamz9000.scheme.Scheme`,
{class}`~beamz9000.scheme.Beam`, {class}`~beamz9000.spec.BeamSpec`,
{func}`~beamz9000.spec.from_scheme`, {class}`~beamz9000.diagram.layout.Layout`,
{func}`~beamz9000.diagram.compose.beam_diagram`,
{func}`~beamz9000.diagram.compose.as_spec`, the
{class}`~beamz9000.graphics.elements.Shape`,
{class}`~beamz9000.graphics.elements.Text` and
{class}`~beamz9000.graphics.elements.Group` elements, and both renderers.

`bz.analyze` and {class}`~beamz9000.results.BeamResults` are in
{mod}`beamz9000.results`; the lower-level analysis lives in {mod}`beamz9000.analysis`.
