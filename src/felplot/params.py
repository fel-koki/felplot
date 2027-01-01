from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from . import theme as _theme


def _choices(attr: str, fallback: str) -> str:
    val = getattr(_theme, attr, None)
    if isinstance(val, (tuple, list)) and val:
        return " | ".join(str(v) for v in val)
    return fallback


def _pdef(key: str, fallback: str = "-") -> str:
    preset = _theme.PRESETS.get("paper-1col", {})
    if key not in preset:
        return fallback
    v = preset[key]
    if isinstance(v, list):
        return f"[{len(v)}色]"
    return str(v)


@dataclass(frozen=True)
class ParamEntry:
    section: str
    key: str
    ptype: str
    default: str
    desc: str
    choices: str = ""
    aliases: Tuple[str, ...] = ()


SECTION_SUMMARIES: Tuple[Tuple[str, str], ...] = (
    ("figure", "図サイズ・枠線 spines・フォント・余白・出力ファイル・全体スタイル"),
    ("defaults", "複数系列で共有する既定値（[inset.defaults] / [[panel]].defaults も可）"),
    ("axes", "x / y / x2 / y2 軸の範囲・反転・単位・対数・目盛・zero_line"),
    ("colormaps", "[colormaps.<名前>] カスタムカラーバー定義"),
    ("plot", "series / colormap / contour / vector / fill / annotate / inset のインライン配列コンテナ"),
    ("series", "折れ線・階段(steps/fsteps/histeps)・棒(boxes)・散布図・非対称誤差棒・可変色/サイズ"),
    ("colormap", "2D カラーマップ（テキスト 3列・matrix CSV・生バイナリ .bin 対応）"),
    ("contour", "2D 等高線（塗り分け contourfill・等高線ライン・ラベル・離散カラーバー）"),
    ("vector", "2D ベクトル場・参照矢印・可変色"),
    ("fill", "曲線下や曲線間の塗りつぶし（above/below 分割・ハッチ・境界線対応）"),
    ("annotate", "テキスト・直線・矢印・長方形の注釈"),
    ("inset", "サブプロット（ズーム共有 / 独立データ・独自軸・独自凡例・spines）"),
    ("legend", "凡例位置（自動 / キーワード / 任意座標 at）・揃え・枠・背景色/透明度"),
    ("layout", "並列パネル配置（rows/cols・余白自動揃え・軸共有・共通凡例・(a)(b)ラベル）"),
    ("panel", "並列パネル内の個別図設定（row/col・rowspan/colspan・独立軸/データ）"),
    ("batch", "連番並列ビルド・タイマー {t} 4方式・共通範囲ロック・動画化"),
)


def _build_catalog() -> List[ParamEntry]:
    return [
        # [figure]
        ParamEntry("figure", "preset", "str", '"paper-1col"', "基本プリセット", _choices("PRESETS", "paper-1col | paper-2col | slide-16x9")),
        ParamEntry("figure", "width_mm", "float", _pdef("width_mm"), "図全体の幅 [mm]"),
        ParamEntry("figure", "height_mm", "float", _pdef("height_mm"), "図全体の高さ [mm]（aspect_ratio / isotropic と排他）"),
        ParamEntry("figure", "aspect_ratio", "float|str", "-", "プロット枠の縦横比 height/width（'square' / 'golden' 可）"),
        ParamEntry("figure", "isotropic", "bool", "false", "x/y 軸を等倍スケール（1:1）に固定（height_mm / aspect_ratio と排他）"),
        ParamEntry("figure", "spines", "bool|list|table|int", "全辺表示", "枠線の個別表示制御（['left','bottom'] / {top=false} / 0〜15）", aliases=("border",)),
        ParamEntry("figure", "margin", "table", "自動拡張", "余白 { top_mm, bottom_mm, left_mm, right_mm }"),
        ParamEntry("figure", "title", "str", '""', "図タイトル（LaTeX数式・{t} テンプレート可）"),
        ParamEntry("figure", "title_size_pt", "float", _pdef("title_size_pt"), "タイトル文字サイズ [pt]"),
        ParamEntry("figure", "title_align", "str", _pdef("title_align", "center"), "タイトル水平揃え", "left | center | right"),
        ParamEntry("figure", "font_family", "str", _pdef("font_family"), "フォント系統", "serif | sans"),
        ParamEntry("figure", "font_body", "str", "自動選択", "本文フォント名の明示指定"),
        ParamEntry("figure", "font_math", "str", "自動選択", "数式フォント名の明示指定"),
        ParamEntry("figure", "font_weight", "str|int", _pdef("font_weight", '"regular"'), "全体のフォントウェイト（文字列または 100〜900 の整数）", _choices("VALID_FONT_WEIGHTS", "thin | extralight | light | regular | medium | semibold | bold | extrabold | black")),
        ParamEntry("figure", "math_mode", "str", _pdef("math_mode"), "数式記法モード", "latex | typst"),
        ParamEntry("figure", "font_size_pt", "float", _pdef("font_size_pt"), "軸ラベル文字サイズ [pt]"),
        ParamEntry("figure", "tick_size_pt", "float", _pdef("tick_size_pt"), "目盛数値サイズ [pt]"),
        ParamEntry("figure", "legend_size_pt", "float", _pdef("legend_size_pt"), "凡例文字サイズ [pt]"),
        ParamEntry("figure", "annot_size_pt", "float", _pdef("annot_size_pt"), "注釈テキスト既定サイズ [pt]"),
        ParamEntry("figure", "min_font_pt", "float", _pdef("min_font_pt"), "Linter の最小フォント基準 [pt]"),
        ParamEntry("figure", "frame_color", "hex", _pdef("frame_color"), "枠線・文字色（#RRGGBB）"),
        ParamEntry("figure", "frame_stroke_pt", "float", _pdef("frame_stroke_pt"), "外枠・主目盛線の太さ [pt]"),
        ParamEntry("figure", "tick_len_mm", "float", _pdef("tick_len_mm"), "主目盛の長さ [mm]"),
        ParamEntry("figure", "minor_tick_scale", "float", _pdef("minor_tick_scale"), "補助目盛長 / 主目盛長 比"),
        ParamEntry("figure", "minor_tick_stroke_scale", "float", _pdef("minor_tick_stroke_scale"), "補助目盛線幅 / 主目盛線幅 比"),
        ParamEntry("figure", "xtick_pad_mm", "float", _pdef("xtick_pad_mm", "2.2"), "x軸枠から目盛数値までの距離 [mm]"),
        ParamEntry("figure", "ytick_pad_mm", "float", _pdef("ytick_pad_mm", "2.0"), "y軸枠から目盛数値までの距離 [mm]"),
        ParamEntry("figure", "xlabel_gap_mm", "float", _pdef("xlabel_gap_mm", "1.0"), "x目盛数値と軸ラベルの隙間 [mm]"),
        ParamEntry("figure", "ylabel_gap_mm", "float", _pdef("ylabel_gap_mm", "1.0"), "y目盛数値と軸ラベルの隙間 [mm]"),
        ParamEntry("figure", "grid_major_color", "hex", _pdef("grid_major_color"), "主グリッド色"),
        ParamEntry("figure", "grid_major_width_pt", "float", _pdef("grid_major_width_pt"), "主グリッド線幅 [pt]"),
        ParamEntry("figure", "grid_major_style", "str", _pdef("grid_major_style"), "主グリッド線種", _choices("VALID_LINESTYLES", "solid | dashed | dotted | dashdot")),
        ParamEntry("figure", "grid_minor_color", "hex", _pdef("grid_minor_color"), "補助グリッド色"),
        ParamEntry("figure", "grid_minor_width_pt", "float", _pdef("grid_minor_width_pt"), "補助グリッド線幅 [pt]"),
        ParamEntry("figure", "grid_minor_style", "str", _pdef("grid_minor_style"), "補助グリッド線種", _choices("VALID_LINESTYLES", "solid | dashed | dotted | dashdot")),
        ParamEntry("figure", "palette", "list[hex]", _pdef("palette"), "系列の既定カラーパレット"),
        ParamEntry("figure", "lw", "float", _pdef("line_width_pt"), "既定の線幅 [pt]", aliases=("linewidth", "line_width_pt")),
        ParamEntry("figure", "marker_size_pt", "float", _pdef("marker_size_pt"), "既定マーカー径 [pt]"),
        ParamEntry("figure", "marker_stroke_pt", "float", _pdef("marker_stroke_pt"), "白抜きマーカー線幅 [pt]"),
        ParamEntry("figure", "error_bar_width_pt", "float", _pdef("error_bar_width_pt"), "誤差棒の線幅 [pt]"),
        ParamEntry("figure", "error_cap_mm", "float", _pdef("error_cap_mm"), "誤差棒キャップ幅 [mm]"),
        ParamEntry("figure", "colorbar_width_mm", "float", _pdef("colorbar_width_mm"), "カラーバー幅 [mm]"),
        ParamEntry("figure", "colorbar_gap_mm", "float", _pdef("colorbar_gap_mm"), "枠とカラーバーの間隔 [mm]"),
        ParamEntry("figure", "cmap_raster_dpi", "int", _pdef("cmap_raster_dpi"), "カラーマップ内部ラスタ解像度 [dpi]"),
        ParamEntry("figure", "vector_head_mm", "float", _pdef("vector_head_mm"), "ベクトル矢頭サイズ [mm]"),
        ParamEntry("figure", "vector_head_angle_deg", "float", _pdef("vector_head_angle_deg"), "ベクトル矢頭開き角 [deg]"),
        ParamEntry("figure", "vector_line_width_pt", "float", _pdef("vector_line_width_pt"), "ベクトル軸線の太さ [pt]"),
        ParamEntry("figure", "output", "str", '"out.pdf"', "出力パス（拡張子: .pdf/.svg/.png/.eps）"),
        ParamEntry("figure", "outputs", "list[str]", "-", "複数形式の同時出力パス配列"),
        ParamEntry("figure", "png_dpi", "int", _pdef("png_dpi"), "PNG 出力解像度 [dpi]（Typst --ppi）"),
        ParamEntry("figure", "check_units", "bool", "true", "Linter で軸・カラーバー単位を検査"),
        ParamEntry("figure", "lint", "bool", "false", "build 時に Linter を常時有効化"),

        # [defaults]
        ParamEntry("defaults", "file", "str", "-", "各系列・カラーマップ・ベクトル場の既定入力ファイル"),
        ParamEntry("defaults", "delimiter", "str", '"auto"', "既定区切り文字", _choices("VALID_DELIMITERS", "auto | comma | tab | semicolon | whitespace")),
        ParamEntry("defaults", "has_header", "bool", "自動判定", "既定ヘッダー行の有無"),
        ParamEntry("defaults", "x", "int|str", "-", "既定の x 列（列名 / 1始まり番号 / '$1' 式）"),
        ParamEntry("defaults", "y", "int|str", "-", "既定の y 列（func 系列には非適用）"),
        ParamEntry("defaults", "x_err", "int|str", "-", "既定の x 誤差列"),
        ParamEntry("defaults", "y_err", "int|str", "-", "既定の y 誤差列"),
        ParamEntry("defaults", "x_err_low", "int|str", "-", "既定の x 下側誤差列（x_err_high と対）"),
        ParamEntry("defaults", "x_err_high", "int|str", "-", "既定の x 上側誤差列（x_err_low と対）"),
        ParamEntry("defaults", "y_err_low", "int|str", "-", "既定の y 下側誤差列（y_err_high と対）"),
        ParamEntry("defaults", "y_err_high", "int|str", "-", "既定の y 上側誤差列（y_err_low と対）"),
        ParamEntry("defaults", "err_mode", "str", '"delta"', "非対称誤差の解釈方式", _choices("VALID_ERR_MODES", "delta | bounds")),
        ParamEntry("defaults", "rows", "str", "-", "既定行範囲（例: '1:50', '1:3|4:7'）"),
        ParamEntry("defaults", "row_start", "int", "-", "開始行（rows と排他）"),
        ParamEntry("defaults", "row_end", "int", "-", "終了行（rows と排他）"),
        ParamEntry("defaults", "every", "int", "-", "間引きステップ（rows と排他）"),
        ParamEntry("defaults", "x_axis", "str", '"x"', "既定 x 軸", _choices("VALID_X_AXES", "x | x2")),
        ParamEntry("defaults", "y_axis", "str", '"y"', "既定 y 軸", _choices("VALID_Y_AXES", "y | y2")),
        ParamEntry("defaults", "style", "str", '"lines"', "既定描画スタイル", _choices("VALID_STYLES", "lines | points | linespoints | steps | fsteps | histeps | boxes")),
        ParamEntry("defaults", "linestyle", "str|list", '"solid"', "既定線種（任意破線パターンも可）", _choices("VALID_LINESTYLES", "solid | dashed | dotted | dashdot")),
        ParamEntry("defaults", "marker", "str", "自動循環", "既定マーカー", _choices("VALID_MARKERS", "circle | square | ...")),
        ParamEntry("defaults", "color", "hex", "パレット順", "既定系列色（#RRGGBB）"),
        ParamEntry("defaults", "lw", "float", "figure値", "既定線幅 [pt]", aliases=("linewidth", "line_width_pt")),
        ParamEntry("defaults", "marker_size_pt", "float", "figure値", "既定マーカー径 [pt]"),
        ParamEntry("defaults", "marker_every", "int", "-", "マーカー描画間隔（負値で線抜き、marker_count と排他）"),
        ParamEntry("defaults", "marker_count", "int", "-", "マーカー描画総数（負値で線抜き、marker_every と排他）"),
        ParamEntry("defaults", "marker_offset", "int", "0", "マーカー描画の開始オフセット"),

        # [axes]
        ParamEntry("axes", "enabled", "bool", "セクション有無", "x2 / y2 軸の有効化"),
        ParamEntry("axes", "label", "str", '""', "軸ラベル（LaTeX 数式可）"),
        ParamEntry("axes", "unit", "str", '""', "単位（無次元なら '-'、非表示なら 'none'）"),
        ParamEntry("axes", "show_unit", "bool", "true", "単位表記 [unit] を描画するか"),
        ParamEntry("axes", "show_tick_labels", "bool", "true", "目盛数値ラベルを表示するか（共有軸では自動 false）"),
        ParamEntry("axes", "scale", "str", '"linear"', "軸スケール", _choices("VALID_SCALES", "linear | log")),
        ParamEntry("axes", "lim", "[a,b]", "自動", "表示範囲（[最大, 最小] で自動反転、対数軸は正）"),
        ParamEntry("axes", "reverse", "bool", "false", "軸の向きを反転するか"),
        ParamEntry("axes", "ticks", "int", "5", "自動目盛の目標個数"),
        ParamEntry("axes", "tick_step", "float", "自動", "目盛刻み幅（tick_values と排他）"),
        ParamEntry("axes", "tick_values", "list[float]", "-", "手動目盛の座標配列"),
        ParamEntry("axes", "tick_labels", "list[str]", "-", "手動目盛の表示ラベル配列（tick_values と同数）"),
        ParamEntry("axes", "minor_ticks", "bool|int", "true", "補助目盛（true=自動 / false・0・1=非表示 / N>=2=主目盛間をN等分＝N-1本、gnuplot準拠）"),
        ParamEntry("axes", "grid", "str|bool", '"none"', "グリッド表示", _choices("VALID_GRID_MODES", "none | major | both")),
        ParamEntry("axes", "log_format", "str", '"power"', "対数軸目盛の書式", _choices("VALID_LOG_FORMATS", "power | decimal | sci")),
        ParamEntry("axes", "tick_pad_mm", "float", "figure値", "この軸の目盛オフセット上書き [mm]"),
        ParamEntry("axes", "zero_line", "bool|table", "false", "ゼロ軸（x=0 または y=0）の描画 { enabled, color, lw, linestyle, alpha }"),

        # [colormaps.*]
        ParamEntry("colormaps", "colors", "list[hex]", "-", "等間隔カスタムカラーバーの色配列（2色以上）"),
        ParamEntry("colormaps", "stops", "list[[pos,hex]]", "-", "位置(0〜1)付きカスタム色配列（同位置連続でステップ境界）"),

        # [plot]
        ParamEntry("plot", "series", "list[table]", "[]", "[[series]] と同等のインライン配列（同時指定不可）"),
        ParamEntry("plot", "colormap", "list[table]", "[]", "[[colormap]] と同等のインライン配列"),
        ParamEntry("plot", "contour", "list[table]", "[]", "[[contour]] と同等のインライン配列"),
        ParamEntry("plot", "vector", "list[table]", "[]", "[[vector]] と同等のインライン配列"),
        ParamEntry("plot", "fill", "list[table]", "[]", "[[fill]] と同等のインライン配列"),
        ParamEntry("plot", "annotate", "list[table]", "[]", "[[annotate]] と同等のインライン配列"),
        ParamEntry("plot", "inset", "list[table]", "[]", "[[inset]] と同等のインライン配列"),

        # [[series]]
        ParamEntry("series", "name", "str", '"series_N"', "系列識別名（inset/fill 参照・警告用）"),
        ParamEntry("series", "file", "str", "-", "入力 CSV/DAT ファイル（func と排他）"),
        ParamEntry("series", "func", "str", "-", "関数式（例: 'sin(2*pi*x)', '2.2*x'。file と排他）"),
        ParamEntry("series", "x_range", "[min,max]", "axes.x範囲", "関数系列の定義域 [最小, 最大]"),
        ParamEntry("series", "samples", "int", "400", "関数系列のサンプル点数"),
        ParamEntry("series", "sampling", "str", '"auto"', "関数サンプリング間隔", _choices("VALID_SAMPLINGS", "auto | linear | log")),
        ParamEntry("series", "x", "int|str", "1列目", "x 列（列名 / 1始まり番号 / '$1' 演算式）"),
        ParamEntry("series", "y", "int|str", "2列目", "y 列（列名 / 1始まり番号 / '$2/1e6' 演算式）"),
        ParamEntry("series", "x_err", "int|str", "-", "対称 x 誤差列"),
        ParamEntry("series", "y_err", "int|str", "-", "対称 y 誤差列"),
        ParamEntry("series", "x_err_low", "int|str", "-", "非対称 x 下側誤差列"),
        ParamEntry("series", "x_err_high", "int|str", "-", "非対称 x 上側誤差列"),
        ParamEntry("series", "y_err_low", "int|str", "-", "非対称 y 下側誤差列"),
        ParamEntry("series", "y_err_high", "int|str", "-", "非対称 y 上側誤差列"),
        ParamEntry("series", "err_mode", "str", '"delta"', "非対称誤差の解釈（delta=差分 / bounds=絶対座標）", _choices("VALID_ERR_MODES", "delta | bounds")),
        ParamEntry("series", "delimiter", "str", '"auto"', "区切り文字", _choices("VALID_DELIMITERS", "auto | comma | tab | semicolon | whitespace")),
        ParamEntry("series", "has_header", "bool", "自動判定", "ヘッダー行の有無"),
        ParamEntry("series", "rows", "str", "-", "行範囲（'1:3|4:7' のように | で線を切断して1系列化可）"),
        ParamEntry("series", "row_start", "int", "-", "開始行（rows と排他）"),
        ParamEntry("series", "row_end", "int", "-", "終了行（rows と排他）"),
        ParamEntry("series", "every", "int", "-", "間引きステップ（rows と排他）"),
        ParamEntry("series", "x_axis", "str", '"x"', "使用する x 軸", _choices("VALID_X_AXES", "x | x2")),
        ParamEntry("series", "y_axis", "str", '"y"', "使用する y 軸", _choices("VALID_Y_AXES", "y | y2")),
        ParamEntry("series", "axis", "str", "-", "x_axis または y_axis の短縮指定"),
        ParamEntry("series", "style", "str", '"lines"', "描画スタイル", _choices("VALID_STYLES", "lines | points | linespoints | steps | fsteps | histeps | boxes")),
        ParamEntry("series", "linestyle", "str|list", '"solid"', "線種（gnuplot風 '.. -' や [dash,gap] pt配列も可）", _choices("VALID_LINESTYLES", "solid | dashed | dotted | dashdot")),
        ParamEntry("series", "marker", "str", "自動循環", "マーカー形状", _choices("VALID_MARKERS", "circle | square | ...")),
        ParamEntry("series", "marker_every", "int", "-", "マーカー間引き間隔（負値でマーカー下の線抜き）", aliases=("pi", "pointinterval")),
        ParamEntry("series", "marker_count", "int", "-", "マーカー総数指定（負値でマーカー下の線抜き）", aliases=("pn", "pointnumber")),
        ParamEntry("series", "marker_offset", "int", "0", "マーカー間引き開始オフセット"),
        ParamEntry("series", "box_baseline", "float", "0.0", "boxes の基準線 y 値"),
        ParamEntry("series", "box_width", "float", "自動", "boxes の固定幅（データ座標）"),
        ParamEntry("series", "box_width_rel", "float", "0.8", "boxes の相対幅（隣接間隔比）"),
        ParamEntry("series", "box_width_col", "int|str", "-", "boxes の個別幅列"),
        ParamEntry("series", "fill_alpha", "float", "0.85", "boxes の塗り不透明度（0.0〜1.0）"),
        ParamEntry("series", "box_border", "bool", "true", "boxes の枠線描画"),
        ParamEntry("series", "box_border_color", "hex", "系列色", "boxes の枠線・ハッチ色"),
        ParamEntry("series", "hatch", "str", '"none"', "boxes のハッチング模様", _choices("VALID_HATCH_MODES", "none | slash | backslash | cross | h | v")),
        ParamEntry("series", "hatch_spacing_mm", "float", "1.8", "boxes ハッチ線間隔 [mm]"),
        ParamEntry("series", "color_col", "int|str", "-", "点・線分・棒ごとの可変色列"),
        ParamEntry("series", "color_mode", "str", '"auto"', "可変色の解釈モード", _choices("VALID_COLOR_MODES", "auto | hex | palette | cmap")),
        ParamEntry("series", "color_cmap", "str", '"viridis"', "color_mode='cmap' 時のカラーマップ名"),
        ParamEntry("series", "color_clim", "[min,max]", "自動", "color_mode='cmap' 時の範囲"),
        ParamEntry("series", "color_norm", "str", '"linear"', "color_mode='cmap' 時の正規化", _choices("VALID_CMAP_NORMS", "linear | log | diverging-zero")),
        ParamEntry("series", "color_palette_base", "int", "0", "color_mode='palette' 時の開始インデックス"),
        ParamEntry("series", "color_reverse", "bool", "false", "可変カラーマップの反転"),
        ParamEntry("series", "size_col", "int|str", "-", "点ごとの可変マーカーサイズ列"),
        ParamEntry("series", "size_mode", "str", '"auto"', "可変サイズの解釈モード", _choices("VALID_SIZE_MODES", "auto | direct | scaled | area")),
        ParamEntry("series", "size_range", "[min,max]", "-", "可変サイズの出力範囲 [pt]"),
        ParamEntry("series", "size_lim", "[min,max]", "自動", "可変サイズ入力値のクリップ範囲"),
        ParamEntry("series", "size_scale", "float", "1.0", "可変サイズの倍率"),
        ParamEntry("series", "color", "hex", "パレット順", "系列色（#RRGGBB）"),
        ParamEntry("series", "lw", "float", "figure値", "線幅 [pt]", aliases=("linewidth", "line_width_pt")),
        ParamEntry("series", "marker_size_pt", "float", "figure値", "マーカー径 [pt]"),
        ParamEntry("series", "label", "str", '""', "凡例ラベル（空なら凡例非表示）"),

        # [[colormap]]
        ParamEntry("colormap", "name", "str", '"colormap_N"', "カラーマップ識別名"),
        ParamEntry("colormap", "file", "str", "-", "入力ファイル（.dat/.csv/.bin 等）"),
        ParamEntry("colormap", "x", "int|str", "1列目", "x 列（テキスト / binary records 用）"),
        ParamEntry("colormap", "y", "int|str", "2列目", "y 列（テキスト / binary records 用）"),
        ParamEntry("colormap", "z", "int|str", "3列目", "値 z 列（テキスト / binary records 用）"),
        ParamEntry("colormap", "x_axis", "str", '"x"', "使用する x 軸", _choices("VALID_X_AXES", "x | x2")),
        ParamEntry("colormap", "y_axis", "str", '"y"', "使用する y 軸", _choices("VALID_Y_AXES", "y | y2")),
        ParamEntry("colormap", "cmap", "str", '"viridis"', "カラーマップ名（末尾 _r 反転可・[colormaps.*] 可）", _choices("VALID_COLORMAPS", "viridis | coolwarm | ...")),
        ParamEntry("colormap", "colors", "list[hex]", "-", "直接指定の等間隔色配列（cmap と排他）"),
        ParamEntry("colormap", "stops", "list[[pos,hex]]", "-", "位置(0〜1)付きの直接指定色配列（cmap と排他）"),
        ParamEntry("colormap", "reverse", "bool", "false", "カラーマップの反転"),
        ParamEntry("colormap", "norm", "str", '"linear"', "正規化方式", _choices("VALID_CMAP_NORMS", "linear | log | diverging-zero")),
        ParamEntry("colormap", "clim", "[min,max]", "自動", "カラーレンジ [最小, 最大]"),
        ParamEntry("colormap", "alpha", "float", "1.0", "不透明度（0.0〜1.0）"),
        ParamEntry("colormap", "interpolation", "str", '"nearest"', "ラスタ補間方式（nearest は隣接値を混ぜない）", _choices("VALID_CMAP_INTERPS", "nearest | bilinear")),
        ParamEntry("colormap", "colorbar", "bool", "true", "カラーバー表示"),
        ParamEntry("colormap", "colorbar_position", "str", '"right"', "カラーバー配置", _choices("VALID_COLORBAR_POSITIONS", "right | bottom")),
        ParamEntry("colormap", "colorbar_label", "str", '""', "カラーバー軸ラベル"),
        ParamEntry("colormap", "colorbar_unit", "str", '""', "カラーバー単位（無次元 '-'）"),
        ParamEntry("colormap", "colorbar_ticks", "int", "5", "カラーバー自動目盛数"),
        ParamEntry("colormap", "colorbar_tick_step", "float", "自動", "カラーバー目盛刻み幅"),
        ParamEntry("colormap", "colorbar_tick_values", "list[float]", "-", "カラーバー手動目盛位置"),
        ParamEntry("colormap", "colorbar_tick_labels", "list[str]", "-", "カラーバー手動目盛ラベル"),
        ParamEntry("colormap", "raster_dpi", "int", "figure値", "ラスタ化解像度上書き [dpi]"),
        ParamEntry("colormap", "delimiter", "str", '"auto"', "テキスト入力時の区切り文字"),
        ParamEntry("colormap", "has_header", "bool", "自動判定", "テキスト入力時のヘッダー有無"),
        ParamEntry("colormap", "binary", "bool", "拡張子自動", "バイナリ読み込みの明示切替"),
        ParamEntry("colormap", "format", "str", '"grid"', "入力構造（grid=生バイナリ配列 / records=行配列 / matrix=2D行列CSV）", _choices("VALID_BIN_FORMATS", "grid | records | matrix"), aliases=("bin_format",)),
        ParamEntry("colormap", "transpose", "bool", "false", "matrix CSV の転置"),
        ParamEntry("colormap", "nonuniform", "bool", "false", "matrix CSV の先頭行/列を x/y 座標として読む"),
        ParamEntry("colormap", "skip_rows", "int", "0", "matrix CSV 先頭スキップ行数"),
        ParamEntry("colormap", "dx", "float", "1.0", "matrix CSV の x 格子幅"),
        ParamEntry("colormap", "dy", "float", "1.0", "matrix CSV の y 格子幅"),
        ParamEntry("colormap", "origin", "[x,y]", "[0,0]", "matrix CSV の原点座標"),
        ParamEntry("colormap", "normalize", "str", '"none"', "matrix CSV の値正規化", _choices("VALID_MATRIX_NORMALIZE", "none | max | absmax | minmax")),
        ParamEntry("colormap", "z_scale", "float", "1.0", "matrix CSV の値倍率"),
        ParamEntry("colormap", "z_offset", "float", "0.0", "matrix CSV の値オフセット"),
        ParamEntry("colormap", "dtype", "str", '"f64"', "バイナリ数値型（C++ double=f64, float=f32）", _choices("VALID_BIN_DTYPES", "f64 | f32 | i32 | ...")),
        ParamEntry("colormap", "endian", "str", '"little"', "バイナリのエンディアン", _choices("VALID_BIN_ENDIANS", "little | big | native")),
        ParamEntry("colormap", "shape", "[nx,ny]", "-", "grid 形式の点数 [x方向, y方向]（x_file/y_file 指定時は省略可）"),
        ParamEntry("colormap", "order", "str", '"x-fast"', "grid 配列の並び（C=[iy][ix]→x-fast / Fortran→y-fast）", _choices("VALID_BIN_ORDERS", "x-fast | y-fast | c | fortran")),
        ParamEntry("colormap", "x_range", "[min,max]", "[0,nx-1]", "grid/matrix 等間隔の x 座標範囲"),
        ParamEntry("colormap", "y_range", "[min,max]", "[0,ny-1]", "grid/matrix 等間隔の y 座標範囲"),
        ParamEntry("colormap", "x_file", "str", "-", "非等間隔格子の 1D x 座標ファイル（txt/bin）"),
        ParamEntry("colormap", "y_file", "str", "-", "非等間隔格子の 1D y 座標ファイル（txt/bin）"),
        ParamEntry("colormap", "record_cols", "int", "3", "records 形式の 1点あたり要素数"),
        ParamEntry("colormap", "skip_bytes", "int", "0", "バイナリ先頭ヘッダのスキップバイト数"),
        ParamEntry("colormap", "fortran_record", "bool", "false", "Fortran unformatted の前後4Bレコード長を除去"),
        ParamEntry("colormap", "flip_x", "bool", "false", "x 方向の反転"),
        ParamEntry("colormap", "flip_y", "bool", "false", "y 方向の反転"),
        ParamEntry("colormap", "nan_value", "float", "-", "欠損扱い（透過描画）にする特殊数値"),

        # [[contour]]
        ParamEntry("contour", "name", "str", '"contour_N"', "等高線識別名"),
        ParamEntry("contour", "file", "str", "-", "入力ファイル（既定で matrix CSV として読込）"),
        ParamEntry("contour", "filled", "bool", "false", "レベル間を塗り分け描画するか（contourfill）"),
        ParamEntry("contour", "lines", "bool", "true", "等高線ラインを描画するか"),
        ParamEntry("contour", "levels", "list[float]", "自動", "明示レベル値配列（level_step と排他）"),
        ParamEntry("contour", "level_count", "int", "8", "自動レベルの目標本数"),
        ParamEntry("contour", "level_step", "float", "-", "レベル間隔（levels と排他）"),
        ParamEntry("contour", "level_range", "[min,max]", "データ範囲", "自動レベル生成の範囲"),
        ParamEntry("contour", "extend", "str", '"both"', "塗り分けの範囲外バンド扱い", "neither | both | min | max"),
        ParamEntry("contour", "color", "hex", "frame_color", "等高線ライン色"),
        ParamEntry("contour", "color_by_level", "bool", "false", "レベル値に応じてカラーマップで線色を着色"),
        ParamEntry("contour", "lw", "float", "自動", "等高線ライン幅 [pt]", aliases=("linewidth", "line_width_pt")),
        ParamEntry("contour", "linestyle", "str|list", '"solid"', "正値/既定レベルの線種"),
        ParamEntry("contour", "negative_linestyle", "str|list", "-", "負値レベルの線種（例: 'dashed'）"),
        ParamEntry("contour", "labels", "bool", "false", "等高線上に数値ラベルを配置するか"),
        ParamEntry("contour", "label_format", "str", '".3g"', "ラベル書式（例: '.2f', '.3g'）"),
        ParamEntry("contour", "label_size_pt", "float", "tick×0.9", "ラベル文字サイズ [pt]"),
        ParamEntry("contour", "label_min_length_mm", "float", "16.0", "ラベルを置く最短ライン長 [mm]"),
        ParamEntry("contour", "label_bg", "hex", '"#FFFFFFE6"', "ラベル背景色（#RRGGBB または #RRGGBBAA）"),
        ParamEntry("contour", "label_bg_alpha", "float", "-", "ラベル背景の不透明度（0.0〜1.0、指定時は label_bg の α を上書き）"),

        # [[vector]]
        ParamEntry("vector", "name", "str", '"vector_N"', "ベクトル場識別名"),
        ParamEntry("vector", "file", "str", "-", "入力ファイル（x, y, u, v）"),
        ParamEntry("vector", "x", "int|str", "1列目", "始点 x 列"),
        ParamEntry("vector", "y", "int|str", "2列目", "始点 y 列"),
        ParamEntry("vector", "u", "int|str", "3列目", "x 成分 u 列"),
        ParamEntry("vector", "v", "int|str", "4列目", "y 成分 v 列"),
        ParamEntry("vector", "x_axis", "str", '"x"', "使用する x 軸", _choices("VALID_X_AXES", "x | x2")),
        ParamEntry("vector", "y_axis", "str", '"y"', "使用する y 軸", _choices("VALID_Y_AXES", "y | y2")),
        ParamEntry("vector", "rows", "str", "-", "行範囲（| 区切り可）"),
        ParamEntry("vector", "every", "int", "-", "間引きステップ（rows と排他）"),
        ParamEntry("vector", "color", "hex", "パレット順", "矢印色"),
        ParamEntry("vector", "color_col", "int|str", "-", "矢印ごとの可変色列"),
        ParamEntry("vector", "color_mode", "str", '"auto"', "可変色の解釈モード", _choices("VALID_COLOR_MODES", "auto | hex | palette | cmap")),
        ParamEntry("vector", "color_cmap", "str", '"viridis"', "color_mode='cmap' 時のカラーマップ名"),
        ParamEntry("vector", "color_clim", "[min,max]", "自動", "color_mode='cmap' 時の範囲"),
        ParamEntry("vector", "color_norm", "str", '"linear"', "color_mode='cmap' 時の正規化", _choices("VALID_CMAP_NORMS", "linear | log | diverging-zero")),
        ParamEntry("vector", "lw", "float", "figure値", "矢印線の太さ [pt]", aliases=("linewidth", "line_width_pt")),
        ParamEntry("vector", "scale", "float", "自動(95%)", "矢印長さ倍率 [mm / 単位]"),
        ParamEntry("vector", "head_size_mm", "float", "figure値", "矢頭サイズ [mm]"),
        ParamEntry("vector", "head_angle_deg", "float", "figure値", "矢頭開き角 [5〜75 deg]"),
        ParamEntry("vector", "anchor", "str", '"tail"', "矢印の基準点", _choices("VALID_VECTOR_ANCHORS", "tail | center | head")),
        ParamEntry("vector", "max_len_mm", "float", "-", "矢印最大長の上限 [mm]"),
        ParamEntry("vector", "ref_value", "float", "-", "参照矢印の大きさ（指定時に枠内へ凡例矢印を表示）"),
        ParamEntry("vector", "ref_label", "str", "-", "参照矢印ラベル（省略時は ref_value + ref_unit）"),
        ParamEntry("vector", "ref_unit", "str", '""', "参照矢印の単位"),
        ParamEntry("vector", "label", "str", '""', "ラベル"),

        # [[fill]]
        ParamEntry("fill", "type", "str", '"to_zero"', "塗り方式", "to_zero | to_value | between"),
        ParamEntry("fill", "where", "str", '"both"', "上下分割条件（filledcurves above/below）", "both | above | below"),
        ParamEntry("fill", "series_a", "str|int", "-", "対象系列名または0始まり番号"),
        ParamEntry("fill", "series_b", "str|int", "-", "相手系列（type='between' 時に必須）"),
        ParamEntry("fill", "baseline", "float", "0.0", "基準値（type='to_value' 時）"),
        ParamEntry("fill", "color", "hex", "series_a色", "塗りつぶし色"),
        ParamEntry("fill", "color_above", "hex", "color値", "series_a > 基準領域の色"),
        ParamEntry("fill", "color_below", "hex", "color値", "series_a < 基準領域の色"),
        ParamEntry("fill", "alpha", "float", "0.16", "塗りの不透明度（0.0〜1.0）"),
        ParamEntry("fill", "alpha_above", "float", "alpha値", "上側領域の不透明度"),
        ParamEntry("fill", "alpha_below", "float", "alpha値", "下側領域の不透明度"),
        ParamEntry("fill", "hatch", "str", '"none"', "ハッチング模様", _choices("VALID_HATCH_MODES", "none | slash | backslash | cross | h | v")),
        ParamEntry("fill", "hatch_above", "str", "hatch値", "上側領域のハッチング"),
        ParamEntry("fill", "hatch_below", "str", "hatch値", "下側領域のハッチング"),
        ParamEntry("fill", "hatch_spacing_mm", "float", "1.8", "ハッチ線間隔 [mm]"),
        ParamEntry("fill", "hatch_color", "hex", "塗り色", "ハッチ線色"),
        ParamEntry("fill", "hatch_lw_pt", "float", "0.45", "ハッチ線幅 [pt]"),
        ParamEntry("fill", "border", "bool", "false", "塗り領域の外周境界線を描画"),
        ParamEntry("fill", "border_color", "hex", "塗り色", "境界線色"),
        ParamEntry("fill", "border_lw_pt", "float", "0.6", "境界線幅 [pt]"),

        # [[annotate]]
        ParamEntry("annotate", "type", "str", '"text"', "注釈種別", _choices("VALID_ANNOT_TYPES", "text | line | arrow | rect")),
        ParamEntry("annotate", "coord", "str", '"data"', "座標系（data=データ値 / axes=0..1比率）", _choices("VALID_COORDS", "data | axes")),
        ParamEntry("annotate", "x_axis", "str", '"x"', "参照 x 軸（data 座標時）"),
        ParamEntry("annotate", "y_axis", "str", '"y"', "参照 y 軸（data 座標時）"),
        ParamEntry("annotate", "color", "hex", "frame_color", "文字・線色"),
        ParamEntry("annotate", "lw", "float", "frame値", "線幅 [pt]", aliases=("linewidth", "line_width_pt")),
        ParamEntry("annotate", "linestyle", "str|list", '"solid"', "線種（任意破線パターンも可）", _choices("VALID_LINESTYLES", "solid | dashed | dotted | dashdot")),
        ParamEntry("annotate", "alpha", "float", "1.0", "文字・線全体の不透明度（0.0〜1.0）"),
        ParamEntry("annotate", "at", "[x,y]", "-", "配置座標（text / rect の左下）"),
        ParamEntry("annotate", "text", "str", "-", "描画テキスト（text 時・LaTeX 数式可）"),
        ParamEntry("annotate", "size_pt", "float", "annot_size_pt", "文字サイズ [pt]"),
        ParamEntry("annotate", "align", "str", '"left"', "水平揃え", _choices("VALID_HALIGNS", "left | center | right"), aliases=("halign",)),
        ParamEntry("annotate", "valign", "str", '"bottom"', "垂直揃え", _choices("VALID_VALIGNS", "top | middle | bottom")),
        ParamEntry("annotate", "rotate_deg", "float", "0.0", "反時計回り回転角 [deg]"),
        ParamEntry("annotate", "tabular", "bool", "false", "等幅ライニング数字で描画（タイマー向け）"),
        ParamEntry("annotate", "box", "bool", "false", "text 背景ボックスの有無"),
        ParamEntry("annotate", "box_fill", "hex", '"#FFFFFFDD"', "text 背景色（#RRGGBB または #RRGGBBAA）"),
        ParamEntry("annotate", "box_fill_alpha", "float", "-", "text 背景の不透明度（0.0〜1.0、指定時は box_fill の α を上書き）"),
        ParamEntry("annotate", "box_stroke", "bool", "false", "text 背景ボックス枠線"),
        ParamEntry("annotate", "box_pad_mm", "float", "0.9", "text ボックス内側余白 [mm]"),
        ParamEntry("annotate", "from", "[x,y]", "-", "始点（line / arrow / rect）"),
        ParamEntry("annotate", "to", "[x,y]", "-", "終点（line / arrow / rect）"),
        ParamEntry("annotate", "size", "[w,h]", "-", "幅・高さ（rect で at と併用）"),
        ParamEntry("annotate", "head_size_mm", "float", "figure値", "矢頭サイズ [mm]（arrow 時）"),
        ParamEntry("annotate", "head_angle_deg", "float", "figure値", "矢頭開き角 [5〜75 deg]"),
        ParamEntry("annotate", "both_heads", "bool", "false", "両端矢印（arrow 時）"),
        ParamEntry("annotate", "fill", "hex", "-", "rect 塗り色"),
        ParamEntry("annotate", "fill_alpha", "float", "0.15", "rect 塗り不透明度（0.0〜1.0）"),
        ParamEntry("annotate", "stroke", "bool", "true", "rect 枠線表示"),

        # [[inset]]
        ParamEntry("inset", "name", "str", '"inset_N"', "インセット識別名"),
        ParamEntry("inset", "position", "[x,y]", "-", "配置基準座標"),
        ParamEntry("inset", "position_coord", "str", '"axes"', "position の座標系", _choices("VALID_COORDS", "data | axes")),
        ParamEntry("inset", "anchor", "str", '"bottom-left"', "position に合わせる角", "bottom-left | bottom-right | top-left | top-right"),
        ParamEntry("inset", "size", "[w,h]", "-", "インセット枠のサイズ"),
        ParamEntry("inset", "size_unit", "str", '"axes"', "size の単位", "axes | mm"),
        ParamEntry("inset", "axes", "table", "-", "独自軸設定 { x = {...}, y = {...} }（[axes.x/y] と同キー）"),
        ParamEntry("inset", "defaults", "table", "親継承", "インセット内系列の既定値（[defaults] と同キー）"),
        ParamEntry("inset", "share_parent", "bool", "自動", "親系列を共有ズームするか（独立 series 指定時は false）"),
        ParamEntry("inset", "series", "list", "親全系列", "親系列名の配列、または [[inset.series]] の独立系列配列"),
        ParamEntry("inset", "colormap", "list[table]", "[]", "インセット独立カラーマップ"),
        ParamEntry("inset", "contour", "list[table]", "[]", "インセット独立等高線"),
        ParamEntry("inset", "vector", "list[table]", "[]", "インセット独立ベクトル場"),
        ParamEntry("inset", "fill", "list[table]", "[]", "インセット独立塗り"),
        ParamEntry("inset", "annotate", "list[table]", "[]", "インセット内注釈"),
        ParamEntry("inset", "legend", "table", "無効", "インセット内凡例（[legend] と同キー）"),
        ParamEntry("inset", "spines", "bool|list|table|int", "全辺表示", "インセット枠線の個別制御", aliases=("border",)),
        ParamEntry("inset", "font_scale", "float", "0.85", "親フォントサイズに対する一括倍率"),
        ParamEntry("inset", "label_size_pt", "float", "親×倍率", "インセット軸ラベルサイズ [pt]"),
        ParamEntry("inset", "tick_size_pt", "float", "親×倍率", "インセット目盛サイズ [pt]"),
        ParamEntry("inset", "legend_size_pt", "float", "親×倍率", "インセット凡例サイズ [pt]"),
        ParamEntry("inset", "check_units", "bool", "false", "インセット軸の単位を Linter 検査するか"),
        ParamEntry("inset", "zoom_box", "bool", "share_parent連動", "親プロット上に拡大枠を描くか"),
        ParamEntry("inset", "zoom_color", "hex", "frame_color", "拡大枠・引き出し線の色"),
        ParamEntry("inset", "zoom_lw_pt", "float", "0.55", "拡大枠・引き出し線の太さ [pt]"),
        ParamEntry("inset", "connectors", "bool", "share_parent連動", "拡大枠とインセットを線で結ぶか"),
        ParamEntry("inset", "frame_fill", "hex", '"#FFFFFFF2"', "インセット背景色（#RRGGBB または #RRGGBBAA）"),
        ParamEntry("inset", "frame_fill_alpha", "float", "-", "インセット背景の不透明度（0.0〜1.0、指定時は frame_fill の α を上書き）"),
        ParamEntry("inset", "minor_ticks", "bool|int", "false", "axes 未指定時の補助目盛既定値（bool または N 等分整数）"),
        ParamEntry("inset", "grid", "str|bool", '"none"', "axes 未指定時のグリッド既定値"),

        # [legend]
        ParamEntry("legend", "enabled", "bool", "true", "凡例の表示"),
        ParamEntry("legend", "position", "str|[x,y]", '"auto"', "配置位置キーワード、または [x, y] 任意座標", _choices("VALID_LEGEND_POSITIONS", "auto | upper-right | ...")),
        ParamEntry("legend", "at", "[x,y]", "-", "任意配置座標（position と排他）"),
        ParamEntry("legend", "coord", "str", '"axes"', "at の座標系（data / axes）", _choices("VALID_COORDS", "data | axes")),
        ParamEntry("legend", "anchor", "str", '"top-right"', "at に合わせる凡例ボックスの基準点", _choices("VALID_LEGEND_ANCHORS", "top-left | center | bottom-right | ...")),
        ParamEntry("legend", "label_side", "str", '"left"', "文字を記号のどちら側に置くか", _choices("VALID_LABEL_SIDES", "left | right")),
        ParamEntry("legend", "label_align", "str", '"left"', "ラベル文字列の揃え", _choices("VALID_LABEL_ALIGNS", "left | right")),
        ParamEntry("legend", "frame", "bool", "true", "凡例ボックス枠線の表示"),
        ParamEntry("legend", "fill", "hex", '"#FFFFFF"', "凡例ボックス背景色（#RRGGBB、または互換 #RRGGBBAA）"),
        ParamEntry("legend", "fill_alpha", "float", "0.92", "凡例ボックス背景の不透明度（0.0=完全透明〜1.0=不透明）"),
        ParamEntry("legend", "columns", "int", "1", "凡例の列数"),

        # [layout]
        ParamEntry("layout", "rows", "int", "自動", "グリッドの行数"),
        ParamEntry("layout", "cols", "int", "自動", "グリッドの列数"),
        ParamEntry("layout", "pad_mm", "float", "1.0", "図全体の外周余白 [mm]"),
        ParamEntry("layout", "col_gap_mm", "float", "4.0", "列間の隙間 [mm]"),
        ParamEntry("layout", "row_gap_mm", "float", "4.0", "行間の隙間 [mm]"),
        ParamEntry("layout", "col_ratios", "list[float]", "等幅", "各列のプロット枠幅比（cols 個）"),
        ParamEntry("layout", "row_ratios", "list[float]", "等高", "各行のプロット枠高さ比（rows 個）"),
        ParamEntry("layout", "align_axes", "bool", "true", "各行・各列のプロット枠を自動整列するか"),
        ParamEntry("layout", "share_x", "bool", "false", "下段以外の x 目盛数値・軸ラベルを自動非表示"),
        ParamEntry("layout", "share_y", "bool", "false", "左端以外の y 目盛数値・軸ラベルを自動非表示"),
        ParamEntry("layout", "share_xlim", "bool", "false", "全パネルの x 軸範囲を自動統一"),
        ParamEntry("layout", "share_ylim", "bool", "false", "全パネルの y 軸範囲を自動統一"),
        ParamEntry("layout", "shared_legend", "str|bool", '"none"', "全パネル共通凡例の位置", "none | top | bottom | left | right"),
        ParamEntry("layout", "legend_columns", "int", "自動", "共通凡例の列数"),
        ParamEntry("layout", "legend_label_side", "str", '"left"', "共通凡例の文字側", "left | right"),
        ParamEntry("layout", "legend_label_align", "str", '"left"', "共通凡例の文字揃え", "left | right"),
        ParamEntry("layout", "legend_frame", "bool", "true", "共通凡例の枠線表示"),
        ParamEntry("layout", "legend_fill", "hex", '"#FFFFFF"', "共通凡例の背景色（#RRGGBB、または互換 #RRGGBBAA）"),
        ParamEntry("layout", "legend_fill_alpha", "float", "0.92", "共通凡例の背景不透明度（0.0=完全透明〜1.0=不透明）"),
        ParamEntry("layout", "labels", "str|bool|list", '"auto"', "パネルラベル（auto=(a)(b) / paren-upper / 文字列配列 / false）"),
        ParamEntry("layout", "label_position", "str", '"outer-top-left"', "パネルラベルの配置位置", "outer-top-left | inner-top-left | inner-top-right"),
        ParamEntry("layout", "label_bold", "bool", "true", "パネルラベルを太字にするか"),
        ParamEntry("layout", "label_offset_mm", "[dx,dy]", "[0,0]", "パネルラベル位置の微調整 [mm]"),
        ParamEntry("layout", "label_size_pt", "float", "font×1.1", "パネルラベル文字サイズ [pt]"),
        ParamEntry("layout", "xlabel", "str", '""', "グリッド下部の共通 x 軸ラベル"),
        ParamEntry("layout", "xunit", "str", '""', "共通 x 軸の単位"),
        ParamEntry("layout", "ylabel", "str", '""', "グリッド左側の共通 y 軸ラベル"),
        ParamEntry("layout", "yunit", "str", '""', "共通 y 軸の単位"),
        ParamEntry("layout", "panel_aspect_ratio", "float|str", "-", "各パネル既定の枠縦横比"),

        # [[panel]]
        ParamEntry("panel", "name", "str", '"panel_N"', "パネル識別名（エラー・Linter メッセージ用）"),
        ParamEntry("panel", "row", "int", "自動", "配置行番号（1始まり）"),
        ParamEntry("panel", "col", "int", "自動", "配置列番号（1始まり）"),
        ParamEntry("panel", "rowspan", "int", "1", "縦方向の結合セル数"),
        ParamEntry("panel", "colspan", "int", "1", "横方向の結合セル数"),
        ParamEntry("panel", "label", "str|bool", "自動", "このパネルのラベル文字列上書き（false で非表示）"),
        ParamEntry("panel", "title", "str", '""', "このパネルの小見出しタイトル"),
        ParamEntry("panel", "height_mm", "float", "自動", "このパネルの高さ [mm]（aspect_ratio / isotropic と排他）"),
        ParamEntry("panel", "aspect_ratio", "float|str", "-", "このパネルの枠縦横比"),
        ParamEntry("panel", "isotropic", "bool", "false", "このパネルを等倍スケール（1:1）に固定"),
        ParamEntry("panel", "spines", "bool|list|table|int", "親継承", "このパネルの枠線制御", aliases=("border",)),
        ParamEntry("panel", "axes", "table", "親継承", "このパネルの軸設定 { x, y, x2, y2 }"),
        ParamEntry("panel", "defaults", "table", "親継承", "このパネルの系列既定値"),
        ParamEntry("panel", "legend", "table", "親継承", "このパネルの個別凡例設定"),
        ParamEntry("panel", "series", "list[table]", "[]", "このパネルの系列配列（[[panel.series]] 可）"),
        ParamEntry("panel", "colormap", "list[table]", "[]", "このパネルのカラーマップ配列"),
        ParamEntry("panel", "contour", "list[table]", "[]", "このパネルの等高線配列"),
        ParamEntry("panel", "vector", "list[table]", "[]", "このパネルのベクトル場配列"),
        ParamEntry("panel", "fill", "list[table]", "[]", "このパネルの塗り配列"),
        ParamEntry("panel", "annotate", "list[table]", "[]", "このパネルの注釈配列"),
        ParamEntry("panel", "inset", "list[table]", "[]", "このパネルのインセット配列"),

        # [batch]
        ParamEntry("batch", "files", "str", "-", "対象ファイルの glob パターン（自然順ソート）"),
        ParamEntry("batch", "frame_range", "str", "全件", "処理対象のフレーム範囲（例: '1:10', '::5'）"),
        ParamEntry("batch", "output", "str", '"frames/frame_{index:04d}.png"', "出力テンプレート（{index}/{step}/{t}/{stem} 等）"),
        ParamEntry("batch", "outputs", "list[str]", "-", "複数形式の同時出力テンプレート配列"),
        ParamEntry("batch", "jobs", "int", "0(自動)", "並列ワーカー数（0で自動・最大4）"),
        ParamEntry("batch", "executor", "str", '"thread"', "並列方式（巨大データは process）", _choices("VALID_BATCH_EXECUTORS", "thread | process")),
        ParamEntry("batch", "skip_existing", "bool", "false", "入力より新しい出力済みフレームをスキップ"),
        ParamEntry("batch", "lock_limits", "bool", "true", "全フレームで軸範囲・clim・ベクトル倍率を統一"),
        ParamEntry("batch", "show_progress", "bool", "true", "進捗ログの表示"),
        ParamEntry("batch", "index_start", "int", "0", "{index} の開始番号"),
        ParamEntry("batch", "step_pattern", "regex", "末尾数字", "{step} をファイル名から抜く正規表現"),
        ParamEntry("batch", "time_source", "str", '"fixed"', "タイマー {t} の取得方式", _choices("VALID_TIME_SOURCES", "fixed | comment | filename | table")),
        ParamEntry("batch", "time_start", "float", "0.0", "fixed 時の開始時刻"),
        ParamEntry("batch", "time_step", "float", "1.0", "fixed 時の刻み幅"),
        ParamEntry("batch", "time_scale", "float", "1.0", "取得時刻への倍率（例: 1e3 で s→ms）"),
        ParamEntry("batch", "time_offset", "float", "0.0", "取得時刻へのオフセット加算"),
        ParamEntry("batch", "time_index_from", "str", '"order"', "fixed / table の番号基準", "order | filename"),
        ParamEntry("batch", "time_pattern", "regex", "自動", "comment / filename から時刻を抜く正規表現"),
        ParamEntry("batch", "time_file", "str", "入力自身", "comment モードで時刻を読む別ファイル（.bin 用）"),
        ParamEntry("batch", "time_table", "str", "-", "table モードの対応表 CSV/DAT"),
        ParamEntry("batch", "time_table_key", "int|str", "1列目", "対応表のキー列"),
        ParamEntry("batch", "time_table_col", "int|str", "2列目", "対応表の時刻列"),
        ParamEntry("batch", "video", "str", "-", "動画出力パス（.mp4/.mov/.mkv/.webm/.gif、要 ffmpeg）"),
        ParamEntry("batch", "fps", "int", "24", "動画フレームレート"),
        ParamEntry("batch", "video_crf", "int", "18", "H.264 品質（0〜51・小さいほど高画質）"),
        ParamEntry("batch", "video_pix_fmt", "str", '"yuv420p"', "FFmpeg ピクセルフォーマット"),
    ]


def _section_names() -> Tuple[str, ...]:
    return tuple(name for name, _ in SECTION_SUMMARIES)


def format_sections_overview() -> str:
    catalog = _build_catalog()
    counts: Dict[str, int] = {}
    for e in catalog:
        counts[e.section] = counts.get(e.section, 0) + 1
    lines = ["--- fig.toml パラメータ・セクション一覧 ---"]
    max_w = max(len(s) for s, _ in SECTION_SUMMARIES)
    for sec, summary in SECTION_SUMMARIES:
        lines.append(f"  {sec:<{max_w}}  ({counts.get(sec, 0):2d}項目)  {summary}")
    lines.append("")
    lines.append("検索例:")
    lines.append("  felplot params tick            # 'tick' を含む全キーを検索")
    lines.append("  felplot params legend at       # 複数語 AND 検索（英語・日本語どちらも可）")
    lines.append("  felplot params 並列            # 日本語説明文から検索")
    lines.append("  felplot params -s layout       # セクション内を一覧表示")
    lines.append("  felplot params contour.label   # section.key 形式で絞り込み")
    lines.append("  felplot params --all           # 全パラメータ表示")
    lines.append("  felplot params --markdown      # Markdown 表形式で出力")
    return "\n".join(lines)


def search_params(
    keywords: Sequence[str],
    section: Optional[str] = None,
    show_all: bool = False,
) -> Tuple[List[ParamEntry], Optional[str]]:
    catalog = _build_catalog()
    known_secs = _section_names()
    eff_sec = section.strip().lower() if section else None
    terms = [k.strip().lower() for k in keywords if k.strip()]

    if eff_sec is None and len(terms) == 1 and "." in terms[0]:
        head, tail = terms[0].split(".", 1)
        if head in known_secs:
            eff_sec = head
            terms = [tail] if tail else []

    if eff_sec is not None and eff_sec not in known_secs:
        raise SystemExit(
            f"エラー: セクション '{eff_sec}' は不明です（候補: {', '.join(known_secs)}）。"
        )

    if not show_all and eff_sec is None and not terms:
        return [], format_sections_overview()

    hits: List[ParamEntry] = []
    for e in catalog:
        if eff_sec is not None and e.section != eff_sec:
            continue
        if terms:
            haystack = " ".join((
                e.section,
                e.key,
                " ".join(e.aliases),
                e.ptype,
                e.default,
                e.desc,
                e.choices,
            )).lower()
            if not all(t in haystack for t in terms):
                continue
        hits.append(e)
    return hits, None


def format_param_results(entries: List[ParamEntry], as_markdown: bool = False) -> str:
    if not entries:
        return (
            "該当するパラメータは見つかりませんでした。\n"
            "ヒント: `felplot params` でセクション一覧、`felplot params --all` で全項目を確認できます。"
        )

    if as_markdown:
        lines = [
            "| セクション | キー | 型 | 既定値 | 説明 / 候補 |",
            "|---|---|---|---|---|",
        ]
        for e in entries:
            key_s = f"`{e.key}`" + (f" ({', '.join(f'`{a}`' for a in e.aliases)})" if e.aliases else "")
            desc_s = e.desc + (f" 〔{e.choices}〕" if e.choices else "")
            lines.append(f"| `{e.section}` | {key_s} | `{e.ptype}` | {e.default} | {desc_s} |")
        return "\n".join(lines)

    lines = [f"該当: {len(entries)} 件"]
    cur_sec: Optional[str] = None
    for e in entries:
        if e.section != cur_sec:
            cur_sec = e.section
            lines.append(f"\n[{cur_sec}]")
        key_disp = e.key + (f" ({'/'.join(e.aliases)})" if e.aliases else "")
        lines.append(f"  {key_disp:<28} {e.ptype:<16} 既定={e.default:<14} {e.desc}")
        if e.choices:
            lines.append(f"    候補: {e.choices}")
    return "\n".join(lines)