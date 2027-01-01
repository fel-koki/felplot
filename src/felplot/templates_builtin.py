from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:  # pragma: no cover
        tomllib = None  # type: ignore[assignment]

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_HEADER_RE = re.compile(r"^\s*\[")
_PRESET_LINE_RE = re.compile(r'^(\s*preset\s*=\s*).*$')
_OUTPUT_LINE_RE = re.compile(r'^(\s*output\s*=\s*)"([^"]*)"(.*)$')

BUILTIN_TEMPLATES: Dict[str, Tuple[str, str]] = {
    "minimal": (
        "最小構成（CSV 1系列）",
        """[figure]
output = "fig.pdf"

[axes]
x = { label = '$x$', unit = "-" }
y = { label = '$y$', unit = "-" }

[plot]
series = [
  { file = "data.csv", x = 1, y = 2 },
]
""",
    ),
    "line": (
        "折れ線グラフ（複数系列・[defaults] 共有）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.72
output = "fig.pdf"

[defaults]
file = "data.csv"
style = "lines"
lw = 1.1

[axes]
x = { label = '$x$', unit = "-" }
y = { label = '$y$', unit = "-" }

[legend]
position = "auto"

[plot]
series = [
  { x = 1, y = 2, label = "Case A" },
  { x = 1, y = 3, linestyle = "dashed", label = "Case B" },
]
""",
    ),
    "scatter": (
        "散布図（白抜き・塗りつぶしマーカー）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.75
output = "fig.pdf"

[defaults]
file = "data.csv"
style = "points"
marker_size_pt = 4.0

[axes]
x = { label = '$x$', unit = "-" }
y = { label = '$y$', unit = "-" }

[plot]
series = [
  { x = 1, y = 2, marker = "circle-open", label = "Exp. A" },
  { x = 1, y = 3, marker = "square", label = "Exp. B" },
]
""",
    ),
    "errorbar": (
        "誤差棒付きデータ",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.75
output = "fig.pdf"

[defaults]
file = "data.csv"
style = "points"

[axes]
x = { label = '$x$', unit = "-" }
y = { label = '$y$', unit = "-" }

[plot]
series = [
  { x = 1, y = 2, y_err = 3, marker = "circle", label = "Data" },
  # { x = 1, y = 2, x_err = 3, y_err = 4, marker = "square-open", label = "XY Err" },
]
""",
    ),
    "loglog": (
        "両対数グラフ（データ＋べき乗参照線）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.8
output = "fig.pdf"

[axes]
x = { label = '$f$', unit = "Hz", scale = "log", lim = [1.0, 1e4], log_format = "power" }
y = { label = '$|H|$', unit = "-", scale = "log", log_format = "power" }

[plot]
series = [
  { file = "data.csv", x = 1, y = 2, style = "linespoints", marker = "circle", label = "Measured" },
  { func = "10 * x**(-1)", linestyle = "dashed", color = "#555555", label = 'Slope $-1$' },
]
""",
    ),
    "dual-y": (
        "2軸グラフ（y / y2）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.75
output = "fig.pdf"

[axes]
x  = { label = '$t$', unit = "ms" }
y  = { label = 'Pressure $p$', unit = "MPa" }
y2 = { enabled = true, label = 'Stress $\\tau_{rz}$', unit = "Pa" }

[legend]
position = "upper-left"

[plot]
series = [
  { file = "data.csv", x = 1, y = 2, y_axis = "y", style = "lines", label = "Pressure" },
  { file = "data.csv", x = 1, y = 3, y_axis = "y2", style = "linespoints", marker = "circle", label = '$\\tau_{rz}$' },
]
""",
    ),
    "func": (
        "関数プロット（数式のみ）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.7
output = "fig.pdf"

[axes]
x = { label = '$x$', unit = "-", lim = [0.0, 1.0] }
y = { label = '$f(x)$', unit = "-" }

[plot]
series = [
  { func = "sin(2*pi*x)", style = "lines", label = '$\\sin(2\\pi x)$' },
  { func = "cos(2*pi*x)", style = "lines", linestyle = "dashed", label = '$\\cos(2\\pi x)$' },
]
""",
    ),
    "colormap": (
        "2D カラーマップ（テキスト x, y, z 3列）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.85
output = "fig.pdf"

[axes]
x = { label = '$x / L$', unit = "-", lim = [0.0, 1.0] }
y = { label = '$y / L$', unit = "-", lim = [0.0, 1.0] }

# 任意カラーバーを使う場合はコメント解除し、下の cmap を "my_cmap" に変更
# [colormaps.my_cmap]
# stops = [[0.0, "#1D3557"], [0.5, "#F8F9FA"], [1.0, "#7F1D1D"]]

[plot]
colormap = [
  { file = "field.dat", x = 1, y = 2, z = 3, cmap = "coolwarm", norm = "diverging-zero", clim = [-1.0, 1.0], interpolation = "nearest", colorbar = true, colorbar_label = '$\\omega_z$', colorbar_unit = "-" },
]
""",
    ),
    "colormap-bin": (
        "2D カラーマップ（生バイナリ .bin）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.85
output = "fig.pdf"

[axes]
x = { label = '$x / L$', unit = "-", lim = [0.0, 1.0] }
y = { label = '$y / L$', unit = "-", lim = [0.0, 1.0] }

[plot]
colormap = [
  { file = "field.bin", format = "grid", shape = [100, 100], dtype = "f64", order = "x-fast", x_range = [0.0, 1.0], y_range = [0.0, 1.0], cmap = "viridis", norm = "linear", interpolation = "nearest", colorbar = true, colorbar_label = '$p$', colorbar_unit = "Pa" },
]
# 非等間隔格子: shape/x_range/y_range の代わりに x_file = "x.bin", y_file = "y.bin"
# Fortran unformatted: order = "y-fast", fortran_record = true
# レコード形式 (x,y,z,...): format = "records", record_cols = 3, x = 1, y = 2, z = 3
""",
    ),
    "vector": (
        "2D ベクトル場（参照矢印付き）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.85
output = "fig.pdf"

[axes]
x = { label = '$x / L$', unit = "-", lim = [0.0, 1.0] }
y = { label = '$y / L$', unit = "-", lim = [0.0, 1.0] }

[plot]
# 背景カラーマップを重ねる場合は colormap = [...] を追加
vector = [
  { file = "vec.dat", x = 1, y = 2, u = 3, v = 4, color = "#1F2937", lw = 0.55, anchor = "center", head_size_mm = 1.25, ref_value = 1.0, ref_unit = '$U_0$' },
]
""",
    ),
    "inset": (
        "インセット付き（独立データ / ズーム両対応）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.78
output = "fig.pdf"

[defaults]
file = "data.csv"
x = 1
style = "linespoints"

[axes]
x = { label = '$x$', unit = "-" }
y = { label = '$y$', unit = "-" }

[legend]
position = "upper-left"

[plot]
series = [
  { y = 2, marker = "square", label = "Main" },
]

[[inset]]
name = "detail"
position = [0.46, 0.18]
size = [0.42, 0.38]
label_size_pt = 7.2
tick_size_pt = 6.8
axes = { x = { label = '$x$', unit = "-", lim = [0.2, 0.5] }, y = { label = '$y_2$', unit = "-" } }
# 親系列のズームにする場合は series 行を消して zoom_box = true, connectors = true を追加
series = [
  { y = 3, marker = "triangle", color = "#EC7C31", label = "Sub" },
]
legend = { position = "upper-right" }
""",
    ),
    "batch": (
        "連番バッチ（.bin カラーマップ＋タイマー＋動画）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.85
title = '$t$ = {t:.2f} s  (step {step:04d})'
title_align = "left"
png_dpi = 300

[axes]
x = { label = '$x / L$', unit = "-", lim = [0.0, 1.0] }
y = { label = '$y / L$', unit = "-", lim = [0.0, 1.0] }

[plot]
colormap = [
  { file = "{input}", format = "grid", shape = [81, 81], dtype = "f64", order = "x-fast", x_range = [0.0, 1.0], y_range = [0.0, 1.0], cmap = "coolwarm", norm = "diverging-zero", interpolation = "nearest", colorbar = true, colorbar_label = '$\\omega_z$', colorbar_unit = "-" },
]

[batch]
files = "out_bin/vort_*.bin"
output = "frames/frame_{index:04d}.png"
jobs = 4
executor = "thread"
skip_existing = true
lock_limits = true
time_source = "fixed"          # "fixed" | "comment" | "filename" | "table"
time_start = 0.0
time_step = 0.05
# video = "movie.mp4"          # ffmpeg 導入済みならコメント解除
fps = 12
""",
    ),
    "batch-csv": (
        "連番バッチ（CSV 折れ線＋コメント時刻抽出）",
        """[figure]
preset = "paper-1col"
aspect_ratio = 0.72
title = '$t$ = {t:.3f} ms'
png_dpi = 300

[axes]
x = { label = '$x$', unit = "mm" }
y = { label = '$y$', unit = "-" }

[plot]
series = [
  { file = "{input}", x = 1, y = 2, style = "lines", label = "Profile" },
]

[batch]
files = "out_csv/step_*.csv"
output = "frames/frame_{index:04d}.png"
jobs = 4
skip_existing = true
lock_limits = true
time_source = "comment"        # ファイル先頭の "# t = 0.12" 等を抽出
# video = "profile.mp4"
fps = 15
""",
    ),
}


def user_template_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "felplot" / "templates"


def _validate_name(name: str) -> str:
    n = name.strip()
    if not _NAME_RE.match(n):
        raise SystemExit(
            f"エラー: テンプレート名 '{name}' が不正です（英数字で始まり、英数字・.・_・- のみ使用可）。"
        )
    return n


def list_user_templates() -> List[Tuple[str, Path]]:
    tdir = user_template_dir()
    if not tdir.is_dir():
        return []
    return sorted((p.stem, p) for p in tdir.glob("*.toml") if p.is_file())


def format_template_list() -> str:
    lines = ["--- 組み込みテンプレート ---"]
    max_w = max(len(k) for k in BUILTIN_TEMPLATES)
    for k, (desc, _) in BUILTIN_TEMPLATES.items():
        lines.append(f"  {k:<{max_w}}  {desc}")

    user_items = list_user_templates()
    lines.append("")
    lines.append(f"--- ユーザー保存テンプレート ({user_template_dir()}) ---")
    if not user_items:
        lines.append("  （まだありません。`felplot template --save my_style fig.toml` で登録できます）")
    else:
        for name, path in user_items:
            lines.append(f"  {name:<{max_w}}  {path.name}")

    lines.append("")
    lines.append("使い方:")
    lines.append("  felplot template line -o fig1.toml                  # 組み込みから生成")
    lines.append("  felplot template line --preset slide-16x9 --stdout  # 標準出力で確認")
    lines.append("  felplot template --save my_style fig1.toml          # よく使う設定を保存")
    lines.append("  felplot template my_style -o fig2.toml              # 保存した設定から生成")
    return "\n".join(lines)


def _rewrite_figure_key(
    text: str,
    key: str,
    new_value: str,
    only_if_current: Optional[str] = None,
    insert_if_missing: bool = False,
) -> str:
    lines = text.splitlines(keepends=True)
    in_fig = False
    fig_idx: Optional[int] = None
    pat = re.compile(rf'^(\s*{re.escape(key)}\s*=\s*)(.+?)(\s*(?:#.*)?)$')

    for i, raw in enumerate(lines):
        nl = "\n" if raw.endswith("\n") else ""
        body = raw[:-1] if nl else raw
        if _HEADER_RE.match(body):
            in_fig = body.strip() == "[figure]"
            if in_fig:
                fig_idx = i
            continue
        if in_fig:
            m = pat.match(body)
            if m:
                cur = m.group(2).strip()
                if only_if_current is not None and cur != only_if_current:
                    return text
                lines[i] = f'{m.group(1)}"{new_value}"{m.group(3)}{nl}'
                return "".join(lines)

    if insert_if_missing and fig_idx is not None:
        lines.insert(fig_idx + 1, f'{key} = "{new_value}"\n')
    return "".join(lines)


def get_template_text(
    name: str,
    preset: Optional[str] = None,
    fig_output: Optional[str] = None,
    out_toml: Optional[Path] = None,
) -> Tuple[str, bool]:
    """戻り値: (toml_text, is_builtin)"""
    key = name.strip()
    if key in BUILTIN_TEMPLATES:
        text = BUILTIN_TEMPLATES[key][1]
        is_builtin = True
    else:
        tpath = user_template_dir() / f"{_validate_name(key)}.toml"
        if not tpath.is_file():
            avail = ", ".join(list(BUILTIN_TEMPLATES.keys()) + [n for n, _ in list_user_templates()])
            raise SystemExit(
                f"エラー: テンプレート '{key}' が見つかりません（候補: {avail}）。"
            )
        text = tpath.read_text(encoding="utf-8")
        is_builtin = False

    if preset is not None:
        from .theme import PRESETS
        if preset not in PRESETS:
            raise SystemExit(
                f"エラー: preset='{preset}' は不正です（候補: {', '.join(PRESETS.keys())}）。"
            )
        text = _rewrite_figure_key(text, "preset", preset, insert_if_missing=True)

    if fig_output is not None:
        text = _rewrite_figure_key(text, "output", fig_output, insert_if_missing=True)
    elif is_builtin and out_toml is not None:
        target_pdf = f"{out_toml.stem}.pdf"
        text = _rewrite_figure_key(text, "output", target_pdf, only_if_current='"fig.pdf"')

    return text, is_builtin


def save_user_template(name: str, src_path: Path, force: bool = False) -> Path:
    key = _validate_name(name)
    if key in BUILTIN_TEMPLATES:
        raise SystemExit(
            f"エラー: '{key}' は組み込みテンプレート名と重複しています。別の名前を指定してください。"
        )
    src = src_path.resolve()
    if not src.is_file():
        raise SystemExit(f"エラー: 保存元のファイルが見つかりません: {src}")
    content = src.read_text(encoding="utf-8")
    if not content.strip():
        raise SystemExit(f"エラー: 保存元のファイルが空です: {src}")
    if tomllib is not None:
        try:
            tomllib.loads(content)
        except tomllib.TOMLDecodeError as exc:
            from .validator import format_toml_decode_error
            raise SystemExit(format_toml_decode_error(exc, content, src))

    tdir = user_template_dir()
    tdir.mkdir(parents=True, exist_ok=True)
    dst = tdir / f"{key}.toml"
    if dst.exists() and not force:
        raise SystemExit(
            f"エラー: 同名のテンプレートが既に存在します: {dst}（上書きする場合は --force を指定）。"
        )
    dst.write_text(content, encoding="utf-8")
    return dst


def delete_user_template(name: str) -> Path:
    key = _validate_name(name)
    if key in BUILTIN_TEMPLATES:
        raise SystemExit(f"エラー: 組み込みテンプレート '{key}' は削除できません。")
    dst = user_template_dir() / f"{key}.toml"
    if not dst.is_file():
        raise SystemExit(f"エラー: ユーザーテンプレート '{key}' が見つかりません（場所: {dst}）。")
    dst.unlink()
    return dst