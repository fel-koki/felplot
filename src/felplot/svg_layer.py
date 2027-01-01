from __future__ import annotations
import os
try:
    if os.environ.get("FELPLOT_NO_RS") == "1":
        _rs = None
    else:
        import _felplot_rs as _rs
except ImportError:
    _rs = None

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .axes import AxisSpec
from .data import SeriesData, clip_line_unit
from .styles_ext import (
    build_hatch_segments,
    compute_box_rects,
    expand_steps_path,
    parse_dash_pattern,
    select_marker_indices,
)

_PT_TO_MM = 25.4 / 72.0
_STEP_STYLES = ("steps", "fsteps", "histeps")


def _fmt(v: float) -> str:
    s = f"{v:.3f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _split_hex_alpha(color: str, extra_alpha: float = 1.0) -> Tuple[str, float]:
    h = color.strip().lstrip("#")
    a = max(0.0, min(1.0, float(extra_alpha)))
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    elif len(h) == 8:
        a *= int(h[6:8], 16) / 255.0
        h = h[:6]
    elif len(h) >= 6:
        h = h[:6]
    else:
        return color, a
    return f"#{h.upper()}", a


def _escape_xml(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _stroke_dash_attrs(linestyle: Any, line_width_pt: float) -> str:
    if linestyle is None or linestyle == "solid":
        return 'stroke-linecap="round" stroke-linejoin="round"'
    if isinstance(linestyle, (list, tuple)):
        vals = [max(0.05, float(v) * _PT_TO_MM) for v in linestyle]
        if len(vals) >= 2:
            ds = " ".join(_fmt(v) for v in vals)
            return f'stroke-dasharray="{ds}" stroke-linecap="butt" stroke-linejoin="round"'
    if isinstance(linestyle, str):
        low = linestyle.strip().lower()
        s = max(0.85, line_width_pt / 1.15)
        if low == "dashed":
            return f'stroke-dasharray="{_fmt(2.6 * s)} {_fmt(1.35 * s)}" stroke-linecap="butt" stroke-linejoin="round"'
        if low == "dotted":
            return f'stroke-dasharray="0.001 {_fmt(1.25 * s)}" stroke-linecap="round" stroke-linejoin="round"'
        if low == "dashdot":
            return (
                f'stroke-dasharray="{_fmt(3.0 * s)} {_fmt(1.15 * s)} {_fmt(0.45 * s)} {_fmt(1.15 * s)}"'
                ' stroke-linecap="butt" stroke-linejoin="round"'
            )
        try:
            arr = parse_dash_pattern(linestyle)
        except ValueError:
            arr = None
        if arr is not None and len(arr) >= 2:
            ds = " ".join(_fmt(max(0.05, float(v) * _PT_TO_MM)) for v in arr)
            return f'stroke-dasharray="{ds}" stroke-linecap="butt" stroke-linejoin="round"'
    return 'stroke-linecap="round" stroke-linejoin="round"'


def _clip_segment_box(
    x1: float, y1: float, x2: float, y2: float, w: float, h: float
) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    dx = x2 - x1
    dy = y2 - y1
    t0 = 0.0
    t1 = 1.0
    for p, q in ((-dx, x1), (dx, w - x1), (-dy, y1), (dy, h - y1)):
        if p == 0.0:
            if q < 0.0:
                return None
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return None
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return None
                if r < t1:
                    t1 = r
    return (
        (max(0.0, min(w, x1 + t0 * dx)), max(0.0, min(h, y1 + t0 * dy))),
        (max(0.0, min(w, x1 + t1 * dx)), max(0.0, min(h, y1 + t1 * dy))),
    )


def _is_monotone_x(pts: Sequence[Tuple[float, float]]) -> int:
    """Return +1 (non-decreasing), -1 (non-increasing), or 0 (non-monotone)."""
    inc = True
    dec = True
    px = pts[0][0]
    for i in range(1, len(pts)):
        x = pts[i][0]
        if x < px - 1e-12:
            inc = False
        elif x > px + 1e-12:
            dec = False
        if not inc and not dec:
            return 0
        px = x
    return 1 if inc else -1


def _simplify_m4_minmax(
    pts: Sequence[Tuple[float, float]],
    bin_w_mm: float,
    direction: int,
) -> List[Tuple[float, float]]:
    """
    Exact M4 envelope decimation for monotone-x polylines.
    Within each horizontal bucket, preserves (first, min_y, max_y, last) in original order.
    """
    n = len(pts)
    if n <= 4 or bin_w_mm <= 0.0:
        return list(pts)

    inv_w = 1.0 / bin_w_mm
    x_ref = pts[0][0]
    out: List[Tuple[float, float]] = []

    b_cur = int(((pts[0][0] - x_ref) * direction) * inv_w)
    first_i = 0
    last_i = 0
    min_i = 0
    max_i = 0
    min_y = pts[0][1]
    max_y = pts[0][1]

    for i in range(1, n):
        xi, yi = pts[i]
        bi = int(((xi - x_ref) * direction) * inv_w)
        if bi == b_cur:
            last_i = i
            if yi < min_y:
                min_y = yi
                min_i = i
            elif yi > max_y:
                max_y = yi
                max_i = i
        else:
            # Flush previous bucket preserving chronological order
            idxs = [first_i, min_i, max_i, last_i]
            idxs.sort()
            prev_k = -1
            for k in idxs:
                if k != prev_k:
                    out.append(pts[k])
                    prev_k = k
            b_cur = bi
            first_i = last_i = min_i = max_i = i
            min_y = max_y = yi

    # Flush final bucket
    idxs = [first_i, min_i, max_i, last_i]
    idxs.sort()
    prev_k = -1
    for k in idxs:
        if k != prev_k:
            out.append(pts[k])
            prev_k = k
    return out


def _simplify_radial(
    pts: Sequence[Tuple[float, float]],
    tol_mm: float,
) -> List[Tuple[float, float]]:
    n = len(pts)
    if n <= 2 or tol_mm <= 0.0:
        return list(pts)
    tol_sq = tol_mm * tol_mm
    out: List[Tuple[float, float]] = [pts[0]]
    lx, ly = pts[0]
    for i in range(1, n - 1):
        px, py = pts[i]
        dx = px - lx
        dy = py - ly
        if dx * dx + dy * dy >= tol_sq:
            out.append((px, py))
            lx, ly = px, py
    last = pts[-1]
    if last[0] != lx or last[1] != ly:
        out.append(last)
    return out


def simplify_polyline_mm(
    pts: List[Tuple[float, float]],
    pw_mm: float,
    ph_mm: float,
    *,
    enabled: bool = True,
    target_bins: int = 2400,
) -> List[Tuple[float, float]]:
    if not enabled or len(pts) <= max(400, target_bins // 2):
        return pts
    mono = _is_monotone_x(pts)
    if mono != 0:
        bin_w = max(0.015, min(0.04, pw_mm / max(float(target_bins), 100.0)))
        return _simplify_m4_minmax(pts, bin_w, mono)
    tol = max(0.012, min(0.035, min(pw_mm, ph_mm) / max(float(target_bins), 100.0)))
    return _simplify_radial(pts, tol)


def _polyline_to_path_d(pts: Sequence[Tuple[float, float]]) -> str:
    if len(pts) < 2:
        return ""
    x0, y0 = pts[0]
    parts = [f"M{_fmt(x0)} {_fmt(y0)}"]
    for i in range(1, len(pts)):
        x, y = pts[i]
        parts.append(f"L{_fmt(x)} {_fmt(y)}")
    return "".join(parts)


def _segments_to_path_d(segs: Sequence[Sequence[float]]) -> str:
    if not segs:
        return ""
    parts: List[str] = []
    for seg in segs:
        parts.append(f"M{_fmt(seg[0])} {_fmt(seg[1])}L{_fmt(seg[2])} {_fmt(seg[3])}")
    return "".join(parts)


def _clip_series_polylines_mm(
    s: SeriesData,
    xa: AxisSpec,
    ya: AxisSpec,
    pw_mm: float,
    ph_mm: float,
    *,
    decimate: bool = True,
) -> List[List[Tuple[float, float]]]:
    """Build clipped mm polylines directly without creating intermediate 1M normalized tuples."""
    polylines: List[List[Tuple[float, float]]] = []
    cur: List[Tuple[float, float]] = []

    x_is_log = xa.scale == "log"
    y_is_log = ya.scale == "log"
    x_tlo = xa.t_lo
    x_inv_span = pw_mm / max(xa.t_hi - xa.t_lo, 1e-15)
    x_rev = xa.reversed
    y_tlo = ya.t_lo
    y_inv_span = ph_mm / max(ya.t_hi - ya.t_lo, 1e-15)
    y_rev = ya.reversed
    log10 = math.log10

    xs = s.x
    ys = s.y
    gaps = s.gap_before
    n = len(xs)

    has_prev = False
    px = 0.0
    py = 0.0
    prev_in = False

    for i in range(n):
        if gaps[i]:
            if len(cur) >= 2:
                polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
            cur = []
            has_prev = False

        xv = xs[i]
        yv = ys[i]
        if (x_is_log and xv <= 0.0) or (y_is_log and yv <= 0.0):
            if len(cur) >= 2:
                polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
            cur = []
            has_prev = False
            continue

        tx = (log10(xv) if x_is_log else xv) - x_tlo
        mx = (pw_mm - tx * x_inv_span) if x_rev else (tx * x_inv_span)
        ty = (log10(yv) if y_is_log else yv) - y_tlo
        my = (ty * y_inv_span) if y_rev else (ph_mm - ty * y_inv_span)
        cur_in = (0.0 <= mx <= pw_mm) and (0.0 <= my <= ph_mm)

        if not has_prev:
            has_prev = True
            px, py, prev_in = mx, my, cur_in
            continue

        if prev_in and cur_in:
            if not cur:
                cur = [(px, py), (mx, my)]
            else:
                cur.append((mx, my))
        elif (
            (px < 0.0 and mx < 0.0)
            or (px > pw_mm and mx > pw_mm)
            or (py < 0.0 and my < 0.0)
            or (py > ph_mm and my > ph_mm)
        ):
            if len(cur) >= 2:
                polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
            cur = []
        else:
            clipped = _clip_segment_box(px, py, mx, my, pw_mm, ph_mm)
            if clipped is None:
                if len(cur) >= 2:
                    polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
                cur = []
            else:
                a_pt, b_pt = clipped
                if not cur:
                    cur = [a_pt, b_pt]
                elif abs(a_pt[0] - cur[-1][0]) < 1e-4 and abs(a_pt[1] - cur[-1][1]) < 1e-4:
                    cur.append(b_pt)
                else:
                    if len(cur) >= 2:
                        polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
                    cur = [a_pt, b_pt]

        px, py, prev_in = mx, my, cur_in

    if len(cur) >= 2:
        polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
    return polylines


def _clip_step_polylines_mm(
    s: SeriesData,
    xa: AxisSpec,
    ya: AxisSpec,
    pw_mm: float,
    ph_mm: float,
    *,
    decimate: bool = True,
) -> List[List[Tuple[float, float]]]:
    txs: List[float] = []
    tys: List[float] = []
    tgaps: List[bool] = []
    had_gap = False
    for i, (xv, yv) in enumerate(zip(s.x, s.y)):
        if s.gap_before[i]:
            had_gap = True
        if not (xa.in_domain(xv) and ya.in_domain(yv)):
            had_gap = True
            continue
        txs.append(xa.transform(xv))
        tys.append(ya.transform(yv))
        tgaps.append(had_gap and len(txs) > 1)
        had_gap = False

    x_span = max(xa.t_hi - xa.t_lo, 1e-15)
    y_span = max(ya.t_hi - ya.t_lo, 1e-15)
    polylines: List[List[Tuple[float, float]]] = []
    for t_pl in expand_steps_path(txs, tys, tgaps, mode=s.style):
        cur: List[Tuple[float, float]] = []
        for j in range(1, len(t_pl)):
            nx1 = (t_pl[j - 1][0] - xa.t_lo) / x_span
            ny1 = (t_pl[j - 1][1] - ya.t_lo) / y_span
            nx2 = (t_pl[j][0] - xa.t_lo) / x_span
            ny2 = (t_pl[j][1] - ya.t_lo) / y_span
            if xa.reversed:
                nx1, nx2 = 1.0 - nx1, 1.0 - nx2
            if ya.reversed:
                ny1, ny2 = 1.0 - ny1, 1.0 - ny2
            clipped = clip_line_unit(nx1, ny1, nx2, ny2)
            if clipped is None:
                if len(cur) >= 2:
                    polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
                cur = []
                continue
            a_mm = (clipped[0][0] * pw_mm, (1.0 - clipped[0][1]) * ph_mm)
            b_mm = (clipped[1][0] * pw_mm, (1.0 - clipped[1][1]) * ph_mm)
            if not cur:
                cur = [a_mm, b_mm]
            elif abs(a_mm[0] - cur[-1][0]) < 1e-4 and abs(a_mm[1] - cur[-1][1]) < 1e-4:
                cur.append(b_mm)
            else:
                if len(cur) >= 2:
                    polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
                cur = [a_mm, b_mm]
        if len(cur) >= 2:
            polylines.append(simplify_polyline_mm(cur, pw_mm, ph_mm, enabled=decimate))
    return polylines


def _clip_colored_line_groups_mm(
    s: SeriesData,
    xa: AxisSpec,
    ya: AxisSpec,
    pw_mm: float,
    ph_mm: float,
    *,
    decimate: bool = True,
) -> List[Tuple[str, List[List[Tuple[float, float]]]]]:
    assert s.point_colors is not None
    runs_by_col: Dict[str, List[List[Tuple[float, float]]]] = {}
    cur_col: Optional[str] = None
    cur_pl: List[Tuple[float, float]] = []

    def _flush() -> None:
        nonlocal cur_col, cur_pl
        if cur_col is not None and len(cur_pl) >= 2:
            runs_by_col.setdefault(cur_col, []).append(
                simplify_polyline_mm(cur_pl, pw_mm, ph_mm, enabled=decimate)
            )
        cur_col = None
        cur_pl = []

    x_is_log = xa.scale == "log"
    y_is_log = ya.scale == "log"
    x_tlo, y_tlo = xa.t_lo, ya.t_lo
    x_inv = pw_mm / max(xa.t_hi - xa.t_lo, 1e-15)
    y_inv = ph_mm / max(ya.t_hi - ya.t_lo, 1e-15)
    x_rev, y_rev = xa.reversed, ya.reversed
    log10 = math.log10

    xs, ys, gaps, pcols = s.x, s.y, s.gap_before, s.point_colors
    has_prev = False
    px = py = 0.0
    for i in range(len(xs)):
        if gaps[i]:
            _flush()
            has_prev = False
        xv, yv = xs[i], ys[i]
        if (x_is_log and xv <= 0.0) or (y_is_log and yv <= 0.0):
            _flush()
            has_prev = False
            continue
        tx = (log10(xv) if x_is_log else xv) - x_tlo
        mx = (pw_mm - tx * x_inv) if x_rev else (tx * x_inv)
        ty = (log10(yv) if y_is_log else yv) - y_tlo
        my = (ty * y_inv) if y_rev else (ph_mm - ty * y_inv)
        if not has_prev:
            has_prev = True
            px, py = mx, my
            continue
        clipped = _clip_segment_box(px, py, mx, my, pw_mm, ph_mm)
        px, py = mx, my
        if clipped is None:
            _flush()
            continue
        col = pcols[i]
        a_pt, b_pt = clipped
        if (
            col == cur_col
            and cur_pl
            and abs(a_pt[0] - cur_pl[-1][0]) < 1e-4
            and abs(a_pt[1] - cur_pl[-1][1]) < 1e-4
        ):
            cur_pl.append(b_pt)
        else:
            _flush()
            cur_col = col
            cur_pl = [a_pt, b_pt]
    _flush()
    return list(runs_by_col.items())


def _append_marker_elements(
    out: List[str],
    kind: str,
    pts: Sequence[Tuple[float, float, float]],  # (x_mm, y_mm, r_mm)
    color_hex: str,
    alpha: float,
    stroke_pt: float,
    clear_under: bool,
) -> None:
    if not pts:
        return
    sw_mm = stroke_pt * _PT_TO_MM
    op_attr = f' opacity="{_fmt(alpha)}"' if alpha < 0.999 else ""

    if clear_under:
        clear_parts = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(r * 1.38)}"/>' for x, y, r in pts]
        out.append('<g fill="#FFFFFF" stroke="none">' + "".join(clear_parts) + "</g>")

    if kind == "circle":
        elems = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(r)}"/>' for x, y, r in pts]
        out.append(f'<g fill="{color_hex}" stroke="none"{op_attr}>' + "".join(elems) + "</g>")
    elif kind in ("circle-open", "circle-dot", "circle-plus"):
        elems = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(r)}"/>' for x, y, r in pts]
        out.append(
            f'<g fill="none" stroke="{color_hex}" stroke-width="{_fmt(sw_mm)}"{op_attr}>'
            + "".join(elems)
            + "</g>"
        )
        if kind == "circle-dot":
            dots = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(0.28 * r)}"/>' for x, y, r in pts]
            out.append(f'<g fill="{color_hex}" stroke="none"{op_attr}>' + "".join(dots) + "</g>")
        elif kind == "circle-plus":
            d_parts = [
                f"M{_fmt(x - r)} {_fmt(y)}L{_fmt(x + r)} {_fmt(y)}M{_fmt(x)} {_fmt(y - r)}L{_fmt(x)} {_fmt(y + r)}"
                for x, y, r in pts
            ]
            out.append(
                f'<path d="{"".join(d_parts)}" fill="none" stroke="{color_hex}"'
                f' stroke-width="{_fmt(sw_mm * 0.85)}" stroke-linecap="butt"{op_attr}/>'
            )
    elif kind in ("square", "square-open", "square-dot"):
        elems = [
            f'<rect x="{_fmt(x - 0.88 * r)}" y="{_fmt(y - 0.88 * r)}"'
            f' width="{_fmt(1.76 * r)}" height="{_fmt(1.76 * r)}"/>'
            for x, y, r in pts
        ]
        if kind == "square":
            out.append(f'<g fill="{color_hex}" stroke="none"{op_attr}>' + "".join(elems) + "</g>")
        else:
            out.append(
                f'<g fill="none" stroke="{color_hex}" stroke-width="{_fmt(sw_mm)}"{op_attr}>'
                + "".join(elems)
                + "</g>"
            )
            if kind == "square-dot":
                dots = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(0.28 * r)}"/>' for x, y, r in pts]
                out.append(f'<g fill="{color_hex}" stroke="none"{op_attr}>' + "".join(dots) + "</g>")
    elif kind in ("triangle", "triangle-open", "triangle-dot"):
        d_parts = [
            f"M{_fmt(x)} {_fmt(y - 1.18 * r)}"
            f"L{_fmt(x - 1.02 * r)} {_fmt(y + 0.59 * r)}"
            f"L{_fmt(x + 1.02 * r)} {_fmt(y + 0.59 * r)}Z"
            for x, y, r in pts
        ]
        if kind == "triangle":
            out.append(f'<path d="{"".join(d_parts)}" fill="{color_hex}" stroke="none"{op_attr}/>')
        else:
            out.append(
                f'<path d="{"".join(d_parts)}" fill="none" stroke="{color_hex}"'
                f' stroke-width="{_fmt(sw_mm)}" stroke-linejoin="miter"{op_attr}/>'
            )
            if kind == "triangle-dot":
                dots = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(0.23 * r)}"/>' for x, y, r in pts]
                out.append(f'<g fill="{color_hex}" stroke="none"{op_attr}>' + "".join(dots) + "</g>")
    elif kind in ("triangle-down", "triangle-down-open", "triangle-down-dot"):
        d_parts = [
            f"M{_fmt(x - 1.02 * r)} {_fmt(y - 0.59 * r)}"
            f"L{_fmt(x + 1.02 * r)} {_fmt(y - 0.59 * r)}"
            f"L{_fmt(x)} {_fmt(y + 1.18 * r)}Z"
            for x, y, r in pts
        ]
        if kind == "triangle-down":
            out.append(f'<path d="{"".join(d_parts)}" fill="{color_hex}" stroke="none"{op_attr}/>')
        else:
            out.append(
                f'<path d="{"".join(d_parts)}" fill="none" stroke="{color_hex}"'
                f' stroke-width="{_fmt(sw_mm)}" stroke-linejoin="miter"{op_attr}/>'
            )
            if kind == "triangle-down-dot":
                dots = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(0.23 * r)}"/>' for x, y, r in pts]
                out.append(f'<g fill="{color_hex}" stroke="none"{op_attr}>' + "".join(dots) + "</g>")
    elif kind in ("diamond", "diamond-open", "diamond-dot"):
        d_parts = [
            f"M{_fmt(x)} {_fmt(y - 1.18 * r)}"
            f"L{_fmt(x + 1.18 * r)} {_fmt(y)}"
            f"L{_fmt(x)} {_fmt(y + 1.18 * r)}"
            f"L{_fmt(x - 1.18 * r)} {_fmt(y)}Z"
            for x, y, r in pts
        ]
        if kind == "diamond":
            out.append(f'<path d="{"".join(d_parts)}" fill="{color_hex}" stroke="none"{op_attr}/>')
        else:
            out.append(
                f'<path d="{"".join(d_parts)}" fill="none" stroke="{color_hex}"'
                f' stroke-width="{_fmt(sw_mm)}" stroke-linejoin="miter"{op_attr}/>'
            )
            if kind == "diamond-dot":
                dots = [f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="{_fmt(0.28 * r)}"/>' for x, y, r in pts]
                out.append(f'<g fill="{color_hex}" stroke="none"{op_attr}>' + "".join(dots) + "</g>")
    elif kind == "plus":
        d_parts = [
            f"M{_fmt(x - r)} {_fmt(y)}L{_fmt(x + r)} {_fmt(y)}M{_fmt(x)} {_fmt(y - r)}L{_fmt(x)} {_fmt(y + r)}"
            for x, y, r in pts
        ]
        out.append(
            f'<path d="{"".join(d_parts)}" fill="none" stroke="{color_hex}"'
            f' stroke-width="{_fmt(sw_mm)}" stroke-linecap="round"{op_attr}/>'
        )
    elif kind == "cross":
        d_parts = [
            f"M{_fmt(x - 0.85 * r)} {_fmt(y - 0.85 * r)}L{_fmt(x + 0.85 * r)} {_fmt(y + 0.85 * r)}"
            f"M{_fmt(x - 0.85 * r)} {_fmt(y + 0.85 * r)}L{_fmt(x + 0.85 * r)} {_fmt(y - 0.85 * r)}"
            for x, y, r in pts
        ]
        out.append(
            f'<path d="{"".join(d_parts)}" fill="none" stroke="{color_hex}"'
            f' stroke-width="{_fmt(sw_mm)}" stroke-linecap="round"{op_attr}/>'
        )


def _svg_wrap(pw_mm: float, ph_mm: float, body_parts: Sequence[str], clip_id: str) -> str:
    w = _fmt(pw_mm)
    h = _fmt(ph_mm)
    cid = _escape_xml(clip_id)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">'
        f'<defs><clipPath id="{cid}"><rect x="0" y="0" width="{w}" height="{h}"/></clipPath></defs>'
        f'<g clip-path="url(#{cid})">'
        + "".join(body_parts)
        + "</g></svg>"
    )


def build_series_svg(
    series_list: Sequence[SeriesData],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    pw_mm: float,
    ph_mm: float,
    *,
    decimate: bool = True,
    dedup_markers: bool = True,
    clip_id: str = "fc",
) -> str:
    """
    Render boxes -> lines -> error bars -> markers into a single compact SVG document.
    Matches plot.typ layer order exactly.
    """
    if not series_list:
        return ""

    boxes_parts: List[str] = []
    lines_parts: List[str] = []
    errs_parts: List[str] = []
    markers_parts: List[str] = []

    for s in series_list:
        xa = x_axes.get(s.x_axis)
        ya = y_axes.get(s.y_axis)
        if xa is None or ya is None:
            continue

        # 1. Boxes
        if s.style == "boxes":
            rects = compute_box_rects(
                s.x, s.y,
                baseline=s.box_baseline,
                width=s.box_width,
                width_rel=s.box_width_rel,
                widths=s.box_widths,
            )
            for i, (x0, x1, y_lo, y_hi) in enumerate(rects):
                if xa.scale == "log":
                    if x1 <= 0.0:
                        continue
                    x0 = max(x0, xa.lo)
                if ya.scale == "log":
                    if y_hi <= 0.0:
                        continue
                    y_lo = max(y_lo, ya.lo)
                nx0_r, nx1_r = xa.to_norm(x0), xa.to_norm(x1)
                ny0_r, ny1_r = ya.to_norm(y_lo), ya.to_norm(y_hi)
                nx0, nx1 = max(0.0, min(nx0_r, nx1_r)), min(1.0, max(nx0_r, nx1_r))
                ny0, ny1 = max(0.0, min(ny0_r, ny1_r)), min(1.0, max(ny0_r, ny1_r))
                if nx1 <= nx0 + 1e-9 or ny1 <= ny0 + 1e-9:
                    continue
                rx = nx0 * pw_mm
                ry = (1.0 - ny1) * ph_mm
                rw = (nx1 - nx0) * pw_mm
                rh = (ny1 - ny0) * ph_mm
                col = s.point_colors[i] if (s.point_colors is not None and i < len(s.point_colors)) else s.color
                f_hex, f_a = _split_hex_alpha(col, s.fill_alpha)
                fop = f' fill-opacity="{_fmt(f_a)}"' if f_a < 0.999 else ""
                boxes_parts.append(
                    f'<rect x="{_fmt(rx)}" y="{_fmt(ry)}" width="{_fmt(rw)}" height="{_fmt(rh)}"'
                    f' fill="{f_hex}"{fop} stroke="none"/>'
                )
                border_col = str(s.box_border_color) if s.box_border_color else col
                b_hex, b_a = _split_hex_alpha(border_col)
                if s.hatch != "none":
                    poly_mm = [(rx, ry), (rx + rw, ry), (rx + rw, ry + rh), (rx, ry + rh)]
                    hsegs = build_hatch_segments(poly_mm, mode=s.hatch, spacing_mm=s.hatch_spacing_mm)
                    if hsegs:
                        hw_mm = max(0.35, s.line_width_pt * 0.45) * _PT_TO_MM
                        bop = f' stroke-opacity="{_fmt(b_a)}"' if b_a < 0.999 else ""
                        boxes_parts.append(
                            f'<path d="{_segments_to_path_d(hsegs)}" fill="none" stroke="{b_hex}"'
                            f' stroke-width="{_fmt(hw_mm)}" stroke-linecap="butt"{bop}/>'
                        )
                if s.box_border:
                    bw_mm = s.line_width_pt * _PT_TO_MM
                    bop = f' stroke-opacity="{_fmt(b_a)}"' if b_a < 0.999 else ""
                    boxes_parts.append(
                        f'<rect x="{_fmt(rx)}" y="{_fmt(ry)}" width="{_fmt(rw)}" height="{_fmt(rh)}"'
                        f' fill="none" stroke="{b_hex}" stroke-width="{_fmt(bw_mm)}"{bop}/>'
                    )

        # 2. Lines / Steps
        elif s.style in _STEP_STYLES:
            pls = _clip_step_polylines_mm(s, xa, ya, pw_mm, ph_mm, decimate=decimate)
            d_str = "".join(_polyline_to_path_d(pl) for pl in pls)
            if d_str:
                col_hex, col_a = _split_hex_alpha(s.color)
                op_attr = f' stroke-opacity="{_fmt(col_a)}"' if col_a < 0.999 else ""
                lw_mm = s.line_width_pt * _PT_TO_MM
                dash_attr = _stroke_dash_attrs(s.linestyle, s.line_width_pt)
                lines_parts.append(
                    f'<path d="{d_str}" fill="none" stroke="{col_hex}" stroke-width="{_fmt(lw_mm)}"'
                    f' {dash_attr}{op_attr}/>'
                )
        elif s.style in ("lines", "linespoints"):
            lw_mm = s.line_width_pt * _PT_TO_MM
            dash_attr = _stroke_dash_attrs(s.linestyle, s.line_width_pt)
            if s.point_colors is not None:
                for col, pls in _clip_colored_line_groups_mm(s, xa, ya, pw_mm, ph_mm, decimate=decimate):
                    d_str = "".join(_polyline_to_path_d(pl) for pl in pls)
                    if d_str:
                        col_hex, col_a = _split_hex_alpha(col)
                        op_attr = f' stroke-opacity="{_fmt(col_a)}"' if col_a < 0.999 else ""
                        lines_parts.append(
                            f'<path d="{d_str}" fill="none" stroke="{col_hex}" stroke-width="{_fmt(lw_mm)}"'
                            f' {dash_attr}{op_attr}/>'
                        )
            else:
                if _rs is not None:
                    d_str = _rs.build_line_path_d_rs(
                        s.x, s.y, s.gap_before,
                        xa.t_lo, xa.t_hi, xa.scale == "log", xa.reversed,
                        ya.t_lo, ya.t_hi, ya.scale == "log", ya.reversed,
                        pw_mm, ph_mm, decimate, 2400,
                    )
                else:
                    pls = _clip_series_polylines_mm(s, xa, ya, pw_mm, ph_mm, decimate=decimate)
                    d_str = "".join(_polyline_to_path_d(pl) for pl in pls)
                if d_str:
                    col_hex, col_a = _split_hex_alpha(s.color)
                    op_attr = f' stroke-opacity="{_fmt(col_a)}"' if col_a < 0.999 else ""
                    lines_parts.append(
                        f'<path d="{d_str}" fill="none" stroke="{col_hex}" stroke-width="{_fmt(lw_mm)}"'
                        f' {dash_attr}{op_attr}/>'
                    )

        # 3. Error bars
        has_err = (
            (s.y_err_low is not None and s.y_err_high is not None)
            or s.y_err is not None
            or (s.x_err_low is not None and s.x_err_high is not None)
            or s.x_err is not None
        )
        if has_err:
            err_by_col: Dict[str, List[List[float]]] = {}
            cap_half = s.error_cap_mm * 0.5
            off_lo_y = 1.05 if ya.reversed else -0.05
            off_hi_y = -0.05 if ya.reversed else 1.05
            off_lo_x = 1.05 if xa.reversed else -0.05
            off_hi_x = -0.05 if xa.reversed else 1.05

            def _emit_err(idx_pt: int, seg: List[float]) -> None:
                c = s.point_colors[idx_pt] if (s.point_colors is not None and idx_pt < len(s.point_colors)) else s.color
                err_by_col.setdefault(c, []).append(seg)

            def _add_y_err(idx_pt: int, xv: float, yv: float, y_lo: float, y_hi: float) -> None:
                if y_lo == y_hi or not (xa.in_domain(xv) and ya.in_domain(yv)):
                    return
                hi_ok = ya.in_domain(y_hi)
                lo_ok = ya.in_domain(y_lo)
                if not hi_ok and not lo_ok:
                    return
                nx = xa.to_norm(xv)
                ny_lo = ya.to_norm(y_lo) if lo_ok else off_lo_y
                ny_hi = ya.to_norm(y_hi) if hi_ok else off_hi_y
                cl = clip_line_unit(nx, ny_lo, nx, ny_hi)
                if cl is not None:
                    _emit_err(idx_pt, [cl[0][0] * pw_mm, (1.0 - cl[0][1]) * ph_mm, cl[1][0] * pw_mm, (1.0 - cl[1][1]) * ph_mm])
                for ok, ny in ((lo_ok, ny_lo), (hi_ok, ny_hi)):
                    if ok and 0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0:
                        cx, cy = nx * pw_mm, (1.0 - ny) * ph_mm
                        _emit_err(idx_pt, [max(0.0, cx - cap_half), cy, min(pw_mm, cx + cap_half), cy])

            def _add_x_err(idx_pt: int, xv: float, yv: float, x_lo: float, x_hi: float) -> None:
                if x_lo == x_hi or not (xa.in_domain(xv) and ya.in_domain(yv)):
                    return
                hi_ok = xa.in_domain(x_hi)
                lo_ok = xa.in_domain(x_lo)
                if not hi_ok and not lo_ok:
                    return
                ny = ya.to_norm(yv)
                nx_lo = xa.to_norm(x_lo) if lo_ok else off_lo_x
                nx_hi = xa.to_norm(x_hi) if hi_ok else off_hi_x
                cl = clip_line_unit(nx_lo, ny, nx_hi, ny)
                if cl is not None:
                    _emit_err(idx_pt, [cl[0][0] * pw_mm, (1.0 - cl[0][1]) * ph_mm, cl[1][0] * pw_mm, (1.0 - cl[1][1]) * ph_mm])
                for ok, nx in ((lo_ok, nx_lo), (hi_ok, nx_hi)):
                    if ok and 0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0:
                        cx, cy = nx * pw_mm, (1.0 - ny) * ph_mm
                        _emit_err(idx_pt, [cx, max(0.0, cy - cap_half), cx, min(ph_mm, cy + cap_half)])

            if s.y_err_low is not None and s.y_err_high is not None:
                for i, (xv, yv, yl, yh) in enumerate(zip(s.x, s.y, s.y_err_low, s.y_err_high)):
                    _add_y_err(i, xv, yv, yl, yh)
            elif s.y_err is not None:
                for i, (xv, yv, ye) in enumerate(zip(s.x, s.y, s.y_err)):
                    if ye > 0:
                        _add_y_err(i, xv, yv, yv - ye, yv + ye)
            if s.x_err_low is not None and s.x_err_high is not None:
                for i, (xv, yv, xl, xh) in enumerate(zip(s.x, s.y, s.x_err_low, s.x_err_high)):
                    _add_x_err(i, xv, yv, xl, xh)
            elif s.x_err is not None:
                for i, (xv, yv, xe) in enumerate(zip(s.x, s.y, s.x_err)):
                    if xe > 0:
                        _add_x_err(i, xv, yv, xv - xe, xv + xe)

            ew_mm = s.error_bar_width_pt * _PT_TO_MM
            for col, segs in err_by_col.items():
                d_str = _segments_to_path_d(segs)
                if d_str:
                    c_hex, c_a = _split_hex_alpha(col)
                    op_attr = f' stroke-opacity="{_fmt(c_a)}"' if c_a < 0.999 else ""
                    errs_parts.append(
                        f'<path d="{d_str}" fill="none" stroke="{c_hex}" stroke-width="{_fmt(ew_mm)}"'
                        f' stroke-linecap="butt"{op_attr}/>'
                    )

        # 4. Markers (with auto spatial deduplication when dense & no explicit marker_every/count)
        if s.style in ("points", "linespoints") and s.marker:
            n_pts = len(s.x)
            sel_idxs, clear_under = select_marker_indices(
                n_pts,
                marker_every=s.marker_every,
                marker_count=s.marker_count,
                marker_offset=s.marker_offset,
            )
            do_dedup = (
                dedup_markers
                and s.marker_every is None
                and s.marker_count is None
                and len(sel_idxs) > 1500
            )
            is_solid = s.marker in ("circle", "square", "triangle", "triangle-down", "diamond")
            tol_mm = 0.04 if is_solid else 0.025
            inv_tol = 1.0 / tol_mm

            x_is_log = xa.scale == "log"
            y_is_log = ya.scale == "log"
            x_tlo, y_tlo = xa.t_lo, ya.t_lo
            x_inv = pw_mm / max(xa.t_hi - xa.t_lo, 1e-15)
            y_inv = ph_mm / max(ya.t_hi - ya.t_lo, 1e-15)
            x_rev, y_rev = xa.reversed, ya.reversed
            log10 = math.log10
            xs, ys = s.x, s.y
            pcols = s.point_colors
            psizes = s.point_sizes_pt
            default_r = (s.marker_size_pt * _PT_TO_MM) * 0.5
            has_var_col = pcols is not None
            has_var_sz = psizes is not None

            by_col: Dict[str, List[Tuple[float, float, float]]] = {}
            seen_cells: set[Any] = set()
            for idx_pt in sel_idxs:
                xv, yv = xs[idx_pt], ys[idx_pt]
                if (x_is_log and xv <= 0.0) or (y_is_log and yv <= 0.0):
                    continue
                tx = (log10(xv) if x_is_log else xv) - x_tlo
                mx = (pw_mm - tx * x_inv) if x_rev else (tx * x_inv)
                if mx < -1e-6 or mx > pw_mm + 1e-6:
                    continue
                ty = (log10(yv) if y_is_log else yv) - y_tlo
                my = (ty * y_inv) if y_rev else (ph_mm - ty * y_inv)
                if my < -1e-6 or my > ph_mm + 1e-6:
                    continue
                mx = max(0.0, min(pw_mm, mx))
                my = max(0.0, min(ph_mm, my))
                col = pcols[idx_pt] if (has_var_col and idx_pt < len(pcols)) else s.color  # type: ignore[arg-type]
                r_mm = ((psizes[idx_pt] * _PT_TO_MM) * 0.5) if (has_var_sz and idx_pt < len(psizes)) else default_r  # type: ignore[arg-type]
                if do_dedup:
                    qx = int(round(mx * inv_tol))
                    qy = int(round(my * inv_tol))
                    cell_key: Any = (qx, qy, col) if has_var_col else (qx, qy)
                    if cell_key in seen_cells:
                        continue
                    seen_cells.add(cell_key)
                by_col.setdefault(col, []).append((mx, my, r_mm))

            for col, mpts in by_col.items():
                c_hex, c_a = _split_hex_alpha(col)
                _append_marker_elements(
                    markers_parts,
                    s.marker,
                    mpts,
                    c_hex,
                    c_a,
                    s.marker_stroke_pt,
                    clear_under,
                )

    all_parts = boxes_parts + lines_parts + errs_parts + markers_parts
    if not all_parts:
        return ""
    return _svg_wrap(pw_mm, ph_mm, all_parts, clip_id=clip_id)


def build_contours_svg(
    contour_line_items: Sequence[Dict[str, Any]],
    pw_mm: float,
    ph_mm: float,
    *,
    clip_id: str = "cc",
) -> str:
    """
    Render contour line buckets into a compact SVG document.
    Accepts dicts with keys: color, line_width_pt, line_cap, linestyle, polylines (or segments), dots.
    """
    parts: List[str] = []
    for cl in contour_line_items:
        col_hex, col_a = _split_hex_alpha(str(cl["color"]))
        op_attr = f' stroke-opacity="{_fmt(col_a)}"' if col_a < 0.999 else ""
        fill_op = f' fill-opacity="{_fmt(col_a)}"' if col_a < 0.999 else ""
        lw_pt = float(cl["line_width_pt"])
        lw_mm = lw_pt * _PT_TO_MM
        ls = cl.get("linestyle")
        if ls is not None:
            stroke_style = _stroke_dash_attrs(ls, lw_pt)
        else:
            cap = str(cl.get("line_cap", "round"))
            stroke_style = f'stroke-linecap="{cap}" stroke-linejoin="round"'
        if "polylines" in cl and cl["polylines"]:
            d_str = "".join(_polyline_to_path_d(pl) for pl in cl["polylines"])
            if d_str:
                parts.append(
                    f'<path d="{d_str}" fill="none" stroke="{col_hex}" stroke-width="{_fmt(lw_mm)}"'
                    f' {stroke_style}{op_attr}/>'
                )
        elif cl.get("segments"):
            d_str = _segments_to_path_d(cl["segments"])
            if d_str:
                parts.append(
                    f'<path d="{d_str}" fill="none" stroke="{col_hex}" stroke-width="{_fmt(lw_mm)}"'
                    f' {stroke_style}{op_attr}/>'
                )
        dots = cl.get("dots") or ()
        if dots:
            d_elems = [f'<circle cx="{_fmt(d[0])}" cy="{_fmt(d[1])}" r="{_fmt(d[2])}"/>' for d in dots]
            parts.append(f'<g fill="{col_hex}" stroke="none"{fill_op}>' + "".join(d_elems) + "</g>")
    if not parts:
        return ""
    return _svg_wrap(pw_mm, ph_mm, parts, clip_id=clip_id)
