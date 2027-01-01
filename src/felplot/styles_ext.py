from __future__ import annotations

import bisect
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")

NAMED_DASH_PATTERNS_PT: Dict[str, Optional[List[float]]] = {
    "solid": None,
    "dashed": [3.8, 2.2],
    "dotted": [0.8, 1.8],
    "dashdot": [4.0, 1.8, 0.8, 1.8],
}

# gnuplot dashtype 文字列 ('.', '-', '_', ' ') を pt に換算する係数
_GP_DASH_SCALE_PT = 0.4
_GP_DASH_CHARS = frozenset({".", "-", "_", " "})

VALID_STEP_MODES = ("steps", "fsteps", "histeps")
VALID_FILL_WHERE = ("both", "above", "below")
VALID_HATCH_MODES = ("none", "slash", "backslash", "cross", "h", "v")


def _parse_hex_rgb(raw: str) -> Tuple[int, int, int, Optional[int]]:
    s = raw.strip()
    if not _HEX_COLOR_RE.match(s):
        raise ValueError(f"不正な色指定です: {raw!r}（#RGB / #RRGGBB / #RRGGBBAA 形式）")
    h = s[1:]
    if len(h) == 3:
        r, g, b = int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)
        return r, g, b, None
    if len(h) == 6:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), None
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)


def parse_dash_pattern(raw: Any, gp_scale_pt: float = _GP_DASH_SCALE_PT) -> Optional[List[float]]:
    """
    linestyle を Typst stroke.dash.array 用の pt 配列（または solid=None）へ変換する。
    受け付ける形式:
      - "solid" | "dashed" | "dotted" | "dashdot"
      - gnuplot 風文字列（'.', '-', '_', ' ' のみ。例: ".. -", "- "）
      - 正の数値配列 [dash_pt, gap_pt, ...]（要素数 2 以上。奇数長は 2 倍して偶数化）
    """
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        if len(raw) < 2:
            raise ValueError(f"破線パターン配列は 2 要素以上で指定してください: {raw!r}")
        arr: List[float] = []
        for v in raw:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"破線パターン配列の要素は数値で指定してください: {v!r}")
            fv = float(v)
            if not math.isfinite(fv) or fv <= 0.0:
                raise ValueError(f"破線パターン配列の要素は正の有限値で指定してください: {v!r}")
            arr.append(round(fv, 4))
        return arr * 2 if (len(arr) % 2 == 1) else arr

    if not isinstance(raw, str):
        raise ValueError(f"linestyle は文字列または数値配列で指定してください: {raw!r}")

    s = raw.strip()
    low = s.lower()
    if low in NAMED_DASH_PATTERNS_PT:
        p = NAMED_DASH_PATTERNS_PT[low]
        return list(p) if p is not None else None

    if s and all(ch in _GP_DASH_CHARS for ch in raw):
        out: List[float] = []
        for ch in raw:
            if ch == ".":
                out.extend((2.0 * gp_scale_pt, 5.0 * gp_scale_pt))
            elif ch == "-":
                out.extend((10.0 * gp_scale_pt, 10.0 * gp_scale_pt))
            elif ch == "_":
                out.extend((20.0 * gp_scale_pt, 10.0 * gp_scale_pt))
            elif ch == " " and out:
                out[-1] += 10.0 * gp_scale_pt
        if len(out) >= 2:
            return [round(v, 4) for v in out]

    raise ValueError(
        f"未対応の linestyle です: {raw!r}（'solid'|'dashed'|'dotted'|'dashdot'、'.'/'-'/'_'/' ' 文字列、または [dash, gap] 配列）"
    )


def select_marker_indices(
    n_pts: int,
    *,
    marker_every: Optional[int] = None,
    marker_count: Optional[int] = None,
    marker_offset: int = 0,
) -> Tuple[List[int], bool]:
    """
    マーカーを描画するデータ点インデックス列と、線の下を白抜きするフラグを返す。
    gnuplot の pointinterval (pi) / pointnumber (pn) 互換で、負値指定時に clear_under=True。
    """
    if marker_every is not None and marker_count is not None:
        raise ValueError("marker_every（pointinterval）と marker_count（pointnumber）は同時指定できません。")
    if n_pts <= 0:
        return [], False

    if marker_every is not None:
        ev = int(marker_every)
        if ev == 0:
            raise ValueError("marker_every は 0 以外の整数で指定してください（負値で線抜き）。")
        clear_under = ev < 0
        step = abs(ev)
        off = int(marker_offset) % step
        return list(range(off, n_pts, step)), clear_under

    if marker_count is not None:
        mc = int(marker_count)
        if mc == 0:
            raise ValueError("marker_count は 0 以外の整数で指定してください（負値で線抜き）。")
        clear_under = mc < 0
        cnt = abs(mc)
        if cnt >= n_pts:
            return list(range(n_pts)), clear_under
        if cnt == 1:
            return [n_pts // 2], clear_under
        idxs = [int(round(k * (n_pts - 1) / (cnt - 1))) for k in range(cnt)]
        return idxs, clear_under

    return list(range(n_pts)), False


def expand_steps_path(
    xs: Sequence[float],
    ys: Sequence[float],
    gaps: Optional[Sequence[bool]] = None,
    mode: str = "steps",
) -> List[List[Tuple[float, float]]]:
    """
    (xs, ys) の折れ線を階段状の連続ポリライン群へ変換する。
    対数軸で視覚的に等間隔な histeps を描きたい場合は、変換後座標 (t_x, y) を渡す。
    """
    if mode not in VALID_STEP_MODES:
        raise ValueError(f"未対応のステップモードです: {mode!r}（候補: {VALID_STEP_MODES}）")
    n = len(xs)
    if n != len(ys):
        raise ValueError("xs と ys の長さが一致しません。")
    if gaps is not None and len(gaps) != n:
        raise ValueError("gaps と xs の長さが一致しません。")
    if n == 0:
        return []

    runs: List[Tuple[List[float], List[float]]] = []
    cx: List[float] = []
    cy: List[float] = []
    for i in range(n):
        if i > 0 and gaps is not None and gaps[i]:
            if cx:
                runs.append((cx, cy))
                cx, cy = [], []
        cx.append(float(xs[i]))
        cy.append(float(ys[i]))
    if cx:
        runs.append((cx, cy))

    out_polylines: List[List[Tuple[float, float]]] = []
    for rx, ry in runs:
        m = len(rx)
        if m == 1:
            out_polylines.append([(rx[0], ry[0])])
            continue
        pts: List[Tuple[float, float]] = []
        if mode == "steps":
            pts.append((rx[0], ry[0]))
            for i in range(1, m):
                pts.append((rx[i], ry[i - 1]))
                pts.append((rx[i], ry[i]))
        elif mode == "fsteps":
            pts.append((rx[0], ry[0]))
            for i in range(1, m):
                pts.append((rx[i - 1], ry[i]))
                pts.append((rx[i], ry[i]))
        else:  # histeps
            mids = [0.5 * (rx[i] + rx[i + 1]) for i in range(m - 1)]
            edges = [rx[0] - 0.5 * (rx[1] - rx[0])] + mids + [rx[m - 1] + 0.5 * (rx[m - 1] - rx[m - 2])]
            for i in range(m):
                pts.append((edges[i], ry[i]))
                pts.append((edges[i + 1], ry[i]))
        out_polylines.append(pts)
    return out_polylines


def compute_box_rects(
    xs: Sequence[float],
    ys: Sequence[float],
    *,
    baseline: float = 0.0,
    width: Optional[float] = None,
    width_rel: float = 0.8,
    widths: Optional[Sequence[float]] = None,
) -> List[Tuple[float, float, float, float]]:
    """
    棒グラフ（style='boxes'）の各矩形を (x0, x1, y_low, y_high) のリストで返す。
    幅の優先順位: widths[i]（列指定） > width（固定値） > 最小 x 間隔 × width_rel。
    """
    n = len(xs)
    if n != len(ys):
        raise ValueError("xs と ys の長さが一致しません。")
    if widths is not None and len(widths) != n:
        raise ValueError("widths と xs の長さが一致しません。")
    if n == 0:
        return []

    auto_w: Optional[float] = None
    if widths is None and width is None:
        uniq = sorted({float(x) for x in xs if math.isfinite(float(x))})
        diffs = [uniq[i + 1] - uniq[i] for i in range(len(uniq) - 1) if uniq[i + 1] - uniq[i] > 0.0]
        min_dx = min(diffs) if diffs else 1.0
        auto_w = min_dx * float(width_rel)

    rects: List[Tuple[float, float, float, float]] = []
    base = float(baseline)
    for i in range(n):
        xi, yi = float(xs[i]), float(ys[i])
        if not (math.isfinite(xi) and math.isfinite(yi)):
            continue
        if widths is not None and math.isfinite(float(widths[i])) and float(widths[i]) > 0.0:
            w = float(widths[i])
        elif width is not None:
            w = float(width)
        else:
            w = float(auto_w or 0.8)
        y_lo = min(base, yi)
        y_hi = max(base, yi)
        rects.append((xi - 0.5 * w, xi + 0.5 * w, y_lo, y_hi))
    return rects


def _interp_on_grid(xs: Sequence[float], ys: Sequence[float], x_query: float) -> float:
    if x_query <= xs[0]:
        return float(ys[0])
    if x_query >= xs[-1]:
        return float(ys[-1])
    j = bisect.bisect_right(xs, x_query)
    x0, x1 = float(xs[j - 1]), float(xs[j])
    y0, y1 = float(ys[j - 1]), float(ys[j])
    if abs(x1 - x0) < 1e-15:
        return 0.5 * (y0 + y1)
    t = (x_query - x0) / (x1 - x0)
    return y0 + t * (y1 - y0)


def _sort_dedup_xy(xs: Sequence[float], ys: Sequence[float]) -> Tuple[List[float], List[float]]:
    pairs = sorted(
        ((float(x), float(y)) for x, y in zip(xs, ys) if math.isfinite(float(x)) and math.isfinite(float(y))),
        key=lambda p: p[0],
    )
    if not pairs:
        return [], []
    out_x: List[float] = [pairs[0][0]]
    out_y: List[float] = [pairs[0][1]]
    for px, py in pairs[1:]:
        if abs(px - out_x[-1]) < 1e-15:
            out_y[-1] = py
        else:
            out_x.append(px)
            out_y.append(py)
    return out_x, out_y


def split_fill_polygons(
    xa: Sequence[float],
    ya: Sequence[float],
    xb: Sequence[float],
    yb: Sequence[float],
    *,
    where: str = "both",
) -> List[Dict[str, Any]]:
    """
    2 曲線 (xa, ya) と (xb, yb) の間の塗りつぶし領域を交点で厳密に分割し、
    'above'（ya > yb）と 'below'（ya < yb）の閉ポリゴン列を返す。
    ※ 対数軸・反転軸では、変換済みデータ座標 (t_x, t_y) を渡すと交点と上下判定が一致する。
    """
    if where not in VALID_FILL_WHERE:
        raise ValueError(f"未対応の where 指定です: {where!r}（候補: {VALID_FILL_WHERE}）")

    sxa, sya = _sort_dedup_xy(xa, ya)
    sxb, syb = _sort_dedup_xy(xb, yb)
    if len(sxa) < 2 or len(sxb) < 2:
        return []

    lo = max(sxa[0], sxb[0])
    hi = min(sxa[-1], sxb[-1])
    if lo >= hi:
        return []

    grid = sorted({lo, hi} | {x for x in sxa if lo < x < hi} | {x for x in sxb if lo < x < hi})
    ga = [_interp_on_grid(sxa, sya, x) for x in grid]
    gb = [_interp_on_grid(sxb, syb, x) for x in grid]

    polys: List[Dict[str, Any]] = []
    cur_kind: Optional[str] = None
    cur_top: List[Tuple[float, float]] = []
    cur_bot: List[Tuple[float, float]] = []

    def _flush() -> None:
        nonlocal cur_kind, cur_top, cur_bot
        if cur_kind is not None and len(cur_top) >= 2:
            if where == "both" or where == cur_kind:
                ring = cur_top + list(reversed(cur_bot))
                polys.append({"kind": cur_kind, "points": ring})
        cur_kind = None
        cur_top = []
        cur_bot = []

    eps = 1e-12 * max(1.0, max(abs(v) for v in ga + gb))
    for i in range(len(grid) - 1):
        x0, x1 = grid[i], grid[i + 1]
        a0, a1 = ga[i], ga[i + 1]
        b0, b1 = gb[i], gb[i + 1]
        d0, d1 = a0 - b0, a1 - b1

        if abs(d0) <= eps and abs(d1) <= eps:
            _flush()
            continue

        if (d0 > eps and d1 < -eps) or (d0 < -eps and d1 > eps):
            t = d0 / (d0 - d1)
            xc = x0 + t * (x1 - x0)
            yc = a0 + t * (a1 - a0)
            first_kind = "above" if d0 > 0.0 else "below"
            second_kind = "below" if d0 > 0.0 else "above"
            if cur_kind != first_kind:
                _flush()
                cur_kind = first_kind
                cur_top = [(x0, a0)]
                cur_bot = [(x0, b0)]
            cur_top.append((xc, yc))
            cur_bot.append((xc, yc))
            _flush()
            cur_kind = second_kind
            cur_top = [(xc, yc), (x1, a1)]
            cur_bot = [(xc, yc), (x1, b1)]
        else:
            seg_kind = "above" if (d0 + d1) > 0.0 else "below"
            if cur_kind != seg_kind:
                _flush()
                cur_kind = seg_kind
                cur_top = [(x0, a0)]
                cur_bot = [(x0, b0)]
            cur_top.append((x1, a1))
            cur_bot.append((x1, b1))

    _flush()
    return polys


def _hatch_lines_for_dir(
    poly: Sequence[Tuple[float, float]],
    nx: float,
    ny: float,
    tx: float,
    ty: float,
    spacing_mm: float,
) -> List[List[float]]:
    projs = [nx * p[0] + ny * p[1] for p in poly]
    c_min, c_max = min(projs), max(projs)
    if c_max - c_min < 1e-6:
        return []

    n = len(poly)
    segs: List[List[float]] = []
    k0 = math.floor(c_min / spacing_mm)
    k1 = math.ceil(c_max / spacing_mm)
    for k in range(k0, k1 + 1):
        c = k * spacing_mm
        hits: List[float] = []
        for i in range(n):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % n]
            d0 = nx * x0 + ny * y0 - c
            d1 = nx * x1 + ny * y1 - c
            if (d0 <= 0.0 < d1) or (d1 <= 0.0 < d0):
                frac = d0 / (d0 - d1)
                px = x0 + frac * (x1 - x0)
                py = y0 + frac * (y1 - y0)
                hits.append(tx * px + ty * py)
        if len(hits) < 2:
            continue
        hits.sort()
        for m in range(0, len(hits) - 1, 2):
            s0, s1 = hits[m], hits[m + 1]
            if s1 - s0 < 1e-4:
                continue
            ax = nx * c + tx * s0
            ay = ny * c + ty * s0
            bx = nx * c + tx * s1
            by = ny * c + ty * s1
            segs.append([round(ax, 4), round(ay, 4), round(bx, 4), round(by, 4)])
    return segs


def build_hatch_segments(
    poly_mm: Sequence[Tuple[float, float]],
    mode: str = "slash",
    spacing_mm: float = 1.8,
) -> List[List[float]]:
    """
    閉ポリゴン（Typst 画面座標 mm、y は下向き正）をハッチング線分 [x0, y0, x1, y1] に切り抜く。
    Typst バージョン間の pattern / tiling 差異に依存せず描画できる。
    """
    if mode not in VALID_HATCH_MODES:
        raise ValueError(f"未対応のハッチングモードです: {mode!r}（候補: {VALID_HATCH_MODES}）")
    if mode == "none" or len(poly_mm) < 3:
        return []
    if spacing_mm <= 0.0:
        raise ValueError("hatch spacing_mm は正の数値で指定してください。")

    inv_sqrt2 = 1.0 / math.sqrt(2.0)
    out: List[List[float]] = []
    # y 下向き座標系で '/' は x+y=const（法線 (1,1)/√2、接線 (1,-1)/√2）
    if mode in ("slash", "cross"):
        out.extend(_hatch_lines_for_dir(poly_mm, inv_sqrt2, inv_sqrt2, inv_sqrt2, -inv_sqrt2, spacing_mm))
    # y 下向き座標系で '\' は y-x=const（法線 (-1,1)/√2、接線 (1,1)/√2）
    if mode in ("backslash", "cross"):
        out.extend(_hatch_lines_for_dir(poly_mm, -inv_sqrt2, inv_sqrt2, inv_sqrt2, inv_sqrt2, spacing_mm))
    if mode == "h":
        out.extend(_hatch_lines_for_dir(poly_mm, 0.0, 1.0, 1.0, 0.0, spacing_mm))
    if mode == "v":
        out.extend(_hatch_lines_for_dir(poly_mm, 1.0, 0.0, 0.0, 1.0, spacing_mm))
    return out


def interpolate_cmap_rgb(
    t: float,
    stops: Sequence[Tuple[float, Tuple[int, int, int]]],
) -> Tuple[int, int, int]:
    u = max(0.0, min(1.0, float(t)))
    if u <= stops[0][0]:
        return stops[0][1]
    if u >= stops[-1][0]:
        return stops[-1][1]
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        if p0 <= u <= p1:
            if p1 - p0 < 1e-12:
                return c1
            f = (u - p0) / (p1 - p0)
            return (
                int(round(c0[0] + f * (c1[0] - c0[0]))),
                int(round(c0[1] + f * (c1[1] - c0[1]))),
                int(round(c0[2] + f * (c1[2] - c0[2]))),
            )
    return stops[-1][1]


def _normalize_scalar(v: float, lo: float, hi: float, norm: str) -> Optional[float]:
    if not math.isfinite(v):
        return None
    if norm == "log":
        if v <= 0.0 or lo <= 0.0 or hi <= lo:
            return None
        return (math.log10(v) - math.log10(lo)) / max(math.log10(hi) - math.log10(lo), 1e-15)
    if hi <= lo:
        return 0.5
    return (v - lo) / (hi - lo)


def resolve_variable_colors(
    values: Sequence[Any],
    *,
    mode: str = "auto",
    palette: Optional[Sequence[str]] = None,
    cmap_stops: Optional[Sequence[Tuple[float, Tuple[int, int, int]]]] = None,
    clim: Optional[Tuple[float, float]] = None,
    norm: str = "linear",
    palette_base: int = 0,
    fallback_color: str = "#282828",
) -> Tuple[List[str], str, Optional[Tuple[float, float]]]:
    """
    点／セグメントごとの色配列 (#RRGGBB) を解決する。
    戻り値: (hex_colors, resolved_mode, used_clim)
    """
    if mode not in ("auto", "hex", "palette", "cmap"):
        raise ValueError(f"未対応の color_mode です: {mode!r}（候補: auto | hex | palette | cmap）")

    resolved = mode
    if resolved == "auto":
        non_empty = [v for v in values if v is not None and str(v).strip() != ""]
        if non_empty and all(isinstance(v, str) and v.strip().startswith("#") for v in non_empty[: min(5, len(non_empty))]):
            resolved = "hex"
        elif cmap_stops is not None or clim is not None:
            resolved = "cmap"
        else:
            nums: List[float] = []
            for v in non_empty:
                try:
                    fv = float(v)
                except (TypeError, ValueError):
                    break
                if math.isfinite(fv):
                    nums.append(fv)
            if nums and all(abs(x - round(x)) < 1e-9 for x in nums) and palette:
                resolved = "palette"
            else:
                resolved = "cmap"

    if resolved == "hex":
        out: List[str] = []
        for v in values:
            s = str(v).strip() if v is not None else ""
            if _HEX_COLOR_RE.match(s):
                r, g, b, a = _parse_hex_rgb(s)
                out.append(f"#{r:02X}{g:02X}{b:02X}" + (f"{a:02X}" if a is not None else ""))
            else:
                out.append(fallback_color)
        return out, "hex", None

    if resolved == "palette":
        pal = list(palette) if palette else [fallback_color]
        out = []
        for v in values:
            try:
                idx = int(round(float(v))) - palette_base
                out.append(pal[idx % len(pal)])
            except (TypeError, ValueError):
                out.append(fallback_color)
        return out, "palette", None

    # cmap モード
    stops = list(cmap_stops) if cmap_stops else [
        (0.0, (68, 1, 84)),
        (0.25, (59, 82, 139)),
        (0.5, (33, 145, 140)),
        (0.75, (94, 201, 98)),
        (1.0, (253, 231, 37)),
    ]
    parsed_nums: List[float] = []
    for v in values:
        try:
            fv = float(v)
        except (TypeError, ValueError):
            fv = math.nan
        parsed_nums.append(fv)

    finite = [x for x in parsed_nums if math.isfinite(x) and (norm != "log" or x > 0.0)]
    if clim is not None:
        lo, hi = float(clim[0]), float(clim[1])
    elif not finite:
        lo, hi = (0.1, 1.0) if norm == "log" else (0.0, 1.0)
    elif norm == "diverging-zero":
        amax = max(abs(x) for x in finite)
        lo, hi = (-amax, amax) if amax > 0.0 else (-1.0, 1.0)
    else:
        lo, hi = min(finite), max(finite)
        if lo == hi:
            lo, hi = (lo * 0.5, hi * 2.0) if norm == "log" else (lo - 0.5, hi + 0.5)

    out = []
    for x in parsed_nums:
        u = _normalize_scalar(x, lo, hi, norm)
        if u is None:
            out.append(fallback_color)
        else:
            r, g, b = interpolate_cmap_rgb(u, stops)
            out.append(f"#{r:02X}{g:02X}{b:02X}")
    return out, "cmap", (lo, hi)


def resolve_variable_sizes(
    values: Sequence[float],
    *,
    mode: str = "auto",
    size_range: Optional[Tuple[float, float]] = None,
    size_lim: Optional[Tuple[float, float]] = None,
    scale: float = 1.0,
    fallback_pt: float = 3.5,
) -> List[float]:
    """
    点ごとのマーカー直径（pt）を解決する。
      - direct: 値をそのまま直径 pt として扱う（× scale）
      - scaled: [vmin, vmax] を size_range = [min_pt, max_pt] へ線形写像
      - area  : 値が面積に比例するよう sqrt 写像
    """
    if mode not in ("auto", "direct", "scaled", "area"):
        raise ValueError(f"未対応の size_mode です: {mode!r}（候補: auto | direct | scaled | area）")

    resolved = ("scaled" if size_range is not None else "direct") if mode == "auto" else mode
    if resolved == "direct":
        out: List[float] = []
        for v in values:
            fv = float(v)
            if math.isfinite(fv) and fv > 0.0:
                out.append(round(fv * float(scale), 3))
            else:
                out.append(fallback_pt)
        return out

    r_lo, r_hi = (float(size_range[0]), float(size_range[1])) if size_range else (2.0, 8.0)
    finite = [float(v) for v in values if math.isfinite(float(v)) and (resolved != "area" or float(v) >= 0.0)]
    if size_lim is not None:
        v_lo, v_hi = float(size_lim[0]), float(size_lim[1])
    elif not finite:
        return [fallback_pt for _ in values]
    else:
        v_lo, v_hi = min(finite), max(finite)
    if v_hi <= v_lo:
        mid = 0.5 * (r_lo + r_hi)
        return [round(mid, 3) for _ in values]

    out = []
    for v in values:
        fv = float(v)
        if not math.isfinite(fv):
            out.append(fallback_pt)
            continue
        if resolved == "area":
            s_lo = math.sqrt(max(0.0, v_lo))
            s_hi = math.sqrt(max(0.0, v_hi))
            s_cur = math.sqrt(max(0.0, fv))
            u = (s_cur - s_lo) / max(s_hi - s_lo, 1e-15)
        else:
            u = (fv - v_lo) / (v_hi - v_lo)
        u = max(0.0, min(1.0, u))
        out.append(round((r_lo + u * (r_hi - r_lo)) * float(scale), 3))
    return out