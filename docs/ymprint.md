# ymprint block

[ymprint](https://ymprint.structuralpython.com) builds PDF reports from YAML.
beamz9000 adds a `_beam` block that draws a beam's free-body diagram straight
into the report. The diagram is vector graphics with real, searchable text,
sized to the space the report gives it.

```bash
uv add "beamz9000[ymprint]"
```

ymprint needs Python 3.14 or later.

## Use it

beamz9000 registers `_beam` as an installed block (the `ymprint.blocks`
entry point), so `ym` renders it once both are installed:

```bash
ym convert report.yml
ym live report.yml
```

ymprint 0.12 and later read blocks from installed packages, so `ym` renders
`_beam` with nothing to register. The extra requires ymprint 0.17.3 or later.

In the report, point the block at a scheme file:

```yaml
Beam design:
  - Beam B1:
      - _beam_b1:
          scheme: beams.yaml       # relative to the report
          beam: B1                 # which beam, if the file has several
          caption: Beam B1 loading
```

or write the beam inline, in the {doc}`scheme format <scheme>`. Quantities
work without an `_environment` key (the "structural" environment is used):

```yaml
  - Cantilever C1:
      - _beam_c1:
          beam:
            spans: [3 m]
            cantilever: right
            node_labels: auto
            loads:
              - dist: {w: 4 kN/m, case: D}
              - point: {p: 10 kN, loc: L, case: L}
          width_ratio: 0.6
```

A beam built in Python can be passed in as a variable, e.g. `beam: $b1`, where
`b1` is a {class}`~beamz9000.scheme.Beam`, {class}`~beamz9000.spec.BeamSpec` or
one-beam {class}`~beamz9000.scheme.Scheme`.

## Options

| Key | Default | Meaning |
|---|---|---|
| `scheme` | | A beamz9000 scheme file, relative to the report. Live mode re-renders when it changes. |
| `beam` | | With `scheme`, the id of the beam to draw. Without it, the beam itself. |
| `width_ratio` | `1` | Width, as a fraction of the available width. |
| `height` | | Height, e.g. `60 mm`, `2.5 in`, `180 pt` (a plain number is points). The diagram is arranged to fill width × height (see {ref}`fitting <fitting-to-a-size>`). |
| `max_height_ratio` | `0.6` | Without `height`, the diagram takes its natural height, up to this fraction of the available height. Beyond it, the diagram is fitted to that height instead. |
| `font_size` | `9` | Text size, in points. Supports, arrowheads and legend swatches scale with it. |
| `legend` | | `auto`, `right`, `top` or `none`. Without it, the scheme's `display: {legend: ...}`, else `auto`. |
| `caption` | | A caption under the diagram, in the report's image caption style. |
| `theme` | `light` | `dark` draws light lines and text on a dark grey panel (see {ref}`ymprint-dark`). |
| `background` | | The colour behind the diagram, e.g. `"#000"`, or `none`. Without it, none for `light` and `#1e1e1e` for `dark`. |
| `environment` | `structural` | The forallpeople environment for an inline beam. |
| `namespace` | the beam's id | The variable the analysis results go in (see {ref}`ymprint-results`). |
| `layout` | | Any other {class}`~beamz9000.diagram.layout.Layout` setting, e.g. `{palette: ["#000", "#c00"]}`. |

Mistakes are reported as ymprint block errors that name the block, e.g.
`Block '_beam_c1': load 1 (point) at 9 m is off the beam (length 3 m)`.

While writing, `- _help: _beam` shows over the page in `ym live`: first
{func}`~beamz9000.ymprint.beam_block`'s docstring (the keys of a beam, its loads and
results, and an example with every key), then the block's own keys from
{class}`~beamz9000.ymprint.BeamBlock`, with their defaults (ymprint 0.19 and later).

### Checking as you type

With ymprint 0.19 or later, ymprint checks each `_beam` value before the block runs,
and its editor schema describes the block: `ym schema`, or the `ym.schema.json` that
`ymproj add` writes into a project (see ymprint's
[Editor support](https://ymprint.structuralpython.com/guide/editor-support.html)). An
editor such as VS Code then flags a misspelt key, an unknown load type, support or
result name, or a `height` that isn't a length, both in the block's own keys and in an
inline `beam:`, and suggests the keys as you write.

For scheme files, {func}`beamz9000.json_schema.scheme_schema` returns the same checks
as a JSON Schema. Write it to a file and point the editor at it:

```python
import json
from beamz9000.json_schema import scheme_schema

pathlib.Path("beamz9000.schema.json").write_text(json.dumps(scheme_schema(), indent=2))
```

```yaml
# yaml-language-server: $schema=beamz9000.schema.json
_environment: structural
B1:
  spans: [4.5 m, 2.5 m]
```

(ymprint-dark)=
### Dark mode

`theme: dark` draws the diagram for a dark background: light ink, dark beam
and support fills, and a load palette that reads on dark grey (Okabe-Ito with
sky blue first in place of its dark blue, and white in place of black). The
diagram sits on a `#1e1e1e` panel the size of the block:

```yaml
  - _beam_b1:
      scheme: beams.yaml
      theme: dark
```

On a page that is already dark, leave out the panel with `background: none`,
or match the page with e.g. `background: "#202124"`. Colours set in `layout`
win over the theme's, e.g. `layout: {ink: "#ffffff"}`. Outside ymprint, see {ref}`dark-theme`.

(ymprint-results)=
## Results in the document

When the scheme asks for `results`, the block analyses the beam once, draws
the results, and puts them in the document's variables under the beam's id
(for an inline beam, its `id`, else the block's id, e.g. `c1` for `_beam_c1`),
or under `namespace`. The rest of the document can then use them:

```yaml
Beam B1:
  - _beam:
      scheme: analysis.yaml
      beam: factored_floor_beam
      namespace: fb
  - "The largest reaction at B is {{ fb.reactions.max[1].Fy | round(1) }} {{ fb.units.force }}."
```

The values are in the units the scheme uses, or those its
`results: units` picks (see {ref}`result-units`); `units` says which. For
`factored_floor_beam` the variable holds:

```python
{
  "engine": "pycba",
  "units": {"force": "kN", "moment": "kN·m", "deflection": "mm", "rotation": "rad", "x": "m"},
  "cases": ["D", "L"],
  "combos": {"forces": ["ULS1", "ULS2", "ULS3"], "deflections": ["SLS"]},
  "reactions": {
    "max": [{"Fy": 26.9, "Mz": 0.0, "Fx": 0.0}, {...}, ...],   # one per support, left to right
    "min": [{...}, ...],
    "by_node": [{"D": {"Fy": 9.6, ...}, "L": {...}, "ULS1": {...}, ...}, ...],
  },
  "shear": {"ULS1": {"max": ..., "x_max": ..., "min": ..., "x_min": ...}, ..., "envelope": {...}},
  "moment": {...},
  "deflection": {"SLS": {...}, "envelope": {...}},
  "model": <the analysed pycba-tools CBAModel or Pynite FEModel3D>,
}
```

- Reactions are lists with one entry per support, left to right (free
  nodes have none): `reactions.max[1].Fy` is the second support's largest
  factored Fy, `reactions.by_node[1].D.Fy` its Fy in case D. `max` and `min`
  are there when the beam has force combinations. Loads without a `case` are
  under `uncased`.
- Each result asked for lists each load case, or, when its group has load
  combinations, each combination and their `envelope`, as `max` and `min`
  with where along the beam they occur (`x_max`, `x_min`). Moment is positive
  sagging.
- Each of the beam's named `envelopes` (see {ref}`named-envelopes`) is under
  the results it applies to, by name: `deflection.envelopes.Total.min`, and
  for force envelopes `reactions.envelopes.Uplift.min[0].Fy`.
- `units` is null for a scheme in plain numbers.

(result-arrays)=
### The values along the beam: `arrays`

List `arrays` under `results` to keep every computed value, not only the
largest and smallest. It draws nothing more:

```yaml
results: [forces, reactions, arrays]
```

The variable then has `arrays`: `x`, the station of each point along the beam
(in `units.x`), and shear, moment, axial force and deflection, each with one
list per load combination (or per load case, for a group without
combinations). Every list has one value per station, so
`fb.arrays.moment.ULS1[i]` is the moment at `fb.arrays.x[i]`:

```python
"arrays": {
  "x": [0.0, 1.26e-05, 0.0527, 0.1054, ...],
  "shear": {"ULS1": [...], "ULS2": [...], "ULS3": [...]},
  "moment": {"ULS1": [...], ...},
  "axial": {"ULS1": [...], ...},
  "deflection": {"SLS": [...], "envelope": {...}},
}
```

Like the other results, a quantity with load combinations also has their
`envelope`, the largest and smallest value at each station, and each named
envelope that applies is under `envelopes`:

```python
"moment": {"ULS1": [...], "ULS2": [...], "ULS3": [...],
           "envelope": {"max": [...], "min": [...]},
           "envelopes": {"Pattern": {"max": [...], "min": [...]}}}
```

`fb.arrays.moment.envelope.max[i]` is the largest factored moment at
`fb.arrays.x[i]`.

The stations are the analysis's own: evenly spaced, with a pair either side of
each support and point load so the jumps are kept.

To choose how many points there are, give `arrays` a number. The values are then
taken at that many evenly spaced stations, from one end of the beam to the
other:

```yaml
results: [{arrays: 1000}, forces, deflections]
```

`x` then steps by the length over 999. The diagrams keep the analysis's own
stations. Even stations can step over a peak under a point load, so a largest
value read from the arrays can be a little smaller than the one in `moment.max`.
The mapping form takes the number too: `results: {diagrams: [forces], arrays: 1000}`.

The values are in the same
units as the rest of the results and are not rounded. Shear, moment and axial
force are analysed for `arrays` even when they are not drawn; deflection
needs the beam's stiffness (`e` and `i`, or `ei`) and is left out without it.

### Exporting the results and the model

Everything but `model` is plain numbers, strings, lists and dicts, so the
variable can be exported as it is:

```yaml
_export:
  fb: $fb
```

`model` is exported too: beamz9000 registers a ymprint export serializer that
writes it with its tools package's `dump_dict`. The JSON is the model's input
data with a `metadata` block naming the library and the versions that wrote it:

```json
"metadata": {"library": "pycba", "library_version": "1.0.2",
             "generator": "pycba-tools", "generator_version": "0.2.0"}
```

A document that reads the export back through `_data` gets a model again,
built with the tools package's `load_dict` (call `analyze()` on it for
results). Export only part of the variable with a path (ymprint 0.13 and
later):

```yaml
_export:
  fb_model: $fb.model
  Fy_max_B: $fb.reactions.max[1].Fy
```

In Python, `beam.analyze()` gives the same results with the same paths, as a
{class}`~beamz9000.results.BeamResults` (see {ref}`python-results`).

## In your own application

Your own ymprint applications pick up `_beam` as an installed block too,
unless they're created with `plugin_blocks=False`. To add it explicitly, or
under another code, use {func}`~beamz9000.ymprint.register`:

```python
from ymprint import Ymprint
from beamz9000.ymprint import register

app = Ymprint(name="calcsheet")
register(app)              # as _beam; register(app, "_fbd") for another code
cli = app.cli()
```

## Outside ymprint

The block draws with {class}`~beamz9000.render.reportlab.ReportLabRenderer`,
which works in any ReportLab document:

```python
from beamz9000.render.reportlab import ReportLabRenderer

renderer = ReportLabRenderer(width=468, height=180)          # points
layout = bz.Layout(font_size_pt=8)
diagram = bz.beam_diagram("beams.yaml", layout, aspect=renderer.aspect,
                          margin=renderer.margin, width=renderer.width_pt)
story.append(renderer.flowable(diagram))                     # a platypus Flowable
renderer.save(diagram, "B1.pdf")                             # or a one-page PDF
```

Install it with `uv add "beamz9000[reportlab]"`.
