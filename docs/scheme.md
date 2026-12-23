# Scheme format

A scheme file maps beam ids to beams. Write plain numbers in any consistent
unit system, or write quantities, read in a [forallpeople](https://github.com/connorferster/forallpeople)
environment: "structural" unless `_environment` names another:

```yaml
_environment: structural   # optional; the default for "4500 mm", "2.5 kN/m", ...

B1:
  spans: [4500 mm, 2500 mm]
  cantilever: right          # left | right | both
  e: 200 GPa                 # optional; or `ei:`
  i: 300e6 mm**4
  g: 80 GPa                  # optional; with `a`, or `ga:`: shear deformation (pycba)
  a: 2500 mm**2
  depth: 450 mm              # optional; drawn as a rectangle to scale
  node_labels: auto          # optional; A, B, C ... or a list like [A, B, null]
  supports: [pin, roller, free]   # optional override (see below)
  loads:
    - point:    {p: 15 kN, span_loc: [1, 1250 mm], case: L}
    - point:    {mag: 10 kN, loc: -500 mm}             # no case: already factored
    - dist:     {mag: 2.5 kN/m, case: D}               # no locations: whole beam
    - dist:     {mag1: 1 kN/m, mag2: 4 kN/m, x1: 1000 mm, span_loc2: [0, S], case: L}
    - pressure: {mag: residential, trib_width1: 3 m, trib_width2: 1.5 m, span_loc1: [1, 0 mm], loc2: L}
    - moment:   {mag: 5 kN*m, loc: 0 mm}
  occupancies:
    - residential: {D: 1.5 kPa, L: 1.9 kPa}
  load_combos:
    - ULS1: {name: D, factor: 1.4}
    - ULS2: {D: 1.25, L: 1.5}
  envelopes:                 # optional; each drawn and reported on its own
    Factored: [ULS1, ULS2]
  results:
    diagrams: [moment, shear, deflection, reactions]
    units: {force: kN, force_distance: m}   # optional; see Analysis > Units
  display:
    legend: top              # optional; auto | right | top | none
```

## Locations

| Written | Means |
|---|---|
| `loc: 2000` (alias `x`) | 2000 from the left end |
| `loc: -500` | 500 back from the right end (L − 500) |
| `loc: L` | the right end |
| `span_loc: [1, 1250]` | 1250 into span 1 (spans count from 0) |
| `span_loc: [1, -250]` | 250 back from the end of span 1 |
| `span_loc: [0, S]` | the end of span 0 |
| `span_loc: 0` | the end of span 0 (a bare index) |

A `dist` or `pressure` load, and a [section](#sections), takes
`loc1`/`x1`/`span_loc1` and `loc2`/`x2`/`span_loc2`. Leaving out the start
means the left end, and leaving out the end means the right end.

## Loads

| Type | Magnitude | Notes |
|---|---|---|
| `point` | `mag` (aliases `magnitude`, `p`) | Positive acts downward. `angle` (alias `alpha`), in degrees from vertical between −90 and 90, tilts the arrow: positive turns its tail counter-clockwise about its tip. Its horizontal component is carried by the first pin, fixed support or rotational spring; list `axial` under `results` for the axial force. |
| `moment` | `mag` (aliases `magnitude`, `m`) | Positive is counter-clockwise. |
| `dist` | `mag` (aliases `magnitude`, `w`) for a UDL, or `mag1` → `mag2` | Linear between the two. |
| `pressure` | `mag` (aliases `magnitude`, `q`, `occupancy`) × `trib_width1` → `trib_width2` | `trib_width`/`trib` gives a uniform width. `mag` may name an occupancy: the load then stands for one pressure per case in it, or only `case` if given. Drawn labelled with its trib width(s); the pressures are listed in the legend. |

Every load takes an optional `case` (with no case, the load is already factored)
and an optional `label` that replaces the drawn magnitude. Loads may also be
written flat, as `{type: point, p: 15, loc: 2000}`.

(sections)=
## Sections

A beam's `i` (or `ei`) is its stiffness everywhere. `sections` changes it over
regions, each written like a distributed load: where it goes, then its stiffness,
constant or varying linearly from its start to its end.

| Stiffness | Constant | Varying | Notes |
|---|---|---|---|
| Second moment of area | `i` | `i1` → `i2` | Uses the beam's `e`. |
| Flexural stiffness | `ei` | `ei1` → `ei2` | For a beam given by `ei`. |
| Rectangular depth | `depth` | `depth1` → `depth2` | With `width`: I = width · depth³ / 12, so a straight taper in depth gives an EI that varies as the cube. Uses the beam's `e`. |

```yaml
B1:
  spans: [2.5 m, 8 m]
  cantilever: left
  e: 33 GPa
  i: 2.25e-3 m**4                                              # everywhere else
  sections:
    - {loc1: 0 m, loc2: 2.5 m, i1: 1.3e-3 m**4, i2: 7.6e-3 m**4}   # tapered cantilever
    - {loc1: 2.5 m, loc2: 4 m, i1: 7.6e-3 m**4, i2: 2.25e-3 m**4}  # haunch
    - {loc1: 7 m, loc2: 9 m, i: 1.04e-2 m**4}                      # a step
    # or by depth: {span_loc1: [1, 0 m], span_loc2: [1, 2 m], depth1: 450 mm, depth2: 250 mm, width: 1 m}
```

A section may cross a support. Sections can't overlap: a point of the beam has
one stiffness. A stiffness that changes suddenly is two sections side by side.
Spans, loads and the drawing don't change.

Sections are analysed by the pycba engine only: `engine: auto` picks it, and
`engine: pynite` is an error, as Pynite takes one I per member. They can't be
used with a `foundation` yet.

## Supports

Without `supports`, the first supported node is pinned and the rest are
rollers, with cantilevered ends left free. A single span with one cantilevered
end is fixed at the other end. `supports` overrides this, either with one
support per node or as `{node index: support}` for just the nodes that differ.
If `cantilever` is also given, `supports` must leave that end free.

| Type | Aliases | Drawn as |
|---|---|---|
| `pin` | `pinned`, `hinge` | A triangle on the ground |
| `roller` | | A circle on the ground |
| `fixed` | `fix` | A block. At a beam end it becomes a wall covering the beam's depth. |
| `spring` | `v_spring`, `vertical_spring` | A zigzag spring to the ground |
| `rotational_spring` | `m_spring`, `rot_spring` | A pin with a spiral |
| `free` | `none` | Nothing |

A spring can take a stiffness, which is drawn beside it. Write it as
`{spring: 12 kN/mm}` or `{type: spring, k: 12 kN/mm}`. A `spring` takes a force
per length, and a `rotational_spring` a moment per radian (written as a moment,
e.g. `8000 kN*m`).

```yaml
supports:
  - rotational_spring: 8000 kN*m
  - roller
  - spring: 12 kN/mm
  - free
```

## Foundation

`foundation` puts the whole beam on an elastic (Winkler) foundation, such as
the soil under a strip footing. Its nodes are then free unless `supports` says
otherwise: the foundation carries the beam. A `{node index: support}` mapping
adds supports on top of it.

```yaml
foundation:
  ks: [null, 5 MPa/m]     # [tension, compression]
  width: 500 mm
```

| Key | Means |
|---|---|
| `ks` | A subgrade modulus (pressure per length, e.g. `5 MPa/m` or `36 pci`). Needs `width`: the beam sees ks × width. |
| `kf` | The modulus per length of beam (force per length per length, e.g. `2.5 MN/m**2`). |
| `width` | The beam's width on the foundation. With `kf` it is optional, and makes the `pressure` diagram a pressure rather than a reaction per length. |

The modulus is a pair, `[tension, compression]`:

| Written | Foundation |
|---|---|
| `[null, 5 MPa/m]` | Compression only: the beam lifts off where it would pull the soil up |
| `[-5 MPa/m, 5 MPa/m]`, or just `5 MPa/m` | Linear: the same both ways |
| `[-2 MPa/m, 5 MPa/m]` | Stiffer in compression than in tension (pycba engine only) |

The foundation is drawn as a row of springs on one ground line under the
beam, with its modulus written below it. A support at a node takes the place
of the springs around it. Analysing a beam on a foundation needs its
stiffness (`e` and `i`, or `ei`); see {doc}`analysis`.

## Drawing

- Labels show quantities as they were written: `12 kN/mm` stays "12 kN/mm"
  rather than forallpeople's "12 MN/m". `*` is drawn as a middle dot and `**n`
  as a superscript (`5 kN*m` → "5 kN·m"). Computed values, such as the overall
  length, use forallpeople's units.
- Load labels show the magnitude without a sign, because the arrow shows the
  direction. The zero end of a triangular load has no label.
- Line loads of the same case that follow on end to end, meeting at the same
  magnitude, are drawn as one load: a polyline (e.g. a run of trapezoids from a
  load tracer) is one band, labelled at its ends, peaks and bends where the
  labels fit. Loads with their own `label` are always drawn on their own.
- `node_labels` are drawn in bold on one line under the lowest support.
- See {doc}`gallery` for depth, springs, angled loads and node labels together.

## Occupancies, combinations, results

- `occupancies` and `load_combos` accept a list of `- name: {...}` items or a
  plain mapping.
- A combination is `{name: D, factor: 1.4}`, a list of those, or
  `{D: 1.25, L: 1.5}`. A plain list of combinations applies to every result;
  `forces:` and `deflections:` subkeys give each group its own (see
  {ref}`load-combinations`).
- A load without a `case` is already factored: it has no legend entry, and
  it is left out of load combinations.
- `results` analyses the beam: list any of `reactions`, `forces`, `shear`,
  `moment`, `deflection(s)`, `rotation(s)`, `pressure` (on a foundation), `axial`,
  `arrays` (the values along the beam, for reports; `{arrays: 1000}` for 1000 points), or write
  `{diagrams: [...], engine: pynite}`. See {doc}`analysis`.

(display)=
## Display

`display` holds options for how the beam is drawn:

| Key | Values | Means |
|---|---|---|
| `legend` | `auto` (default), `right`, `top`, `none` (or `false`) | Where the legend goes. `auto` puts it on the right unless the drawing is fitted to a size where it fits better on top. |

A {class}`~beamz9000.diagram.layout.Layout` passed to `draw` or `beam_diagram`
that sets the same thing (`legend_position`, `legend`) wins over the scheme, as
does a ymprint block's `legend`.

## Validation

Errors name the load and the problem, for example `load 3 (dist): it must end
after it starts`. Other checks:

- every load lands on the beam
- span offsets stay inside their span
- quantities have the right dimensions
- a beam doesn't mix quantities with bare numbers
- named occupancies exist
- supports agree with `cantilever`

