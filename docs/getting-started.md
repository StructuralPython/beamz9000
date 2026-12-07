# Get started

## Install

beamz9000 needs Python 3.12 or later.

::::{tab-set}
:::{tab-item} uv
```bash
uv add beamz9000
```
:::
:::{tab-item} pip
```bash
pip install beamz9000
```
:::
::::

## Describe a beam

Save this as `beams.yaml`:

```{literalinclude} ../examples/gallery.yaml
:language: yaml
:end-before: "propped_cantilever:"
```

Write quantities such as `6 m` and `4.5 kN/m`, or plain numbers in any
consistent units. Quantities are read in forallpeople's "structural"
environment unless `_environment` names another.

## Draw it

```python
import beamz9000 as bz

bz.draw("beams.yaml", "simple_udl.png")
```

```{beam-figure} gallery.yaml simple_udl
```

The file suffix picks the format:

| Suffix | Renderer | Notes |
|---|---|---|
| `.svg` | `SVGRenderer` | Native SVG. Labels are `<text>` elements. |
| `.png` | `MatplotlibRenderer` | Raster, 150 dpi by default. |
| `.pdf` | `MatplotlibRenderer` | Fonts embedded as TrueType, so text stays selectable. |

When a file holds several beams, name the one to draw with `beam_id`:

```python
bz.draw("beams.yaml", "B2.pdf", beam_id="B2")
```

### In Jupyter

Without a path, `draw` returns a {class}`~beamz9000.drawing.Drawing`, which
shows inline as the last line of a cell. `jupyter_display=True` shows it right
away instead, e.g. in a loop or while saving:

```python
bz.draw("beams.yaml", beam_id="B2")                    # shows inline
bz.draw("beams.yaml", "B2.png", jupyter_display=True)  # saves and shows

drawing = bz.draw("beams.yaml", beam_id="B2")
drawing.save("B2.pdf")                                 # or .svg, .png
```

It shows as SVG, or as PNG with `renderer=bz.MatplotlibRenderer()`.
`jupyter_display` needs IPython, which Jupyter provides.

Each SVG names its hatch patterns `hatch0`, `hatch1`, ... When you inline
several SVGs in one HTML page yourself, give each its own `id_prefix` so they
don't use each other's hatches:

```python
bz.draw("beams.yaml", "B1.svg", beam_id="B1", renderer=bz.SVGRenderer(id_prefix="b1-"))
```

## Work with the parsed scheme

`load_scheme` returns a validated {class}`~beamz9000.scheme.Scheme`. Each beam
knows its resolved geometry and loads:

```python
scheme = bz.load_scheme("beams.yaml")
beam = scheme["simple_udl"]

beam.length          # 6.000 m
beam.nodes           # [0.000 m, 6.000 m]
beam.node_supports   # ['pin', 'roller']
for load in beam.resolved_loads:
    print(load.kind, load.case, load.x1, load.x2, load.mag1)
```

A scheme can also come from data you already have:

```python
scheme = bz.parse_scheme({
    "B1": {"spans": [6000], "loads": [{"dist": {"w": 4.5, "case": "D"}}]},
})
```

(from-python)=
## From Python

One beam's mapping, the same keys as a beam in a scheme file, works wherever a
beam does: {func}`~beamz9000.draw`, {func}`~beamz9000.spec.from_scheme` and
{func}`~beamz9000.diagram.compose.as_spec` take it as is, and {func}`~beamz9000.scheme.parse_beam`
turns it into a validated {class}`~beamz9000.scheme.Beam`:

```python
beam = {
    "spans": ["4 m", "3 m"],
    "loads": [{"dist": {"w": "4.5 kN/m", "case": "D"}}],
    "results": ["forces", "reactions"],
}
bz.draw(beam, "B1.svg")
bz.parse_beam(beam).length   # 7.000 m
```

That is the form [loadtracer](https://github.com/structuralpython/loadtracer)
and [papermodels](https://github.com/structuralpython/papermodels) export, so
their members draw directly:

```python
bz.draw(tracer.to_beamz("FB3.1", results=["forces", "reactions"]), "FB3.1.svg")
bz.draw(element.to_beamz(length_unit="ft"), "J1.svg")
```

Quantity strings are read in the "structural" environment, unless
`parse_beam(..., environment=...)` or an `_environment` key names another.
Passing one beam to `parse_scheme`, or a scheme to `parse_beam`, is an error
that says which to use.

## Next steps

- {doc}`scheme` describes every key in the format.
- {doc}`gallery` shows common beams with their schemes.
- {doc}`customizing` changes sizes, colours and fonts.
