from __future__ import annotations

import difflib
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union
from .styles_ext import VALID_FILL_WHERE, parse_dash_pattern

from . import theme as _theme
from .data import parse_row_spec

PathStep = Union[str, int]
IssuePath = Tuple[PathStep, ...]

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
_BARE_KEY_RE = re.compile(r"[A-Za-z0-9_-]+")
_LINE_COL_FALLBACK_RE = re.compile(r"at line (\d+),\s*column (\d+)", re.IGNORECASE)
_VALID_VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".gif")
_VALID_TIME_INDEX_FROM = ("order", "filename")
_VALID_INSET_ANCHORS = ("bottom-left", "bottom-right", "top-left", "top-right")
_VALID_SIZE_UNITS = ("axes", "mm")
_VALID_TITLE_ALIGNS = ("left", "center", "right")
_VALID_ASPECT_KEYWORDS = ("square", "golden")
_VALID_FILL_TYPES = ("to_zero", "to_value", "between")
_EXTRA_DELIMITERS = (",", "\t", ";", " ", "\\t")
_LEGEND_ANCHOR_ALIASES = (
    "top-left", "upper-left",
    "top-center", "upper-center",
    "top-right", "upper-right",
    "middle-left", "center-left", "left",
    "center", "middle",
    "middle-right", "center-right", "right",
    "bottom-left", "lower-left",
    "bottom-center", "lower-center",
    "bottom-right", "lower-right",
)

_LW_KEYS = ("lw", "linewidth", "line_width_pt")
_ROW_RANGE_KEYS = ("row_start", "row_end", "every")
_MARKER_THIN_KEYS = ("marker_every", "marker_count")
_X_ERR_ASYM_KEYS = ("x_err_low", "x_err_high")
_Y_ERR_ASYM_KEYS = ("y_err_low", "y_err_high")
_MATRIX_ONLY_KEYS = (
    "transpose", "nonuniform", "skip_rows", "dx", "dy", "origin",
    "normalize", "z_scale", "z_offset",
)
_FUNC_FORBIDDEN_KEYS = (
    "rows", "row_start", "row_end", "every",
    "x_err", "y_err", "x_err_low", "x_err_high", "y_err_low", "y_err_high", "err_mode",
    "delimiter", "has_header", "box_width_col",
    "color_col", "color_mode", "color_cmap", "color_clim",
    "color_norm", "color_palette_base", "color_reverse",
    "size_col", "size_mode", "size_range", "size_lim", "size_scale",
)
_SPINE_SIDES = ("left", "right", "top", "bottom")
_VALID_CONTOUR_EXTEND = ("neither", "both", "min", "max")
_BINARY_EXTS_VAL = (".bin", ".raw", ".f32", ".f64")
_ZERO_LINE_KEYS = frozenset({"enabled", "color", "lw", "linewidth", "line_width_pt", "linestyle", "alpha"})
_VALID_SHARED_LEGEND_POS = ("none", "top", "bottom", "left", "right")
_VALID_PANEL_LABEL_MODES = ("auto", "paren-lower", "paren-upper", "alpha", "lower", "alpha-upper", "upper", "none")
_VALID_PANEL_LABEL_POS = ("outer-top-left", "top-left", "inner-top-left", "inner-top-right")
_LAYOUT_KEYS = frozenset({
    "rows", "cols", "pad_mm", "col_gap_mm", "row_gap_mm",
    "col_ratios", "row_ratios", "align_axes",
    "share_x", "share_y", "share_xlim", "share_ylim",
    "shared_legend", "legend_columns", "legend_label_side", "legend_label_align", "legend_frame", "legend_fill", "legend_fill_alpha",
    "labels", "label_position", "label_bold", "label_offset_mm", "label_size_pt",
    "xlabel", "xunit", "ylabel", "yunit", "panel_aspect_ratio",
})
_PLOT_KEYS = ("series", "colormap", "contour", "vector", "fill", "annotate", "inset")
_PANEL_META_KEYS = frozenset({
    "name", "row", "col", "rowspan", "colspan", "label",
    "title", "height_mm", "aspect_ratio", "isotropic",
    "spines", "border", "check_units",
    "defaults", "axes", "colormaps", "plot", "legend",
    *_PLOT_KEYS,
})
_DATA_ONLY_DEFAULT_KEYS = frozenset({
    "file", "delimiter", "has_header",
    "x", "y", "x_err", "y_err",
    "rows", "row_start", "row_end", "every",
})

_ROOT_KEYS = frozenset({
    "figure", "defaults", "axes", "colormaps", "plot",
    "series", "colormap", "contour", "vector", "fill", "annotate",
    "inset", "legend", "batch", "layout", "panel",
})
_DEFAULT_KEYS = frozenset({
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
_PLOT_KEYS = ("series", "colormap", "contour", "vector", "fill", "annotate", "inset")
_AXIS_KEYS = frozenset({
    "enabled", "label", "unit", "show_unit", "show_tick_labels", "scale", "lim", "reverse",
    "ticks", "tick_step", "tick_values", "tick_labels",
    "minor_ticks", "grid", "log_format", "tick_pad_mm", "zero_line",
})
_SERIES_KEYS = frozenset({
    "name", "file", "func", "x_range", "samples", "sampling",
    "x", "y", "x_err", "y_err",
    "x_err_low", "x_err_high", "y_err_low", "y_err_high", "err_mode",
    "delimiter", "has_header",
    "rows", "row_start", "row_end", "every",
    "x_axis", "y_axis", "axis",
    "style", "linestyle", "marker", "color",
    "lw", "linewidth", "line_width_pt",
    "marker_size_pt", "marker_every", "marker_count", "marker_offset",
    "box_baseline", "box_width", "box_width_rel", "box_width_col",
    "fill_alpha", "box_border", "box_border_color", "hatch", "hatch_spacing_mm",
    "color_col", "color_mode", "color_cmap", "color_clim",
    "color_norm", "color_palette_base", "color_reverse",
    "size_col", "size_mode", "size_range", "size_lim", "size_scale",
    "label",
})
_COLORMAP_KEYS = frozenset({
    "name", "file", "x", "y", "z", "x_axis", "y_axis",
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
_CONTOUR_KEYS = _COLORMAP_KEYS | frozenset({
    "axis", "filled", "lines",
    "levels", "level_count", "level_step", "level_range", "extend",
    "color", "color_by_level",
    "lw", "linewidth", "line_width_pt",
    "linestyle", "negative_linestyle",
    "labels", "label_format", "label_size_pt", "label_min_length_mm", "label_bg", "label_bg_alpha",
})
_VECTOR_KEYS = frozenset({
    "name", "file", "x", "y", "u", "v", "x_axis", "y_axis",
    "delimiter", "has_header", "rows", "row_start", "row_end", "every",
    "color", "color_col", "color_mode", "color_cmap", "color_clim",
    "color_norm", "color_palette_base", "color_reverse",
    "lw", "linewidth", "line_width_pt",
    "scale", "head_size_mm", "head_angle_deg", "anchor", "max_len_mm",
    "ref_value", "ref_label", "ref_unit", "label",
})
_FILL_KEYS = frozenset({
    "name", "type", "where", "series_a", "series_b", "baseline",
    "color", "color_above", "color_below",
    "alpha", "alpha_above", "alpha_below",
    "hatch", "hatch_above", "hatch_below", "hatch_spacing_mm", "hatch_color", "hatch_lw_pt",
    "border", "border_color", "border_lw_pt",
})
_ANNOT_KEYS = frozenset({
    "name", "type", "coord", "x_axis", "y_axis",
    "color", "lw", "linewidth", "line_width_pt", "linestyle", "alpha",
    "at", "text", "size_pt", "align", "halign", "valign", "rotate_deg", "tabular",
    "box", "box_fill", "box_fill_alpha", "box_stroke", "box_pad_mm",
    "from", "to", "size", "head_size_mm", "head_angle_deg", "both_heads",
    "fill", "fill_alpha", "stroke", "clip",
})
_FLAT_INSET_X_KEYS = (
    "xlim", "xscale", "ticks_x", "tick_step_x", "xticks", "xtick_labels",
    "log_format_x", "xlabel", "xunit", "xshow_unit", "xtick_pad_mm",
)
_FLAT_INSET_Y_KEYS = (
    "ylim", "yscale", "ticks_y", "tick_step_y", "yticks", "ytick_labels",
    "log_format_y", "ylabel", "yunit", "yshow_unit", "ytick_pad_mm",
)
# ※ 任意差分で inset.font_size_pt エイリアスを追加済みの場合はここへ "font_size_pt" を追加してください
_INSET_KEYS = frozenset({
    "name", "position", "position_coord", "anchor", "size", "size_unit",
    "axes", "defaults", "share_parent",
    "series", "colormap", "contour", "vector", "fill", "annotate", "legend",
    "font_scale", "label_size_pt", "tick_size_pt", "legend_size_pt",
    "check_units", "zoom_box", "zoom_color", "zoom_lw_pt", "connectors", "frame_fill", "frame_fill_alpha",
    "spines", "border",
    "minor_ticks", "grid",
    *_FLAT_INSET_X_KEYS,
    *_FLAT_INSET_Y_KEYS,
})
_LEGEND_KEYS = frozenset({
    "enabled", "position", "at", "coord", "anchor",
    "label_side", "label_align", "frame", "fill", "fill_alpha", "columns",
})
_BATCH_KEYS = frozenset({
    "files", "frame_range", "output", "outputs", "jobs", "executor",
    "skip_existing", "lock_limits", "show_progress", "index_start",
    "step_pattern", "time_source", "time_start", "time_step",
    "time_scale", "time_offset", "time_index_from",
    "time_pattern", "time_file", "time_table", "time_table_key", "time_table_col",
    "video", "fps", "video_crf", "video_pix_fmt",
})
_COLORMAP_DEF_KEYS = frozenset({"colors", "stops"})

_KEY_ALIASES: Dict[str, Dict[str, str]] = {
    "figure": {
        "width": "width_mm",
        "height": "height_mm",
        "dpi": "png_dpi",
        "font_size": "font_size_pt",
        "fontsize": "font_size_pt",
        "tick_size": "tick_size_pt",
        "legend_size": "legend_size_pt",
        "size_ratio": "aspect_ratio",
        "weight": "font_weight",
    },
    "axes": {
        "xlim": "lim",
        "ylim": "lim",
        "xrange": "lim",
        "yrange": "lim",
        "xlabel": "label",
        "ylabel": "label",
        "xscale": "scale",
        "yscale": "scale",
        "xunit": "unit",
        "yunit": "unit",
        "xticks": "tick_values",
        "yticks": "tick_values",
        "xtick_labels": "tick_labels",
        "ytick_labels": "tick_labels",
        "xtick_pad_mm": "tick_pad_mm",
        "ytick_pad_mm": "tick_pad_mm",
        "zeroaxis": "zero_line",
        "xzeroaxis": "zero_line",
        "yzeroaxis": "zero_line",
    },
    "series": {
        "ls": "linestyle",
        "line_style": "linestyle",
        "pt": "marker",
        "ps": "marker_size_pt",
        "lc": "color",
        "title": "label",
        "yerr": "y_err",
        "xerr": "x_err",
        "using": "x / y",
        "dt": "linestyle",
        "dashtype": "linestyle",
        "pi": "marker_every",
        "pointinterval": "marker_every",
        "pn": "marker_count",
        "pointnumber": "marker_count",
        "boxwidth": "box_width",
    },
    "colormap": {
        "vmin": "clim",
        "vmax": "clim",
        "cbrange": "clim",
        "cblabel": "colorbar_label",
        "cbunit": "colorbar_unit",
        "palette": "cmap",
        "colormap": "cmap",
        "interp": "interpolation",
        "cbpos": "colorbar_position",
    },
    "legend": {
        "loc": "position",
        "pos": "position",
        "bbox_to_anchor": "at",
        "ncols": "columns",
        "ncol": "columns",
        "box": "frame",
        "alpha": "fill_alpha",
        "bg_alpha": "fill_alpha",
        "bg_fill": "fill",
        "box_fill": "fill",
        "background": "fill",
    },
    "inset": {
        "font_size_pt": "label_size_pt",
        "font_size": "label_size_pt",
        "fontsize": "label_size_pt",
        "label_size": "label_size_pt",
        "tick_size": "tick_size_pt",
        "legend_size": "legend_size_pt",
        "pos": "position",
    },
    "annotate": {
        "fontsize": "size_pt",
        "font_size": "size_pt",
        "font_size_pt": "size_pt",
        "xy": "at",
        "xytext": "at",
        "start": "from",
        "end": "to",
    },
}

_VALUE_ALIASES: Dict[str, Dict[str, str]] = {
    "style": {
        "l": "lines",
        "line": "lines",
        "p": "points",
        "point": "points",
        "scatter": "points",
        "lp": "linespoints",
        "linepoint": "linespoints",
        "linepoints": "linespoints",
        "step": "steps",
        "fstep": "fsteps",
        "histep": "histeps",
        "box": "boxes",
        "bar": "boxes",
        "bars": "boxes",
    },
    "linestyle": {
        "-": "solid",
        "--": "dashed",
        ":": "dotted",
        "-.": "dashdot",
        "dash": "dashed",
        "dot": "dotted",
        "dash-dot": "dashdot",
        "dash_dot": "dashdot",
    },
    "marker": {
        "o": "circle",
        "s": "square",
        "^": "triangle",
        "v": "triangle-down",
        "d": "diamond",
        "+": "plus",
        "x": "cross",
        "circle_open": "circle-open",
        "square_open": "square-open",
        "triangle_open": "triangle-open",
        "triangle_down": "triangle-down",
        "triangle_down_open": "triangle-down-open",
        "diamond_open": "diamond-open",
    },
    "grid": {"all": "both", "full": "both", "off": "none", "on": "major"},
    "scale": {"lin": "linear", "log10": "log", "logarithmic": "log"},
    "delimiter": {"csv": "comma", "tsv": "tab", "space": "whitespace", "ws": "whitespace", "blank": "whitespace"},
    "font_weight": {
        "normal": "regular",
        "extra-light": "extralight",
        "semi-bold": "semibold",
        "extra-bold": "extrabold",
        "heavy": "black",
    },
}


def _theme_tuple(name: str, fallback: Tuple[str, ...]) -> Tuple[str, ...]:
    val = getattr(_theme, name, None)
    if isinstance(val, dict):
        return tuple(str(k) for k in val.keys())
    if isinstance(val, (tuple, list)):
        return tuple(str(v) for v in val)
    return fallback


def _figure_allowed_keys() -> Set[str]:
    preset_keys = set(_theme.PRESETS.get("paper-1col", {}).keys())
    base = {
        "preset", "width_mm", "height_mm", "aspect_ratio", "isotropic", "spines", "border", "margin",
        "title", "title_size_pt", "title_align",
        "font_family", "font_body", "font_math", "font_weight", "math_mode",
        "font_size_pt", "tick_size_pt", "legend_size_pt", "annot_size_pt", "min_font_pt",
        "frame_color", "frame_stroke_pt", "tick_len_mm", "minor_tick_scale", "minor_tick_stroke_scale",
        "xtick_pad_mm", "ytick_pad_mm", "xlabel_gap_mm", "ylabel_gap_mm",
        "grid_major_color", "grid_major_width_pt", "grid_major_style",
        "grid_minor_color", "grid_minor_width_pt", "grid_minor_style",
        "palette", "lw", "linewidth", "line_width_pt",
        "marker_size_pt", "marker_stroke_pt", "error_bar_width_pt", "error_cap_mm",
        "colorbar_width_mm", "colorbar_gap_mm", "cmap_raster_dpi",
        "vector_head_mm", "vector_head_angle_deg", "vector_line_width_pt",
        "output", "outputs", "png_dpi", "check_units", "lint",
    }
    return base | preset_keys


def _margin_allowed_keys() -> Set[str]:
    p_margin = _theme.PRESETS.get("paper-1col", {}).get("margin", {})
    base = {"top_mm", "bottom_mm", "left_mm", "right_mm"}
    return base | (set(p_margin.keys()) if isinstance(p_margin, dict) else set())


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _is_finite_num(val: Any) -> bool:
    return _is_num(val) and math.isfinite(float(val))


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _type_label(val: Any) -> str:
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, int):
        return "int"
    if isinstance(val, float):
        return "float"
    if isinstance(val, str):
        return "str"
    if isinstance(val, list):
        return "array"
    if isinstance(val, dict):
        return "table"
    return type(val).__name__


def _format_path(path: IssuePath) -> str:
    out: List[str] = []
    for step in path:
        if isinstance(step, int):
            if out:
                out[-1] = f"{out[-1]}[{step}]"
            else:
                out.append(f"[{step}]")
        else:
            out.append(step)
    return ".".join(out) if out else "(root)"

def _suggest_str(bad: str, candidates: Sequence[str], alias_group: Optional[str] = None) -> Optional[str]:
    low = bad.strip().lower()
    if alias_group and alias_group in _VALUE_ALIASES:
        mapped = _VALUE_ALIASES[alias_group].get(low)
        if mapped:
            return f"'{mapped}'"
    hits = difflib.get_close_matches(low, [c.lower() for c in candidates], n=2, cutoff=0.55)
    if hits:
        lower_to_orig = {c.lower(): c for c in candidates}
        return ", ".join(f"'{lower_to_orig[h]}'" for h in hits)
    return None

def _suggest_key(bad: str, allowed: Iterable[str], section_hint: str) -> Optional[str]:
    low = bad.strip().lower()
    if section_hint in _KEY_ALIASES and low in _KEY_ALIASES[section_hint]:
        return f"'{_KEY_ALIASES[section_hint][low]}'"
    hits = difflib.get_close_matches(bad, sorted(allowed), n=2, cutoff=0.58)
    if hits:
        return ", ".join(f"'{h}'" for h in hits)
    return None

def _display_width(s: str) -> int:
    w = 0
    for ch in s:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            w += 2
        else:
            w += 1
    return w

def _render_snippet(lines: List[str], lineno: int, col: int, end_col: int) -> str:
    if not lines:
        return ""
    ln = max(1, min(lineno, len(lines)))
    num_w = len(str(min(len(lines), ln + 1)))
    out: List[str] = []

    def _norm(s: str) -> str:
        return s.replace("\t", "    ")

    if ln > 1:
        out.append(f"  {ln - 1:>{num_w}} | {_norm(lines[ln - 2])}")

    cur_raw = lines[ln - 1]
    c_start = max(1, col)
    c_end = max(c_start + 1, end_col)
    prefix_disp = _display_width(_norm(cur_raw[: c_start - 1]))
    span_disp = max(1, _display_width(_norm(cur_raw[c_start - 1 : c_end - 1])))

    out.append(f"> {ln:>{num_w}} | {_norm(cur_raw)}")
    out.append(f"  {' ' * num_w} | {' ' * prefix_disp}{'^' * span_disp}")

    if ln < len(lines):
        out.append(f"  {ln + 1:>{num_w}} | {_norm(lines[ln])}")
    return "\n".join(out)

def _diagnose_toml_syntax(msg: str, line_text: str, col: int) -> List[str]:
    hints: List[str] = []
    low = msg.lower()
    if any(k in low for k in ("escape", "unicode", "hex")) and "\\" in line_text and '"' in line_text:
        hints.append(
            "LaTeX のバックスラッシュ（\\mu, \\tau など）を含む文字列は、ダブルクォート \"...\" ではなく"
            "シングルクォート '...' で囲んでください（例: unit = '\\mu s'）。"
        )
    if re.search(r",\s*\}", line_text):
        hints.append(
            "TOML 1.0（Python 3.10/tomli 等）ではインラインテーブル { ... } の末尾カンマは不可です。`}` 直前の `,` を削除してください。"
        )
    if any(k in low for k in ("duplicate", "already exists", "cannot overwrite", "redefin")):
        hints.append(
            "同じセクション内でキーが重複しているか、[axes] 等のテーブル定義後に同じテーブルを再定義しています。片方にまとめてください。"
        )
    if any(k in low for k in ("expected '='", "expected ','")):
        if ":" in line_text and ("{" in line_text or "=" not in line_text):
            hints.append("キーと値の区切りは `:` ではなく `=` です（例: { label = \"x\" }）。")
        else:
            hints.append("インラインテーブル { ... } や配列 [ ... ] の要素間はカンマ `,` で区切ってください。")
    if re.search(r"=\s*(True|False)\b", line_text):
        hints.append("TOML の真偽値は小文字の `true` / `false` です。")
    if re.search(r"=\s*(None|null|NULL)\b", line_text):
        hints.append("TOML には None / null がありません。未指定にしたいキーは行ごと削除するか `#` でコメントアウトしてください。")
    if any(k in low for k in ("invalid value", "illegal character", "invalid statement")):
        m_bare = re.search(r"=\s*([A-Za-z][A-Za-z0-9_-]*)\s*(?:#|$|,|\})", line_text)
        if m_bare and m_bare.group(1) not in ("true", "false", "nan", "inf"):
            val = m_bare.group(1)
            hints.append(f"文字列値 '{val}' はクォートで囲んでください（例: \"{val}\"）。")
    if any(k in low for k in ("unterminated", "unclosed", "end of file", "unexpected end")):
        hints.append("クォート（\" や '）または括弧（[ や {）が閉じられていません。")
    return hints


def format_toml_decode_error(exc: Exception, raw_text: str, path: Path) -> str:
    norm_text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = norm_text.split("\n") or [""]
    lineno = getattr(exc, "lineno", None)
    colno = getattr(exc, "colno", None)
    raw_msg = str(getattr(exc, "msg", exc))

    if lineno is None or colno is None:
        m = _LINE_COL_FALLBACK_RE.search(str(exc))
        if m:
            lineno = int(m.group(1))
            colno = int(m.group(2))

    if lineno is None:
        return f"エラー: {path.name} の TOML 記法が不正です。\n  原因: {raw_msg}"

    ln = max(1, min(int(lineno), len(lines)))
    cl = max(1, int(colno or 1))
    line_text = lines[ln - 1]
    snippet = _render_snippet(lines, ln, cl, cl + 1)
    hints = _diagnose_toml_syntax(raw_msg, line_text, cl)

    parts = [
        f"エラー: {path.name} の TOML 記法が不正です（{ln}行目 {cl}列目）",
        "",
        snippet,
        "",
        f"  原因: {raw_msg}",
    ]
    for h in hints:
        parts.append(f"  ヒント: {h}")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 構文確認済み TOML 用の軽量行番号・列番号ロケータ（エラー発生時のみ実行）
# ---------------------------------------------------------------------------

@dataclass
class _Span:
    line: int
    col: int
    end_col: int


@dataclass
class _Node:
    span: _Span
    key_spans: Dict[str, _Span] = field(default_factory=dict)
    children: Dict[str, "_Node"] = field(default_factory=dict)
    items: List["_Node"] = field(default_factory=list)
    is_array: bool = False


class _TomlLocator:
    def __init__(self, raw_text: str) -> None:
        self.text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        self.lines = self.text.split("\n") or [""]
        self.n = len(self.text)
        self.i = 0
        self.line = 1
        self.col = 1
        self.root = _Node(_Span(1, 1, 1))
        self.cur = self.root
        try:
            self._parse_document()
        except Exception:
            pass

    def _adv(self, count: int = 1) -> None:
        for _ in range(count):
            if self.i >= self.n:
                return
            ch = self.text[self.i]
            self.i += 1
            if ch == "\n":
                self.line += 1
                self.col = 1
            else:
                self.col += 1

    def _skip_ws_and_comments(self, allow_nl: bool) -> None:
        while self.i < self.n:
            ch = self.text[self.i]
            if ch in (" ", "\t"):
                self._adv()
            elif ch == "\n" and allow_nl:
                self._adv()
            elif ch == "#":
                while self.i < self.n and self.text[self.i] != "\n":
                    self._adv()
            else:
                break

    def _skip_basic_string(self) -> str:
        start = self.i
        self._adv()  # opening "
        while self.i < self.n:
            ch = self.text[self.i]
            if ch == "\\":
                self._adv(2)
            elif ch == '"':
                self._adv()
                return self.text[start : self.i]
            else:
                self._adv()
        return self.text[start : self.i]

    def _skip_literal_string(self) -> str:
        start = self.i
        self._adv()  # opening '
        while self.i < self.n:
            ch = self.text[self.i]
            if ch == "'":
                self._adv()
                return self.text[start : self.i]
            self._adv()
        return self.text[start : self.i]

    def _skip_ml_string(self, quote: str) -> None:
        delim = quote * 3
        self._adv(3)
        while self.i < self.n:
            if quote == '"' and self.text[self.i] == "\\":
                self._adv(2)
                continue
            if self.text.startswith(delim, self.i):
                qcount = 0
                while self.i + qcount < self.n and self.text[self.i + qcount] == quote:
                    qcount += 1
                self._adv(min(qcount, 5))
                return
            self._adv()

    def _parse_key_segment(self) -> Optional[Tuple[str, _Span]]:
        self._skip_ws_and_comments(allow_nl=False)
        if self.i >= self.n:
            return None
        sl, sc = self.line, self.col
        ch = self.text[self.i]
        if ch == '"':
            raw = self._skip_basic_string()
            name = raw[1:-1].replace('\\"', '"').replace("\\\\", "\\") if len(raw) >= 2 else raw
            return name, _Span(sl, sc, self.col if self.line == sl else len(self.lines[sl - 1]) + 1)
        if ch == "'":
            raw = self._skip_literal_string()
            name = raw[1:-1] if len(raw) >= 2 else raw
            return name, _Span(sl, sc, self.col if self.line == sl else len(self.lines[sl - 1]) + 1)
        m = _BARE_KEY_RE.match(self.text, self.i)
        if m:
            tok = m.group(0)
            self._adv(len(tok))
            return tok, _Span(sl, sc, self.col)
        return None

    def _parse_dotted_key(self) -> List[Tuple[str, _Span]]:
        segs: List[Tuple[str, _Span]] = []
        while self.i < self.n:
            seg = self._parse_key_segment()
            if seg is None:
                break
            segs.append(seg)
            self._skip_ws_and_comments(allow_nl=False)
            if self.i < self.n and self.text[self.i] == ".":
                self._adv()
            else:
                break
        return segs

    def _parse_header(self) -> None:
        hl, hc = self.line, self.col
        is_arr = self.i + 1 < self.n and self.text[self.i + 1] == "["
        self._adv(2 if is_arr else 1)
        segs = self._parse_dotted_key()
        self._skip_ws_and_comments(allow_nl=False)
        close_len = 2 if is_arr else 1
        for _ in range(close_len):
            if self.i < self.n and self.text[self.i] == "]":
                self._adv()
        hdr_span = _Span(hl, hc, self.col if self.line == hl else len(self.lines[hl - 1]) + 1)
        if not segs:
            return
        node = self.root
        for name, _ in segs[:-1]:
            if name not in node.children:
                node.children[name] = _Node(hdr_span)
            nxt = node.children[name]
            node = nxt.items[-1] if (nxt.is_array and nxt.items) else nxt
        last_name = segs[-1][0]
        if is_arr:
            if last_name not in node.children:
                node.children[last_name] = _Node(hdr_span, is_array=True)
            item = _Node(hdr_span)
            node.children[last_name].items.append(item)
            self.cur = item
        else:
            if last_name not in node.children:
                node.children[last_name] = _Node(hdr_span)
            else:
                node.children[last_name].span = hdr_span
            self.cur = node.children[last_name]

    def _parse_inline_table(self, sl: int, sc: int) -> _Node:
        self._adv()  # {
        node = _Node(_Span(sl, sc, sc + 1))
        while self.i < self.n:
            self._skip_ws_and_comments(allow_nl=True)
            if self.i >= self.n:
                break
            if self.text[self.i] == "}":
                self._adv()
                node.span.end_col = self.col if self.line == sl else len(self.lines[sl - 1]) + 1
                break
            prev = self.i
            self._parse_kv(node)
            self._skip_ws_and_comments(allow_nl=True)
            if self.i < self.n and self.text[self.i] == ",":
                self._adv()
            if self.i == prev:
                self._adv()
        return node

    def _parse_array(self, sl: int, sc: int) -> _Node:
        self._adv()  # [
        node = _Node(_Span(sl, sc, sc + 1), is_array=True)
        while self.i < self.n:
            self._skip_ws_and_comments(allow_nl=True)
            if self.i >= self.n:
                break
            if self.text[self.i] == "]":
                self._adv()
                node.span.end_col = self.col if self.line == sl else len(self.lines[sl - 1]) + 1
                break
            prev = self.i
            node.items.append(self._parse_value())
            self._skip_ws_and_comments(allow_nl=True)
            if self.i < self.n and self.text[self.i] == ",":
                self._adv()
            if self.i == prev:
                self._adv()
        return node

    def _parse_value(self) -> _Node:
        self._skip_ws_and_comments(allow_nl=True)
        sl, sc = self.line, self.col
        if self.i >= self.n:
            return _Node(_Span(sl, sc, sc + 1))
        ch = self.text[self.i]
        if ch == "{":
            return self._parse_inline_table(sl, sc)
        if ch == "[":
            return self._parse_array(sl, sc)
        if self.text.startswith('"""', self.i):
            self._skip_ml_string('"')
            return _Node(_Span(sl, sc, self.col if self.line == sl else len(self.lines[sl - 1]) + 1))
        if self.text.startswith("'''", self.i):
            self._skip_ml_string("'")
            return _Node(_Span(sl, sc, self.col if self.line == sl else len(self.lines[sl - 1]) + 1))
        if ch == '"':
            self._skip_basic_string()
            return _Node(_Span(sl, sc, self.col if self.line == sl else len(self.lines[sl - 1]) + 1))
        if ch == "'":
            self._skip_literal_string()
            return _Node(_Span(sl, sc, self.col if self.line == sl else len(self.lines[sl - 1]) + 1))
        start_i = self.i
        while self.i < self.n and self.text[self.i] not in ",}]#\n":
            self._adv()
        raw = self.text[start_i : self.i]
        trim = len(raw) - len(raw.rstrip(" \t"))
        ec = max(sc + 1, self.col - trim) if self.line == sl else len(self.lines[sl - 1]) + 1
        return _Node(_Span(sl, sc, ec))

    def _parse_kv(self, target: _Node) -> None:
        segs = self._parse_dotted_key()
        if not segs:
            return
        self._skip_ws_and_comments(allow_nl=False)
        if self.i >= self.n or self.text[self.i] != "=":
            return
        self._adv()  # =
        val_node = self._parse_value()
        node = target
        for seg_name, seg_span in segs[:-1]:
            if seg_name not in node.children:
                node.children[seg_name] = _Node(seg_span)
            node.key_spans.setdefault(seg_name, seg_span)
            nxt = node.children[seg_name]
            node = nxt.items[-1] if (nxt.is_array and nxt.items) else nxt
        last_name, last_span = segs[-1]
        node.key_spans[last_name] = last_span
        node.children[last_name] = val_node

    def _parse_document(self) -> None:
        while self.i < self.n:
            self._skip_ws_and_comments(allow_nl=True)
            if self.i >= self.n:
                break
            prev = self.i
            if self.text[self.i] == "[":
                self._parse_header()
            else:
                self._parse_kv(self.cur)
            self._skip_ws_and_comments(allow_nl=False)
            if self.i < self.n and self.text[self.i] == "\n":
                self._adv()
            if self.i == prev:
                self._adv()

    def lookup(self, path: IssuePath, prefer: str = "value") -> Optional[_Span]:
        if not path:
            return None
        node = self.root
        for step in path[:-1]:
            if isinstance(step, str):
                if step not in node.children:
                    return node.span
                node = node.children[step]
            else:
                if node.is_array and 0 <= step < len(node.items):
                    node = node.items[step]
                else:
                    return node.span
        last = path[-1]
        if isinstance(last, str):
            if prefer == "key" and last in node.key_spans:
                return node.key_spans[last]
            if last in node.children:
                return node.children[last].span
            if last in node.key_spans:
                return node.key_spans[last]
            return node.span
        if node.is_array and 0 <= last < len(node.items):
            return node.items[last].span
        return node.span


# ---------------------------------------------------------------------------
# スキーマ検証本体
# ---------------------------------------------------------------------------

@dataclass
class ConfigIssue:
    path: IssuePath
    message: str
    prefer: str = "value"  # "value" | "key"
    choices: Optional[Sequence[str]] = None
    suggestion: Optional[str] = None
    hint: Optional[str] = None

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


class _Validator:
    def __init__(self, raw: Dict[str, Any]) -> None:
        self.raw = raw
        self.issues: List[ConfigIssue] = []

        self.presets = _theme_tuple("PRESETS", ("paper-1col", "paper-2col", "slide-16x9"))
        self.styles = _theme_tuple("VALID_STYLES", ("lines", "points", "linespoints", "steps", "fsteps", "histeps", "boxes"))
        self.linestyles = _theme_tuple("VALID_LINESTYLES", ("solid", "dashed", "dotted", "dashdot"))
        self.markers = _theme_tuple("VALID_MARKERS", ("circle", "square", "triangle", "diamond"))
        self.delimiters = _theme_tuple("VALID_DELIMITERS", ("auto", "comma", "tab", "semicolon", "whitespace"))
        self.x_axes = _theme_tuple("VALID_X_AXES", ("x", "x2"))
        self.y_axes = _theme_tuple("VALID_Y_AXES", ("y", "y2"))
        self.scales = _theme_tuple("VALID_SCALES", ("linear", "log"))
        self.grid_modes = _theme_tuple("VALID_GRID_MODES", ("none", "major", "both"))
        self.log_formats = _theme_tuple("VALID_LOG_FORMATS", ("power", "decimal", "sci"))
        self.samplings = _theme_tuple("VALID_SAMPLINGS", ("auto", "linear", "log"))
        self.cmap_norms = _theme_tuple("VALID_CMAP_NORMS", ("linear", "log", "diverging-zero"))
        self.cmap_interps = _theme_tuple("VALID_CMAP_INTERPS", ("nearest", "bilinear"))
        self.colormaps = _theme_tuple("VALID_COLORMAPS", ("viridis", "coolwarm"))
        self.bin_formats = _theme_tuple("VALID_BIN_FORMATS", ("grid", "records", "matrix"))
        self.bin_dtypes = _theme_tuple("VALID_BIN_DTYPES", ("f64", "f32", "i32"))
        self.bin_endians = _theme_tuple("VALID_BIN_ENDIANS", ("little", "big", "native"))
        self.bin_orders = _theme_tuple("VALID_BIN_ORDERS", ("x-fast", "y-fast", "c", "fortran"))
        self.vec_anchors = _theme_tuple("VALID_VECTOR_ANCHORS", ("tail", "center", "head"))
        self.annot_types = _theme_tuple("VALID_ANNOT_TYPES", ("text", "line", "arrow", "rect"))
        self.coords = _theme_tuple("VALID_COORDS", ("data", "axes"))
        self.haligns = _theme_tuple("VALID_HALIGNS", ("left", "center", "right"))
        self.valigns = _theme_tuple("VALID_VALIGNS", ("top", "middle", "bottom"))
        self.leg_positions = _theme_tuple("VALID_LEGEND_POSITIONS", ("auto", "upper-right", "upper-left", "lower-right", "lower-left", "upper-center", "lower-center", "outside-top", "outside-bottom"))
        self.leg_anchors = _theme_tuple("VALID_LEGEND_ANCHORS", ("top-left", "top-center", "top-right", "middle-left", "center", "middle-right", "bottom-left", "bottom-center", "bottom-right"))
        self.label_sides = _theme_tuple("VALID_LABEL_SIDES", ("left", "right"))
        self.label_aligns = _theme_tuple("VALID_LABEL_ALIGNS", ("left", "right"))
        self.out_formats = _theme_tuple("VALID_OUTPUT_FORMATS", (".pdf", ".svg", ".png", ".eps"))
        self.batch_executors = _theme_tuple("VALID_BATCH_EXECUTORS", ("thread", "process"))
        self.time_sources = _theme_tuple("VALID_TIME_SOURCES", ("fixed", "comment", "filename", "table"))
        self.colorbar_positions = _theme_tuple("VALID_COLORBAR_POSITIONS", ("right", "bottom"))
        self.err_modes = _theme_tuple("VALID_ERR_MODES", ("delta", "bounds"))
        self.color_modes = _theme_tuple("VALID_COLOR_MODES", ("auto", "hex", "palette", "cmap"))
        self.size_modes = _theme_tuple("VALID_SIZE_MODES", ("auto", "direct", "scaled", "area"))
        self.hatch_modes = _theme_tuple("VALID_HATCH_MODES", ("none", "slash", "backslash", "cross", "h", "v"))
        self.matrix_normalizes = _theme_tuple("VALID_MATRIX_NORMALIZE", ("none", "max", "absmax", "minmax"))
        self.font_weights = _theme_tuple(
            "VALID_FONT_WEIGHTS",
            ("thin", "extralight", "light", "regular", "medium", "semibold", "bold", "extrabold", "black"),
        )
        self.custom_cmaps_lower: Set[str] = set()

    def add(
        self,
        path: IssuePath,
        message: str,
        *,
        prefer: str = "value",
        choices: Optional[Sequence[str]] = None,
        suggestion: Optional[str] = None,
        hint: Optional[str] = None,
    ) -> None:
        self.issues.append(ConfigIssue(path, message, prefer=prefer, choices=choices, suggestion=suggestion, hint=hint))

    def _check_unknown_keys(self, obj: Dict[str, Any], allowed: Iterable[str], base_path: IssuePath, section_hint: str) -> None:
        allowed_set = set(allowed)
        for k in obj.keys():
            if k not in allowed_set:
                sug = _suggest_key(k, allowed_set, section_hint)
                hint = f"`felplot params -s {section_hint}` で指定可能キーを確認できます。" if section_hint in ("figure", "defaults", "axes", "series", "colormap", "vector", "fill", "annotate", "inset", "legend", "batch") else None
                self.add(
                    base_path + (k,),
                    f"未定義のキー '{k}' です。",
                    prefer="key",
                    suggestion=sug,
                    hint=hint,
                )

    def _check_enum(
        self,
        val: Any,
        allowed: Sequence[str],
        path: IssuePath,
        key_name: str,
        *,
        alias_group: Optional[str] = None,
        case_sensitive: bool = False,
        extra_ok: Sequence[str] = (),
    ) -> Optional[str]:
        if not isinstance(val, str):
            self.add(path, f"{key_name} は文字列で指定してください（現在: {_type_label(val)}）。", choices=allowed)
            return None
        s = val.strip() if case_sensitive else val.strip().lower()
        if s in extra_ok or s in allowed:
            return s
        sug = _suggest_str(val, allowed, alias_group=alias_group)
        self.add(path, f"{key_name} = {val!r} は未対応です。", choices=allowed, suggestion=sug)
        return None

    def _check_bool(self, val: Any, path: IssuePath, key_name: str) -> None:
        if not isinstance(val, bool):
            self.add(path, f"{key_name} は true または false で指定してください（現在: {_type_label(val)}）。")

    def _check_minor_ticks(self, val: Any, path: IssuePath, key_name: str = "minor_ticks") -> None:
        if isinstance(val, bool):
            return
        if _is_int(val):
            if 0 <= val <= 100:
                return
            self.add(path, f"{key_name} は 0〜100 の整数（または true / false）で指定してください（現在: {val}）。")
            return
        self.add(
            path,
            f"{key_name} は true / false または 0〜100 の整数で指定してください（現在: {_type_label(val)}）。",
            hint="gnuplot 準拠で N を指定すると主目盛間を N 等分（補助目盛 N-1 本）します。0 / 1 は非表示です。",
        )

    def _check_alpha(self, val: Any, path: IssuePath, key_name: str) -> None:
        if not _is_finite_num(val) or not (0.0 <= float(val) <= 1.0):
            self.add(path, f"{key_name} は 0.0〜1.0 の数値で指定してください（現在: {val!r}）。")

    def _check_font_weight(self, val: Any, path: IssuePath, key_name: str = "font_weight") -> None:
        if isinstance(val, bool):
            self.add(
                path,
                f"{key_name} はウェイト文字列または 100〜900 の整数で指定してください（現在: bool）。",
                choices=self.font_weights,
            )
            return
        if _is_int(val):
            if 100 <= val <= 900:
                return
            self.add(
                path,
                f"{key_name} = {val} は 100〜900 の整数で指定してください（例: 400=regular, 500=medium, 700=bold）。",
            )
            return
        if isinstance(val, str):
            self._check_enum(val, self.font_weights, path, key_name, alias_group="font_weight")
            return
        self.add(
            path,
            f"{key_name} はウェイト文字列または 100〜900 の整数で指定してください（現在: {_type_label(val)}）。",
            choices=self.font_weights,
        )

    def _check_num(self, val: Any, path: IssuePath, key_name: str, *, positive: bool = False, non_negative: bool = False) -> None:
        if not _is_finite_num(val):
            self.add(path, f"{key_name} は有限の数値で指定してください（現在: {val!r}）。")
            return
        fv = float(val)
        if positive and fv <= 0:
            self.add(path, f"{key_name} は正の数値で指定してください（現在: {fv:g}）。")
        elif non_negative and fv < 0:
            self.add(path, f"{key_name} は 0 以上の数値で指定してください（現在: {fv:g}）。")

    def _check_int(self, val: Any, path: IssuePath, key_name: str, *, min_val: Optional[int] = None, max_val: Optional[int] = None) -> None:
        if not _is_int(val):
            self.add(path, f"{key_name} は整数で指定してください（現在: {val!r} / {_type_label(val)}）。")
            return
        if min_val is not None and val < min_val:
            self.add(path, f"{key_name} は {min_val} 以上の整数で指定してください（現在: {val}）。")
        if max_val is not None and val > max_val:
            self.add(path, f"{key_name} は {max_val} 以下の整数で指定してください（現在: {val}）。")

    def _check_color(self, val: Any, path: IssuePath, key_name: str) -> None:
        if not isinstance(val, str):
            self.add(path, f"{key_name} は '#RRGGBB' 形式の文字列で指定してください（現在: {_type_label(val)}）。")
            return
        if not _HEX_COLOR_RE.match(val.strip()):
            self.add(
                path,
                f"{key_name} = {val!r} は不正な色指定です。",
                hint="#RGB / #RRGGBB / #RRGGBBAA 形式で指定してください（例: '#446FBF'）。",
            )

    def _check_pair(self, val: Any, path: IssuePath, key_name: str, *, positive: bool = False) -> None:
        if not isinstance(val, list) or len(val) != 2 or any(not _is_finite_num(v) for v in val):
            self.add(path, f"{key_name} は数値 2 要素の配列 [x, y] で指定してください（現在: {val!r}）。")
            return
        if positive and (float(val[0]) <= 0 or float(val[1]) <= 0):
            self.add(path, f"{key_name} の各要素は正の数値で指定してください（現在: {val!r}）。")

    def _check_lim(
        self,
        val: Any,
        path: IssuePath,
        key_name: str,
        *,
        scale: str = "linear",
        allow_reversed: bool = False,
    ) -> None:
        if not isinstance(val, list) or len(val) != 2 or any(not _is_finite_num(v) for v in val):
            self.add(path, f"{key_name} は数値 2 要素の配列 [a, b] で指定してください（現在: {val!r}）。")
            return
        lo, hi = float(val[0]), float(val[1])
        if scale == "log" and (lo <= 0 or hi <= 0):
            self.add(path, f"対数スケールの {key_name} は両方とも正の値で指定してください（現在: {val!r}）。")
        elif lo == hi:
            self.add(path, f"{key_name} の両端が同じ値です（現在: {val!r}）。")
        elif not allow_reversed and lo > hi:
            self.add(path, f"{key_name} は 最小 < 最大 になるよう指定してください（現在: {val!r}）。")

    def _check_linestyle(self, val: Any, path: IssuePath) -> None:
        if isinstance(val, str) and val.strip().lower() in self.linestyles:
            return
        try:
            parse_dash_pattern(val)
        except ValueError as exc:
            sug = _suggest_str(val, self.linestyles, alias_group="linestyle") if isinstance(val, str) else None
            self.add(
                path,
                str(exc),
                choices=self.linestyles,
                suggestion=sug,
                hint="任意破線は gnuplot 風文字列（例: '.. -'）または正の数値配列 [dash_pt, gap_pt] でも指定できます。",
            )

    def _check_cmap_ref(self, val: Any, path: IssuePath, key_name: str) -> None:
        if not isinstance(val, str):
            self.add(path, f"{key_name} は文字列で指定してください（現在: {_type_label(val)}）。", choices=self.colormaps)
            return
        low = val.strip().lower()
        base = low[:-2] if low.endswith("_r") else low
        if base not in self.colormaps and base not in self.custom_cmaps_lower:
            all_cmaps = list(self.colormaps) + sorted(self.custom_cmaps_lower)
            self.add(
                path,
                f"{key_name} = {val!r} は未対応です。",
                choices=all_cmaps,
                suggestion=_suggest_str(base, all_cmaps),
            )

    def _check_var_color_options(self, obj: Dict[str, Any], bp: IssuePath) -> None:
        if obj.get("color_col") is not None:
            self._check_col_spec(obj["color_col"], bp + ("color_col",), "color_col")
        if obj.get("color_mode") is not None:
            self._check_enum(obj["color_mode"], self.color_modes, bp + ("color_mode",), "color_mode")
        cnorm = "linear"
        if obj.get("color_norm") is not None:
            res_cn = self._check_enum(obj["color_norm"], self.cmap_norms, bp + ("color_norm",), "color_norm")
            if res_cn:
                cnorm = res_cn
        if obj.get("color_cmap") is not None:
            self._check_cmap_ref(obj["color_cmap"], bp + ("color_cmap",), "color_cmap")
        if obj.get("color_clim") is not None:
            self._check_lim(obj["color_clim"], bp + ("color_clim",), "color_clim", scale="log" if cnorm == "log" else "linear")
        if obj.get("color_palette_base") is not None:
            self._check_int(obj["color_palette_base"], bp + ("color_palette_base",), "color_palette_base")
        if obj.get("color_reverse") is not None:
            self._check_bool(obj["color_reverse"], bp + ("color_reverse",), "color_reverse")

    def _check_var_size_options(self, obj: Dict[str, Any], bp: IssuePath) -> None:
        if obj.get("size_col") is not None:
            self._check_col_spec(obj["size_col"], bp + ("size_col",), "size_col")
        if obj.get("size_mode") is not None:
            self._check_enum(obj["size_mode"], self.size_modes, bp + ("size_mode",), "size_mode")
        if obj.get("size_range") is not None:
            self._check_lim(obj["size_range"], bp + ("size_range",), "size_range", scale="log")
        if obj.get("size_lim") is not None:
            self._check_lim(obj["size_lim"], bp + ("size_lim",), "size_lim")
        if obj.get("size_scale") is not None:
            self._check_num(obj["size_scale"], bp + ("size_scale",), "size_scale", positive=True)

    def _check_marker_and_box_options(self, obj: Dict[str, Any], bp: IssuePath) -> None:
        if obj.get("marker_every") is not None and obj.get("marker_count") is not None:
            self.add(bp + ("marker_count",), "marker_every と marker_count は同時指定できません。")
        for mk in _MARKER_THIN_KEYS:
            if obj.get(mk) is not None:
                v = obj[mk]
                if not _is_int(v) or v == 0:
                    self.add(bp + (mk,), f"{mk} は 0 以外の整数で指定してください（負値で線抜き。現在: {v!r}）。")
        if obj.get("marker_offset") is not None:
            self._check_int(obj["marker_offset"], bp + ("marker_offset",), "marker_offset", min_val=0)
        if obj.get("box_baseline") is not None:
            self._check_num(obj["box_baseline"], bp + ("box_baseline",), "box_baseline")
        for pk in ("box_width", "box_width_rel", "hatch_spacing_mm"):
            if obj.get(pk) is not None:
                self._check_num(obj[pk], bp + (pk,), pk, positive=True)
        if obj.get("box_width_col") is not None:
            self._check_col_spec(obj["box_width_col"], bp + ("box_width_col",), "box_width_col")
        if obj.get("fill_alpha") is not None:
            fa = obj["fill_alpha"]
            if not _is_finite_num(fa) or not (0.0 <= float(fa) <= 1.0):
                self.add(bp + ("fill_alpha",), "fill_alpha は 0.0〜1.0 の数値で指定してください。")
        if obj.get("box_border") is not None:
            self._check_bool(obj["box_border"], bp + ("box_border",), "box_border")
        if obj.get("box_border_color") is not None:
            self._check_color(obj["box_border_color"], bp + ("box_border_color",), "box_border_color")
        if obj.get("hatch") is not None:
            self._check_enum(obj["hatch"], self.hatch_modes, bp + ("hatch",), "hatch")

    def _check_asym_err_options(self, obj: Dict[str, Any], bp: IssuePath, merged: Optional[Dict[str, Any]] = None) -> None:
        if obj.get("err_mode") is not None:
            self._check_enum(obj["err_mode"], self.err_modes, bp + ("err_mode",), "err_mode")
        for ek in (*_X_ERR_ASYM_KEYS, *_Y_ERR_ASYM_KEYS):
            if obj.get(ek) is not None:
                self._check_col_spec(obj[ek], bp + (ek,), ek)
        if obj.get("x_err") is not None and any(obj.get(k) is not None for k in _X_ERR_ASYM_KEYS):
            self.add(bp + ("x_err",), "x_err と x_err_low / x_err_high は同時指定できません。")
        if obj.get("y_err") is not None and any(obj.get(k) is not None for k in _Y_ERR_ASYM_KEYS):
            self.add(bp + ("y_err",), "y_err と y_err_low / y_err_high は同時指定できません。")
        if merged is not None:
            if (merged.get("x_err_low") is not None) != (merged.get("x_err_high") is not None):
                self.add(bp, "x_err_low と x_err_high は両方指定してください。")
            if (merged.get("y_err_low") is not None) != (merged.get("y_err_high") is not None):
                self.add(bp, "y_err_low と y_err_high は両方指定してください。")

    def _check_col_spec(self, val: Any, path: IssuePath, key_name: str) -> None:
        if _is_int(val):
            if val < 1:
                self.add(path, f"{key_name} の列番号は 1 以上で指定してください（現在: {val}）。")
            return
        if isinstance(val, str):
            if not val.strip():
                self.add(path, f"{key_name} に空文字列は指定できません。")
            return
        self.add(path, f"{key_name} は 1始まりの列番号・列名・'$1' 演算式で指定してください（現在: {_type_label(val)}）。")

    def _check_rows_str(self, val: Any, path: IssuePath) -> None:
        if not isinstance(val, str):
            self.add(path, f"rows は文字列で指定してください（例: '1:50', '1:3|4:7'。現在: {_type_label(val)}）。")
            return
        s = val.strip()
        groups = [g.strip() for g in s.split("|")]
        if not s or any(not g for g in groups):
            self.add(path, f"rows = {val!r} に空の区間があります。", hint="例: '1:3|4:7|8:11'")
            return
        for g in groups:
            try:
                parse_row_spec(g)
            except SystemExit as exc:
                self.add(path, f"rows の区間 '{g}' が不正です: {exc}")
                return

    def _check_output_path(self, val: Any, path: IssuePath, key_name: str) -> None:
        if not isinstance(val, str) or not val.strip():
            self.add(path, f"{key_name} は空でない出力パス文字列で指定してください。")
            return
        suf = Path(val.strip()).suffix.lower()
        if suf not in self.out_formats:
            self.add(path, f"{key_name} = {val!r} の拡張子 '{suf or '(なし)'}' は未対応です。", choices=self.out_formats)

    def _check_manual_ticks(self, obj: Dict[str, Any], val_key: str, lbl_key: str, base_path: IssuePath, scale: str) -> None:
        vals = obj.get(val_key)
        lbls = obj.get(lbl_key)
        if lbls is not None and vals is None:
            self.add(base_path + (lbl_key,), f"{lbl_key} を使う場合は {val_key} も指定してください。")
        if vals is not None:
            if not isinstance(vals, list) or not vals:
                self.add(base_path + (val_key,), f"{val_key} は 1 個以上の数値配列で指定してください。")
                return
            for idx, v in enumerate(vals):
                if not _is_finite_num(v):
                    self.add(base_path + (val_key,), f"{val_key}[{idx}] = {v!r} は数値ではありません。")
                    return
                if scale == "log" and float(v) <= 0:
                    self.add(base_path + (val_key,), f"対数スケールの {val_key}[{idx}] = {v} は正の値で指定してください。")
                    return
        if lbls is not None:
            if not isinstance(lbls, list):
                self.add(base_path + (lbl_key,), f"{lbl_key} は文字列配列で指定してください。")
            elif isinstance(vals, list) and len(lbls) != len(vals):
                self.add(
                    base_path + (lbl_key,),
                    f"{lbl_key} の要素数（{len(lbls)}個）が {val_key}（{len(vals)}個）と一致しません。",
                )

    def _check_delimiter(self, val: Any, path: IssuePath) -> None:
        self._check_enum(val, self.delimiters, path, "delimiter", alias_group="delimiter", extra_ok=_EXTRA_DELIMITERS)

    def _check_row_group(self, obj: Dict[str, Any], base_path: IssuePath) -> None:
        if obj.get("rows") is not None and any(obj.get(k) is not None for k in _ROW_RANGE_KEYS):
            self.add(base_path + ("rows",), "rows と row_start / row_end / every は同時指定できません。")
        if obj.get("rows") is not None:
            self._check_rows_str(obj["rows"], base_path + ("rows",))
        if obj.get("row_start") is not None:
            self._check_int(obj["row_start"], base_path + ("row_start",), "row_start")
        if obj.get("row_end") is not None:
            self._check_int(obj["row_end"], base_path + ("row_end",), "row_end")
        if obj.get("every") is not None:
            self._check_int(obj["every"], base_path + ("every",), "every", min_val=1)

    def _check_lw_group(self, obj: Dict[str, Any], base_path: IssuePath) -> None:
        present = [k for k in _LW_KEYS if obj.get(k) is not None]
        if len(present) > 1:
            self.add(base_path + (present[1],), f"{', '.join(present)} が同時指定されています。いずれか1つにしてください。")
        for k in present:
            self._check_num(obj[k], base_path + (k,), k, positive=True)

    def _check_cmap_stops(self, obj: Dict[str, Any], base_path: IssuePath) -> None:
        has_colors = obj.get("colors") is not None
        has_stops = obj.get("stops") is not None
        if has_colors:
            cols = obj["colors"]
            if not isinstance(cols, list) or len(cols) < 2:
                self.add(base_path + ("colors",), "colors は 2 色以上の '#RRGGBB' 配列で指定してください。")
            else:
                for idx, c in enumerate(cols):
                    self._check_color(c, base_path + ("colors",), f"colors[{idx}]")
        if has_stops:
            stops = obj["stops"]
            if not isinstance(stops, list) or len(stops) < 2:
                self.add(base_path + ("stops",), "stops は 2 要素以上の [[位置, '#RRGGBB'], ...] 配列で指定してください。")
            else:
                prev_pos: Optional[float] = None
                for idx, ent in enumerate(stops):
                    if not isinstance(ent, list) or len(ent) != 2 or not _is_finite_num(ent[0]):
                        self.add(base_path + ("stops",), f"stops[{idx}] = {ent!r} は [0〜1の数値, '#RRGGBB'] 形式で指定してください。")
                        continue
                    pos = float(ent[0])
                    if not (0.0 <= pos <= 1.0):
                        self.add(base_path + ("stops",), f"stops[{idx}] の位置 {pos:g} は 0.0〜1.0 の範囲で指定してください。")
                    elif prev_pos is not None and pos < prev_pos:
                        self.add(base_path + ("stops",), f"stops[{idx}] の位置 {pos:g} が直前（{prev_pos:g}）より小さくなっています。")
                    prev_pos = pos
                    self._check_color(ent[1], base_path + ("stops",), f"stops[{idx}][1]")

    def _validate_layout_and_panels(self, root_defaults: Dict[str, Any]) -> None:
        raw_layout = self.raw.get("layout")
        raw_panels = self.raw.get("panel")
        if self.raw.get("batch") is not None:
            self.add(("layout",), "並列パネル（[layout]/[[panel]]）と [batch] は同時指定できません。")

        if raw_layout is not None:
            if not isinstance(raw_layout, dict):
                self.add(("layout",), "[layout] はテーブル形式で記述してください。")
            else:
                self._check_unknown_keys(raw_layout, _LAYOUT_KEYS, ("layout",), "layout")
                for ik in ("rows", "cols", "legend_columns"):
                    if raw_layout.get(ik) is not None:
                        self._check_int(raw_layout[ik], ("layout", ik), ik, min_val=1)
                for fk in ("pad_mm", "col_gap_mm", "row_gap_mm"):
                    if raw_layout.get(fk) is not None:
                        self._check_num(raw_layout[fk], ("layout", fk), fk, non_negative=True)
                for rk in ("col_ratios", "row_ratios"):
                    if raw_layout.get(rk) is not None:
                        rv = raw_layout[rk]
                        if not isinstance(rv, list) or not rv or any(not _is_finite_num(v) or float(v) <= 0 for v in rv):
                            self.add(("layout", rk), f"{rk} は正の数値配列で指定してください。")
                for bk in ("align_axes", "share_x", "share_y", "share_xlim", "share_ylim", "legend_frame", "label_bold"):
                    if raw_layout.get(bk) is not None:
                        self._check_bool(raw_layout[bk], ("layout", bk), bk)
                if raw_layout.get("shared_legend") is not None and raw_layout["shared_legend"] is not False:
                    self._check_enum(raw_layout["shared_legend"], _VALID_SHARED_LEGEND_POS, ("layout", "shared_legend"), "shared_legend")
                if raw_layout.get("legend_label_side") is not None:
                    self._check_enum(raw_layout["legend_label_side"], self.label_sides, ("layout", "legend_label_side"), "legend_label_side")
                if raw_layout.get("legend_label_align") is not None:
                    self._check_enum(raw_layout["legend_label_align"], self.label_aligns, ("layout", "legend_label_align"), "legend_label_align")
                if raw_layout.get("legend_fill") is not None:
                    self._check_color(raw_layout["legend_fill"], ("layout", "legend_fill"), "legend_fill")
                if raw_layout.get("legend_fill_alpha") is not None:
                    self._check_alpha(raw_layout["legend_fill_alpha"], ("layout", "legend_fill_alpha"), "legend_fill_alpha")
                if raw_layout.get("labels") is not None:
                    lv = raw_layout["labels"]
                    if isinstance(lv, bool):
                        pass
                    elif isinstance(lv, list):
                        if any(not isinstance(el, str) for el in lv):
                            self.add(("layout", "labels"), "labels を配列で指定する場合、各要素は文字列にしてください。")
                    else:
                        self._check_enum(lv, _VALID_PANEL_LABEL_MODES, ("layout", "labels"), "labels")
                if raw_layout.get("label_position") is not None:
                    self._check_enum(raw_layout["label_position"], _VALID_PANEL_LABEL_POS, ("layout", "label_position"), "label_position")
                if raw_layout.get("label_offset_mm") is not None:
                    self._check_pair(raw_layout["label_offset_mm"], ("layout", "label_offset_mm"), "label_offset_mm")
                if raw_layout.get("label_size_pt") is not None:
                    self._check_num(raw_layout["label_size_pt"], ("layout", "label_size_pt"), "label_size_pt", positive=True)

        if raw_panels is None:
            self.add(("panel",), "[layout] を指定する場合は [[panel]] を 1 つ以上定義してください。")
            return
        if not isinstance(raw_panels, list) or not raw_panels:
            self.add(("panel",), "[[panel]] は 1 つ以上の配列テーブル形式で記述してください。")
            return

        fig_raw = self.raw.get("figure", {}) if isinstance(self.raw.get("figure"), dict) else {}
        if fig_raw.get("isotropic") is True:
            self.add(("figure", "isotropic"), "並列パネルでは [figure].isotropic ではなく各 [[panel]] に isotropic = true を指定してください。")

        plot_root = self.raw.get("plot", {}) if isinstance(self.raw.get("plot"), dict) else {}
        for k in _PLOT_KEYS:
            if k in self.raw or k in plot_root:
                self.add((k,), f"並列パネルを使う場合、{k} は各 [[panel]] 内に記述してください。")

        allowed_panel_keys = _PANEL_META_KEYS | _figure_allowed_keys()
        for i, pr in enumerate(raw_panels):
            bp: IssuePath = ("panel", i)
            if not isinstance(pr, dict):
                self.add(bp, "[[panel]] の各要素はテーブル形式で記述してください。")
                continue
            self._check_unknown_keys(pr, allowed_panel_keys, bp, "panel")
            for ik in ("row", "col", "rowspan", "colspan"):
                if pr.get(ik) is not None:
                    self._check_int(pr[ik], bp + (ik,), ik, min_val=1)
            if pr.get("aspect_ratio") is not None and pr.get("height_mm") is not None:
                self.add(bp + ("aspect_ratio",), "aspect_ratio と height_mm は同時指定できません。")
            if pr.get("isotropic") is True:
                if pr.get("aspect_ratio") is not None:
                    self.add(bp + ("isotropic",), "isotropic = true と aspect_ratio は同時指定できません。")
                if pr.get("height_mm") is not None:
                    self.add(bp + ("isotropic",), "isotropic = true と height_mm は同時指定できません。")
            self._check_spines(pr, bp)
            if pr.get("font_weight") is not None:
                self._check_font_weight(pr["font_weight"], bp + ("font_weight",))
            p_defaults = dict(root_defaults)
            if isinstance(pr.get("defaults"), dict):
                self._validate_defaults(pr["defaults"], bp + ("defaults",))
                _clear_conflicting_defaults(p_defaults, pr["defaults"])
                p_defaults.update(pr["defaults"])
            if isinstance(pr.get("axes"), dict):
                for axk, axv in pr["axes"].items():
                    if axk not in ("x", "y", "x2", "y2"):
                        self.add(bp + ("axes", axk), f"axes.{axk} は未対応です。", choices=("x", "y", "x2", "y2"))
                    elif isinstance(axv, dict):
                        self._validate_axis(axv, bp + ("axes", axk))
            if isinstance(pr.get("legend"), dict):
                self._validate_legend(pr["legend"], bp + ("legend",))

    def validate(self) -> List[ConfigIssue]:
        if not isinstance(self.raw, dict):
            self.add((), "設定ファイルのルートは TOML テーブルである必要があります。")
            return self.issues

        self._check_unknown_keys(self.raw, _ROOT_KEYS, (), "root")

        # 先に [colormaps.*] を収集して cmap 名検証に使う
        cmaps_def = self.raw.get("colormaps")
        if cmaps_def is not None:
            self._validate_colormaps_def(cmaps_def)

        if "figure" in self.raw:
            self._validate_figure(self.raw["figure"])
        if "defaults" in self.raw:
            self._validate_defaults(self.raw["defaults"], ("defaults",))
        if "axes" in self.raw:
            self._validate_axes_container(self.raw["axes"], ("axes",), ("x", "y", "x2", "y2"))
        if "legend" in self.raw:
            self._validate_legend(self.raw["legend"], ("legend",))
        if "batch" in self.raw:
            self._validate_batch(self.raw["batch"])

        plot_raw = self.raw.get("plot")
        if plot_raw is not None:
            if not isinstance(plot_raw, dict):
                self.add(("plot",), "[plot] はテーブル形式で記述してください。")
                plot_raw = {}
            else:
                self._check_unknown_keys(plot_raw, _PLOT_KEYS, ("plot",), "plot")
        else:
            plot_raw = {}

        root_defaults = self.raw.get("defaults") if isinstance(self.raw.get("defaults"), dict) else {}

        for key in _PLOT_KEYS:
            in_root = key in self.raw
            in_plot = key in plot_raw
            if in_root and in_plot:
                self.add(
                    ("plot", key),
                    f"[[{key}]] と [plot].{key} は同時指定できません。どちらか一方にまとめてください。",
                    prefer="key",
                )
                continue
            if not (in_root or in_plot):
                continue
            items_val = plot_raw[key] if in_plot else self.raw[key]
            base_path: IssuePath = ("plot", key) if in_plot else (key,)
            if isinstance(items_val, dict):
                self.add(
                    base_path,
                    f"{key} は単一テーブルではなく配列で記述してください。",
                    hint=f"[{key}] ではなく [[{key}]]（二重角括弧）または [plot] {key} = [{{ ... }}] で指定します。",
                )
                continue
            if not isinstance(items_val, list):
                self.add(base_path, f"{key} はテーブル配列で指定してください（現在: {_type_label(items_val)}）。")
                continue

            for idx, item in enumerate(items_val):
                ip = base_path + (idx,)
                if not isinstance(item, dict):
                    self.add(ip, f"{_format_path(ip)} はインラインテーブル {{ ... }} で記述してください（現在: {_type_label(item)}）。")
                    continue
                if key == "series":
                    self._validate_series(item, ip, root_defaults, is_inset=False)
                elif key == "colormap":
                    self._validate_colormap(item, ip, root_defaults, is_inset=False)
                elif key == "contour":
                    self._validate_contour(item, ip, root_defaults, is_inset=False)    
                elif key == "vector":
                    self._validate_vector(item, ip, root_defaults, is_inset=False)
                elif key == "fill":
                    self._validate_fill(item, ip)
                elif key == "annotate":
                    self._validate_annotate(item, ip)
                elif key == "inset":
                    self._validate_inset(item, ip, root_defaults)

        if self.raw.get("layout") is not None or self.raw.get("panel") is not None:
            self._validate_layout_and_panels(root_defaults)
        return self.issues

    def _validate_colormaps_def(self, obj: Any) -> None:
        if not isinstance(obj, dict):
            self.add(("colormaps",), "[colormaps] は [colormaps.<名前>] 形式で記述してください。")
            return
        for cname, cdef in obj.items():
            bp: IssuePath = ("colormaps", cname)
            if not isinstance(cdef, dict):
                self.add(bp, f"[colormaps.{cname}] はテーブル形式で記述してください。")
                continue
            self._check_unknown_keys(cdef, _COLORMAP_DEF_KEYS, bp, "colormaps")
            has_c = cdef.get("colors") is not None
            has_s = cdef.get("stops") is not None
            if has_c and has_s:
                self.add(bp, f"[colormaps.{cname}] では colors と stops を同時指定できません。")
            elif not (has_c or has_s):
                self.add(bp, f"[colormaps.{cname}] には colors または stops のいずれかが必要です。")
            else:
                self._check_cmap_stops(cdef, bp)
            self.custom_cmaps_lower.add(cname.strip().lower())

    def _check_spines(self, obj: Dict[str, Any], bp: IssuePath) -> None:
        has_sp = obj.get("spines") is not None
        has_bd = obj.get("border") is not None
        if has_sp and has_bd:
            self.add(bp + ("border",), "spines と border は同時指定できません。")
        for key_name in ("spines", "border"):
            if obj.get(key_name) is None:
                continue
            val = obj[key_name]
            p = bp + (key_name,)
            if isinstance(val, bool):
                continue
            if _is_int(val):
                if not (0 <= val <= 15):
                    self.add(
                        p,
                        f"{key_name} のビットマスクは 0〜15 の整数で指定してください（1=bottom, 2=left, 4=top, 8=right。現在: {val}）。",
                    )
                continue
            if isinstance(val, list):
                for idx, item in enumerate(val):
                    if not isinstance(item, str) or item.strip().lower() not in _SPINE_SIDES:
                        self.add(p, f"{key_name}[{idx}] = {item!r} は未対応です。", choices=_SPINE_SIDES)
                continue
            if isinstance(val, dict):
                for k, v in val.items():
                    if k.strip().lower() not in _SPINE_SIDES:
                        self.add(p + (k,), f"{key_name}.{k} は未対応です。", prefer="key", choices=_SPINE_SIDES)
                    elif not isinstance(v, bool):
                        self.add(p + (k,), f"{key_name}.{k} は true または false で指定してください（現在: {_type_label(v)}）。")
                continue
            self.add(
                p,
                f"{key_name} は bool・辺名配列（['left', 'bottom']）・テーブル・整数（0〜15）で指定してください。",
            )        

    def _validate_figure(self, fig: Any) -> None:
        if not isinstance(fig, dict):
            self.add(("figure",), "[figure] はテーブル形式で記述してください。")
            return
        self._check_unknown_keys(fig, _figure_allowed_keys(), ("figure",), "figure")
        if "preset" in fig:
            self._check_enum(fig["preset"], self.presets, ("figure", "preset"), "preset")
        for k in ("width_mm", "height_mm", "title_size_pt", "font_size_pt", "tick_size_pt", "legend_size_pt", "annot_size_pt", "min_font_pt", "frame_stroke_pt", "tick_len_mm", "minor_tick_scale", "minor_tick_stroke_scale", "grid_major_width_pt", "grid_minor_width_pt", "marker_size_pt", "marker_stroke_pt", "error_bar_width_pt", "error_cap_mm", "colorbar_width_mm", "colorbar_gap_mm", "vector_head_mm"):
            if fig.get(k) is not None:
                self._check_num(fig[k], ("figure", k), k, positive=True)
        for k in ("xtick_pad_mm", "ytick_pad_mm", "xlabel_gap_mm", "ylabel_gap_mm"):
            if fig.get(k) is not None:
                self._check_num(fig[k], ("figure", k), k, non_negative=True)
        self._check_lw_group(fig, ("figure",))
        if fig.get("aspect_ratio") is not None and fig.get("height_mm") is not None:
            self.add(("figure", "aspect_ratio"), "aspect_ratio と height_mm は同時指定できません。")
        if fig.get("isotropic") is not None:
            self._check_bool(fig["isotropic"], ("figure", "isotropic"), "isotropic")
            if fig["isotropic"] is True:
                if fig.get("aspect_ratio") is not None:
                    self.add(("figure", "isotropic"), "isotropic = true と aspect_ratio は同時指定できません。")
                if fig.get("height_mm") is not None:
                    self.add(("figure", "isotropic"), "isotropic = true と height_mm は同時指定できません（width_mm から高さを自動算出）。")
        if fig.get("margin") is not None:
            mg = fig["margin"]
            if not isinstance(mg, dict):
                self.add(("figure", "margin"), "margin は { top_mm = ..., left_mm = ... } 形式で指定してください。")
            else:
                self._check_unknown_keys(mg, _margin_allowed_keys(), ("figure", "margin"), "figure")
                for mk, mv in mg.items():
                    self._check_num(mv, ("figure", "margin", mk), f"margin.{mk}", non_negative=True)
        if fig.get("title_align") is not None:
            self._check_enum(fig["title_align"], _VALID_TITLE_ALIGNS, ("figure", "title_align"), "title_align")
        if fig.get("font_family") is not None:
            self._check_enum(fig["font_family"], ("serif", "sans"), ("figure", "font_family"), "font_family")
        if fig.get("font_weight") is not None:
            self._check_font_weight(fig["font_weight"], ("figure", "font_weight"))
        if fig.get("math_mode") is not None:
            self._check_enum(fig["math_mode"], ("latex", "typst"), ("figure", "math_mode"), "math_mode")
        for ck in ("frame_color", "grid_major_color", "grid_minor_color"):
            if fig.get(ck) is not None:
                self._check_color(fig[ck], ("figure", ck), ck)
        for sk in ("grid_major_style", "grid_minor_style"):
            if fig.get(sk) is not None:
                self._check_enum(fig[sk], self.linestyles, ("figure", sk), sk, alias_group="linestyle")
        if fig.get("palette") is not None:
            pal = fig["palette"]
            if not isinstance(pal, list) or not pal:
                self.add(("figure", "palette"), "palette は 1 色以上の '#RRGGBB' 配列で指定してください。")
            else:
                for idx, c in enumerate(pal):
                    self._check_color(c, ("figure", "palette"), f"palette[{idx}]")
        for dk in ("png_dpi", "cmap_raster_dpi"):
            if fig.get(dk) is not None:
                self._check_int(fig[dk], ("figure", dk), dk, min_val=1)
        if fig.get("vector_head_angle_deg") is not None:
            va = fig["vector_head_angle_deg"]
            if not _is_finite_num(va) or not (5.0 <= float(va) <= 75.0):
                self.add(("figure", "vector_head_angle_deg"), "vector_head_angle_deg は 5〜75 の数値で指定してください。")
        for bk in ("check_units", "lint"):
            if fig.get(bk) is not None:
                self._check_bool(fig[bk], ("figure", bk), bk)
        if fig.get("output") is not None and fig.get("outputs") is not None:
            self.add(("figure", "outputs"), "output と outputs は同時指定できません。")
        if fig.get("output") is not None:
            self._check_output_path(fig["output"], ("figure", "output"), "output")
        if fig.get("outputs") is not None:
            outs = fig["outputs"]
            if not isinstance(outs, list) or not outs:
                self.add(("figure", "outputs"), "outputs は 1 つ以上の出力パス配列で指定してください。")
            else:
                for idx, op in enumerate(outs):
                    self._check_output_path(op, ("figure", "outputs"), f"outputs[{idx}]")
        self._check_spines(fig, ("figure",))            

    def _validate_defaults(self, obj: Any, bp: IssuePath) -> None:
        if not isinstance(obj, dict):
            self.add(bp, f"[{_format_path(bp)}] はテーブル形式で記述してください。")
            return
        self._check_unknown_keys(obj, _DEFAULT_KEYS, bp, "defaults")
        if obj.get("delimiter") is not None:
            self._check_delimiter(obj["delimiter"], bp + ("delimiter",))
        if obj.get("has_header") is not None:
            self._check_bool(obj["has_header"], bp + ("has_header",), "has_header")
        for ck in ("x", "y", "x_err", "y_err"):
            if obj.get(ck) is not None:
                self._check_col_spec(obj[ck], bp + (ck,), ck)
        self._check_row_group(obj, bp)
        if obj.get("x_axis") is not None:
            self._check_enum(obj["x_axis"], self.x_axes, bp + ("x_axis",), "x_axis")
        if obj.get("y_axis") is not None:
            self._check_enum(obj["y_axis"], self.y_axes, bp + ("y_axis",), "y_axis")
        if obj.get("style") is not None:
            self._check_enum(obj["style"], self.styles, bp + ("style",), "style", alias_group="style")
        if obj.get("linestyle") is not None:
         self._check_linestyle(obj["linestyle"], bp + ("linestyle",))
        if obj.get("marker") is not None:
            self._check_enum(obj["marker"], self.markers, bp + ("marker",), "marker", alias_group="marker")
        if obj.get("color") is not None:
            self._check_color(obj["color"], bp + ("color",), "color")
        self._check_lw_group(obj, bp)
        if obj.get("marker_size_pt") is not None:
            self._check_num(obj["marker_size_pt"], bp + ("marker_size_pt",), "marker_size_pt", positive=True)
        self._check_asym_err_options(obj, bp, merged=None)
        self._check_marker_and_box_options(obj, bp)
        self._check_var_color_options(obj, bp)
        self._check_var_size_options(obj, bp)    

    def _validate_axes_container(self, obj: Any, bp: IssuePath, valid_names: Tuple[str, ...]) -> None:
        if not isinstance(obj, dict):
            self.add(bp, f"[{_format_path(bp)}] はテーブル形式で記述してください。")
            return
        for k, v in obj.items():
            if k not in valid_names:
                sug = _suggest_key(k, valid_names, "axes")
                self.add(bp + (k,), f"{_format_path(bp)}.{k} は未対応です（指定可能: {', '.join(valid_names)}）。", prefer="key", suggestion=sug)
                continue
            self._validate_axis(v, bp + (k,))

    def _validate_axis(self, ax: Any, bp: IssuePath) -> None:
        if not isinstance(ax, dict):
            self.add(bp, f"[{_format_path(bp)}] はテーブル形式で記述してください。")
            return
        self._check_unknown_keys(ax, _AXIS_KEYS, bp, "axes")
        for bk in ("enabled", "show_unit"):
            if ax.get(bk) is not None:
                self._check_bool(ax[bk], bp + (bk,), bk)
        if ax.get("minor_ticks") is not None:
            self._check_minor_ticks(ax["minor_ticks"], bp + ("minor_ticks",))
        scale = "linear"
        if ax.get("scale") is not None:
            res = self._check_enum(ax["scale"], self.scales, bp + ("scale",), "scale", alias_group="scale")
            if res:
                scale = res
        if ax.get("show_tick_labels") is not None:
            self._check_bool(ax["show_tick_labels"], bp + ("show_tick_labels",), "show_tick_labels")        
        if ax.get("reverse") is not None:
         self._check_bool(ax["reverse"], bp + ("reverse",), "reverse")
        if ax.get("lim") is not None:
            self._check_lim(ax["lim"], bp + ("lim",), "lim", scale=scale, allow_reversed=True)
        if ax.get("ticks") is not None:
            self._check_int(ax["ticks"], bp + ("ticks",), "ticks", min_val=2)
        if ax.get("tick_step") is not None:
            self._check_num(ax["tick_step"], bp + ("tick_step",), "tick_step", positive=True)
        if ax.get("tick_step") is not None and ax.get("tick_values") is not None:
            self.add(bp + ("tick_values",), "tick_step と tick_values は同時指定できません。")
        self._check_manual_ticks(ax, "tick_values", "tick_labels", bp, scale)
        if ax.get("grid") is not None and not isinstance(ax["grid"], bool):
            self._check_enum(ax["grid"], self.grid_modes, bp + ("grid",), "grid", alias_group="grid")
        if ax.get("log_format") is not None:
            self._check_enum(ax["log_format"], self.log_formats, bp + ("log_format",), "log_format")
        if ax.get("tick_pad_mm") is not None:
            self._check_num(ax["tick_pad_mm"], bp + ("tick_pad_mm",), "tick_pad_mm", non_negative=True)
        if ax.get("zero_line") is not None:
            zl = ax["zero_line"]
            zp = bp + ("zero_line",)
            if isinstance(zl, bool):
                pass
            elif not isinstance(zl, dict):
                self.add(zp, "zero_line は true/false またはテーブル形式で指定してください。")
            else:
                self._check_unknown_keys(zl, _ZERO_LINE_KEYS, zp, "axes")
                if zl.get("enabled") is not None:
                    self._check_bool(zl["enabled"], zp + ("enabled",), "enabled")
                if zl.get("color") is not None:
                    self._check_color(zl["color"], zp + ("color",), "color")
                self._check_lw_group(zl, zp)
                if zl.get("linestyle") is not None:
                    self._check_linestyle(zl["linestyle"], zp + ("linestyle",))
                if zl.get("alpha") is not None:
                    av = zl["alpha"]
                    if not _is_finite_num(av) or not (0.0 <= float(av) <= 1.0):
                        self.add(zp + ("alpha",), "alpha は 0.0〜1.0 の数値で指定してください。")    

    def _validate_legend(self, lg: Any, bp: IssuePath) -> None:
        if not isinstance(lg, dict):
            self.add(bp, f"[{_format_path(bp)}] はテーブル形式で記述してください（例: {{ position = \"upper-left\" }}）。")
            return
        self._check_unknown_keys(lg, _LEGEND_KEYS, bp, "legend")
        for bk in ("enabled", "frame"):
            if lg.get(bk) is not None:
                self._check_bool(lg[bk], bp + (bk,), bk)
        has_at = lg.get("at") is not None
        raw_pos = lg.get("position")
        if has_at and isinstance(raw_pos, list):
            self.add(bp + ("at",), "at と座標配列の position は同時指定できません。")
        elif has_at and raw_pos is not None and str(raw_pos) != "custom":
            self.add(bp + ("at",), f"at と position = {raw_pos!r} は同時指定できません。")
        if has_at:
            self._check_pair(lg["at"], bp + ("at",), "at")
        elif isinstance(raw_pos, list):
            self._check_pair(raw_pos, bp + ("position",), "position")
        elif raw_pos is not None:
            self._check_enum(raw_pos, self.leg_positions, bp + ("position",), "position")
        if lg.get("coord") is not None:
            self._check_enum(lg["coord"], self.coords, bp + ("coord",), "coord")
        if lg.get("anchor") is not None:
            self._check_enum(lg["anchor"], self.leg_anchors, bp + ("anchor",), "anchor", extra_ok=_LEGEND_ANCHOR_ALIASES)
        if lg.get("label_side") is not None:
            self._check_enum(lg["label_side"], self.label_sides, bp + ("label_side",), "label_side")
        if lg.get("label_align") is not None:
            self._check_enum(lg["label_align"], self.label_aligns, bp + ("label_align",), "label_align")
        if lg.get("fill") is not None:
            self._check_color(lg["fill"], bp + ("fill",), "fill")
        if lg.get("fill_alpha") is not None:
            self._check_alpha(lg["fill_alpha"], bp + ("fill_alpha",), "fill_alpha")
        if lg.get("columns") is not None:
            self._check_int(lg["columns"], bp + ("columns",), "columns", min_val=1)

    def _validate_series(self, s: Dict[str, Any], bp: IssuePath, defaults: Dict[str, Any], *, is_inset: bool) -> None:
        self._check_unknown_keys(s, _SERIES_KEYS, bp, "series")
        has_file_raw = s.get("file") is not None
        has_func_raw = s.get("func") is not None
        if has_file_raw and has_func_raw:
            self.add(bp + ("func",), "file と func は同時指定できません。")
        elif not has_file_raw and not has_func_raw and defaults.get("file") is None:
            self.add(bp, "file または func のいずれかを指定してください（[defaults] に file を書くこともできます）。")
        if has_file_raw and (not isinstance(s["file"], str) or not s["file"].strip()):
            self.add(bp + ("file",), "file は空でないファイルパス文字列で指定してください。")
        if has_func_raw and (not isinstance(s["func"], str) or not s["func"].strip()):
            self.add(bp + ("func",), "func は空でない数式文字列で指定してください。")
        if s.get("delimiter") is not None:
            self._check_delimiter(s["delimiter"], bp + ("delimiter",))
        if s.get("has_header") is not None:
            self._check_bool(s["has_header"], bp + ("has_header",), "has_header")
        for ck in ("x", "y", "x_err", "y_err"):
            if s.get(ck) is not None:
                self._check_col_spec(s[ck], bp + (ck,), ck)
        self._check_row_group(s, bp)
        sampling = "auto"
        if s.get("sampling") is not None:
            res = self._check_enum(s["sampling"], self.samplings, bp + ("sampling",), "sampling")
            if res:
                sampling = res
        if s.get("x_range") is not None:
            self._check_lim(s["x_range"], bp + ("x_range",), "x_range", scale="log" if sampling == "log" else "linear")
        if s.get("samples") is not None:
            self._check_int(s["samples"], bp + ("samples",), "samples", min_val=2)
        if s.get("x_axis") is not None:
            res_x = self._check_enum(s["x_axis"], self.x_axes, bp + ("x_axis",), "x_axis")
            if is_inset and res_x and res_x != "x":
                self.add(bp + ("x_axis",), "インセット内では x_axis は 'x' のみ指定できます。")
        if s.get("y_axis") is not None:
            res_y = self._check_enum(s["y_axis"], self.y_axes, bp + ("y_axis",), "y_axis")
            if is_inset and res_y and res_y != "y":
                self.add(bp + ("y_axis",), "インセット内では y_axis は 'y' のみ指定できます。")
        if s.get("axis") is not None:
            res_a = self._check_enum(s["axis"], self.x_axes + self.y_axes, bp + ("axis",), "axis")
            if is_inset and res_a and res_a not in ("x", "y"):
                self.add(bp + ("axis",), "インセット内では axis は 'x' または 'y' のみ指定できます。")
        if s.get("style") is not None:
            self._check_enum(s["style"], self.styles, bp + ("style",), "style", alias_group="style")
        if s.get("linestyle") is not None:
            self._check_linestyle(s["linestyle"], bp + ("linestyle",))
        if s.get("marker") is not None:
            self._check_enum(s["marker"], self.markers, bp + ("marker",), "marker", alias_group="marker")
        if s.get("color") is not None:
            self._check_color(s["color"], bp + ("color",), "color")
        self._check_lw_group(s, bp)
        if s.get("marker_size_pt") is not None:
            self._check_num(s["marker_size_pt"], bp + ("marker_size_pt",), "marker_size_pt", positive=True)
        self._check_marker_and_box_options(s, bp)
        if has_func_raw:
            for fk in _FUNC_FORBIDDEN_KEYS:
                if s.get(fk) is not None:
                    self.add(bp + (fk,), f"関数系列（func）では {fk} は指定できません。")
        else:
            eff = {k: v for k, v in defaults.items() if v is not None}
            _clear_conflicting_defaults(eff, s)
            eff.update(s)
            self._check_asym_err_options(s, bp, merged=eff)
            self._check_var_color_options(s, bp)
            self._check_var_size_options(s, bp)    

    def _validate_colormap(self, cm: Dict[str, Any], bp: IssuePath, defaults: Dict[str, Any], *, is_inset: bool) -> None:
        self._check_unknown_keys(cm, _COLORMAP_KEYS, bp, "colormap")
        if cm.get("file") is None and defaults.get("file") is None:
            self.add(bp, "colormap には file の指定が必要です。")
        elif cm.get("file") is not None and (not isinstance(cm["file"], str) or not cm["file"].strip()):
            self.add(bp + ("file",), "file は空でないファイルパス文字列で指定してください。")
        for ck in ("x", "y", "z"):
            if cm.get(ck) is not None:
                self._check_col_spec(cm[ck], bp + (ck,), ck)
        if cm.get("x_axis") is not None:
            res_x = self._check_enum(cm["x_axis"], self.x_axes, bp + ("x_axis",), "x_axis")
            if is_inset and res_x and res_x != "x":
                self.add(bp + ("x_axis",), "インセット内では x_axis は 'x' のみ指定できます。")
        if cm.get("y_axis") is not None:
            res_y = self._check_enum(cm["y_axis"], self.y_axes, bp + ("y_axis",), "y_axis")
            if is_inset and res_y and res_y != "y":
                self.add(bp + ("y_axis",), "インセット内では y_axis は 'y' のみ指定できます。")
        if cm.get("delimiter") is not None:
            self._check_delimiter(cm["delimiter"], bp + ("delimiter",))
        for bk in ("has_header", "reverse", "colorbar", "binary", "fortran_record", "flip_x", "flip_y"):
            if cm.get(bk) is not None:
                self._check_bool(cm[bk], bp + (bk,), bk)
        norm = "linear"
        if cm.get("norm") is not None:
            res_n = self._check_enum(cm["norm"], self.cmap_norms, bp + ("norm",), "norm")
            if res_n:
                norm = res_n
        has_cmap = cm.get("cmap") is not None
        has_colors = cm.get("colors") is not None
        has_stops = cm.get("stops") is not None
        if has_colors and has_stops:
            self.add(bp + ("stops",), "colors と stops は同時指定できません。")
        if has_cmap and (has_colors or has_stops):
            self.add(bp + ("cmap",), "cmap と colors / stops は同時指定できません。")
        if has_cmap:
            self._check_cmap_ref(cm["cmap"], bp + ("cmap",), "cmap")
        if has_colors or has_stops:
            self._check_cmap_stops(cm, bp)
        if cm.get("clim") is not None:
            self._check_lim(cm["clim"], bp + ("clim",), "clim", scale="log" if norm == "log" else "linear")
        if cm.get("alpha") is not None:
            a = cm["alpha"]
            if not _is_finite_num(a) or not (0.0 <= float(a) <= 1.0):
                self.add(bp + ("alpha",), "alpha は 0.0〜1.0 の数値で指定してください。")
        if cm.get("interpolation") is not None:
            self._check_enum(cm["interpolation"], self.cmap_interps, bp + ("interpolation",), "interpolation")
        if cm.get("colorbar_ticks") is not None:
            self._check_int(cm["colorbar_ticks"], bp + ("colorbar_ticks",), "colorbar_ticks", min_val=2)
        if cm.get("colorbar_position") is not None:
            self._check_enum(cm["colorbar_position"], self.colorbar_positions, bp + ("colorbar_position",), "colorbar_position")    
        if cm.get("colorbar_tick_step") is not None:
            self._check_num(cm["colorbar_tick_step"], bp + ("colorbar_tick_step",), "colorbar_tick_step", positive=True)
        if cm.get("colorbar_tick_step") is not None and cm.get("colorbar_tick_values") is not None:
            self.add(bp + ("colorbar_tick_values",), "colorbar_tick_step と colorbar_tick_values は同時指定できません。")
        self._check_manual_ticks(cm, "colorbar_tick_values", "colorbar_tick_labels", bp, "log" if norm == "log" else "linear")
        if cm.get("raster_dpi") is not None:
            self._check_int(cm["raster_dpi"], bp + ("raster_dpi",), "raster_dpi", min_val=1)
        has_fmt = cm.get("format") is not None
        has_bfmt = cm.get("bin_format") is not None
        bin_fmt: Optional[str] = None
        if has_fmt and has_bfmt:
            self.add(bp + ("bin_format",), "format と bin_format は同時指定できません。")
        elif has_fmt or has_bfmt:
            fk = "bin_format" if has_bfmt else "format"
            bin_fmt = self._check_enum(cm[fk], self.bin_formats, bp + (fk,), fk)
        if cm.get("dtype") is not None:
            self._check_enum(cm["dtype"], self.bin_dtypes, bp + ("dtype",), "dtype")
        if cm.get("endian") is not None:
            self._check_enum(cm["endian"], self.bin_endians, bp + ("endian",), "endian")
        if cm.get("order") is not None:
            self._check_enum(cm["order"], self.bin_orders, bp + ("order",), "order")
        if cm.get("shape") is not None:
            sh = cm["shape"]
            if not isinstance(sh, list) or len(sh) != 2 or any(not _is_int(v) or v < 2 for v in sh):
                self.add(bp + ("shape",), "shape は [nx, ny]（各 2 以上の整数）で指定してください。")
        for rk in ("x_range", "y_range"):
            if cm.get(rk) is not None:
                self._check_lim(cm[rk], bp + (rk,), rk)
        if cm.get("record_cols") is not None:
            self._check_int(cm["record_cols"], bp + ("record_cols",), "record_cols", min_val=3)
        if cm.get("skip_bytes") is not None:
            self._check_int(cm["skip_bytes"], bp + ("skip_bytes",), "skip_bytes", min_val=0)
        if cm.get("nan_value") is not None and not _is_num(cm["nan_value"]):
            self.add(bp + ("nan_value",), f"nan_value は数値で指定してください（現在: {_type_label(cm['nan_value'])}）。")
        for bk in ("transpose", "nonuniform"):
            if cm.get(bk) is not None:
                self._check_bool(cm[bk], bp + (bk,), bk)
        if cm.get("skip_rows") is not None:
            self._check_int(cm["skip_rows"], bp + ("skip_rows",), "skip_rows", min_val=0)
        for pk in ("dx", "dy"):
            if cm.get(pk) is not None:
                self._check_num(cm[pk], bp + (pk,), pk, positive=True)
        if cm.get("origin") is not None:
            self._check_pair(cm["origin"], bp + ("origin",), "origin")
        if cm.get("normalize") is not None:
            self._check_enum(cm["normalize"], self.matrix_normalizes, bp + ("normalize",), "normalize")
        for nk in ("z_scale", "z_offset"):
            if cm.get(nk) is not None:
                self._check_num(cm[nk], bp + (nk,), nk)

        if bin_fmt == "records":
            for badk in ("shape", "x_range", "y_range", "x_file", "y_file", *_MATRIX_ONLY_KEYS):
                if cm.get(badk) is not None:
                    self.add(bp + (badk,), f"format='records' では {badk} を指定できません。")
        elif bin_fmt == "grid":
            for badk in ("record_cols", *_MATRIX_ONLY_KEYS):
                if cm.get(badk) is not None:
                    self.add(bp + (badk,), f"format='grid' では {badk} を指定できません。")
        elif bin_fmt == "matrix":
            if cm.get("binary") is True:
                self.add(bp + ("binary",), "format='matrix' では binary = true は指定できません。")
            for badk in ("record_cols", "shape"):
                if cm.get(badk) is not None:
                    self.add(bp + (badk,), f"format='matrix' では {badk} を指定できません。")
            if _is_int(cm.get("skip_bytes")) and cm["skip_bytes"] > 0:
                self.add(bp + ("skip_bytes",), "format='matrix' では skip_bytes の代わりに skip_rows を使用してください。")

    def _validate_contour(self, ct: Dict[str, Any], bp: IssuePath, defaults: Dict[str, Any], *, is_inset: bool) -> None:
        self._check_unknown_keys(ct, _CONTOUR_KEYS, bp, "contour")

        if ct.get("axis") is not None:
            res_a = self._check_enum(ct["axis"], self.x_axes + self.y_axes, bp + ("axis",), "axis")
            if is_inset and res_a and res_a not in ("x", "y"):
                self.add(bp + ("axis",), "インセット内では axis は 'x' または 'y' のみ指定できます。")

        cm_sub = {k: v for k, v in ct.items() if k in _COLORMAP_KEYS}
        file_eff = cm_sub.get("file") if cm_sub.get("file") is not None else defaults.get("file")
        if (
            cm_sub.get("format") is None
            and cm_sub.get("bin_format") is None
            and cm_sub.get("binary") is not True
            and not any(cm_sub.get(k) is not None for k in ("x", "y", "z", "shape", "dtype", "fortran_record"))
            and isinstance(file_eff, str)
            and Path(file_eff).suffix.lower() not in _BINARY_EXTS_VAL
        ):
            cm_sub["format"] = "matrix"
        self._validate_colormap(cm_sub, bp, defaults, is_inset=is_inset)

        for bk in ("filled", "lines", "color_by_level", "labels"):
            if ct.get(bk) is not None:
                self._check_bool(ct[bk], bp + (bk,), bk)
        filled_eff = ct["filled"] if isinstance(ct.get("filled"), bool) else False
        lines_eff = ct["lines"] if isinstance(ct.get("lines"), bool) else True
        if not filled_eff and not lines_eff:
            self.add(bp, "contour では filled と lines の少なくとも一方を true にしてください。")

        if ct.get("levels") is not None:
            lvs = ct["levels"]
            if not isinstance(lvs, list) or not lvs or any(not _is_finite_num(v) for v in lvs):
                self.add(bp + ("levels",), "levels は 1 個以上の有限数値配列で指定してください。")
        if ct.get("level_count") is not None:
            self._check_int(ct["level_count"], bp + ("level_count",), "level_count", min_val=1)
        if ct.get("level_step") is not None:
            self._check_num(ct["level_step"], bp + ("level_step",), "level_step", positive=True)
        if ct.get("levels") is not None and ct.get("level_step") is not None:
            self.add(bp + ("level_step",), "levels と level_step は同時指定できません。")
        if ct.get("level_range") is not None:
            self._check_lim(ct["level_range"], bp + ("level_range",), "level_range")
        if ct.get("extend") is not None:
            self._check_enum(ct["extend"], _VALID_CONTOUR_EXTEND, bp + ("extend",), "extend")
        if ct.get("color") is not None:
            self._check_color(ct["color"], bp + ("color",), "color")
        self._check_lw_group(ct, bp)
        if ct.get("linestyle") is not None:
            self._check_linestyle(ct["linestyle"], bp + ("linestyle",))
        if ct.get("negative_linestyle") is not None:
            self._check_linestyle(ct["negative_linestyle"], bp + ("negative_linestyle",))
        if ct.get("label_format") is not None and not isinstance(ct["label_format"], str):
            self.add(bp + ("label_format",), "label_format は書式文字列で指定してください（例: '.2f', '.3g'）。")
        for pk in ("label_size_pt", "label_min_length_mm"):
            if ct.get(pk) is not None:
                self._check_num(ct[pk], bp + (pk,), pk, positive=True)
        if ct.get("label_bg") is not None:
            self._check_color(ct["label_bg"], bp + ("label_bg",), "label_bg")
        if ct.get("label_bg_alpha") is not None:
            self._check_alpha(ct["label_bg_alpha"], bp + ("label_bg_alpha",), "label_bg_alpha")            

    def _validate_vector(self, vc: Dict[str, Any], bp: IssuePath, defaults: Dict[str, Any], *, is_inset: bool) -> None:
        self._check_unknown_keys(vc, _VECTOR_KEYS, bp, "vector")
        if vc.get("file") is None and defaults.get("file") is None:
            self.add(bp, "vector には file の指定が必要です。")
        for ck in ("x", "y", "u", "v"):
            if vc.get(ck) is not None:
                self._check_col_spec(vc[ck], bp + (ck,), ck)
        if vc.get("x_axis") is not None:
            res_x = self._check_enum(vc["x_axis"], self.x_axes, bp + ("x_axis",), "x_axis")
            if is_inset and res_x and res_x != "x":
                self.add(bp + ("x_axis",), "インセット内では x_axis は 'x' のみ指定できます。")
        if vc.get("y_axis") is not None:
            res_y = self._check_enum(vc["y_axis"], self.y_axes, bp + ("y_axis",), "y_axis")
            if is_inset and res_y and res_y != "y":
                self.add(bp + ("y_axis",), "インセット内では y_axis は 'y' のみ指定できます。")
        if vc.get("delimiter") is not None:
            self._check_delimiter(vc["delimiter"], bp + ("delimiter",))
        if vc.get("has_header") is not None:
            self._check_bool(vc["has_header"], bp + ("has_header",), "has_header")
        self._check_row_group(vc, bp)
        if vc.get("color") is not None:
            self._check_color(vc["color"], bp + ("color",), "color")
        self._check_lw_group(vc, bp)
        for pk in ("scale", "head_size_mm", "max_len_mm", "ref_value"):
            if vc.get(pk) is not None:
                self._check_num(vc[pk], bp + (pk,), pk, positive=True)
        if vc.get("head_angle_deg") is not None:
            ha = vc["head_angle_deg"]
            if not _is_finite_num(ha) or not (5.0 <= float(ha) <= 75.0):
                self.add(bp + ("head_angle_deg",), "head_angle_deg は 5〜75 の数値で指定してください。")
        if vc.get("anchor") is not None:
            self._check_enum(vc["anchor"], self.vec_anchors, bp + ("anchor",), "anchor")
        self._check_var_color_options(vc, bp)    

    def _validate_fill(self, fl: Dict[str, Any], bp: IssuePath) -> None:
        self._check_unknown_keys(fl, _FILL_KEYS, bp, "fill")
        ftype = "to_zero"
        if fl.get("type") is not None:
            res = self._check_enum(fl["type"], _VALID_FILL_TYPES, bp + ("type",), "type")
            if res:
                ftype = res
        if fl.get("where") is not None:
            self._check_enum(fl["where"], VALID_FILL_WHERE, bp + ("where",), "where")
        if fl.get("series_a") is None:
            self.add(bp, "fill には series_a の指定が必要です。")
        if ftype == "between" and fl.get("series_b") is None:
            self.add(bp, "type = 'between' では series_b の指定が必要です。")
        if fl.get("baseline") is not None:
            self._check_num(fl["baseline"], bp + ("baseline",), "baseline")
        for ck in ("color", "color_above", "color_below", "hatch_color", "border_color"):
            if fl.get(ck) is not None:
                self._check_color(fl[ck], bp + (ck,), ck)
        for ak in ("alpha", "alpha_above", "alpha_below"):
            if fl.get(ak) is not None:
                a = fl[ak]
                if not _is_finite_num(a) or not (0.0 <= float(a) <= 1.0):
                    self.add(bp + (ak,), f"{ak} は 0.0〜1.0 の数値で指定してください。")
        for hk in ("hatch", "hatch_above", "hatch_below"):
            if fl.get(hk) is not None:
                self._check_enum(fl[hk], self.hatch_modes, bp + (hk,), hk)
        for pk in ("hatch_spacing_mm", "hatch_lw_pt", "border_lw_pt"):
            if fl.get(pk) is not None:
                self._check_num(fl[pk], bp + (pk,), pk, positive=True)
        if fl.get("border") is not None:
            self._check_bool(fl["border"], bp + ("border",), "border")

    def _validate_annotate(self, an: Dict[str, Any], bp: IssuePath) -> None:
        self._check_unknown_keys(an, _ANNOT_KEYS, bp, "annotate")
        atype = "text"
        if an.get("type") is not None:
            res = self._check_enum(an["type"], self.annot_types, bp + ("type",), "type")
            if res:
                atype = res
        if an.get("coord") is not None:
            self._check_enum(an["coord"], self.coords, bp + ("coord",), "coord")
        if an.get("x_axis") is not None:
            self._check_enum(an["x_axis"], self.x_axes, bp + ("x_axis",), "x_axis")
        if an.get("y_axis") is not None:
            self._check_enum(an["y_axis"], self.y_axes, bp + ("y_axis",), "y_axis")
        for ck in ("color", "box_fill", "fill"):
            if an.get(ck) is not None:
                self._check_color(an[ck], bp + (ck,), ck)
        self._check_lw_group(an, bp)
        if an.get("linestyle") is not None:
            self._check_linestyle(an["linestyle"], bp + ("linestyle",))
        for ak in ("alpha", "fill_alpha", "box_fill_alpha"):
            if an.get(ak) is not None:
                av = an[ak]
                if not _is_finite_num(av) or not (0.0 <= float(av) <= 1.0):
                    self.add(bp + (ak,), f"{ak} は 0.0〜1.0 の数値で指定してください。")
        for bk in ("tabular", "box", "box_stroke", "both_heads", "stroke", "clip"):
            if an.get(bk) is not None:
                self._check_bool(an[bk], bp + (bk,), bk)
        if an.get("size_pt") is not None:
            self._check_num(an["size_pt"], bp + ("size_pt",), "size_pt", positive=True)
        if an.get("box_pad_mm") is not None:
            self._check_num(an["box_pad_mm"], bp + ("box_pad_mm",), "box_pad_mm", non_negative=True)
        if an.get("rotate_deg") is not None:
            self._check_num(an["rotate_deg"], bp + ("rotate_deg",), "rotate_deg")
        if an.get("head_size_mm") is not None:
            self._check_num(an["head_size_mm"], bp + ("head_size_mm",), "head_size_mm", positive=True)
        if an.get("head_angle_deg") is not None:
            ha = an["head_angle_deg"]
            if not _is_finite_num(ha) or not (5.0 <= float(ha) <= 75.0):
                self.add(bp + ("head_angle_deg",), "head_angle_deg は 5〜75 の数値で指定してください。")
        if an.get("align") is not None and an.get("halign") is not None:
            self.add(bp + ("halign",), "align と halign は同時指定できません。")
        for hk in ("align", "halign"):
            if an.get(hk) is not None:
                self._check_enum(an[hk], self.haligns, bp + (hk,), hk)
        if an.get("valign") is not None:
            self._check_enum(an["valign"], self.valigns, bp + ("valign",), "valign")
        if an.get("at") is not None:
            self._check_pair(an["at"], bp + ("at",), "at")
        if an.get("from") is not None:
            self._check_pair(an["from"], bp + ("from",), "from")
        if an.get("to") is not None:
            self._check_pair(an["to"], bp + ("to",), "to")
        if an.get("size") is not None:
            self._check_pair(an["size"], bp + ("size",), "size", positive=True)
        if atype == "text":
            if an.get("at") is None:
                self.add(bp, "type = 'text' の注釈には at = [x, y] が必要です。")
            if an.get("text") is None:
                self.add(bp, "type = 'text' の注釈には text が必要です。")
        elif atype in ("line", "arrow"):
            if an.get("from") is None or an.get("to") is None:
                self.add(bp, f"type = '{atype}' の注釈には from と to が必要です。")
        elif atype == "rect":
            has_ft = an.get("from") is not None and an.get("to") is not None
            has_as = an.get("at") is not None and an.get("size") is not None
            if not (has_ft or has_as):
                self.add(bp, "type = 'rect' の注釈には (from, to) または (at, size) が必要です。")

    def _validate_inset(self, ins: Dict[str, Any], bp: IssuePath, parent_defaults: Dict[str, Any]) -> None:
        self._check_unknown_keys(ins, _INSET_KEYS, bp, "inset")
        if ins.get("position") is None:
            self.add(bp, "inset には position = [x, y] が必要です。")
        else:
            self._check_pair(ins["position"], bp + ("position",), "position")
        if ins.get("size") is None:
            self.add(bp, "inset には size = [w, h] が必要です。")
        else:
            self._check_pair(ins["size"], bp + ("size",), "size", positive=True)
        if ins.get("position_coord") is not None:
            self._check_enum(ins["position_coord"], self.coords, bp + ("position_coord",), "position_coord")
        if ins.get("anchor") is not None:
            self._check_enum(ins["anchor"], _VALID_INSET_ANCHORS, bp + ("anchor",), "anchor")
        if ins.get("size_unit") is not None:
            self._check_enum(ins["size_unit"], _VALID_SIZE_UNITS, bp + ("size_unit",), "size_unit")
        for pk in ("font_scale", "label_size_pt", "tick_size_pt", "legend_size_pt", "zoom_lw_pt"):
            if ins.get(pk) is not None:
                self._check_num(ins[pk], bp + (pk,), pk, positive=True)
        for bk in ("check_units", "zoom_box", "connectors", "share_parent"):
            if ins.get(bk) is not None:
                self._check_bool(ins[bk], bp + (bk,), bk)
        if ins.get("minor_ticks") is not None:
            self._check_minor_ticks(ins["minor_ticks"], bp + ("minor_ticks",))
        if ins.get("grid") is not None and not isinstance(ins["grid"], bool):
            self._check_enum(ins["grid"], self.grid_modes, bp + ("grid",), "grid", alias_group="grid")
        for ck in ("zoom_color", "frame_fill"):
            if ins.get(ck) is not None:
                self._check_color(ins[ck], bp + (ck,), ck)
        if ins.get("frame_fill_alpha") is not None:
            self._check_alpha(ins["frame_fill_alpha"], bp + ("frame_fill_alpha",), "frame_fill_alpha")
        self._check_spines(ins, bp)        

        # axes vs flat keys
        raw_axes = ins.get("axes")
        if raw_axes is not None:
            self._validate_axes_container(raw_axes, bp + ("axes",), ("x", "y"))
            if isinstance(raw_axes, dict):
                if "x" in raw_axes:
                    dup_x = [k for k in _FLAT_INSET_X_KEYS if ins.get(k) is not None]
                    if dup_x:
                        self.add(bp + (dup_x[0],), f"[inset.axes.x] と {', '.join(dup_x)} は同時指定できません。")
                if "y" in raw_axes:
                    dup_y = [k for k in _FLAT_INSET_Y_KEYS if ins.get(k) is not None]
                    if dup_y:
                        self.add(bp + (dup_y[0],), f"[inset.axes.y] と {', '.join(dup_y)} は同時指定できません。")
        else:
            xscale = "linear"
            if ins.get("xscale") is not None:
                rx = self._check_enum(ins["xscale"], self.scales, bp + ("xscale",), "xscale", alias_group="scale")
                if rx:
                    xscale = rx
            yscale = "linear"
            if ins.get("yscale") is not None:
                ry = self._check_enum(ins["yscale"], self.scales, bp + ("yscale",), "yscale", alias_group="scale")
                if ry:
                    yscale = ry
            if ins.get("xlim") is not None:
                self._check_lim(ins["xlim"], bp + ("xlim",), "xlim", scale=xscale, allow_reversed=True)
            if ins.get("ylim") is not None:
                self._check_lim(ins["ylim"], bp + ("ylim",), "ylim", scale=yscale, allow_reversed=True)
            if ins.get("tick_step_x") is not None:
                self._check_num(ins["tick_step_x"], bp + ("tick_step_x",), "tick_step_x", positive=True)
            if ins.get("tick_step_y") is not None:
                self._check_num(ins["tick_step_y"], bp + ("tick_step_y",), "tick_step_y", positive=True)
            if ins.get("tick_step_x") is not None and ins.get("xticks") is not None:
                self.add(bp + ("xticks",), "tick_step_x と xticks は同時指定できません。")
            if ins.get("tick_step_y") is not None and ins.get("yticks") is not None:
                self.add(bp + ("yticks",), "tick_step_y と yticks は同時指定できません。")
            self._check_manual_ticks(ins, "xticks", "xtick_labels", bp, xscale)
            self._check_manual_ticks(ins, "yticks", "ytick_labels", bp, yscale)
            for tk in ("ticks_x", "ticks_y"):
                if ins.get(tk) is not None:
                    self._check_int(ins[tk], bp + (tk,), tk, min_val=2)
            for lk in ("log_format_x", "log_format_y"):
                if ins.get(lk) is not None:
                    self._check_enum(ins[lk], self.log_formats, bp + (lk,), lk)
            for pk in ("xtick_pad_mm", "ytick_pad_mm"):
                if ins.get(pk) is not None:
                    self._check_num(ins[pk], bp + (pk,), pk, non_negative=True)

        # defaults 継承
        eff_defaults = {k: v for k, v in parent_defaults.items() if k not in ("x_axis", "y_axis")}
        if ins.get("defaults") is not None:
            self._validate_defaults(ins["defaults"], bp + ("defaults",))
            if isinstance(ins["defaults"], dict):
                _clear_conflicting_defaults(eff_defaults, ins["defaults"])
                eff_defaults.update(ins["defaults"])

        # series (親参照 or 独立 [[inset.series]])
        has_own_series = False
        raw_ser = ins.get("series")
        if raw_ser is not None:
            if not isinstance(raw_ser, list):
                self.add(bp + ("series",), "inset.series は親系列名の配列、または [[inset.series]] の配列で指定してください。")
            elif raw_ser and all(isinstance(el, dict) for el in raw_ser):
                has_own_series = True
                for s_i, el in enumerate(raw_ser):
                    self._validate_series(el, bp + ("series", s_i), eff_defaults, is_inset=True)
            elif all(isinstance(el, str) or _is_int(el) for el in raw_ser):
                for s_i, el in enumerate(raw_ser):
                    if _is_int(el) and el < 0:
                        self.add(bp + ("series",), f"inset.series[{s_i}] の親系列番号は 0 以上で指定してください（現在: {el}）。")
            else:
                self.add(bp + ("series",), "inset.series に親系列参照（文字列/整数）と [[inset.series]] を混在させることはできません。")

        has_own_cm = False
        if ins.get("colormap") is not None:
            if not isinstance(ins["colormap"], list):
                self.add(bp + ("colormap",), "inset.colormap は配列（[[inset.colormap]]）で指定してください。")
            else:
                has_own_cm = bool(ins["colormap"])
                for c_i, el in enumerate(ins["colormap"]):
                    if isinstance(el, dict):
                        self._validate_colormap(el, bp + ("colormap", c_i), eff_defaults, is_inset=True)
                    else:
                        self.add(bp + ("colormap", c_i), "インラインテーブルで記述してください。")

        has_own_ct = False
        if ins.get("contour") is not None:
            if not isinstance(ins["contour"], list):
                self.add(bp + ("contour",), "inset.contour は配列（[[inset.contour]]）で指定してください。")
            else:
                has_own_ct = bool(ins["contour"])
                for k_i, el in enumerate(ins["contour"]):
                    if isinstance(el, dict):
                        self._validate_contour(el, bp + ("contour", k_i), eff_defaults, is_inset=True)
                    else:
                        self.add(bp + ("contour", k_i), "インラインテーブルで記述してください。")

        has_own_vec = False
        if ins.get("vector") is not None:
            if not isinstance(ins["vector"], list):
                self.add(bp + ("vector",), "inset.vector は配列（[[inset.vector]]）で指定してください。")
            else:
                has_own_vec = bool(ins["vector"])
                for v_i, el in enumerate(ins["vector"]):
                    if isinstance(el, dict):
                        self._validate_vector(el, bp + ("vector", v_i), eff_defaults, is_inset=True)
                    else:
                        self.add(bp + ("vector", v_i), "インラインテーブルで記述してください。")

        if ins.get("fill") is not None:
            if not isinstance(ins["fill"], list):
                self.add(bp + ("fill",), "inset.fill は配列で指定してください。")
            else:
                for f_i, el in enumerate(ins["fill"]):
                    if isinstance(el, dict):
                        self._validate_fill(el, bp + ("fill", f_i))
        if ins.get("annotate") is not None:
            if not isinstance(ins["annotate"], list):
                self.add(bp + ("annotate",), "inset.annotate は配列で指定してください。")
            else:
                for a_i, el in enumerate(ins["annotate"]):
                    if isinstance(el, dict):
                        self._validate_annotate(el, bp + ("annotate", a_i))
        if ins.get("legend") is not None:
            self._validate_legend(ins["legend"], bp + ("legend",))

        if ins.get("share_parent") is True and (has_own_series or has_own_cm or has_own_ct or has_own_vec):
            self.add(bp + ("share_parent",), "share_parent = true と独立データ（[[inset.series]] 等）は同時指定できません。")

    def _validate_batch(self, bt: Any) -> None:
        bp: IssuePath = ("batch",)
        if not isinstance(bt, dict):
            self.add(bp, "[batch] はテーブル形式で記述してください。")
            return
        self._check_unknown_keys(bt, _BATCH_KEYS, bp, "batch")
        if bt.get("files") is None or not isinstance(bt["files"], str) or not bt["files"].strip():
            self.add(bp + ("files",), "batch.files（glob パターン文字列）の指定が必要です。")
        if bt.get("frame_range") is not None:
            self._check_rows_str(bt["frame_range"], bp + ("frame_range",))
        if bt.get("output") is not None and bt.get("outputs") is not None:
            self.add(bp + ("outputs",), "batch.output と batch.outputs は同時指定できません。")
        if bt.get("output") is not None:
            self._check_output_path(bt["output"], bp + ("output",), "output")
        if bt.get("outputs") is not None:
            outs = bt["outputs"]
            if not isinstance(outs, list) or not outs:
                self.add(bp + ("outputs",), "batch.outputs は 1 つ以上の出力パス配列で指定してください。")
            else:
                for idx, op in enumerate(outs):
                    self._check_output_path(op, bp + ("outputs",), f"outputs[{idx}]")
        if bt.get("jobs") is not None:
            self._check_int(bt["jobs"], bp + ("jobs",), "jobs", min_val=0)
        if bt.get("executor") is not None:
            self._check_enum(bt["executor"], self.batch_executors, bp + ("executor",), "executor")
        if bt.get("index_start") is not None:
            self._check_int(bt["index_start"], bp + ("index_start",), "index_start", min_val=0)
        for bk in ("skip_existing", "lock_limits", "show_progress"):
            if bt.get(bk) is not None:
                self._check_bool(bt[bk], bp + (bk,), bk)
        ts = "fixed"
        if bt.get("time_source") is not None:
            res_ts = self._check_enum(bt["time_source"], self.time_sources, bp + ("time_source",), "time_source")
            if res_ts:
                ts = res_ts
        if ts == "table" and bt.get("time_table") is None:
            self.add(bp, "time_source = 'table' では time_table の指定が必要です。")
        if bt.get("time_index_from") is not None:
            self._check_enum(bt["time_index_from"], _VALID_TIME_INDEX_FROM, bp + ("time_index_from",), "time_index_from")
        for rk in ("step_pattern", "time_pattern"):
            if bt.get(rk) is not None:
                if not isinstance(bt[rk], str):
                    self.add(bp + (rk,), f"{rk} は正規表現文字列で指定してください。")
                else:
                    try:
                        re.compile(bt[rk])
                    except re.error as exc:
                        self.add(bp + (rk,), f"{rk} の正規表現が不正です: {exc}")
        for nk in ("time_start", "time_step", "time_scale", "time_offset"):
            if bt.get(nk) is not None:
                self._check_num(bt[nk], bp + (nk,), nk)
        if bt.get("video") is not None:
            v = bt["video"]
            if not isinstance(v, str) or Path(v).suffix.lower() not in _VALID_VIDEO_EXTS:
                self.add(bp + ("video",), f"video = {v!r} の拡張子が未対応です。", choices=_VALID_VIDEO_EXTS)
        if bt.get("fps") is not None:
            self._check_int(bt["fps"], bp + ("fps",), "fps", min_val=1)
        if bt.get("video_crf") is not None:
            self._check_int(bt["video_crf"], bp + ("video_crf",), "video_crf", min_val=0, max_val=51)


def format_issues(issues: Sequence[ConfigIssue], raw_text: str, path: Path, max_errors: int = 10) -> str:
    locator = _TomlLocator(raw_text)
    total = len(issues)
    shown = issues[:max_errors]
    header = (
        f"エラー: {path.name} の設定に問題が見つかりました。"
        if total == 1
        else f"エラー: {path.name} の設定に {total} 件の問題が見つかりました。"
    )
    out: List[str] = [header]

    for idx, iss in enumerate(shown, start=1):
        span = locator.lookup(iss.path, prefer=iss.prefer)
        loc_tag = f"{path.name}:{span.line}:{span.col}" if span else path.name
        path_lbl = _format_path(iss.path)
        prefix = f"[{idx}/{total}] " if total > 1 else ""
        out.append("")
        out.append(f"{prefix}{loc_tag}  ({path_lbl})")
        if span:
            out.append(_render_snippet(locator.lines, span.line, span.col, span.end_col))
        out.append(f"  原因: {iss.message}")
        if iss.choices:
            joined = ", ".join(iss.choices)
            if len(joined) > 120:
                joined = joined[:117] + "..."
            out.append(f"  候補: {joined}")
        if iss.suggestion:
            out.append(f"  もしかして: {iss.suggestion}")
        if iss.hint:
            out.append(f"  ヒント: {iss.hint}")

    if total > max_errors:
        out.append(f"\n（ほか {total - max_errors} 件の問題があります。上から順に修正して再実行してください。）")
    return "\n".join(out)


def validate_config_dict(raw: Dict[str, Any], raw_text: str, path: Path, max_errors: int = 10) -> None:
    issues = _Validator(raw).validate()
    if issues:
        raise SystemExit(format_issues(issues, raw_text, path, max_errors=max_errors))