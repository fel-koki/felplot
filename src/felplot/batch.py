from __future__ import annotations

import copy
import glob
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .axes import AxisSpec, compute_axis, format_axis_label
from .data import (
    SeriesData,
    VectorData,
    _INT_STR_RE,
    _is_numeric_row,
    _needs_header_lookup,
    _parse_finite,
    _read_table_file,
    load_function_series,
    load_series,
    load_vector,
    parse_row_spec,
)
from .linter import LintMessage, estimate_text_width_mm, format_lint_report
from .raster import _BINARY_EXTS, ColormapData, load_colormap
from .render import _collect_axis_bounds, _load_series_with_gaps, _load_vector_with_gaps, _query_typst_fonts, build_figure

_PT_TO_MM = 25.4 / 72.0
_NATURAL_SPLIT_RE = re.compile(r"(\d+)")
_KNOWN_KEYS = (
    "input",
    "name",
    "stem",
    "ext",
    "dir",
    "parent",
    "index",
    "count",
    "step",
    "time",
    "t",
)
_PLACEHOLDER_RE = re.compile(r"\{(" + "|".join(_KNOWN_KEYS) + r")(?::([^}]*))?\}")
_DEFAULT_COMMENT_TIME_RE = re.compile(
    r"#\s*(?:t|time)\s*[:=]\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)",
    re.IGNORECASE,
)
_DEFAULT_FILENAME_TIME_RE = re.compile(
    r"(?:^|[^A-Za-z0-9])t[_=\-]?([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)",
    re.IGNORECASE,
)


@dataclass
class FrameSpec:
    order: int
    index: int
    step: int
    input_path: Path
    t_value: float
    ctx: Dict[str, Any]


@dataclass
class FrameScanStats:
    order: int
    x_bounds: Dict[str, Optional[Tuple[float, float]]] = field(default_factory=dict)
    y_bounds: Dict[str, Optional[Tuple[float, float]]] = field(default_factory=dict)
    z_bounds: Dict[int, Optional[Tuple[float, float]]] = field(default_factory=dict)
    vec_p95: Dict[int, Optional[float]] = field(default_factory=dict)


@dataclass
class FrameResult:
    order: int
    index: int
    input_name: str
    ok: bool
    skipped: bool
    outputs: List[Path]
    lint_messages: List[LintMessage]
    error: str
    elapsed_s: float


def _natural_sort_key(path: Path) -> List[Tuple[int, Any]]:
    parts = _NATURAL_SPLIT_RE.split(path.name)
    key: List[Tuple[int, Any]] = []
    for p in parts:
        if not p:
            continue
        if p.isdigit():
            key.append((0, int(p)))
        else:
            key.append((1, p.lower()))
    key.append((1, path.name))
    return key


def _apply_frame_range(paths: List[Path], frame_range: Optional[str]) -> List[Path]:
    if not frame_range:
        return paths
    ranges = parse_row_spec(frame_range)
    n = len(paths)
    selected: List[Path] = []
    for start_r, end_r, step in ranges:
        s0 = 0 if start_r is None else (start_r - 1 if start_r > 0 else max(0, n + start_r))
        e0 = n - 1 if end_r is None else (min(n - 1, end_r - 1) if end_r > 0 else n + end_r)
        if s0 >= n or e0 < 0 or s0 > e0:
            continue
        for idx in range(s0, e0 + 1, step):
            selected.append(paths[idx])
    if not selected:
        raise SystemExit(
            f"エラー: batch.frame_range='{frame_range}' に該当するフレームがありません（全 {n} 件）。"
        )
    return selected


def _resolve_batch_files(pattern: str, base_dir: Path, frame_range: Optional[str]) -> List[Path]:
    pat_str = str(Path(pattern)) if Path(pattern).is_absolute() else str(base_dir / pattern)
    raw_matches = [Path(p).resolve() for p in glob.glob(pat_str, recursive=True) if Path(p).is_file()]
    # 重複除去しつつ自然順ソート
    unique: Dict[Path, None] = {p: None for p in raw_matches}
    ordered = sorted(unique.keys(), key=_natural_sort_key)
    if not ordered:
        raise SystemExit(f"エラー: batch.files='{pattern}' に一致するファイルが見つかりません。")
    return _apply_frame_range(ordered, frame_range)


def _format_template(text: str, ctx: Dict[str, Any], is_path: bool = False) -> str:
    if not text or "{" not in text:
        return text

    def _repl(match: re.Match[str]) -> str:
        start, end = match.span()
        # {{t}} のような二重波括弧は置換せずスキップ
        if start > 0 and text[start - 1] == "{" and end < len(text) and text[end] == "}":
            return match.group(0)
        key = match.group(1)
        fmt_spec = match.group(2)
        # 数式・本文中の _{t} や ^{t}（書式指定なしの単一文字 t）は LaTeX 添字として保護
        if not is_path and key == "t" and fmt_spec is None and start > 0 and text[start - 1] in ("_", "^"):
            return match.group(0)
        val = ctx[key]
        if fmt_spec:
            try:
                return format(val, fmt_spec)
            except (ValueError, TypeError) as exc:
                raise SystemExit(
                    f"エラー: テンプレート '{{{key}:{fmt_spec}}}' の書式指定が不正です（{text!r}）: {exc}"
                )
        if isinstance(val, float):
            return f"{val:g}"
        return str(val)

    return _PLACEHOLDER_RE.sub(_repl, text)


def _expand_path(raw_val: Any, ctx: Dict[str, Any], base_dir: Path) -> Path:
    expanded = _format_template(str(raw_val), ctx, is_path=True)
    p = Path(expanded)
    return p.resolve() if p.is_absolute() else (base_dir / p).resolve()


def _is_binary_file(path: Path) -> bool:
    if path.suffix.lower() in _BINARY_EXTS:
        return True
    try:
        with path.open("rb") as f:
            chunk = f.read(512)
        return b"\x00" in chunk
    except OSError:
        return False


def _extract_step(path: Path, step_regex: Optional[re.Pattern[str]], fallback: int) -> int:
    if step_regex is not None:
        m = step_regex.search(path.stem) or step_regex.search(path.name)
        if m is None:
            raise SystemExit(
                f"エラー: batch.step_pattern が '{path.name}' に一致しませんでした。"
            )
        token = m.group(1) if m.lastindex else m.group(0)
        try:
            return int(token)
        except ValueError:
            raise SystemExit(
                f"エラー: step_pattern で抽出した '{token}' を整数に変換できません（{path.name}）。"
            )
    nums = re.findall(r"\d+", path.stem)
    if nums:
        return int(nums[-1])
    return fallback


def _extract_comment_time(path: Path, regex: re.Pattern[str], max_lines: int = 120) -> float:
    if _is_binary_file(path):
        raise SystemExit(
            f"エラー: バイナリファイル '{path.name}' からは comment モードで時刻を抽出できません。"
            "batch.time_file を指定するか、time_source を 'filename' / 'table' / 'fixed' に変更してください。"
        )
    with path.open("r", encoding="utf-8-sig", errors="replace") as f:
        for i, line in enumerate(f):
            if i >= max_lines:
                break
            m = regex.search(line)
            if m is not None:
                token = m.group(1) if m.lastindex else m.group(0)
                try:
                    val = float(token)
                except ValueError:
                    raise SystemExit(
                        f"エラー: comment から抽出した '{token}' を数値に変換できません（{path.name}）。"
                    )
                if not math.isfinite(val):
                    raise SystemExit(f"エラー: 抽出した時刻が NaN/Inf です（{path.name}）。")
                return val
    raise SystemExit(
        f"エラー: '{path.name}' の先頭 {max_lines} 行に time_pattern（{regex.pattern!r}）に一致する時刻がありませんでした。"
    )


def _extract_filename_time(path: Path, regex: re.Pattern[str]) -> float:
    m = regex.search(path.stem) or regex.search(path.name)
    if m is None:
        raise SystemExit(
            f"エラー: ファイル名 '{path.name}' から時刻を抽出できませんでした（pattern: {regex.pattern!r}）。"
            "batch.time_pattern で正規表現を明示指定してください。"
        )
    token = m.group(1) if m.lastindex else m.group(0)
    try:
        val = float(token)
    except ValueError:
        raise SystemExit(
            f"エラー: ファイル名から抽出した '{token}' を数値に変換できません（{path.name}）。"
        )
    if not math.isfinite(val):
        raise SystemExit(f"エラー: ファイル名から抽出した時刻が NaN/Inf です（{path.name}）。")
    return val


def _resolve_table_col_idx(
    spec: Any,
    headers: Optional[List[str]],
    num_cols: int,
    default_idx0: int,
    field_name: str,
    table_name: str,
) -> int:
    if spec is None:
        if default_idx0 >= num_cols:
            raise SystemExit(
                f"エラー: {table_name} の列数（{num_cols}）が足りません（{field_name} に {default_idx0 + 1} 列目が必要）。"
            )
        return default_idx0
    if isinstance(spec, int):
        if spec < 1 or spec > num_cols:
            raise SystemExit(
                f"エラー: {field_name}={spec} が {table_name} の列数（{num_cols}）に対して範囲外です。"
            )
        return spec - 1
    text = str(spec).strip()
    if headers is not None and text in headers:
        return headers.index(text)
    if _INT_STR_RE.match(text):
        col_n = int(text)
        if col_n > num_cols:
            raise SystemExit(
                f"エラー: {field_name}='{text}' が {table_name} の列数（{num_cols}）を超えています。"
            )
        return col_n - 1
    raise SystemExit(
        f"エラー: {table_name} に列 '{text}' が見つかりません（利用可能: {headers}）。"
    )


def _load_time_table(
    table_path: Path,
    key_col: Any,
    val_col: Any,
) -> Tuple[Dict[str, float], Dict[int, float]]:
    if not table_path.exists():
        raise SystemExit(f"エラー: batch.time_table が見つかりません: {table_path}")
    _, raw_rows = _read_table_file(table_path, None)
    if _needs_header_lookup(key_col) or _needs_header_lookup(val_col):
        has_header = True
    else:
        has_header = not _is_numeric_row(raw_rows[0][1])

    if has_header:
        headers: Optional[List[str]] = raw_rows[0][1]
        data_rows = [cells for _, cells in raw_rows[1:]]
        num_cols = max((len(headers), *(len(r) for r in data_rows))) if data_rows else len(headers)
    else:
        headers = None
        data_rows = [cells for _, cells in raw_rows]
        num_cols = max(len(r) for r in data_rows)

    if not data_rows:
        raise SystemExit(f"エラー: batch.time_table にデータ行がありません: {table_path.name}")

    k_idx = _resolve_table_col_idx(key_col, headers, num_cols, 0, "batch.time_table_key", table_path.name)
    v_idx = _resolve_table_col_idx(val_col, headers, num_cols, 1, "batch.time_table_col", table_path.name)

    by_str: Dict[str, float] = {}
    by_int: Dict[int, float] = {}
    for row in data_rows:
        if k_idx >= len(row) or v_idx >= len(row):
            continue
        k_txt = row[k_idx].strip()
        v_num = _parse_finite(row[v_idx])
        if not k_txt or v_num is None:
            continue
        by_str[k_txt] = v_num
        try:
            k_int = int(k_txt)
        except ValueError:
            continue
        by_int[k_int] = v_num

    if not by_str:
        raise SystemExit(f"エラー: batch.time_table から有効な対応を読み取れませんでした: {table_path.name}")
    return by_str, by_int


def _build_frame_specs(files: List[Path], bcfg: Dict[str, Any]) -> List[FrameSpec]:
    base_dir: Path = bcfg["base_dir"]
    index_start = int(bcfg["index_start"])
    time_source = str(bcfg["time_source"])
    time_start = float(bcfg["time_start"])
    time_step = float(bcfg["time_step"])
    time_scale = float(bcfg["time_scale"])
    time_offset = float(bcfg["time_offset"])
    time_index_from = str(bcfg["time_index_from"])
    total = len(files)

    step_regex = re.compile(bcfg["step_pattern"]) if bcfg.get("step_pattern") else None
    if bcfg.get("time_pattern"):
        time_regex = re.compile(bcfg["time_pattern"])
    elif time_source == "comment":
        time_regex = _DEFAULT_COMMENT_TIME_RE
    else:
        time_regex = _DEFAULT_FILENAME_TIME_RE

    table_str: Dict[str, float] = {}
    table_int: Dict[int, float] = {}
    if time_source == "table":
        table_str, table_int = _load_time_table(
            bcfg["time_table"], bcfg.get("time_table_key"), bcfg.get("time_table_col")
        )

    frames: List[FrameSpec] = []
    for order, path in enumerate(files):
        idx = index_start + order
        step = _extract_step(path, step_regex, fallback=idx)
        base_ctx: Dict[str, Any] = {
            "input": str(path),
            "name": path.name,
            "stem": path.stem,
            "ext": path.suffix,
            "dir": str(path.parent),
            "parent": str(path.parent),
            "index": idx,
            "count": total,
            "step": step,
        }

        if time_source == "fixed":
            seq_n = step if time_index_from == "filename" else order
            raw_t = time_start + seq_n * time_step
        elif time_source == "comment":
            t_path = _expand_path(bcfg["time_file"], base_ctx, base_dir) if bcfg.get("time_file") else path
            if not t_path.exists():
                raise SystemExit(f"エラー: batch.time_file が見つかりません: {t_path}")
            raw_t = _extract_comment_time(t_path, time_regex)
        elif time_source == "filename":
            raw_t = _extract_filename_time(path, time_regex)
        else:  # table
            if path.name in table_str:
                raw_t = table_str[path.name]
            elif path.stem in table_str:
                raw_t = table_str[path.stem]
            elif time_index_from == "order" and idx in table_int:
                raw_t = table_int[idx]
            elif step in table_int:
                raw_t = table_int[step]
            else:
                sample_keys = list(table_str.keys())[:5]
                raise SystemExit(
                    f"エラー: batch.time_table に '{path.name}'（stem='{path.stem}', step={step}, index={idx}）が見つかりません"
                    f"（テーブル先頭キー例: {sample_keys}）。"
                )

        t_val = raw_t * time_scale + time_offset
        full_ctx = {**base_ctx, "t": t_val, "time": t_val}
        frames.append(
            FrameSpec(order=order, index=idx, step=step, input_path=path, t_value=t_val, ctx=full_ctx)
        )
    return frames


def _prepare_frame_cfg(base_cfg: Dict[str, Any], frame: FrameSpec, bcfg: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Path]]:
    """
    base_cfg を破壊せずコピーし、フレーム固有のパス・テキストテンプレートを展開する。
    戻り値: (frame_cfg, referenced_input_files)
    """
    base_dir: Path = bcfg["base_dir"]
    ctx = frame.ctx
    cfg = copy.deepcopy(base_cfg)
    cfg.pop("batch", None)

    inputs_used: List[Path] = [frame.input_path]

    # 出力パス展開
    raw_outs: List[str] = list(bcfg["outputs"])
    expanded_outs = [_expand_path(o, ctx, base_dir) for o in raw_outs]
    cfg["outputs"] = expanded_outs
    cfg["output"] = expanded_outs[0]

    # テキスト系テンプレート展開
    cfg["title"] = _format_template(str(cfg.get("title", "")), ctx, is_path=False)
    for k in ("x", "y", "x2", "y2"):
        cfg["axes"][k]["label"] = _format_template(str(cfg["axes"][k]["label"]), ctx, is_path=False)
        cfg["axes"][k]["unit"] = _format_template(str(cfg["axes"][k]["unit"]), ctx, is_path=False)

    for sc in cfg["series"]:
        if sc.get("file") is not None:
            p = _expand_path(sc["file"], ctx, base_dir)
            sc["file"] = p
            inputs_used.append(p)
        sc["label"] = _format_template(str(sc.get("label", "")), ctx, is_path=False)

    for cc in cfg["colormaps"]:
        p = _expand_path(cc["file"], ctx, base_dir)
        cc["file"] = p
        inputs_used.append(p)
        for fk in ("x_file", "y_file"):
            if cc.get(fk) is not None:
                fp = _expand_path(cc[fk], ctx, base_dir)
                cc[fk] = fp
                inputs_used.append(fp)
        cc["colorbar_label"] = _format_template(str(cc.get("colorbar_label", "")), ctx, is_path=False)
        cc["colorbar_unit"] = _format_template(str(cc.get("colorbar_unit", "")), ctx, is_path=False)

    for vc in cfg["vectors"]:
        p = _expand_path(vc["file"], ctx, base_dir)
        vc["file"] = p
        inputs_used.append(p)
        vc["label"] = _format_template(str(vc.get("label", "")), ctx, is_path=False)
        vc["ref_label"] = _format_template(str(vc.get("ref_label", "")), ctx, is_path=False)
        vc["ref_unit"] = _format_template(str(vc.get("ref_unit", "")), ctx, is_path=False)

    for ac in cfg["annotations"]:
        if ac["type"] == "text":
            ac["text"] = _format_template(str(ac["text"]), ctx, is_path=False)

    for ic in cfg["insets"]:
        for k in ("x", "y"):
            ic["axes"][k]["label"] = _format_template(str(ic["axes"][k]["label"]), ctx, is_path=False)
            ic["axes"][k]["unit"] = _format_template(str(ic["axes"][k]["unit"]), ctx, is_path=False)
        for sc in ic.get("own_series", []):
            if sc.get("file") is not None:
                p = _expand_path(sc["file"], ctx, base_dir)
                sc["file"] = p
                inputs_used.append(p)
            sc["label"] = _format_template(str(sc.get("label", "")), ctx, is_path=False)
        for cc in ic.get("own_colormaps", []):
            p = _expand_path(cc["file"], ctx, base_dir)
            cc["file"] = p
            inputs_used.append(p)
            for fk in ("x_file", "y_file"):
                if cc.get(fk) is not None:
                    fp = _expand_path(cc[fk], ctx, base_dir)
                    cc[fk] = fp
                    inputs_used.append(fp)
        for vc in ic.get("own_vectors", []):
            p = _expand_path(vc["file"], ctx, base_dir)
            vc["file"] = p
            inputs_used.append(p)
            vc["label"] = _format_template(str(vc.get("label", "")), ctx, is_path=False)
        for ac in ic.get("own_annotations", []):
            if ac["type"] == "text":
                ac["text"] = _format_template(str(ac["text"]), ctx, is_path=False)

    # 重複除外
    uniq_inputs = list(dict.fromkeys(inputs_used))
    return cfg, uniq_inputs


def _is_up_to_date(outputs: List[Path], inputs: List[Path], extra_deps: List[Path]) -> bool:
    if not outputs:
        return False
    out_mtimes: List[float] = []
    for op in outputs:
        if not op.exists():
            return False
        out_mtimes.append(op.stat().st_mtime)
    oldest_out = min(out_mtimes)
    for dep in (*inputs, *extra_deps):
        if dep.exists() and dep.stat().st_mtime > oldest_out:
            return False
    return True


def _merge_bounds(
    acc: Optional[Tuple[float, float]],
    new: Optional[Tuple[float, float]],
) -> Optional[Tuple[float, float]]:
    if new is None:
        return acc
    if acc is None:
        return new
    return (min(acc[0], new[0]), max(acc[1], new[1]))


def _scan_frame_stats(
    frame_order: int,
    frame_cfg: Dict[str, Any],
    need_clim: List[int],
    need_vscale: List[int],
) -> FrameScanStats:
    theme = frame_cfg["theme"]
    axes_cfg = frame_cfg["axes"]
    custom_cmaps = frame_cfg.get("custom_colormaps")

    data_series: List[SeriesData] = []
    for i, sc in enumerate(frame_cfg["series"]):
        if sc.get("func") is None:
            data_series.append(_load_series_with_gaps(sc, theme, i))

    colormaps: List[ColormapData] = [
        load_colormap(cc, theme, custom_cmaps=custom_cmaps) for cc in frame_cfg["colormaps"]
    ]
    vectors: List[VectorData] = [
        _load_vector_with_gaps(vc, theme, i) for i, vc in enumerate(frame_cfg["vectors"])
    ]

    stats = FrameScanStats(order=frame_order)
    for ax_name in ("x", "x2"):
        if ax_name == "x2" and not axes_cfg["x2"]["enabled"]:
            continue
        stats.x_bounds[ax_name] = _collect_axis_bounds(
            data_series, colormaps, vectors, ax_name, is_y=False, scale=axes_cfg[ax_name]["scale"]
        )
    for ax_name in ("y", "y2"):
        if ax_name == "y2" and not axes_cfg["y2"]["enabled"]:
            continue
        stats.y_bounds[ax_name] = _collect_axis_bounds(
            data_series, colormaps, vectors, ax_name, is_y=True, scale=axes_cfg[ax_name]["scale"]
        )

    for ci in need_clim:
        cm = colormaps[ci]
        z_min: Optional[float] = None
        z_max: Optional[float] = None
        for row in cm.z_grid:
            for zv in row:
                if zv is None:
                    continue
                if z_min is None or zv < z_min:
                    z_min = zv
                if z_max is None or zv > z_max:
                    z_max = zv
        stats.z_bounds[ci] = (z_min, z_max) if (z_min is not None and z_max is not None) else None

    for vi in need_vscale:
        vec = vectors[vi]
        mags = sorted(math.hypot(u, v) for u, v in zip(vec.u, vec.v) if math.hypot(u, v) > 0.0)
        if mags:
            stats.vec_p95[vi] = mags[min(len(mags) - 1, int(0.95 * (len(mags) - 1)))]
        else:
            stats.vec_p95[vi] = None

    return stats


def _estimate_plot_dims(
    cfg: Dict[str, Any],
    x_axes: Dict[str, AxisSpec],
    y_axes: Dict[str, AxisSpec],
) -> Tuple[float, float]:
    """ベクトル参照スケール統一のため、render.py と同じルールで (pw_mm, ph_mm) を概算する。"""
    theme = cfg["theme"]
    axes_cfg = cfg["axes"]
    math_mode = str(theme.get("math_mode", "latex"))
    font_mm = float(theme["font_size_pt"]) * _PT_TO_MM
    tick_mm = float(theme["tick_size_pt"]) * _PT_TO_MM

    ylabel_m, _ = format_axis_label(axes_cfg["y"]["label"], axes_cfg["y"]["unit"], axes_cfg["y"]["show_unit"], math_mode=math_mode)
    ylabel_band = (font_mm * 1.9) if ylabel_m else 0.0
    max_ytick = max((estimate_text_width_mm(t["label"], float(theme["tick_size_pt"])) for t in y_axes["y"].ticks), default=5.0)
    ml = max(float(theme["margin"]["left_mm"]), round(ylabel_band + max(max_ytick, 4.5) + 2.8, 2))

    xlabel_m, _ = format_axis_label(axes_cfg["x"]["label"], axes_cfg["x"]["unit"], axes_cfg["x"]["show_unit"], math_mode=math_mode)
    x_tf = 1.70 if (x_axes["x"].scale == "log" and axes_cfg["x"]["log_format"] == "power") else 1.45
    xlabel_dy = 1.5 + tick_mm * x_tf
    xlabel_band = font_mm * (2.0 if "frac(" in xlabel_m else 1.55) if xlabel_m else 0.0
    mb = max(float(theme["margin"]["bottom_mm"]), round(xlabel_dy + xlabel_band + 0.8, 2))

    y2_total = 0.0
    if axes_cfg["y2"]["enabled"]:
        y2_m, _ = format_axis_label(axes_cfg["y2"]["label"], axes_cfg["y2"]["unit"], axes_cfg["y2"]["show_unit"], math_mode=math_mode)
        y2_lb = (font_mm * 1.9) if y2_m else 0.0
        y2_tw = max((estimate_text_width_mm(t["label"], float(theme["tick_size_pt"])) for t in y_axes["y2"].ticks), default=4.5)
        y2_total = y2_lb + max(y2_tw, 4.5) + 2.8

    cb_w = float(theme["colorbar_width_mm"])
    cb_gap = float(theme["colorbar_gap_mm"])
    cb_total = 0.0
    for cc in cfg["colormaps"]:
        if not cc.get("colorbar", True) or cc.get("clim") is None:
            continue
        cb_scale = "log" if cc.get("norm") == "log" else "linear"
        cb_ax = compute_axis(
            cc["clim"][0], cc["clim"][1], lim=cc["clim"],
            target_ticks=int(cc.get("colorbar_ticks", 5)),
            tick_step=cc.get("colorbar_tick_step"),
            minor_ticks=False, scale=cb_scale,
        )
        cb_lbl, _ = format_axis_label(cc.get("colorbar_label", ""), cc.get("colorbar_unit", ""), True, math_mode=math_mode)
        cb_tw = max((estimate_text_width_mm(t["label"], float(theme["tick_size_pt"])) for t in cb_ax.ticks), default=4.5)
        cb_lb = (font_mm * 1.9) if cb_lbl else 0.0
        cb_total += cb_gap + cb_w + 1.4 + max(cb_tw, 4.0) + cb_lb + 0.6

    mr = float(theme["margin"]["right_mm"])
    if axes_cfg["y2"]["enabled"] or cb_total > 0.0:
        mr = max(mr, round(y2_total + cb_total + 0.8, 2))

    x2_band = 0.0
    if axes_cfg["x2"]["enabled"]:
        x2_tf = 1.70 if (x_axes["x2"].scale == "log" and axes_cfg["x2"]["log_format"] == "power") else 1.45
        x2_m, _ = format_axis_label(axes_cfg["x2"]["label"], axes_cfg["x2"]["unit"], axes_cfg["x2"]["show_unit"], math_mode=math_mode)
        x2_lb = font_mm * (2.0 if "frac(" in x2_m else 1.55) if x2_m else 0.0
        x2_band = 1.5 + tick_mm * x2_tf + x2_lb

    title_band = (float(theme["title_size_pt"]) * _PT_TO_MM * 1.55 + 1.4) if str(cfg.get("title", "")).strip() else 0.0
    mt = max(float(theme["margin"]["top_mm"]), round(x2_band + 1.2, 2)) + title_band

    pw_mm = float(theme["width_mm"]) - ml - mr
    aspect = cfg.get("aspect_ratio")
    if aspect is not None:
        ph_mm = pw_mm * float(aspect)
    else:
        ph_mm = float(theme["height_mm"]) + title_band - mt - mb
    return max(pw_mm, 10.0), max(ph_mm, 10.0)


def _compute_locked_limits(
    base_cfg: Dict[str, Any],
    frame_cfgs: List[Dict[str, Any]],
    workers: int,
    show_progress: bool,
) -> Dict[str, Any]:
    axes_cfg = base_cfg["axes"]
    need_x = axes_cfg["x"]["lim"] is None
    need_x2 = axes_cfg["x2"]["enabled"] and axes_cfg["x2"]["lim"] is None
    need_y = axes_cfg["y"]["lim"] is None
    need_y2 = axes_cfg["y2"]["enabled"] and axes_cfg["y2"]["lim"] is None
    need_clim = [i for i, cc in enumerate(base_cfg["colormaps"]) if cc.get("clim") is None]
    need_vscale = [i for i, vc in enumerate(base_cfg["vectors"]) if vc.get("scale") is None]

    if not (need_x or need_x2 or need_y or need_y2 or need_clim or need_vscale):
        return base_cfg

    if show_progress:
        print(f"共通範囲ロックのため全 {len(frame_cfgs)} フレームを走査しています...")
    t0 = time.perf_counter()

    stats_list: List[FrameScanStats] = []
    if workers > 1 and len(frame_cfgs) > 1:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [
                ex.submit(_scan_frame_stats, i, fc, need_clim, need_vscale)
                for i, fc in enumerate(frame_cfgs)
            ]
            for fut in as_completed(futs):
                try:
                    stats_list.append(fut.result())
                except (Exception, SystemExit) as exc:
                    raise SystemExit(f"エラー: 共通範囲の走査中に失敗しました: {exc}")
    else:
        for i, fc in enumerate(frame_cfgs):
            stats_list.append(_scan_frame_stats(i, fc, need_clim, need_vscale))

    gx: Dict[str, Optional[Tuple[float, float]]] = {"x": None, "x2": None}
    gy: Dict[str, Optional[Tuple[float, float]]] = {"y": None, "y2": None}
    gz: Dict[int, Optional[Tuple[float, float]]] = {i: None for i in need_clim}
    gv_p95: Dict[int, float] = {}

    for st in stats_list:
        for k, b in st.x_bounds.items():
            gx[k] = _merge_bounds(gx[k], b)
        for k, b in st.y_bounds.items():
            gy[k] = _merge_bounds(gy[k], b)
        for ci, b in st.z_bounds.items():
            gz[ci] = _merge_bounds(gz[ci], b)
        for vi, val in st.vec_p95.items():
            if val is not None and (vi not in gv_p95 or val > gv_p95[vi]):
                gv_p95[vi] = val

    locked = copy.deepcopy(base_cfg)
    func_cfgs = [sc for sc in locked["series"] if sc.get("func") is not None]

    # 関数系列の x_range も x 範囲へ反映
    for ax_name in ("x", "x2"):
        if ax_name == "x2" and not locked["axes"]["x2"]["enabled"]:
            continue
        ax_sc = locked["axes"][ax_name]["scale"]
        for sc in func_cfgs:
            if sc["x_axis"] != ax_name or sc.get("x_range") is None:
                continue
            r0, r1 = float(sc["x_range"][0]), float(sc["x_range"][1])
            lo_cand = r0 if (ax_sc != "log" or r0 > 0.0) else r1
            gx[ax_name] = _merge_bounds(gx[ax_name], (lo_cand, r1))

    x_axes: Dict[str, AxisSpec] = {}
    for ax_name in ("x", "x2"):
        if ax_name == "x2" and not locked["axes"]["x2"]["enabled"]:
            continue
        ac = locked["axes"][ax_name]
        if ac["lim"] is not None:
            x_axes[ax_name] = compute_axis(
                ac["lim"][0], ac["lim"][1], lim=ac["lim"],
                target_ticks=ac["ticks"], tick_step=ac["tick_step"],
                minor_ticks=ac["minor_ticks"], scale=ac["scale"],
                grid=ac["grid"], log_format=ac["log_format"],
            )
        elif gx[ax_name] is not None:
            spec = compute_axis(
                gx[ax_name][0], gx[ax_name][1], lim=None,  # type: ignore[index]
                target_ticks=ac["ticks"], tick_step=ac["tick_step"],
                minor_ticks=ac["minor_ticks"], scale=ac["scale"],
                grid=ac["grid"], log_format=ac["log_format"],
            )
            ac["lim"] = [spec.lo, spec.hi]
            x_axes[ax_name] = spec
        elif ax_name == "x2" and "x" in x_axes:
            ac["lim"] = [x_axes["x"].lo, x_axes["x"].hi]
            x_axes[ax_name] = x_axes["x"]
        else:
            raise SystemExit(f"エラー: {ax_name}軸の共通範囲を決定できませんでした。")

    # 確定した x 範囲で関数系列をサンプリングし、y 範囲に反映
    for i, sc in enumerate(locked["series"]):
        if sc.get("func") is None:
            continue
        xa = x_axes[sc["x_axis"]]
        xr = sc["x_range"] if sc.get("x_range") is not None else (xa.lo, xa.hi)
        fs = load_function_series(sc, locked["theme"], i, x_range=xr, x_scale=xa.scale)
        y_sc = locked["axes"][sc["y_axis"]]["scale"]
        y_vals = [v for v in fs.y if y_sc != "log" or v > 0.0]
        if y_vals:
            gy[sc["y_axis"]] = _merge_bounds(gy[sc["y_axis"]], (min(y_vals), max(y_vals)))

    y_axes: Dict[str, AxisSpec] = {}
    for ax_name in ("y", "y2"):
        if ax_name == "y2" and not locked["axes"]["y2"]["enabled"]:
            continue
        ac = locked["axes"][ax_name]
        if ac["lim"] is not None:
            y_axes[ax_name] = compute_axis(
                ac["lim"][0], ac["lim"][1], lim=ac["lim"],
                target_ticks=ac["ticks"], tick_step=ac["tick_step"],
                minor_ticks=ac["minor_ticks"], scale=ac["scale"],
                grid=ac["grid"], log_format=ac["log_format"],
            )
        elif gy[ax_name] is not None:
            spec = compute_axis(
                gy[ax_name][0], gy[ax_name][1], lim=None,  # type: ignore[index]
                target_ticks=ac["ticks"], tick_step=ac["tick_step"],
                minor_ticks=ac["minor_ticks"], scale=ac["scale"],
                grid=ac["grid"], log_format=ac["log_format"],
            )
            ac["lim"] = [spec.lo, spec.hi]
            y_axes[ax_name] = spec
        elif ax_name == "y2" and "y" in y_axes:
            ac["lim"] = [y_axes["y"].lo, y_axes["y"].hi]
            y_axes[ax_name] = y_axes["y"]
        else:
            raise SystemExit(f"エラー: {ax_name}軸の共通範囲を決定できませんでした。")

    summary_parts: List[str] = []
    if need_x:
        summary_parts.append(f"x=[{locked['axes']['x']['lim'][0]:g}, {locked['axes']['x']['lim'][1]:g}]")
    if need_y:
        summary_parts.append(f"y=[{locked['axes']['y']['lim'][0]:g}, {locked['axes']['y']['lim'][1]:g}]")
    if need_x2:
        summary_parts.append(f"x2=[{locked['axes']['x2']['lim'][0]:g}, {locked['axes']['x2']['lim'][1]:g}]")
    if need_y2:
        summary_parts.append(f"y2=[{locked['axes']['y2']['lim'][0]:g}, {locked['axes']['y2']['lim'][1]:g}]")

    for ci in need_clim:
        zb = gz[ci]
        cc = locked["colormaps"][ci]
        if zb is None:
            continue
        dmin, dmax = zb
        norm = str(cc.get("norm", "linear"))
        if norm == "diverging-zero":
            m = max(abs(dmin), abs(dmax))
            vmin, vmax = (-1.0, 1.0) if m == 0.0 else (-m, m)
        elif norm == "log":
            if dmin == dmax:
                vmin, vmax = dmin * 0.1, dmax * 10.0
            else:
                vmin, vmax = 10.0 ** math.floor(math.log10(dmin)), 10.0 ** math.ceil(math.log10(dmax))
        else:
            vmin, vmax = (dmin - 1.0, dmax + 1.0) if dmin == dmax else (dmin, dmax)
        cc["clim"] = [vmin, vmax]
        summary_parts.append(f"clim({cc['name']})=[{vmin:g}, {vmax:g}]")

    if need_vscale and gv_p95:
        pw_mm, ph_mm = _estimate_plot_dims(locked, x_axes, y_axes)
        sample_vec_cnt = 1
        if frame_cfgs:
            for vi in need_vscale:
                if vi not in gv_p95 or gv_p95[vi] <= 0.0:
                    continue
                first_vec = load_vector(frame_cfgs[0]["vectors"][vi], locked["theme"], vi)
                sample_vec_cnt = max(1, len(first_vec.x))
                target_mm = max(2.8, min(pw_mm, ph_mm) / max(math.sqrt(sample_vec_cnt), 3.2) * 0.85)
                locked_scale = target_mm / gv_p95[vi]
                locked["vectors"][vi]["scale"] = locked_scale
                summary_parts.append(f"vector_scale({locked['vectors'][vi]['name']})={locked_scale:.4g}")

    if show_progress and summary_parts:
        elapsed = time.perf_counter() - t0
        print(f"共通範囲を固定しました（{elapsed:.2f}s）: {', '.join(summary_parts)}")

    return locked


def _render_frame_task(
    order: int,
    index: int,
    input_name: str,
    frame_cfg: Dict[str, Any],
    fonts_set: Optional[Set[str]],
    run_lint: bool = False
) -> FrameResult:
    t0 = time.perf_counter()
    try:
        written, lint_msgs = build_figure(frame_cfg, available_fonts=fonts_set, quiet=True,run_lint=run_lint)
        return FrameResult(
            order=order,
            index=index,
            input_name=input_name,
            ok=True,
            skipped=False,
            outputs=written,
            lint_messages=lint_msgs,
            error="",
            elapsed_s=time.perf_counter() - t0,
        )
    except (Exception, SystemExit) as exc:
        return FrameResult(
            order=order,
            index=index,
            input_name=input_name,
            ok=False,
            skipped=False,
            outputs=[],
            lint_messages=[],
            error=str(exc),
            elapsed_s=time.perf_counter() - t0,
        )


def _encode_video(
    video_path: Path,
    png_paths: List[Path],
    fps: int,
    crf: int,
    pix_fmt: str,
) -> Optional[str]:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return (
            "ffmpeg が見つからないため動画出力をスキップしました"
            "（Macなら 'brew install ffmpeg' で導入できます）。"
        )
    if not png_paths:
        return "動画化できる PNG フレームが見つからないため動画出力をスキップしました。"

    video_path.parent.mkdir(parents=True, exist_ok=True)
    dur = 1.0 / max(fps, 1)
    with tempfile.TemporaryDirectory() as tmpdir:
        list_file = Path(tmpdir) / "frames.txt"
        lines: List[str] = []
        for p in png_paths:
            esc = str(p.resolve()).replace("'", "'\\''")
            lines.append(f"file '{esc}'")
            lines.append(f"duration {dur:.8f}")
        # FFmpeg concat demuxer 仕様: 最後のフレームを duration なしでもう1行追記
        last_esc = str(png_paths[-1].resolve()).replace("'", "'\\''")
        lines.append(f"file '{last_esc}'")
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        ext = video_path.suffix.lower()
        if ext == ".gif":
            cmd = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(list_file),
                "-vf", f"fps={fps},split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                str(video_path),
            ]
        else:
            cmd = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(list_file),
                "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-r", str(fps),
                "-c:v", "libx264",
                "-crf", str(crf),
                "-pix_fmt", pix_fmt,
                "-movflags", "+faststart",
                str(video_path),
            ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            return f"ffmpeg による動画エンコードに失敗しました: {res.stderr.strip()}"
    return None


def _print_batch_lint_summary(results: List[FrameResult]) -> None:
    built = sorted([r for r in results if r.ok and not r.skipped], key=lambda r: r.order)
    if not built:
        return

    rep = built[0]
    print(f"\n代表フレーム（index={rep.index}, {rep.input_name}）:")
    print(format_lint_report(rep.lint_messages))

    if len(built) == 1:
        return

    # 全フレームでの警告を集計（コード＋先頭120文字でグループ化）
    warn_groups: Dict[Tuple[str, str], List[int]] = {}
    for r in built:
        for m in r.lint_messages:
            if m.level != "WARN":
                continue
            key_msg = m.message if len(m.message) <= 120 else m.message[:120] + "..."
            warn_groups.setdefault((m.code, key_msg), []).append(r.index)

    if warn_groups:
        print(f"\n--- 全 {len(built)} フレームの警告集計 ---")
        for (code, msg), indices in warn_groups.items():
            shown = ", ".join(str(i) for i in indices[:8])
            suffix = f", ... 他 {len(indices) - 8} 件" if len(indices) > 8 else ""
            print(f"[WARN] ({code:<6}) {len(indices)}/{len(built)} フレーム: {msg}（index: {shown}{suffix}）")
    else:
        print(f"\n全 {len(built)} フレームで [WARN] は検出されませんでした。")


def run_batch(
    cfg: Dict[str, Any],
    jobs_override: Optional[int] = None,
    executor_override: Optional[str] = None,
    skip_existing_override: Optional[bool] = None,
    video_override: Optional[Path] = None,
    lint_override: Optional[bool] = None
) -> int:
    bcfg_raw = cfg.get("batch")
    if not bcfg_raw:
        raise SystemExit("エラー: fig.toml に [batch] セクションが定義されていません。")

    bcfg = dict(bcfg_raw)
    if jobs_override is not None:
        bcfg["jobs"] = int(jobs_override)
    if executor_override is not None:
        bcfg["executor"] = str(executor_override)
    if skip_existing_override is not None:
        bcfg["skip_existing"] = bool(skip_existing_override)
    if video_override is not None:
        bcfg["video"] = video_override.resolve()

    do_lint = bool(cfg.get("lint", False)) if lint_override is None else bool(lint_override)    

    jobs_raw = int(bcfg.get("jobs", 0))
    workers = jobs_raw if jobs_raw >= 1 else max(1, min(4, os.cpu_count() or 1))
    executor_kind = str(bcfg.get("executor", "thread")).strip().lower()
    skip_existing = bool(bcfg.get("skip_existing", False))
    lock_limits = bool(bcfg.get("lock_limits", True))
    show_progress = bool(bcfg.get("show_progress", True))

    files = _resolve_batch_files(str(bcfg["files"]), bcfg["base_dir"], bcfg.get("frame_range"))
    frames = _build_frame_specs(files, bcfg)
    total = len(frames)

    if show_progress:
        print(f"バッチ対象: {total} フレーム（jobs={workers}, executor={executor_kind}）")

    extra_deps: List[Path] = []
    if bcfg.get("config_path") is not None:
        extra_deps.append(Path(bcfg["config_path"]))
    if bcfg.get("time_table") is not None:
        extra_deps.append(Path(bcfg["time_table"]))

    # まずスキップ判定と重複出力チェック
    pending_frames: List[FrameSpec] = []
    skipped_results: List[FrameResult] = []
    seen_outputs: Dict[Path, str] = {}
    all_png_candidates: List[Path] = []

    for fr in frames:
        preview_cfg, inp_files = _prepare_frame_cfg(cfg, fr, bcfg)
        outs: List[Path] = list(preview_cfg["outputs"])
        for op in outs:
            if op in seen_outputs:
                raise SystemExit(
                    f"エラー: 複数フレームの出力パスが重複しています（{op}）: "
                    f"'{seen_outputs[op]}' と '{fr.input_path.name}'。"
                    "batch.output に {index:04d} や {step} を含めてください。"
                )
            seen_outputs[op] = fr.input_path.name

        png_out = next((p for p in outs if p.suffix.lower() == ".png"), None)
        if png_out is not None:
            all_png_candidates.append(png_out)

        if skip_existing and _is_up_to_date(outs, inp_files, extra_deps):
            skipped_results.append(
                FrameResult(
                    order=fr.order, index=fr.index, input_name=fr.input_path.name,
                    ok=True, skipped=True, outputs=outs, lint_messages=[],
                    error="", elapsed_s=0.0,
                )
            )
            if show_progress:
                print(f"[skip] {fr.input_path.name} -> {outs[0].name}")
        else:
            pending_frames.append(fr)

    if not pending_frames:
        if show_progress:
            print(f"全 {total} フレームが最新のため描画をスキップしました。")
        if bcfg.get("video") is not None:
            err = _encode_video(
                Path(bcfg["video"]),
                [p for p in all_png_candidates if p.exists()],
                int(bcfg["fps"]),
                int(bcfg["video_crf"]),
                str(bcfg["video_pix_fmt"]),
            )
            if err:
                print(f"[WARN] (VIDEO ) {err}")
            elif show_progress:
                print(f"動画を出力しました: {bcfg['video']}")
        return 0

    # lock_limits が有効なら全フレーム（スキップ分も含む）から共通範囲を固定
    effective_base = cfg
    if lock_limits:
        all_cfgs_for_scan = [_prepare_frame_cfg(cfg, fr, bcfg)[0] for fr in frames]
        effective_base = _compute_locked_limits(cfg, all_cfgs_for_scan, workers=workers, show_progress=show_progress)

    # フォント一覧は開始時に1回だけ取得し、全ワーカーで共有
    fonts_set = _query_typst_fonts()
    t_start = time.perf_counter()

    tasks: List[Tuple[int, int, str, Dict[str, Any]]] = []
    for fr in pending_frames:
        fcfg, _ = _prepare_frame_cfg(effective_base, fr, bcfg)
        tasks.append((fr.order, fr.index, fr.input_path.name, fcfg))

    built_results: List[FrameResult] = []
    done_cnt = 0
    pending_total = len(tasks)

    def _handle_done(res: FrameResult) -> None:
        nonlocal done_cnt
        done_cnt += 1
        built_results.append(res)
        if not show_progress:
            return
        if res.ok:
            out_lbl = ", ".join(p.name for p in res.outputs)
            print(f"[{done_cnt}/{pending_total}] {res.input_name} -> {out_lbl} ({res.elapsed_s:.2f}s)")
        else:
            print(f"[{done_cnt}/{pending_total}] ERROR {res.input_name}: {res.error}")

    if workers <= 1 or pending_total == 1:
        for order, idx, iname, fcfg in tasks:
            _handle_done(_render_frame_task(order, idx, iname, fcfg, fonts_set, do_lint))
    else:
        pool_cls = ProcessPoolExecutor if executor_kind == "process" else ThreadPoolExecutor
        with pool_cls(max_workers=workers) as ex:
            futs = [
                ex.submit(_render_frame_task, order, idx, iname, fcfg, fonts_set, do_lint)
                for order, idx, iname, fcfg in tasks
            ]
            for fut in as_completed(futs):
                _handle_done(fut.result())

    all_results = sorted(skipped_results + built_results, key=lambda r: r.order)
    failed = [r for r in built_results if not r.ok]
    total_elapsed = time.perf_counter() - t_start

    if show_progress:
        print(
            f"\n完了: 生成 {len(built_results) - len(failed)} / スキップ {len(skipped_results)} "
            f"/ エラー {len(failed)}（所要時間 {total_elapsed:.2f}s）"
        )

    if do_lint:
        _print_batch_lint_summary(all_results)
    else:
        for r in all_results:
            for m in r.lint_messages:
                if m.level == "WARN" and m.code == "EXPORT":
                    print(f"[WARN] (EXPORT) {r.input_name}: {m.message}")

    if failed:
        print("\n--- エラー詳細 ---")
        for r in failed:
            print(f"[ERR ] index={r.index} ({r.input_name}): {r.error}")
        return 1

    # 動画書き出し（任意）
    if bcfg.get("video") is not None:
        if not all_png_candidates:
            print("[WARN] (VIDEO ) batch.video が指定されていますが、フレーム出力に .png が含まれていません。")
        else:
            vt0 = time.perf_counter()
            err = _encode_video(
                Path(bcfg["video"]),
                [p for p in all_png_candidates if p.exists()],
                int(bcfg["fps"]),
                int(bcfg["video_crf"]),
                str(bcfg["video_pix_fmt"]),
            )
            if err:
                print(f"[WARN] (VIDEO ) {err}")
            elif show_progress:
                print(f"動画を出力しました: {bcfg['video']}（{len(all_png_candidates)} フレーム, {time.perf_counter() - vt0:.2f}s）")

    return 0