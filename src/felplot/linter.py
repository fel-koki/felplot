from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Tuple

from .axes import AxisSpec, nice_step
from .data import SeriesData, VectorData, clip_line_unit

_PT_TO_MM = 25.4 / 72.0
_GRID_N = 40
_INSIDE_PRIORITY = (
    "upper-right",
    "upper-left",
    "lower-right",
    "lower-left",
    "upper-center",
    "lower-center",
)

_SPACE_CMD_RE = re.compile(r"#h\([^)]*\)")
_POW_RE = re.compile(r"#pow\(\[([^\]]*)\],\s*\[([^\]]*)\]\)")
_SUPER_RE = re.compile(r"#super(?:\([^)]*\))?\[([^\]]*)\]")
_FRAC_RE = re.compile(r"frac\(([^,()]+),\s*([^()]+)\)")
_WRAP_RE = re.compile(r"\b(?:upright|bold|italic|cal|bb|sans|mono|display|inline|hat|overline|tilde|dot|arrow)\(")
_SYM_TOKEN_RE = re.compile(
    r"\b(?:alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|chi|psi|omega|"
    r"Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega|plus\.minus|minus\.plus|dot\.op|times|approx|infty|infinity|diff|nabla|degree)\b"
)


@dataclass
class LintMessage:
    level: str  # "OK" | "WARN" | "INFO"
    code: str   # "FONT" | "LEGEND" | "UNIT" | "TICKS" | "DATA" | "MATH" | "EXPORT" | "CMAP" | "VECTOR" | "INSET" | "ANNOT"
    message: str


def _fmt_num_ascii(val: float) -> str:
    if abs(val) < 1e-12:
        return "0"
    s = f"{val:.6g}"
    return "0" if s == "-0" else s


def estimate_text_width_mm(text: str, font_size_pt: float) -> float:
    if not text:
        return 0.0
    cleaned = _SPACE_CMD_RE.sub(" ", text)
    cleaned = _POW_RE.sub(lambda m: f"{m.group(1)}^{m.group(2)}", cleaned)
    cleaned = _SUPER_RE.sub(lambda m: f"^{m.group(1)}", cleaned)
    cleaned = _FRAC_RE.sub(lambda m: m.group(1) if len(m.group(1)) >= len(m.group(2)) else m.group(2), cleaned)
    cleaned = _WRAP_RE.sub("", cleaned)
    cleaned = _SYM_TOKEN_RE.sub("x", cleaned)
    cleaned = cleaned.replace("$", "").replace('"', "").replace("\\", "").replace("(", "").replace(")", "")
    width_em = 0.0
    in_sup_sub = False
    for ch in cleaned:
        if ch in "^_":
            in_sup_sub = True
            continue
        if ch in " \t":
            in_sup_sub = False
            width_em += 0.28
            continue
        scale = 0.72 if in_sup_sub else 1.0
        code = ord(ch)
        if code > 0x2E80:
            width_em += 1.0 * scale
        elif ch in "il.,:;!'|[]":
            width_em += 0.30 * scale
        elif ch in "mMwW":
            width_em += 0.80 * scale
        else:
            width_em += 0.54 * scale
    return width_em * font_size_pt * _PT_TO_MM


def estimate_legend_box(
    items: List[SeriesData],
    theme: Dict[str, Any],
    legend_cfg: Dict[str, Any],
) -> Dict[str, float]:
    font_pt = float(theme["legend_size_pt"])
    font_mm = font_pt * _PT_TO_MM
    cols = min(int(legend_cfg["columns"]), max(len(items), 1))
    rows = math.ceil(len(items) / cols) if items else 0

    has_line = any(s.style in ("lines", "linespoints") for s in items)
    max_marker_mm = max(
        (s.marker_size_pt * _PT_TO_MM for s in items if s.style in ("points", "linespoints")),
        default=0.0,
    )

    if has_line:
        sample_w_mm = max(6.5, font_mm * 2.4)
        sample_h_mm = max(2.6, max_marker_mm + 0.5, font_mm * 1.05)
        label_gap_mm = 1.4
    else:
        sample_w_mm = max(max_marker_mm + 0.8, font_mm * 1.15)
        sample_h_mm = max(max_marker_mm + 0.5, font_mm * 0.95)
        label_gap_mm = 1.0

    inset_mm = max(1.15, font_mm * 0.42)
    row_gutter_mm = max(0.85, font_mm * 0.30)
    col_gutter_mm = max(2.6, font_mm * 1.0)
    pad_mm = max(1.8, font_mm * 0.72)

    col_widths = [0.0] * cols
    has_fraction = False
    for idx, s in enumerate(items):
        lbl = s.label_markup or s.label
        if "frac(" in lbl or ("/" in lbl and "\\/" not in lbl):
            has_fraction = True
        w = sample_w_mm + label_gap_mm + estimate_text_width_mm(lbl, font_pt) * 1.06
        c = idx % cols
        col_widths[c] = max(col_widths[c], w)

    row_h_mm = max(sample_h_mm, font_mm * (1.70 if has_fraction else 1.28))
    box_w_mm = sum(col_widths) + col_gutter_mm * max(cols - 1, 0) + 2.0 * inset_mm
    box_h_mm = rows * row_h_mm + row_gutter_mm * max(rows - 1, 0) + 2.0 * inset_mm

    return {
        "box_w_mm": box_w_mm,
        "box_h_mm": box_h_mm,
        "sample_w_mm": sample_w_mm,
        "sample_h_mm": sample_h_mm,
        "label_gap_mm": label_gap_mm,
        "inset_mm": inset_mm,
        "row_gutter_mm": row_gutter_mm,
        "col_gutter_mm": col_gutter_mm,
        "pad_mm": pad_mm,
    }


def _series_norm_points(
    s: SeriesData,
    xa: AxisSpec,
    ya: AxisSpec,
) -> List[Optional[Tuple[float, float]]]:
    return [
        (xa.to_norm(xv), ya.to_norm(yv)) if (xa.in_domain(xv) and ya.in_domain(yv)) else None
        for xv, yv in zip(s.x, s.y)
    ]


def _err_norm_segment(
    xa: AxisSpec,
    ya: AxisSpec,
    xv: float,
    yv: float,
    err: float,
    is_y: bool,
) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    if err <= 0 or not (xa.in_domain(xv) and ya.in_domain(yv)):
        return None
    if is_y:
        if not ya.in_domain(yv + err):
            return None
        nx = xa.to_norm(xv)
        ny_lo = ya.to_norm(yv - err) if ya.in_domain(yv - err) else -0.05
        return (nx, ny_lo), (nx, ya.to_norm(yv + err))
    if not xa.in_domain(xv + err):
        return None
    ny = ya.to_norm(yv)
    nx_lo = xa.to_norm(xv - err) if xa.in_domain(xv - err) else -0.05
    return (nx_lo, ny), (xa.to_norm(xv + err), ny)


def _build_occupancy_grid(
    series_list: List[SeriesData],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    pw_mm: float,
    ph_mm: float,
    extra_segments_norm: Optional[List[Tuple[Tuple[float, float], Tuple[float, float]]]] = None,
) -> List[List[float]]:
    grid = [[0.0 for _ in range(_GRID_N)] for _ in range(_GRID_N)]

    def _mark(nx: float, ny: float, val: float = 1.0, pad: int = 0) -> None:
        cx = max(0, min(_GRID_N - 1, int(nx * _GRID_N)))
        cy = max(0, min(_GRID_N - 1, int(ny * _GRID_N)))
        for gx in range(max(0, cx - pad), min(_GRID_N, cx + pad + 1)):
            for gy in range(max(0, cy - pad), min(_GRID_N, cy + pad + 1)):
                if val > grid[gy][gx]:
                    grid[gy][gx] = val

    def _rasterize_seg(a: Tuple[float, float], b: Tuple[float, float], val: float = 1.0) -> None:
        clipped = clip_line_unit(a[0], a[1], b[0], b[1])
        if clipped is None:
            return
        (x1, y1), (x2, y2) = clipped
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(math.ceil(dist * _GRID_N * 2.0)))
        for k in range(steps + 1):
            t = k / steps
            _mark(x1 + t * (x2 - x1), y1 + t * (y2 - y1), val=val)

    for s in series_list:
        xa = x_axes[s.x_axis]
        ya = y_axes[s.y_axis]
        pts_norm = _series_norm_points(s, xa, ya)
        if s.style in ("lines", "linespoints"):
            for i in range(1, len(pts_norm)):
                p1, p2 = pts_norm[i - 1], pts_norm[i]
                if not s.gap_before[i] and p1 is not None and p2 is not None:
                    _rasterize_seg(p1, p2, val=1.0)
        if s.style in ("points", "linespoints"):
            mr_mm = (s.marker_size_pt * _PT_TO_MM) * 0.5
            pad_cells = max(1, int(math.ceil(mr_mm / max(min(pw_mm, ph_mm), 1.0) * _GRID_N)))
            for p in pts_norm:
                if p is not None and -1e-9 <= p[0] <= 1.0 + 1e-9 and -1e-9 <= p[1] <= 1.0 + 1e-9:
                    _mark(p[0], p[1], val=1.0, pad=min(pad_cells, 2))
        if s.y_err is not None:
            for xv, yv, ye in zip(s.x, s.y, s.y_err):
                seg = _err_norm_segment(xa, ya, xv, yv, ye, is_y=True)
                if seg is not None:
                    _rasterize_seg(seg[0], seg[1], val=0.8)
        if s.x_err is not None:
            for xv, yv, xe in zip(s.x, s.y, s.x_err):
                seg = _err_norm_segment(xa, ya, xv, yv, xe, is_y=False)
                if seg is not None:
                    _rasterize_seg(seg[0], seg[1], val=0.8)

    if extra_segments_norm:
        for a, b in extra_segments_norm:
            _rasterize_seg(a, b, val=0.85)

    return grid


def _legend_rect_norm(
    pos: str,
    box_w_mm: float,
    box_h_mm: float,
    pad_mm: float,
    pw_mm: float,
    ph_mm: float,
) -> Tuple[float, float, float, float]:
    lw = box_w_mm / max(pw_mm, 1.0)
    lh = box_h_mm / max(ph_mm, 1.0)
    px = pad_mm / max(pw_mm, 1.0)
    py = pad_mm / max(ph_mm, 1.0)

    if pos == "upper-right":
        return (1.0 - px - lw, 1.0 - py - lh, 1.0 - px, 1.0 - py)
    if pos == "upper-left":
        return (px, 1.0 - py - lh, px + lw, 1.0 - py)
    if pos == "lower-right":
        return (1.0 - px - lw, py, 1.0 - px, py + lh)
    if pos == "lower-left":
        return (px, py, px + lw, py + lh)
    if pos == "upper-center":
        return (0.5 - lw * 0.5, 1.0 - py - lh, 0.5 + lw * 0.5, 1.0 - py)
    return (0.5 - lw * 0.5, py, 0.5 + lw * 0.5, py + lh)

def _anchored_rect_norm(
    at_norm: Tuple[float, float],
    anchor: str,
    box_w_mm: float,
    box_h_mm: float,
    pw_mm: float,
    ph_mm: float,
) -> Tuple[float, float, float, float]:
    ax, ay = at_norm
    lw = box_w_mm / max(pw_mm, 1.0)
    lh = box_h_mm / max(ph_mm, 1.0)
    if anchor.endswith("right"):
        x0, x1 = ax - lw, ax
    elif anchor.endswith("center"):
        x0, x1 = ax - lw * 0.5, ax + lw * 0.5
    else:
        x0, x1 = ax, ax + lw
    if anchor.startswith("bottom"):
        y0, y1 = ay, ay + lh
    elif anchor.startswith("middle") or anchor == "center":
        y0, y1 = ay - lh * 0.5, ay + lh * 0.5
    else:
        y0, y1 = ay - lh, ay
    return (x0, y0, x1, y1)

def _overlap_stats(grid: List[List[float]], rect: Tuple[float, float, float, float]) -> Tuple[int, float]:
    x0, y0, x1, y1 = rect
    gx0 = max(0, int(math.floor(x0 * _GRID_N)))
    gx1 = min(_GRID_N, int(math.ceil(x1 * _GRID_N)))
    gy0 = max(0, int(math.floor(y0 * _GRID_N)))
    gy1 = min(_GRID_N, int(math.ceil(y1 * _GRID_N)))
    hits = 0
    if gx0 >= gx1 or gy0 >= gy1:
        return 0, 0.0
    total_cells = max(1, (gx1 - gx0) * (gy1 - gy0))
    for gy in range(gy0, gy1):
        for gx in range(gx0, gx1):
            if grid[gy][gx] > 0.0:
                hits += 1
    return hits, (hits / total_cells) * 100.0


def _clip_seg_band(
    u1: float, v1: float, u2: float, v2: float, band_lo: float, band_hi: float
) -> Optional[Tuple[float, float]]:
    du = u2 - u1
    if abs(du) < 1e-15:
        return (min(v1, v2), max(v1, v2)) if band_lo <= u1 <= band_hi else None
    ta, tb = (band_lo - u1) / du, (band_hi - u1) / du
    t0, t1 = max(0.0, min(ta, tb)), min(1.0, max(ta, tb))
    if t0 > t1:
        return None
    va, vb = v1 + t0 * (v2 - v1), v1 + t1 * (v2 - v1)
    return min(va, vb), max(va, vb)


def _norm_bounds_in_band(
    series_list: List[SeriesData],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    band_lo: float,
    band_hi: float,
    pw_mm: float,
    ph_mm: float,
    measure_y: bool,
    filter_axis_name: str,
) -> Optional[Tuple[float, float]]:
    vals: List[float] = []
    for s in series_list:
        if (measure_y and s.y_axis != filter_axis_name) or (not measure_y and s.x_axis != filter_axis_name):
            continue
        xa, ya = x_axes[s.x_axis], y_axes[s.y_axis]
        mr_mm = (s.marker_size_pt * _PT_TO_MM) * 0.5 if s.style in ("points", "linespoints") else 0.0
        mx, my = mr_mm / max(pw_mm, 1.0), mr_mm / max(ph_mm, 1.0)
        pts = _series_norm_points(s, xa, ya)

        for i, p in enumerate(pts):
            if p is None:
                continue
            lo_x, hi_x = p[0] - mx, p[0] + mx
            lo_y, hi_y = p[1] - my, p[1] + my
            if s.x_err is not None:
                seg_x = _err_norm_segment(xa, ya, s.x[i], s.y[i], s.x_err[i], is_y=False)
                if seg_x is not None:
                    lo_x, hi_x = min(lo_x, seg_x[0][0]), max(hi_x, seg_x[1][0])
            if s.y_err is not None:
                seg_y = _err_norm_segment(xa, ya, s.x[i], s.y[i], s.y_err[i], is_y=True)
                if seg_y is not None:
                    lo_y, hi_y = min(lo_y, seg_y[0][1]), max(hi_y, seg_y[1][1])
            if measure_y:
                if hi_x >= band_lo and lo_x <= band_hi:
                    vals.extend((lo_y, hi_y))
            elif hi_y >= band_lo and lo_y <= band_hi:
                vals.extend((lo_x, hi_x))

        if s.style in ("lines", "linespoints"):
            for i in range(1, len(pts)):
                p1, p2 = pts[i - 1], pts[i]
                if s.gap_before[i] or p1 is None or p2 is None:
                    continue
                hit = (
                    _clip_seg_band(p1[0], p1[1], p2[0], p2[1], band_lo - mx, band_hi + mx)
                    if measure_y
                    else _clip_seg_band(p1[1], p1[0], p2[1], p2[0], band_lo - my, band_hi + my)
                )
                if hit is not None:
                    vals.extend(hit)

    return (min(vals), max(vals)) if vals else None


def _axis_with_t_lim(spec: AxisSpec, t_lo: float, t_hi: float) -> AxisSpec:
    return replace(spec, lo=spec.inverse_transform(t_lo), hi=spec.inverse_transform(t_hi), t_lo=t_lo, t_hi=t_hi)


def _snap_t_up(spec: AxisSpec, raw_t_hi: float, fixed_t_lo: float) -> Tuple[float, float]:
    if spec.scale == "log":
        return float(math.ceil(raw_t_hi - 1e-9)), 1.0
    step = spec.step if (raw_t_hi - fixed_t_lo) / spec.step <= 9.0 else nice_step(raw_t_hi - fixed_t_lo, 6)
    return math.ceil((raw_t_hi - step * 1e-9) / step) * step, step


def _snap_t_down(spec: AxisSpec, raw_t_lo: float, fixed_t_hi: float) -> Tuple[float, float]:
    if spec.scale == "log":
        return float(math.floor(raw_t_lo + 1e-9)), 1.0
    step = spec.step if (fixed_t_hi - raw_t_lo) / spec.step <= 9.0 else nice_step(fixed_t_hi - raw_t_lo, 6)
    return math.floor((raw_t_lo + step * 1e-9) / step) * step, step


def _suggest_axis_limits(
    pos: str,
    legend_metrics: Dict[str, float],
    pw_mm: float,
    ph_mm: float,
    series_list: List[SeriesData],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
) -> List[str]:
    bw, bh, pad = legend_metrics["box_w_mm"], legend_metrics["box_h_mm"], legend_metrics["pad_mm"]
    rect = _legend_rect_norm(pos, bw, bh, pad, pw_mm, ph_mm)
    gap_y_mm, gap_x_mm = max(1.2, 0.03 * ph_mm), max(1.2, 0.03 * pw_mm)
    suggestions: List[str] = []

    req_y_frac = (bh + pad + gap_y_mm) / max(ph_mm, 1.0)
    for y_name, y_ax in y_axes.items():
        y_bounds = _norm_bounds_in_band(
            series_list, x_axes, y_axes, max(0.0, rect[0] - 0.02), min(1.0, rect[2] + 0.02),
            pw_mm, ph_mm, True, y_name,
        )
        if y_bounds is None:
            continue
        sub_nmin, sub_nmax = y_bounds
        span = y_ax.t_hi - y_ax.t_lo
        if pos.startswith("upper"):
            y_thresh = 1.0 - req_y_frac
            if y_thresh >= 0.25 and sub_nmax > 0.0:
                raw_t_hi = y_ax.t_lo + (sub_nmax * span) / y_thresh
                if raw_t_hi > y_ax.t_hi + 1e-9:
                    cand_t_hi, step = _snap_t_up(y_ax, raw_t_hi, y_ax.t_lo)
                    for _ in range(4):
                        trial_y = {**y_axes, y_name: _axis_with_t_lim(y_ax, y_ax.t_lo, cand_t_hi)}
                        if _overlap_stats(_build_occupancy_grid(series_list, x_axes, trial_y, pw_mm, ph_mm), rect)[0] == 0:
                            key = "ylim" if y_name == "y" else "axes.y2.lim"
                            suggestions.append(f"{key} = [{_fmt_num_ascii(y_ax.lo)}, {_fmt_num_ascii(y_ax.inverse_transform(cand_t_hi))}]")
                            break
                        cand_t_hi += step
        else:
            y_thresh = req_y_frac
            if (1.0 - y_thresh) >= 0.25 and sub_nmin < 1.0:
                raw_t_lo = y_ax.t_hi - ((1.0 - sub_nmin) * span) / (1.0 - y_thresh)
                if raw_t_lo < y_ax.t_lo - 1e-9:
                    cand_t_lo, step = _snap_t_down(y_ax, raw_t_lo, y_ax.t_hi)
                    for _ in range(4):
                        trial_y = {**y_axes, y_name: _axis_with_t_lim(y_ax, cand_t_lo, y_ax.t_hi)}
                        if _overlap_stats(_build_occupancy_grid(series_list, x_axes, trial_y, pw_mm, ph_mm), rect)[0] == 0:
                            key = "ylim" if y_name == "y" else "axes.y2.lim"
                            suggestions.append(f"{key} = [{_fmt_num_ascii(y_ax.inverse_transform(cand_t_lo))}, {_fmt_num_ascii(y_ax.hi)}]")
                            break
                        cand_t_lo -= step

    if pos.endswith("right") or pos.endswith("left"):
        req_x_frac = (bw + pad + gap_x_mm) / max(pw_mm, 1.0)
        for x_name, x_ax in x_axes.items():
            x_bounds = _norm_bounds_in_band(
                series_list, x_axes, y_axes, max(0.0, rect[1] - 0.02), min(1.0, rect[3] + 0.02),
                pw_mm, ph_mm, False, x_name,
            )
            if x_bounds is None:
                continue
            sub_nmin, sub_nmax = x_bounds
            span = x_ax.t_hi - x_ax.t_lo
            if pos.endswith("right"):
                x_thresh = 1.0 - req_x_frac
                if x_thresh >= 0.25 and sub_nmax > 0.0:
                    raw_t_hi = x_ax.t_lo + (sub_nmax * span) / x_thresh
                    if raw_t_hi > x_ax.t_hi + 1e-9:
                        cand_t_hi, step = _snap_t_up(x_ax, raw_t_hi, x_ax.t_lo)
                        for _ in range(4):
                            trial_x = {**x_axes, x_name: _axis_with_t_lim(x_ax, x_ax.t_lo, cand_t_hi)}
                            if _overlap_stats(_build_occupancy_grid(series_list, trial_x, y_axes, pw_mm, ph_mm), rect)[0] == 0:
                                key = "xlim" if x_name == "x" else "axes.x2.lim"
                                suggestions.append(f"{key} = [{_fmt_num_ascii(x_ax.lo)}, {_fmt_num_ascii(x_ax.inverse_transform(cand_t_hi))}]")
                                break
                            cand_t_hi += step
            else:
                x_thresh = req_x_frac
                if (1.0 - x_thresh) >= 0.25 and sub_nmin < 1.0:
                    raw_t_lo = x_ax.t_hi - ((1.0 - sub_nmin) * span) / (1.0 - x_thresh)
                    if raw_t_lo < x_ax.t_lo - 1e-9:
                        cand_t_lo, step = _snap_t_down(x_ax, raw_t_lo, x_ax.t_hi)
                        for _ in range(4):
                            trial_x = {**x_axes, x_name: _axis_with_t_lim(x_ax, cand_t_lo, x_ax.t_hi)}
                            if _overlap_stats(_build_occupancy_grid(series_list, trial_x, y_axes, pw_mm, ph_mm), rect)[0] == 0:
                                key = "xlim" if x_name == "x" else "axes.x2.lim"
                                suggestions.append(f"{key} = [{_fmt_num_ascii(x_ax.inverse_transform(cand_t_lo))}, {_fmt_num_ascii(x_ax.hi)}]")
                                break
                            cand_t_lo -= step

    return suggestions


def choose_legend_position(
    legend_cfg: Dict[str, Any],
    legend_metrics: Dict[str, float],
    has_items: bool,
    pw_mm: float,
    ph_mm: float,
    series_list: List[SeriesData],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    extra_segments_norm: Optional[List[Tuple[Tuple[float, float], Tuple[float, float]]]] = None,
    custom_at_norm: Optional[Tuple[float, float]] = None,
    check_overlap: bool = True,
) -> Tuple[str, Optional[LintMessage]]:
    if not legend_cfg["enabled"] or not has_items:
        return "none", None

    req = str(legend_cfg["position"])
    if req in ("outside-top", "outside-bottom"):
        return req, LintMessage("OK", "LEGEND", f"凡例は枠外（{req}）に配置し、グラフ本体との重なりはありません。")

    if not check_overlap and req != "auto":
        if req == "custom" and custom_at_norm is None:
            return "none", None
        return req, None

    grid = _build_occupancy_grid(series_list, x_axes, y_axes, pw_mm, ph_mm, extra_segments_norm=extra_segments_norm)
    bw, bh, pad = legend_metrics["box_w_mm"], legend_metrics["box_h_mm"], legend_metrics["pad_mm"]

    if req == "custom":
        if custom_at_norm is None:
            return "none", LintMessage("WARN", "LEGEND", "任意指定の凡例座標が取得できないため非表示にしました。")
        rect = _anchored_rect_norm(custom_at_norm, str(legend_cfg.get("anchor", "top-right")), bw, bh, pw_mm, ph_mm)
        if rect[2] <= 0.0 or rect[0] >= 1.0 or rect[3] <= 0.0 or rect[1] >= 1.0:
            return "custom", LintMessage("OK", "LEGEND", "凡例を任意座標（枠外）に配置しました。はみ出しがある場合は [figure].margin で余白を調整してください。")
        hits, pct = _overlap_stats(grid, rect)
        if hits == 0:
            return "custom", LintMessage("OK", "LEGEND", "凡例を任意座標に配置しました（データとの重なりなし）。")
        return "custom", LintMessage("WARN", "LEGEND", f"任意配置の凡例がグラフ本体と重なっています（占有面積の約 {pct:.1f}%）。at / anchor の微調整を検討してください。")
    
    scores = {cand: _overlap_stats(grid, _legend_rect_norm(cand, bw, bh, pad, pw_mm, ph_mm)) for cand in _INSIDE_PRIORITY}

    chosen = min(_INSIDE_PRIORITY, key=lambda c: scores[c][0]) if req == "auto" else req
    hits, pct = scores[chosen]
    if hits == 0:
        if req == "auto":
            return chosen, LintMessage("OK", "LEGEND", f"凡例を '{chosen}' に自動配置しました（データとの重なりなし）。")
        return chosen, LintMessage("OK", "LEGEND", f"凡例 '{chosen}' とデータとの重なりは検出されませんでした。")

    hints: List[str] = []
    if req != "auto":
        best_other = min(_INSIDE_PRIORITY, key=lambda c: scores[c][0])
        if scores[best_other][0] < hits:
            hints.append(f"別位置 '{best_other}'（重なり {scores[best_other][1]:.1f}%）")
    hints.extend(_suggest_axis_limits(chosen, legend_metrics, pw_mm, ph_mm, series_list, x_axes, y_axes))

    if hints:
        msg = (
            f"凡例 '{chosen}' がグラフ本体と重なっています（占有面積の約 {pct:.1f}%）。"
            f"回避案: {' / '.join(hints)}（枠外に置く場合は position = \"outside-top\" を明示指定）"
        )
    else:
        msg = (
            f"凡例 '{chosen}' がグラフ本体と重なっています（占有面積の約 {pct:.1f}%）。"
            f"回避案: legend.columns を増やす、aspect_ratio を調整する、または position = \"outside-top\" を明示指定してください。"
        )
    return chosen, LintMessage("WARN", "LEGEND", msg)


def run_linter(
    theme: Dict[str, Any],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
    unit_status: Dict[str, bool],
    check_units: bool,
    series_list: List[SeriesData],
    legend_msg: Optional[LintMessage],
    extra_warnings: List[LintMessage],
    ph_mm: float,
    title_text: str = "",
    colormaps: Optional[List[Any]] = None,
    colorbar_infos: Optional[List[Tuple[str, AxisSpec, bool]]] = None,
    vectors: Optional[List[VectorData]] = None,
    inset_font_checks: Optional[List[Tuple[str, float]]] = None,
    annot_font_checks: Optional[List[Tuple[str, float]]] = None,
    inset_unit_status: Optional[List[Tuple[str, bool]]] = None,
) -> List[LintMessage]:
    messages: List[LintMessage] = []

    # 1. 小さすぎる文字チェック
    min_pt = float(theme["min_font_pt"])
    font_checks: List[Tuple[str, float]] = [
        ("軸ラベル", float(theme["font_size_pt"])),
        ("目盛数値", float(theme["tick_size_pt"])),
    ]
    if legend_msg is not None:
        font_checks.append(("凡例", float(theme["legend_size_pt"])))
    if title_text.strip():
        font_checks.append(("タイトル", float(theme.get("title_size_pt", theme["font_size_pt"]))))
    if annot_font_checks:
        font_checks.extend(annot_font_checks)
    if inset_font_checks:
        font_checks.extend(inset_font_checks)

    small_found = False
    for name, sz in font_checks:
        if sz < min_pt - 1e-6:
            messages.append(
                LintMessage("WARN", "FONT", f"{name}のフォントサイズ（{sz:.1f} pt）が推奨下限（{min_pt:.1f} pt）を下回っています。")
            )
            small_found = True
    if not small_found:
        smallest = min(sz for _, sz in font_checks)
        messages.append(LintMessage("OK", "FONT", f"最小フォントサイズは {smallest:.1f} pt（基準 {min_pt:.1f} pt 以上）。"))

    # 2. 凡例重なりチェック
    if legend_msg is not None:
        messages.append(legend_msg)
    if ph_mm < 22.0:
        messages.append(
            LintMessage("WARN", "LEGEND", f"プロット領域の高さが {ph_mm:.1f} mm と狭くなっています。height_mm / aspect_ratio の調整を検討してください。")
        )

    # 3. 単位チェック（x, y, x2, y2, カラーバー）
    if check_units:
        ordered_keys = [k for k in ("x", "y", "x2", "y2") if k in unit_status]
        unit_warns = False
        for axis_key in ordered_keys:
            if not unit_status[axis_key]:
                messages.append(
                    LintMessage("WARN", "UNIT", f"{axis_key}軸の単位が未指定です。無次元の場合は unit = \"-\" を明示してください（不要なら unit = \"none\"）。")
                )
                unit_warns = True
        if colorbar_infos:
            for cb_name, _, has_u in colorbar_infos:
                if not has_u:
                    messages.append(
                        LintMessage("WARN", "UNIT", f"カラーバー '{cb_name}' の単位が未指定です。無次元の場合は colorbar_unit = \"-\" を明示してください。")
                    )
                    unit_warns = True
        if inset_unit_status:
            for i_name, has_u in inset_unit_status:
                if not has_u:
                    messages.append(
                        LintMessage("WARN", "UNIT", f"{i_name}軸の単位が未指定です。無次元の場合は unit = \"-\" を明示してください。")
                    )
                    unit_warns = True            
        if not unit_warns:
            checked = list(ordered_keys) + ([f"cb({c[0]})" for c in colorbar_infos] if colorbar_infos else [])
            messages.append(LintMessage("OK", "UNIT", f"{', '.join(checked)} の単位（または [-] / none 明示）を確認しました。"))

    # 4. 目盛刻み幅チェック（線形・対数・カラーバー）
    nice_mantissas = (1.0, 2.0, 2.5, 5.0)
    tick_warns = False
    tick_summary: List[str] = []
    all_axes: List[Tuple[str, AxisSpec]] = []
    for k in ("x", "y", "x2", "y2"):
        if k in x_axes:
            all_axes.append((k, x_axes[k]))
        elif k in y_axes:
            all_axes.append((k, y_axes[k]))
    if colorbar_infos:
        for cb_name, cb_spec, _ in colorbar_infos:
            all_axes.append((f"cb({cb_name})", cb_spec))

    for axis_key, spec in all_axes:
        if getattr(spec, "manual", False):
            if len(spec.ticks) == 0:
                messages.append(
                    LintMessage("WARN", "TICKS", f"{axis_key}軸の手動目盛（tick_values）がすべて軸範囲外です。")
                )
                tick_warns = True
            tick_summary.append(f"{axis_key}: 手動 / {len(spec.ticks)}個")
            continue
        if spec.scale == "log":
            if len(spec.ticks) < 2 or len(spec.ticks) > 9:
                messages.append(
                    LintMessage("WARN", "TICKS", f"対数{axis_key}軸の目盛数（{len(spec.ticks)}個）が推奨範囲（2〜9個）を外れています。")
                )
                tick_warns = True
            tick_summary.append(f"{axis_key}: log / {len(spec.ticks)}個")
        else:
            mag = 10.0 ** math.floor(math.log10(spec.step))
            norm = spec.step / mag
            if not any(abs(norm - m) < 1e-6 for m in nice_mantissas):
                messages.append(
                    LintMessage("WARN", "TICKS", f"{axis_key}軸の目盛刻み幅（{spec.step:g}）は10進法で不自然です（推奨の仮数部: 1, 2, 2.5, 5）。")
                )
                tick_warns = True
            if len(spec.ticks) < 3 or len(spec.ticks) > 9:
                messages.append(
                    LintMessage("WARN", "TICKS", f"{axis_key}軸の目盛数（{len(spec.ticks)}個）が推奨範囲（3〜9個）を外れています。")
                )
                tick_warns = True
            tick_summary.append(f"{axis_key}: {spec.step:g} / {len(spec.ticks)}個")
    if not tick_warns:
        messages.append(LintMessage("OK", "TICKS", f"目盛刻み幅は自然です（{', '.join(tick_summary)}）。"))

    # 5. データ未描画点チェック（series / colormap / vector）
    total_rendered = 0
    any_data_issue = False
    for s in series_list:
        xa, ya = x_axes[s.x_axis], y_axes[s.y_axis]
        tol_x = max(1e-12, (xa.t_hi - xa.t_lo) * 1e-9)
        tol_y = max(1e-12, (ya.t_hi - ya.t_lo) * 1e-9)
        x_nonpos = y_nonpos = both_nonpos = 0
        x_out = y_out = both_or_either_out = 0
        err_clipped = err_nonpos = 0

        for i, (xv, yv) in enumerate(zip(s.x, s.y)):
            xd_ok, yd_ok = xa.in_domain(xv), ya.in_domain(yv)
            if not xd_ok or not yd_ok:
                x_nonpos += int(not xd_ok)
                y_nonpos += int(not yd_ok)
                both_nonpos += 1
                continue
            nx, ny = xa.transform(xv), ya.transform(yv)
            xo = nx < xa.t_lo - tol_x or nx > xa.t_hi + tol_x
            yo = ny < ya.t_lo - tol_y or ny > ya.t_hi + tol_y
            if xo or yo:
                x_out += int(xo)
                y_out += int(yo)
                both_or_either_out += 1
            else:
                total_rendered += 1
                clipped = nonpos_err = False
                if s.y_err is not None and s.y_err[i] > 0:
                    ye = s.y_err[i]
                    if not ya.in_domain(yv - ye) or not ya.in_domain(yv + ye):
                        nonpos_err = True
                    elif (ya.transform(yv - ye) < ya.t_lo - tol_y) or (ya.transform(yv + ye) > ya.t_hi + tol_y):
                        clipped = True
                if s.x_err is not None and s.x_err[i] > 0:
                    xe = s.x_err[i]
                    if not xa.in_domain(xv - xe) or not xa.in_domain(xv + xe):
                        nonpos_err = True
                    elif (xa.transform(xv - xe) < xa.t_lo - tol_x) or (xa.transform(xv + xe) > xa.t_hi + tol_x):
                        clipped = True
                err_nonpos += int(nonpos_err)
                err_clipped += int((not nonpos_err) and clipped)

        if s.skipped_missing_or_nan > 0:
            msg = (
                f"関数 '{s.name}' ({s.source_file}): 定義域外・未定義（ゼロ除算等）で除外されたサンプル点が {s.skipped_missing_or_nan} 点あります。"
                if s.is_function
                else f"系列 '{s.name}' ({s.source_file}): 空欄・非数値・NaNで除外された点が {s.skipped_missing_or_nan} 点あります。"
            )
            messages.append(LintMessage("WARN", "DATA", msg))
            any_data_issue = True
        if both_nonpos > 0:
            kind_lbl = "関数" if s.is_function else "系列"
            messages.append(
                LintMessage("WARN", "DATA", f"{kind_lbl} '{s.name}' ({s.source_file}): 対数軸で非正値（<= 0）のため除外された点が {both_nonpos} 点あります（{s.x_axis}: {x_nonpos}, {s.y_axis}: {y_nonpos}）。")
            )
            any_data_issue = True
        if both_or_either_out > 0:
            level = "INFO" if s.is_function else "WARN"
            kind_lbl = "関数" if s.is_function else "系列"
            unit_lbl = "サンプル点" if s.is_function else "点"
            messages.append(
                LintMessage(level, "DATA", f"{kind_lbl} '{s.name}' ({s.source_file}): プロット範囲外の{unit_lbl}が {both_or_either_out} 点あります（{s.x_axis}範囲外: {x_out}, {s.y_axis}範囲外: {y_out}）。")
            )
            if not s.is_function:
                any_data_issue = True
        if err_nonpos > 0:
            messages.append(LintMessage("INFO", "DATA", f"系列 '{s.name}' ({s.source_file}): 対数軸でエラーバー下端が0以下になる点が {err_nonpos} 点あります。"))
        if err_clipped > 0:
            messages.append(LintMessage("INFO", "DATA", f"系列 '{s.name}' ({s.source_file}): エラーバー先端がプロット枠外にはみ出ている点が {err_clipped} 点あります。"))
        if s.selected_rows < s.raw_rows:
            how = f"rows='{s.row_spec}'" if s.row_spec is not None else "row_start/row_end"
            messages.append(LintMessage("INFO", "DATA", f"系列 '{s.name}': {how} 指定により {s.raw_rows - s.selected_rows} 行が除外されています（全 {s.raw_rows} 行中）。"))
        if s.skipped_every > 0:
            messages.append(LintMessage("INFO", "DATA", f"系列 '{s.name}': ステップ指定により {s.skipped_every} 行が間引きされています。"))

    if colormaps:
        for cm in colormaps:
            xa, ya = x_axes[cm.x_axis], y_axes[cm.y_axis]
            if cm.skipped_missing > 0:
                messages.append(LintMessage("WARN", "CMAP", f"カラーマップ '{cm.name}' ({cm.source_file}): 空欄・非数値・NaNのセルが {cm.skipped_missing} 点あります（透過描画）。"))
                any_data_issue = True
            if cm.skipped_z_nonpos > 0:
                messages.append(LintMessage("WARN", "CMAP", f"カラーマップ '{cm.name}' ({cm.source_file}): 対数スケールで z <= 0 のセルが {cm.skipped_z_nonpos} 点あります（透過描画）。"))
                any_data_issue = True
            x_out_c = sum(1 for xc in cm.x_centers if not xa.in_domain(xc) or xc < xa.lo - 1e-12 or xc > xa.hi + 1e-12)
            y_out_c = sum(1 for yc in cm.y_centers if not ya.in_domain(yc) or yc < ya.lo - 1e-12 or yc > ya.hi + 1e-12)
            if x_out_c > 0 or y_out_c > 0:
                messages.append(LintMessage("WARN", "CMAP", f"カラーマップ '{cm.name}' ({cm.source_file}): 範囲外の格子線があります（{cm.x_axis}: {x_out_c}列, {cm.y_axis}: {y_out_c}行）。"))
                any_data_issue = True
            else:
                total_rendered += len(cm.x_centers) * len(cm.y_centers)

    if vectors:
        for vec in vectors:
            xa, ya = x_axes[vec.x_axis], y_axes[vec.y_axis]
            tol_x = max(1e-12, (xa.t_hi - xa.t_lo) * 1e-9)
            tol_y = max(1e-12, (ya.t_hi - ya.t_lo) * 1e-9)
            nonpos_v = out_v = 0
            for xv, yv in zip(vec.x, vec.y):
                if not xa.in_domain(xv) or not ya.in_domain(yv):
                    nonpos_v += 1
                    continue
                if xa.transform(xv) < xa.t_lo - tol_x or xa.transform(xv) > xa.t_hi + tol_x or ya.transform(yv) < ya.t_lo - tol_y or ya.transform(yv) > ya.t_hi + tol_y:
                    out_v += 1
                else:
                    total_rendered += 1
            if vec.skipped_missing_or_nan > 0:
                messages.append(LintMessage("WARN", "VECTOR", f"ベクトル場 '{vec.name}' ({vec.source_file}): 空欄・非数値・NaNで除外された点が {vec.skipped_missing_or_nan} 点あります。"))
                any_data_issue = True
            if nonpos_v > 0:
                messages.append(LintMessage("WARN", "VECTOR", f"ベクトル場 '{vec.name}' ({vec.source_file}): 対数軸で非正値のため除外された始点が {nonpos_v} 点あります。"))
                any_data_issue = True
            if out_v > 0:
                messages.append(LintMessage("WARN", "VECTOR", f"ベクトル場 '{vec.name}' ({vec.source_file}): プロット範囲外のベクトル始点が {out_v} 点あります。"))
                any_data_issue = True
            if vec.selected_rows < vec.raw_rows:
                how = f"rows='{vec.row_spec}'" if vec.row_spec is not None else "row_start/row_end"
                messages.append(LintMessage("INFO", "VECTOR", f"ベクトル場 '{vec.name}': {how} 指定により {vec.raw_rows - vec.selected_rows} 行が除外されています。"))
            if vec.skipped_every > 0:
                messages.append(LintMessage("INFO", "VECTOR", f"ベクトル場 '{vec.name}': ステップ指定により {vec.skipped_every} 行が間引きされています。"))

    if not any_data_issue:
        messages.append(LintMessage("OK", "DATA", f"全有効データ点がプロット範囲内に描画されています（計 {total_rendered} 点/セル）。"))

    messages.extend(extra_warnings)
    return messages


def format_lint_report(messages: List[LintMessage]) -> str:
    lines = ["--- チェック結果 ---"]
    for m in messages:
        lines.append(f"[{m.level:<4}] ({m.code:<6}) {m.message}")
    return "\n".join(lines)