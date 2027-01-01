from __future__ import annotations

import importlib.resources
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .axes import AxisSpec, compute_axis, format_axis_label
from .contour import (
    MatrixGrid,
    compute_contour_levels,
    compute_contour_lines,
    pick_contour_label_spot,
    render_contourfill_png,
)
from .data import (
    SeriesData,
    VectorData,
    _resolve_series_ref,
    _series_transformed_xy,
    build_fill_polygon,
    clip_line_unit,
    clip_polygon_unit,
    load_function_series,
    load_series,
    load_vector,
)
from .linter import (
    LintMessage,
    choose_legend_position,
    estimate_legend_box,
    estimate_text_width_mm,
    run_linter,
)
from .math_tex import convert_text_with_math, find_unknown_latex_commands
from .raster import (
    ColormapData,
    load_colormap,
    map_value_to_t,
    render_colorbar_png,
    render_colormap_png,
)
from .styles_ext import (
    build_hatch_segments,
    compute_box_rects,
    expand_steps_path,
    interpolate_cmap_rgb,
    parse_dash_pattern,
    select_marker_indices,
    split_fill_polygons,
)
from .svg_layer import build_contours_svg, build_series_svg, simplify_polyline_mm
from .theme import select_fonts

_PT_TO_MM = 25.4 / 72.0
_FONT_CACHE_TTL_S = 7 * 24 * 3600
_STEP_STYLES = ("steps", "fsteps", "histeps")


def _color_to_rgba_hex(color_hex: str, alpha: float) -> str:
    h = color_hex.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) >= 6:
        h = h[:6]
    a_byte = int(round(max(0.0, min(1.0, alpha)) * 255))
    return f"#{h}{a_byte:02x}"


def _resolve_fill_rgba(
    color_hex: str,
    alpha_override: Optional[float],
    fallback_alpha: float = 1.0,
) -> str:
    h = color_hex.strip().lstrip("#")
    if len(h) == 3:
        rgb = "".join(ch * 2 for ch in h)
        base_a = fallback_alpha
    elif len(h) == 6:
        rgb = h
        base_a = fallback_alpha
    elif len(h) == 8:
        rgb = h[:6]
        base_a = int(h[6:8], 16) / 255.0
    else:
        return color_hex
    eff_a = base_a if alpha_override is None else float(alpha_override)
    a_byte = int(round(max(0.0, min(1.0, eff_a)) * 255))
    return f"#{rgb.upper()}{a_byte:02x}"


def _font_cache_path() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".cache")
    return base / "felplot" / "fonts.json"


def _typst_cache_key() -> Optional[Dict[str, Any]]:
    typst_bin = shutil.which("typst")
    if not typst_bin:
        return None
    try:
        real_bin = Path(typst_bin).resolve()
        st = real_bin.stat()
    except OSError:
        return None
    return {
        "typst_bin": str(real_bin),
        "typst_size": st.st_size,
        "typst_mtime_ns": st.st_mtime_ns,
        "font_paths_env": os.environ.get("TYPST_FONT_PATHS", ""),
    }


def _query_typst_fonts(force_refresh: bool = False) -> Optional[Set[str]]:
    key = _typst_cache_key()
    if key is None:
        return None
    cache_file = _font_cache_path()

    if not force_refresh and cache_file.is_file():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            age_s = time.time() - float(data.get("cached_at", 0.0))
            if (
                0.0 <= age_s < _FONT_CACHE_TTL_S
                and data.get("key") == key
                and isinstance(data.get("fonts"), list)
                and data["fonts"]
            ):
                return {str(f) for f in data["fonts"] if str(f).strip()}
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass

    try:
        res = subprocess.run(["typst", "fonts"], capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            return None
        fonts = sorted({line.strip() for line in res.stdout.splitlines() if line.strip()})
    except (OSError, subprocess.SubprocessError):
        return None

    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(
            json.dumps({"key": key, "cached_at": time.time(), "fonts": fonts}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass
    return set(fonts)


def _dash_pattern(linestyle: Any, line_width_pt: float) -> List[Tuple[str, float]]:
    if isinstance(linestyle, (list, tuple)):
        out: List[Tuple[str, float]] = []
        for idx, v in enumerate(linestyle):
            kind = "dash" if (idx % 2 == 0) else "gap"
            out.append((kind, max(0.05, float(v) * _PT_TO_MM)))
        return out
    s = max(0.85, line_width_pt / 1.15)
    if linestyle == "dashed":
        return [("dash", 2.6 * s), ("gap", 1.35 * s)]
    if linestyle == "dotted":
        return [("dot", 0.0), ("gap", 1.25 * s)]
    if linestyle == "dashdot":
        return [("dash", 3.0 * s), ("gap", 1.15 * s), ("dot", 0.0), ("gap", 1.15 * s)]
    return []


def _dash_polyline(
    pts_mm: List[Tuple[float, float]],
    linestyle: Any,
    line_width_pt: float,
) -> Tuple[List[List[float]], List[List[float]], str]:
    if len(pts_mm) < 2:
        return [], [], "round"
    if linestyle == "solid":
        segs = [
            [round(pts_mm[i - 1][0], 4), round(pts_mm[i - 1][1], 4), round(pts_mm[i][0], 4), round(pts_mm[i][1], 4)]
            for i in range(1, len(pts_mm))
        ]
        return segs, [], "round"

    pattern = _dash_pattern(linestyle, line_width_pt)
    if not pattern:
        segs = [
            [round(pts_mm[i - 1][0], 4), round(pts_mm[i - 1][1], 4), round(pts_mm[i][0], 4), round(pts_mm[i][1], 4)]
            for i in range(1, len(pts_mm))
        ]
        return segs, [], "round"

    dot_r = round(max(0.18, line_width_pt * _PT_TO_MM * 0.56), 4)
    segments: List[List[float]] = []
    dots: List[List[float]] = []
    pat_idx = 0
    pat_rem = pattern[0][1]

    for i in range(1, len(pts_mm)):
        x1, y1 = pts_mm[i - 1]
        x2, y2 = pts_mm[i]
        seg_len = math.hypot(x2 - x1, y2 - y1)
        if seg_len < 1e-9:
            continue
        pos = 0.0
        while pos < seg_len - 1e-9:
            kind = pattern[pat_idx][0]
            if kind == "dot":
                t = pos / seg_len
                dots.append([round(x1 + t * (x2 - x1), 4), round(y1 + t * (y2 - y1), 4), dot_r])
                pat_idx = (pat_idx + 1) % len(pattern)
                pat_rem = pattern[pat_idx][1]
                continue
            step = min(pat_rem, seg_len - pos)
            if kind == "dash" and step > 1e-5:
                t0, t1 = pos / seg_len, (pos + step) / seg_len
                segments.append([
                    round(x1 + t0 * (x2 - x1), 4), round(y1 + t0 * (y2 - y1), 4),
                    round(x1 + t1 * (x2 - x1), 4), round(y1 + t1 * (y2 - y1), 4),
                ])
            pos += step
            pat_rem -= step
            if pat_rem <= 1e-9:
                pat_idx = (pat_idx + 1) % len(pattern)
                pat_rem = pattern[pat_idx][1]
    return segments, dots, "butt"


def _linestyle_to_dash_pt(linestyle: Any) -> List[float]:
    if linestyle == "solid" or linestyle is None:
        return []
    try:
        arr = parse_dash_pattern(linestyle)
    except ValueError:
        return []
    return list(arr) if arr is not None else []


def _ls_cache_key(ls: Any) -> Any:
    if isinstance(ls, (list, tuple)):
        return tuple(float(v) for v in ls)
    return str(ls)


def _arrow_head_poly(
    x1: float, y1: float, x2: float, y2: float, head_mm: float, angle_deg: float
) -> Tuple[List[List[float]], float, float]:
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return [], x2, y2
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    hl = min(head_mm, length * 0.55)
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    lx, ly = x2 - hl * (ux * ca + px * sa), y2 - hl * (uy * ca + py * sa)
    rx, ry = x2 - hl * (ux * ca - px * sa), y2 - hl * (uy * ca - py * sa)
    shaft_back = hl * ca * 0.80
    sx, sy = x2 - ux * shaft_back, y2 - uy * shaft_back
    return [[round(x2, 4), round(y2, 4)], [round(lx, 4), round(ly, 4)], [round(rx, 4), round(ry, 4)]], sx, sy


def _transformed_to_norm_pt(tx: float, ty: float, xa: AxisSpec, ya: AxisSpec) -> Tuple[float, float]:
    nx = (tx - xa.t_lo) / max(xa.t_hi - xa.t_lo, 1e-15)
    ny = (ty - ya.t_lo) / max(ya.t_hi - ya.t_lo, 1e-15)
    if xa.reversed:
        nx = 1.0 - nx
    if ya.reversed:
        ny = 1.0 - ny
    return nx, ny


def _append_colored_runs(
    groups: List[Dict[str, Any]],
    colored_segs: List[Tuple[Tuple[float, float], Tuple[float, float], str]],
    linestyle: Any,
    line_width_pt: float,
) -> str:
    if not colored_segs:
        return "butt" if linestyle != "solid" else "round"
    line_cap = "butt" if linestyle != "solid" else "round"
    cur_color = colored_segs[0][2]
    cur_pl: List[Tuple[float, float]] = [colored_segs[0][0], colored_segs[0][1]]
    runs: List[Tuple[str, List[Tuple[float, float]]]] = []
    for a_mm, b_mm, col in colored_segs[1:]:
        if col == cur_color and math.hypot(a_mm[0] - cur_pl[-1][0], a_mm[1] - cur_pl[-1][1]) < 1e-4:
            cur_pl.append(b_mm)
        else:
            runs.append((cur_color, cur_pl))
            cur_color = col
            cur_pl = [a_mm, b_mm]
    runs.append((cur_color, cur_pl))

    by_col: Dict[str, Dict[str, List[List[float]]]] = {}
    for col, pl in runs:
        segs, dots, line_cap = _dash_polyline(pl, linestyle, line_width_pt)
        bucket = by_col.setdefault(col, {"segments": [], "dots": []})
        bucket["segments"].extend(segs)
        bucket["dots"].extend(dots)
    for col, d in by_col.items():
        groups.append({"color": col, "segments": d["segments"], "dots": d["dots"]})
    return line_cap


def _build_series_geometry(
    s: SeriesData, xa: AxisSpec, ya: AxisSpec, pw_mm: float, ph_mm: float
) -> Dict[str, Any]:
    """Legacy JSON geometry builder (used only when FELPLOT_NO_SVG=1)."""
    def _n2m(nx: float, ny: float) -> Tuple[float, float]:
        return (nx * pw_mm, (1.0 - ny) * ph_mm)

    pts_norm: List[Optional[Tuple[float, float]]] = [
        (xa.to_norm(xv), ya.to_norm(yv)) if (xa.in_domain(xv) and ya.in_domain(yv)) else None
        for xv, yv in zip(s.x, s.y)
    ]

    line_segs: List[List[float]] = []
    line_dots: List[List[float]] = []
    colored_lines: List[Dict[str, Any]] = []
    line_cap = "round"
    boxes_payload: List[Dict[str, Any]] = []

    if s.style == "boxes":
        rects = compute_box_rects(
            s.x,
            s.y,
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
            border_col = str(s.box_border_color) if s.box_border_color else col
            hatch_segs: List[List[float]] = []
            if s.hatch != "none":
                poly_mm = [(rx, ry), (rx + rw, ry), (rx + rw, ry + rh), (rx, ry + rh)]
                hatch_segs = build_hatch_segments(poly_mm, mode=s.hatch, spacing_mm=s.hatch_spacing_mm)
            boxes_payload.append({
                "x_mm": round(rx, 4),
                "y_mm": round(ry, 4),
                "w_mm": round(rw, 4),
                "h_mm": round(rh, 4),
                "fill_rgba": _color_to_rgba_hex(col, s.fill_alpha),
                "has_border": bool(s.box_border),
                "border_color": border_col,
                "hatch_segments": hatch_segs,
            })

    elif s.style in _STEP_STYLES:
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
        step_pls = expand_steps_path(txs, tys, tgaps, mode=s.style)
        for t_pl in step_pls:
            cur_mm: List[Tuple[float, float]] = []
            for j in range(1, len(t_pl)):
                p1 = _transformed_to_norm_pt(t_pl[j - 1][0], t_pl[j - 1][1], xa, ya)
                p2 = _transformed_to_norm_pt(t_pl[j][0], t_pl[j][1], xa, ya)
                clipped = clip_line_unit(p1[0], p1[1], p2[0], p2[1])
                if clipped is None:
                    if len(cur_mm) >= 2:
                        segs, dots, line_cap = _dash_polyline(cur_mm, s.linestyle, s.line_width_pt)
                        line_segs.extend(segs)
                        line_dots.extend(dots)
                    cur_mm = []
                    continue
                a_mm, b_mm = _n2m(*clipped[0]), _n2m(*clipped[1])
                if not cur_mm:
                    cur_mm = [a_mm, b_mm]
                elif math.hypot(a_mm[0] - cur_mm[-1][0], a_mm[1] - cur_mm[-1][1]) < 1e-4:
                    cur_mm.append(b_mm)
                else:
                    if len(cur_mm) >= 2:
                        segs, dots, line_cap = _dash_polyline(cur_mm, s.linestyle, s.line_width_pt)
                        line_segs.extend(segs)
                        line_dots.extend(dots)
                    cur_mm = [a_mm, b_mm]
            if len(cur_mm) >= 2:
                segs, dots, line_cap = _dash_polyline(cur_mm, s.linestyle, s.line_width_pt)
                line_segs.extend(segs)
                line_dots.extend(dots)

    elif s.style in ("lines", "linespoints"):
        if s.point_colors is not None:
            c_segs: List[Tuple[Tuple[float, float], Tuple[float, float], str]] = []
            for i in range(1, len(pts_norm)):
                p1, p2 = pts_norm[i - 1], pts_norm[i]
                if s.gap_before[i] or p1 is None or p2 is None:
                    continue
                clipped = clip_line_unit(p1[0], p1[1], p2[0], p2[1])
                if clipped is None:
                    continue
                c_segs.append((_n2m(*clipped[0]), _n2m(*clipped[1]), s.point_colors[i]))
            line_cap = _append_colored_runs(colored_lines, c_segs, s.linestyle, s.line_width_pt)
        else:
            polylines: List[List[Tuple[float, float]]] = []
            current: List[Tuple[float, float]] = []
            for i in range(1, len(pts_norm)):
                p1, p2 = pts_norm[i - 1], pts_norm[i]
                if s.gap_before[i] or p1 is None or p2 is None:
                    if len(current) >= 2:
                        polylines.append(current)
                    current = []
                    continue
                clipped = clip_line_unit(p1[0], p1[1], p2[0], p2[1])
                if clipped is None:
                    if len(current) >= 2:
                        polylines.append(current)
                    current = []
                    continue
                a_mm, b_mm = _n2m(*clipped[0]), _n2m(*clipped[1])
                if not current:
                    current = [a_mm, b_mm]
                elif math.hypot(a_mm[0] - current[-1][0], a_mm[1] - current[-1][1]) < 1e-4:
                    current.append(b_mm)
                else:
                    if len(current) >= 2:
                        polylines.append(current)
                    current = [a_mm, b_mm]
            if len(current) >= 2:
                polylines.append(current)
            for pl in polylines:
                segs, dots, line_cap = _dash_polyline(pl, s.linestyle, s.line_width_pt)
                line_segs.extend(segs)
                line_dots.extend(dots)

    error_segs: List[List[float]] = []
    err_by_color: Dict[str, List[List[float]]] = {}
    cap_half = s.error_cap_mm * 0.5
    off_lo_y = 1.05 if ya.reversed else -0.05
    off_hi_y = -0.05 if ya.reversed else 1.05
    off_lo_x = 1.05 if xa.reversed else -0.05
    off_hi_x = -0.05 if xa.reversed else 1.05

    def _emit_err_seg(idx_pt: int, seg: List[float]) -> None:
        if s.point_colors is not None and idx_pt < len(s.point_colors):
            err_by_color.setdefault(s.point_colors[idx_pt], []).append(seg)
        else:
            error_segs.append(seg)

    def _add_y_err_pair(idx_pt: int, xv: float, yv: float, y_lo: float, y_hi: float) -> None:
        if y_lo == y_hi or not (xa.in_domain(xv) and ya.in_domain(yv)):
            return
        hi_ok = ya.in_domain(y_hi)
        lo_ok = ya.in_domain(y_lo)
        if not hi_ok and not lo_ok:
            return
        nx = xa.to_norm(xv)
        ny_lo = ya.to_norm(y_lo) if lo_ok else off_lo_y
        ny_hi = ya.to_norm(y_hi) if hi_ok else off_hi_y
        clipped = clip_line_unit(nx, ny_lo, nx, ny_hi)
        if clipped is not None:
            a_mm, b_mm = _n2m(*clipped[0]), _n2m(*clipped[1])
            _emit_err_seg(idx_pt, [round(a_mm[0], 4), round(a_mm[1], 4), round(b_mm[0], 4), round(b_mm[1], 4)])
        for ok, ny in ((lo_ok, ny_lo), (hi_ok, ny_hi)):
            if ok and 0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0:
                cx, cy = _n2m(nx, ny)
                _emit_err_seg(idx_pt, [round(max(0.0, cx - cap_half), 4), round(cy, 4), round(min(pw_mm, cx + cap_half), 4), round(cy, 4)])

    def _add_x_err_pair(idx_pt: int, xv: float, yv: float, x_lo: float, x_hi: float) -> None:
        if x_lo == x_hi or not (xa.in_domain(xv) and ya.in_domain(yv)):
            return
        hi_ok = xa.in_domain(x_hi)
        lo_ok = xa.in_domain(x_lo)
        if not hi_ok and not lo_ok:
            return
        ny = ya.to_norm(yv)
        nx_lo = xa.to_norm(x_lo) if lo_ok else off_lo_x
        nx_hi = xa.to_norm(x_hi) if hi_ok else off_hi_x
        clipped = clip_line_unit(nx_lo, ny, nx_hi, ny)
        if clipped is not None:
            a_mm, b_mm = _n2m(*clipped[0]), _n2m(*clipped[1])
            _emit_err_seg(idx_pt, [round(a_mm[0], 4), round(a_mm[1], 4), round(b_mm[0], 4), round(b_mm[1], 4)])
        for ok, nx in ((lo_ok, nx_lo), (hi_ok, nx_hi)):
            if ok and 0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0:
                cx, cy = _n2m(nx, ny)
                _emit_err_seg(idx_pt, [round(cx, 4), round(max(0.0, cy - cap_half), 4), round(cx, 4), round(min(ph_mm, cy + cap_half), 4)])

    if s.y_err_low is not None and s.y_err_high is not None:
        for i, (xv, yv, yl, yh) in enumerate(zip(s.x, s.y, s.y_err_low, s.y_err_high)):
            _add_y_err_pair(i, xv, yv, yl, yh)
    elif s.y_err is not None:
        for i, (xv, yv, ye) in enumerate(zip(s.x, s.y, s.y_err)):
            if ye > 0:
                _add_y_err_pair(i, xv, yv, yv - ye, yv + ye)

    if s.x_err_low is not None and s.x_err_high is not None:
        for i, (xv, yv, xl, xh) in enumerate(zip(s.x, s.y, s.x_err_low, s.x_err_high)):
            _add_x_err_pair(i, xv, yv, xl, xh)
    elif s.x_err is not None:
        for i, (xv, yv, xe) in enumerate(zip(s.x, s.y, s.x_err)):
            if xe > 0:
                _add_x_err_pair(i, xv, yv, xv - xe, xv + xe)

    error_colored = [{"color": c, "segments": segs} for c, segs in err_by_color.items()]

    markers_mm: List[List[float]] = []
    marker_items: List[Dict[str, Any]] = []
    marker_clear_under = False
    marker_kind = s.marker if s.style in ("points", "linespoints") else ""
    if marker_kind:
        sel_idxs, marker_clear_under = select_marker_indices(
            len(pts_norm),
            marker_every=s.marker_every,
            marker_count=s.marker_count,
            marker_offset=s.marker_offset,
        )
        has_var_marker = (s.point_colors is not None) or (s.point_sizes_pt is not None)
        for idx_pt in sel_idxs:
            p = pts_norm[idx_pt]
            if p is None or not (-1e-9 <= p[0] <= 1.0 + 1e-9 and -1e-9 <= p[1] <= 1.0 + 1e-9):
                continue
            mx, my = _n2m(max(0.0, min(1.0, p[0])), max(0.0, min(1.0, p[1])))
            if has_var_marker:
                col = s.point_colors[idx_pt] if (s.point_colors is not None and idx_pt < len(s.point_colors)) else s.color
                sz_pt = s.point_sizes_pt[idx_pt] if (s.point_sizes_pt is not None and idx_pt < len(s.point_sizes_pt)) else s.marker_size_pt
                marker_items.append({
                    "x": round(mx, 4),
                    "y": round(my, 4),
                    "r": round((sz_pt * _PT_TO_MM) * 0.5, 4),
                    "color": col,
                })
            else:
                markers_mm.append([round(mx, 4), round(my, 4)])

    return {
        "color": s.color,
        "line_width_pt": s.line_width_pt,
        "line_cap": line_cap,
        "segments": line_segs,
        "dots": line_dots,
        "colored_lines": colored_lines,
        "boxes": boxes_payload,
        "error_segments": error_segs,
        "error_colored": error_colored,
        "error_width_pt": s.error_bar_width_pt,
        "markers": markers_mm,
        "marker_items": marker_items,
        "marker_clear_under": marker_clear_under,
        "marker_kind": marker_kind,
        "marker_r_mm": round((s.marker_size_pt * _PT_TO_MM) * 0.5, 4),
        "marker_stroke_pt": s.marker_stroke_pt,
    }


def _colormap_to_matrix_grid(cm: ColormapData) -> MatrixGrid:
    z_flat = getattr(cm, "z_flat", None)
    if z_flat is not None:
        return MatrixGrid(
            x=list(cm.x_centers),
            y=list(cm.y_centers),
            z=None,
            nx=len(cm.x_centers),
            ny=len(cm.y_centers),
            zmin=getattr(cm, "data_zmin", None),
            zmax=getattr(cm, "data_zmax", None),
            nan_count=int(cm.skipped_missing) + int(cm.skipped_z_nonpos),
            z_flat=z_flat,
        )
    z_float: List[List[float]] = []
    zmin: Optional[float] = None
    zmax: Optional[float] = None
    nan_count = 0
    for row in cm.z_grid:
        frow: List[float] = []
        for v in row:
            if v is None or not math.isfinite(v):
                frow.append(math.nan)
                nan_count += 1
            else:
                fv = float(v)
                frow.append(fv)
                if zmin is None or fv < zmin:
                    zmin = fv
                if zmax is None or fv > zmax:
                    zmax = fv
        z_float.append(frow)
    return MatrixGrid(
        x=list(cm.x_centers),
        y=list(cm.y_centers),
        z=z_float,
        nx=len(cm.x_centers),
        ny=len(cm.y_centers),
        zmin=zmin,
        zmax=zmax,
        nan_count=nan_count,
    )


def _format_contour_level(lv: float, fmt: str) -> str:
    val = 0.0 if abs(lv) < 1e-12 else lv
    try:
        if "{" in fmt and "}" in fmt:
            s = fmt.format(val)
        elif fmt.startswith(":"):
            s = ("{" + fmt + "}").format(val)
        elif fmt.startswith("%"):
            s = fmt % val
        else:
            s = format(val, fmt)
    except (ValueError, TypeError):
        s = f"{val:.3g}"
    if s.startswith("-") and set(s[1:]) <= {"0", "."}:
        s = s[1:]
    return s.replace("-", "\u2212")


def _build_contour_entries(
    contour_cfgs: List[Dict[str, Any]],
    contour_cms: List[ColormapData],
) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for cc, cm in zip(contour_cfgs, contour_cms):
        grid = _colormap_to_matrix_grid(cm)
        try:
            lvs = compute_contour_levels(
                grid,
                levels=cc["levels"],
                level_count=cc["level_count"],
                level_step=cc["level_step"],
                level_range=tuple(cc["level_range"]) if cc.get("level_range") is not None else None,
            )
        except ValueError as exc:
            raise SystemExit(f"エラー: contour '{cc['name']}' の levels 計算に失敗しました: {exc}")
        entries.append({"cfg": cc, "cm": cm, "grid": grid, "levels": lvs})
    return entries


def _build_contour_colorbar_spec(
    entry: Dict[str, Any],
    theme: Dict[str, Any],
    math_mode: str,
) -> Optional[Dict[str, Any]]:
    cc: Dict[str, Any] = entry["cfg"]
    cm: ColormapData = entry["cm"]
    lvs: List[float] = entry["levels"]
    if not cm.colorbar or not lvs:
        return None
    if not cc["filled"] and not cc.get("color_by_level", False):
        return None

    font_mm = float(theme["font_size_pt"]) * _PT_TO_MM
    tick_mm = float(theme["tick_size_pt"]) * _PT_TO_MM
    cb_lbl, cb_has_u = format_axis_label(cm.colorbar_label, cm.colorbar_unit, True, math_mode=math_mode)
    cb_scale = "log" if cm.norm == "log" else "linear"
    k = len(lvs)
    stops = list(cm.stops) if cm.stops else [(0.0, (68, 1, 84)), (1.0, (253, 231, 37))]

    cb_axis_lo, cb_axis_hi = (lvs[0], lvs[-1]) if (cc.get("clim") is None and k >= 2) else (cm.vmin, cm.vmax)
    if cb_scale == "log" and (cb_axis_lo <= 0.0 or cb_axis_hi <= 0.0):
        cb_axis_lo, cb_axis_hi = cm.vmin, cm.vmax
    cb_axis = compute_axis(
        cb_axis_lo, cb_axis_hi, lim=[cb_axis_lo, cb_axis_hi],
        target_ticks=cm.colorbar_ticks, tick_step=cm.colorbar_tick_step,
        minor_ticks=False, scale=cb_scale,
        tick_values=cm.colorbar_tick_values if not cc["filled"] else None,
        tick_labels=cm.colorbar_tick_labels if not cc["filled"] else None,
        math_mode=math_mode,
    )

    spec: Dict[str, Any] = {
        "cm": cm,
        "axis": cb_axis,
        "label": cb_lbl,
        "has_u": cb_has_u,
        "cb_vmin": cb_axis_lo,
        "cb_vmax": cb_axis_hi,
        "cb_norm": cm.norm,
        "cb_stops": stops,
    }

    if cc["filled"]:
        extend = str(cc.get("extend", "both"))
        has_lo = extend in ("both", "min")
        has_hi = extend in ("both", "max")
        cb_stops: List[Tuple[float, Tuple[int, int, int]]] = []
        tick_fracs: List[Dict[str, Any]] = []

        if k == 1:
            c0 = interpolate_cmap_rgb(0.25, stops)
            c1 = interpolate_cmap_rgb(0.75, stops)
            lbl0 = _format_contour_level(lvs[0], str(cc["label_format"]))
            if has_lo and has_hi:
                cb_stops = [(0.0, c0), (0.5, c0), (0.5, c1), (1.0, c1)]
                tick_fracs = [{"frac": 0.5, "label": lbl0}]
            elif has_lo:
                cb_stops = [(0.0, c0), (1.0, c0)]
                tick_fracs = [{"frac": 1.0, "label": lbl0}]
            elif has_hi:
                cb_stops = [(0.0, c1), (1.0, c1)]
                tick_fracs = [{"frac": 0.0, "label": lbl0}]
            else:
                return None
        else:
            total_bands = (k - 1) + (1 if has_lo else 0) + (1 if has_hi else 0)
            for bi in range(total_bands):
                u = 0.5 if total_bands == 1 else bi / (total_bands - 1)
                rgb = interpolate_cmap_rgb(u, stops)
                cb_stops.append((bi / total_bands, rgb))
                cb_stops.append(((bi + 1) / total_bands, rgb))

            if cm.colorbar_tick_values is not None:
                for ti, tv_raw in enumerate(cm.colorbar_tick_values):
                    tv = float(tv_raw)
                    if tv < lvs[0] - 1e-12 or tv > lvs[-1] + 1e-12:
                        continue
                    if tv <= lvs[0]:
                        pos_f = 0.0
                    elif tv >= lvs[-1]:
                        pos_f = float(k - 1)
                    else:
                        pos_f = 0.0
                        for j in range(k - 1):
                            if lvs[j] <= tv <= lvs[j + 1]:
                                pos_f = j + (tv - lvs[j]) / max(lvs[j + 1] - lvs[j], 1e-15)
                                break
                    frac = (pos_f + (1 if has_lo else 0)) / total_bands
                    lbl = (
                        convert_text_with_math(cm.colorbar_tick_labels[ti], math_mode=math_mode)
                        if cm.colorbar_tick_labels is not None
                        else _format_contour_level(tv, str(cc["label_format"]))
                    )
                    tick_fracs.append({"frac": round(frac, 6), "label": lbl})
            else:
                max_t = max(int(cm.colorbar_ticks), 7)
                if k <= max_t:
                    sel_idxs = list(range(k))
                else:
                    n_t = max(2, int(cm.colorbar_ticks))
                    sel_idxs = sorted({int(round(i * (k - 1) / (n_t - 1))) for i in range(n_t)})
                tick_fracs = [
                    {
                        "frac": round((li + (1 if has_lo else 0)) / total_bands, 6),
                        "label": _format_contour_level(lvs[li], str(cc["label_format"])),
                    }
                    for li in sel_idxs
                ]

        spec["cb_stops"] = cb_stops
        spec["cb_norm"] = "linear"
        spec["tick_fracs"] = tick_fracs
        tick_labels_for_w = [tf["label"] for tf in tick_fracs]
    else:
        tick_labels_for_w = [t["label"] for t in cb_axis.ticks]

    cb_tick_w = max((estimate_text_width_mm(lbl, float(theme["tick_size_pt"])) for lbl in tick_labels_for_w), default=4.5)
    spec["tick_w_mm"] = max(cb_tick_w, 4.0)
    if cm.colorbar_position == "bottom":
        cb_tf = 1.70 if cm.norm == "log" else 1.45
        spec["tick_h_mm"] = tick_mm * cb_tf
        spec["label_band_mm"] = (font_mm * (2.0 if "frac(" in cb_lbl else 1.55)) if cb_lbl else 0.0
    else:
        spec["label_band_mm"] = (font_mm * 1.9) if cb_lbl else 0.0
    return spec


def _build_contours_geometry(
    contour_entries: List[Dict[str, Any]],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    pw_mm: float,
    ph_mm: float,
    theme: Dict[str, Any],
    tmp: Path,
    prefix: str,
    font_checks: List[Tuple[str, float]],
    *,
    use_svg: bool = True,
    decimate: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    cmap_images: List[Dict[str, Any]] = []
    line_buckets: Dict[Tuple[str, float, str], Dict[str, List[List[float]]]] = {}
    svg_buckets: Dict[Tuple[str, float, Any], Dict[str, Any]] = {}
    labels_payload: List[Dict[str, Any]] = []

    def _n2m(nx: float, ny: float) -> Tuple[float, float]:
        return (nx * pw_mm, (1.0 - ny) * ph_mm)

    for idx, entry in enumerate(contour_entries):
        cc: Dict[str, Any] = entry["cfg"]
        cm: ColormapData = entry["cm"]
        grid: MatrixGrid = entry["grid"]
        lvs: List[float] = entry["levels"]
        if not lvs:
            continue
        xa = x_axes.get(cm.x_axis)
        ya = y_axes.get(cm.y_axis)
        if xa is None or ya is None:
            continue
        stops = list(cm.stops) if cm.stops else [(0.0, (68, 1, 84)), (1.0, (253, 231, 37))]

        if cc["filled"]:
            fname = f"{prefix}_cf_{idx}.png"
            cf_cap = 900 if getattr(grid, "z_flat", None) is not None else 450
            out_w_px = min(max(int(round(pw_mm / 25.4 * cm.raster_dpi)), 120), cf_cap)
            out_h_px = min(max(int(round(ph_mm / 25.4 * cm.raster_dpi)), 120), cf_cap)
            ok = render_contourfill_png(
                grid, lvs, stops,
                x_lo=xa.lo, x_hi=xa.hi, y_lo=ya.lo, y_hi=ya.hi,
                out_w_px=out_w_px, out_h_px=out_h_px, out_path=tmp / fname,
                x_scale=xa.scale, y_scale=ya.scale,
                reverse_x=xa.reversed, reverse_y=ya.reversed,
                extend=str(cc.get("extend", "both")),
                alpha=cm.alpha,
            )
            if ok:
                cmap_images.append({
                    "path": fname,
                    "x_mm": 0.0,
                    "y_mm": 0.0,
                    "w_mm": round(pw_mm, 4),
                    "h_mm": round(ph_mm, 4),
                })

        if not cc["lines"]:
            continue

        polys = compute_contour_lines(grid, lvs)
        lw_pt = float(cc["line_width_pt"]) if cc.get("line_width_pt") is not None else round(max(0.45, float(theme["frame_stroke_pt"]) * 0.85), 2)
        default_col = str(cc["color"]) if cc.get("color") else str(theme["frame_color"])
        use_cmap_col = bool(cc.get("color_by_level", False)) and not cc.get("color")
        lv_min, lv_max = (lvs[0], lvs[-1]) if (cc.get("clim") is None and len(lvs) >= 2) else (cm.vmin, cm.vmax)
        label_sz_pt = (
            float(cc["label_size_pt"])
            if cc.get("label_size_pt") is not None
            else max(float(theme["min_font_pt"]), round(float(theme["tick_size_pt"]) * 0.9, 2))
        )
        placed_pts: List[Tuple[float, float]] = []
        min_sep_mm = max(7.0, label_sz_pt * _PT_TO_MM * 2.5)
        emitted_label = False

        for pl in polys:
            if use_cmap_col:
                u = map_value_to_t(pl.level, lv_min, lv_max, cm.norm)
                r, g, b = interpolate_cmap_rgb(u, stops)
                col = f"#{r:02X}{g:02X}{b:02X}"
            else:
                col = default_col
            ls = cc["negative_linestyle"] if (pl.level < -1e-12 and cc.get("negative_linestyle") is not None) else cc["linestyle"]

            mm_polylines: List[List[Tuple[float, float]]] = []
            cur_mm: List[Tuple[float, float]] = []
            pts_d = pl.points
            for i in range(1, len(pts_d)):
                x1, y1 = pts_d[i - 1]
                x2, y2 = pts_d[i]
                if not (xa.in_domain(x1) and ya.in_domain(y1) and xa.in_domain(x2) and ya.in_domain(y2)):
                    if len(cur_mm) >= 2:
                        mm_polylines.append(cur_mm)
                    cur_mm = []
                    continue
                clipped = clip_line_unit(xa.to_norm(x1), ya.to_norm(y1), xa.to_norm(x2), ya.to_norm(y2))
                if clipped is None:
                    if len(cur_mm) >= 2:
                        mm_polylines.append(cur_mm)
                    cur_mm = []
                    continue
                a_mm, b_mm = _n2m(*clipped[0]), _n2m(*clipped[1])
                if not cur_mm:
                    cur_mm = [a_mm, b_mm]
                elif math.hypot(a_mm[0] - cur_mm[-1][0], a_mm[1] - cur_mm[-1][1]) < 1e-4:
                    cur_mm.append(b_mm)
                else:
                    if len(cur_mm) >= 2:
                        mm_polylines.append(cur_mm)
                    cur_mm = [a_mm, b_mm]
            if len(cur_mm) >= 2:
                mm_polylines.append(cur_mm)

            if use_svg:
                bkey = (col, lw_pt, _ls_cache_key(ls))
                sb = svg_buckets.setdefault(
                    bkey,
                    {
                        "color": col,
                        "line_width_pt": lw_pt,
                        "linestyle": ls,
                        "polylines": [],
                        "dots": [],
                    },
                )
                for mm_pl in mm_polylines:
                    sb["polylines"].append(
                        simplify_polyline_mm(mm_pl, pw_mm, ph_mm, enabled=decimate, target_bins=2400)
                        if (decimate and len(mm_pl) > 400)
                        else mm_pl
                    )
            else:
                for mm_pl in mm_polylines:
                    segs, dots, cap = _dash_polyline(mm_pl, ls, lw_pt)
                    bucket = line_buckets.setdefault((col, lw_pt, cap), {"segments": [], "dots": []})
                    bucket["segments"].extend(segs)
                    bucket["dots"].extend(dots)

            if cc.get("labels", False) and mm_polylines:
                for mm_pl in mm_polylines:
                    spot = pick_contour_label_spot(mm_pl, min_length_mm=float(cc["label_min_length_mm"]))
                    if spot is None:
                        continue
                    sx, sy = float(spot["x_mm"]), float(spot["y_mm"])
                    if any(math.hypot(sx - px, sy - py) < min_sep_mm for px, py in placed_pts):
                        continue
                    placed_pts.append((sx, sy))
                    emitted_label = True
                    labels_payload.append({
                        "type": "text",
                        "clip": True,
                        "x_mm": spot["x_mm"],
                        "y_mm": spot["y_mm"],
                        "text": _format_contour_level(pl.level, str(cc["label_format"])),
                        "size_pt": label_sz_pt,
                        "color_rgba": _color_to_rgba_hex(col, 1.0),
                        "align": "center",
                        "valign": "middle",
                        "rotate_deg": -float(spot["angle_deg"]),
                        "tabular": True,
                        "box": True,
                        "box_fill": _resolve_fill_rgba(
                            str(cc.get("label_bg", "#FFFFFFE6")), cc.get("label_bg_alpha"), fallback_alpha=1.0
                        ),
                        "box_stroke": False,
                        "box_pad_mm": 0.45,
                    })
                    break

        if emitted_label:
            font_checks.append((f"等高線'{cc['name']}'ラベル", label_sz_pt))

    if use_svg:
        return cmap_images, list(svg_buckets.values()), labels_payload

    lines_payload = [
        {
            "color": col,
            "line_width_pt": lw,
            "line_cap": cap,
            "segments": d["segments"],
            "dots": d["dots"],
        }
        for (col, lw, cap), d in line_buckets.items()
    ]
    return cmap_images, lines_payload, labels_payload


def _build_zero_lines_payload(
    axes_cfg: Dict[str, Any],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    theme: Dict[str, Any],
    pw_mm: float,
    ph_mm: float,
    extra_warnings: List[LintMessage],
    ctx_prefix: str = "",
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    default_col = str(theme["frame_color"])
    default_lw = round(max(0.4, float(theme["frame_stroke_pt"]) * 0.8), 2)

    for ax_name, xa in x_axes.items():
        zl = axes_cfg.get(ax_name, {}).get("zero_line")
        if not zl or not zl.get("enabled"):
            continue
        if not xa.in_domain(0.0):
            extra_warnings.append(LintMessage("INFO", "AXIS", f"{ctx_prefix}{ax_name}軸は対数スケールのためゼロ軸（x=0）をスキップしました。"))
            continue
        nx = xa.to_norm(0.0)
        if -1e-9 <= nx <= 1.0 + 1e-9:
            xm = round(max(0.0, min(1.0, nx)) * pw_mm, 4)
            col = str(zl["color"]) if zl["color"] else default_col
            lw = float(zl["line_width_pt"]) if zl["line_width_pt"] is not None else default_lw
            ls = zl["linestyle"]
            out.append({
                "x1": xm, "y1": 0.0, "x2": xm, "y2": round(ph_mm, 4),
                "color_rgba": _color_to_rgba_hex(col, float(zl["alpha"])),
                "lw_pt": lw,
                "linestyle": ls if isinstance(ls, str) else "custom",
                "dash_pt": _linestyle_to_dash_pt(ls),
            })

    for ax_name, ya in y_axes.items():
        zl = axes_cfg.get(ax_name, {}).get("zero_line")
        if not zl or not zl.get("enabled"):
            continue
        if not ya.in_domain(0.0):
            extra_warnings.append(LintMessage("INFO", "AXIS", f"{ctx_prefix}{ax_name}軸は対数スケールのためゼロ軸（y=0）をスキップしました。"))
            continue
        ny = ya.to_norm(0.0)
        if -1e-9 <= ny <= 1.0 + 1e-9:
            ym = round((1.0 - max(0.0, min(1.0, ny))) * ph_mm, 4)
            col = str(zl["color"]) if zl["color"] else default_col
            lw = float(zl["line_width_pt"]) if zl["line_width_pt"] is not None else default_lw
            ls = zl["linestyle"]
            out.append({
                "x1": 0.0, "y1": ym, "x2": round(pw_mm, 4), "y2": ym,
                "color_rgba": _color_to_rgba_hex(col, float(zl["alpha"])),
                "lw_pt": lw,
                "linestyle": ls if isinstance(ls, str) else "custom",
                "dash_pt": _linestyle_to_dash_pt(ls),
            })
    return out


def _emit_fill_item(
    poly_t: List[Tuple[float, float]],
    xa: AxisSpec,
    ya: AxisSpec,
    pw_mm: float,
    ph_mm: float,
    fcfg: Dict[str, Any],
    base_color: str,
    kind: Optional[str],
) -> Optional[Dict[str, Any]]:
    poly_norm = [_transformed_to_norm_pt(tx, ty, xa, ya) for tx, ty in poly_t]
    clipped = clip_polygon_unit(poly_norm)
    if len(clipped) < 3:
        return None
    pts_mm = [(nx * pw_mm, (1.0 - ny) * ph_mm) for nx, ny in clipped]
    ox, oy = min(p[0] for p in pts_mm), min(p[1] for p in pts_mm)

    if kind == "above":
        col = str(fcfg["color_above"]) if fcfg.get("color_above") else base_color
        alpha = float(fcfg["alpha_above"]) if fcfg.get("alpha_above") is not None else float(fcfg["alpha"])
        hatch = str(fcfg["hatch_above"]) if fcfg.get("hatch_above") is not None else str(fcfg.get("hatch", "none"))
    elif kind == "below":
        col = str(fcfg["color_below"]) if fcfg.get("color_below") else base_color
        alpha = float(fcfg["alpha_below"]) if fcfg.get("alpha_below") is not None else float(fcfg["alpha"])
        hatch = str(fcfg["hatch_below"]) if fcfg.get("hatch_below") is not None else str(fcfg.get("hatch", "none"))
    else:
        col = base_color
        alpha = float(fcfg["alpha"])
        hatch = str(fcfg.get("hatch", "none"))

    hatch_segs: List[List[float]] = []
    if hatch != "none":
        hatch_segs = build_hatch_segments(pts_mm, mode=hatch, spacing_mm=float(fcfg.get("hatch_spacing_mm", 1.8)))
    hatch_color = str(fcfg["hatch_color"]) if fcfg.get("hatch_color") else col
    border = bool(fcfg.get("border", False))
    border_color = str(fcfg["border_color"]) if fcfg.get("border_color") else col

    return {
        "ox": round(ox, 4),
        "oy": round(oy, 4),
        "points": [[round(p[0] - ox, 4), round(p[1] - oy, 4)] for p in pts_mm],
        "color_rgba": _color_to_rgba_hex(col, alpha),
        "hatch_segments": hatch_segs,
        "hatch_color": hatch_color,
        "hatch_lw_pt": float(fcfg.get("hatch_lw_pt", 0.45)),
        "border": border,
        "border_color": border_color,
        "border_lw_pt": float(fcfg.get("border_lw_pt", 0.6)),
    }


def _build_fills_payload(
    fills_cfg: List[Dict[str, Any]],
    series_list: List[SeriesData],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    pw_mm: float,
    ph_mm: float,
    extra_warnings: Optional[List[LintMessage]] = None,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for fcfg in fills_cfg:
        where = str(fcfg.get("where", "both"))
        needs_split = (where != "both") or any(
            fcfg.get(k) is not None
            for k in ("color_above", "color_below", "alpha_above", "alpha_below", "hatch_above", "hatch_below")
        )
        if not needs_split:
            try:
                poly_t, xa_name, ya_name, color, _, fill_msg = build_fill_polygon(
                    fcfg, series_list, x_axes=x_axes, y_axes=y_axes
                )
            except SystemExit:
                continue
            if fill_msg is not None and extra_warnings is not None:
                extra_warnings.append(LintMessage(fill_msg[0], "DATA", fill_msg[1]))
            if poly_t is None:
                continue
            item = _emit_fill_item(poly_t, x_axes[xa_name], y_axes[ya_name], pw_mm, ph_mm, fcfg, color, kind=None)
            if item is not None:
                out.append(item)
            continue

        try:
            sa = _resolve_series_ref(fcfg["series_a"], series_list)
        except SystemExit:
            continue
        xa = x_axes.get(sa.x_axis)
        ya = y_axes.get(sa.y_axis)
        if xa is None or ya is None:
            continue
        base_color = str(fcfg["color"]) if fcfg.get("color") else sa.color
        txs_a, tys_a = _series_transformed_xy(sa, xa, ya)
        if len(txs_a) < 2:
            if extra_warnings is not None:
                extra_warnings.append(LintMessage("WARN", "DATA", f"fill（{sa.name}）の有効点数が2点未満のためスキップしました。"))
            continue

        ftype = fcfg["type"]
        if ftype == "to_zero":
            if ya.scale == "log":
                t_base = ya.t_lo
                if extra_warnings is not None:
                    extra_warnings.append(LintMessage("INFO", "DATA", f"fill（{sa.name}）: 対数軸（{sa.y_axis}）のため to_zero の基準を下端 {ya.lo:g} に設定しました。"))
            else:
                t_base = 0.0
            xb, yb = txs_a, [t_base] * len(txs_a)
        elif ftype == "to_value":
            baseline = float(fcfg["baseline"])
            if not ya.in_domain(baseline):
                if extra_warnings is not None:
                    extra_warnings.append(LintMessage("WARN", "DATA", f"fill（{sa.name}）: 対数軸（{sa.y_axis}）で baseline={baseline:g} が非正値のためスキップしました。"))
                continue
            t_base = ya.transform(baseline)
            xb, yb = txs_a, [t_base] * len(txs_a)
        else:
            try:
                sb = _resolve_series_ref(fcfg["series_b"], series_list)
            except SystemExit:
                continue
            if sa.x_axis != sb.x_axis or sa.y_axis != sb.y_axis:
                if extra_warnings is not None:
                    extra_warnings.append(LintMessage("WARN", "DATA", f"fill（{sa.name} と {sb.name}）の割り当て軸が異なるためスキップしました。"))
                continue
            xb, yb = _series_transformed_xy(sb, xa, ya)
            if len(xb) < 2:
                continue

        for pinfo in split_fill_polygons(txs_a, tys_a, xb, yb, where=where):
            item = _emit_fill_item(pinfo["points"], xa, ya, pw_mm, ph_mm, fcfg, base_color, kind=pinfo["kind"])
            if item is not None:
                out.append(item)
    return out


def _build_vector_geometry(
    vec: VectorData,
    xa: AxisSpec,
    ya: AxisSpec,
    pw_mm: float,
    ph_mm: float,
    scale_override: Optional[float] = None,
) -> Tuple[Dict[str, Any], float, List[Tuple[Tuple[float, float], Tuple[float, float]]]]:
    vis: List[Tuple[float, float, float, float, float, str]] = []
    for i, (xv, yv, uv, vv) in enumerate(zip(vec.x, vec.y, vec.u, vec.v)):
        if not (xa.in_domain(xv) and ya.in_domain(yv)):
            continue
        nx, ny = xa.to_norm(xv), ya.to_norm(yv)
        if -1e-9 <= nx <= 1.0 + 1e-9 and -1e-9 <= ny <= 1.0 + 1e-9:
            col = vec.point_colors[i] if (vec.point_colors is not None and i < len(vec.point_colors)) else vec.color
            vis.append((nx * pw_mm, (1.0 - ny) * ph_mm, uv, vv, math.hypot(uv, vv), col))

    mags = sorted(item[4] for item in vis if item[4] > 0.0)
    if scale_override is not None:
        scale = scale_override
    elif vec.scale is not None:
        scale = vec.scale
    elif mags:
        p95 = mags[min(len(mags) - 1, int(0.95 * (len(mags) - 1)))]
        target_mm = max(2.8, min(pw_mm, ph_mm) / max(math.sqrt(len(vis)), 3.2) * 0.85)
        scale = target_mm / p95
    else:
        scale = 1.0

    sx_sign = -1.0 if xa.reversed else 1.0
    sy_sign = 1.0 if ya.reversed else -1.0
    shafts: List[List[float]] = []
    heads: List[List[List[float]]] = []
    by_color: Dict[str, Dict[str, Any]] = {}
    norm_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    use_var_color = vec.point_colors is not None

    for px, py, uv, vv, mag, col in vis:
        if mag <= 1e-15:
            continue
        length = mag * scale
        if vec.max_len_mm is not None and length > vec.max_len_mm:
            length = vec.max_len_mm
        dx = sx_sign * (uv / mag) * length
        dy = sy_sign * (vv / mag) * length
        if vec.anchor == "center":
            x1, y1, x2, y2 = px - 0.5 * dx, py - 0.5 * dy, px + 0.5 * dx, py + 0.5 * dy
        elif vec.anchor == "head":
            x1, y1, x2, y2 = px - dx, py - dy, px, py
        else:
            x1, y1, x2, y2 = px, py, px + dx, py + dy
        head_poly, sx, sy = _arrow_head_poly(x1, y1, x2, y2, vec.head_size_mm, vec.head_angle_deg)
        seg = [round(x1, 4), round(y1, 4), round(sx, 4), round(sy, 4)]
        if use_var_color:
            bucket = by_color.setdefault(col, {"shafts": [], "heads": []})
            bucket["shafts"].append(seg)
            if head_poly:
                bucket["heads"].append(head_poly)
        else:
            shafts.append(seg)
            if head_poly:
                heads.append(head_poly)
        norm_segs.append(((x1 / pw_mm, 1.0 - y1 / ph_mm), (x2 / pw_mm, 1.0 - y2 / ph_mm)))

    colored = [{"color": c, "shafts": d["shafts"], "heads": d["heads"]} for c, d in by_color.items()]
    return (
        {
            "color": vec.color,
            "line_width_pt": vec.line_width_pt,
            "shafts": shafts,
            "heads": heads,
            "colored": colored,
        },
        scale,
        norm_segs,
    )


def _resolve_legend_custom_pos(
    lg_cfg: Dict[str, Any],
    xa: AxisSpec,
    ya: AxisSpec,
    pw_mm: float,
    ph_mm: float,
    ctx_name: str,
    extra_warnings: List[LintMessage],
) -> Tuple[Optional[Tuple[float, float]], Optional[Tuple[float, float]]]:
    if lg_cfg.get("position") != "custom" or lg_cfg.get("at") is None:
        return None, None
    raw_x, raw_y = float(lg_cfg["at"][0]), float(lg_cfg["at"][1])
    coord = str(lg_cfg.get("coord", "axes"))
    if coord == "axes":
        nx, ny = raw_x, raw_y
    else:
        if not (xa.in_domain(raw_x) and ya.in_domain(raw_y)):
            extra_warnings.append(
                LintMessage("WARN", "LEGEND", f"{ctx_name}の任意座標 [{raw_x:g}, {raw_y:g}] が対数軸の定義域外のため凡例を非表示にしました。")
            )
            return None, None
        nx, ny = xa.to_norm(raw_x), ya.to_norm(raw_y)
    return (nx, ny), (nx * pw_mm, (1.0 - ny) * ph_mm)


def _build_legend_items(legend_series: List[SeriesData], metrics: Dict[str, float]) -> List[Dict[str, Any]]:
    sw, sh = metrics["sample_w_mm"], metrics["sample_h_mm"]
    cy = sh * 0.5
    items: List[Dict[str, Any]] = []
    for s in legend_series:
        if s.style == "boxes":
            bh = min(sh * 0.78, 2.6)
            by = cy - bh * 0.5
            hatch_segs: List[List[float]] = []
            if s.hatch != "none":
                poly = [(0.0, by), (sw, by), (sw, by + bh), (0.0, by + bh)]
                hatch_segs = build_hatch_segments(poly, mode=s.hatch, spacing_mm=max(0.9, s.hatch_spacing_mm * 0.65))
            items.append({
                "kind": "box",
                "label": s.label_markup,
                "color": s.color,
                "fill_rgba": _color_to_rgba_hex(s.color, s.fill_alpha),
                "has_border": bool(s.box_border),
                "border_color": str(s.box_border_color) if s.box_border_color else s.color,
                "box_y_mm": round(by, 4),
                "box_h_mm": round(bh, 4),
                "hatch_segments": hatch_segs,
                "line_width_pt": s.line_width_pt,
                "line_cap": "butt",
                "segments": [],
                "dots": [],
                "marker_kind": "",
                "marker_r_mm": 0.0,
                "marker_stroke_pt": s.marker_stroke_pt,
            })
            continue

        segs: List[List[float]] = []
        dots: List[List[float]] = []
        line_cap = "round"
        if s.style in ("lines", "linespoints", *_STEP_STYLES):
            segs, dots, _ = _dash_polyline([(0.0, cy), (sw, cy)], s.linestyle, s.line_width_pt)
            line_cap = "butt"
        items.append({
            "kind": "line",
            "label": s.label_markup,
            "color": s.color,
            "line_width_pt": s.line_width_pt,
            "line_cap": line_cap,
            "segments": segs,
            "dots": dots,
            "marker_kind": s.marker if s.style in ("points", "linespoints") else "",
            "marker_r_mm": round((s.marker_size_pt * _PT_TO_MM) * 0.5, 4),
            "marker_stroke_pt": s.marker_stroke_pt,
        })
    return items


def _collect_axis_bounds(
    series_list: List[SeriesData],
    colormaps: List[ColormapData],
    vectors: List[VectorData],
    axis_name: str,
    is_y: bool,
    scale: str,
) -> Optional[Tuple[float, float]]:
    vals: List[float] = []
    for s in series_list:
        if (s.y_axis if is_y else s.x_axis) != axis_name:
            continue
        if s.style == "boxes":
            rects = compute_box_rects(
                s.x, s.y,
                baseline=s.box_baseline,
                width=s.box_width,
                width_rel=s.box_width_rel,
                widths=s.box_widths,
            )
            for x0, x1, y_lo, y_hi in rects:
                pair = (y_lo, y_hi) if is_y else (x0, x1)
                vals.extend(v for v in pair if scale != "log" or v > 0.0)
            continue

        coords = s.y if is_y else s.x
        errs = s.y_err if is_y else s.x_err
        err_lo = s.y_err_low if is_y else s.x_err_low
        err_hi = s.y_err_high if is_y else s.x_err_high

        if err_lo is not None and err_hi is not None:
            for cv, lo_v, hi_v in zip(coords, err_lo, err_hi):
                for v in (cv, lo_v, hi_v):
                    if scale != "log" or v > 0.0:
                        vals.append(v)
        elif errs is not None:
            for cv, ev in zip(coords, errs):
                if scale == "log":
                    if cv - ev > 0.0:
                        vals.append(cv - ev)
                    elif cv > 0.0:
                        vals.append(cv)
                    if cv + ev > 0.0:
                        vals.append(cv + ev)
                else:
                    vals.extend((cv - ev, cv + ev))
        elif scale != "log":
            if coords:
                vals.append(min(coords))
                vals.append(max(coords))
        else:
            pos_min: Optional[float] = None
            pos_max: Optional[float] = None
            for cv in coords:
                if cv > 0.0:
                    if pos_min is None or cv < pos_min:
                        pos_min = cv
                    if pos_max is None or cv > pos_max:
                        pos_max = cv
            if pos_min is not None and pos_max is not None:
                vals.append(pos_min)
                vals.append(pos_max)

    for cm in colormaps:
        if (cm.y_axis if is_y else cm.x_axis) != axis_name:
            continue
        if scale == "log":
            centers = cm.y_centers if is_y else cm.x_centers
            vals.extend(c for c in centers if c > 0.0)
        else:
            edges = cm.y_edges if is_y else cm.x_edges
            vals.extend((edges[0], edges[-1]))

    for vec in vectors:
        if (vec.y_axis if is_y else vec.x_axis) != axis_name:
            continue
        coords = vec.y if is_y else vec.x
        vals.extend(cv for cv in coords if scale != "log" or cv > 0.0)

    return (min(vals), max(vals)) if vals else None


def _compute_x_axis(
    axis_name: str,
    ax_cfg: Dict[str, Any],
    data_series: List[SeriesData],
    colormaps: List[ColormapData],
    vectors: List[VectorData],
    func_cfgs: List[Dict[str, Any]],
    fallback_spec: Optional[AxisSpec],
    extra_warnings: List[LintMessage],
    math_mode: str = "latex",
) -> AxisSpec:
    vals: List[float] = []
    b = _collect_axis_bounds(data_series, colormaps, vectors, axis_name, is_y=False, scale=ax_cfg["scale"])
    if b is not None:
        vals.extend(b)
    for sc in func_cfgs:
        if sc["x_axis"] != axis_name or sc.get("x_range") is None:
            continue
        r0, r1 = float(sc["x_range"][0]), float(sc["x_range"][1])
        if ax_cfg["scale"] != "log" or r0 > 0.0:
            vals.append(r0)
        if ax_cfg["scale"] != "log" or r1 > 0.0:
            vals.append(r1)

    if vals:
        vmin, vmax = min(vals), max(vals)
    elif ax_cfg["lim"] is not None:
        vmin, vmax = float(ax_cfg["lim"][0]), float(ax_cfg["lim"][1])
    elif fallback_spec is not None:
        if ax_cfg["scale"] == "log" and (fallback_spec.lo <= 0.0 or fallback_spec.hi <= 0.0):
            raise SystemExit(
                f"エラー: {axis_name}軸（対数）にデータがなく主軸も非正値を含むため axes.{axis_name}.lim を指定してください。"
            )
        vmin, vmax = fallback_spec.lo, fallback_spec.hi
        extra_warnings.append(LintMessage("INFO", "DATA", f"{axis_name}軸にデータがないため主軸範囲（[{vmin:g}, {vmax:g}]）を参照しました。"))
    else:
        raise SystemExit(
            f"エラー: {axis_name}軸の範囲が決定できません。関数のみの図では x_range または axes.{axis_name}.lim を指定してください。"
        )
    spec = compute_axis(
        vmin, vmax, lim=ax_cfg["lim"], target_ticks=ax_cfg["ticks"],
        tick_step=ax_cfg["tick_step"], minor_ticks=ax_cfg["minor_ticks"],
        scale=ax_cfg["scale"], grid=ax_cfg["grid"], log_format=ax_cfg["log_format"],
        tick_values=ax_cfg.get("tick_values"), tick_labels=ax_cfg.get("tick_labels"),
        math_mode=math_mode, reverse=bool(ax_cfg.get("reverse", False)),
    )
    if ax_cfg.get("tick_values") is not None:
        t_tol = max(1e-12, (spec.t_hi - spec.t_lo) * 1e-9)
        dropped = sum(1 for v in ax_cfg["tick_values"] if not spec.in_domain(v) or spec.transform(v) < spec.t_lo - t_tol or spec.transform(v) > spec.t_hi + t_tol)
        if dropped > 0:
            extra_warnings.append(LintMessage("WARN", "TICKS", f"{axis_name}軸の tick_values のうち {dropped} 個が軸範囲外のため省略されました。"))
    return spec


def _compute_y_axis(
    axis_name: str,
    ax_cfg: Dict[str, Any],
    series_list: List[SeriesData],
    colormaps: List[ColormapData],
    vectors: List[VectorData],
    fallback_spec: Optional[AxisSpec],
    extra_warnings: List[LintMessage],
    math_mode: str = "latex",
) -> AxisSpec:
    b = _collect_axis_bounds(series_list, colormaps, vectors, axis_name, is_y=True, scale=ax_cfg["scale"])
    if b is not None:
        vmin, vmax = b
    elif ax_cfg["lim"] is not None:
        vmin, vmax = float(ax_cfg["lim"][0]), float(ax_cfg["lim"][1])
    elif fallback_spec is not None:
        if ax_cfg["scale"] == "log" and (fallback_spec.lo <= 0.0 or fallback_spec.hi <= 0.0):
            raise SystemExit(
                f"エラー: {axis_name}軸（対数）にデータがなく主軸も非正値を含むため axes.{axis_name}.lim を指定してください。"
            )
        vmin, vmax = fallback_spec.lo, fallback_spec.hi
        extra_warnings.append(LintMessage("INFO", "DATA", f"{axis_name}軸にデータがないため主軸範囲（[{vmin:g}, {vmax:g}]）を参照しました。"))
    else:
        raise SystemExit(f"エラー: {axis_name}軸に有効なデータがありません。")
    spec = compute_axis(
        vmin, vmax, lim=ax_cfg["lim"], target_ticks=ax_cfg["ticks"],
        tick_step=ax_cfg["tick_step"], minor_ticks=ax_cfg["minor_ticks"],
        scale=ax_cfg["scale"], grid=ax_cfg["grid"], log_format=ax_cfg["log_format"],
        tick_values=ax_cfg.get("tick_values"), tick_labels=ax_cfg.get("tick_labels"),
        math_mode=math_mode, reverse=bool(ax_cfg.get("reverse", False)),
    )
    if ax_cfg.get("tick_values") is not None:
        t_tol = max(1e-12, (spec.t_hi - spec.t_lo) * 1e-9)
        dropped = sum(1 for v in ax_cfg["tick_values"] if not spec.in_domain(v) or spec.transform(v) < spec.t_lo - t_tol or spec.transform(v) > spec.t_hi + t_tol)
        if dropped > 0:
            extra_warnings.append(LintMessage("WARN", "TICKS", f"{axis_name}軸の tick_values のうち {dropped} 個が軸範囲外のため省略されました。"))
    return spec


def _ticks_to_payload(
    spec: AxisSpec,
    span_mm: float,
    invert: bool,
    show_labels: bool = True,
) -> Tuple[List[Dict[str, Any]], List[float]]:
    eff_invert = invert ^ spec.reversed
    t_span = spec.t_hi - spec.t_lo
    majors = [
        {
            "pos_mm": round(((1.0 - (float(t["t_value"]) - spec.t_lo) / t_span) if eff_invert else (float(t["t_value"]) - spec.t_lo) / t_span) * span_mm, 4),
            "label": t["label"] if show_labels else "",
        }
        for t in spec.ticks
    ]
    minors = [
        round(((1.0 - (mtv - spec.t_lo) / t_span) if eff_invert else (mtv - spec.t_lo) / t_span) * span_mm, 4)
        for mtv in spec.minor_t_values
    ]
    return majors, minors


def _dedup_positions(vals: List[float], tol: float = 0.01) -> List[float]:
    out: List[float] = []
    for v in sorted(vals):
        if not out or abs(v - out[-1]) > tol:
            out.append(v)
    return out


def _point_to_mm(
    pt: List[float], coord: str, xa: AxisSpec, ya: AxisSpec, pw_mm: float, ph_mm: float
) -> Optional[Tuple[float, float]]:
    if coord == "axes":
        return pt[0] * pw_mm, (1.0 - pt[1]) * ph_mm
    if not (xa.in_domain(pt[0]) and ya.in_domain(pt[1])):
        return None
    return xa.to_norm(pt[0]) * pw_mm, (1.0 - ya.to_norm(pt[1])) * ph_mm


def _pick_connector_pairs(
    zrect: Tuple[float, float, float, float], irect: Tuple[float, float, float, float]
) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    zx0, zy0, zx1, zy1 = zrect
    ix0, iy0, ix1, iy1 = irect
    if ix0 >= zx1:
        return [((zx1, zy0), (ix0, iy0)), ((zx1, zy1), (ix0, iy1))]
    if ix1 <= zx0:
        return [((zx0, zy0), (ix1, iy0)), ((zx0, zy1), (ix1, iy1))]
    if iy1 <= zy0:
        return [((zx0, zy0), (ix0, iy1)), ((zx1, zy0), (ix1, iy1))]
    if iy0 >= zy1:
        return [((zx0, zy1), (ix0, iy0)), ((zx1, zy1), (ix1, iy0))]
    d1 = math.hypot(zx0 - ix0, zy1 - iy1) + math.hypot(zx1 - ix1, zy0 - iy0)
    d2 = math.hypot(zx0 - ix0, zy0 - iy0) + math.hypot(zx1 - ix1, zy1 - iy1)
    if d1 <= d2:
        return [((zx0, zy1), (ix0, iy1)), ((zx1, zy0), (ix1, iy0))]
    return [((zx0, zy0), (ix0, iy0)), ((zx1, zy1), (ix1, iy1))]


def _convert_pdf_to_eps(pdf_path: Path, eps_path: Path) -> Optional[str]:
    eps_path.parent.mkdir(parents=True, exist_ok=True)
    pdftops = shutil.which("pdftops")
    if pdftops:
        res = subprocess.run([pdftops, "-eps", str(pdf_path), str(eps_path)], capture_output=True, text=True)
        return None if res.returncode == 0 else f"pdftops による EPS 変換に失敗しました: {res.stderr.strip()}"
    gs = shutil.which("gs")
    if gs:
        res = subprocess.run(
            [gs, "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=eps2write", f"-sOutputFile={eps_path}", str(pdf_path)],
            capture_output=True, text=True,
        )
        return None if res.returncode == 0 else f"Ghostscript による EPS 変換に失敗しました: {res.stderr.strip()}"
    return (
        "EPS変換ツール（pdftops または gs）が見つからないため .eps 出力をスキップしました"
        "（Macなら 'brew install poppler' または 'brew install ghostscript' で導入できます）。"
    )


def _resolve_inset_series(icfg: Dict[str, Any], series_list: List[SeriesData]) -> List[SeriesData]:
    sel = icfg.get("series")
    if sel is None:
        return list(series_list)
    picked: List[SeriesData] = []
    for ref in sel:
        if isinstance(ref, int):
            if 0 <= ref < len(series_list):
                picked.append(series_list[ref])
            else:
                raise SystemExit(f"エラー: inset '{icfg['name']}' の系列インデックス {ref} が範囲外です。")
        else:
            name = str(ref)
            found = next((s for s in series_list if s.name == name), None)
            if found is None:
                raise SystemExit(f"エラー: inset '{icfg['name']}' の系列名 '{name}' が見つかりません。")
            picked.append(found)
    return picked


def _build_annotations_payload(
    annot_cfgs: List[Dict[str, Any]],
    theme: Dict[str, Any],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    pw_mm: float,
    ph_mm: float,
    math_mode: str,
    extra_warnings: List[LintMessage],
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, float]]]:
    payload: List[Dict[str, Any]] = []
    font_checks: List[Tuple[str, float]] = []
    default_col = str(theme["frame_color"])
    default_lw = float(theme["frame_stroke_pt"])
    default_size = float(theme.get("annot_size_pt", theme["font_size_pt"]))
    default_head = float(theme.get("vector_head_mm", 1.6))
    default_ang = float(theme.get("vector_head_angle_deg", 26.0))

    for i, ac in enumerate(annot_cfgs):
        xa, ya = x_axes[ac["x_axis"]], y_axes[ac["y_axis"]]
        col_hex = str(ac["color"]) if ac["color"] else default_col
        col_rgba = _color_to_rgba_hex(col_hex, float(ac["alpha"]))
        lw = float(ac["line_width_pt"]) if ac["line_width_pt"] is not None else default_lw
        atype, coord = ac["type"], ac["coord"]
        dash_pt = _linestyle_to_dash_pt(ac["linestyle"])
        ls_label = ac["linestyle"] if isinstance(ac["linestyle"], str) else "custom"

        if atype == "text":
            pt = _point_to_mm(ac["at"], coord, xa, ya, pw_mm, ph_mm)
            if pt is None:
                extra_warnings.append(LintMessage("WARN", "ANNOT", f"annotate[{i}]（text）の座標が対数軸の定義域外のためスキップしました。"))
                continue
            sz = float(ac["size_pt"]) if ac["size_pt"] is not None else default_size
            font_checks.append((f"注釈[{i}]", sz))
            payload.append({
                "type": "text", "clip": False,
                "x_mm": round(pt[0], 4), "y_mm": round(pt[1], 4),
                "text": convert_text_with_math(ac["text"], math_mode=math_mode),
                "size_pt": sz, "color_rgba": col_rgba,
                "align": ac["align"], "valign": ac["valign"],
                "rotate_deg": float(ac["rotate_deg"]), "tabular": bool(ac["tabular"]),
                "box": bool(ac["box"]),
                "box_fill": _resolve_fill_rgba(str(ac["box_fill"]), ac.get("box_fill_alpha"), fallback_alpha=1.0),
                "box_stroke": bool(ac["box_stroke"]), "box_pad_mm": float(ac["box_pad_mm"]),
            })
        elif atype in ("line", "arrow"):
            p1 = _point_to_mm(ac["from"], coord, xa, ya, pw_mm, ph_mm)
            p2 = _point_to_mm(ac["to"], coord, xa, ya, pw_mm, ph_mm)
            if p1 is None or p2 is None:
                extra_warnings.append(LintMessage("WARN", "ANNOT", f"annotate[{i}]（{atype}）の端点が対数軸の定義域外のためスキップしました。"))
                continue
            x1, y1 = p1
            x2, y2 = p2
            sx1, sy1, sx2, sy2 = x1, y1, x2, y2
            heads: List[List[List[float]]] = []
            if atype == "arrow":
                hm = float(ac["head_size_mm"]) if ac["head_size_mm"] is not None else default_head
                ha = float(ac["head_angle_deg"]) if ac["head_angle_deg"] is not None else default_ang
                hp, sx2, sy2 = _arrow_head_poly(x1, y1, x2, y2, hm, ha)
                if hp:
                    heads.append(hp)
                if ac["both_heads"]:
                    hp2, sx1, sy1 = _arrow_head_poly(x2, y2, x1, y1, hm, ha)
                    if hp2:
                        heads.append(hp2)
            payload.append({
                "type": atype, "clip": (coord == "data"),
                "x1": round(sx1, 4), "y1": round(sy1, 4),
                "x2": round(sx2, 4), "y2": round(sy2, 4),
                "color_rgba": col_rgba, "lw_pt": lw, "linestyle": ls_label, "dash_pt": dash_pt,
                "heads": heads,
            })
        else:  # rect
            p1 = _point_to_mm(ac["from"], coord, xa, ya, pw_mm, ph_mm)
            p2 = _point_to_mm(ac["to"], coord, xa, ya, pw_mm, ph_mm)
            if p1 is None or p2 is None:
                extra_warnings.append(LintMessage("WARN", "ANNOT", f"annotate[{i}]（rect）の座標が対数軸の定義域外のためスキップしました。"))
                continue
            ox, oy = min(p1[0], p2[0]), min(p1[1], p2[1])
            rw, rh = abs(p2[0] - p1[0]), abs(p2[1] - p1[1])
            fill_rgba = _color_to_rgba_hex(str(ac["fill"]), float(ac["fill_alpha"])) if ac["fill"] else ""
            payload.append({
                "type": "rect", "clip": (coord == "data"),
                "x_mm": round(ox, 4), "y_mm": round(oy, 4),
                "w_mm": round(rw, 4), "h_mm": round(rh, 4),
                "fill_rgba": fill_rgba, "stroke": bool(ac["stroke"]),
                "color_rgba": col_rgba, "lw_pt": lw, "linestyle": ls_label, "dash_pt": dash_pt,
            })

    return payload, font_checks


def _load_series_with_gaps(
    sc: Dict[str, Any],
    theme: Dict[str, Any],
    idx: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    table_cache: Optional[Dict[Any, Any]] = None,
) -> SeriesData:
    return load_series(sc, theme, idx, custom_cmaps=custom_cmaps, table_cache=table_cache)


def _load_vector_with_gaps(
    vc: Dict[str, Any],
    theme: Dict[str, Any],
    idx: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    table_cache: Optional[Dict[Any, Any]] = None,
) -> VectorData:
    return load_vector(vc, theme, idx, custom_cmaps=custom_cmaps, table_cache=table_cache)


def build_figure(
    cfg: Dict[str, Any],
    available_fonts: Optional[Set[str]] = None,
    quiet: bool = False,
    out_info: Optional[Dict[str, Any]] = None,
    run_lint: Optional[bool] = None,
) -> Tuple[List[Path], List[LintMessage]]:
    if shutil.which("typst") is None:
        raise SystemExit("エラー: typst コマンドが見つかりません。PATHを確認してください。")

    theme = dict(cfg["theme"])
    theme["margin"] = dict(theme["margin"])
    axes_cfg = cfg["axes"]
    legend_cfg = cfg["legend"]
    aspect_ratio: Optional[float] = cfg.get("aspect_ratio")
    isotropic = bool(cfg.get("isotropic", False))
    math_mode = str(theme.get("math_mode", "latex"))
    title_raw = str(cfg.get("title", ""))
    title_markup = convert_text_with_math(title_raw, math_mode=math_mode) if title_raw.strip() else ""
    extra_warnings: List[LintMessage] = []
    do_lint = bool(cfg.get("lint", False)) if run_lint is None else bool(run_lint)
    spines_cfg = cfg.get("spines") or {"left": True, "right": True, "top": True, "bottom": True}

    use_svg = os.environ.get("FELPLOT_NO_SVG", "") != "1"
    decimate = bool(cfg.get("decimate", True)) and os.environ.get("FELPLOT_NO_DECIMATE", "") != "1"
    table_cache: Dict[Any, Any] = {}

    x_show_tick_labels = bool(axes_cfg["x"].get("show_tick_labels", True))
    y_show_tick_labels = bool(axes_cfg["y"].get("show_tick_labels", True))
    x2_show_tick_labels = bool(axes_cfg["x2"].get("show_tick_labels", True))
    y2_show_tick_labels = bool(axes_cfg["y2"].get("show_tick_labels", True))

    fonts_set = available_fonts if available_fonts is not None else _query_typst_fonts()
    body_fonts, math_fonts, font_note = select_fonts(theme, fonts_set)
    theme["body_fonts"] = body_fonts
    theme["math_fonts"] = math_fonts
    if font_note:
        extra_warnings.append(LintMessage("INFO", "MATH", font_note))

    custom_cmaps = cfg.get("custom_colormaps")
    loaded: Dict[int, SeriesData] = {}
    func_entries: List[Tuple[int, Dict[str, Any]]] = []
    for i, sc in enumerate(cfg["series"]):
        if sc.get("func") is not None:
            func_entries.append((i, sc))
        else:
            loaded[i] = _load_series_with_gaps(sc, theme, i, custom_cmaps=custom_cmaps, table_cache=table_cache)
    data_only = [loaded[i] for i in sorted(loaded.keys())]
    func_cfgs = [sc for _, sc in func_entries]

    colormaps = [load_colormap(cc, theme, custom_cmaps=custom_cmaps) for cc in cfg.get("colormaps", [])]
    contour_cfgs = cfg.get("contours", [])
    contour_cms = [load_colormap(cc, theme, custom_cmaps=custom_cmaps) for cc in contour_cfgs]
    contour_entries = _build_contour_entries(contour_cfgs, contour_cms)
    all_cmaps_for_bounds = colormaps + contour_cms
    vectors = [
        _load_vector_with_gaps(vc, theme, i, custom_cmaps=custom_cmaps, table_cache=table_cache)
        for i, vc in enumerate(cfg.get("vectors", []))
    ]

    x_axes: Dict[str, AxisSpec] = {}
    y_axes: Dict[str, AxisSpec] = {}
    x_axes["x"] = _compute_x_axis("x", axes_cfg["x"], data_only, all_cmaps_for_bounds, vectors, func_cfgs, None, extra_warnings, math_mode=math_mode)
    x2_enabled = bool(axes_cfg["x2"]["enabled"])
    y2_enabled = bool(axes_cfg["y2"]["enabled"])
    if x2_enabled:
        x_axes["x2"] = _compute_x_axis("x2", axes_cfg["x2"], data_only, all_cmaps_for_bounds, vectors, func_cfgs, x_axes["x"], extra_warnings, math_mode=math_mode)

    for i, sc in func_entries:
        xa = x_axes[sc["x_axis"]]
        xr = sc["x_range"] if sc.get("x_range") is not None else (xa.lo, xa.hi)
        loaded[i] = load_function_series(sc, theme, i, x_range=xr, x_scale=xa.scale)
    series_list = [loaded[i] for i in range(len(cfg["series"]))]

    y_axes["y"] = _compute_y_axis("y", axes_cfg["y"], series_list, all_cmaps_for_bounds, vectors, None, extra_warnings, math_mode=math_mode)
    if y2_enabled:
        y_axes["y2"] = _compute_y_axis("y2", axes_cfg["y2"], series_list, all_cmaps_for_bounds, vectors, y_axes["y"], extra_warnings, math_mode=math_mode)

    if isotropic:
        if x_axes["x"].scale != "linear" or y_axes["y"].scale != "linear":
            raise SystemExit("エラー: isotropic = true は線形軸（x / y）でのみ使用できます。")
        dx_span = max(x_axes["x"].hi - x_axes["x"].lo, 1e-15)
        dy_span = max(y_axes["y"].hi - y_axes["y"].lo, 1e-15)
        eff_ratio: Optional[float] = dy_span / dx_span
    else:
        eff_ratio = aspect_ratio

    if do_lint:
        unknown_cmds: List[str] = []
        texts_to_check: List[str] = [title_raw]
        for k in ("x", "y", "x2", "y2"):
            if axes_cfg[k]["enabled"]:
                texts_to_check.append(axes_cfg[k]["label"])
        texts_to_check.extend(s.label for s in series_list)
        texts_to_check.extend(v.label for v in vectors)
        texts_to_check.extend(cm.colorbar_label for cm in colormaps)
        texts_to_check.extend(cm.colorbar_label for cm in contour_cms)
        texts_to_check.extend(ac["text"] for ac in cfg.get("annotations", []) if ac["type"] == "text")
        for ic in cfg.get("insets", []):
            for k in ("x", "y"):
                iac = ic["axes"][k]
                texts_to_check.append(iac["label"])
                if iac.get("tick_labels"):
                    texts_to_check.extend(iac["tick_labels"])
            texts_to_check.extend(str(sc.get("label", "")) for sc in ic.get("own_series", []))
            texts_to_check.extend(ac["text"] for ac in ic.get("own_annotations", []) if ac["type"] == "text")
            texts_to_check.extend(str(cc.get("colorbar_label", "")) for cc in ic.get("own_contours", []))
        for txt in texts_to_check:
            for c in find_unknown_latex_commands(txt, math_mode=math_mode):
                if c not in unknown_cmds:
                    unknown_cmds.append(c)
        if unknown_cmds:
            extra_warnings.append(
                LintMessage("WARN", "MATH", f"未対応のLaTeXコマンドが含まれています: {', '.join(unknown_cmds)}（math_mode = \"typst\" で直書き可）。")
            )

    labels_markup: Dict[str, str] = {}
    unit_status: Dict[str, bool] = {}
    for k in ("x", "y", "x2", "y2"):
        if k in ("x2", "y2") and not axes_cfg[k]["enabled"]:
            continue
        lbl_m, has_u = format_axis_label(axes_cfg[k]["label"], axes_cfg[k]["unit"], axes_cfg[k]["show_unit"], math_mode=math_mode)
        labels_markup[k] = lbl_m
        unit_status[k] = has_u

    # カラーバー仕様計算（right / bottom）
    font_mm = float(theme["font_size_pt"]) * _PT_TO_MM
    tick_mm = float(theme["tick_size_pt"]) * _PT_TO_MM
    cb_w_mm = float(theme["colorbar_width_mm"])
    cb_gap_mm = float(theme["colorbar_gap_mm"])

    right_cbs: List[Dict[str, Any]] = []
    bottom_cbs: List[Dict[str, Any]] = []
    colorbar_infos: List[Tuple[str, AxisSpec, bool]] = []
    for cm in colormaps:
        if not cm.colorbar:
            continue
        cb_scale = "log" if cm.norm == "log" else "linear"
        cb_axis = compute_axis(
            cm.vmin, cm.vmax, lim=[cm.vmin, cm.vmax],
            target_ticks=cm.colorbar_ticks, tick_step=cm.colorbar_tick_step,
            minor_ticks=False, scale=cb_scale,
            tick_values=cm.colorbar_tick_values,
            tick_labels=cm.colorbar_tick_labels,
            math_mode=math_mode,
        )
        cb_lbl, cb_has_u = format_axis_label(cm.colorbar_label, cm.colorbar_unit, True, math_mode=math_mode)
        cb_tick_w = max((estimate_text_width_mm(t["label"], float(theme["tick_size_pt"])) for t in cb_axis.ticks), default=4.5)
        if cm.colorbar_position == "bottom":
            cb_tf = 1.70 if cm.norm == "log" else 1.45
            cb_tick_h = tick_mm * cb_tf
            cb_lbl_band = (font_mm * (2.0 if "frac(" in cb_lbl else 1.55)) if cb_lbl else 0.0
            bottom_cbs.append({
                "cm": cm, "axis": cb_axis, "label": cb_lbl,
                "tick_w_mm": max(cb_tick_w, 4.0),
                "tick_h_mm": cb_tick_h,
                "label_band_mm": cb_lbl_band,
            })
        else:
            cb_lbl_band = (font_mm * 1.9) if cb_lbl else 0.0
            right_cbs.append({
                "cm": cm, "axis": cb_axis, "label": cb_lbl,
                "tick_w_mm": max(cb_tick_w, 4.0),
                "label_band_mm": cb_lbl_band,
            })
        colorbar_infos.append((cm.name, cb_axis, cb_has_u))

    for cent in contour_entries:
        cspec = _build_contour_colorbar_spec(cent, theme, math_mode)
        if cspec is None:
            continue
        if cspec["cm"].colorbar_position == "bottom":
            bottom_cbs.append(cspec)
        else:
            right_cbs.append(cspec)
        colorbar_infos.append((cspec["cm"].name, cspec["axis"], cspec["has_u"]))

    x_tick_pad_mm = (float(axes_cfg["x"]["tick_pad_mm"]) if axes_cfg["x"].get("tick_pad_mm") is not None else float(theme["xtick_pad_mm"])) if x_show_tick_labels else 0.0
    x2_tick_pad_mm = (float(axes_cfg["x2"]["tick_pad_mm"]) if axes_cfg["x2"].get("tick_pad_mm") is not None else float(theme["xtick_pad_mm"])) if x2_show_tick_labels else 0.0
    y_tick_pad_mm = (float(axes_cfg["y"]["tick_pad_mm"]) if axes_cfg["y"].get("tick_pad_mm") is not None else float(theme["ytick_pad_mm"])) if y_show_tick_labels else 0.0
    y2_tick_pad_mm = (float(axes_cfg["y2"]["tick_pad_mm"]) if axes_cfg["y2"].get("tick_pad_mm") is not None else float(theme["ytick_pad_mm"])) if y2_show_tick_labels else 0.0
    xlabel_gap_mm = float(theme["xlabel_gap_mm"])
    ylabel_gap_mm = float(theme["ylabel_gap_mm"])

    ylabel_band_mm = (font_mm * 1.9) if labels_markup["y"] else 0.0
    if y_show_tick_labels:
        max_ytick_w = max((estimate_text_width_mm(t["label"], float(theme["tick_size_pt"])) for t in y_axes["y"].ticks), default=5.0)
        ytick_box_w_mm = max(max_ytick_w, 4.5)
        left_for_y = y_tick_pad_mm + ytick_box_w_mm + (ylabel_gap_mm + ylabel_band_mm if labels_markup["y"] else 0.0) + 0.8
    else:
        max_ytick_w = 0.0
        ytick_box_w_mm = 0.0
        left_for_y = (ylabel_gap_mm + ylabel_band_mm if labels_markup["y"] else 0.0) + 0.8

    max_xtick_w = max((estimate_text_width_mm(t["label"], float(theme["tick_size_pt"])) for t in x_axes["x"].ticks), default=4.5) if x_show_tick_labels else 0.0
    first_xtick_overflow = 0.0
    if x_show_tick_labels and x_axes["x"].ticks:
        first_tk = min(x_axes["x"].ticks, key=lambda tk: x_axes["x"].to_norm(float(tk["value"])))
        first_w = estimate_text_width_mm(first_tk["label"], float(theme["tick_size_pt"]))
        nx_first = x_axes["x"].to_norm(float(first_tk["value"]))
        pw_est = max(10.0, float(theme["width_mm"]) - left_for_y - float(theme["margin"]["right_mm"]))
        first_xtick_overflow = max(0.0, first_w * 0.5 - nx_first * pw_est) + 0.8
    theme["margin"]["left_mm"] = max(float(theme["margin"]["left_mm"]), round(max(left_for_y, first_xtick_overflow), 2))

    if x_show_tick_labels:
        x_tick_factor = 1.70 if (x_axes["x"].scale == "log" and axes_cfg["x"]["log_format"] == "power") else 1.45
        xlabel_dy_mm = x_tick_pad_mm + tick_mm * x_tick_factor + (xlabel_gap_mm if labels_markup["x"] else 0.0)
    else:
        xlabel_dy_mm = xlabel_gap_mm if labels_markup["x"] else 0.0
    xlabel_band_mm = font_mm * (2.0 if "frac(" in labels_markup["x"] else 1.55) if labels_markup["x"] else 0.0
    cb_bottom_total_mm = sum(
        cb_gap_mm + cb_w_mm + 1.4 + s["tick_h_mm"] + (0.8 + s["label_band_mm"] if s["label"] else 0.0) + 0.6
        for s in bottom_cbs
    )
    theme["margin"]["bottom_mm"] = max(
        float(theme["margin"]["bottom_mm"]),
        round(xlabel_dy_mm + xlabel_band_mm + cb_bottom_total_mm + 0.8, 2),
    )

    y2_tick_w_mm = 0.0
    y2_label_band_mm = 0.0
    y2_total_mm = 0.0
    if y2_enabled:
        y2_label_band_mm = (font_mm * 1.9) if labels_markup.get("y2", "") else 0.0
        if y2_show_tick_labels:
            y2_tick_w_mm = max((estimate_text_width_mm(t["label"], float(theme["tick_size_pt"])) for t in y_axes["y2"].ticks), default=4.5)
            y2_total_mm = y2_tick_pad_mm + max(y2_tick_w_mm, 4.5) + (ylabel_gap_mm + y2_label_band_mm if labels_markup.get("y2", "") else 0.0) + 0.8
        else:
            y2_tick_w_mm = 0.0
            y2_total_mm = (ylabel_gap_mm + y2_label_band_mm if labels_markup.get("y2", "") else 0.0) + 0.8
    cb_right_total_mm = sum(cb_gap_mm + cb_w_mm + 1.4 + s["tick_w_mm"] + s["label_band_mm"] + 0.6 for s in right_cbs)
    if y2_enabled or right_cbs:
        theme["margin"]["right_mm"] = max(float(theme["margin"]["right_mm"]), round(y2_total_mm + cb_right_total_mm + 0.8, 2))

    x2_label_band_mm = x2_tick_area_mm = x2_band_mm = 0.0
    if x2_enabled:
        if x2_show_tick_labels:
            x2_factor = 1.70 if (x_axes["x2"].scale == "log" and axes_cfg["x2"]["log_format"] == "power") else 1.45
            x2_tick_area_mm = x2_tick_pad_mm + tick_mm * x2_factor
        else:
            x2_tick_area_mm = 0.0
        x2_label_band_mm = font_mm * (2.0 if "frac(" in labels_markup.get("x2", "") else 1.55) if labels_markup.get("x2", "") else 0.0
        x2_band_mm = x2_tick_area_mm + (xlabel_gap_mm + x2_label_band_mm if labels_markup.get("x2", "") else 0.0)

    title_band_mm = (float(theme["title_size_pt"]) * _PT_TO_MM * 1.55 + 1.4) if title_markup else 0.0
    mt_base = max(float(theme["margin"]["top_mm"]), round(x2_band_mm + 1.2, 2))
    mt = mt_base + title_band_mm

    theme["x_tick_pad_mm"] = round(x_tick_pad_mm, 3)
    theme["x2_tick_pad_mm"] = round(x2_tick_pad_mm, 3)
    theme["y_tick_pad_mm"] = round(y_tick_pad_mm, 3)
    theme["y2_tick_pad_mm"] = round(y2_tick_pad_mm, 3)
    theme["xlabel_gap_mm"] = round(xlabel_gap_mm, 3)
    theme["ylabel_gap_mm"] = round(ylabel_gap_mm, 3)
    theme["ytick_box_w_mm"] = round(ytick_box_w_mm, 3)
    theme["xtick_box_w_mm"] = round(max(24.0, max_xtick_w + 4.0) if x_show_tick_labels else 0.0, 3)
    theme["ylabel_band_mm"] = round(ylabel_band_mm, 3)
    theme["y2_tick_w_mm"] = round(max(y2_tick_w_mm, 4.5) if (y2_enabled and y2_show_tick_labels) else 0.0, 3)
    theme["y2_label_band_mm"] = round(y2_label_band_mm, 3)
    theme["y2_total_mm"] = round(y2_total_mm, 3)
    theme["xlabel_dy_mm"] = round(xlabel_dy_mm, 3)
    theme["x2_tick_area_mm"] = round(x2_tick_area_mm, 3)
    theme["x2_label_band_mm"] = round(x2_label_band_mm, 3)
    theme["x2_band_mm"] = round(x2_band_mm, 3)
    theme["title_band_mm"] = round(title_band_mm, 3)

    w_mm = float(theme["width_mm"])
    ml = float(theme["margin"]["left_mm"])
    mr = float(theme["margin"]["right_mm"])
    mb = float(theme["margin"]["bottom_mm"])
    pw_mm = w_mm - ml - mr

    if eff_ratio is not None:
        ph_mm = pw_mm * eff_ratio
        h_mm = ph_mm + mt + mb
    else:
        h_mm = float(theme["height_mm"]) + title_band_mm
        ph_mm = h_mm - mt - mb

    if pw_mm <= 10.0 or ph_mm <= 10.0:
        raise SystemExit(f"エラー: 余白が大きすぎてプロット領域を確保できません（{pw_mm:.1f} × {ph_mm:.1f} mm）。")

    vectors_payload: List[Dict[str, Any]] = []
    vec_norm_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    vec_scales: List[float] = []
    for vec in vectors:
        vp, sc_val, nsegs = _build_vector_geometry(vec, x_axes[vec.x_axis], y_axes[vec.y_axis], pw_mm, ph_mm)
        vectors_payload.append(vp)
        vec_scales.append(sc_val)
        vec_norm_segs.extend(nsegs)

    legend_series = [s for s in series_list if s.label.strip()]
    legend_metrics = estimate_legend_box(legend_series, theme, legend_cfg)
    legend_items = _build_legend_items(legend_series, legend_metrics)
    custom_leg_norm, custom_leg_mm = _resolve_legend_custom_pos(
        legend_cfg, x_axes["x"], y_axes["y"], pw_mm, ph_mm, "メイン凡例", extra_warnings
    )
    final_leg_pos, legend_msg = choose_legend_position(
        legend_cfg=legend_cfg, legend_metrics=legend_metrics, has_items=bool(legend_items),
        pw_mm=pw_mm, ph_mm=ph_mm, series_list=series_list, x_axes=x_axes, y_axes=y_axes,
        extra_segments_norm=vec_norm_segs or None, custom_at_norm=custom_leg_norm, check_overlap=do_lint,
    )

    extra_mt_leg = 0.0
    extra_mb_leg = 0.0
    if final_leg_pos == "outside-top":
        extra_mt_leg = legend_metrics["box_h_mm"] + 2.2
        mt += extra_mt_leg
        if eff_ratio is not None:
            h_mm = ph_mm + mt + mb
        else:
            ph_mm = h_mm - mt - mb
    elif final_leg_pos == "outside-bottom":
        extra_mb_leg = legend_metrics["box_h_mm"] + 2.2
        mb += extra_mb_leg
        if eff_ratio is not None:
            h_mm = ph_mm + mt + mb
        else:
            ph_mm = h_mm - mt - mb

    theme["height_mm"] = round(h_mm, 4)
    theme["margin"]["top_mm"] = round(mt, 4)
    theme["margin"]["bottom_mm"] = round(mb, 4)
    if pw_mm <= 10.0 or ph_mm <= 10.0:
        raise SystemExit(f"エラー: 余白が大きすぎてプロット領域を確保できません（{pw_mm:.1f} × {ph_mm:.1f} mm）。")

    if final_leg_pos in ("outside-top", "outside-bottom") and eff_ratio is None and vectors:
        vectors_payload = []
        vec_scales = []
        for vec in vectors:
            vp, sc_val, _ = _build_vector_geometry(vec, x_axes[vec.x_axis], y_axes[vec.y_axis], pw_mm, ph_mm)
            vectors_payload.append(vp)
            vec_scales.append(sc_val)

    vec_refs_payload: List[Dict[str, Any]] = []
    ref_corner = "lower-right" if final_leg_pos == "upper-right" else "upper-right"
    if final_leg_pos == ref_corner:
        ref_corner = "upper-left"
    for vec, sc_val in zip(vectors, vec_scales):
        if vec.ref_value is None:
            continue
        rlen_mm = vec.ref_value * sc_val
        if rlen_mm > pw_mm * 0.45:
            extra_warnings.append(LintMessage("WARN", "VECTOR", f"ベクトル場 '{vec.name}' の参照矢印（{rlen_mm:.1f} mm）が枠幅に対して大きすぎます。scale または ref_value を調整してください。"))
        lbl_raw = vec.ref_label or (f"{vec.ref_value:g} {vec.ref_unit}".strip())
        hp, sx, _ = _arrow_head_poly(0.0, 0.0, rlen_mm, 0.0, vec.head_size_mm, vec.head_angle_deg)
        vec_refs_payload.append({
            "corner": ref_corner, "color": vec.color, "line_width_pt": vec.line_width_pt,
            "len_mm": round(rlen_mm, 4), "shaft_end_mm": round(sx, 4), "head": hp,
            "label": convert_text_with_math(lbl_raw, math_mode=math_mode),
        })

    fills_payload = _build_fills_payload(cfg.get("fills", []), series_list, x_axes, y_axes, pw_mm, ph_mm, extra_warnings)
    zero_lines_payload = _build_zero_lines_payload(axes_cfg, x_axes, y_axes, theme, pw_mm, ph_mm, extra_warnings)
    annotations_payload, annot_font_checks = _build_annotations_payload(
        cfg.get("annotations", []), theme, x_axes, y_axes, pw_mm, ph_mm, math_mode, extra_warnings
    )

    xticks_p, xminor_p = _ticks_to_payload(x_axes["x"], pw_mm, invert=False, show_labels=x_show_tick_labels)
    yticks_p, yminor_p = _ticks_to_payload(y_axes["y"], ph_mm, invert=True, show_labels=y_show_tick_labels)
    x2ticks_p, x2minor_p = _ticks_to_payload(x_axes["x2"], pw_mm, invert=False, show_labels=x2_show_tick_labels) if x2_enabled else ([], [])
    y2ticks_p, y2minor_p = _ticks_to_payload(y_axes["y2"], ph_mm, invert=True, show_labels=y2_show_tick_labels) if y2_enabled else ([], [])

    gx_major: List[float] = []
    gx_minor: List[float] = []
    gy_major: List[float] = []
    gy_minor: List[float] = []
    for spec, maj_p, min_p in ((x_axes["x"], xticks_p, xminor_p), (x_axes.get("x2"), x2ticks_p, x2minor_p)):
        if spec is None:
            continue
        if spec.grid in ("major", "both"):
            gx_major.extend(t["pos_mm"] for t in maj_p)
        if spec.grid == "both":
            gx_minor.extend(min_p)
    for spec, maj_p, min_p in ((y_axes["y"], yticks_p, yminor_p), (y_axes.get("y2"), y2ticks_p, y2minor_p)):
        if spec is None:
            continue
        if spec.grid in ("major", "both"):
            gy_major.extend(t["pos_mm"] for t in maj_p)
        if spec.grid == "both":
            gy_minor.extend(min_p)

    template_text = importlib.resources.files("felplot").joinpath("templates", "plot.typ").read_text(encoding="utf-8")
    outputs: List[Path] = list(cfg.get("outputs", [cfg["output"]]))
    written_paths: List[Path] = []
    pdf_source: Optional[Path] = None
    png_dpi = int(theme.get("png_dpi", 300))
    inset_font_checks: List[Tuple[str, float]] = []
    inset_unit_status: List[Tuple[str, bool]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # Series layer (SVG fast path or legacy JSON fallback)
        main_series_svg = ""
        if use_svg:
            s_svg_text = build_series_svg(
                series_list, x_axes, y_axes, pw_mm, ph_mm,
                decimate=decimate, dedup_markers=decimate, clip_id="msc",
            )
            if s_svg_text:
                main_series_svg = "main_series.svg"
                (tmp / main_series_svg).write_text(s_svg_text, encoding="utf-8")
            series_payload: List[Dict[str, Any]] = []
        else:
            series_payload = [_build_series_geometry(s, x_axes[s.x_axis], y_axes[s.y_axis], pw_mm, ph_mm) for s in series_list]

        colormaps_payload: List[Dict[str, Any]] = []
        for idx, cm in enumerate(colormaps):
            fname = f"cmap_{idx}.png"
            rect = render_colormap_png(cm, x_axes[cm.x_axis], y_axes[cm.y_axis], pw_mm, ph_mm, tmp / fname)
            if rect is not None:
                colormaps_payload.append({"path": fname, **rect})

        contour_cmaps_p, contour_lines_raw, contour_labels_p = _build_contours_geometry(
            contour_entries, x_axes, y_axes, pw_mm, ph_mm, theme, tmp, "main", annot_font_checks,
            use_svg=use_svg, decimate=decimate,
        )
        main_contour_svg = ""
        if use_svg:
            c_svg_text = build_contours_svg(contour_lines_raw, pw_mm, ph_mm, clip_id="mcc")
            if c_svg_text:
                main_contour_svg = "main_contours.svg"
                (tmp / main_contour_svg).write_text(c_svg_text, encoding="utf-8")
            contour_lines_p: List[Dict[str, Any]] = []
        else:
            contour_lines_p = contour_lines_raw
        colormaps_payload = contour_cmaps_p + colormaps_payload
        annotations_payload = annotations_payload + contour_labels_p

        colorbars_payload: List[Dict[str, Any]] = []
        cb_cursor_x = ml + pw_mm + y2_total_mm
        for idx, cbs in enumerate(right_cbs):
            cm = cbs["cm"]
            fname = f"cbar_r_{idx}.png"
            cb_stops = cbs.get("cb_stops", cm.stops)
            cb_vmin = float(cbs.get("cb_vmin", cm.vmin))
            cb_vmax = float(cbs.get("cb_vmax", cm.vmax))
            cb_norm = str(cbs.get("cb_norm", cm.norm))
            render_colorbar_png(tmp / fname, cm.cmap, cb_vmin, cb_vmax, cb_norm, stops=cb_stops, orientation="vertical")
            if "tick_fracs" in cbs:
                cb_ticks = [
                    {"pos_mm": round((1.0 - max(0.0, min(1.0, float(tf["frac"])))) * ph_mm, 4), "label": tf["label"]}
                    for tf in cbs["tick_fracs"]
                ]
            else:
                cb_axis: AxisSpec = cbs["axis"]
                cb_ticks = [
                    {"pos_mm": round((1.0 - max(0.0, min(1.0, map_value_to_t(float(t["value"]), cb_vmin, cb_vmax, cb_norm)))) * ph_mm, 4), "label": t["label"]}
                    for t in cb_axis.ticks
                ]
            colorbars_payload.append({
                "orientation": "vertical",
                "path": fname,
                "x_mm": round(cb_cursor_x + cb_gap_mm, 4),
                "y_mm": round(mt, 4),
                "w_mm": round(cb_w_mm, 4),
                "h_mm": round(ph_mm, 4),
                "tick_w_mm": round(cbs["tick_w_mm"], 4),
                "tick_h_mm": 0.0,
                "label": cbs["label"],
                "label_band_mm": round(cbs["label_band_mm"], 4),
                "ticks": cb_ticks,
            })
            cb_cursor_x += cb_gap_mm + cb_w_mm + 1.4 + cbs["tick_w_mm"] + cbs["label_band_mm"] + 0.6

        cb_cursor_y = mt + ph_mm + xlabel_dy_mm + xlabel_band_mm + 0.6
        for idx, cbs in enumerate(bottom_cbs):
            cm = cbs["cm"]
            fname = f"cbar_b_{idx}.png"
            cb_stops = cbs.get("cb_stops", cm.stops)
            cb_vmin = float(cbs.get("cb_vmin", cm.vmin))
            cb_vmax = float(cbs.get("cb_vmax", cm.vmax))
            cb_norm = str(cbs.get("cb_norm", cm.norm))
            render_colorbar_png(
                tmp / fname, cm.cmap, cb_vmin, cb_vmax, cb_norm,
                height_px=4, width_px=256, stops=cb_stops, orientation="horizontal",
            )
            if "tick_fracs" in cbs:
                cb_ticks = [
                    {"pos_mm": round(max(0.0, min(1.0, float(tf["frac"]))) * pw_mm, 4), "label": tf["label"]}
                    for tf in cbs["tick_fracs"]
                ]
            else:
                cb_axis = cbs["axis"]
                cb_ticks = [
                    {"pos_mm": round(max(0.0, min(1.0, map_value_to_t(float(t["value"]), cb_vmin, cb_vmax, cb_norm))) * pw_mm, 4), "label": t["label"]}
                    for t in cb_axis.ticks
                ]
            colorbars_payload.append({
                "orientation": "horizontal",
                "path": fname,
                "x_mm": round(ml, 4),
                "y_mm": round(cb_cursor_y + cb_gap_mm, 4),
                "w_mm": round(pw_mm, 4),
                "h_mm": round(cb_w_mm, 4),
                "tick_w_mm": round(max(20.0, cbs["tick_w_mm"] + 4.0), 4),
                "tick_h_mm": round(cbs["tick_h_mm"], 4),
                "label": cbs["label"],
                "label_band_mm": round(cbs["label_band_mm"], 4),
                "ticks": cb_ticks,
            })
            cb_cursor_y += cb_gap_mm + cb_w_mm + 1.4 + cbs["tick_h_mm"] + (0.8 + cbs["label_band_mm"] if cbs["label"] else 0.0) + 0.6

        # インセット構築
        insets_payload: List[Dict[str, Any]] = []
        for idx, ic in enumerate(cfg.get("insets", [])):
            ix_cfg = ic["axes"]["x"]
            iy_cfg = ic["axes"]["y"]
            iw = ic["size"][0] * pw_mm if ic["size_unit"] == "axes" else ic["size"][0]
            ih = ic["size"][1] * ph_mm if ic["size_unit"] == "axes" else ic["size"][1]
            anc_pt = _point_to_mm(ic["position"], ic["position_coord"], x_axes["x"], y_axes["y"], pw_mm, ph_mm)
            if anc_pt is None:
                extra_warnings.append(LintMessage("WARN", "INSET", f"inset '{ic['name']}' の配置座標が対数軸の定義域外のためスキップしました。"))
                continue
            ix0 = anc_pt[0] - iw if ic["anchor"].endswith("right") else anc_pt[0]
            iy0 = anc_pt[1] if ic["anchor"].startswith("top") else anc_pt[1] - ih

            i_xscale = ix_cfg["scale"] if ic["xscale_explicit"] else x_axes["x"].scale
            i_yscale = iy_cfg["scale"] if ic["yscale_explicit"] else y_axes["y"].scale
            i_xlogfmt = ix_cfg["log_format"] if ic["xlog_format_explicit"] else axes_cfg["x"]["log_format"]
            i_ylogfmt = iy_cfg["log_format"] if ic["ylog_format_explicit"] else axes_cfg["y"]["log_format"]

            if i_xscale == "log" and ix_cfg.get("tick_values") and any(v <= 0.0 for v in ix_cfg["tick_values"]):
                raise SystemExit(f"エラー: 対数インセット '{ic['name']}' の x 目盛はすべて正の値で指定してください。")
            if i_yscale == "log" and iy_cfg.get("tick_values") and any(v <= 0.0 for v in iy_cfg["tick_values"]):
                raise SystemExit(f"エラー: 対数インセット '{ic['name']}' の y 目盛はすべて正の値で指定してください。")

            if ic["share_parent"]:
                sub_series = _resolve_inset_series(ic, series_list)
                sub_cmaps = colormaps
                sub_contour_cms = contour_cms
                sub_contour_entries = contour_entries
                sub_vecs = vectors
                sub_vec_scales: List[Optional[float]] = [s for s in vec_scales]
                sub_fills_cfg = cfg.get("fills", [])
                ibx = _collect_axis_bounds(sub_series, sub_cmaps + sub_contour_cms, sub_vecs, "x", False, i_xscale)
                if ix_cfg["lim"] is None and ibx is None:
                    extra_warnings.append(LintMessage("WARN", "INSET", f"inset '{ic['name']}' の x 範囲が決定できません（lim を指定してください）。"))
                    continue
                ix_lo, ix_hi = (ix_cfg["lim"][0], ix_cfg["lim"][1]) if ix_cfg["lim"] else ibx  # type: ignore[misc]
                ix_ax = compute_axis(
                    ix_lo, ix_hi, lim=ix_cfg["lim"], target_ticks=ix_cfg["ticks"], tick_step=ix_cfg["tick_step"],
                    minor_ticks=ix_cfg["minor_ticks"], scale=i_xscale, grid=ix_cfg["grid"], log_format=i_xlogfmt,
                    tick_values=ix_cfg.get("tick_values"), tick_labels=ix_cfg.get("tick_labels"),
                    math_mode=math_mode, reverse=bool(ix_cfg.get("reverse", False)),
                )
            else:
                i_loaded: Dict[int, SeriesData] = {}
                i_func_entries: List[Tuple[int, Dict[str, Any]]] = []
                for s_i, sc in enumerate(ic["own_series"]):
                    if sc.get("func") is not None:
                        i_func_entries.append((s_i, sc))
                    else:
                        i_loaded[s_i] = _load_series_with_gaps(
                            sc, theme, s_i, custom_cmaps=custom_cmaps, table_cache=table_cache
                        )
                i_data_only = [i_loaded[k] for k in sorted(i_loaded.keys())]
                sub_cmaps = [load_colormap(cc, theme, custom_cmaps=custom_cmaps) for cc in ic["own_colormaps"]]
                own_cc = ic.get("own_contours", [])
                sub_contour_cms = [load_colormap(cc, theme, custom_cmaps=custom_cmaps) for cc in own_cc]
                sub_contour_entries = _build_contour_entries(own_cc, sub_contour_cms)
                sub_vecs = [
                    _load_vector_with_gaps(vc, theme, v_i, custom_cmaps=custom_cmaps, table_cache=table_cache)
                    for v_i, vc in enumerate(ic["own_vectors"])
                ]
                sub_vec_scales = [None for _ in sub_vecs]
                sub_fills_cfg = ic["own_fills"]

                x_vals_cand: List[float] = []
                ibx = _collect_axis_bounds(i_data_only, sub_cmaps + sub_contour_cms, sub_vecs, "x", False, i_xscale)
                if ibx is not None:
                    x_vals_cand.extend(ibx)
                for _, sc in i_func_entries:
                    if sc.get("x_range") is not None:
                        x_vals_cand.extend(float(v) for v in sc["x_range"] if i_xscale != "log" or v > 0.0)
                if ix_cfg["lim"] is None and not x_vals_cand:
                    extra_warnings.append(LintMessage("WARN", "INSET", f"inset '{ic['name']}' の x 範囲が決定できません（lim を指定してください）。"))
                    continue
                ix_lo, ix_hi = (ix_cfg["lim"][0], ix_cfg["lim"][1]) if ix_cfg["lim"] else (min(x_vals_cand), max(x_vals_cand))
                ix_ax = compute_axis(
                    ix_lo, ix_hi, lim=ix_cfg["lim"], target_ticks=ix_cfg["ticks"], tick_step=ix_cfg["tick_step"],
                    minor_ticks=ix_cfg["minor_ticks"], scale=i_xscale, grid=ix_cfg["grid"], log_format=i_xlogfmt,
                    tick_values=ix_cfg.get("tick_values"), tick_labels=ix_cfg.get("tick_labels"),
                    math_mode=math_mode, reverse=bool(ix_cfg.get("reverse", False)),
                )
                for s_i, sc in i_func_entries:
                    xr = sc["x_range"] if sc.get("x_range") is not None else (ix_ax.lo, ix_ax.hi)
                    i_loaded[s_i] = load_function_series(sc, theme, s_i, x_range=xr, x_scale=ix_ax.scale)
                sub_series = [i_loaded[s_i] for s_i in range(len(ic["own_series"]))]

            iby = _collect_axis_bounds(sub_series, sub_cmaps + sub_contour_cms, sub_vecs, "y", True, i_yscale)
            if iy_cfg["lim"] is None and iby is None:
                extra_warnings.append(LintMessage("WARN", "INSET", f"inset '{ic['name']}' の y 範囲が決定できません（lim を指定してください）。"))
                continue
            iy_lo, iy_hi = (iy_cfg["lim"][0], iy_cfg["lim"][1]) if iy_cfg["lim"] else iby  # type: ignore[misc]
            iy_ax = compute_axis(
                iy_lo, iy_hi, lim=iy_cfg["lim"], target_ticks=iy_cfg["ticks"], tick_step=iy_cfg["tick_step"],
                minor_ticks=iy_cfg["minor_ticks"], scale=i_yscale, grid=iy_cfg["grid"], log_format=i_ylogfmt,
                tick_values=iy_cfg.get("tick_values"), tick_labels=iy_cfg.get("tick_labels"),
                math_mode=math_mode, reverse=bool(iy_cfg.get("reverse", False)),
            )

            ix_lbl_m, ix_has_u = format_axis_label(ix_cfg["label"], ix_cfg["unit"], ix_cfg["show_unit"], math_mode=math_mode)
            iy_lbl_m, iy_has_u = format_axis_label(iy_cfg["label"], iy_cfg["unit"], iy_cfg["show_unit"], math_mode=math_mode)
            if ic.get("check_units", False):
                inset_unit_status.append((f"inset '{ic['name']}' x", ix_has_u))
                inset_unit_status.append((f"inset '{ic['name']}' y", iy_has_u))

            itick_pt = float(ic["tick_size_pt"]) if ic["tick_size_pt"] is not None else round(float(theme["tick_size_pt"]) * float(ic["font_scale"]), 2)
            ilabel_pt = float(ic["label_size_pt"]) if ic["label_size_pt"] is not None else round(float(theme["font_size_pt"]) * float(ic["font_scale"]), 2)
            ileg_pt = float(ic["legend_size_pt"]) if ic["legend_size_pt"] is not None else round(float(theme["legend_size_pt"]) * float(ic["font_scale"]), 2)
            inset_font_checks.append((f"インセット'{ic['name']}'目盛", itick_pt))
            if ix_lbl_m or iy_lbl_m:
                inset_font_checks.append((f"インセット'{ic['name']}'ラベル", ilabel_pt))

            i_cmaps: List[Dict[str, Any]] = []
            for k, cm in enumerate(sub_cmaps):
                if cm.x_axis == "x" and cm.y_axis == "y":
                    iname = f"inset_{idx}_cmap_{k}.png"
                    irect_cm = render_colormap_png(cm, ix_ax, iy_ax, iw, ih, tmp / iname)
                    if irect_cm is not None:
                        i_cmaps.append({"path": iname, **irect_cm})
            i_vecs: List[Dict[str, Any]] = []
            i_vec_norm_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
            for k, vec in enumerate(sub_vecs):
                if vec.x_axis == "x" and vec.y_axis == "y":
                    ivp, _, insegs = _build_vector_geometry(vec, ix_ax, iy_ax, iw, ih, scale_override=sub_vec_scales[k])
                    i_vecs.append(ivp)
                    i_vec_norm_segs.extend(insegs)
            i_fills = _build_fills_payload(sub_fills_cfg, sub_series, {"x": ix_ax}, {"y": iy_ax}, iw, ih)
            sub_xy_series = [s for s in sub_series if s.x_axis == "x" and s.y_axis == "y"]
            i_series_svg = ""
            if use_svg:
                is_svg_text = build_series_svg(
                    sub_xy_series, {"x": ix_ax}, {"y": iy_ax}, iw, ih,
                    decimate=decimate, dedup_markers=decimate, clip_id=f"isc_{idx}",
                )
                if is_svg_text:
                    i_series_svg = f"inset_{idx}_series.svg"
                    (tmp / i_series_svg).write_text(is_svg_text, encoding="utf-8")
                i_series: List[Dict[str, Any]] = []
            else:
                i_series = [_build_series_geometry(s, ix_ax, iy_ax, iw, ih) for s in sub_xy_series]

            i_theme = dict(theme)
            i_theme["tick_size_pt"] = itick_pt
            i_theme["legend_size_pt"] = ileg_pt
            i_theme["annot_size_pt"] = ilabel_pt
            i_annots_p, i_afonts = _build_annotations_payload(
                ic.get("own_annotations", []), i_theme, {"x": ix_ax}, {"y": iy_ax}, iw, ih, math_mode, extra_warnings
            )
            inset_font_checks.extend(i_afonts)

            sub_xy_contours = [e for e in sub_contour_entries if e["cm"].x_axis == "x" and e["cm"].y_axis == "y"]
            i_cf_imgs, i_contour_lines_raw, i_contour_labels = _build_contours_geometry(
                sub_xy_contours, {"x": ix_ax}, {"y": iy_ax}, iw, ih, i_theme, tmp, f"inset_{idx}", inset_font_checks,
                use_svg=use_svg, decimate=decimate,
            )
            i_contour_svg = ""
            if use_svg:
                ic_svg_text = build_contours_svg(i_contour_lines_raw, iw, ih, clip_id=f"icc_{idx}")
                if ic_svg_text:
                    i_contour_svg = f"inset_{idx}_contours.svg"
                    (tmp / i_contour_svg).write_text(ic_svg_text, encoding="utf-8")
                i_contour_lines: List[Dict[str, Any]] = []
            else:
                i_contour_lines = i_contour_lines_raw
            i_cmaps = i_cf_imgs + i_cmaps
            i_annots_p = i_annots_p + i_contour_labels
            i_zero_lines = _build_zero_lines_payload(
                ic["axes"], {"x": ix_ax}, {"y": iy_ax}, i_theme, iw, ih, extra_warnings, ctx_prefix=f"inset '{ic['name']}' "
            )

            i_leg_cfg = ic["legend"]
            i_leg_series = [s for s in sub_xy_series if s.label.strip()]
            i_leg_metrics = estimate_legend_box(i_leg_series, i_theme, i_leg_cfg)
            i_leg_items = _build_legend_items(i_leg_series, i_leg_metrics)
            i_custom_norm, i_custom_mm = _resolve_legend_custom_pos(
                i_leg_cfg, ix_ax, iy_ax, iw, ih, f"inset '{ic['name']}' の凡例", extra_warnings
            )
            i_leg_pos, _ = choose_legend_position(
                legend_cfg=i_leg_cfg, legend_metrics=i_leg_metrics, has_items=bool(i_leg_items),
                pw_mm=iw, ph_mm=ih, series_list=sub_xy_series,
                x_axes={"x": ix_ax}, y_axes={"y": iy_ax}, extra_segments_norm=i_vec_norm_segs or None,
                custom_at_norm=i_custom_norm, check_overlap=False,
            )
            if i_leg_cfg["enabled"] and i_leg_items and i_leg_pos != "none":
                inset_font_checks.append((f"インセット'{ic['name']}'凡例", ileg_pt))

            ixt, ixm = _ticks_to_payload(ix_ax, iw, invert=False)
            iyt, iym = _ticks_to_payload(iy_ax, ih, invert=True)
            i_xtick_w = max((estimate_text_width_mm(t["label"], itick_pt) for t in ixt), default=4.0)
            i_ytick_w = max((estimate_text_width_mm(t["label"], itick_pt) for t in iyt), default=4.0)
            i_x_pad = float(ix_cfg["tick_pad_mm"]) if ix_cfg.get("tick_pad_mm") is not None else round(x_tick_pad_mm * 0.72, 2)
            i_y_pad = float(iy_cfg["tick_pad_mm"]) if iy_cfg.get("tick_pad_mm") is not None else round(y_tick_pad_mm * 0.72, 2)
            i_x_tf = 1.70 if (i_xscale == "log" and i_xlogfmt == "power") else 1.45
            i_xlabel_dy = i_x_pad + itick_pt * _PT_TO_MM * i_x_tf + (xlabel_gap_mm * 0.75 if ix_lbl_m else 0.0)
            i_ylabel_band = (ilabel_pt * _PT_TO_MM * 1.9) if iy_lbl_m else 0.0
            i_ylabel_gap = round(ylabel_gap_mm * 0.75, 2)

            zoom_rect_p: Optional[Dict[str, float]] = None
            connectors_p: List[List[float]] = []
            if ic["zoom_box"]:
                pxa, pya = x_axes["x"], y_axes["y"]
                if pxa.in_domain(ix_ax.lo) and pxa.in_domain(ix_ax.hi) and pya.in_domain(iy_ax.lo) and pya.in_domain(iy_ax.hi):
                    rx0 = pxa.to_norm(ix_ax.lo) * pw_mm
                    rx1 = pxa.to_norm(ix_ax.hi) * pw_mm
                    ry0 = (1.0 - pya.to_norm(iy_ax.hi)) * ph_mm
                    ry1 = (1.0 - pya.to_norm(iy_ax.lo)) * ph_mm
                    zx0, zx1 = min(rx0, rx1), max(rx0, rx1)
                    zy0, zy1 = min(ry0, ry1), max(ry0, ry1)
                    zoom_rect_p = {"x_mm": round(zx0, 4), "y_mm": round(zy0, 4), "w_mm": round(zx1 - zx0, 4), "h_mm": round(zy1 - zy0, 4)}
                    if ic["connectors"]:
                        for (ax, ay), (bx, by) in _pick_connector_pairs((zx0, zy0, zx1, zy1), (ix0, iy0, ix0 + iw, iy0 + ih)):
                            connectors_p.append([round(ax, 4), round(ay, 4), round(bx, 4), round(by, 4)])

            insets_payload.append({
                "x_mm": round(ix0, 4), "y_mm": round(iy0, 4), "w_mm": round(iw, 4), "h_mm": round(ih, 4),
                "frame_fill": _resolve_fill_rgba(
                    str(ic["frame_fill"]), ic.get("frame_fill_alpha"), fallback_alpha=1.0
                ),
                "spines": ic.get("spines") or {"left": True, "right": True, "top": True, "bottom": True},
                "zero_lines": i_zero_lines,
                "contour_lines": i_contour_lines,
                "contour_svg": i_contour_svg,
                "series_svg": i_series_svg,
                "zoom_color": str(ic["zoom_color"]) if ic["zoom_color"] else str(theme["frame_color"]),
                "zoom_lw_pt": float(ic["zoom_lw_pt"]),
                "zoom_rect": zoom_rect_p, "connectors": connectors_p,
                "tick_size_pt": itick_pt, "label_size_pt": ilabel_pt, "legend_size_pt": ileg_pt,
                "x_tick_pad_mm": round(i_x_pad, 3), "y_tick_pad_mm": round(i_y_pad, 3),
                "xtick_box_w_mm": round(max(20.0, i_xtick_w + 4.0), 3),
                "ytick_box_w_mm": round(max(i_ytick_w, 4.0), 3),
                "xlabel_dy_mm": round(i_xlabel_dy, 3),
                "ylabel_band_mm": round(i_ylabel_band, 3),
                "ylabel_gap_mm": i_ylabel_gap,
                "xlabel": ix_lbl_m, "ylabel": iy_lbl_m,
                "grid": {
                    "x_major": [t["pos_mm"] for t in ixt] if ix_ax.grid in ("major", "both") else [],
                    "x_minor": ixm if ix_ax.grid == "both" else [],
                    "y_major": [t["pos_mm"] for t in iyt] if iy_ax.grid in ("major", "both") else [],
                    "y_minor": iym if iy_ax.grid == "both" else [],
                },
                "colormaps": i_cmaps, "fills": i_fills, "series": i_series, "vectors": i_vecs,
                "annotations": i_annots_p,
                "xticks": ixt, "yticks": iyt, "x_minor_ticks": ixm, "y_minor_ticks": iym,
                "legend": {
                    "enabled": bool(i_leg_cfg["enabled"] and i_leg_items and i_leg_pos != "none"),
                    "position": i_leg_pos,
                    "at_x_mm": round(i_custom_mm[0], 4) if i_custom_mm else 0.0,
                    "at_y_mm": round(i_custom_mm[1], 4) if i_custom_mm else 0.0,
                    "anchor": str(i_leg_cfg.get("anchor", "top-right")),
                    "label_side": str(i_leg_cfg["label_side"]),
                    "label_align": str(i_leg_cfg["label_align"]),
                    "frame": bool(i_leg_cfg["frame"]),
                    "fill_rgba": _resolve_fill_rgba(
                        str(i_leg_cfg.get("fill", "#FFFFFF")),
                        i_leg_cfg.get("fill_alpha"),
                        fallback_alpha=234.0 / 255.0,
                    ),
                    "columns": min(int(i_leg_cfg["columns"]), max(len(i_leg_items), 1)),
                    "pad_mm": round(i_leg_metrics["pad_mm"], 3),
                    "inset_mm": round(i_leg_metrics["inset_mm"], 3),
                    "label_gap_mm": round(i_leg_metrics["label_gap_mm"], 3),
                    "sample_w_mm": round(i_leg_metrics["sample_w_mm"], 3),
                    "sample_h_mm": round(i_leg_metrics["sample_h_mm"], 3),
                    "row_gutter_mm": round(i_leg_metrics["row_gutter_mm"], 3),
                    "col_gutter_mm": round(i_leg_metrics["col_gutter_mm"], 3),
                    "items": i_leg_items,
                },
            })

        payload = {
            "theme": theme,
            "title": title_markup,
            "spines": spines_cfg,
            "zero_lines": zero_lines_payload,
            "contour_lines": contour_lines_p,
            "contour_svg": main_contour_svg,
            "series_svg": main_series_svg,
            "frame": {"pw_mm": round(pw_mm, 4), "ph_mm": round(ph_mm, 4)},
            "grid": {
                "x_major": _dedup_positions(gx_major), "x_minor": _dedup_positions(gx_minor),
                "y_major": _dedup_positions(gy_major), "y_minor": _dedup_positions(gy_minor),
            },
            "colormaps": colormaps_payload, "colorbars": colorbars_payload,
            "fills": fills_payload, "series": series_payload,
            "vectors": vectors_payload, "vector_refs": vec_refs_payload,
            "annotations": annotations_payload, "insets": insets_payload,
            "x2_enabled": x2_enabled, "y2_enabled": y2_enabled,
            "xticks": xticks_p, "yticks": yticks_p,
            "x_minor_ticks": xminor_p, "y_minor_ticks": yminor_p,
            "x2ticks": x2ticks_p, "y2ticks": y2ticks_p,
            "x2_minor_ticks": x2minor_p, "y2_minor_ticks": y2minor_p,
            "xlabel": labels_markup["x"], "ylabel": labels_markup["y"],
            "x2label": labels_markup.get("x2", ""), "y2label": labels_markup.get("y2", ""),
            "legend": {
                "enabled": bool(legend_cfg["enabled"] and legend_items and final_leg_pos != "none"),
                "position": final_leg_pos,
                "at_x_mm": round(custom_leg_mm[0], 4) if custom_leg_mm else 0.0,
                "at_y_mm": round(custom_leg_mm[1], 4) if custom_leg_mm else 0.0,
                "anchor": str(legend_cfg.get("anchor", "top-right")),
                "label_side": str(legend_cfg["label_side"]),
                "label_align": str(legend_cfg["label_align"]),
                "frame": bool(legend_cfg["frame"]),
                "fill_rgba": _resolve_fill_rgba(
                    str(legend_cfg.get("fill", "#FFFFFF")),
                    legend_cfg.get("fill_alpha"),
                    fallback_alpha=234.0 / 255.0,
                ),
                "columns": min(int(legend_cfg["columns"]), max(len(legend_items), 1)),
                "pad_mm": round(legend_metrics["pad_mm"], 3),
                "inset_mm": round(legend_metrics["inset_mm"], 3),
                "label_gap_mm": round(legend_metrics["label_gap_mm"], 3),
                "sample_w_mm": round(legend_metrics["sample_w_mm"], 3),
                "sample_h_mm": round(legend_metrics["sample_h_mm"], 3),
                "row_gutter_mm": round(legend_metrics["row_gutter_mm"], 3),
                "col_gutter_mm": round(legend_metrics["col_gutter_mm"], 3),
                "items": legend_items,
            },
        }

        (tmp / "plot.typ").write_text(template_text, encoding="utf-8")
        (tmp / "payload.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        for out_p in outputs:
            ext = out_p.suffix.lower()
            if ext == ".eps":
                continue
            out_p.parent.mkdir(parents=True, exist_ok=True)
            cmd = ["typst", "compile", "plot.typ", str(out_p)]
            if ext == ".png":
                cmd.extend(["--ppi", str(png_dpi)])
            res = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
            if res.returncode != 0:
                raise SystemExit(f"Typstコンパイルに失敗しました（{out_p.name}）:\n{res.stderr}")
            written_paths.append(out_p)
            if ext == ".pdf":
                pdf_source = out_p

        eps_targets = [p for p in outputs if p.suffix.lower() == ".eps"]
        if eps_targets:
            if pdf_source is None:
                temp_pdf = tmp / "_eps_source.pdf"
                res = subprocess.run(["typst", "compile", "plot.typ", str(temp_pdf)], cwd=tmp, capture_output=True, text=True)
                if res.returncode != 0:
                    raise SystemExit(f"EPS変換用PDFの生成に失敗しました:\n{res.stderr}")
                pdf_source = temp_pdf
            for eps_p in eps_targets:
                err = _convert_pdf_to_eps(pdf_source, eps_p)
                if err is not None:
                    extra_warnings.append(LintMessage("WARN", "EXPORT", err))
                else:
                    written_paths.append(eps_p)

    if do_lint:
        lint_messages = run_linter(
            theme=theme, x_axes=x_axes, y_axes=y_axes, unit_status=unit_status,
            check_units=bool(cfg["check_units"]), series_list=series_list,
            legend_msg=legend_msg, extra_warnings=extra_warnings, ph_mm=ph_mm,
            title_text=title_raw, colormaps=colormaps, colorbar_infos=colorbar_infos,
            vectors=vectors, inset_font_checks=inset_font_checks, annot_font_checks=annot_font_checks,
            inset_unit_status=inset_unit_status or None,
        )
    else:
        lint_messages = [m for m in extra_warnings if m.code == "EXPORT" and m.level == "WARN"]
    if out_info is not None:
        out_info["width_mm"] = float(theme["width_mm"])
        out_info["height_mm"] = float(theme["height_mm"])
        out_info["pw_mm"] = float(pw_mm)
        out_info["ph_mm"] = float(ph_mm)
        out_info["ml_mm"] = float(ml)
        out_info["mr_mm"] = float(mr)
        out_info["mt_mm"] = float(mt)
        out_info["mb_mm"] = float(mb)
        out_info["title_band_mm"] = float(title_band_mm)
        out_info["extra_mt_mm"] = float(title_band_mm + extra_mt_leg)
        out_info["extra_mb_mm"] = float(extra_mb_leg)
        out_info["x_scale"] = str(x_axes["x"].scale)
        out_info["y_scale"] = str(y_axes["y"].scale)
        out_info["x_lo"] = float(x_axes["x"].lo)
        out_info["x_hi"] = float(x_axes["x"].hi)
        out_info["y_lo"] = float(y_axes["y"].lo)
        out_info["y_hi"] = float(y_axes["y"].hi)
        out_info["legend_items"] = list(legend_items)
        out_info["legend_labels"] = [s.label for s in legend_series]
    return written_paths, lint_messages
