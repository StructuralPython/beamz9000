# Analysis

List anything under `results` and beamz9000 analyses the beam before drawing
it. The diagram then shows a diagram below the dimensions for each result you
asked for and, if you list `reactions`, each support's reactions under it.
Without load combinations, every load case is drawn in its own colour. With
them, the results are envelopes over the combinations.

## Install an engine

The analysis runs on [pycba](https://github.com/ccaprani/pycba) through
[pycba-tools](https://github.com/StructuralPython/pycba-tools) by default, or
on [PyniteFEA](https://github.com/JWock82/Pynite) through
[pynite-tools](https://github.com/StructuralPython/pynite-tools):

```bash
uv add "beamz9000[pycba]"    # pycba-tools, the default engine
uv add "beamz9000[pynite]"   # pynite-tools
```

Without an engine, a beam with `results` is drawn without them, with a
warning, and a note where they would be: *Results not shown: the pycba
analysis engine is not installed.* pycba is licensed under the AGPL-3.0; PyniteFEA under the MIT
licence.

## Ask for results

```yaml
results: [forces, deflections, reactions]
```

| Name | Draws |
|---|---|
| `reactions` | each support's reactions, under it |
| `forces` | shear and moment |
| `shear` | shear |
| `moment` | moment |
| `deflection`, `deflections` | deflection |
| `rotation`, `rotations` | rotation |
| `pressure` | the soil pressure under a beam on a `foundation` (see below) |
| `axial`, `axial_force` | axial force, from angled point loads (see below) |
| `arrays` | nothing more: keeps shear, moment, axial force and deflection at every station in the results, for reports; `{arrays: 1000}` takes them at 1000 evenly spaced stations (see {ref}`result-arrays`) |

The mapping form also picks the engine:

```yaml
results:
  diagrams: [forces, rotations, reactions]
  engine: pynite      # pycba (the default) | pynite | auto
  combos: [ULS1, ULS2]   # optional: only these load combinations
```

The mapping takes only `diagrams`, `reactions`, `arrays`, `engine`, `combos`
and `units`. An unknown key, a misspelt result name, a combination that is not in
`load_combos`, or deflections on a beam without its stiffness is an error that
names what is accepted.

pycba is the default. `auto` uses pycba-tools when it is installed, and
pynite-tools otherwise. Both engines give the same results.

## What is analysed

- Each load case is analysed on its own. An occupancy contributes one load per
  case in it. Every case gets a colour in the legend.
- Loads without a `case` are taken as already factored. They form one unnamed
  case, drawn in black with no legend entry. With load combinations they are
  left out, as they belong to no combination.
- Deflection and rotation need the beam's stiffness, `e` and `i` or `ei`.
  Asking for them without it is an error. Forces alone need no stiffness:
  they are found with EI = 1, which is exact for a prismatic beam on rigid
  supports.
- A `spring` or `rotational_spring` needs a stiffness, and a beam on springs
  needs its EI.
- An angled point load's vertical component goes to the engine; its
  horizontal component is found by statics. The first pin, fixed support or
  rotational spring carries all of it, and rollers and vertical springs slide,
  so the axial force at a section is the sum of the horizontal components on
  the side of it away from that support. With two or more such supports, the
  first still carries all of it, with a warning: their real shares depend on
  axial and support stiffnesses a beam scheme doesn't give. A beam with angled
  loads and none of them can't carry the horizontal components, and raises an
  error.
- A beam on a `foundation` needs its EI. See {ref}`foundations`.
- [`sections`](scheme.md#sections) vary the stiffness along the beam (a
  haunch, a taper, a step). pycba analyses each span with a non-prismatic
  element whose EI follows the sections exactly, a cubic for a taper in depth.
  `engine: auto` picks pycba; Pynite is refused. A beam with sections can't be
  written by `model_dict` yet, as pycba-tools' JSON has no varying EI.
- `g` and `a` (shear modulus and shear area), or `ga`, add shear
  deformation: the pycba engine then uses Timoshenko elements. Give either
  `ga` or both `g` and `a`. The pynite engine ignores them, with a warning;
  `engine: auto` picks pycba. pycba can't combine them with a foundation.

(load-combinations)=
## Load combinations

With `load_combos`, results are factored envelopes: the largest and smallest
value at each point over the combinations, drawn in black as a max curve and a
min curve, each filled to the axis.

```yaml
load_combos:              # a plain list applies to every result
  - ULS1: {D: 1.4}
  - ULS2: {D: 1.25, L: 1.5}
```

```yaml
load_combos:              # or one set per group of results
  forces:                 # reactions, shear and moment
    - ULS1: {D: 1.4}
    - ULS2: {D: 1.25, L: 1.5}
  deflections:            # deflection and rotation
    - SLS: {D: 1.0, L: 1.0}
```

- A result whose group has no combinations shows each load case instead. For
  example, with only `forces:` combinations, deflections are drawn per case.
- Reactions list each load case's components, then the factored `max` and
  `min` of each component over the `forces` combinations.
- `combos` under `results` shows only the combinations it names, each of
  which must be one of the `load_combos`. A group none of whose combinations
  is named keeps all of them, so `combos: [ULS2]` narrows the forces and
  leaves the deflections enveloped over `SLS`.
- A factor on a case that no load uses is ignored, so a standard set of
  combinations can be shared between beams. A combination may not share a
  load case's name.

```{literalinclude} ../examples/analysis.yaml
:language: yaml
:start-at: "factored_floor_beam:"
:end-before: "# A strip footing"
```

```{beam-figure} analysis.yaml factored_floor_beam
:size: 6.5 5.6
```

(named-envelopes)=
## Named envelopes

`envelopes` names sets of combinations to envelope on their own, such as the
total and live load deflections a serviceability check compares with
different limits, or an uplift envelope beside the pattern loading:

```yaml
envelopes:
  Total: [SLS1, SLS2, SLS3]
  Live: [LL1, LL2]
```

- An envelope's combinations must all be in one group. Force combinations
  give shear, moment, reactions, pressure and axial envelopes; deflection
  combinations give deflection and rotation envelopes.
- A diagram with named envelopes draws each one's max and min curves in its
  own colour, with a legend key, in place of the envelope over the whole
  group. The drawn reactions keep the whole group's max and min.
- Each is in the results under its name (see {ref}`ymprint-results`), and the
  group's `envelope` is still there.
- Every combination an envelope names is analysed, even one left out of
  `results: combos`. An envelope may not share a load case's name.

```{literalinclude} ../examples/analysis.yaml
:language: yaml
:start-at: "deflection_envelopes:"
```

```{beam-figure} analysis.yaml deflection_envelopes
:size: 6.5 4.2
```

(foundations)=
## Beams on a foundation

```{literalinclude} ../examples/analysis.yaml
:language: yaml
:start-at: "# A strip footing"
```

```{beam-figure} analysis.yaml on_foundation
:size: 6.5 7.2
```

- **pycba** (through pycba-tools) analyses each span on its foundation, divided
  into short pieces. **pynite** (through pynite-tools) puts closely spaced
  support springs along the beam. The two agree to within a fraction of a
  percent.
- A **compression-only** foundation is not linear, so each load case and each
  combination is analysed on its own, until the edge of the contact stops
  moving. A combination's results are not the sum of its cases'.
- A foundation **stiffer in compression than in tension**, but not compression
  only, needs the pycba engine. `engine: auto` picks it, and `engine: pynite`
  says so: Pynite allows one spring per direction at a node.
- **pressure** is the soil pressure (compression positive), drawn below its
  axis like the pressure block under a footing: the foundation's modulus in
  use times the deflection, over the `width`. A foundation given by `kf`
  without a `width` draws the **foundation reaction** per length instead.
- A beam that would lift clear of a compression-only foundation, with no
  supports to hold it, can't be analysed, and the error says so.

## Reading the diagram

```{beam-figure} analysis.yaml floor_beam
:size: 6.5 5.2
```

- **Reactions** read `↑ 9.93 kN`: an arrow for the direction (`↑` `↓` for
  vertical, `→` `←` for horizontal, `↺` `↻` for moment) and the magnitude, one
  line per load case, then `max` and `min` lines with load combinations. Where
  supports are close together, a support's reactions move toward open space or
  go one per line.
- **Shear** is positive where the left-hand part is pushed up.
- **Moment** is drawn on the tension side: positive (sagging) moment hangs
  below the axis, and hogging moment over a support rises above it. Set
  `Layout(moment_on_tension_side=False)` to draw sagging moment upward.
- **Deflection** is drawn as the beam deflects, and **rotation** is positive
  counter-clockwise.
- **Axial** force is positive in tension, drawn above the axis.
- Each diagram's title and peak values sit in a row above it, within the
  beam's length, so they don't widen the drawing. Each case's peaks are marked
  with dots and listed in its colour as `max / min`. An envelope lists its
  `max` and `min`. Both are always listed, even when one is small or zero.

(result-units)=
### Units

Results are given in the units the scheme uses: a beam loaded in kN gets
reactions in kN, moments in kN·m and deflections in mm. `units` under
`results` picks them instead:

```yaml
results:
  diagrams: [forces, deflection, reactions]
  units: {force: kN, deflection: mm, force_distance: m}
```

| Key | Sets | Takes |
|---|---|---|
| `force` | reactions, shear and axial force | `N`, `kN`, `MN`, `lb`, `lbf`, `kip` |
| `deflection` | deflection | `mm`, `cm`, `m`, `in`, `ft` |
| `force_distance` | the length in moment and pressure units | `mm`, `cm`, `m`, `in`, `ft` |

Moments are force × force_distance and soil pressures force ÷ force_distance²,
so kN and m give kN·m and kPa, kN and mm give kN·mm (and GPa), and kip and ft
give kip·ft and ksf. A pair without a usual pressure name is written as a
ratio, e.g. kN/ft². A foundation without a `width` shows its reaction per
length in force ÷ force_distance (kN/m).

Each key is optional. With `force` or `force_distance`, moments and pressures
always follow the two: a missing `force` is the one the scheme uses, and a
missing `force_distance` follows the force: ft for `lb`, `lbf` or `kip`, m for
`N`, `kN` or `MN`. Rotations stay
in radians, and the `x` positions in the {ref}`results variable
<ymprint-results>` follow the span unit. A beam in plain numbers takes no
`units`: its results are in its own units.

(python-results)=
## Results in Python

`beam.analyze()`, or `bz.analyze(...)` with anything `bz.draw` takes, analyses a
beam as its `results:` ask, just as the `_beam` block does, and returns a
{class}`~beamz9000.results.BeamResults`. It has the same paths as the block's
{ref}`results variable <ymprint-results>`, in the same units, read by
attribute or by key:

```python
import beamz9000 as bz

r = bz.analyze("analysis.yaml", "factored_floor_beam", arrays=1000)
# or: beam = bz.load_scheme("analysis.yaml")["factored_floor_beam"]; r = beam.analyze(arrays=1000)

r.units.moment                           # 'kN·m'
r.moment.ULS2.max                        # the largest ULS2 moment, kN·m
r.reactions.max[1].Fy                    # the second support's largest Fy, kN
r["reactions"]["by_node"][0]["D"]["Fy"]  # the same paths by key

x = r.arrays.x                           # numpy arrays
m = r.arrays.moment.envelope.max
x[m.argmax()]                            # where the factored moment is largest, m
```

A path in a document reads the same in Python:

| In a document | In Python |
|---|---|
| `{{ fb.moment.ULS2.max }}` | `r.moment.ULS2.max` |
| `{{ fb.reactions.max[1].Fy }}` | `r.reactions.max[1].Fy` |
| `$fb.arrays.moment.ULS1` (a list) | `r.arrays.moment.ULS1` (a numpy array) |
| `fb.arrays.deflection.envelope.min` | `r.arrays.deflection.envelope.min` |

Each keyword sets the `results:` key of the same name for this analysis, over
the scheme's own: `arrays`, `diagrams`, `units`, `combos`, `engine` and
`reactions`, e.g. `beam.analyze(arrays=True, units={"force": "kip"})`. A beam
without `results` is analysed for its reactions. A name that isn't a Python
identifier, such as a combination `1.4D`, is read by key:
`r.moment["1.4D"].max`.

`r.to_dict()` is exactly the block's variable (plain lists for the arrays, for
exporting); `r.raw` is the {class}`~beamz9000.analysis.AnalysisResult` it was
made from, in SI units, and `r.model` the analysed engine model.

## Using the analysis directly

{func}`beamz9000.analysis.analyze` is the lower-level analysis: it takes the
quantities and engine as arguments, ignoring `results:`, and returns the
reactions and the curves as plain floats in SI base units:

```python
import beamz9000 as bz
from beamz9000 import analysis

beam = bz.load_scheme("analysis.yaml")["floor_beam"]
result = analysis.analyze(beam, ["moment", "deflection"])

result.reaction(1, "L")                  # Reaction(node=1, case='L', fy=47033.6, ...)
max(result.curve("moment", "D").y)       # sagging moment, N·m

factored = analysis.analyze(bz.load_scheme("analysis.yaml")["factored_floor_beam"], ["moment"])
factored.envelope("moment")              # Envelope(quantity='moment', x=..., max=..., min=...)
factored.reaction_envelopes()[0].fy      # (max, min) at node 0, N
```

The model is built through the tools packages' shared interface:
{func}`~beamz9000.analysis.model_dict` writes it in the engine's JSON schema
(save it with `json.dump` and open it in pycba-tools or pynite-tools), and
{func}`~beamz9000.analysis.build_model` loads it with the package's
`load_dict` and analyses it, returning a model with each load case as a load
combination of the same name, beside the scheme's own combinations.

## Examples

```{literalinclude} ../examples/analysis.yaml
:language: yaml
:start-at: "cantilever:"
:end-before: "on_springs:"
```

```{beam-figure} analysis.yaml cantilever
```

```{literalinclude} ../examples/analysis.yaml
:language: yaml
:start-at: "on_springs:"
:end-before: "factored_floor_beam:"
```

```{beam-figure} analysis.yaml on_springs
```
