from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

from .data import compile_func_expr, parse_row_spec
from .raster import parse_custom_cmap
from .styles_ext import VALID_FILL_WHERE, parse_dash_pattern
from .theme import (
    VALID_ANNOT_TYPES,
    VALID_BATCH_EXECUTORS,
    VALID_BIN_DTYPES,
    VALID_BIN_ENDIANS,
    VALID_BIN_FORMATS,
    VALID_BIN_ORDERS,
    VALID_CMAP_INTERPS,
    VALID_CMAP_NORMS,
    VALID_COLORBAR_POSITIONS,
    VALID_COLORMAPS,
    VALID_COLOR_MODES,
    VALID_COORDS,
    VALID_DELIMITERS,
    VALID_ERR_MODES,
    VALID_GRID_MODES,
    VALID_HALIGNS,
    VALID_HATCH_MODES,
    VALID_LABEL_ALIGNS,
    VALID_LABEL_SIDES,
    VALID_LEGEND_ANCHORS,
    VALID_LEGEND_POSITIONS,
    VALID_LINESTYLES,
    VALID_LOG_FORMATS,
    VALID_MARKERS,
    VALID_MATRIX_NORMALIZE,
    VALID_OUTPUT_FORMATS,
    VALID_SAMPLINGS,
    VALID_SCALES,
    VALID_SIZE_MODES,
    VALID_STYLES,
    VALID_TIME_SOURCES,
    VALID_VALIGNS,
    VALID_VECTOR_ANCHORS,
    VALID_X_AXES,
    VALID_Y_AXES,
    resolve_theme,
)

_DELIM_ALIASES = {
    "auto": "auto",
    "comma": "comma",
    ",": "comma",
    "tab": "tab",
    "\t": "tab",
    "\\t": "tab",
    "semicolon": "semicolon",
    ";": "semicolon",
    "whitespace": "whitespace",
    "space": "whitespace",
    "ws": "whitespace",
}

_VALID_INSET_ANCHORS = ("bottom-left", "bottom-right", "top-left", "top-right")
_VALID_TIME_INDEX_FROM = ("order", "filename")
_VALID_VIDEO_FORMATS = (".mp4", ".mov", ".mkv", ".webm", ".gif")

_LW_KEYS = ("lw", "linewidth", "line_width_pt")
_ROW_RANGE_KEYS = ("row_start", "row_end", "every")
_FIELD_DEFAULT_KEYS = ("file", "delimiter", "has_header")
_MARKER_THIN_KEYS = ("marker_every", "marker_count")
_X_ERR_ASYM_KEYS = ("x_err_low", "x_err_high")
_Y_ERR_ASYM_KEYS = ("y_err_low", "y_err_high")

_VALID_DEFAULT_KEYS = frozenset({
    "file", "delimiter", "has_header",
    "x", "y", "x_err", "y_err",
    "x_err_low", "x_err_high", "y_err_low", "y_err_high", "err_mode",
    "rows", "row_start", "row_end", "every",
    "x_axis", "y_axis",
    "style", "linestyle", "marker", "color",
    "lw", "linewidth", "line_width_pt",
    "marker_size_pt", "marker_every", "marker_count", "marker_offset",
    "box_baseline", "box_width", "box_width_rel", "box_width_col",
    "fill_alpha", "box_border", "box_border_color", "hatch", "hatch_spacing_mm",
    "color_col", "color_mode", "color_cmap", "color_clim",
    "color_norm", "color_palette_base", "color_reverse",
    "size_col", "size_mode", "size_range", "size_lim", "size_scale",
})
_DATA_ONLY_DEFAULT_KEYS = frozenset({
    "file", "delimiter", "has_header",
    "x", "y", "x_err", "y_err",
    "x_err_low", "x_err_high", "y_err_low", "y_err_high", "err_mode",
    "rows", "row_start", "row_end", "every",
    "box_width_col",
    "color_col", "color_mode", "color_cmap", "color_clim",
    "color_norm", "color_palette_base", "color_reverse",
    "size_col", "size_mode", "size_range", "size_lim", "size_scale",
})
_FUNC_FORBIDDEN_KEYS = (
    "rows", "row_start", "row_end", "every",
    "x_err", "y_err", "x_err_low", "x_err_high", "y_err_low", "y_err_high", "err_mode",
    "delimiter", "has_header", "box_width_col",
    "color_col", "color_mode", "color_cmap", "color_clim",
    "color_norm", "color_palette_base", "color_reverse",
    "size_col", "size_mode", "size_range", "size_lim", "size_scale",
)
_MATRIX_ONLY_KEYS = (
    "transpose", "nonuniform", "skip_rows", "dx", "dy", "origin",
    "normalize", "z_scale", "z_offset",
)
_SPINE_SIDES = ("left", "right", "top", "bottom")
_VALID_CONTOUR_EXTEND = ("neither", "both", "min", "max")
_BINARY_EXTS = (".bin", ".raw", ".f32", ".f64")
_COLORMAP_PASSTHROUGH_KEYS = frozenset({
    "name", "file", "x", "y", "z", "x_axis", "y_axis", "axis",
    "delimiter", "has_header",
    "cmap", "colors", "stops", "reverse", "norm", "clim", "alpha",
    "interpolation", "colorbar", "colorbar_position", "colorbar_label", "colorbar_unit",
    "colorbar_ticks", "colorbar_tick_step", "colorbar_tick_values", "colorbar_tick_labels",
    "raster_dpi",
    "binary", "format", "bin_format", "dtype", "endian", "shape", "order",
    "x_range", "y_range", "x_file", "y_file", "record_cols",
    "skip_bytes", "fortran_record", "flip_x", "flip_y", "nan_value",
    *_MATRIX_ONLY_KEYS,
})
_THEME_OVERRIDE_KEYS = (
    "width_mm", "height_mm", "margin",
    "font_family", "font_body", "font_math", "font_weight", "math_mode",
    "font_size_pt", "tick_size_pt", "legend_size_pt", "min_font_pt",
    "title_size_pt", "title_align", "annot_size_pt",
    "frame_stroke_pt", "tick_len_mm", "minor_tick_scale", "minor_tick_stroke_scale",
    "grid_major_color", "grid_major_width_pt", "grid_major_style",
    "grid_minor_color", "grid_minor_width_pt", "grid_minor_style",
    "marker_size_pt", "marker_stroke_pt", "error_bar_width_pt", "error_cap_mm",
    "colorbar_width_mm", "colorbar_gap_mm", "cmap_raster_dpi",
    "vector_head_mm", "vector_head_angle_deg", "vector_line_width_pt",
    "frame_color", "palette", "png_dpi",
    "xtick_pad_mm", "ytick_pad_mm", "xlabel_gap_mm", "ylabel_gap_mm",
)
_PANEL_THEME_KEYS = tuple(k for k in _THEME_OVERRIDE_KEYS if k not in ("width_mm", "png_dpi"))
_PLOT_SECTION_KEYS = ("series", "colormap", "contour", "vector", "fill", "annotate", "inset")
_VALID_SHARED_LEGEND_POS = ("none", "top", "bottom", "left", "right")
_VALID_PANEL_LABEL_MODES = ("auto", "paren-lower", "paren-upper", "alpha", "lower", "alpha-upper", "upper", "none")
_VALID_PANEL_LABEL_POS = ("outer-top-left", "top-left", "inner-top-left", "inner-top-right")


def _is_finite_num(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(float(val))


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


_HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")


def _normalize_minor_ticks(raw_val: Any, ctx: str) -> Union[bool, int]:
    if isinstance(raw_val, bool):
        return raw_val
    if _is_int(raw_val):
        iv = int(raw_val)
        if not (0 <= iv <= 100):
            raise SystemExit(f"エラー: {ctx} は 0〜100 の整数（または true / false）で指定してください。")
        return False if iv <= 1 else iv
    raise SystemExit(f"エラー: {ctx} は true / false または 0〜100 の整数で指定してください（gnuplot準拠: N で主目盛間を N 等分）。")


def _normalize_optional_alpha(raw_val: Any, ctx: str) -> Optional[float]:
    if raw_val is None:
        return None
    if not _is_finite_num(raw_val) or not (0.0 <= float(raw_val) <= 1.0):
        raise SystemExit(f"エラー: {ctx} は 0.0〜1.0 の数値で指定してください。")
    return float(raw_val)


def _strip_brackets(raw: Any) -> str:
    s = str(raw).strip()
    if len(s) >= 2 and s.startswith("[") and s.endswith("]"):
        return s[1:-1].strip()
    return s


def _extract_line_width(raw: Dict[str, Any], ctx: str) -> Optional[float]:
    keys = [k for k in _LW_KEYS if k in raw and raw[k] is not None]
    if len(keys) > 1:
        raise SystemExit(
            f"エラー: {ctx} で {', '.join(keys)} が同時指定されています。いずれか1つだけ指定してください。"
        )
    if not keys:
        return None
    if not _is_finite_num(raw[keys[0]]):
        raise SystemExit(f"エラー: {ctx}.{keys[0]} は正の数値（pt）で指定してください。")
    val = float(raw[keys[0]])
    if val <= 0:
        raise SystemExit(f"エラー: {ctx}.{keys[0]} は正の値（pt）で指定してください。")
    return val


def _normalize_linestyle(raw_val: Any, ctx: str) -> Any:
    if raw_val is None:
        return "solid"
    if isinstance(raw_val, str):
        low = raw_val.strip().lower()
        if low in VALID_LINESTYLES:
            return low
    try:
        arr = parse_dash_pattern(raw_val)
    except ValueError as exc:
        raise SystemExit(f"エラー: {ctx}.linestyle が不正です: {exc}")
    return "solid" if arr is None else arr


def _normalize_delimiter(raw_val: Any, ctx: str) -> str:
    if raw_val is None:
        return "auto"
    key = str(raw_val).strip().lower() if str(raw_val) != "\t" else "\t"
    if key in _DELIM_ALIASES:
        return _DELIM_ALIASES[key]
    raise SystemExit(
        f"エラー: {ctx}.delimiter='{raw_val}' は不正です（候補: {VALID_DELIMITERS} または ',', '\\t', ';'）。"
    )


def _normalize_grid(raw_grid: Any, ctx: str) -> str:
    if isinstance(raw_grid, bool):
        return "major" if raw_grid else "none"
    grid = str(raw_grid).strip().lower()
    if grid not in VALID_GRID_MODES:
        raise SystemExit(
            f"エラー: {ctx}.grid='{raw_grid}' は不正です（候補: {VALID_GRID_MODES} または true/false）。"
        )
    return grid


def _parse_pair(raw_val: Any, ctx: str, positive: bool = False) -> List[float]:
    if not (isinstance(raw_val, list) and len(raw_val) == 2):
        raise SystemExit(f"エラー: {ctx} は [x, y] の2要素配列で指定してください。")
    if not (_is_finite_num(raw_val[0]) and _is_finite_num(raw_val[1])):
        raise SystemExit(f"エラー: {ctx} の各要素は有限の数値で指定してください。")
    a, b = float(raw_val[0]), float(raw_val[1])
    if positive and (a <= 0 or b <= 0):
        raise SystemExit(f"エラー: {ctx} は両方とも正の値で指定してください。")
    return [a, b]


def _parse_lim(raw_lim: Any, ctx: str, scale: str = "linear") -> Optional[List[float]]:
    if raw_lim is None:
        return None
    if not (
        isinstance(raw_lim, list)
        and len(raw_lim) == 2
        and _is_finite_num(raw_lim[0])
        and _is_finite_num(raw_lim[1])
        and float(raw_lim[0]) < float(raw_lim[1])
    ):
        raise SystemExit(f"エラー: {ctx} は [最小, 最大]（最小 < 最大）で指定してください。")
    lim = [float(raw_lim[0]), float(raw_lim[1])]
    if scale == "log" and (lim[0] <= 0.0 or lim[1] <= 0.0):
        raise SystemExit(f"エラー: 対数軸 {ctx} は正の値で指定してください（指定値: {lim}）。")
    return lim


def _parse_axis_lim(
    raw_lim: Any, ctx: str, scale: str = "linear"
) -> Tuple[Optional[List[float]], bool]:
    if raw_lim is None:
        return None, False
    if not (
        isinstance(raw_lim, list)
        and len(raw_lim) == 2
        and _is_finite_num(raw_lim[0])
        and _is_finite_num(raw_lim[1])
    ):
        raise SystemExit(f"エラー: {ctx} は数値 2 要素の配列 [a, b] で指定してください。")
    a, b = float(raw_lim[0]), float(raw_lim[1])
    if a == b:
        raise SystemExit(f"エラー: {ctx} の両端が同じ値です（指定値: {raw_lim}）。")
    if scale == "log" and (a <= 0.0 or b <= 0.0):
        raise SystemExit(f"エラー: 対数軸 {ctx} は両方とも正の値で指定してください（指定値: {raw_lim}）。")
    if a > b:
        return [b, a], True
    return [a, b], False


def _parse_manual_ticks(
    raw: Dict[str, Any],
    val_key: str,
    lbl_key: str,
    ctx: str,
    scale: str = "linear",
) -> Tuple[Optional[List[float]], Optional[List[str]]]:
    raw_vals = raw.get(val_key)
    raw_lbls = raw.get(lbl_key)
    if raw_lbls is not None and raw_vals is None:
        raise SystemExit(f"エラー: {ctx}.{lbl_key} を使う場合は {ctx}.{val_key} も指定してください。")
    if raw_vals is None:
        return None, None
    if not isinstance(raw_vals, list) or not raw_vals:
        raise SystemExit(f"エラー: {ctx}.{val_key} は1個以上の数値配列で指定してください。")
    vals: List[float] = []
    for item in raw_vals:
        if not _is_finite_num(item):
            raise SystemExit(f"エラー: {ctx}.{val_key} の各要素は有限の数値で指定してください（指定値: {item!r}）。")
        fv = float(item)
        if scale == "log" and fv <= 0.0:
            raise SystemExit(f"エラー: 対数軸 {ctx}.{val_key} は正の値で指定してください（指定値: {fv:g}）。")
        vals.append(fv)

    lbls: Optional[List[str]] = None
    if raw_lbls is not None:
        if not isinstance(raw_lbls, list) or len(raw_lbls) != len(vals):
            raise SystemExit(
                f"エラー: {ctx}.{lbl_key} の要素数は {ctx}.{val_key}（{len(vals)}個）と同じにしてください。"
            )
        lbls = [str(x) for x in raw_lbls]
    return vals, lbls


def _parse_axis_pair(raw: Dict[str, Any], ctx: str) -> Tuple[str, str]:
    x_name = str(raw.get("x_axis", "x")).strip().lower()
    y_name = str(raw.get("y_axis", "y")).strip().lower()
    if "axis" in raw and raw["axis"] is not None:
        ax_s = str(raw["axis"]).strip().lower()
        if ax_s in VALID_X_AXES:
            if "x_axis" not in raw:
                x_name = ax_s
        elif ax_s in VALID_Y_AXES:
            if "y_axis" not in raw:
                y_name = ax_s
        else:
            raise SystemExit(
                f"エラー: {ctx}.axis='{raw['axis']}' は不正です（候補: 'x' / 'x2' / 'y' / 'y2'）。"
            )
    if x_name not in VALID_X_AXES:
        raise SystemExit(f"エラー: {ctx}.x_axis='{x_name}' は不正です（候補: {VALID_X_AXES}）。")
    if y_name not in VALID_Y_AXES:
        raise SystemExit(f"エラー: {ctx}.y_axis='{y_name}' は不正です（候補: {VALID_Y_AXES}）。")
    return x_name, y_name


def _parse_row_options(raw: Dict[str, Any], ctx: str) -> Dict[str, Any]:
    rows_str: Optional[str] = None
    if "rows" in raw and raw["rows"] is not None:
        if any(k in raw and raw[k] is not None for k in _ROW_RANGE_KEYS):
            raise SystemExit(
                f"エラー: {ctx} では 'rows' と 'row_start'/'row_end'/'every' を同時指定できません。"
            )
        rows_raw = str(raw["rows"]).strip()
        groups = [g.strip() for g in rows_raw.split("|")]
        if not groups or any(not g for g in groups):
            raise SystemExit(
                f"エラー: {ctx}.rows='{rows_raw}' に空の区間があります（例: '1:3|4:7|8:11'）。"
            )
        for g in groups:
            parse_row_spec(g)
        rows_str = "|".join(groups)

    every: Optional[int] = None
    if "every" in raw and raw["every"] is not None:
        if not _is_int(raw["every"]) or raw["every"] < 1:
            raise SystemExit(f"エラー: {ctx}.every は 1 以上の整数を指定してください。")
        every = int(raw["every"])

    return {
        "rows": rows_str,
        "row_start": int(raw["row_start"]) if raw.get("row_start") is not None else None,
        "row_end": int(raw["row_end"]) if raw.get("row_end") is not None else None,
        "every": every,
    }


def _resolve_file_path(raw_file: Any, base_dir: Path, allow_template: bool = False) -> Any:
    s = str(raw_file)
    if allow_template and "{" in s and "}" in s:
        return s
    p = Path(s)
    return p.resolve() if p.is_absolute() else (base_dir / p).resolve()


def _parse_aspect_ratio(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, str):
        key = raw.strip().lower()
        if key == "square":
            return 1.0
        if key == "golden":
            return (5.0 ** 0.5 - 1.0) / 2.0
        try:
            val = float(key)
        except ValueError:
            raise SystemExit(
                f"エラー: aspect_ratio='{raw}' は不正です（正の数値、または 'square' / 'golden' を指定）。"
            )
    elif _is_finite_num(raw):
        val = float(raw)
    else:
        raise SystemExit(f"エラー: aspect_ratio='{raw}' は不正です。")
    if val <= 0:
        raise SystemExit("エラー: aspect_ratio は正の値を指定してください（例: 0.65, 1.0, 'golden'）。")
    return val


def _validate_cmap_ref(
    raw_val: Any,
    ctx: str,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
) -> str:
    cname = str(raw_val).strip().lower()
    base = cname[:-2] if cname.endswith("_r") else cname
    is_custom = bool(custom_cmaps and base in custom_cmaps)
    if base not in VALID_COLORMAPS and not is_custom:
        raise SystemExit(
            f"エラー: {ctx}='{raw_val}' は不正です（組み込み: {VALID_COLORMAPS}、または [colormaps.*] 定義名）。"
        )
    return cname


def _parse_var_color_options(
    raw: Dict[str, Any],
    ctx: str,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
) -> Dict[str, Any]:
    color_mode = str(raw.get("color_mode", "auto")).strip().lower()
    if color_mode not in VALID_COLOR_MODES:
        raise SystemExit(f"エラー: {ctx}.color_mode='{color_mode}' は不正です（候補: {VALID_COLOR_MODES}）。")
    color_norm = str(raw.get("color_norm", "linear")).strip().lower()
    if color_norm not in VALID_CMAP_NORMS:
        raise SystemExit(f"エラー: {ctx}.color_norm='{color_norm}' は不正です（候補: {VALID_CMAP_NORMS}）。")
    color_cmap: Optional[str] = None
    if raw.get("color_cmap") is not None:
        color_cmap = _validate_cmap_ref(raw["color_cmap"], f"{ctx}.color_cmap", custom_cmaps)
    color_clim = _parse_lim(
        raw.get("color_clim"), f"{ctx}.color_clim", scale="log" if color_norm == "log" else "linear"
    )
    pal_base = raw.get("color_palette_base", 0)
    if not _is_int(pal_base):
        raise SystemExit(f"エラー: {ctx}.color_palette_base は整数で指定してください。")
    return {
        "color_col": raw.get("color_col"),
        "color_mode": color_mode,
        "color_cmap": color_cmap,
        "color_clim": color_clim,
        "color_norm": color_norm,
        "color_palette_base": int(pal_base),
        "color_reverse": bool(raw.get("color_reverse", False)),
    }


def _normalize_spines(raw: Any, ctx: str = "figure.spines") -> Dict[str, bool]:
    if raw is None:
        return {s: True for s in _SPINE_SIDES}
    if isinstance(raw, bool):
        return {s: raw for s in _SPINE_SIDES}
    if _is_int(raw):
        if not (0 <= raw <= 15):
            raise SystemExit(f"エラー: {ctx} のビットマスクは 0〜15 の整数で指定してください（指定値: {raw}）。")
        return {
            "bottom": bool(raw & 1),
            "left": bool(raw & 2),
            "top": bool(raw & 4),
            "right": bool(raw & 8),
        }
    if isinstance(raw, list):
        out = {s: False for s in _SPINE_SIDES}
        for item in raw:
            key = str(item).strip().lower()
            if key not in _SPINE_SIDES:
                raise SystemExit(f"エラー: {ctx} に未対応の辺 '{item}' があります（候補: {_SPINE_SIDES}）。")
            out[key] = True
        return out
    if isinstance(raw, dict):
        out = {s: True for s in _SPINE_SIDES}
        for k, v in raw.items():
            key = str(k).strip().lower()
            if key not in _SPINE_SIDES:
                raise SystemExit(f"エラー: {ctx} に未対応の辺 '{k}' があります（候補: {_SPINE_SIDES}）。")
            if not isinstance(v, bool):
                raise SystemExit(f"エラー: {ctx}.{k} は true または false で指定してください。")
            out[key] = v
        return out
    raise SystemExit(
        f"エラー: {ctx} は bool・辺名配列（['left', 'bottom']）・テーブル・整数（0〜15）で指定してください。"
    )


def _normalize_zero_line(raw: Any, ctx: str) -> Dict[str, Any]:
    if raw is None or raw is False:
        return {"enabled": False, "color": None, "line_width_pt": None, "linestyle": "solid", "alpha": 0.6}
    if raw is True:
        return {"enabled": True, "color": None, "line_width_pt": None, "linestyle": "solid", "alpha": 0.6}
    if not isinstance(raw, dict):
        raise SystemExit(f"エラー: {ctx}.zero_line は true/false またはテーブル形式で指定してください。")
    alpha = raw.get("alpha", 0.6)
    if not _is_finite_num(alpha) or not (0.0 <= float(alpha) <= 1.0):
        raise SystemExit(f"エラー: {ctx}.zero_line.alpha は 0.0〜1.0 の数値で指定してください。")
    return {
        "enabled": bool(raw.get("enabled", True)),
        "color": raw.get("color"),
        "line_width_pt": _extract_line_width(raw, f"{ctx}.zero_line"),
        "linestyle": _normalize_linestyle(raw.get("linestyle", "solid"), f"{ctx}.zero_line"),
        "alpha": float(alpha),
    }


def _normalize_axis(
    raw: Dict[str, Any],
    default_ticks: int,
    axis_name: str,
    is_secondary: bool = False,
    section_present: bool = True,
) -> Dict[str, Any]:
    enabled = bool(raw.get("enabled", section_present)) if is_secondary else True
    scale = str(raw.get("scale", "linear")).strip().lower()
    if scale not in VALID_SCALES:
        raise SystemExit(f"エラー: axes.{axis_name}.scale='{scale}' は不正です（候補: {VALID_SCALES}）。")

    lim, lim_rev = _parse_axis_lim(raw.get("lim"), f"axes.{axis_name}.lim", scale=scale)
    reversed_flag = bool(raw.get("reverse", False)) or lim_rev

    tick_step = raw.get("tick_step")
    if tick_step is not None:
        if not _is_finite_num(tick_step) or float(tick_step) <= 0:
            raise SystemExit(f"エラー: axes.{axis_name}.tick_step は正の数値を指定してください。")
        tick_step = float(tick_step)

    tick_values, tick_labels = _parse_manual_ticks(
        raw, "tick_values", "tick_labels", f"axes.{axis_name}", scale=scale
    )
    if tick_step is not None and tick_values is not None:
        raise SystemExit(f"エラー: axes.{axis_name} で 'tick_step' と 'tick_values' は同時指定できません。")

    tick_pad_mm: Optional[float] = None
    if raw.get("tick_pad_mm") is not None:
        if not _is_finite_num(raw["tick_pad_mm"]) or float(raw["tick_pad_mm"]) < 0:
            raise SystemExit(f"エラー: axes.{axis_name}.tick_pad_mm は 0 以上の数値（mm）で指定してください。")
        tick_pad_mm = float(raw["tick_pad_mm"])

    grid = _normalize_grid(raw.get("grid", "none"), f"axes.{axis_name}")
    log_format = str(raw.get("log_format", "power")).strip().lower()
    if log_format not in VALID_LOG_FORMATS:
        raise SystemExit(f"エラー: axes.{axis_name}.log_format='{log_format}' は不正です（候補: {VALID_LOG_FORMATS}）。")

    return {
        "enabled": enabled,
        "label": str(raw.get("label", "")),
        "unit": _strip_brackets(raw.get("unit", "")),
        "show_unit": bool(raw.get("show_unit", True)),
        "show_tick_labels": bool(raw.get("show_tick_labels", True)),
        "scale": scale,
        "lim": lim,
        "reverse": reversed_flag,
        "ticks": int(raw.get("ticks", default_ticks)),
        "tick_step": tick_step,
        "tick_values": tick_values,
        "tick_labels": tick_labels,
        "minor_ticks": _normalize_minor_ticks(raw.get("minor_ticks", True), f"axes.{axis_name}.minor_ticks"),
        "grid": grid,
        "log_format": log_format,
        "tick_pad_mm": tick_pad_mm,
        "zero_line": _normalize_zero_line(raw.get("zero_line"), f"axes.{axis_name}"),
    }


def _normalize_series(
    raw: Dict[str, Any],
    base_dir: Path,
    idx: int,
    allow_template: bool = False,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
) -> Dict[str, Any]:
    ctx = f"series[{idx}]"
    has_file = "file" in raw and raw["file"] is not None
    has_func = "func" in raw and raw["func"] is not None
    if has_file == has_func:
        raise SystemExit(f"エラー: {ctx} には 'file' または 'func' のどちらか一方を指定してください。")

    style = str(raw.get("style", "lines")).strip().lower()
    if style not in VALID_STYLES:
        raise SystemExit(f"エラー: {ctx}.style='{style}' は不正です（候補: {VALID_STYLES}）")

    linestyle = _normalize_linestyle(raw.get("linestyle", "solid"), ctx)

    marker = raw.get("marker")
    if marker is not None:
        marker = str(marker)
        if marker not in VALID_MARKERS:
            raise SystemExit(f"エラー: {ctx}.marker='{marker}' は不正です（候補: {VALID_MARKERS}）")

    marker_every: Optional[int] = None
    if raw.get("marker_every") is not None:
        if not _is_int(raw["marker_every"]) or raw["marker_every"] == 0:
            raise SystemExit(f"エラー: {ctx}.marker_every は 0 以外の整数で指定してください（負値で線抜き）。")
        marker_every = int(raw["marker_every"])
    marker_count: Optional[int] = None
    if raw.get("marker_count") is not None:
        if not _is_int(raw["marker_count"]) or raw["marker_count"] == 0:
            raise SystemExit(f"エラー: {ctx}.marker_count は 0 以外の整数で指定してください（負値で線抜き）。")
        marker_count = int(raw["marker_count"])
    if marker_every is not None and marker_count is not None:
        raise SystemExit(f"エラー: {ctx} で 'marker_every' と 'marker_count' は同時指定できません。")

    marker_offset = raw.get("marker_offset", 0)
    if not _is_int(marker_offset) or marker_offset < 0:
        raise SystemExit(f"エラー: {ctx}.marker_offset は 0 以上の整数で指定してください。")

    box_baseline = raw.get("box_baseline", 0.0)
    if not _is_finite_num(box_baseline):
        raise SystemExit(f"エラー: {ctx}.box_baseline は有限の数値で指定してください。")
    box_width: Optional[float] = None
    if raw.get("box_width") is not None:
        if not _is_finite_num(raw["box_width"]) or float(raw["box_width"]) <= 0:
            raise SystemExit(f"エラー: {ctx}.box_width は正の数値で指定してください。")
        box_width = float(raw["box_width"])
    box_width_rel = raw.get("box_width_rel", 0.8)
    if not _is_finite_num(box_width_rel) or float(box_width_rel) <= 0:
        raise SystemExit(f"エラー: {ctx}.box_width_rel は正の数値で指定してください。")
    fill_alpha = raw.get("fill_alpha", 0.85)
    if not _is_finite_num(fill_alpha) or not (0.0 <= float(fill_alpha) <= 1.0):
        raise SystemExit(f"エラー: {ctx}.fill_alpha は 0.0〜1.0 の数値で指定してください。")
    hatch = str(raw.get("hatch", "none")).strip().lower()
    if hatch not in VALID_HATCH_MODES:
        raise SystemExit(f"エラー: {ctx}.hatch='{hatch}' は不正です（候補: {VALID_HATCH_MODES}）。")
    hatch_spacing_mm = raw.get("hatch_spacing_mm", 1.8)
    if not _is_finite_num(hatch_spacing_mm) or float(hatch_spacing_mm) <= 0:
        raise SystemExit(f"エラー: {ctx}.hatch_spacing_mm は正の数値で指定してください。")

    x_axis_name, y_axis_name = _parse_axis_pair(raw, ctx)
    line_width_pt = _extract_line_width(raw, ctx)

    marker_size_pt: Optional[float] = None
    if raw.get("marker_size_pt") is not None:
        if not _is_finite_num(raw["marker_size_pt"]) or float(raw["marker_size_pt"]) <= 0:
            raise SystemExit(f"エラー: {ctx}.marker_size_pt は正の数値で指定してください。")
        marker_size_pt = float(raw["marker_size_pt"])

    common: Dict[str, Any] = {
        "name": str(raw.get("name", f"series_{idx}")),
        "x_axis": x_axis_name,
        "y_axis": y_axis_name,
        "style": style,
        "linestyle": linestyle,
        "marker": marker,
        "color": raw.get("color"),
        "line_width_pt": line_width_pt,
        "marker_size_pt": marker_size_pt,
        "label": str(raw.get("label", "")),
        "marker_every": marker_every,
        "marker_count": marker_count,
        "marker_offset": int(marker_offset),
        "box_baseline": float(box_baseline),
        "box_width": box_width,
        "box_width_rel": float(box_width_rel),
        "fill_alpha": float(fill_alpha),
        "box_border": bool(raw.get("box_border", True)),
        "box_border_color": raw.get("box_border_color"),
        "hatch": hatch,
        "hatch_spacing_mm": float(hatch_spacing_mm),
    }

    if has_func:
        bad = [k for k in _FUNC_FORBIDDEN_KEYS if k in raw and raw[k] is not None]
        if bad:
            raise SystemExit(f"エラー: 関数系列 {ctx} では {', '.join(bad)} は指定できません。")
        func_str = str(raw["func"]).strip()
        compile_func_expr(func_str)

        xr = raw.get("x_range")
        x_range = tuple(_parse_lim(xr, f"{ctx}.x_range")) if xr is not None else None
        samples = raw.get("samples", 400)
        if not _is_int(samples) or samples < 2:
            raise SystemExit(f"エラー: {ctx}.samples は 2 以上の整数を指定してください。")
        sampling = str(raw.get("sampling", "auto")).strip().lower()
        if sampling not in VALID_SAMPLINGS:
            raise SystemExit(f"エラー: {ctx}.sampling='{sampling}' は不正です（候補: {VALID_SAMPLINGS}）。")

        common.update({
            "file": None,
            "func": func_str,
            "x_range": x_range,
            "samples": int(samples),
            "sampling": sampling,
            "x": None,
            "y": None,
            "x_err": None,
            "y_err": None,
            "x_err_low": None,
            "x_err_high": None,
            "y_err_low": None,
            "y_err_high": None,
            "err_mode": "delta",
            "box_width_col": None,
            "color_col": None,
            "color_mode": "auto",
            "color_cmap": None,
            "color_clim": None,
            "color_norm": "linear",
            "color_palette_base": 0,
            "color_reverse": False,
            "size_col": None,
            "size_mode": "auto",
            "size_range": None,
            "size_lim": None,
            "size_scale": 1.0,
            "delimiter": None,
            "has_header": None,
            "rows": None,
            "row_start": None,
            "row_end": None,
            "every": None,
        })
        return common

    err_mode = str(raw.get("err_mode", "delta")).strip().lower()
    if err_mode not in VALID_ERR_MODES:
        raise SystemExit(f"エラー: {ctx}.err_mode='{err_mode}' は不正です（候補: {VALID_ERR_MODES}）。")
    has_x_lo, has_x_hi = raw.get("x_err_low") is not None, raw.get("x_err_high") is not None
    has_y_lo, has_y_hi = raw.get("y_err_low") is not None, raw.get("y_err_high") is not None
    if has_x_lo != has_x_hi:
        raise SystemExit(f"エラー: {ctx} では 'x_err_low' と 'x_err_high' を両方指定してください。")
    if has_y_lo != has_y_hi:
        raise SystemExit(f"エラー: {ctx} では 'y_err_low' と 'y_err_high' を両方指定してください。")
    if raw.get("x_err") is not None and has_x_lo:
        raise SystemExit(f"エラー: {ctx} で 'x_err' と 'x_err_low'/'x_err_high' は同時指定できません。")
    if raw.get("y_err") is not None and has_y_lo:
        raise SystemExit(f"エラー: {ctx} で 'y_err' と 'y_err_low'/'y_err_high' は同時指定できません。")

    var_color = _parse_var_color_options(raw, ctx, custom_cmaps)

    size_mode = str(raw.get("size_mode", "auto")).strip().lower()
    if size_mode not in VALID_SIZE_MODES:
        raise SystemExit(f"エラー: {ctx}.size_mode='{size_mode}' は不正です（候補: {VALID_SIZE_MODES}）。")
    size_range = _parse_lim(raw.get("size_range"), f"{ctx}.size_range", scale="log")
    size_lim = _parse_lim(raw.get("size_lim"), f"{ctx}.size_lim")
    size_scale = raw.get("size_scale", 1.0)
    if not _is_finite_num(size_scale) or float(size_scale) <= 0:
        raise SystemExit(f"エラー: {ctx}.size_scale は正の数値で指定してください。")

    common.update({
        "file": _resolve_file_path(raw["file"], base_dir, allow_template=allow_template),
        "func": None,
        "x_range": None,
        "samples": None,
        "sampling": "auto",
        "x": raw.get("x"),
        "y": raw.get("y"),
        "x_err": raw.get("x_err"),
        "y_err": raw.get("y_err"),
        "x_err_low": raw.get("x_err_low"),
        "x_err_high": raw.get("x_err_high"),
        "y_err_low": raw.get("y_err_low"),
        "y_err_high": raw.get("y_err_high"),
        "err_mode": err_mode,
        "box_width_col": raw.get("box_width_col"),
        **var_color,
        "size_col": raw.get("size_col"),
        "size_mode": size_mode,
        "size_range": size_range,
        "size_lim": size_lim,
        "size_scale": float(size_scale),
        "delimiter": _normalize_delimiter(raw.get("delimiter"), ctx),
        "has_header": raw.get("has_header"),
        **_parse_row_options(raw, ctx),
    })
    return common


def _normalize_custom_colormaps(raw_section: Any) -> Dict[str, List[Tuple[float, Tuple[int, int, int]]]]:
    if not raw_section:
        return {}
    if not isinstance(raw_section, dict):
        raise SystemExit("エラー: [colormaps.<名前>] のテーブル形式で定義してください。")
    custom: Dict[str, List[Tuple[float, Tuple[int, int, int]]]] = {}
    for name, spec in raw_section.items():
        key = str(name).strip().lower()
        if not key:
            raise SystemExit("エラー: [colormaps] の名前が空です。")
        if key.endswith("_r"):
            raise SystemExit(f"エラー: カラーマップ名 '{name}' は反転予約語 '_r' で終われません。")
        if key in VALID_COLORMAPS:
            raise SystemExit(f"エラー: カラーマップ名 '{name}' は組み込み名と重複しています。")
        if not isinstance(spec, dict):
            raise SystemExit(f"エラー: [colormaps.{name}] はテーブル形式で colors または stops を指定してください。")
        colors = spec.get("colors")
        stops = spec.get("stops")
        if colors is None and stops is None:
            raise SystemExit(f"エラー: [colormaps.{name}] には 'colors' または 'stops' が必要です。")
        custom[key] = parse_custom_cmap(colors=colors, stops=stops, ctx=f"colormaps.{name}")
    return custom


def _normalize_colormap(
    raw: Dict[str, Any],
    base_dir: Path,
    idx: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    allow_template: bool = False,
) -> Dict[str, Any]:
    ctx = f"colormap[{idx}]"
    if "file" not in raw or raw["file"] is None:
        raise SystemExit(f"エラー: {ctx} に 'file' が指定されていません。")

    norm = str(raw.get("norm", "linear")).strip().lower()
    if norm not in VALID_CMAP_NORMS:
        raise SystemExit(f"エラー: {ctx}.norm='{norm}' は不正です（候補: {VALID_CMAP_NORMS}）。")

    has_cmap = raw.get("cmap") is not None
    has_colors = raw.get("colors") is not None
    has_stops = raw.get("stops") is not None
    if has_colors and has_stops:
        raise SystemExit(f"エラー: {ctx} では 'colors' と 'stops' を同時指定できません。")
    if has_cmap and (has_colors or has_stops):
        raise SystemExit(f"エラー: {ctx} では 'cmap' と 'colors'/'stops' を同時指定できません。")

    cmap_val: Optional[str] = None
    if has_colors or has_stops:
        parse_custom_cmap(colors=raw.get("colors"), stops=raw.get("stops"), ctx=ctx)
    elif has_cmap:
        cmap_val = _validate_cmap_ref(raw["cmap"], f"{ctx}.cmap", custom_cmaps)

    interp = str(raw.get("interpolation", "nearest")).strip().lower()
    if interp not in VALID_CMAP_INTERPS:
        raise SystemExit(f"エラー: {ctx}.interpolation='{interp}' は不正です（候補: {VALID_CMAP_INTERPS}）。")

    clim = _parse_lim(raw.get("clim"), f"{ctx}.clim", scale="log" if norm == "log" else "linear")
    cb_ticks = int(raw.get("colorbar_ticks", 5))
    if cb_ticks < 2:
        raise SystemExit(f"エラー: {ctx}.colorbar_ticks は 2 以上の整数で指定してください。")
    cb_step = raw.get("colorbar_tick_step")
    if cb_step is not None:
        if not _is_finite_num(cb_step) or float(cb_step) <= 0:
            raise SystemExit(f"エラー: {ctx}.colorbar_tick_step は正の数値を指定してください。")
        cb_step = float(cb_step)

    cb_tick_values, cb_tick_labels = _parse_manual_ticks(
        raw,
        "colorbar_tick_values",
        "colorbar_tick_labels",
        ctx,
        scale="log" if norm == "log" else "linear",
    )
    if cb_step is not None and cb_tick_values is not None:
        raise SystemExit(f"エラー: {ctx} で 'colorbar_tick_step' と 'colorbar_tick_values' は同時指定できません。")

    cb_pos = str(raw.get("colorbar_position", "right")).strip().lower()
    if cb_pos not in VALID_COLORBAR_POSITIONS:
        raise SystemExit(f"エラー: {ctx}.colorbar_position='{cb_pos}' は不正です（候補: {VALID_COLORBAR_POSITIONS}）。")

    raster_dpi = int(raw["raster_dpi"]) if raw.get("raster_dpi") is not None else None
    if raster_dpi is not None and raster_dpi <= 0:
        raise SystemExit(f"エラー: {ctx}.raster_dpi は正の整数で指定してください。")

    binary_flag: Optional[bool] = None
    if raw.get("binary") is not None:
        if not isinstance(raw["binary"], bool):
            raise SystemExit(f"エラー: {ctx}.binary は true または false で指定してください。")
        binary_flag = raw["binary"]

    has_fmt = raw.get("format") is not None
    has_bin_fmt = raw.get("bin_format") is not None
    if has_fmt and has_bin_fmt:
        raise SystemExit(f"エラー: {ctx} で 'format' と 'bin_format' は同時指定できません。")
    bin_format: Optional[str] = None
    if has_fmt or has_bin_fmt:
        bin_format = str(raw["bin_format"] if has_bin_fmt else raw["format"]).strip().lower()
        if bin_format not in VALID_BIN_FORMATS:
            raise SystemExit(f"エラー: {ctx}.format='{bin_format}' は不正です（候補: {VALID_BIN_FORMATS}）。")

    dtype_val: Optional[str] = None
    if raw.get("dtype") is not None:
        dtype_val = str(raw["dtype"]).strip().lower()
        if dtype_val not in VALID_BIN_DTYPES:
            raise SystemExit(f"エラー: {ctx}.dtype='{raw['dtype']}' は不正です（候補: {VALID_BIN_DTYPES}）。")

    endian_val = str(raw.get("endian", "little")).strip().lower()
    if endian_val not in VALID_BIN_ENDIANS:
        raise SystemExit(f"エラー: {ctx}.endian='{endian_val}' は不正です（候補: {VALID_BIN_ENDIANS}）。")

    order_val = str(raw.get("order", "x-fast")).strip().lower()
    if order_val not in VALID_BIN_ORDERS:
        raise SystemExit(f"エラー: {ctx}.order='{order_val}' は不正です（候補: {VALID_BIN_ORDERS}）。")

    shape_val: Optional[List[int]] = None
    if raw.get("shape") is not None:
        rs = raw["shape"]
        if not isinstance(rs, list) or len(rs) != 2 or any(not _is_int(v) or v < 2 for v in rs):
            raise SystemExit(f"エラー: {ctx}.shape は [nx, ny]（各2以上の整数）で指定してください。")
        shape_val = [int(rs[0]), int(rs[1])]

    x_range = _parse_lim(raw.get("x_range"), f"{ctx}.x_range")
    y_range = _parse_lim(raw.get("y_range"), f"{ctx}.y_range")
    x_file = _resolve_file_path(raw["x_file"], base_dir, allow_template=allow_template) if raw.get("x_file") is not None else None
    y_file = _resolve_file_path(raw["y_file"], base_dir, allow_template=allow_template) if raw.get("y_file") is not None else None

    record_cols: Optional[int] = None
    if raw.get("record_cols") is not None:
        if not _is_int(raw["record_cols"]) or raw["record_cols"] < 3:
            raise SystemExit(f"エラー: {ctx}.record_cols は 3 以上の整数で指定してください。")
        record_cols = int(raw["record_cols"])

    skip_rows = raw.get("skip_rows", 0)
    if not _is_int(skip_rows) or skip_rows < 0:
        raise SystemExit(f"エラー: {ctx}.skip_rows は 0 以上の整数で指定してください。")
    dx: Optional[float] = None
    if raw.get("dx") is not None:
        if not _is_finite_num(raw["dx"]) or float(raw["dx"]) <= 0:
            raise SystemExit(f"エラー: {ctx}.dx は正の数値で指定してください。")
        dx = float(raw["dx"])
    dy: Optional[float] = None
    if raw.get("dy") is not None:
        if not _is_finite_num(raw["dy"]) or float(raw["dy"]) <= 0:
            raise SystemExit(f"エラー: {ctx}.dy は正の数値で指定してください。")
        dy = float(raw["dy"])
    origin = _parse_pair(raw["origin"], f"{ctx}.origin") if raw.get("origin") is not None else None
    normalize = str(raw.get("normalize", "none")).strip().lower()
    if normalize not in VALID_MATRIX_NORMALIZE:
        raise SystemExit(f"エラー: {ctx}.normalize='{normalize}' は不正です（候補: {VALID_MATRIX_NORMALIZE}）。")
    z_scale = raw.get("z_scale", 1.0)
    if not _is_finite_num(z_scale):
        raise SystemExit(f"エラー: {ctx}.z_scale は有限の数値で指定してください。")
    z_offset = raw.get("z_offset", 0.0)
    if not _is_finite_num(z_offset):
        raise SystemExit(f"エラー: {ctx}.z_offset は有限の数値で指定してください。")

    skip_bytes = raw.get("skip_bytes", 0)
    if not _is_int(skip_bytes) or skip_bytes < 0:
        raise SystemExit(f"エラー: {ctx}.skip_bytes は 0 以上の整数で指定してください。")

    if bin_format == "records":
        bad_r = [k for k in ("shape", "x_range", "y_range", "x_file", "y_file", *_MATRIX_ONLY_KEYS) if raw.get(k) is not None]
        if bad_r:
            raise SystemExit(f"エラー: {ctx}（format='records'）では {', '.join(bad_r)} は指定できません。")
    elif bin_format == "grid":
        bad_g = [k for k in ("record_cols", *_MATRIX_ONLY_KEYS) if raw.get(k) is not None]
        if bad_g:
            raise SystemExit(f"エラー: {ctx}（format='grid'）では {', '.join(bad_g)} は指定できません。")
    elif bin_format == "matrix":
        if binary_flag is True:
            raise SystemExit(f"エラー: {ctx}（format='matrix'）で binary = true は指定できません。")
        bad_m = [k for k in ("record_cols", "shape") if raw.get(k) is not None]
        if skip_bytes > 0:
            bad_m.append("skip_bytes")
        if bad_m:
            raise SystemExit(f"エラー: {ctx}（format='matrix'）では {', '.join(bad_m)} は指定できません。")

    fortran_record: Optional[bool] = None
    if raw.get("fortran_record") is not None:
        if not isinstance(raw["fortran_record"], bool):
            raise SystemExit(f"エラー: {ctx}.fortran_record は true または false で指定してください。")
        fortran_record = raw["fortran_record"]

    nan_value: Optional[float] = None
    if raw.get("nan_value") is not None:
        if isinstance(raw["nan_value"], bool):
            raise SystemExit(f"エラー: {ctx}.nan_value は数値で指定してください。")
        nan_value = float(raw["nan_value"])

    x_axis_name, y_axis_name = _parse_axis_pair(raw, ctx)
    return {
        "name": str(raw.get("name", f"colormap_{idx}")),
        "file": _resolve_file_path(raw["file"], base_dir, allow_template=allow_template),
        "x": raw.get("x"),
        "y": raw.get("y"),
        "z": raw.get("z"),
        "x_axis": x_axis_name,
        "y_axis": y_axis_name,
        "delimiter": _normalize_delimiter(raw.get("delimiter"), ctx),
        "has_header": raw.get("has_header"),
        "cmap": cmap_val,
        "colors": raw.get("colors"),
        "stops": raw.get("stops"),
        "reverse": bool(raw.get("reverse", False)),
        "norm": norm,
        "clim": clim,
        "alpha": max(0.0, min(1.0, float(raw.get("alpha", 1.0)))),
        "interpolation": interp,
        "colorbar": bool(raw.get("colorbar", True)),
        "colorbar_position": cb_pos,
        "colorbar_label": str(raw.get("colorbar_label", "")),
        "colorbar_unit": _strip_brackets(raw.get("colorbar_unit", "")),
        "colorbar_ticks": cb_ticks,
        "colorbar_tick_step": cb_step,
        "colorbar_tick_values": cb_tick_values,
        "colorbar_tick_labels": cb_tick_labels,
        "raster_dpi": raster_dpi,
        "binary": binary_flag,
        "bin_format": bin_format,
        "dtype": dtype_val,
        "endian": endian_val,
        "shape": shape_val,
        "order": order_val,
        "x_range": x_range,
        "y_range": y_range,
        "x_file": x_file,
        "y_file": y_file,
        "record_cols": record_cols,
        "skip_bytes": int(skip_bytes),
        "fortran_record": fortran_record,
        "flip_x": bool(raw.get("flip_x", False)),
        "flip_y": bool(raw.get("flip_y", False)),
        "nan_value": nan_value,
        "transpose": bool(raw.get("transpose", False)),
        "nonuniform": bool(raw.get("nonuniform", False)),
        "skip_rows": int(skip_rows),
        "dx": dx,
        "dy": dy,
        "origin": origin,
        "normalize": normalize,
        "z_scale": float(z_scale),
        "z_offset": float(z_offset),
    }


def _normalize_contour(
    raw: Dict[str, Any],
    base_dir: Path,
    idx: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    allow_template: bool = False,
) -> Dict[str, Any]:
    ctx = f"contour[{idx}]"
    if "file" not in raw or raw["file"] is None:
        raise SystemExit(f"エラー: {ctx} に 'file' が指定されていません。")

    filled = bool(raw.get("filled", False))
    lines = bool(raw.get("lines", True))
    if not filled and not lines:
        raise SystemExit(f"エラー: {ctx} では filled と lines の少なくとも一方を true にしてください。")

    cm_in: Dict[str, Any] = {k: v for k, v in raw.items() if k in _COLORMAP_PASSTHROUGH_KEYS}
    cm_in.setdefault("name", f"contour_{idx}")
    cm_in.setdefault("colorbar", filled)
    if (
        cm_in.get("format") is None
        and cm_in.get("bin_format") is None
        and cm_in.get("binary") is not True
        and not any(cm_in.get(k) is not None for k in ("x", "y", "z", "shape", "dtype", "fortran_record"))
        and Path(str(cm_in["file"])).suffix.lower() not in _BINARY_EXTS
    ):
        cm_in["format"] = "matrix"
    base = _normalize_colormap(cm_in, base_dir, idx, custom_cmaps=custom_cmaps, allow_template=allow_template)

    levels: Optional[List[float]] = None
    if raw.get("levels") is not None:
        rl = raw["levels"]
        if not isinstance(rl, list) or not rl or any(not _is_finite_num(v) for v in rl):
            raise SystemExit(f"エラー: {ctx}.levels は 1 個以上の数値配列で指定してください。")
        levels = sorted({float(v) for v in rl})

    level_count = raw.get("level_count", 8)
    if not _is_int(level_count) or level_count < 1:
        raise SystemExit(f"エラー: {ctx}.level_count は 1 以上の整数で指定してください。")

    level_step: Optional[float] = None
    if raw.get("level_step") is not None:
        if not _is_finite_num(raw["level_step"]) or float(raw["level_step"]) <= 0:
            raise SystemExit(f"エラー: {ctx}.level_step は正の数値を指定してください。")
        level_step = float(raw["level_step"])
    if levels is not None and level_step is not None:
        raise SystemExit(f"エラー: {ctx} で 'levels' と 'level_step' は同時指定できません。")

    level_range = _parse_lim(raw.get("level_range"), f"{ctx}.level_range")
    extend = str(raw.get("extend", "both")).strip().lower()
    if extend not in _VALID_CONTOUR_EXTEND:
        raise SystemExit(f"エラー: {ctx}.extend='{extend}' は不正です（候補: {_VALID_CONTOUR_EXTEND}）。")

    neg_ls = (
        _normalize_linestyle(raw["negative_linestyle"], ctx)
        if raw.get("negative_linestyle") is not None
        else None
    )

    label_size_pt: Optional[float] = None
    if raw.get("label_size_pt") is not None:
        if not _is_finite_num(raw["label_size_pt"]) or float(raw["label_size_pt"]) <= 0:
            raise SystemExit(f"エラー: {ctx}.label_size_pt は正の数値で指定してください。")
        label_size_pt = float(raw["label_size_pt"])

    label_min_len = raw.get("label_min_length_mm", 16.0)
    if not _is_finite_num(label_min_len) or float(label_min_len) <= 0:
        raise SystemExit(f"エラー: {ctx}.label_min_length_mm は正の数値で指定してください。")

    return {
        **base,
        "filled": filled,
        "lines": lines,
        "levels": levels,
        "level_count": int(level_count),
        "level_step": level_step,
        "level_range": level_range,
        "extend": extend,
        "color": raw.get("color"),
        "color_by_level": bool(raw.get("color_by_level", False)),
        "line_width_pt": _extract_line_width(raw, ctx),
        "linestyle": _normalize_linestyle(raw.get("linestyle", "solid"), ctx),
        "negative_linestyle": neg_ls,
        "labels": bool(raw.get("labels", False)),
        "label_format": str(raw.get("label_format", ".3g")),
        "label_size_pt": label_size_pt,
        "label_min_length_mm": float(label_min_len),
        "label_bg": str(raw.get("label_bg", "#FFFFFFE6")),
        "label_bg_alpha": _normalize_optional_alpha(raw.get("label_bg_alpha"), f"{ctx}.label_bg_alpha"),
    }


def _normalize_vector(
    raw: Dict[str, Any],
    base_dir: Path,
    idx: int,
    allow_template: bool = False,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
) -> Dict[str, Any]:
    ctx = f"vector[{idx}]"
    if "file" not in raw or raw["file"] is None:
        raise SystemExit(f"エラー: {ctx} に 'file' が指定されていません。")

    anchor = str(raw.get("anchor", "tail")).strip().lower()
    if anchor not in VALID_VECTOR_ANCHORS:
        raise SystemExit(f"エラー: {ctx}.anchor='{anchor}' は不正です（候補: {VALID_VECTOR_ANCHORS}）。")

    scale = float(raw["scale"]) if raw.get("scale") is not None else None
    if scale is not None and scale <= 0:
        raise SystemExit(f"エラー: {ctx}.scale は正の値で指定してください。")
    head_mm = float(raw["head_size_mm"]) if raw.get("head_size_mm") is not None else None
    if head_mm is not None and head_mm <= 0:
        raise SystemExit(f"エラー: {ctx}.head_size_mm は正の値で指定してください。")
    head_ang = float(raw["head_angle_deg"]) if raw.get("head_angle_deg") is not None else None
    if head_ang is not None and not (5.0 <= head_ang <= 75.0):
        raise SystemExit(f"エラー: {ctx}.head_angle_deg は 5〜75 度で指定してください。")
    max_len_mm = float(raw["max_len_mm"]) if raw.get("max_len_mm") is not None else None
    if max_len_mm is not None and max_len_mm <= 0:
        raise SystemExit(f"エラー: {ctx}.max_len_mm は正の値で指定してください。")
    ref_val = float(raw["ref_value"]) if raw.get("ref_value") is not None else None
    if ref_val is not None and ref_val <= 0:
        raise SystemExit(f"エラー: {ctx}.ref_value は正の値で指定してください。")

    x_axis_name, y_axis_name = _parse_axis_pair(raw, ctx)
    var_color = _parse_var_color_options(raw, ctx, custom_cmaps)
    return {
        "name": str(raw.get("name", f"vector_{idx}")),
        "file": _resolve_file_path(raw["file"], base_dir, allow_template=allow_template),
        "x": raw.get("x"),
        "y": raw.get("y"),
        "u": raw.get("u"),
        "v": raw.get("v"),
        "x_axis": x_axis_name,
        "y_axis": y_axis_name,
        "delimiter": _normalize_delimiter(raw.get("delimiter"), ctx),
        "has_header": raw.get("has_header"),
        **_parse_row_options(raw, ctx),
        "color": raw.get("color"),
        **var_color,
        "line_width_pt": _extract_line_width(raw, ctx),
        "scale": scale,
        "head_size_mm": head_mm,
        "head_angle_deg": head_ang,
        "anchor": anchor,
        "max_len_mm": max_len_mm,
        "ref_value": ref_val,
        "ref_label": str(raw.get("ref_label", "")),
        "ref_unit": str(raw.get("ref_unit", "")).strip(),
        "label": str(raw.get("label", "")),
    }


def _normalize_fill(raw: Dict[str, Any], idx: int) -> Dict[str, Any]:
    ctx = f"fill[{idx}]"
    ftype = str(raw.get("type", "to_zero")).strip().lower()
    if ftype not in ("to_zero", "to_value", "between"):
        raise SystemExit(f"エラー: {ctx}.type='{ftype}' は不正です（to_zero / to_value / between）")
    if "series_a" not in raw:
        raise SystemExit(f"エラー: {ctx} に 'series_a' が指定されていません。")
    if ftype == "between" and "series_b" not in raw:
        raise SystemExit(f"エラー: {ctx}（type='between'）に 'series_b' が指定されていません。")

    where = str(raw.get("where", "both")).strip().lower()
    if where not in VALID_FILL_WHERE:
        raise SystemExit(f"エラー: {ctx}.where='{where}' は不正です（候補: {VALID_FILL_WHERE}）。")

    alpha = raw.get("alpha", 0.16)
    if not _is_finite_num(alpha) or not (0.0 <= float(alpha) <= 1.0):
        raise SystemExit(f"エラー: {ctx}.alpha は 0.0〜1.0 の数値で指定してください。")
    for ak in ("alpha_above", "alpha_below"):
        if raw.get(ak) is not None and (not _is_finite_num(raw[ak]) or not (0.0 <= float(raw[ak]) <= 1.0)):
            raise SystemExit(f"エラー: {ctx}.{ak} は 0.0〜1.0 の数値で指定してください。")

    hatch = str(raw.get("hatch", "none")).strip().lower()
    if hatch not in VALID_HATCH_MODES:
        raise SystemExit(f"エラー: {ctx}.hatch='{hatch}' は不正です（候補: {VALID_HATCH_MODES}）。")
    for hk in ("hatch_above", "hatch_below"):
        if raw.get(hk) is not None:
            hv = str(raw[hk]).strip().lower()
            if hv not in VALID_HATCH_MODES:
                raise SystemExit(f"エラー: {ctx}.{hk}='{raw[hk]}' は不正です（候補: {VALID_HATCH_MODES}）。")

    hatch_spacing = raw.get("hatch_spacing_mm", 1.8)
    if not _is_finite_num(hatch_spacing) or float(hatch_spacing) <= 0:
        raise SystemExit(f"エラー: {ctx}.hatch_spacing_mm は正の数値で指定してください。")
    hatch_lw = raw.get("hatch_lw_pt", 0.45)
    if not _is_finite_num(hatch_lw) or float(hatch_lw) <= 0:
        raise SystemExit(f"エラー: {ctx}.hatch_lw_pt は正の数値で指定してください。")
    border_lw = raw.get("border_lw_pt", 0.6)
    if not _is_finite_num(border_lw) or float(border_lw) <= 0:
        raise SystemExit(f"エラー: {ctx}.border_lw_pt は正の数値で指定してください。")

    return {
        "type": ftype,
        "where": where,
        "series_a": raw["series_a"],
        "series_b": raw.get("series_b"),
        "baseline": float(raw.get("baseline", 0.0)),
        "color": raw.get("color"),
        "color_above": raw.get("color_above"),
        "color_below": raw.get("color_below"),
        "alpha": float(alpha),
        "alpha_above": float(raw["alpha_above"]) if raw.get("alpha_above") is not None else None,
        "alpha_below": float(raw["alpha_below"]) if raw.get("alpha_below") is not None else None,
        "hatch": hatch,
        "hatch_above": str(raw["hatch_above"]).strip().lower() if raw.get("hatch_above") is not None else None,
        "hatch_below": str(raw["hatch_below"]).strip().lower() if raw.get("hatch_below") is not None else None,
        "hatch_spacing_mm": float(hatch_spacing),
        "hatch_color": raw.get("hatch_color"),
        "hatch_lw_pt": float(hatch_lw),
        "border": bool(raw.get("border", False)),
        "border_color": raw.get("border_color"),
        "border_lw_pt": float(border_lw),
    }


def _normalize_annotation(raw: Dict[str, Any], idx: int) -> Dict[str, Any]:
    ctx = f"annotate[{idx}]"
    atype = str(raw.get("type", "text")).strip().lower()
    if atype not in VALID_ANNOT_TYPES:
        raise SystemExit(f"エラー: {ctx}.type='{atype}' は不正です（候補: {VALID_ANNOT_TYPES}）。")

    coord = str(raw.get("coord", "data")).strip().lower()
    if coord not in VALID_COORDS:
        raise SystemExit(f"エラー: {ctx}.coord='{coord}' は不正です（候補: {VALID_COORDS}）。")

    linestyle = _normalize_linestyle(raw.get("linestyle", "solid"), ctx)

    x_axis_name, y_axis_name = _parse_axis_pair(raw, ctx)
    base: Dict[str, Any] = {
        "type": atype,
        "coord": coord,
        "x_axis": x_axis_name,
        "y_axis": y_axis_name,
        "color": raw.get("color"),
        "line_width_pt": _extract_line_width(raw, ctx),
        "linestyle": linestyle,
        "alpha": max(0.0, min(1.0, float(raw.get("alpha", 1.0)))),
    }

    if atype == "text":
        if "at" not in raw:
            raise SystemExit(f"エラー: {ctx}（type='text'）に 'at = [x, y]' が必要です。")
        text = str(raw.get("text", ""))
        if not text:
            raise SystemExit(f"エラー: {ctx}（type='text'）に 'text' が必要です。")
        size_pt = float(raw["size_pt"]) if raw.get("size_pt") is not None else None
        if size_pt is not None and size_pt <= 0:
            raise SystemExit(f"エラー: {ctx}.size_pt は正の値で指定してください。")
        align = str(raw.get("align", raw.get("halign", "left"))).strip().lower()
        if align not in VALID_HALIGNS:
            raise SystemExit(f"エラー: {ctx}.align='{align}' は不正です（候補: {VALID_HALIGNS}）。")
        valign = str(raw.get("valign", "bottom")).strip().lower()
        if valign not in VALID_VALIGNS:
            raise SystemExit(f"エラー: {ctx}.valign='{valign}' は不正です（候補: {VALID_VALIGNS}）。")
        base.update({
            "at": _parse_pair(raw["at"], f"{ctx}.at"),
            "text": text,
            "size_pt": size_pt,
            "align": align,
            "valign": valign,
            "rotate_deg": float(raw.get("rotate_deg", 0.0)),
            "tabular": bool(raw.get("tabular", False)),
            "box": bool(raw.get("box", False)),
            "box_fill": str(raw.get("box_fill", "#FFFFFFDD")),
            "box_fill_alpha": _normalize_optional_alpha(raw.get("box_fill_alpha"), f"{ctx}.box_fill_alpha"),
            "box_stroke": bool(raw.get("box_stroke", False)),
            "box_pad_mm": max(0.0, float(raw.get("box_pad_mm", 0.9))),
        })
        return base

    if atype in ("line", "arrow"):
        if "from" not in raw or "to" not in raw:
            raise SystemExit(f"エラー: {ctx}（type='{atype}'）には 'from' と 'to' が必要です。")
        head_mm = float(raw["head_size_mm"]) if raw.get("head_size_mm") is not None else None
        if head_mm is not None and head_mm <= 0:
            raise SystemExit(f"エラー: {ctx}.head_size_mm は正の値で指定してください。")
        head_ang = float(raw["head_angle_deg"]) if raw.get("head_angle_deg") is not None else None
        if head_ang is not None and not (5.0 <= head_ang <= 75.0):
            raise SystemExit(f"エラー: {ctx}.head_angle_deg は 5〜75 度で指定してください。")
        base.update({
            "from": _parse_pair(raw["from"], f"{ctx}.from"),
            "to": _parse_pair(raw["to"], f"{ctx}.to"),
            "head_size_mm": head_mm,
            "head_angle_deg": head_ang,
            "both_heads": bool(raw.get("both_heads", False)),
        })
        return base

    if "from" in raw and "to" in raw:
        p0 = _parse_pair(raw["from"], f"{ctx}.from")
        p1 = _parse_pair(raw["to"], f"{ctx}.to")
    elif "at" in raw and "size" in raw:
        p0 = _parse_pair(raw["at"], f"{ctx}.at")
        sz = _parse_pair(raw["size"], f"{ctx}.size", positive=True)
        p1 = [p0[0] + sz[0], p0[1] + sz[1]]
    else:
        raise SystemExit(f"エラー: {ctx}（type='rect'）には 'from'/'to' または 'at'/'size' が必要です。")
    base.update({
        "from": p0,
        "to": p1,
        "fill": raw.get("fill"),
        "fill_alpha": max(0.0, min(1.0, float(raw.get("fill_alpha", 0.15)))),
        "stroke": bool(raw.get("stroke", True)),
    })
    return base


def _validate_defaults(raw_def: Any, ctx: str = "defaults") -> Dict[str, Any]:
    if raw_def is None:
        return {}
    if not isinstance(raw_def, dict):
        raise SystemExit(f"エラー: [{ctx}] はテーブル形式で記述してください。")
    bad = [k for k in raw_def.keys() if k not in _VALID_DEFAULT_KEYS]
    if bad:
        raise SystemExit(f"エラー: [{ctx}] に未対応のキーがあります: {', '.join(bad)}")
    lw_present = [k for k in _LW_KEYS if k in raw_def and raw_def[k] is not None]
    if len(lw_present) > 1:
        raise SystemExit(f"エラー: [{ctx}] で {', '.join(lw_present)} が同時指定されています。")
    if "rows" in raw_def and any(raw_def.get(k) is not None for k in _ROW_RANGE_KEYS):
        raise SystemExit(f"エラー: [{ctx}] では 'rows' と 'row_start'/'row_end'/'every' を同時指定できません。")
    if raw_def.get("marker_every") is not None and raw_def.get("marker_count") is not None:
        raise SystemExit(f"エラー: [{ctx}] で 'marker_every' と 'marker_count' は同時指定できません。")
    if raw_def.get("x_err") is not None and any(raw_def.get(k) is not None for k in _X_ERR_ASYM_KEYS):
        raise SystemExit(f"エラー: [{ctx}] で 'x_err' と 'x_err_low'/'x_err_high' は同時指定できません。")
    if raw_def.get("y_err") is not None and any(raw_def.get(k) is not None for k in _Y_ERR_ASYM_KEYS):
        raise SystemExit(f"エラー: [{ctx}] で 'y_err' と 'y_err_low'/'y_err_high' は同時指定できません。")
    return dict(raw_def)


def _clear_conflicting_defaults(target: Dict[str, Any], override: Dict[str, Any]) -> None:
    if any(override.get(k) is not None for k in _LW_KEYS):
        for lk in _LW_KEYS:
            target.pop(lk, None)
    if override.get("rows") is not None:
        for rk in _ROW_RANGE_KEYS:
            target.pop(rk, None)
    if any(override.get(k) is not None for k in _ROW_RANGE_KEYS):
        target.pop("rows", None)
    if override.get("marker_every") is not None:
        target.pop("marker_count", None)
    if override.get("marker_count") is not None:
        target.pop("marker_every", None)
    if override.get("x_err") is not None:
        for k in _X_ERR_ASYM_KEYS:
            target.pop(k, None)
    if any(override.get(k) is not None for k in _X_ERR_ASYM_KEYS):
        target.pop("x_err", None)
    if override.get("y_err") is not None:
        for k in _Y_ERR_ASYM_KEYS:
            target.pop(k, None)
    if any(override.get(k) is not None for k in _Y_ERR_ASYM_KEYS):
        target.pop("y_err", None)


def _merge_series_defaults(raw: Dict[str, Any], defaults: Dict[str, Any]) -> Dict[str, Any]:
    if not defaults:
        return raw
    is_func = "func" in raw and raw["func"] is not None
    merged: Dict[str, Any] = {
        k: v for k, v in defaults.items()
        if v is not None and (not is_func or k not in _DATA_ONLY_DEFAULT_KEYS)
    }
    _clear_conflicting_defaults(merged, raw)
    merged.update(raw)
    return merged


def _merge_field_defaults(raw: Dict[str, Any], defaults: Dict[str, Any]) -> Dict[str, Any]:
    if not defaults:
        return raw
    merged = {k: defaults[k] for k in _FIELD_DEFAULT_KEYS if k in defaults and defaults[k] is not None}
    merged.update(raw)
    return merged


def _normalize_inset(
    raw: Dict[str, Any],
    base_dir: Path,
    idx: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    allow_template: bool = False,
    parent_defaults: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    ctx = f"inset[{idx}]"
    if "position" not in raw or "size" not in raw:
        raise SystemExit(f"エラー: {ctx} には 'position = [x, y]' と 'size = [w, h]' が必要です。")

    pos_coord = str(raw.get("position_coord", "axes")).strip().lower()
    if pos_coord not in VALID_COORDS:
        raise SystemExit(f"エラー: {ctx}.position_coord='{pos_coord}' は不正です（候補: {VALID_COORDS}）。")
    anchor = str(raw.get("anchor", "bottom-left")).strip().lower()
    if anchor not in _VALID_INSET_ANCHORS:
        raise SystemExit(f"エラー: {ctx}.anchor='{anchor}' は不正です（候補: {_VALID_INSET_ANCHORS}）。")
    size_unit = str(raw.get("size_unit", "axes")).strip().lower()
    if size_unit not in ("axes", "mm"):
        raise SystemExit(f"エラー: {ctx}.size_unit='{size_unit}' は不正です（候補: 'axes', 'mm'）。")

    raw_axes = raw.get("axes", {})
    if not isinstance(raw_axes, dict):
        raise SystemExit(f"エラー: {ctx}.axes は [inset.axes.x] / [inset.axes.y] のテーブル形式で指定してください。")
    for bad_k in raw_axes.keys():
        if bad_k not in ("x", "y"):
            raise SystemExit(f"エラー: {ctx}.axes.{bad_k} は未対応です（インセットでは x / y のみ指定可能）。")

    base_minor = _normalize_minor_ticks(raw.get("minor_ticks", False), f"{ctx}.minor_ticks")
    base_grid = raw.get("grid", "none")

    flat_x_keys = (
        "xlim", "xscale", "ticks_x", "tick_step_x", "xticks", "xtick_labels",
        "log_format_x", "xlabel", "xunit", "xshow_unit", "xtick_pad_mm",
    )
    flat_y_keys = (
        "ylim", "yscale", "ticks_y", "tick_step_y", "yticks", "ytick_labels",
        "log_format_y", "ylabel", "yunit", "yshow_unit", "ytick_pad_mm",
    )

    if "x" in raw_axes:
        if not isinstance(raw_axes["x"], dict):
            raise SystemExit(f"エラー: {ctx}.axes.x はテーブル形式で指定してください。")
        dup = [k for k in flat_x_keys if raw.get(k) is not None]
        if dup:
            raise SystemExit(f"エラー: {ctx} で [inset.axes.x] と {', '.join(dup)} は同時指定できません。")
        x_in = dict(raw_axes["x"])
        x_in.setdefault("minor_ticks", base_minor)
        x_in.setdefault("grid", base_grid)
        xscale_explicit = x_in.get("scale") is not None
        xlog_format_explicit = x_in.get("log_format") is not None
        ax_x_cfg = _normalize_axis(x_in, 3, f"{ctx}.x")
    else:
        xscale_explicit = raw.get("xscale") is not None
        xlog_format_explicit = raw.get("log_format_x") is not None
        x_in = {
            "label": raw.get("xlabel", ""),
            "unit": raw.get("xunit", ""),
            "show_unit": raw.get("xshow_unit", True),
            "scale": raw.get("xscale") or "linear",
            "lim": raw.get("xlim"),
            "ticks": raw.get("ticks_x", 3),
            "tick_step": raw.get("tick_step_x"),
            "tick_values": raw.get("xticks"),
            "tick_labels": raw.get("xtick_labels"),
            "minor_ticks": base_minor,
            "grid": base_grid,
            "log_format": raw.get("log_format_x") or "power",
            "tick_pad_mm": raw.get("xtick_pad_mm"),
        }
        ax_x_cfg = _normalize_axis(x_in, 3, f"{ctx}.x")

    if "y" in raw_axes:
        if not isinstance(raw_axes["y"], dict):
            raise SystemExit(f"エラー: {ctx}.axes.y はテーブル形式で指定してください。")
        dup = [k for k in flat_y_keys if raw.get(k) is not None]
        if dup:
            raise SystemExit(f"エラー: {ctx} で [inset.axes.y] と {', '.join(dup)} は同時指定できません。")
        y_in = dict(raw_axes["y"])
        y_in.setdefault("minor_ticks", base_minor)
        y_in.setdefault("grid", base_grid)
        yscale_explicit = y_in.get("scale") is not None
        ylog_format_explicit = y_in.get("log_format") is not None
        ax_y_cfg = _normalize_axis(y_in, 3, f"{ctx}.y")
    else:
        yscale_explicit = raw.get("yscale") is not None
        ylog_format_explicit = raw.get("log_format_y") is not None
        y_in = {
            "label": raw.get("ylabel", ""),
            "unit": raw.get("yunit", ""),
            "show_unit": raw.get("yshow_unit", True),
            "scale": raw.get("yscale") or "linear",
            "lim": raw.get("ylim"),
            "ticks": raw.get("ticks_y", 3),
            "tick_step": raw.get("tick_step_y"),
            "tick_values": raw.get("yticks"),
            "tick_labels": raw.get("ytick_labels"),
            "minor_ticks": base_minor,
            "grid": base_grid,
            "log_format": raw.get("log_format_y") or "power",
            "tick_pad_mm": raw.get("ytick_pad_mm"),
        }
        ax_y_cfg = _normalize_axis(y_in, 3, f"{ctx}.y")

    font_scale = float(raw.get("font_scale", 0.85))
    if font_scale <= 0:
        raise SystemExit(f"エラー: {ctx}.font_scale は正の値で指定してください。")
    tick_size_pt = float(raw["tick_size_pt"]) if raw.get("tick_size_pt") is not None else None
    if tick_size_pt is not None and tick_size_pt <= 0:
        raise SystemExit(f"エラー: {ctx}.tick_size_pt は正の値で指定してください。")
    label_size_pt = float(raw["label_size_pt"]) if raw.get("label_size_pt") is not None else None
    if label_size_pt is not None and label_size_pt <= 0:
        raise SystemExit(f"エラー: {ctx}.label_size_pt は正の値で指定してください。")
    legend_size_pt = float(raw["legend_size_pt"]) if raw.get("legend_size_pt") is not None else None
    if legend_size_pt is not None and legend_size_pt <= 0:
        raise SystemExit(f"エラー: {ctx}.legend_size_pt は正の値で指定してください。")

    zoom_lw_pt = float(raw.get("zoom_lw_pt", 0.55))
    if zoom_lw_pt <= 0:
        raise SystemExit(f"エラー: {ctx}.zoom_lw_pt は正の値で指定してください。")

    inset_own_defaults = _validate_defaults(raw.get("defaults"), f"{ctx}.defaults")
    eff_defaults: Dict[str, Any] = {}
    if parent_defaults:
        eff_defaults.update({k: v for k, v in parent_defaults.items() if k not in ("x_axis", "y_axis")})
    if inset_own_defaults:
        _clear_conflicting_defaults(eff_defaults, inset_own_defaults)
        eff_defaults.update(inset_own_defaults)

    series_refs: Optional[List[Any]] = None
    own_series: List[Dict[str, Any]] = []
    raw_series = raw.get("series")
    if raw_series is not None:
        if not isinstance(raw_series, list):
            raise SystemExit(f"エラー: {ctx}.series は親系列名の配列、または [[inset.series]] で指定してください。")
        if raw_series and all(isinstance(el, dict) for el in raw_series):
            own_series = [
                _normalize_series(
                    _merge_series_defaults(el, eff_defaults),
                    base_dir,
                    s_i,
                    allow_template=allow_template,
                    custom_cmaps=custom_cmaps,
                )
                for s_i, el in enumerate(raw_series)
            ]
        elif all(isinstance(el, (str, int)) and not isinstance(el, bool) for el in raw_series):
            series_refs = list(raw_series)
        else:
            raise SystemExit(f"エラー: {ctx}.series に親参照と [[inset.series]] を混在させることはできません。")

    own_colormaps = [
        _normalize_colormap(_merge_field_defaults(el, eff_defaults), base_dir, c_i, custom_cmaps=custom_cmaps, allow_template=allow_template)
        for c_i, el in enumerate(_ensure_list(raw, "colormap"))
    ]
    own_contours = [
        _normalize_contour(_merge_field_defaults(el, eff_defaults), base_dir, k_i, custom_cmaps=custom_cmaps, allow_template=allow_template)
        for k_i, el in enumerate(_ensure_list(raw, "contour"))
    ]
    own_vectors = [
        _normalize_vector(
            _merge_field_defaults(el, eff_defaults),
            base_dir,
            v_i,
            allow_template=allow_template,
            custom_cmaps=custom_cmaps,
        )
        for v_i, el in enumerate(_ensure_list(raw, "vector"))
    ]
    own_fills = [_normalize_fill(el, f_i) for f_i, el in enumerate(_ensure_list(raw, "fill"))]
    own_annotations = [_normalize_annotation(el, a_i) for a_i, el in enumerate(_ensure_list(raw, "annotate"))]

    for grp_lbl, grp in (("series", own_series), ("colormap", own_colormaps), ("contour", own_contours), ("vector", own_vectors)):
        for it in grp:
            if it["x_axis"] != "x" or it["y_axis"] != "y":
                raise SystemExit(f"エラー: {ctx}.{grp_lbl} '{it['name']}' はインセット内では x / y 軸のみ指定できます。")

    has_own_data = bool(own_series or own_colormaps or own_contours or own_vectors)
    share_parent = bool(raw["share_parent"]) if raw.get("share_parent") is not None else (not has_own_data)
    if share_parent and has_own_data:
        raise SystemExit(f"エラー: {ctx} で share_parent = true と独立データ（[[inset.series]] 等）は同時指定できません。")

    if raw.get("spines") is not None and raw.get("border") is not None:
        raise SystemExit(f"エラー: {ctx} で 'spines' と 'border' は同時指定できません。")
    inset_spines = _normalize_spines(
        raw.get("spines") if raw.get("spines") is not None else raw.get("border"),
        f"{ctx}.spines",
    )

    legend_raw = raw.get("legend")
    legend_cfg = (
        _normalize_legend(legend_raw, ctx=f"{ctx}.legend")
        if isinstance(legend_raw, dict)
        else _normalize_legend({"enabled": False}, ctx=f"{ctx}.legend")
    )

    return {
        "name": str(raw.get("name", f"inset_{idx}")),
        "position": _parse_pair(raw["position"], f"{ctx}.position"),
        "position_coord": pos_coord,
        "anchor": anchor,
        "size": _parse_pair(raw["size"], f"{ctx}.size", positive=True),
        "size_unit": size_unit,
        "axes": {"x": ax_x_cfg, "y": ax_y_cfg},
        "xscale_explicit": xscale_explicit,
        "yscale_explicit": yscale_explicit,
        "xlog_format_explicit": xlog_format_explicit,
        "ylog_format_explicit": ylog_format_explicit,
        "check_units": bool(raw.get("check_units", False)),
        "font_scale": font_scale,
        "tick_size_pt": tick_size_pt,
        "label_size_pt": label_size_pt,
        "legend_size_pt": legend_size_pt,
        "share_parent": share_parent,
        "series": series_refs,
        "own_series": own_series,
        "own_colormaps": own_colormaps,
        "own_contours": own_contours,
        "own_vectors": own_vectors,
        "own_fills": own_fills,
        "own_annotations": own_annotations,
        "legend": legend_cfg,
        "zoom_box": bool(raw.get("zoom_box", share_parent)),
        "zoom_color": raw.get("zoom_color"),
        "zoom_lw_pt": zoom_lw_pt,
        "connectors": bool(raw.get("connectors", share_parent)),
        "frame_fill": str(raw.get("frame_fill", "#FFFFFFF2")),
        "frame_fill_alpha": _normalize_optional_alpha(raw.get("frame_fill_alpha"), f"{ctx}.frame_fill_alpha"),
        "spines": inset_spines,
    }


_LEGEND_ANCHOR_ALIASES = {
    "top-left": "top-left", "upper-left": "top-left",
    "top-center": "top-center", "upper-center": "top-center",
    "top-right": "top-right", "upper-right": "top-right",
    "middle-left": "middle-left", "center-left": "middle-left", "left": "middle-left",
    "center": "center", "middle": "center",
    "middle-right": "middle-right", "center-right": "middle-right", "right": "middle-right",
    "bottom-left": "bottom-left", "lower-left": "bottom-left",
    "bottom-center": "bottom-center", "lower-center": "bottom-center",
    "bottom-right": "bottom-right", "lower-right": "bottom-right",
}


def _normalize_legend(raw: Dict[str, Any], ctx: str = "legend") -> Dict[str, Any]:
    raw_pos = raw.get("position")
    raw_at = raw.get("at")

    at_pair: Optional[List[float]] = None
    coord = "axes"
    anchor = "top-right"

    if raw_at is not None and isinstance(raw_pos, list):
        raise SystemExit(f"エラー: {ctx} で 'at' と座標配列の 'position' は同時指定できません。")
    if raw_at is not None and raw_pos is not None and str(raw_pos) != "custom":
        raise SystemExit(f"エラー: {ctx} で 'at' と 'position=\"{raw_pos}\"' は同時指定できません。")

    if raw_at is not None:
        at_pair = _parse_pair(raw_at, f"{ctx}.at")
        pos = "custom"
    elif isinstance(raw_pos, list):
        at_pair = _parse_pair(raw_pos, f"{ctx}.position")
        pos = "custom"
    else:
        pos = str(raw_pos if raw_pos is not None else "auto")
        if pos not in VALID_LEGEND_POSITIONS:
            raise SystemExit(
                f"エラー: {ctx}.position='{pos}' は不正です（候補: {VALID_LEGEND_POSITIONS}、または [x, y] 配列）"
            )

    if pos == "custom":
        coord = str(raw.get("coord", "axes")).strip().lower()
        if coord not in VALID_COORDS:
            raise SystemExit(f"エラー: {ctx}.coord='{coord}' は不正です（候補: {VALID_COORDS}）。")
        raw_anc = str(raw.get("anchor", "top-right")).strip().lower()
        if raw_anc not in _LEGEND_ANCHOR_ALIASES:
            raise SystemExit(f"エラー: {ctx}.anchor='{raw_anc}' は不正です（候補: {VALID_LEGEND_ANCHORS}）。")
        anchor = _LEGEND_ANCHOR_ALIASES[raw_anc]

    label_side = str(raw.get("label_side", "left"))
    if label_side not in VALID_LABEL_SIDES:
        raise SystemExit(f"エラー: {ctx}.label_side='{label_side}' は不正です（候補: {VALID_LABEL_SIDES}）")
    label_align = str(raw.get("label_align", "left"))
    if label_align not in VALID_LABEL_ALIGNS:
        raise SystemExit(f"エラー: {ctx}.label_align='{label_align}' は不正です（候補: {VALID_LABEL_ALIGNS}）")
    cols = int(raw.get("columns", 1))
    if cols < 1:
        raise SystemExit(f"エラー: {ctx}.columns は 1 以上の整数を指定してください。")

    fill_raw = raw.get("fill")
    if fill_raw is None:
        fill_str = "#FFFFFF"
    else:
        fill_str = str(fill_raw).strip()
        if not isinstance(fill_raw, str) or not _HEX_COLOR_RE.match(fill_str):
            raise SystemExit(f"エラー: {ctx}.fill={fill_raw!r} は '#RRGGBB' 形式の色文字列で指定してください。")
    fill_alpha = _normalize_optional_alpha(raw.get("fill_alpha"), f"{ctx}.fill_alpha")

    return {
        "enabled": bool(raw.get("enabled", True)),
        "position": pos,
        "at": at_pair,
        "coord": coord,
        "anchor": anchor,
        "label_side": label_side,
        "label_align": label_align,
        "frame": bool(raw.get("frame", True)),
        "fill": fill_str,
        "fill_alpha": fill_alpha,
        "columns": cols,
    }


def _resolve_outputs(
    fig_raw: Dict[str, Any],
    base_dir: Path,
    output_override: Optional[Path],
) -> List[Path]:
    if output_override is not None:
        outputs = [output_override.resolve()]
    elif "outputs" in fig_raw:
        raw_outs = fig_raw["outputs"]
        if not isinstance(raw_outs, list) or not raw_outs:
            raise SystemExit("エラー: figure.outputs は1つ以上のファイルパス配列で指定してください。")
        outputs = [_resolve_file_path(item, base_dir) for item in raw_outs]
    else:
        outputs = [_resolve_file_path(fig_raw.get("output", "out.pdf"), base_dir)]

    for op in outputs:
        if op.suffix.lower() not in VALID_OUTPUT_FORMATS:
            raise SystemExit(
                f"エラー: 出力形式 '{op.suffix}' は未対応です（対応: {', '.join(VALID_OUTPUT_FORMATS)}）。"
            )
    return outputs


def _normalize_batch(raw: Any, base_dir: Path, config_path: Path) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise SystemExit("エラー: [batch] はテーブル形式で記述してください。")

    files_pat = str(raw.get("files", "")).strip()
    if not files_pat:
        raise SystemExit("エラー: [batch] に 'files'（globパターン）の指定が必要です。")

    has_out = raw.get("output") is not None
    has_outs = raw.get("outputs") is not None
    if has_out and has_outs:
        raise SystemExit("エラー: [batch] で 'output' と 'outputs' は同時指定できません。")
    if has_outs:
        raw_outs = raw["outputs"]
        if not isinstance(raw_outs, list) or not raw_outs:
            raise SystemExit("エラー: batch.outputs は1つ以上のパス文字列配列で指定してください。")
        outputs = [str(o).strip() for o in raw_outs]
    elif has_out:
        outputs = [str(raw["output"]).strip()]
    else:
        outputs = ["frames/frame_{index:04d}.png"]

    for op in outputs:
        if not op:
            raise SystemExit("エラー: batch.output に空文字列は指定できません。")
        suf = Path(op).suffix.lower()
        if suf not in VALID_OUTPUT_FORMATS:
            raise SystemExit(
                f"エラー: batch.output の拡張子 '{suf}' は未対応です（対応: {', '.join(VALID_OUTPUT_FORMATS)}）。"
            )

    jobs = raw.get("jobs", 0)
    if not _is_int(jobs) or jobs < 0:
        raise SystemExit("エラー: batch.jobs は 0（自動）以上の整数で指定してください。")

    executor = str(raw.get("executor", "thread")).strip().lower()
    if executor not in VALID_BATCH_EXECUTORS:
        raise SystemExit(f"エラー: batch.executor='{executor}' は不正です（候補: {VALID_BATCH_EXECUTORS}）。")

    index_start = raw.get("index_start", 0)
    if not _is_int(index_start) or index_start < 0:
        raise SystemExit("エラー: batch.index_start は 0 以上の整数で指定してください。")

    frame_range: Optional[str] = None
    if raw.get("frame_range") is not None:
        frame_range = str(raw["frame_range"]).strip()
        parse_row_spec(frame_range)

    time_source = str(raw.get("time_source", "fixed")).strip().lower()
    if time_source not in VALID_TIME_SOURCES:
        raise SystemExit(f"エラー: batch.time_source='{time_source}' は不正です（候補: {VALID_TIME_SOURCES}）。")

    time_index_from = str(raw.get("time_index_from", "order")).strip().lower()
    if time_index_from not in _VALID_TIME_INDEX_FROM:
        raise SystemExit(
            f"エラー: batch.time_index_from='{time_index_from}' は不正です（候補: {_VALID_TIME_INDEX_FROM}）。"
        )

    for rk in ("step_pattern", "time_pattern"):
        if raw.get(rk) is not None:
            try:
                re.compile(str(raw[rk]))
            except re.error as exc:
                raise SystemExit(f"エラー: batch.{rk} の正規表現が不正です: {exc}")

    time_table: Optional[Path] = None
    if time_source == "table":
        if raw.get("time_table") is None:
            raise SystemExit("エラー: batch.time_source='table' では batch.time_table の指定が必要です。")
        time_table = _resolve_file_path(raw["time_table"], base_dir)
    elif raw.get("time_table") is not None:
        time_table = _resolve_file_path(raw["time_table"], base_dir)

    video: Optional[Path] = None
    if raw.get("video") is not None:
        video = _resolve_file_path(raw["video"], base_dir)
        if video.suffix.lower() not in _VALID_VIDEO_FORMATS:
            raise SystemExit(
                f"エラー: batch.video の拡張子 '{video.suffix}' は未対応です（対応: {', '.join(_VALID_VIDEO_FORMATS)}）。"
            )

    fps = raw.get("fps", 24)
    if not _is_int(fps) or fps < 1:
        raise SystemExit("エラー: batch.fps は 1 以上の整数で指定してください。")
    video_crf = raw.get("video_crf", 18)
    if not _is_int(video_crf) or not (0 <= video_crf <= 51):
        raise SystemExit("エラー: batch.video_crf は 0〜51 の整数で指定してください。")

    return {
        "base_dir": base_dir,
        "config_path": config_path,
        "files": files_pat,
        "frame_range": frame_range,
        "outputs": outputs,
        "jobs": int(jobs),
        "executor": executor,
        "skip_existing": bool(raw.get("skip_existing", False)),
        "lock_limits": bool(raw.get("lock_limits", True)),
        "show_progress": bool(raw.get("show_progress", True)),
        "index_start": int(index_start),
        "step_pattern": str(raw["step_pattern"]) if raw.get("step_pattern") is not None else None,
        "time_source": time_source,
        "time_start": float(raw.get("time_start", 0.0)),
        "time_step": float(raw.get("time_step", 1.0)),
        "time_scale": float(raw.get("time_scale", 1.0)),
        "time_offset": float(raw.get("time_offset", 0.0)),
        "time_index_from": time_index_from,
        "time_pattern": str(raw["time_pattern"]) if raw.get("time_pattern") is not None else None,
        "time_file": str(raw["time_file"]) if raw.get("time_file") is not None else None,
        "time_table": time_table,
        "time_table_key": raw.get("time_table_key"),
        "time_table_col": raw.get("time_table_col"),
        "video": video,
        "fps": int(fps),
        "video_crf": int(video_crf),
        "video_pix_fmt": str(raw.get("video_pix_fmt", "yuv420p")),
    }


def _collect_section_list(
    raw: Dict[str, Any],
    plot_raw: Dict[str, Any],
    key: str,
) -> List[Dict[str, Any]]:
    in_root = key in raw
    in_plot = key in plot_raw
    if in_root and in_plot:
        raise SystemExit(
            f"エラー: [[{key}]] と [plot].{key} は同時指定できません。どちらか一方にまとめてください。"
        )
    val = plot_raw[key] if in_plot else raw.get(key, [])
    if not isinstance(val, list) or any(not isinstance(el, dict) for el in val):
        ctx = f"plot.{key}" if in_plot else key
        raise SystemExit(
            f"エラー: {ctx} はインラインテーブル配列（[plot] {key} = [{{...}}]）または [[{key}]] 形式で記述してください。"
        )
    return val


def _ensure_list(raw: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    val = raw.get(key, [])
    if not isinstance(val, list):
        raise SystemExit(f"エラー: [{key}] ではなく [[{key}]]（配列テーブル）形式で記述してください。")
    return val


def _normalize_layout(
    raw: Dict[str, Any],
    raw_panels: List[Dict[str, Any]],
    fig_raw: Dict[str, Any],
) -> Dict[str, Any]:
    rows_raw = raw.get("rows")
    cols_raw = raw.get("cols")
    if rows_raw is not None and (not _is_int(rows_raw) or rows_raw < 1):
        raise SystemExit("エラー: layout.rows は 1 以上の整数で指定してください。")
    if cols_raw is not None and (not _is_int(cols_raw) or cols_raw < 1):
        raise SystemExit("エラー: layout.cols は 1 以上の整数で指定してください。")

    max_r = 1
    max_c = 1
    total_cells = 0
    for idx, pr in enumerate(raw_panels):
        rs = pr.get("rowspan", 1)
        cs = pr.get("colspan", 1)
        if not _is_int(rs) or rs < 1:
            raise SystemExit(f"エラー: panel[{idx}].rowspan は 1 以上の整数で指定してください。")
        if not _is_int(cs) or cs < 1:
            raise SystemExit(f"エラー: panel[{idx}].colspan は 1 以上の整数で指定してください。")
        if pr.get("row") is not None:
            if not _is_int(pr["row"]) or pr["row"] < 1:
                raise SystemExit(f"エラー: panel[{idx}].row は 1 以上の整数で指定してください。")
            max_r = max(max_r, int(pr["row"]) + int(rs) - 1)
        if pr.get("col") is not None:
            if not _is_int(pr["col"]) or pr["col"] < 1:
                raise SystemExit(f"エラー: panel[{idx}].col は 1 以上の整数で指定してください。")
            max_c = max(max_c, int(pr["col"]) + int(cs) - 1)
        total_cells += int(rs) * int(cs)

    if rows_raw is not None and cols_raw is not None:
        rows, cols = int(rows_raw), int(cols_raw)
    elif rows_raw is not None:
        rows = int(rows_raw)
        cols = max(max_c, math.ceil(total_cells / rows))
    elif cols_raw is not None:
        cols = int(cols_raw)
        rows = max(max_r, math.ceil(total_cells / cols))
    else:
        cols = max(max_c, min(2, total_cells))
        rows = max(max_r, math.ceil(total_cells / cols))

    for pk in ("pad_mm", "col_gap_mm", "row_gap_mm"):
        if raw.get(pk) is not None and (not _is_finite_num(raw[pk]) or float(raw[pk]) < 0):
            raise SystemExit(f"エラー: layout.{pk} は 0 以上の数値で指定してください。")

    col_ratios: Optional[List[float]] = None
    if raw.get("col_ratios") is not None:
        cr = raw["col_ratios"]
        if not isinstance(cr, list) or len(cr) != cols or any(not _is_finite_num(v) or float(v) <= 0 for v in cr):
            raise SystemExit(f"エラー: layout.col_ratios は cols（{cols}個）と同数の正の数値配列で指定してください。")
        col_ratios = [float(v) for v in cr]

    row_ratios: Optional[List[float]] = None
    if raw.get("row_ratios") is not None:
        rr = raw["row_ratios"]
        if not isinstance(rr, list) or len(rr) != rows or any(not _is_finite_num(v) or float(v) <= 0 for v in rr):
            raise SystemExit(f"エラー: layout.row_ratios は rows（{rows}個）と同数の正の数値配列で指定してください。")
        row_ratios = [float(v) for v in rr]

    raw_sleg = raw.get("shared_legend", "none")
    if raw_sleg is False or raw_sleg is None:
        shared_legend = "none"
    else:
        shared_legend = str(raw_sleg).strip().lower()
        if shared_legend not in _VALID_SHARED_LEGEND_POS:
            raise SystemExit(
                f"エラー: layout.shared_legend='{raw_sleg}' は不正です（候補: {_VALID_SHARED_LEGEND_POS}）。"
            )

    legend_columns: Optional[int] = None
    if raw.get("legend_columns") is not None:
        if not _is_int(raw["legend_columns"]) or raw["legend_columns"] < 1:
            raise SystemExit("エラー: layout.legend_columns は 1 以上の整数で指定してください。")
        legend_columns = int(raw["legend_columns"])

    legend_label_side = str(raw.get("legend_label_side", "left")).strip().lower()
    if legend_label_side not in VALID_LABEL_SIDES:
        raise SystemExit(f"エラー: layout.legend_label_side='{legend_label_side}' は不正です（候補: {VALID_LABEL_SIDES}）。")
    legend_label_align = str(raw.get("legend_label_align", "left")).strip().lower()
    if legend_label_align not in VALID_LABEL_ALIGNS:
        raise SystemExit(f"エラー: layout.legend_label_align='{legend_label_align}' は不正です（候補: {VALID_LABEL_ALIGNS}）。")

    legend_fill_raw = raw.get("legend_fill")
    if legend_fill_raw is None:
        legend_fill = "#FFFFFF"
    else:
        legend_fill = str(legend_fill_raw).strip()
        if not isinstance(legend_fill_raw, str) or not _HEX_COLOR_RE.match(legend_fill):
            raise SystemExit(f"エラー: layout.legend_fill={legend_fill_raw!r} は '#RRGGBB' 形式の色文字列で指定してください。")
    legend_fill_alpha = _normalize_optional_alpha(raw.get("legend_fill_alpha"), "layout.legend_fill_alpha")

    raw_labels = raw.get("labels", "auto")
    if isinstance(raw_labels, bool):
        labels_spec: Any = "auto" if raw_labels else "none"
    elif isinstance(raw_labels, list):
        if any(not isinstance(el, str) for el in raw_labels):
            raise SystemExit("エラー: layout.labels を配列で指定する場合、各要素は文字列にしてください。")
        labels_spec = list(raw_labels)
    else:
        lm = str(raw_labels).strip().lower()
        if lm not in _VALID_PANEL_LABEL_MODES:
            raise SystemExit(
                f"エラー: layout.labels='{raw_labels}' は不正です（候補: {_VALID_PANEL_LABEL_MODES}、false、または文字列配列）。"
            )
        labels_spec = lm

    label_position = str(raw.get("label_position", "outer-top-left")).strip().lower()
    if label_position not in _VALID_PANEL_LABEL_POS:
        raise SystemExit(f"エラー: layout.label_position='{label_position}' は不正です（候補: {_VALID_PANEL_LABEL_POS}）。")

    label_offset = _parse_pair(raw["label_offset_mm"], "layout.label_offset_mm") if raw.get("label_offset_mm") is not None else [0.0, 0.0]

    label_size_pt: Optional[float] = None
    if raw.get("label_size_pt") is not None:
        if not _is_finite_num(raw["label_size_pt"]) or float(raw["label_size_pt"]) <= 0:
            raise SystemExit("エラー: layout.label_size_pt は正の数値で指定してください。")
        label_size_pt = float(raw["label_size_pt"])

    panel_aspect_ratio = _parse_aspect_ratio(raw.get("panel_aspect_ratio"))
    if panel_aspect_ratio is None and fig_raw.get("aspect_ratio") is not None:
        panel_aspect_ratio = _parse_aspect_ratio(fig_raw.get("aspect_ratio"))

    return {
        "rows": rows,
        "cols": cols,
        "pad_mm": float(raw.get("pad_mm", 1.0)),
        "col_gap_mm": float(raw.get("col_gap_mm", 4.0)),
        "row_gap_mm": float(raw.get("row_gap_mm", 4.0)),
        "col_ratios": col_ratios,
        "row_ratios": row_ratios,
        "align_axes": bool(raw.get("align_axes", True)),
        "share_x": bool(raw.get("share_x", False)),
        "share_y": bool(raw.get("share_y", False)),
        "share_xlim": bool(raw.get("share_xlim", False)),
        "share_ylim": bool(raw.get("share_ylim", False)),
        "shared_legend": shared_legend,
        "legend_columns": legend_columns,
        "legend_label_side": legend_label_side,
        "legend_label_align": legend_label_align,
        "legend_frame": bool(raw.get("legend_frame", True)),
        "legend_fill": legend_fill,
        "legend_fill_alpha": legend_fill_alpha,
        "labels": labels_spec,
        "label_position": label_position,
        "label_bold": bool(raw.get("label_bold", True)),
        "label_offset_mm": label_offset,
        "label_size_pt": label_size_pt,
        "xlabel": str(raw.get("xlabel", "")),
        "xunit": _strip_brackets(raw.get("xunit", "")),
        "ylabel": str(raw.get("ylabel", "")),
        "yunit": _strip_brackets(raw.get("yunit", "")),
        "panel_aspect_ratio": panel_aspect_ratio,
        "height_explicit": "height_mm" in fig_raw,
    }


def _normalize_panel(
    p_raw: Dict[str, Any],
    idx: int,
    base_dir: Path,
    preset_name: str,
    fig_raw: Dict[str, Any],
    fig_lw: Optional[float],
    root_axes_raw: Dict[str, Any],
    root_defaults: Dict[str, Any],
    root_custom_cmaps: Dict[str, List[Tuple[float, Tuple[int, int, int]]]],
    root_spines: Dict[str, bool],
    root_legend: Dict[str, Any],
    root_check_units: bool,
    root_lint: bool,
    outputs: List[Path],
) -> Dict[str, Any]:
    p_ctx = f"panel[{idx}]"
    p_name = str(p_raw.get("name", f"panel_{idx + 1}"))
    p_aspect = _parse_aspect_ratio(p_raw.get("aspect_ratio"))
    p_iso = bool(p_raw.get("isotropic", False))
    p_has_height = p_raw.get("height_mm") is not None

    if p_aspect is not None and p_has_height:
        raise SystemExit(f"エラー: {p_ctx} で 'aspect_ratio' と 'height_mm' は同時指定できません。")
    if p_iso and p_aspect is not None:
        raise SystemExit(f"エラー: {p_ctx} で 'isotropic = true' と 'aspect_ratio' は同時指定できません。")
    if p_iso and p_has_height:
        raise SystemExit(f"エラー: {p_ctx} で 'isotropic = true' と 'height_mm' は同時指定できません。")

    p_theme_overrides: Dict[str, Any] = {}
    for k in _THEME_OVERRIDE_KEYS:
        if k in fig_raw and k != "height_mm":
            p_theme_overrides[k] = dict(fig_raw[k]) if (k == "margin" and isinstance(fig_raw[k], dict)) else fig_raw[k]
    if fig_lw is not None:
        p_theme_overrides["line_width_pt"] = fig_lw
    for k in _PANEL_THEME_KEYS:
        if k in p_raw:
            if k == "margin" and isinstance(p_raw["margin"], dict) and isinstance(p_theme_overrides.get("margin"), dict):
                p_theme_overrides["margin"] = {**p_theme_overrides["margin"], **p_raw["margin"]}
            else:
                p_theme_overrides[k] = p_raw[k]
    p_lw = _extract_line_width(p_raw, p_ctx)
    if p_lw is not None:
        p_theme_overrides["line_width_pt"] = p_lw
    p_theme = resolve_theme(preset_name, p_theme_overrides)

    p_custom_cmaps = dict(root_custom_cmaps)
    if p_raw.get("colormaps") is not None:
        p_custom_cmaps.update(_normalize_custom_colormaps(p_raw["colormaps"]))

    p_own_defaults = _validate_defaults(p_raw.get("defaults"), f"{p_ctx}.defaults")
    eff_defaults = dict(root_defaults)
    if p_own_defaults:
        _clear_conflicting_defaults(eff_defaults, p_own_defaults)
        eff_defaults.update(p_own_defaults)

    p_axes_raw = p_raw.get("axes", {})
    if not isinstance(p_axes_raw, dict):
        raise SystemExit(f"エラー: {p_ctx}.axes はテーブル形式で指定してください。")
    for bad_ax in p_axes_raw.keys():
        if bad_ax not in ("x", "y", "x2", "y2"):
            raise SystemExit(f"エラー: {p_ctx}.axes.{bad_ax} は未対応です（候補: x / y / x2 / y2）。")
    eff_axes_raw: Dict[str, Dict[str, Any]] = {}
    for axk in ("x", "y", "x2", "y2"):
        r_ax = root_axes_raw.get(axk, {}) if isinstance(root_axes_raw.get(axk, {}), dict) else {}
        p_ax = p_axes_raw.get(axk, {})
        if not isinstance(p_ax, dict):
            raise SystemExit(f"エラー: {p_ctx}.axes.{axk} はテーブル形式で指定してください。")
        merged_ax = {**r_ax, **p_ax}
        if p_ax.get("tick_step") is not None and p_ax.get("tick_values") is None:
            merged_ax.pop("tick_values", None)
            merged_ax.pop("tick_labels", None)
        if p_ax.get("tick_values") is not None and p_ax.get("tick_step") is None:
            merged_ax.pop("tick_step", None)
        eff_axes_raw[axk] = merged_ax

    p_axes_cfg = {
        "x": _normalize_axis(eff_axes_raw["x"], int(p_theme["ticks_x"]), "x"),
        "y": _normalize_axis(eff_axes_raw["y"], int(p_theme["ticks_y"]), "y"),
        "x2": _normalize_axis(eff_axes_raw["x2"], int(p_theme["ticks_x"]), "x2", True, ("x2" in p_axes_raw or "x2" in root_axes_raw)),
        "y2": _normalize_axis(eff_axes_raw["y2"], int(p_theme["ticks_y"]), "y2", True, ("y2" in p_axes_raw or "y2" in root_axes_raw)),
    }

    p_plot_raw = p_raw.get("plot", {})
    if not isinstance(p_plot_raw, dict):
        raise SystemExit(f"エラー: {p_ctx}.plot はテーブル形式で記述してください。")

    series_cfg = [
        _normalize_series(
            _merge_series_defaults(item, eff_defaults),
            base_dir,
            i,
            allow_template=False,
            custom_cmaps=p_custom_cmaps,
        )
        for i, item in enumerate(_collect_section_list(p_raw, p_plot_raw, "series"))
    ]
    colormaps_cfg = [
        _normalize_colormap(_merge_field_defaults(item, eff_defaults), base_dir, i, custom_cmaps=p_custom_cmaps, allow_template=False)
        for i, item in enumerate(_collect_section_list(p_raw, p_plot_raw, "colormap"))
    ]
    contours_cfg = [
        _normalize_contour(_merge_field_defaults(item, eff_defaults), base_dir, i, custom_cmaps=p_custom_cmaps, allow_template=False)
        for i, item in enumerate(_collect_section_list(p_raw, p_plot_raw, "contour"))
    ]
    vectors_cfg = [
        _normalize_vector(
            _merge_field_defaults(item, eff_defaults),
            base_dir,
            i,
            allow_template=False,
            custom_cmaps=p_custom_cmaps,
        )
        for i, item in enumerate(_collect_section_list(p_raw, p_plot_raw, "vector"))
    ]
    fills_cfg = [_normalize_fill(item, i) for i, item in enumerate(_collect_section_list(p_raw, p_plot_raw, "fill"))]
    annotations_cfg = [_normalize_annotation(item, i) for i, item in enumerate(_collect_section_list(p_raw, p_plot_raw, "annotate"))]
    insets_cfg = [
        _normalize_inset(item, base_dir, i, custom_cmaps=p_custom_cmaps, allow_template=False, parent_defaults=eff_defaults)
        for i, item in enumerate(_collect_section_list(p_raw, p_plot_raw, "inset"))
    ]

    if not (series_cfg or colormaps_cfg or contours_cfg or vectors_cfg):
        raise SystemExit(f"エラー: {p_ctx}（'{p_name}'）には series / colormap / contour / vector のいずれかを1つ以上定義してください。")

    for label_prefix, items in (("系列", series_cfg), ("カラーマップ", colormaps_cfg), ("等高線", contours_cfg), ("ベクトル場", vectors_cfg)):
        for it in items:
            if it["x_axis"] == "x2" and not p_axes_cfg["x2"]["enabled"]:
                raise SystemExit(f"エラー: {p_ctx} の{label_prefix} '{it['name']}' が x2 軸を指定していますが x2 が無効です。")
            if it["y_axis"] == "y2" and not p_axes_cfg["y2"]["enabled"]:
                raise SystemExit(f"エラー: {p_ctx} の{label_prefix} '{it['name']}' が y2 軸を指定していますが y2 が無効です。")

    if p_raw.get("spines") is not None and p_raw.get("border") is not None:
        raise SystemExit(f"エラー: {p_ctx} で 'spines' と 'border' は同時指定できません。")
    if p_raw.get("spines") is not None or p_raw.get("border") is not None:
        p_spines = _normalize_spines(
            p_raw.get("spines") if p_raw.get("spines") is not None else p_raw.get("border"),
            f"{p_ctx}.spines",
        )
    else:
        p_spines = dict(root_spines)

    has_explicit_legend = isinstance(p_raw.get("legend"), dict)
    p_legend = _normalize_legend(p_raw["legend"], ctx=f"{p_ctx}.legend") if has_explicit_legend else dict(root_legend)

    raw_lbl = p_raw.get("label")
    if raw_lbl is False:
        label_override: Optional[str] = ""
    elif raw_lbl is not None:
        label_override = str(raw_lbl)
    else:
        label_override = None

    p_cfg: Dict[str, Any] = {
        "preset": preset_name,
        "theme": p_theme,
        "title": str(p_raw.get("title", "")),
        "aspect_ratio": p_aspect,
        "isotropic": p_iso,
        "spines": p_spines,
        "output": outputs[0],
        "outputs": outputs,
        "check_units": bool(p_raw.get("check_units", root_check_units)),
        "axes": p_axes_cfg,
        "series": series_cfg,
        "colormaps": colormaps_cfg,
        "contours": contours_cfg,
        "vectors": vectors_cfg,
        "fills": fills_cfg,
        "annotations": annotations_cfg,
        "insets": insets_cfg,
        "legend": p_legend,
        "custom_colormaps": p_custom_cmaps,
        "batch": None,
        "layout": None,
        "panels": [],
        "lint": root_lint,
    }

    return {
        "name": p_name,
        "row": int(p_raw["row"]) if p_raw.get("row") is not None else None,
        "col": int(p_raw["col"]) if p_raw.get("col") is not None else None,
        "rowspan": int(p_raw.get("rowspan", 1)),
        "colspan": int(p_raw.get("colspan", 1)),
        "label": label_override,
        "cfg": p_cfg,
        "has_explicit_height": p_has_height,
        "has_explicit_aspect": p_aspect is not None,
        "has_explicit_legend": has_explicit_legend,
        "has_explicit_xlim": eff_axes_raw["x"].get("lim") is not None,
        "has_explicit_ylim": eff_axes_raw["y"].get("lim") is not None,
    }


def load_config(path: Path, output_override: Optional[Path] = None) -> Dict[str, Any]:
    resolved = path.resolve()
    if not resolved.exists():
        raise SystemExit(f"エラー: 設定ファイルが見つかりません: {resolved}")
    try:
        raw_text = resolved.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SystemExit(
            f"エラー: {resolved.name} を UTF-8 として読み込めませんでした（{exc}）。UTF-8 で保存してください。"
        )
    try:
        raw = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError as exc:
        from .validator import format_toml_decode_error
        raise SystemExit(format_toml_decode_error(exc, raw_text, resolved))

    from .validator import validate_config_dict
    validate_config_dict(raw, raw_text, resolved)

    fig_raw = raw.get("figure", {})
    preset_name = str(fig_raw.get("preset", "paper-1col"))
    isotropic = bool(fig_raw.get("isotropic", False))
    aspect_ratio = _parse_aspect_ratio(fig_raw.get("aspect_ratio"))
    if aspect_ratio is not None and "height_mm" in fig_raw:
        raise SystemExit(
            "エラー: [figure] で 'aspect_ratio' と 'height_mm' は同時指定できません。どちらか一方だけ指定してください。"
        )

    theme_overrides: Dict[str, Any] = {}
    for k in _THEME_OVERRIDE_KEYS:
        if k in fig_raw:
            theme_overrides[k] = fig_raw[k]
    fig_lw = _extract_line_width(fig_raw, "figure")
    if fig_lw is not None:
        theme_overrides["line_width_pt"] = fig_lw
    theme = resolve_theme(preset_name, theme_overrides)

    if fig_raw.get("spines") is not None and fig_raw.get("border") is not None:
        raise SystemExit("エラー: [figure] で 'spines' と 'border' は同時指定できません。")
    spines_cfg = _normalize_spines(
        fig_raw.get("spines") if fig_raw.get("spines") is not None else fig_raw.get("border"),
        "figure.spines",
    )

    base_dir = resolved.parent
    outputs = _resolve_outputs(fig_raw, base_dir, output_override)
    axes_raw = raw.get("axes", {})
    if not isinstance(axes_raw, dict):
        raise SystemExit("エラー: [axes] はテーブル形式で記述してください。")
    has_batch = raw.get("batch") is not None
    custom_cmaps = _normalize_custom_colormaps(raw.get("colormaps", {}))
    plot_raw = raw.get("plot", {})
    if not isinstance(plot_raw, dict):
        raise SystemExit("エラー: [plot] はテーブル形式で記述してください。")
    defaults_cfg = _validate_defaults(raw.get("defaults"))
    legend_cfg = _normalize_legend(raw.get("legend", {}))
    check_units = bool(fig_raw.get("check_units", True))
    lint_flag = bool(fig_raw.get("lint", False))

    raw_layout = raw.get("layout")
    raw_panels = raw.get("panel")
    if (raw_layout is not None) or (raw_panels is not None):
        if has_batch:
            raise SystemExit("エラー: 並列パネル（[layout]/[[panel]]）と [batch] は同時指定できません。")
        if raw_layout is not None and not isinstance(raw_layout, dict):
            raise SystemExit("エラー: [layout] はテーブル形式で記述してください。")
        if raw_panels is None:
            raise SystemExit("エラー: [layout] を指定する場合は [[panel]] を 1 つ以上定義してください。")
        if not isinstance(raw_panels, list) or not raw_panels or any(not isinstance(el, dict) for el in raw_panels):
            raise SystemExit("エラー: [[panel]] は1つ以上の配列テーブル形式で記述してください。")
        root_conflicts = [k for k in _PLOT_SECTION_KEYS if k in raw or k in plot_raw]
        if root_conflicts:
            raise SystemExit(
                f"エラー: 並列パネル（[layout]/[[panel]]）を使う場合、{', '.join(root_conflicts)} は各 [[panel]] 内に記述してください。"
            )
        if isotropic:
            raise SystemExit("エラー: 並列パネルでは [figure].isotropic ではなく各 [[panel]] に isotropic = true を指定してください。")

        layout_cfg = _normalize_layout(raw_layout or {}, raw_panels, fig_raw)
        panels_cfg = [
            _normalize_panel(
                p_raw=pr,
                idx=i,
                base_dir=base_dir,
                preset_name=preset_name,
                fig_raw=fig_raw,
                fig_lw=fig_lw,
                root_axes_raw=axes_raw,
                root_defaults=defaults_cfg,
                root_custom_cmaps=custom_cmaps,
                root_spines=spines_cfg,
                root_legend=legend_cfg,
                root_check_units=check_units,
                root_lint=lint_flag,
                outputs=outputs,
            )
            for i, pr in enumerate(raw_panels)
        ]
        return {
            "preset": preset_name,
            "theme": theme,
            "title": str(fig_raw.get("title", "")),
            "aspect_ratio": None,
            "isotropic": False,
            "spines": spines_cfg,
            "output": outputs[0],
            "outputs": outputs,
            "check_units": check_units,
            "axes": {},
            "series": [],
            "colormaps": [],
            "contours": [],
            "vectors": [],
            "fills": [],
            "annotations": [],
            "insets": [],
            "legend": legend_cfg,
            "custom_colormaps": custom_cmaps,
            "batch": None,
            "layout": layout_cfg,
            "panels": panels_cfg,
            "lint": lint_flag,
        }

    if isotropic and aspect_ratio is not None:
        raise SystemExit(
            "エラー: [figure] で 'isotropic = true' と 'aspect_ratio' は同時指定できません。"
        )
    if isotropic and "height_mm" in fig_raw:
        raise SystemExit(
            "エラー: [figure] で 'isotropic = true' と 'height_mm' は同時指定できません（width_mm から高さを自動算出します）。"
        )

    axes_cfg = {
        "x": _normalize_axis(axes_raw.get("x", {}), int(theme["ticks_x"]), "x"),
        "y": _normalize_axis(axes_raw.get("y", {}), int(theme["ticks_y"]), "y"),
        "x2": _normalize_axis(axes_raw.get("x2", {}), int(theme["ticks_x"]), "x2", True, "x2" in axes_raw),
        "y2": _normalize_axis(axes_raw.get("y2", {}), int(theme["ticks_y"]), "y2", True, "y2" in axes_raw),
    }

    batch_cfg = _normalize_batch(raw["batch"], base_dir, resolved) if has_batch else None

    series_cfg = [
        _normalize_series(
            _merge_series_defaults(item, defaults_cfg),
            base_dir,
            i,
            allow_template=has_batch,
            custom_cmaps=custom_cmaps,
        )
        for i, item in enumerate(_collect_section_list(raw, plot_raw, "series"))
    ]
    colormaps_cfg = [
        _normalize_colormap(_merge_field_defaults(item, defaults_cfg), base_dir, i, custom_cmaps=custom_cmaps, allow_template=has_batch)
        for i, item in enumerate(_collect_section_list(raw, plot_raw, "colormap"))
    ]
    contours_cfg = [
        _normalize_contour(_merge_field_defaults(item, defaults_cfg), base_dir, i, custom_cmaps=custom_cmaps, allow_template=has_batch)
        for i, item in enumerate(_collect_section_list(raw, plot_raw, "contour"))
    ]
    vectors_cfg = [
        _normalize_vector(
            _merge_field_defaults(item, defaults_cfg),
            base_dir,
            i,
            allow_template=has_batch,
            custom_cmaps=custom_cmaps,
        )
        for i, item in enumerate(_collect_section_list(raw, plot_raw, "vector"))
    ]
    fills_cfg = [_normalize_fill(item, i) for i, item in enumerate(_collect_section_list(raw, plot_raw, "fill"))]
    annotations_cfg = [_normalize_annotation(item, i) for i, item in enumerate(_collect_section_list(raw, plot_raw, "annotate"))]
    insets_cfg = [
        _normalize_inset(item, base_dir, i, custom_cmaps=custom_cmaps, allow_template=has_batch, parent_defaults=defaults_cfg)
        for i, item in enumerate(_collect_section_list(raw, plot_raw, "inset"))
    ]

    if not (series_cfg or colormaps_cfg or contours_cfg or vectors_cfg):
        raise SystemExit("エラー: [[series]]、[[colormap]]、[[contour]]、[[vector]] のいずれかを1つ以上定義してください。")

    for label_prefix, items in (("系列", series_cfg), ("カラーマップ", colormaps_cfg), ("等高線", contours_cfg), ("ベクトル場", vectors_cfg)):
        for it in items:
            if it["x_axis"] == "x2" and not axes_cfg["x2"]["enabled"]:
                raise SystemExit(f"エラー: {label_prefix} '{it['name']}' が x2 軸を指定していますが [axes.x2] が無効です。")
            if it["y_axis"] == "y2" and not axes_cfg["y2"]["enabled"]:
                raise SystemExit(f"エラー: {label_prefix} '{it['name']}' が y2 軸を指定していますが [axes.y2] が無効です。")

    return {
        "preset": preset_name,
        "theme": theme,
        "title": str(fig_raw.get("title", "")),
        "aspect_ratio": aspect_ratio,
        "isotropic": isotropic,
        "spines": spines_cfg,
        "output": outputs[0],
        "outputs": outputs,
        "check_units": check_units,
        "axes": axes_cfg,
        "series": series_cfg,
        "colormaps": colormaps_cfg,
        "contours": contours_cfg,
        "vectors": vectors_cfg,
        "fills": fills_cfg,
        "annotations": annotations_cfg,
        "insets": insets_cfg,
        "legend": legend_cfg,
        "custom_colormaps": custom_cmaps,
        "batch": batch_cfg,
        "layout": None,
        "panels": [],
        "lint": lint_flag,
    }


def config_from_cli(
    input_csv: Path,
    output: Path,
    x_col: Optional[str] = None,
    y_col: Optional[str] = None,
    xlabel: str = "",
    ylabel: str = "",
    xunit: str = "",
    yunit: str = "",
    preset: str = "paper-1col",
    xscale: str = "linear",
    yscale: str = "linear",
    grid: str = "none",
    font_family: Optional[str] = None,
    math_mode: Optional[str] = None,
    png_dpi: Optional[int] = None,
    line_width_pt: Optional[float] = None,
    delimiter: Optional[str] = None,
    outputs: Optional[List[Path]] = None,
) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    if font_family is not None:
        overrides["font_family"] = font_family
    if math_mode is not None:
        overrides["math_mode"] = math_mode
    if png_dpi is not None:
        overrides["png_dpi"] = png_dpi
    if line_width_pt is not None:
        if line_width_pt <= 0:
            raise SystemExit("エラー: --lw / --linewidth は正の値（pt）で指定してください。")
        overrides["line_width_pt"] = float(line_width_pt)
    theme = resolve_theme(preset, overrides)

    out_list = [p.resolve() for p in outputs] if outputs else [output.resolve()]
    for op in out_list:
        if op.suffix.lower() not in VALID_OUTPUT_FORMATS:
            raise SystemExit(
                f"エラー: 出力形式 '{op.suffix}' は未対応です（対応: {', '.join(VALID_OUTPUT_FORMATS)}）。"
            )

    return {
        "preset": preset,
        "theme": theme,
        "title": "",
        "aspect_ratio": None,
        "isotropic": False,
        "spines": {s: True for s in _SPINE_SIDES},
        "output": out_list[0],
        "outputs": out_list,
        "check_units": True,
        "axes": {
            "x": _normalize_axis({"label": xlabel, "unit": xunit, "scale": xscale, "grid": grid}, int(theme["ticks_x"]), "x"),
            "y": _normalize_axis({"label": ylabel, "unit": yunit, "scale": yscale, "grid": grid}, int(theme["ticks_y"]), "y"),
            "x2": _normalize_axis({}, int(theme["ticks_x"]), "x2", True, False),
            "y2": _normalize_axis({}, int(theme["ticks_y"]), "y2", True, False),
        },
        "series": [
            _normalize_series(
                {"file": input_csv.resolve(), "x": x_col, "y": y_col, "style": "lines", "delimiter": delimiter},
                Path.cwd(),
                0,
            )
        ],
        "colormaps": [],
        "contours": [],
        "vectors": [],
        "fills": [],
        "annotations": [],
        "insets": [],
        "legend": _normalize_legend({"enabled": False}),
        "batch": None,
        "layout": None,
        "panels": [],
        "lint": False,
    }