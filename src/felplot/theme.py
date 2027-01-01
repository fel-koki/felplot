from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional, Set, Tuple, Union

# 色覚多様性・輝度差に配慮した落ち着いた科学論文向けパレット
DEFAULT_PALETTE: Tuple[str, ...] = (
    "#446FBF",  # コバルトブルー
    "#EC7C31",  # ウォームオレンジ
    "#2A9D8F",  # ティールグリーン
    "#8E6BBF",  # ミュートパープル
    "#C94A53",  # ミュートクリムゾン
    "#264653",  # ディープペトロール
    "#C49A2C",  # オークル
    "#6B7280",  # スレートグレー
)

DEFAULT_MARKER_CYCLE: Tuple[str, ...] = (
    "circle",
    "square",
    "triangle",
    "diamond",
    "circle-open",
    "square-open",
    "triangle-open",
    "diamond-open",
    "plus",
    "cross",
    # 追加マーカー
    "triangle-down",
    "circle-plus",
    "circle-dot",
    "square-dot",
    "triangle-dot",
    "triangle-down-open",
    "triangle-down-dot",
    "diamond-dot",
)

VALID_STYLES = ("lines", "points", "linespoints", "steps", "fsteps", "histeps", "boxes")
VALID_LINESTYLES = ("solid", "dashed", "dotted", "dashdot")
VALID_GRID_STYLES = ("solid", "dashed", "dotted")
VALID_MARKERS = DEFAULT_MARKER_CYCLE
VALID_LABEL_SIDES = ("left", "right")
VALID_LABEL_ALIGNS = ("left", "right")
VALID_LEGEND_POSITIONS = (
    "auto",
    "upper-right",
    "upper-left",
    "lower-right",
    "lower-left",
    "upper-center",
    "lower-center",
    "outside-top",
    "outside-bottom",
)

VALID_SCALES = ("linear", "log")
VALID_GRID_MODES = ("none", "major", "both")
VALID_LOG_FORMATS = ("power", "plain")
VALID_MATH_MODES = ("latex", "typst")
VALID_FONT_WEIGHTS = (
    "thin", "extralight", "light", "regular", "medium",
    "semibold", "bold", "extrabold", "black",
)
VALID_X_AXES = ("x", "x2")
VALID_Y_AXES = ("y", "y2")
VALID_OUTPUT_FORMATS = (".pdf", ".svg", ".png", ".eps")
VALID_DELIMITERS = ("auto", "comma", "tab", "semicolon", "whitespace")
VALID_SAMPLINGS = ("auto", "linear", "log")
# Phase C 追加定数
VALID_TITLE_ALIGNS = ("left", "center", "right")
VALID_ANNOT_TYPES = ("text", "line", "arrow", "rect")
VALID_COORDS = ("data", "axes")
VALID_HALIGNS = ("left", "center", "right")
VALID_VALIGNS = ("top", "middle", "bottom")
VALID_CMAP_NORMS = ("linear", "log", "diverging-zero")
VALID_CMAP_INTERPS = ("nearest", "bilinear")
VALID_COLORMAPS = (
    "viridis",
    "cividis",
    "plasma",
    "inferno",
    "magma",
    "coolwarm",
    "rdbu",
    "gray",
    "greys",
)
VALID_VECTOR_ANCHORS = ("tail", "center", "head")
# Phase C.5 追加定数（バイナリカラーマップ・連番ビルド）
VALID_BIN_DTYPES = (
    "f64", "float64", "double",
    "f32", "float32", "float",
    "i32", "int32", "int",
    "u32", "uint32",
    "i16", "int16",
    "u16", "uint16",
    "i8", "int8",
    "u8", "uint8", "byte",
    "i64", "int64",
    "u64", "uint64",
)
VALID_BIN_ENDIANS = ("little", "big", "native")
VALID_BIN_ORDERS = ("x-fast", "y-fast", "c", "row", "row-major", "fortran", "f", "col", "col-major")
VALID_BIN_FORMATS = ("grid", "records", "matrix")
VALID_TIME_SOURCES = ("fixed", "comment", "filename", "table")
VALID_BATCH_EXECUTORS = ("thread", "process")
VALID_LEGEND_ANCHORS = (
    "top-left", "top-center", "top-right",
    "middle-left", "center", "middle-right",
    "bottom-left", "bottom-center", "bottom-right",
)
VALID_COLORBAR_POSITIONS = ("right", "bottom")
VALID_ERR_MODES = ("delta", "bounds")
VALID_COLOR_MODES = ("auto", "hex", "palette", "cmap")
VALID_SIZE_MODES = ("auto", "direct", "scaled", "area")
VALID_HATCH_MODES = ("none", "slash", "backslash", "cross", "h", "v")
VALID_MATRIX_NORMALIZE = ("none", "max", "absmax", "minmax")


# 本文・CJK・数式のフォント候補ペア（優先順）
FONT_CANDIDATES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "serif": {
        "body": ("New Computer Modern", "STIX Two Text", "Libertinus Serif", "Times New Roman"),
        "cjk": ("Hiragino Mincho ProN", "YuMincho", "Noto Serif CJK JP"),
        "math": ("New Computer Modern Math", "STIX Two Math", "Latin Modern Math"),
    },
    "sans": {
        "body": ("Helvetica Neue", "Arial", "Inter", "Fira Sans", "Roboto", "DejaVu Sans"),
        "cjk": ("Hiragino Sans", "Hiragino Kaku Gothic ProN", "YuGothic", "Noto Sans CJK JP"),
        "math": (
            "Fira Math",
            "Lete Sans Math",
            "New Computer Modern Sans Math",
            "KpMath Sans",
            "STIX Two Math",
            "New Computer Modern Math",
        ),
    },
}

_SERIF_MATH_FALLBACKS = ("New Computer Modern Math", "STIX Two Math", "Latin Modern Math")

PRESETS: Dict[str, Dict[str, Any]] = {
    "paper-1col": {
        "width_mm": 85.0,
        "height_mm": 61.0,
        "margin": {
            "left_mm": 15.0,
            "right_mm": 4.5,
            "top_mm": 4.0,
            "bottom_mm": 13.0,
        },
        "font_family": "serif",
        "font_body": None,
        "font_math": None,
        "font_weight": "regular",
        "math_mode": "latex",
        "font_size_pt": 9.0,
        "tick_size_pt": 8.0,
        "legend_size_pt": 7.5,
        "min_font_pt": 6.5,
        "frame_stroke_pt": 0.65,
        "tick_len_mm": 1.3,
        "minor_tick_scale": 0.5,
        "minor_tick_stroke_scale": 0.62,
        "grid_major_color": "#D4D4D8",
        "grid_major_width_pt": 0.4,
        "grid_major_style": "solid",
        "grid_minor_color": "#EAEAEF",
        "grid_minor_width_pt": 0.25,
        "grid_minor_style": "solid",
        "line_width_pt": 1.15,
        "marker_size_pt": 3.6,
        "marker_stroke_pt": 0.75,
        "error_bar_width_pt": 0.65,
        "error_cap_mm": 1.1,
        "frame_color": "#222222",
        "palette": list(DEFAULT_PALETTE),
        "ticks_x": 5,
        "ticks_y": 5,
        "png_dpi": 300,
        "title_size_pt": 9.5,
        "title_align": "center",
        "annot_size_pt": 8.0,
        "colorbar_width_mm": 3.2,
        "colorbar_gap_mm": 2.4,
        "cmap_raster_dpi": 300,
        "vector_head_mm": 1.6,
        "vector_head_angle_deg": 26.0,
        "vector_line_width_pt": 0.75,
        "xtick_pad_mm": 2.2,
        "ytick_pad_mm": 2.0,
        "xlabel_gap_mm": 1.0,
        "ylabel_gap_mm": 1.0,
    },
    "paper-2col": {
        "width_mm": 170.0,
        "height_mm": 85.0,
        "margin": {
            "left_mm": 16.0,
            "right_mm": 5.0,
            "top_mm": 4.5,
            "bottom_mm": 14.0,
        },
        "font_family": "serif",
        "font_body": None,
        "font_math": None,
        "font_weight": "regular",
        "math_mode": "latex",
        "font_size_pt": 9.5,
        "tick_size_pt": 8.5,
        "legend_size_pt": 8.0,
        "min_font_pt": 6.5,
        "frame_stroke_pt": 0.7,
        "tick_len_mm": 1.5,
        "minor_tick_scale": 0.38,
        "minor_tick_stroke_scale": 0.62,
        "grid_major_color": "#D4D4D8",
        "grid_major_width_pt": 0.4,
        "grid_major_style": "solid",
        "grid_minor_color": "#EAEAEF",
        "grid_minor_width_pt": 0.25,
        "grid_minor_style": "solid",
        "line_width_pt": 1.2,
        "marker_size_pt": 4.0,
        "marker_stroke_pt": 0.8,
        "error_bar_width_pt": 0.7,
        "error_cap_mm": 1.2,
        "frame_color": "#222222",
        "palette": list(DEFAULT_PALETTE),
        "ticks_x": 6,
        "ticks_y": 5,
        "png_dpi": 300,
        "title_size_pt": 10.0,
        "title_align": "center",
        "annot_size_pt": 8.5,
        "colorbar_width_mm": 3.6,
        "colorbar_gap_mm": 2.6,
        "cmap_raster_dpi": 300,
        "vector_head_mm": 1.8,
        "vector_head_angle_deg": 26.0,
        "vector_line_width_pt": 0.85,
        "xtick_pad_mm": 2.2,
        "ytick_pad_mm": 2.0,
        "xlabel_gap_mm": 1.0,
        "ylabel_gap_mm": 1.0,
    },
    "slide-16x9": {
        "width_mm": 160.0,
        "height_mm": 100.0,
        "margin": {
            "left_mm": 24.0,
            "right_mm": 7.0,
            "top_mm": 6.5,
            "bottom_mm": 21.0,
        },
        "font_family": "sans",
        "font_body": None,
        "font_math": None,
        "font_weight": "regular",
        "math_mode": "latex",
        "font_size_pt": 16.0,
        "tick_size_pt": 14.0,
        "legend_size_pt": 13.0,
        "min_font_pt": 12.0,
        "frame_stroke_pt": 1.2,
        "tick_len_mm": 2.2,
        "minor_tick_scale": 0.38,
        "minor_tick_stroke_scale": 0.62,
        "grid_major_color": "#D4D4D8",
        "grid_major_width_pt": 0.75,
        "grid_major_style": "solid",
        "grid_minor_color": "#EAEAEF",
        "grid_minor_width_pt": 0.45,
        "grid_minor_style": "solid",
        "line_width_pt": 2.2,
        "marker_size_pt": 6.2,
        "marker_stroke_pt": 1.3,
        "error_bar_width_pt": 1.2,
        "error_cap_mm": 2.0,
        "frame_color": "#222222",
        "palette": list(DEFAULT_PALETTE),
        "ticks_x": 5,
        "ticks_y": 5,
        "png_dpi": 300,
        "title_size_pt": 18.0,
        "title_align": "center",
        "annot_size_pt": 14.0,
        "colorbar_width_mm": 5.5,
        "colorbar_gap_mm": 4.0,
        "cmap_raster_dpi": 300,
        "vector_head_mm": 3.0,
        "vector_head_angle_deg": 26.0,
        "vector_line_width_pt": 1.5,
        "xtick_pad_mm": 3.0,
        "ytick_pad_mm": 2.8,
        "xlabel_gap_mm": 1.5,
        "ylabel_gap_mm": 1.5,
    },
}


def normalize_font_weight(raw: Any) -> Union[str, int]:
    """Typst text.weight 互換のウェイト値（文字列または 100〜900 の整数）へ正規化する。"""
    if isinstance(raw, bool):
        raise SystemExit("エラー: font_weight はウェイト文字列または 100〜900 の整数で指定してください。")
    if isinstance(raw, int):
        if 100 <= raw <= 900:
            return raw
        raise SystemExit(f"エラー: font_weight={raw} は 100〜900 の整数で指定してください。")
    if isinstance(raw, str):
        key = raw.strip().lower()
        if key in VALID_FONT_WEIGHTS:
            return key
        raise SystemExit(f"エラー: font_weight={raw!r} は未対応です（候補: {VALID_FONT_WEIGHTS}、または 100〜900 の整数）。")
    raise SystemExit("エラー: font_weight はウェイト文字列または 100〜900 の整数で指定してください。")


def resolve_theme(preset_name: str, overrides: Dict[str, Any]) -> Dict[str, Any]:
    if preset_name not in PRESETS:
        valid = ", ".join(sorted(PRESETS.keys()))
        raise SystemExit(f"エラー: 未知のプリセット '{preset_name}' です（利用可能: {valid}）")

    theme = deepcopy(PRESETS[preset_name])
    for key, val in overrides.items():
        if key == "margin" and isinstance(val, dict):
            theme["margin"].update(val)
        elif key in theme:
            theme[key] = val

    if theme["font_family"] not in ("serif", "sans"):
        raise SystemExit("エラー: font_family は 'serif' または 'sans' を指定してください。")
    theme["font_weight"] = normalize_font_weight(theme.get("font_weight", "regular"))
    if theme["math_mode"] not in VALID_MATH_MODES:
        raise SystemExit(f"エラー: math_mode は {VALID_MATH_MODES} から指定してください。")
    if float(theme["minor_tick_scale"]) <= 0:
        raise SystemExit("エラー: minor_tick_scale は正の値を指定してください。")
    if float(theme["minor_tick_stroke_scale"]) <= 0:
        raise SystemExit("エラー: minor_tick_stroke_scale は正の値を指定してください。")
    if float(theme["line_width_pt"]) <= 0:
        raise SystemExit("エラー: line_width_pt / linewidth は正の値を指定してください。")
    if int(theme["png_dpi"]) <= 0:
        raise SystemExit("エラー: png_dpi は正の整数を指定してください。")
    for gkey in ("grid_major_style", "grid_minor_style"):
        if theme[gkey] not in VALID_GRID_STYLES:
            raise SystemExit(f"エラー: {gkey} は {VALID_GRID_STYLES} から指定してください。")
    if theme["title_align"] not in VALID_TITLE_ALIGNS:
        raise SystemExit(f"エラー: title_align は {VALID_TITLE_ALIGNS} から指定してください。")
    for k in (
        "title_size_pt",
        "annot_size_pt",
        "colorbar_width_mm",
        "vector_head_mm",
        "vector_line_width_pt",
    ):
        if float(theme[k]) <= 0:
            raise SystemExit(f"エラー: {k} は正の値を指定してください。")
    if float(theme["colorbar_gap_mm"]) < 0:
        raise SystemExit("エラー: colorbar_gap_mm は 0 以上で指定してください。")
    if int(theme["cmap_raster_dpi"]) <= 0:
        raise SystemExit("エラー: cmap_raster_dpi は正の整数を指定してください。")
    if not (5.0 <= float(theme["vector_head_angle_deg"]) <= 75.0):
        raise SystemExit("エラー: vector_head_angle_deg は 5〜75 度で指定してください。")    
    for k in ("xtick_pad_mm", "ytick_pad_mm", "xlabel_gap_mm", "ylabel_gap_mm"):
        if float(theme[k]) < 0:
            raise SystemExit(f"エラー: {k} は 0 以上で指定してください。")
    return theme


def select_fonts(
    theme: Dict[str, Any],
    available_fonts: Optional[Set[str]] = None,
) -> Tuple[List[str], List[str], Optional[str]]:
    family = str(theme["font_family"])
    cands = FONT_CANDIDATES[family]
    avail_lower: Optional[Dict[str, str]] = (
        {name.lower(): name for name in available_fonts} if available_fonts is not None else None
    )

    def _pick_first(options: Tuple[str, ...]) -> Optional[str]:
        if avail_lower is None:
            return options[0]
        for opt in options:
            found = avail_lower.get(opt.lower())
            if found is not None:
                return found
        return None

    custom_body = theme.get("font_body")
    body_fonts: List[str] = []
    if custom_body:
        if isinstance(custom_body, list):
            body_fonts.extend(str(f) for f in custom_body if str(f).strip())
        else:
            body_fonts.append(str(custom_body).strip())
    else:
        picked_body = _pick_first(cands["body"])
        body_fonts.append(picked_body if picked_body is not None else "New Computer Modern")

    picked_cjk = _pick_first(cands["cjk"])
    if picked_cjk is not None and picked_cjk not in body_fonts:
        body_fonts.append(picked_cjk)

    note: Optional[str] = None
    custom_math = theme.get("font_math")
    if custom_math:
        if isinstance(custom_math, list):
            math_fonts = [str(f) for f in custom_math if str(f).strip()]
        else:
            math_fonts = [str(custom_math).strip()]
    else:
        picked_math = _pick_first(cands["math"])
        chosen = picked_math if picked_math is not None else "New Computer Modern Math"
        math_fonts = [chosen]
        if family == "sans" and avail_lower is not None and chosen in _SERIF_MATH_FALLBACKS:
            note = (
                f"サンセリフ用のOpenType Mathフォント（Fira Math等）が見つからないため、"
                f"数式フォントには '{chosen}' を使用しています（[figure] の font_math で明示指定可能）。"
            )

    return body_fonts, math_fonts, note