"""Interactive 3D view of a loading plan (Plotly).

Plotly is an *optional* dependency (``pip install -e ".[viz]"``): it is imported lazily
inside the functions, and this module is deliberately not re-exported from
``cargo_loading/__init__.py``, so the core package keeps working without it.

Visual encoding (coordinates as in docs/PROBLEM_DEFINITION.md: x = length, 0 = cab wall,
x = L rear door; y = width; z = height; cm):

* colour      -> delivery stop (one legend entry per stop; clicking it toggles that stop)
* fragile     -> thick dark outline + an "F" label on the top face (not colour alone)
* soft        -> translucent fill + dashed outline
* vehicle     -> grey wireframe; the rear door face is shaded and labelled "door"
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .kpi import compute_kpis
from .models import Cargo, CargoKind, Instance, Vehicle
from .solution import LoadedVehicle, Placement, Solution

if TYPE_CHECKING:  # only for type checkers; the runtime import is lazy
    import plotly.graph_objects as go

# Categorical palette in a fixed, CVD-validated order (the dataviz reference palette).
# Order matters: adjacent slots are the ones checked for colour-blind separation.
STOP_COLORS: tuple[str, ...] = (
    "#2a78d6",  # blue
    "#eb6834",  # orange
    "#1baf7a",  # aqua
    "#eda100",  # yellow
    "#e87ba4",  # magenta
    "#008300",  # green
    "#6250d6",  # violet
    "#e34948",  # red
)
# With more stops than hues we switch to a one-hue ordinal ramp instead of cycling
# colours: stops are ordered, so "lighter = later stop" is still meaningful.
_ORDINAL_RAMP: tuple[str, ...] = ("#9ec5f4", "#5598e7", "#256abf", "#104281", "#0d366b")

_EDGE_COLOR = "#2b2b2b"
_FRAGILE_EDGE_COLOR = "#000000"
_VEHICLE_COLOR = "#8a8986"
_DOOR_COLOR = "#52514e"
_BOX_OPACITY = 0.9
_SOFT_OPACITY = 0.4

# The 12 triangles of a box whose 8 corners are ordered as in `_corners`.
_TRI_I = (7, 0, 0, 0, 4, 4, 6, 6, 4, 0, 3, 2)
_TRI_J = (3, 4, 1, 2, 5, 6, 5, 2, 0, 1, 6, 3)
_TRI_K = (0, 7, 2, 3, 6, 7, 1, 1, 5, 5, 7, 6)


def _require_plotly() -> Any:
    """Import plotly.graph_objects or explain how to install the optional extra."""
    try:
        import plotly.graph_objects as go_mod
    except ImportError as exc:  # pragma: no cover - exercised only without plotly
        raise ImportError(
            'cargo_loading.viz needs plotly. Install the optional extra: pip install -e ".[viz]"'
        ) from exc
    return go_mod


def stop_color(stop: int, num_stops: int) -> str:
    """Colour of a delivery stop (1-based); stable for a given number of stops."""
    if num_stops <= len(STOP_COLORS):
        return STOP_COLORS[(stop - 1) % len(STOP_COLORS)]
    from plotly.colors import sample_colorscale

    # Later stops are loaded deeper (towards the cab) -> darker.
    t = (stop - 1) / max(num_stops - 1, 1)
    scale = [[i / (len(_ORDINAL_RAMP) - 1), c] for i, c in enumerate(_ORDINAL_RAMP)]
    return sample_colorscale(scale, [t], colortype="rgb")[0]


# ------------------------------------------------------------------------- geometry


def _corners(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> list[tuple]:
    return [
        (x0, y0, z0),
        (x1, y0, z0),
        (x1, y1, z0),
        (x0, y1, z0),
        (x0, y0, z1),
        (x1, y0, z1),
        (x1, y1, z1),
        (x0, y1, z1),
    ]


_EDGES = (
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 0),
    (4, 5),
    (5, 6),
    (6, 7),
    (7, 4),
    (0, 4),
    (1, 5),
    (2, 6),
    (3, 7),
)


def _edge_coords(boxes: Iterable[tuple[float, ...]]) -> tuple[list, list, list]:
    """Line coordinates of the 12 edges of each box, segments separated by None.

    Many boxes go into a single Scatter3d trace: one trace with gaps renders far faster
    than one trace per edge or per box.
    """
    xs: list[float | None] = []
    ys: list[float | None] = []
    zs: list[float | None] = []
    for box in boxes:
        pts = _corners(*box)
        for a, b in _EDGES:
            xs += [pts[a][0], pts[b][0], None]
            ys += [pts[a][1], pts[b][1], None]
            zs += [pts[a][2], pts[b][2], None]
    return xs, ys, zs


def _hover(c: Cargo, p: Placement) -> str:
    flags = [f for f, on in (("fragile", c.fragile), ("soft", c.kind is CargoKind.SOFT)) if on]
    return (
        f"<b>{c.id}</b><br>"
        f"stop {c.stop}<br>"
        f"{p.length:g} x {p.width:g} x {p.height:g} cm (l x w x h)<br>"
        f"{c.weight:g} kg<br>"
        f"at x={p.x:g}, y={p.y:g}, z={p.z:g}<br>"
        f"{', '.join(flags) if flags else 'rigid box'}<br>"
        f"rotated: {'yes' if p.rotated else 'no'}"
    )


# ---------------------------------------------------------------------------- traces


def _vehicle_traces(go_mod: Any, vehicle: Vehicle, uid: str, y_off: float) -> list:
    """Wireframe of the cargo space, shaded door face and labels."""
    L, W, H = vehicle.length, vehicle.width, vehicle.height
    ex, ey, ez = _edge_coords([(0, y_off, 0, L, y_off + W, H)])
    traces = [
        go_mod.Scatter3d(
            x=ex,
            y=ey,
            z=ez,
            mode="lines",
            line={"color": _VEHICLE_COLOR, "width": 3},
            hoverinfo="skip",
            showlegend=False,
            name=f"{uid} outline",
            meta={"kind": "vehicle", "uid": uid},
        ),
        # Rear door face (x = L): faint fill so the open side is obvious from any angle.
        go_mod.Mesh3d(
            x=[L, L, L, L],
            y=[y_off, y_off + W, y_off + W, y_off],
            z=[0, 0, H, H],
            i=[0, 0],
            j=[1, 2],
            k=[2, 3],
            color=_DOOR_COLOR,
            opacity=0.12,
            hoverinfo="skip",
            showlegend=False,
            name=f"{uid} door",
            meta={"kind": "door", "uid": uid},
        ),
        go_mod.Scatter3d(
            x=[L, 0, L / 2],
            y=[y_off + W / 2, y_off + W / 2, y_off + W / 2],
            z=[H * 1.06, H * 1.06, H * 1.18],
            mode="text",
            text=["door", "cab", f"<b>{uid}</b> ({vehicle.name})"],
            textfont={"color": _DOOR_COLOR, "size": 13},
            hoverinfo="skip",
            showlegend=False,
            name=f"{uid} labels",
            meta={"kind": "vehicle_label", "uid": uid},
        ),
    ]
    return traces


def _parcel_traces(
    go_mod: Any,
    loads: list[tuple[LoadedVehicle, float]],
    instance: Instance,
    show_ids: bool,
) -> list:
    """One Mesh3d per parcel, plus outline / marker traces shared per stop."""
    cargos = instance.cargo_by_id()
    num_stops = max([instance.num_stops, *(c.stop for c in instance.cargos)])
    items: list[tuple[Placement, Cargo, float]] = [
        (p, cargos[p.cargo_id], y_off)
        for load, y_off in loads
        for p in load.placements
        if p.cargo_id in cargos
    ]
    # Sorting by stop keeps the legend in stop order (Plotly lists entries by trace order).
    items.sort(key=lambda t: (t[1].stop, t[1].id))

    meshes: list = []
    edges: dict[int, dict[str, list[tuple[float, ...]]]] = defaultdict(lambda: defaultdict(list))
    labels: dict[int, list[tuple[float, float, float, str]]] = defaultdict(list)
    legend_done: set[int] = set()

    for p, c, y_off in items:
        y = p.y + y_off
        box = (p.x, y, p.z, p.x2, y + p.width, p.z2)
        pts = _corners(*box)
        soft = c.kind is CargoKind.SOFT
        group = f"stop{c.stop}"
        meshes.append(
            go_mod.Mesh3d(
                x=[q[0] for q in pts],
                y=[q[1] for q in pts],
                z=[q[2] for q in pts],
                i=_TRI_I,
                j=_TRI_J,
                k=_TRI_K,
                color=stop_color(c.stop, num_stops),
                opacity=_SOFT_OPACITY if soft else _BOX_OPACITY,
                flatshading=True,
                name=f"Stop {c.stop}",
                legendgroup=group,
                showlegend=c.stop not in legend_done,
                hovertemplate=_hover(c, p) + "<extra></extra>",
                meta={"kind": "parcel", "cargo_id": c.id, "stop": c.stop},
            )
        )
        legend_done.add(c.stop)
        style = "fragile" if c.fragile else "soft" if soft else "box"
        edges[c.stop][style].append(box)
        cx, cy = (p.x + p.x2) / 2, y + p.width / 2
        if c.fragile:
            labels[c.stop].append((cx, cy, p.z2 + 2, "F" if not show_ids else f"F {c.id}"))
        elif show_ids:
            labels[c.stop].append((cx, cy, p.z2 + 2, c.id))

    # Outlines/labels are one trace per (stop, style), not per parcel: few traces keep
    # rendering fast, and sharing the stop's legendgroup lets the legend toggle them too.
    styles = {
        "box": {"color": _EDGE_COLOR, "width": 2},
        "soft": {"color": _EDGE_COLOR, "width": 2, "dash": "dash"},
        "fragile": {"color": _FRAGILE_EDGE_COLOR, "width": 7},
    }
    extras: list = []
    for stop in sorted(edges):
        for style, boxes in edges[stop].items():
            ex, ey, ez = _edge_coords(boxes)
            extras.append(
                go_mod.Scatter3d(
                    x=ex,
                    y=ey,
                    z=ez,
                    mode="lines",
                    line=styles[style],
                    hoverinfo="skip",
                    legendgroup=f"stop{stop}",
                    showlegend=False,
                    name=f"Stop {stop} {style} edges",
                    meta={"kind": "edges", "stop": stop, "style": style},
                )
            )
    for stop, pts in sorted(labels.items()):
        extras.append(
            go_mod.Scatter3d(
                x=[q[0] for q in pts],
                y=[q[1] for q in pts],
                z=[q[2] for q in pts],
                mode="text",
                text=[q[3] for q in pts],
                textfont={"color": "#0b0b0b", "size": 12},
                hoverinfo="skip",
                legendgroup=f"stop{stop}",
                showlegend=False,
                name=f"Stop {stop} labels",
                meta={"kind": "parcel_label", "stop": stop},
            )
        )
    return meshes + extras


# ------------------------------------------------------------------------------ API


def plot_load_plan(
    instance: Instance,
    solution: Solution,
    vehicle_uid: str | None = None,
    *,
    show_ids: bool = False,
) -> go.Figure:
    """Build an interactive 3D figure of a loading plan.

    `vehicle_uid` restricts the view to one loaded vehicle; with ``None`` every vehicle
    of the plan is drawn. Several vehicles share **one scene**, placed side by side along
    y with a gap, rather than one subplot/scene per vehicle: in a single scene the
    vehicles keep a common scale (a van really looks smaller than a truck), the camera
    rotates all of them together, and one legend toggles a stop across every vehicle.
    Separate scenes would each have an independent camera and auto-scaled axes, which
    makes side-by-side comparison misleading.

    `show_ids=True` writes each cargo id above its parcel (useful for small plans only).
    Raises KeyError if `vehicle_uid` is not in the solution.
    """
    go_mod = _require_plotly()
    vehicles = instance.vehicle_by_id()

    loads = [lv for lv in solution.loads if lv.vehicle_id in vehicles]
    if vehicle_uid is not None:
        loads = [lv for lv in loads if lv.uid == vehicle_uid]
        if not loads:
            raise KeyError(f"vehicle uid {vehicle_uid!r} not in solution")

    # Lay vehicles out along y; the gap scales with the widest vehicle so it stays visible.
    gap = 0.35 * max((vehicles[lv.vehicle_id].width for lv in loads), default=0)
    placed: list[tuple[LoadedVehicle, float]] = []
    y_off = 0.0
    for lv in loads:
        placed.append((lv, y_off))
        y_off += vehicles[lv.vehicle_id].width + gap

    traces: list = []
    for lv, off in placed:
        traces += _vehicle_traces(go_mod, vehicles[lv.vehicle_id], lv.uid, off)
    traces += _parcel_traces(go_mod, placed, instance, show_ids)

    fig = go_mod.Figure(data=traces)
    fig.update_layout(
        title={"text": _title(instance, solution, loads), "x": 0.02, "xanchor": "left"},
        # "data" keeps true proportions: a 300 cm long van must look 300 cm long.
        scene={
            "aspectmode": "data",
            "xaxis": {"title": "x: length (cm), cab → door"},
            "yaxis": {"title": "y: width (cm)"},
            "zaxis": {"title": "z: height (cm)"},
            # Look from the rear-left so the door side faces the viewer.
            "camera": {"eye": {"x": 1.5, "y": -1.5, "z": 0.9}},
        },
        legend={"title": {"text": "Delivery stop"}, "itemclick": "toggle"},
        margin={"l": 0, "r": 0, "t": 60, "b": 0},
        template="plotly_white",
    )
    return fig


def _title(instance: Instance, solution: Solution, loads: list[LoadedVehicle]) -> str:
    """Headline with the KPIs of the vehicles shown (computed with cargo_loading.kpi)."""
    shown = Solution(solution.instance_name, loads=loads)
    rep = compute_kpis(instance, shown)
    kpis = (
        f"volume {rep.volume_utilization:.1%} · rehandling {rep.rehandling}"
        f" · CoG deviation {rep.cog_deviation:.2f}"
    )
    if len(loads) == 1:
        lv = loads[0]
        name = instance.vehicle_by_id()[lv.vehicle_id].name
        head = f"{lv.uid} ({name}, {len(lv.placements)} parcels)"
    else:
        head = f"{solution.instance_name}: {len(loads)} vehicles"
    return f"<b>{head}</b><br><span style='font-size:13px'>{kpis}</span>"


def save_html(fig: go.Figure, path: str | Path) -> Path:
    """Write the figure as standalone HTML; plotly.js comes from the CDN to keep it small."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(out, include_plotlyjs="cdn", full_html=True)
    return out
