"""
A `_beam` block for ymprint documents (https://ymprint.structuralpython.com).

The block draws a beam's free-body diagram as vector graphics with real,
searchable text, sized to the space the document gives it::

    Beam B1:
      - _beam_b1:
          scheme: beams.yaml     # a beamz9000 scheme file, relative to the document
          beam: B1               # which beam, if the file has several
          height: 60 mm          # optional; the diagram fills width x height
          caption: Beam B1 loading
          theme: dark            # optional; light lines and text on a dark background

or with the beam written inline (quantities need no `_environment`; the
"structural" environment is used)::

      - _beam:
          beam:
            spans: [4.5 m, 2.5 m]
            cantilever: right
            loads:
              - dist: {w: 2.5 kN/m, case: D}

beamz9000 provides the block through the `ymprint.blocks` entry point, so
`ym convert report.yml` renders it (ymprint 0.12 and later). `register(app)`
adds it to an application explicitly, for one built with `plugin_blocks=False`
or under another code.

Requires the `ymprint` extra: `uv add "beamz9000[ymprint]"`.
"""

from __future__ import annotations

import pathlib
import re
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, WithJsonSchema, field_validator
from reportlab.platypus import Paragraph, Table, TableStyle
from ymprint import Ymprint
from ymprint.blocks import blockstyles, content_box
from ymprint.errors import BlockError

from beamz9000.diagram import Layout, beam_diagram
from beamz9000.diagram.layout import DARK_BACKGROUND, DARK_THEME
from beamz9000.json_schema import beam_schema
from beamz9000.render.reportlab import ReportLabRenderer
from beamz9000.results import results_dict
from beamz9000.scheme import Beam, Scheme, load_scheme, parse_scheme
from beamz9000.spec import BeamSpec, analyze_beam, from_scheme

BLOCK_CODE = "_beam"

# Points per unit, for lengths written with units in a block.
_POINTS = {"pt": 1.0, "in": 72.0, "mm": 72 / 25.4, "cm": 72 / 2.54}
_LENGTH = re.compile(r"^\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*(pt|in|mm|cm)?\s*$")


def to_points(value: Union[int, float, str]) -> float:
    """Returns a length in points: a plain number is points, or "60 mm", "2.5 in", "180 pt"."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    match = _LENGTH.match(str(value))
    if not match:
        raise ValueError(f"{value!r} is not a length; write e.g. 60 mm, 2.5 in, 180 pt, or a number of points")
    return float(match.group(1)) * _POINTS[match.group(2) or "pt"]


class BeamBlock(BaseModel):
    """The data under a `_beam` key."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    scheme: Optional[str] = Field(
        None, description="A scheme file, relative to the document. Live mode re-renders when it changes.",
    )
    # For editors: the id of a beam in `scheme`, or the beam itself as written.
    beam: Annotated[Any, WithJsonSchema({
        "if": {"type": "object"}, "then": beam_schema(inline=True), "else": {"type": "string"},
    })] = Field(
        None,
        description="With `scheme`: the id of the beam to draw (needed when the file has several). "
        "Without it: the beam itself, as a mapping of BEAM KEYS, or a Beam, BeamSpec or one-beam "
        "Scheme passed as a $var.",
    )
    environment: str = Field("structural", description="The forallpeople environment for an inline beam.")
    width_ratio: float = Field(1.0, gt=0, le=1, description="Width, as a fraction of the content width (0 to 1).")
    height: Annotated[Optional[float], WithJsonSchema({
        "type": ["number", "string", "null"],
        "pattern": _LENGTH.pattern,
        "patternErrorMessage": "A length: e.g. 60 mm, 2.5 in, 180 pt, or a number of points.",
        "description": "e.g. 60 mm, 2.5 in, 180 pt; a plain number is points.",
    })] = Field(
        None, description="e.g. 60 mm, 2.5 in, 180 pt (a plain number is points). The diagram is "
        "fitted to width x height. Without it, the height follows the diagram's shape.",
    )
    max_height_ratio: float = Field(
        0.6, gt=0, le=1,
        description="Without `height`: the most of the content height (0 to 1) the diagram may "
        "take before it is fitted to it.",
    )
    font_size: float = Field(9.0, gt=0, description="Text size, in points.")
    legend: Optional[Literal["auto", "right", "top", "none"]] = Field(
        None, description="auto, right, top or none. Default: the beam's `display: legend`, else auto.",
    )
    caption: Optional[str] = Field(None, description="Text under the diagram.")
    theme: Literal["light", "dark"] = Field(
        "light", description="light or dark: dark draws light lines and text on a dark grey panel.",
    )
    background: Optional[str] = Field(
        None,
        description="The colour behind the diagram, e.g. \"#1e1e1e\", or none. Default: none for "
        "light, dark grey for dark.",
    )
    namespace: Optional[str] = Field(
        None,
        description="The variable the analysis results go in. Default: the id of the beam (inline: "
        "its `id`, else the id in the block key, e.g. b1 for _beam_b1).",
    )
    layout: dict = Field(
        default_factory=dict,
        description='Any other diagram Layout setting, e.g. {palette: ["#000", "#c00"], reactions: false}.',
    )

    @field_validator("height", mode="before")
    @classmethod
    def _height(cls, value):
        return None if value is None else to_points(value)

    @field_validator("background")
    @classmethod
    def _background(cls, value):
        from matplotlib.colors import is_color_like

        if value is not None and value.strip().lower() != "none" and not is_color_like(value):
            raise ValueError(f"{value!r} is not a colour; write e.g. '#1e1e1e', black, or none")
        return value

    def background_color(self) -> Optional[str]:
        """The renderer's background: the one given, else the theme's (None for none)."""
        if self.background is None:
            return DARK_BACKGROUND if self.theme == "dark" else None
        return None if self.background.strip().lower() == "none" else self.background


def beam_block(block_key: str, block_value: Any, context: dict) -> list:
    """
    A beam's free-body diagram, drawn from a beamz9000 scheme.

    The block's own keys (scheme, beam, height, caption, ...)
    are listed after this text by `_help: _beam`. Here: the
    keys of a beam, its loads, its results, and an example::

        BEAM KEYS   Under `beam:`, or one beam in a scheme file.

          Values are plain numbers in one consistent unit system,
          or quantities with units ("4.5 m", "2.5 kN/m"): one or
          the other throughout a beam, not a mix.

          id: str
              Inline only: the beam's id (names its results).
          spans: [length, ...]                         required
              Span lengths, left to right. The nodes are the span
              ends, numbered from 0 at the left.
          cantilever: left | right | both
              Leaves that end free. `both` needs 3 or more spans.
          e: modulus  and  i: inertia,  or  ei: stiffness
              Needed for deflection and rotation, e.g.
              e: 200 GPa, i: 300e6 mm**4, or ei: 60000 kN*m**2.
          g: modulus  and  a: area,  or  ga: force
              Shear deformation: pycba uses Timoshenko elements,
              e.g. g: 80 GPa, a: 2500 mm**2. Not with a
              foundation; the pynite engine ignores them.
          sections: [section, ...]
              Regions with their own stiffness, in place of i (or
              ei), placed like a dist load (loc1/x1/span_loc1 to
              loc2/x2/span_loc2; whole beam if left out) with one of
              i, or i1 and i2 (with the beam's e); ei, or ei1 and
              ei2; depth, or depth1 and depth2, with width (I =
              width·depth³/12). Linear from end 1 to end 2. pycba
              engine only; not with a foundation. E.g.
              {loc1: 0 m, loc2: 2.5 m, i1: 1.3e-3 m**4,
               i2: 7.6e-3 m**4}
          depth: length
              Draws the beam as a rectangle to scale.
          node_labels: auto | [str or null, ...]   (alias labels)
              auto gives A, B, C, ...; a list gives one per node.
          supports: [support, ...] | {node index: support}
              Default: a pin at the first supported node, rollers
              at the rest, cantilevered ends free. A list gives
              one per node; a mapping overrides only those nodes.
              A support is pin, roller, fixed, free, spring or
              rotational_spring; a spring may take a stiffness:
              {spring: 12 kN/mm}, {rotational_spring: 8000 kN*m}.
          loads: [load, ...]
              See LOADS.
          occupancies: {name: {case: pressure}}
              e.g. residential: {D: 1.5 kPa, L: 1.9 kPa}. A
              pressure load may name one as its magnitude.
          load_combos: {name: {case: factor}}
              e.g. ULS2: {D: 1.25, L: 1.5}. A combination also
              takes {name: D, factor: 1.4}. These apply to forces
              and deflections; to split them, give
              forces: {...} and deflections: {...}.
          envelopes: {name: [combination name, ...]}
              e.g. Total: [SLS1, SLS2], Live: [LL]. Each is drawn
              (with a legend key) and reported on its own, for
              the results of its combinations' group.
          foundation: {ks: [tension, compression], width: length}
                   or {kf: [tension, compression]}
              An elastic (Winkler) foundation under the whole
              beam; every node is then free unless `supports`
              says otherwise. [null, 5 MPa/m] is compression
              only; a single value is the same both ways.
          results: [name, ...] | mapping
              Listing anything analyses the beam (with
              pycba-tools or pynite-tools installed). Names:
              forces (shear and moment), shear, moment,
              deflection, rotation, pressure (needs a
              foundation), axial (tension positive, from
              angled point loads), reactions. deflection and
              rotation need e and i (or ei). As a mapping,
              which takes only these keys:
                diagrams: [name, ...]
                reactions: bool = false
                engine: pycba | pynite | auto = pycba
                combos: [combination name, ...]   (default all)
                units: {force: kN, deflection: mm,
                        force_distance: m}
              `combos` names some of the load_combos: only
              those are shown. A group (forces, deflections)
              with none named keeps all of its own.
              `units` sets the display units; each key is
              optional. Moments are force x force_distance
              (kN·m) and pressures force / force_distance²
              (kPa). Without it, the beam's own units are used.
          display: {legend: auto | right | top | none}

        LOADS   Each is {type: {...}}, measured from the left end.

          point:    {p: force, loc: location, angle: degrees}
          moment:   {m: moment, loc: location}
          dist:     {w: line load}                     uniform
                    {mag1: line load, mag2: line load}  linear
          pressure: {q: pressure or occupancy name,
                     trib_width: length}
                    (or trib_width1 and trib_width2: linear)

          Every load also takes case: str (none means already
          factored) and label: str (replaces the drawn value).
          `mag` and `magnitude` work for any magnitude. Positive
          forces act down; positive moments are counter-
          clockwise; angle is from vertical, -90 to 90.

          point and moment: loc (alias x) or span_loc.
          dist and pressure: loc1, x1 or span_loc1 to loc2, x2
          or span_loc2; a missing end is that end of the beam.

          loc: 2000             2000 from the left end
          loc: -500             500 back from the right end
          loc: L                the right end
          span_loc: [1, 1250]   1250 into span 1 (from 0)
          span_loc: [1, -250]   250 back from the end of span 1
          span_loc: [0, S]      the end of span 0 (or just 0)

        RESULTS IN THE DOCUMENT

          With `results`, the analysis goes in the variable named
          by `namespace` (else the beam's id): engine, units,
          cases, combos, reactions, shear, moment, deflection,
          rotation, pressure, axial and model. Reactions are
          lists, one per support from the left: max, min and
          by_node (each case and combination). e.g.
          {{ b1.reactions.max[0].Fy }},
          {{ b1.reactions.by_node[1].D.Fy }},
          {{ b1.deflection.envelopes.Total.min }} or
          {{ b1.units.force }}.

        EXAMPLE   Every key. Most beams need only a few.

          _beam_b1:
            beam:
              id: b1
              spans: [4.5 m, 2.5 m]
              cantilever: right
              e: 200 GPa
              i: 300e6 mm**4
              depth: 450 mm
              node_labels: [A, B, C]
              supports: {0: fixed}
              # foundation: {ks: [null, 5 MPa/m], width: 600 mm}
              loads:
                - dist: {w: 2.5 kN/m, case: D}
                - dist:
                    mag1: 1 kN/m
                    mag2: 4 kN/m
                    x1: 1 m
                    span_loc2: [0, S]
                    case: L
                - pressure:
                    q: residential
                    trib_width1: 3 m
                    trib_width2: 1.5 m
                    span_loc1: [1, 0 m]
                    loc2: L
                - point: {p: 15 kN, span_loc: [1, 1250 mm], case: L}
                - point: {p: 10 kN, loc: L, angle: 30, label: P}
                - moment: {m: 5 kN*m, loc: 0 m, case: D}
              occupancies:
                residential: {D: 1.5 kPa, L: 1.9 kPa}
              load_combos:
                forces:
                  ULS1: {name: D, factor: 1.4}
                  ULS2: {D: 1.25, L: 1.5}
                deflections:
                  SLS: {D: 1.0, L: 1.0}
              results:
                diagrams: [forces, deflection]
                reactions: true
                engine: auto
                combos: [ULS2, SLS]
                units:
                  force: kN
                  deflection: mm
                  force_distance: m
              display: {legend: top}
            environment: structural
            width_ratio: 0.9
            height: 120 mm
            max_height_ratio: 0.6    # only used without height
            font_size: 8
            legend: right            # wins over display: legend
            caption: Beam B1, factored loads
            theme: dark
            background: "#1e1e1e"    # the dark theme's default
            namespace: b1
            layout: {palette: ["#ffffff", "#ee7733", "#33bbee"]}

          Or from a file:  _beam: {scheme: beams.yaml, beam: B1}

    As a converter, it returns the diagram as a ReportLab flowable
    (with its caption, if any), sized to the document's content box.
    """
    try:
        block = BeamBlock.model_validate(block_value or {})
        beam, name, result, notice = _beam(block, block_key, context)
        # Analysed at most once: the drawing reuses the result (or the notice
        # that no engine is installed).
        spec = beam if isinstance(beam, BeamSpec) else from_scheme(
            beam, name=name, analyze=result is not None or bool(notice), result=result,
            notice=notice)
        if result is not None and "vars" in context:
            context["vars"][block.namespace or name] = results_dict(beam, result)
        legend = {}
        if block.legend == "none":
            legend = {"legend": False}
        elif block.legend is not None:
            legend = {"legend_position": block.legend}
        # The theme's colours, under any the block's `layout` sets.
        theme = DARK_THEME if block.theme == "dark" else {}
        layout = Layout(**{**theme, **block.layout, "font_size_pt": block.font_size, **legend})
    except (ValidationError, ValueError, TypeError) as err:
        raise BlockError(block_key, f"Block {block_key!r}: {_message(err)}") from err

    box = content_box(context)
    width = box["width"] * block.width_ratio
    height = block.height
    if height is not None:
        height = min(height, box["height"])
    background = block.background_color()
    renderer = ReportLabRenderer(width=width, height=height, background=background)
    diagram = _diagram(spec, layout, renderer)
    if height is None:
        # Natural height, unless that takes too much of the page.
        limit = box["height"] * block.max_height_ratio
        if renderer.size(diagram)[1] > limit:
            renderer = ReportLabRenderer(width=width, height=limit, background=background)
            diagram = _diagram(spec, layout, renderer)

    rows = [[renderer.flowable(diagram)]]
    if block.caption:
        style = blockstyles.get_text_styles(blockstyles.block_scale(context)).get("image_caption")
        rows.append([Paragraph(block.caption, style=style)])
    table = Table(rows, colWidths=[width])
    table.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return [table]


# ymprint (0.18 and later) checks a `_beam` value against BeamBlock before the block
# runs, and describes it in its editor schema and in `_help: _beam`.
beam_block.ym_schema = BeamBlock


def register(app: Ymprint, code: str = BLOCK_CODE, *, override: bool = False) -> None:
    """Adds the `_beam` block (or 'code') to a ymprint application."""
    app.register_block(code, beam_block, override=override)


def _diagram(spec: BeamSpec, layout: Layout, renderer: ReportLabRenderer):
    return beam_diagram(spec, layout, aspect=renderer.aspect, margin=renderer.margin, width=renderer.width_pt)


def _beam(block: BeamBlock, block_key: str, context: dict):
    """
    Returns (beam, name, analysis result, notice): a scheme Beam (or a
    BeamSpec passed in), its id, and its analysis when the scheme asks for
    results. Without an engine installed the result is None and the notice
    says so, to be drawn in place of the results.
    """
    beam, name = _find_beam(block, block_key, context)
    if not isinstance(beam, Beam) or not beam.results.requested:
        return beam, name, None, []
    result, notice = analyze_beam(beam, stacklevel=2)
    return beam, name, result, notice


def _find_beam(block: BeamBlock, block_key: str, context: dict):
    beam = block.beam
    if block.scheme is not None:
        path = pathlib.Path(context.get("base_dir", ".")) / block.scheme
        if "data" in context:
            # Recorded even when missing, so live mode re-renders once it exists.
            context["data"].record_file(path)
        if not path.exists():
            raise ValueError(f"the scheme file was not found: {path}")
        if beam is not None and not isinstance(beam, str):
            raise ValueError("with `scheme`, `beam` is the id of a beam in it")
        return _from_scheme(load_scheme(path), beam)
    if isinstance(beam, Scheme):
        return _from_scheme(beam, None)
    if isinstance(beam, Beam):
        return beam, _block_id(block_key) or "beam"
    if isinstance(beam, BeamSpec):
        return beam, beam.name or _block_id(block_key) or "beam"
    if isinstance(beam, dict):
        data = dict(beam)
        name = data.pop("id", None) or _block_id(block_key) or "beam"
        return parse_scheme({"_environment": block.environment, name: data})[name], name
    raise ValueError("give a `scheme` file, or the `beam` itself")


def _from_scheme(scheme: Scheme, beam_id: Optional[str]):
    if beam_id is None:
        if len(scheme.beams) != 1:
            raise ValueError(f"the scheme has {len(scheme.beams)} beams; name one with `beam`")
        beam_id = next(iter(scheme.beams))
    return scheme[beam_id], beam_id


def _block_id(block_key: str) -> Optional[str]:
    from ymprint import parse_block_key

    parsed = parse_block_key(block_key)
    return parsed[1] if parsed else None


def _msg(error: dict) -> str:
    """A pydantic error's message without its "Value error, " prefix."""
    return error["msg"].removeprefix("Value error, ")


def _message(err: Exception) -> str:
    if isinstance(err, ValidationError):
        return "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {_msg(e)}" if e["loc"] else _msg(e)
            for e in err.errors()
        )
    return str(err)


# --- Exporting analysis models ------------------------------------------------------

# Tag (and tools package) per analysis model class, by "module.ClassName".
_MODELS = {
    "pycba_tools.model.CBAModel": ("pycba_tools.CBAModel", "pycba_tools"),
    "Pynite.FEModel3D.FEModel3D": ("Pynite.FEModel3D", "pynite_tools"),
}


def _class_path(obj) -> str:
    cls = type(obj)
    return f"{cls.__module__}.{cls.__qualname__}"


class _AnalysisModelMeta(type):
    def __instancecheck__(cls, obj) -> bool:
        return _class_path(obj) in _MODELS


class AnalysisModel(metaclass=_AnalysisModelMeta):
    """
    Matches a pycba-tools CBAModel or a Pynite FEModel3D in isinstance checks
    without importing either package, so registering the export serializer
    costs nothing for documents without one.
    """


def serialize_model(model) -> dict:
    """
    An analysis model as JSON data: its tools package's `dump_dict` (with the
    `metadata` block naming the library and versions), tagged for ymprint so
    that it reads back as a model.
    """
    import importlib

    from ymprint.exports import TYPE_KEY

    tag, package = _MODELS[_class_path(model)]
    return {TYPE_KEY: tag, **importlib.import_module(package).dump_dict(model)}


def deserialize_model(data: dict):
    """Rebuilds an exported analysis model with its tools package's `load_dict` (not yet analysed)."""
    import importlib

    from ymprint.exports import TYPE_KEY

    data = dict(data)
    tag = data.pop(TYPE_KEY)
    package = next(p for t, p in _MODELS.values() if t == tag)
    return importlib.import_module(package).load_dict(data)


def setup() -> None:
    """
    The `ymprint.plugins` setup: lets documents `_export` the analysis models
    the `_beam` block puts in their variables, and read them back.
    """
    from ymprint.exports import register_decoder, register_serializer

    register_serializer(AnalysisModel, serialize_model)
    for tag, _ in _MODELS.values():
        register_decoder(tag, deserialize_model)


app = Ymprint(name="beamz")
register(app)

if __name__ == "__main__":
    app.cli()()
