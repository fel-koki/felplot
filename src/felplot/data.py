from __future__ import annotations

import ast
import csv
import math
import operator
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .axes import AxisSpec
from .math_tex import convert_text_with_math
from .styles_ext import resolve_variable_colors, resolve_variable_sizes
from .theme import DEFAULT_MARKER_CYCLE

try:
    if os.environ.get("FELPLOT_NO_RS") == "1":
        _rs = None
    else:
        import _felplot_rs as _rs
except ImportError:
    _rs = None

_COL_REF_RE = re.compile(r"\$(\d+)")
_INT_STR_RE = re.compile(r"^[1-9]\d*$")
_INLINE_COMMENT_RE = re.compile(r"\s+#.*$")

_BIN_OPS: Dict[type, Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: Dict[type, Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_CONSTS: Dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}
_SAFE_FUNCS: Dict[str, Callable[..., float]] = {
    "abs": abs,
    "sqrt": math.sqrt,
    "exp": math.exp,
    "log": math.log,
    "log10": math.log10,
    "ln": math.log,
    "log2": math.log2,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "hypot": math.hypot,
    "degrees": math.degrees,
    "radians": math.radians,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
    "min": min,
    "max": max,
    "pow": pow,
}

RowEvaluator = Callable[[List[Optional[float]], int], Optional[float]]
RawColorGetter = Callable[[List[str], List[Optional[float]], int], Any]


@dataclass
class SeriesData:
    name: str
    label: str
    label_markup: str
    source_file: str
    x_axis: str
    y_axis: str
    x: List[float]
    y: List[float]
    x_err: Optional[List[float]]
    y_err: Optional[List[float]]
    gap_before: List[bool]
    raw_rows: int
    selected_rows: int
    skipped_missing_or_nan: int
    skipped_every: int
    row_spec: Optional[str]
    style: str
    linestyle: Any
    marker: str
    color: str
    line_width_pt: float
    marker_size_pt: float
    marker_stroke_pt: float
    error_bar_width_pt: float
    error_cap_mm: float
    is_function: bool = False
    # 非対称誤差棒（絶対座標 lo / hi）
    x_err_low: Optional[List[float]] = None
    x_err_high: Optional[List[float]] = None
    y_err_low: Optional[List[float]] = None
    y_err_high: Optional[List[float]] = None
    # マーカー間引き（pointinterval / pointnumber）
    marker_every: Optional[int] = None
    marker_count: Optional[int] = None
    marker_offset: int = 0
    # 棒グラフ（style='boxes'）
    box_widths: Optional[List[float]] = None
    box_baseline: float = 0.0
    box_width: Optional[float] = None
    box_width_rel: float = 0.8
    fill_alpha: float = 0.85
    box_border: bool = True
    box_border_color: Optional[str] = None
    hatch: str = "none"
    hatch_spacing_mm: float = 1.8
    # 点・線分・箱ごとの可変色 / 可変サイズ
    point_colors: Optional[List[str]] = None
    point_sizes_pt: Optional[List[float]] = None


def _file_cache_sig(path: Path, explicit_delim: Optional[str]) -> Tuple[Any, ...]:
    resolved = str(path.resolve())
    try:
        st = path.stat()
        return (resolved, st.st_mtime_ns, st.st_size, explicit_delim)
    except OSError:
        return (resolved, None, None, explicit_delim)


def _parse_int_endpoint(token: str, label: str) -> Optional[int]:
    t = token.strip()
    if not t:
        return None
    try:
        val = int(t)
    except ValueError:
        raise SystemExit(f"エラー: rows の{label} '{t}' は整数で指定してください。")
    if val == 0:
        raise SystemExit("エラー: rows は1始まり（ヘッダを除くデータ行番号）のため 0 は指定できません。")
    return val


def parse_row_spec(spec: str) -> List[Tuple[Optional[int], Optional[int], int]]:
    text = spec.strip()
    if not text:
        raise SystemExit("エラー: rows が空文字列です。")

    ranges: List[Tuple[Optional[int], Optional[int], int]] = []
    for raw_part in text.split(","):
        part = raw_part.strip()
        if not part:
            continue
        fields = part.split(":")
        if len(fields) == 1:
            idx = _parse_int_endpoint(fields[0], "行番号")
            ranges.append((idx, idx, 1))
        elif len(fields) == 2:
            start = _parse_int_endpoint(fields[0], "開始行")
            end = _parse_int_endpoint(fields[1], "終了行")
            ranges.append((start, end, 1))
        elif len(fields) == 3:
            start = _parse_int_endpoint(fields[0], "開始行")
            end = _parse_int_endpoint(fields[1], "終了行")
            step_s = fields[2].strip()
            if not step_s:
                step = 1
            else:
                try:
                    step = int(step_s)
                except ValueError:
                    raise SystemExit(f"エラー: rows のステップ '{step_s}' は正の整数で指定してください。")
                if step < 1:
                    raise SystemExit("エラー: rows のステップは 1 以上の整数を指定してください。")
            ranges.append((start, end, step))
        else:
            raise SystemExit(f"エラー: rows の記述 '{part}' を解釈できません（例: '1:50', ':50', '1:100:5'）。")

    if not ranges:
        raise SystemExit(f"エラー: rows='{spec}' に有効な指定が含まれていません。")
    return ranges


def _select_rows(
    all_rows: List[Tuple[int, int, List[str]]],
    cfg: Dict[str, Any],
    source_name: str,
) -> Tuple[List[Tuple[int, List[str], bool]], int, int]:
    """all_rows: [(orig_row_idx, block_id, cells), ...]（'|' 区間切断にも対応）"""
    n = len(all_rows)
    row_spec = cfg.get("rows")
    if row_spec is not None:
        groups = [g.strip() for g in str(row_spec).split("|") if g.strip()]
        picked: List[Tuple[int, List[str], bool]] = []
        selected_before_step = 0
        skipped_every = 0
        prev_block: Optional[int] = None

        for g_idx, g_text in enumerate(groups):
            ranges = parse_row_spec(g_text)
            for seg_idx, (start_r, end_r, step) in enumerate(ranges):
                s0 = 0 if start_r is None else (start_r - 1 if start_r > 0 else max(0, n + start_r))
                e0 = n - 1 if end_r is None else (min(n - 1, end_r - 1) if end_r > 0 else n + end_r)
                if s0 >= n or e0 < 0 or s0 > e0:
                    continue

                span_count = e0 - s0 + 1
                selected_before_step += span_count
                indices = list(range(s0, e0 + 1, step))
                skipped_every += span_count - len(indices)
                for k, r_idx in enumerate(indices):
                    orig_idx, block_id, cells = all_rows[r_idx]
                    is_break = (
                        (k == 0 and (g_idx > 0 or seg_idx > 0))
                        or (prev_block is not None and block_id != prev_block)
                    )
                    picked.append((orig_idx, cells, is_break))
                    prev_block = block_id

        if not picked:
            raise SystemExit(
                f"エラー: rows='{row_spec}' に該当するデータ行がありません（{source_name} / データ総行数: {n}）。"
            )
        return picked, selected_before_step, skipped_every

    start = cfg["row_start"] if cfg["row_start"] is not None else 0
    end = cfg["row_end"] if cfg["row_end"] is not None else n
    every = cfg["every"] if cfg["every"] is not None else 1
    sliced = all_rows[start:end]
    picked = []
    skipped_every = 0
    prev_block = None
    for i, (orig_idx, block_id, cells) in enumerate(sliced):
        if every > 1 and (i % every != 0):
            skipped_every += 1
            continue
        is_break = prev_block is not None and block_id != prev_block
        picked.append((orig_idx, cells, is_break))
        prev_block = block_id
    return picked, len(sliced), skipped_every


def _parse_finite(raw: str) -> Optional[float]:
    s = raw.strip()
    if not s:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _is_numeric_row(cells: List[str]) -> bool:
    non_empty = [c.strip() for c in cells if c.strip()]
    if not non_empty:
        return False
    for tok in non_empty:
        try:
            float(tok)
        except ValueError:
            return False
    return True


def _needs_header_lookup(spec: Any) -> bool:
    if spec is None or isinstance(spec, int):
        return False
    s = str(spec).strip()
    if not s or "$" in s or _INT_STR_RE.match(s):
        return False
    return True


def _split_line(line: str, delim: str) -> List[str]:
    if delim == "whitespace":
        if "#" in line:
            line = _INLINE_COMMENT_RE.sub("", line)
        cleaned = line.strip()
        return cleaned.split() if cleaned else []
    if '"' not in line:
        return [c.strip() for c in line.split(delim)]
    row = next(csv.reader([line], delimiter=delim), [])
    return [c.strip() for c in row]


def _detect_delimiter(sample_lines: List[str], ext: str, explicit: Optional[str]) -> str:
    if explicit is not None and explicit != "auto":
        mapping = {
            "comma": ",",
            ",": ",",
            "tab": "\t",
            "\t": "\t",
            "\\t": "\t",
            "semicolon": ";",
            ";": ";",
            "whitespace": "whitespace",
            "space": "whitespace",
            "ws": "whitespace",
        }
        if explicit in mapping:
            return mapping[explicit]
        raise SystemExit(f"エラー: delimiter='{explicit}' は不正です。")

    probe = sample_lines[1:] if len(sample_lines) >= 2 else sample_lines

    def _matches(d: str) -> bool:
        counts = [len(_split_line(ln, d)) for ln in probe]
        return bool(counts) and all(c >= 2 for c in counts)

    if ext == ".csv" and _matches(","):
        return ","
    if ext == ".tsv" and _matches("\t"):
        return "\t"

    for d in (",", ";", "\t"):
        if _matches(d):
            return d
    return "whitespace"


def _peek_table_header(
    path: Path,
    explicit_delim: Optional[str],
) -> Tuple[str, List[List[str]]]:
    sample_lines: List[str] = []
    with path.open("r", encoding="utf-8-sig") as f:
        for ln in f:
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            sample_lines.append(ln.rstrip("\r\n"))
            if len(sample_lines) >= 10:
                break
    if not sample_lines:
        raise SystemExit(f"エラー: ファイルにデータがありません: {path}")
    delim = _detect_delimiter(sample_lines, path.suffix.lower(), explicit_delim)
    sample_cells = [_split_line(ln, delim) for ln in sample_lines]
    sample_cells = [c for c in sample_cells if any(c)]
    if not sample_cells:
        raise SystemExit(f"エラー: ファイルにデータがありません: {path}")
    return delim, sample_cells


def _read_table_file(
    path: Path,
    explicit_delim: Optional[str],
    table_cache: Optional[Dict[Any, Any]] = None,
) -> Tuple[str, List[Tuple[int, List[str]]]]:
    cache_key: Optional[Tuple[Any, ...]] = None
    if table_cache is not None:
        cache_key = ("table",) + _file_cache_sig(path, explicit_delim)
        cached = table_cache.get(cache_key)
        if cached is not None:
            return cached

    delim, _ = _peek_table_header(path, explicit_delim)
    blank_as_break = delim == "whitespace"
    is_ws = blank_as_break
    sub_comment = _INLINE_COMMENT_RE.sub

    rows: List[Tuple[int, List[str]]] = []
    block_id = 0
    pending_break = False

    with path.open("r", encoding="utf-8-sig") as f:
        for ln in f:
            s = ln.strip()
            if not s:
                if blank_as_break and rows:
                    pending_break = True
                continue
            if s.startswith("#"):
                continue
            if is_ws:
                if "#" in s:
                    s = sub_comment("", s).strip()
                    if not s:
                        continue
                cells = s.split()
            elif '"' not in ln:
                cells = [c.strip() for c in ln.rstrip("\r\n").split(delim)]
                if not any(cells):
                    continue
            else:
                cells = [c.strip() for c in next(csv.reader([ln.rstrip("\r\n")], delimiter=delim), [])]
                if not any(cells):
                    continue
            if pending_break:
                block_id += 1
                pending_break = False
            rows.append((block_id, cells))

    if not rows:
        raise SystemExit(f"エラー: ファイルにデータがありません: {path}")
    result = (delim, rows)
    if table_cache is not None and cache_key is not None:
        table_cache[cache_key] = result
    return result


def _parse_and_validate_expr(
    expr_str: str,
    field_name: str,
    allowed_names: Set[str],
    allow_col_refs: bool = False,
) -> ast.Expression:
    try:
        tree = ast.parse(expr_str.replace("^", "**"), mode="eval")
    except SyntaxError as exc:
        raise SystemExit(f"エラー: {field_name} の演算式に構文エラーがあります: {exc.msg}")

    def _validate(node: ast.AST) -> None:
        if isinstance(node, ast.Expression):
            _validate(node.body)
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise SystemExit(f"エラー: {field_name} に数値以外の定数が含まれています。")
        elif isinstance(node, ast.Name):
            name = node.id
            if name in allowed_names:
                return
            if allow_col_refs and name.startswith("_col_") and name[5:].isdigit():
                return
            hint = "列参照は $1, $2..." if allow_col_refs else "使用可能な変数は x のみ"
            raise SystemExit(f"エラー: {field_name} に未対応の名前 '{name}' があります（{hint}）。")
        elif isinstance(node, ast.BinOp):
            if type(node.op) not in _BIN_OPS:
                raise SystemExit(f"エラー: {field_name} に未対応の演算子が含まれています。")
            _validate(node.left)
            _validate(node.right)
        elif isinstance(node, ast.UnaryOp):
            if type(node.op) not in _UNARY_OPS:
                raise SystemExit(f"エラー: {field_name} に未対応の単項演算子が含まれています。")
            _validate(node.operand)
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_FUNCS:
                raise SystemExit(f"エラー: {field_name} に未対応の関数呼び出しがあります。")
            if node.keywords:
                raise SystemExit(f"エラー: {field_name} の関数でキーワード引数は使えません。")
            for arg in node.args:
                _validate(arg)
        else:
            raise SystemExit(f"エラー: {field_name} に使用できない構文が含まれています。")

    _validate(tree)
    return tree


def _compile_validated_lambda(body: ast.AST, arg_names: List[str], label: str) -> Callable[..., Any]:
    lam = ast.Expression(
        ast.Lambda(
            args=ast.arguments(
                posonlyargs=[],
                args=[ast.arg(arg=name) for name in arg_names],
                kwonlyargs=[],
                kw_defaults=[],
                defaults=[],
            ),
            body=body,
        )
    )
    ast.fix_missing_locations(lam)
    env: Dict[str, Any] = {**_SAFE_CONSTS, **_SAFE_FUNCS}
    return eval(compile(lam, label, "eval"), {"__builtins__": {}, **env})


def _parse_affine_col(
    spec: Any,
    headers: Optional[List[str]],
    num_cols: int,
    default_idx0: int,
) -> Optional[Tuple[int, float, float, float]]:
    """Return (col_idx0, mul, div, offset) for (col * mul) / div + offset, or None."""
    if spec is None:
        return (default_idx0, 1.0, 1.0, 0.0) if default_idx0 < num_cols else None
    if isinstance(spec, bool):
        return None
    if isinstance(spec, int):
        return (spec - 1, 1.0, 1.0, 0.0) if 1 <= spec <= num_cols else None
    text = str(spec).strip()
    if not text:
        return None
    if "$" not in text:
        if headers is not None and text in headers:
            return (headers.index(text), 1.0, 1.0, 0.0)
        if _INT_STR_RE.match(text) and int(text) <= num_cols:
            return (int(text) - 1, 1.0, 1.0, 0.0)
        return None

    refs = {int(m) for m in _COL_REF_RE.findall(text)}
    if len(refs) != 1:
        return None
    col_num = next(iter(refs))
    if col_num < 1 or col_num > num_cols:
        return None
    replaced = _COL_REF_RE.sub("_X", text)
    if "$" in replaced:
        return None
    try:
        node = ast.parse(replaced, mode="eval").body
    except SyntaxError:
        return None

    def _const(n: ast.AST) -> Optional[float]:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = _const(n.operand)
            if v is None:
                return None
            return v if isinstance(n.op, ast.UAdd) else -v
        return None

    def _extract(n: ast.AST) -> Optional[Tuple[float, float, float]]:
        if isinstance(n, ast.Name) and n.id == "_X":
            return (1.0, 1.0, 0.0)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            sub = _extract(n.operand)
            if sub is not None:
                m, d, o = sub
                return (m, d, o) if isinstance(n.op, ast.UAdd) else (-m, d, -o)
            return None
        if isinstance(n, ast.BinOp):
            if isinstance(n.op, ast.Mult):
                cl, cr = _const(n.left), _const(n.right)
                if cr is not None:
                    sub = _extract(n.left)
                    if sub is not None:
                        m, d, o = sub
                        nm, no = m * cr, o * cr
                        if math.isfinite(nm) and math.isfinite(no):
                            return (nm, d, no)
                if cl is not None:
                    sub = _extract(n.right)
                    if sub is not None:
                        m, d, o = sub
                        nm, no = m * cl, o * cl
                        if math.isfinite(nm) and math.isfinite(no):
                            return (nm, d, no)
            elif isinstance(n.op, ast.Div):
                cr = _const(n.right)
                if cr is not None and cr != 0.0:
                    sub = _extract(n.left)
                    if sub is not None:
                        m, d, o = sub
                        nd, no = d * cr, o / cr
                        if nd != 0.0 and math.isfinite(nd) and math.isfinite(no):
                            return (m, nd, no)
            elif isinstance(n.op, (ast.Add, ast.Sub)):
                cl, cr = _const(n.left), _const(n.right)
                if cr is not None:
                    sub = _extract(n.left)
                    if sub is not None:
                        m, d, o = sub
                        return (m, d, o + (cr if isinstance(n.op, ast.Add) else -cr))
                if cl is not None and isinstance(n.op, ast.Add):
                    sub = _extract(n.right)
                    if sub is not None:
                        m, d, o = sub
                        return (m, d, o + cl)
                if cl is not None and isinstance(n.op, ast.Sub):
                    sub = _extract(n.right)
                    if sub is not None:
                        m, d, o = sub
                        return (-m, d, cl - o)
        return None

    res = _extract(node)
    if res is None:
        return None
    mul, div, off = res
    return (col_num - 1, 0.0 if mul == 0.0 else mul, div, 0.0 if off == 0.0 else off)


def _compile_col_expr(expr: str, field_name: str, num_cols: int) -> RowEvaluator:
    col_refs = sorted({int(m) for m in _COL_REF_RE.findall(expr)})
    for c in col_refs:
        if c >= 1 and c > num_cols:
            raise SystemExit(
                f"エラー: {field_name}='{expr}' の列番号 ${c} が範囲外です（列数: {num_cols}）。"
            )

    replaced = _COL_REF_RE.sub(lambda m: f"_col_{int(m.group(1))}", expr)
    if "$" in replaced:
        raise SystemExit(
            f"エラー: {field_name}='{expr}' に不正な '$' があります（'$1', '$2', '$0' の形式で指定）。"
        )
    tree = _parse_and_validate_expr(
        replaced, f"{field_name}='{expr}'", set(_SAFE_CONSTS.keys()), allow_col_refs=True
    )
    arg_names = [f"_col_{c}" for c in col_refs]
    fast_fn = _compile_validated_lambda(tree.body, arg_names, f"<{field_name}>")
    needed_cols = tuple(c - 1 for c in col_refs if c >= 1)
    uses_row_idx = 0 in col_refs

    def _evaluate(row_vals: List[Optional[float]], row_idx: int) -> Optional[float]:
        args: List[float] = []
        if uses_row_idx:
            args.append(float(row_idx))
        n_rv = len(row_vals)
        for idx0 in needed_cols:
            if idx0 >= n_rv:
                return None
            v = row_vals[idx0]
            if v is None:
                return None
            args.append(v)
        try:
            res = fast_fn(*args)
        except (ZeroDivisionError, ValueError, OverflowError, TypeError):
            return None
        if isinstance(res, bool) or not isinstance(res, (int, float)):
            return None
        fval = float(res)
        return fval if math.isfinite(fval) else None

    _evaluate.needed_cols = needed_cols  # type: ignore[attr-defined]
    _evaluate.uses_row_idx = uses_row_idx  # type: ignore[attr-defined]
    _evaluate.fast_fn = fast_fn  # type: ignore[attr-defined]
    return _evaluate


def compile_func_expr(expr: str) -> Callable[[float], Optional[float]]:
    text = expr.strip()
    if not text:
        raise SystemExit("エラー: func が空文字列です。")
    allowed = {"x"} | set(_SAFE_CONSTS.keys())
    tree = _parse_and_validate_expr(text, f"func='{text}'", allowed, allow_col_refs=False)
    fast_fn = _compile_validated_lambda(tree.body, ["x"], "<func>")

    def _evaluate(xv: float) -> Optional[float]:
        try:
            res = fast_fn(xv)
        except (ZeroDivisionError, ValueError, OverflowError, TypeError):
            return None
        if isinstance(res, bool) or not isinstance(res, (int, float)):
            return None
        fval = float(res)
        return fval if math.isfinite(fval) else None

    return _evaluate


def _make_col_getter(idx0: int) -> RowEvaluator:
    def _get(row_vals: List[Optional[float]], _row_idx: int) -> Optional[float]:
        if idx0 < 0 or idx0 >= len(row_vals):
            return None
        return row_vals[idx0]

    _get.needed_cols = (idx0,)  # type: ignore[attr-defined]
    _get.uses_row_idx = False  # type: ignore[attr-defined]
    _get.fast_fn = None  # type: ignore[attr-defined]
    return _get


def _make_raw_color_col_getter(idx0: int) -> RawColorGetter:
    def _get(cells: List[str], row_vals: List[Optional[float]], _row_idx: int) -> Any:
        if idx0 >= len(cells):
            return None
        s = cells[idx0].strip()
        if s.startswith("#"):
            return s
        if s.lower().startswith("0x") and len(s) in (8, 10):
            return "#" + s[2:]
        return row_vals[idx0] if idx0 < len(row_vals) else None

    return _get


def _build_accessor(
    spec: Any,
    field_name: str,
    headers: Optional[List[str]],
    num_cols: int,
    default_idx0: Optional[int],
    source_name: str,
) -> Optional[RowEvaluator]:
    if spec is None:
        if default_idx0 is None:
            return None
        if default_idx0 >= num_cols:
            raise SystemExit(
                f"エラー: {field_name} を省略した場合、データには {default_idx0 + 1} 列以上必要です（{source_name} / 列数: {num_cols}）。"
            )
        return _make_col_getter(default_idx0)

    if isinstance(spec, bool):
        raise SystemExit(f"エラー: {field_name} の指定が不正です。")

    if isinstance(spec, int):
        if spec < 1:
            raise SystemExit(
                f"エラー: {field_name}={spec} は不正です（列番号は1以上で指定。行番号は \"$0\"）。"
            )
        if spec > num_cols:
            raise SystemExit(
                f"エラー: {field_name}={spec} が列数（{num_cols}）を超えています（{source_name}）。"
            )
        return _make_col_getter(spec - 1)

    text = str(spec).strip()
    if not text:
        return None
    if "$" in text:
        return _compile_col_expr(text, field_name, num_cols)
    if headers is not None and text in headers:
        return _make_col_getter(headers.index(text))
    if _INT_STR_RE.match(text):
        col_num = int(text)
        if col_num > num_cols:
            raise SystemExit(
                f"エラー: {field_name}='{text}' が列数（{num_cols}）を超えています（{source_name}）。"
            )
        return _make_col_getter(col_num - 1)

    if headers is None:
        raise SystemExit(
            f"エラー: ヘッダーなしファイル（{source_name}）では {field_name}='{text}' を解決できません。列番号または '$1' 形式で指定してください。"
        )
    raise SystemExit(
        f"エラー: 列 '{text}' が見つかりません（{source_name} / 利用可能: {headers}）。"
    )


def _build_color_raw_getter(
    spec: Any,
    field_name: str,
    headers: Optional[List[str]],
    num_cols: int,
    source_name: str,
) -> RawColorGetter:
    if isinstance(spec, bool):
        raise SystemExit(f"エラー: {field_name} の指定が不正です。")
    if isinstance(spec, int):
        if spec < 1 or spec > num_cols:
            raise SystemExit(f"エラー: {field_name}={spec} が列数（{num_cols}）の範囲外です（{source_name}）。")
        return _make_raw_color_col_getter(spec - 1)
    text = str(spec).strip()
    if "$" in text:
        ev = _compile_col_expr(text, field_name, num_cols)
        return lambda _cells, rv, ri: ev(rv, ri)
    if headers is not None and text in headers:
        return _make_raw_color_col_getter(headers.index(text))
    if _INT_STR_RE.match(text):
        col_num = int(text)
        if col_num > num_cols:
            raise SystemExit(f"エラー: {field_name}='{text}' が列数（{num_cols}）を超えています（{source_name}）。")
        return _make_raw_color_col_getter(col_num - 1)
    if headers is None:
        raise SystemExit(
            f"エラー: ヘッダーなしファイル（{source_name}）では {field_name}='{text}' を解決できません。"
        )
    raise SystemExit(f"エラー: 列 '{text}' が見つかりません（{source_name} / 利用可能: {headers}）。")


def _lookup_cmap_stops(
    cmap_name: Optional[str],
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]],
    reverse: bool = False,
) -> Optional[List[Tuple[float, Tuple[int, int, int]]]]:
    if not cmap_name and not reverse:
        return None
    from .raster import _CMAP_STOPS

    cname = str(cmap_name or "viridis").strip().lower()
    is_rev_suf = cname.endswith("_r")
    base = cname[:-2] if is_rev_suf else cname
    if custom_cmaps and base in custom_cmaps:
        stops = list(custom_cmaps[base])
    elif base in _CMAP_STOPS:
        cs = _CMAP_STOPS[base]
        m = len(cs) - 1
        stops = [(i / m, rgb) for i, rgb in enumerate(cs)]
    else:
        valid = ", ".join(sorted(_CMAP_STOPS.keys()))
        raise SystemExit(f"エラー: color_cmap='{cmap_name}' が見つかりません（候補: {valid}、または [colormaps.*]）。")
    if reverse ^ is_rev_suf:
        return [(1.0 - p, rgb) for p, rgb in reversed(stops)]
    return stops


def _common_style_fields(cfg: Dict[str, Any], theme: Dict[str, Any], idx: int) -> Dict[str, Any]:
    palette = theme["palette"]
    color = str(cfg["color"]) if cfg["color"] else str(palette[idx % len(palette)])
    marker = cfg["marker"] if cfg["marker"] else DEFAULT_MARKER_CYCLE[idx % len(DEFAULT_MARKER_CYCLE)]
    raw_label = str(cfg["label"])
    math_mode = str(theme.get("math_mode", "latex"))
    return {
        "color": color,
        "marker": marker,
        "label": raw_label,
        "label_markup": convert_text_with_math(raw_label, math_mode=math_mode),
        "line_width_pt": cfg["line_width_pt"] if cfg["line_width_pt"] is not None else float(theme["line_width_pt"]),
        "marker_size_pt": cfg["marker_size_pt"] if cfg["marker_size_pt"] is not None else float(theme["marker_size_pt"]),
        "marker_stroke_pt": float(theme["marker_stroke_pt"]),
        "error_bar_width_pt": float(theme["error_bar_width_pt"]),
        "error_cap_mm": float(theme["error_cap_mm"]),
    }


def _can_stream_series(cfg: Dict[str, Any]) -> bool:
    if any(
        cfg.get(k) is not None
        for k in (
            "x_err", "y_err", "x_err_low", "x_err_high", "y_err_low", "y_err_high",
            "box_width_col", "color_col", "size_col", "rows",
        )
    ):
        return False
    rs = cfg.get("row_start")
    re_ = cfg.get("row_end")
    if rs is not None and int(rs) < 0:
        return False
    if re_ is not None and int(re_) < 0:
        return False
    return True


def _build_xy_series_data(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    idx: int,
    source_name: str,
    xs: List[float],
    ys: List[float],
    gaps: List[bool],
    raw_rows: int,
    selected_rows: int,
    skipped_missing: int,
    skipped_every: int,
) -> SeriesData:
    st = _common_style_fields(cfg, theme, idx)
    return SeriesData(
        name=cfg["name"],
        label=st["label"],
        label_markup=st["label_markup"],
        source_file=source_name,
        x_axis=str(cfg.get("x_axis", "x")),
        y_axis=str(cfg.get("y_axis", "y")),
        x=xs,
        y=ys,
        x_err=None,
        y_err=None,
        gap_before=gaps,
        raw_rows=raw_rows,
        selected_rows=selected_rows,
        skipped_missing_or_nan=skipped_missing,
        skipped_every=skipped_every,
        row_spec=None,
        style=cfg["style"],
        linestyle=cfg["linestyle"],
        marker=st["marker"],
        color=st["color"],
        line_width_pt=st["line_width_pt"],
        marker_size_pt=st["marker_size_pt"],
        marker_stroke_pt=st["marker_stroke_pt"],
        error_bar_width_pt=st["error_bar_width_pt"],
        error_cap_mm=st["error_cap_mm"],
        is_function=False,
        marker_every=cfg.get("marker_every"),
        marker_count=cfg.get("marker_count"),
        marker_offset=int(cfg.get("marker_offset", 0)),
        box_baseline=float(cfg.get("box_baseline", 0.0)),
        box_width=float(cfg["box_width"]) if cfg.get("box_width") is not None else None,
        box_width_rel=float(cfg.get("box_width_rel", 0.8)),
        fill_alpha=float(cfg.get("fill_alpha", 0.85)),
        box_border=bool(cfg.get("box_border", True)),
        box_border_color=cfg.get("box_border_color"),
        hatch=str(cfg.get("hatch", "none")),
        hatch_spacing_mm=float(cfg.get("hatch_spacing_mm", 1.8)),
    )


def _load_series_xy_streaming(
    path: Path,
    cfg: Dict[str, Any],
) -> Tuple[List[float], List[float], List[bool], int, int, int, int]:
    """
    Fast single-pass streaming reader for plain (x, y) series without extra columns or negative row slices.
    Uses the optional Rust extension `_felplot_rs` for affine expressions when available.
    """
    delim, sample_cells = _peek_table_header(path, cfg.get("delimiter"))
    explicit_has_header = cfg.get("has_header")
    if explicit_has_header is not None:
        has_header = bool(explicit_has_header)
    elif any(_needs_header_lookup(sp) for sp in (cfg["x"], cfg["y"])):
        has_header = True
    else:
        has_header = not _is_numeric_row(sample_cells[0])

    if has_header:
        headers: Optional[List[str]] = sample_cells[0]
        num_cols = max(len(r) for r in sample_cells)
    else:
        headers = None
        num_cols = max(len(r) for r in sample_cells)

    if has_header and len(sample_cells) < 2:
        raise SystemExit(f"エラー: データ行が存在しません: {path}")

    start = int(cfg["row_start"]) if cfg.get("row_start") is not None else 0
    end: Optional[int] = int(cfg["row_end"]) if cfg.get("row_end") is not None else None
    every = int(cfg["every"]) if cfg.get("every") is not None else 1

    if _rs is not None:
        ax_aff = _parse_affine_col(cfg["x"], headers, num_cols, default_idx0=0)
        ay_aff = _parse_affine_col(cfg["y"], headers, num_cols, default_idx0=1)
        if ax_aff is not None and ay_aff is not None:
            rs_out = _rs.load_series_xy_affine(
                str(path),
                delim,
                has_header,
                ax_aff[0], ax_aff[1], ax_aff[2], ax_aff[3],
                ay_aff[0], ay_aff[1], ay_aff[2], ay_aff[3],
                start,
                end,
                every,
            )
            if rs_out is not None:
                xs, ys, gaps, raw_rows, selected_rows, skipped_missing, skipped_every = rs_out
                if raw_rows == 0:
                    raise SystemExit(f"エラー: データ行が存在しません: {path}")
                if not xs:
                    raise SystemExit(f"エラー: 有効なデータ点が0件です（{path.name} / series '{cfg['name']}'）")
                return xs, ys, gaps, raw_rows, selected_rows, skipped_missing, skipped_every

    x_eval = _build_accessor(cfg["x"], "x", headers, num_cols, default_idx0=0, source_name=path.name)
    y_eval = _build_accessor(cfg["y"], "y", headers, num_cols, default_idx0=1, source_name=path.name)
    assert x_eval is not None and y_eval is not None

    x_needed: Tuple[int, ...] = getattr(x_eval, "needed_cols", ())
    y_needed: Tuple[int, ...] = getattr(y_eval, "needed_cols", ())
    x_uses_ri: bool = bool(getattr(x_eval, "uses_row_idx", False))
    y_uses_ri: bool = bool(getattr(y_eval, "uses_row_idx", False))
    x_fast: Optional[Callable[..., Any]] = getattr(x_eval, "fast_fn", None)
    y_fast: Optional[Callable[..., Any]] = getattr(y_eval, "fast_fn", None)

    x_plain_idx = x_needed[0] if (x_fast is None and len(x_needed) == 1) else -1
    y_plain_idx = y_needed[0] if (y_fast is None and len(y_needed) == 1) else -1
    need_max_idx = max((*x_needed, *y_needed, 0))

    is_ws = delim == "whitespace"
    blank_as_break = is_ws
    sub_comment = _INLINE_COMMENT_RE.sub
    isfinite = math.isfinite
    _float = float

    xs: List[float] = []
    ys: List[float] = []
    gaps: List[bool] = []
    raw_rows = 0
    selected_rows = 0
    skipped_missing = 0
    skipped_every = 0
    had_gap = False
    pending_break = False
    skipped_header = False

    with path.open("r", encoding="utf-8-sig") as f:
        for ln in f:
            s = ln.strip()
            if not s:
                if blank_as_break and raw_rows > 0:
                    pending_break = True
                continue
            if s.startswith("#"):
                continue
            if is_ws:
                if "#" in s:
                    s = sub_comment("", s).strip()
                    if not s:
                        continue
                if has_header and not skipped_header:
                    skipped_header = True
                    continue
                if pending_break:
                    had_gap = True
                    pending_break = False
                data_i = raw_rows
                raw_rows += 1
                if data_i < start or (end is not None and data_i >= end):
                    continue
                sel_i = selected_rows
                selected_rows += 1
                if every > 1 and (sel_i % every != 0):
                    skipped_every += 1
                    continue
                cells = s.split()
            elif '"' not in ln:
                raw_ln = ln.rstrip("\r\n")
                if not raw_ln:
                    continue
                cells = raw_ln.split(delim)
                if has_header and not skipped_header:
                    skipped_header = True
                    continue
                if not any(c.strip() for c in cells):
                    continue
                data_i = raw_rows
                raw_rows += 1
                if data_i < start or (end is not None and data_i >= end):
                    continue
                sel_i = selected_rows
                selected_rows += 1
                if every > 1 and (sel_i % every != 0):
                    skipped_every += 1
                    continue
            else:
                cells = [c.strip() for c in next(csv.reader([ln.rstrip("\r\n")], delimiter=delim), [])]
                if not any(cells):
                    continue
                if has_header and not skipped_header:
                    skipped_header = True
                    continue
                data_i = raw_rows
                raw_rows += 1
                if data_i < start or (end is not None and data_i >= end):
                    continue
                sel_i = selected_rows
                selected_rows += 1
                if every > 1 and (sel_i % every != 0):
                    skipped_every += 1
                    continue

            if len(cells) <= need_max_idx:
                skipped_missing += 1
                had_gap = True
                continue

            try:
                if x_plain_idx >= 0:
                    xv = _float(cells[x_plain_idx])
                    if not isfinite(xv):
                        skipped_missing += 1
                        had_gap = True
                        continue
                elif x_fast is not None:
                    xargs: List[float] = []
                    if x_uses_ri:
                        xargs.append(_float(data_i))
                    for ci in x_needed:
                        vc = _float(cells[ci])
                        if not isfinite(vc):
                            raise ValueError("nonfinite")
                        xargs.append(vc)
                    res_x = x_fast(*xargs)
                    if isinstance(res_x, bool) or not isinstance(res_x, (int, float)) or not isfinite(res_x):
                        skipped_missing += 1
                        had_gap = True
                        continue
                    xv = _float(res_x)
                else:
                    xv = x_eval([_parse_finite(c) for c in cells], data_i)
                    if xv is None:
                        skipped_missing += 1
                        had_gap = True
                        continue

                if y_plain_idx >= 0:
                    yv = _float(cells[y_plain_idx])
                    if not isfinite(yv):
                        skipped_missing += 1
                        had_gap = True
                        continue
                elif y_fast is not None:
                    yargs: List[float] = []
                    if y_uses_ri:
                        yargs.append(_float(data_i))
                    for ci in y_needed:
                        vc = _float(cells[ci])
                        if not isfinite(vc):
                            raise ValueError("nonfinite")
                        yargs.append(vc)
                    res_y = y_fast(*yargs)
                    if isinstance(res_y, bool) or not isinstance(res_y, (int, float)) or not isfinite(res_y):
                        skipped_missing += 1
                        had_gap = True
                        continue
                    yv = _float(res_y)
                else:
                    yv = y_eval([_parse_finite(c) for c in cells], data_i)
                    if yv is None:
                        skipped_missing += 1
                        had_gap = True
                        continue
            except (ValueError, ZeroDivisionError, OverflowError, TypeError):
                skipped_missing += 1
                had_gap = True
                continue

            xs.append(xv)
            ys.append(yv)
            gaps.append(had_gap and len(xs) > 1)
            had_gap = False

    if raw_rows == 0:
        raise SystemExit(f"エラー: データ行が存在しません: {path}")
    if not xs:
        raise SystemExit(f"エラー: 有効なデータ点が0件です（{path.name} / series '{cfg['name']}'）")
    return xs, ys, gaps, raw_rows, selected_rows, skipped_missing, skipped_every


def load_series(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    idx: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    table_cache: Optional[Dict[Any, Any]] = None,
) -> SeriesData:
    path: Path = cfg["file"]
    if not path.exists():
        raise SystemExit(f"エラー: データファイルが見つかりません: {path}")

    # Fast streaming + numeric cache path for plain (x, y) series
    if _can_stream_series(cfg):
        series_cache_key: Optional[Tuple[Any, ...]] = None
        if table_cache is not None:
            series_cache_key = (
                "series_xy",
                _file_cache_sig(path, cfg.get("delimiter")),
                cfg.get("has_header"),
                cfg.get("row_start"),
                cfg.get("row_end"),
                cfg.get("every"),
                type(cfg.get("x")).__name__,
                cfg.get("x"),
                type(cfg.get("y")).__name__,
                cfg.get("y"),
            )
            hit = table_cache.get(series_cache_key)
            if hit is not None:
                c_xs, c_ys, c_gaps, raw_rows, selected_rows, skipped_missing, skipped_every = hit
                return _build_xy_series_data(
                    cfg, theme, idx, path.name,
                    list(c_xs), list(c_ys), list(c_gaps),
                    raw_rows, selected_rows, skipped_missing, skipped_every,
                )

        xs, ys, gaps, raw_rows, selected_rows, skipped_missing, skipped_every = _load_series_xy_streaming(path, cfg)
        if table_cache is not None and series_cache_key is not None:
            table_cache[series_cache_key] = (xs, ys, gaps, raw_rows, selected_rows, skipped_missing, skipped_every)
        return _build_xy_series_data(
            cfg, theme, idx, path.name,
            xs, ys, gaps,
            raw_rows, selected_rows, skipped_missing, skipped_every,
        )

    # General path (extra error/box/color/size columns or `rows` spec)
    _, raw_rows_with_blocks = _read_table_file(path, cfg.get("delimiter"), table_cache=table_cache)

    explicit_has_header = cfg.get("has_header")
    specs = (
        cfg["x"],
        cfg["y"],
        cfg["x_err"],
        cfg["y_err"],
        cfg.get("x_err_low"),
        cfg.get("x_err_high"),
        cfg.get("y_err_low"),
        cfg.get("y_err_high"),
        cfg.get("box_width_col"),
        cfg.get("color_col"),
        cfg.get("size_col"),
    )
    if explicit_has_header is not None:
        has_header = bool(explicit_has_header)
    elif any(_needs_header_lookup(sp) for sp in specs):
        has_header = True
    else:
        has_header = not _is_numeric_row(raw_rows_with_blocks[0][1])

    if has_header:
        headers: Optional[List[str]] = raw_rows_with_blocks[0][1]
        data_with_blocks = raw_rows_with_blocks[1:]
        num_cols = max((len(headers), *(len(r) for _, r in data_with_blocks))) if data_with_blocks else len(headers)
    else:
        headers = None
        data_with_blocks = raw_rows_with_blocks
        num_cols = max(len(r) for _, r in data_with_blocks)

    if not data_with_blocks:
        raise SystemExit(f"エラー: データ行が存在しません: {path}")

    x_eval = _build_accessor(cfg["x"], "x", headers, num_cols, default_idx0=0, source_name=path.name)
    y_eval = _build_accessor(cfg["y"], "y", headers, num_cols, default_idx0=1, source_name=path.name)
    assert x_eval is not None and y_eval is not None
    x_err_eval = _build_accessor(cfg["x_err"], "x_err", headers, num_cols, default_idx0=None, source_name=path.name)
    y_err_eval = _build_accessor(cfg["y_err"], "y_err", headers, num_cols, default_idx0=None, source_name=path.name)
    x_lo_eval = _build_accessor(cfg.get("x_err_low"), "x_err_low", headers, num_cols, default_idx0=None, source_name=path.name)
    x_hi_eval = _build_accessor(cfg.get("x_err_high"), "x_err_high", headers, num_cols, default_idx0=None, source_name=path.name)
    y_lo_eval = _build_accessor(cfg.get("y_err_low"), "y_err_low", headers, num_cols, default_idx0=None, source_name=path.name)
    y_hi_eval = _build_accessor(cfg.get("y_err_high"), "y_err_high", headers, num_cols, default_idx0=None, source_name=path.name)
    bw_eval = _build_accessor(cfg.get("box_width_col"), "box_width_col", headers, num_cols, default_idx0=None, source_name=path.name)
    sz_eval = _build_accessor(cfg.get("size_col"), "size_col", headers, num_cols, default_idx0=None, source_name=path.name)
    col_getter = (
        _build_color_raw_getter(cfg["color_col"], "color_col", headers, num_cols, path.name)
        if cfg.get("color_col") is not None
        else None
    )
    err_mode = str(cfg.get("err_mode", "delta")).strip().lower()

    indexed_rows = [(i, bid, cells) for i, (bid, cells) in enumerate(data_with_blocks)]
    raw_rows = len(indexed_rows)
    picked, selected_rows, skipped_every = _select_rows(indexed_rows, cfg, path.name)

    xs: List[float] = []
    ys: List[float] = []
    x_errs: List[float] = []
    y_errs: List[float] = []
    x_errs_low: List[float] = []
    x_errs_high: List[float] = []
    y_errs_low: List[float] = []
    y_errs_high: List[float] = []
    box_widths: List[float] = []
    raw_colors: List[Any] = []
    raw_sizes: List[float] = []
    gaps: List[bool] = []
    skipped_missing = 0
    had_gap = False

    for orig_idx, cells, is_new_segment in picked:
        if is_new_segment:
            had_gap = True
        row_vals = [_parse_finite(c) for c in cells]
        xv = x_eval(row_vals, orig_idx)
        yv = y_eval(row_vals, orig_idx)
        if xv is None or yv is None:
            skipped_missing += 1
            had_gap = True
            continue
        xs.append(xv)
        ys.append(yv)
        gaps.append(had_gap and len(xs) > 1)
        had_gap = False

        if x_err_eval is not None:
            ev = x_err_eval(row_vals, orig_idx)
            x_errs.append(abs(ev) if ev is not None else 0.0)
        if y_err_eval is not None:
            ev = y_err_eval(row_vals, orig_idx)
            y_errs.append(abs(ev) if ev is not None else 0.0)
        if x_lo_eval is not None and x_hi_eval is not None:
            el = x_lo_eval(row_vals, orig_idx)
            eh = x_hi_eval(row_vals, orig_idx)
            if err_mode == "bounds":
                lo_v = el if el is not None else xv
                hi_v = eh if eh is not None else xv
                if lo_v > hi_v:
                    lo_v, hi_v = hi_v, lo_v
            else:
                lo_v = xv - (abs(el) if el is not None else 0.0)
                hi_v = xv + (abs(eh) if eh is not None else 0.0)
            x_errs_low.append(lo_v)
            x_errs_high.append(hi_v)
        if y_lo_eval is not None and y_hi_eval is not None:
            el = y_lo_eval(row_vals, orig_idx)
            eh = y_hi_eval(row_vals, orig_idx)
            if err_mode == "bounds":
                lo_v = el if el is not None else yv
                hi_v = eh if eh is not None else yv
                if lo_v > hi_v:
                    lo_v, hi_v = hi_v, lo_v
            else:
                lo_v = yv - (abs(el) if el is not None else 0.0)
                hi_v = yv + (abs(eh) if eh is not None else 0.0)
            y_errs_low.append(lo_v)
            y_errs_high.append(hi_v)
        if bw_eval is not None:
            bv = bw_eval(row_vals, orig_idx)
            box_widths.append(bv if (bv is not None and bv > 0.0) else math.nan)
        if col_getter is not None:
            raw_colors.append(col_getter(cells, row_vals, orig_idx))
        if sz_eval is not None:
            sv = sz_eval(row_vals, orig_idx)
            raw_sizes.append(sv if sv is not None else math.nan)

    if not xs:
        raise SystemExit(f"エラー: 有効なデータ点が0件です（{path.name} / series '{cfg['name']}'）")

    st = _common_style_fields(cfg, theme, idx)

    point_colors: Optional[List[str]] = None
    if col_getter is not None:
        c_stops = _lookup_cmap_stops(cfg.get("color_cmap"), custom_cmaps, bool(cfg.get("color_reverse", False)))
        c_clim = tuple(cfg["color_clim"]) if cfg.get("color_clim") is not None else None
        point_colors, _, _ = resolve_variable_colors(
            raw_colors,
            mode=str(cfg.get("color_mode", "auto")),
            palette=theme["palette"],
            cmap_stops=c_stops,
            clim=c_clim,  # type: ignore[arg-type]
            norm=str(cfg.get("color_norm", "linear")),
            palette_base=int(cfg.get("color_palette_base", 0)),
            fallback_color=st["color"],
        )

    point_sizes_pt: Optional[List[float]] = None
    if sz_eval is not None:
        s_range = tuple(cfg["size_range"]) if cfg.get("size_range") is not None else None
        s_lim = tuple(cfg["size_lim"]) if cfg.get("size_lim") is not None else None
        point_sizes_pt = resolve_variable_sizes(
            raw_sizes,
            mode=str(cfg.get("size_mode", "auto")),
            size_range=s_range,  # type: ignore[arg-type]
            size_lim=s_lim,  # type: ignore[arg-type]
            scale=float(cfg.get("size_scale", 1.0)),
            fallback_pt=st["marker_size_pt"],
        )

    return SeriesData(
        name=cfg["name"],
        label=st["label"],
        label_markup=st["label_markup"],
        source_file=path.name,
        x_axis=str(cfg.get("x_axis", "x")),
        y_axis=str(cfg.get("y_axis", "y")),
        x=xs,
        y=ys,
        x_err=x_errs if x_err_eval is not None else None,
        y_err=y_errs if y_err_eval is not None else None,
        gap_before=gaps,
        raw_rows=raw_rows,
        selected_rows=selected_rows,
        skipped_missing_or_nan=skipped_missing,
        skipped_every=skipped_every,
        row_spec=cfg.get("rows"),
        style=cfg["style"],
        linestyle=cfg["linestyle"],
        marker=st["marker"],
        color=st["color"],
        line_width_pt=st["line_width_pt"],
        marker_size_pt=st["marker_size_pt"],
        marker_stroke_pt=st["marker_stroke_pt"],
        error_bar_width_pt=st["error_bar_width_pt"],
        error_cap_mm=st["error_cap_mm"],
        is_function=False,
        x_err_low=x_errs_low if (x_lo_eval is not None and x_hi_eval is not None) else None,
        x_err_high=x_errs_high if (x_lo_eval is not None and x_hi_eval is not None) else None,
        y_err_low=y_errs_low if (y_lo_eval is not None and y_hi_eval is not None) else None,
        y_err_high=y_errs_high if (y_lo_eval is not None and y_hi_eval is not None) else None,
        marker_every=cfg.get("marker_every"),
        marker_count=cfg.get("marker_count"),
        marker_offset=int(cfg.get("marker_offset", 0)),
        box_widths=box_widths if bw_eval is not None else None,
        box_baseline=float(cfg.get("box_baseline", 0.0)),
        box_width=float(cfg["box_width"]) if cfg.get("box_width") is not None else None,
        box_width_rel=float(cfg.get("box_width_rel", 0.8)),
        fill_alpha=float(cfg.get("fill_alpha", 0.85)),
        box_border=bool(cfg.get("box_border", True)),
        box_border_color=cfg.get("box_border_color"),
        hatch=str(cfg.get("hatch", "none")),
        hatch_spacing_mm=float(cfg.get("hatch_spacing_mm", 1.8)),
        point_colors=point_colors,
        point_sizes_pt=point_sizes_pt,
    )


def load_function_series(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    idx: int,
    x_range: Tuple[float, float],
    x_scale: str = "linear",
) -> SeriesData:
    expr = str(cfg["func"]).strip()
    func_eval = compile_func_expr(expr)
    x_lo, x_hi = float(x_range[0]), float(x_range[1])
    if x_lo >= x_hi:
        raise SystemExit(f"エラー: 関数 '{cfg['name']}' の x_range は [最小 < 最大] で指定してください。")

    samples = int(cfg.get("samples") or 400)
    if samples < 2:
        raise SystemExit(f"エラー: 関数 '{cfg['name']}' の samples は 2 以上で指定してください。")

    sampling = str(cfg.get("sampling") or "auto")
    if sampling == "auto":
        sampling = "log" if x_scale == "log" else "linear"

    if sampling == "log":
        if x_lo <= 0.0 or x_hi <= 0.0:
            raise SystemExit(
                f"エラー: 関数 '{cfg['name']}' を対数サンプリングするには x_range が正の値である必要があります（指定: [{x_lo:g}, {x_hi:g}]）。"
            )
        t0, t1 = math.log10(x_lo), math.log10(x_hi)
        sample_xs = [10.0 ** (t0 + (t1 - t0) * i / (samples - 1)) for i in range(samples)]
    else:
        sample_xs = [x_lo + (x_hi - x_lo) * i / (samples - 1) for i in range(samples)]

    xs: List[float] = []
    ys: List[float] = []
    gaps: List[bool] = []
    skipped = 0
    had_gap = False
    for xv in sample_xs:
        yv = func_eval(xv)
        if yv is None:
            skipped += 1
            had_gap = True
            continue
        xs.append(xv)
        ys.append(yv)
        gaps.append(had_gap and len(xs) > 1)
        had_gap = False

    if not xs:
        raise SystemExit(f"エラー: 関数 '{expr}'（series '{cfg['name']}'）が指定範囲で有効な値を返しませんでした。")

    st = _common_style_fields(cfg, theme, idx)
    return SeriesData(
        name=cfg["name"],
        label=st["label"],
        label_markup=st["label_markup"],
        source_file=expr,
        x_axis=str(cfg.get("x_axis", "x")),
        y_axis=str(cfg.get("y_axis", "y")),
        x=xs,
        y=ys,
        x_err=None,
        y_err=None,
        gap_before=gaps,
        raw_rows=samples,
        selected_rows=samples,
        skipped_missing_or_nan=skipped,
        skipped_every=0,
        row_spec=None,
        style=cfg["style"],
        linestyle=cfg["linestyle"],
        marker=st["marker"],
        color=st["color"],
        line_width_pt=st["line_width_pt"],
        marker_size_pt=st["marker_size_pt"],
        marker_stroke_pt=st["marker_stroke_pt"],
        error_bar_width_pt=st["error_bar_width_pt"],
        error_cap_mm=st["error_cap_mm"],
        is_function=True,
        marker_every=cfg.get("marker_every"),
        marker_count=cfg.get("marker_count"),
        marker_offset=int(cfg.get("marker_offset", 0)),
        box_baseline=float(cfg.get("box_baseline", 0.0)),
        box_width=float(cfg["box_width"]) if cfg.get("box_width") is not None else None,
        box_width_rel=float(cfg.get("box_width_rel", 0.8)),
        fill_alpha=float(cfg.get("fill_alpha", 0.85)),
        box_border=bool(cfg.get("box_border", True)),
        box_border_color=cfg.get("box_border_color"),
        hatch=str(cfg.get("hatch", "none")),
        hatch_spacing_mm=float(cfg.get("hatch_spacing_mm", 1.8)),
    )


def _resolve_series_ref(ref: Any, series_list: List[SeriesData]) -> SeriesData:
    if isinstance(ref, int):
        if 0 <= ref < len(series_list):
            return series_list[ref]
        raise SystemExit(f"エラー: fill が参照する系列インデックス {ref} が範囲外です。")
    name = str(ref)
    for s in series_list:
        if s.name == name:
            return s
    available = [s.name for s in series_list]
    raise SystemExit(f"エラー: fill が参照する系列名 '{name}' が見つかりません（利用可能: {available}）")


def _sort_and_dedup(xs: List[float], ys: List[float]) -> Tuple[List[float], List[float]]:
    pairs = sorted(zip(xs, ys), key=lambda p: p[0])
    out_x: List[float] = []
    out_y: List[float] = []
    i = 0
    n = len(pairs)
    while i < n:
        cx = pairs[i][0]
        acc = pairs[i][1]
        cnt = 1
        j = i + 1
        while j < n and abs(pairs[j][0] - cx) <= 1e-12 * max(1.0, abs(cx)):
            acc += pairs[j][1]
            cnt += 1
            j += 1
        out_x.append(cx)
        out_y.append(acc / cnt)
        i = j
    return out_x, out_y


def _interp_linear(xs: List[float], ys: List[float], target_x: float) -> float:
    if target_x <= xs[0]:
        return ys[0]
    if target_x >= xs[-1]:
        return ys[-1]
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= target_x:
            lo = mid
        else:
            hi = mid
    dx = xs[hi] - xs[lo]
    if dx == 0.0:
        return ys[lo]
    t = (target_x - xs[lo]) / dx
    return ys[lo] + t * (ys[hi] - ys[lo])


def _series_transformed_xy(
    s: SeriesData,
    x_ax: Optional[AxisSpec],
    y_ax: Optional[AxisSpec],
) -> Tuple[List[float], List[float]]:
    txs: List[float] = []
    tys: List[float] = []
    for xv, yv in zip(s.x, s.y):
        if x_ax is not None and not x_ax.in_domain(xv):
            continue
        if y_ax is not None and not y_ax.in_domain(yv):
            continue
        txs.append(x_ax.transform(xv) if x_ax is not None else xv)
        tys.append(y_ax.transform(yv) if y_ax is not None else yv)
    return txs, tys


def build_fill_polygon(
    fill_cfg: Dict[str, Any],
    series_list: List[SeriesData],
    x_axes: Optional[Dict[str, AxisSpec]] = None,
    y_axes: Optional[Dict[str, AxisSpec]] = None,
) -> Tuple[Optional[List[Tuple[float, float]]], str, str, str, float, Optional[Tuple[str, str]]]:
    sa = _resolve_series_ref(fill_cfg["series_a"], series_list)
    xa_name = sa.x_axis
    ya_name = sa.y_axis
    x_ax = x_axes.get(xa_name) if x_axes is not None else None
    y_ax = y_axes.get(ya_name) if y_axes is not None else None

    color = str(fill_cfg["color"]) if fill_cfg["color"] else sa.color
    alpha = float(fill_cfg["alpha"])
    ftype = fill_cfg["type"]

    if ftype in ("to_zero", "to_value"):
        note: Optional[Tuple[str, str]] = None
        if ftype == "to_zero":
            if y_ax is not None and y_ax.scale == "log":
                t_base = y_ax.t_lo
                note = (
                    "INFO",
                    f"fill（{sa.name}）: 対数軸（{ya_name}）のため to_zero の基準を下端 {y_ax.lo:g} に設定しました。",
                )
            else:
                t_base = 0.0
        else:
            baseline = float(fill_cfg["baseline"])
            if y_ax is not None and not y_ax.in_domain(baseline):
                return (
                    None,
                    xa_name,
                    ya_name,
                    color,
                    alpha,
                    ("WARN", f"fill（{sa.name}）: 対数軸（{ya_name}）で baseline={baseline:g} が非正値のためスキップしました。"),
                )
            t_base = y_ax.transform(baseline) if y_ax is not None else baseline

        txs, tys = _series_transformed_xy(sa, x_ax, y_ax)
        if len(txs) < 2:
            return (
                None,
                xa_name,
                ya_name,
                color,
                alpha,
                ("WARN", f"fill（{sa.name}）の有効点数が2点未満のため塗りつぶしをスキップしました。"),
            )
        poly = [(tx, ty) for tx, ty in zip(txs, tys)]
        poly.extend((tx, t_base) for tx in reversed(txs))
        return poly, xa_name, ya_name, color, alpha, note

    sb = _resolve_series_ref(fill_cfg["series_b"], series_list)
    if sa.x_axis != sb.x_axis or sa.y_axis != sb.y_axis:
        return (
            None,
            xa_name,
            ya_name,
            color,
            alpha,
            ("WARN", f"fill（{sa.name} と {sb.name}）の割り当て軸が異なるためスキップしました。"),
        )

    ax_raw, ay_raw = _series_transformed_xy(sa, x_ax, y_ax)
    bx_raw, by_raw = _series_transformed_xy(sb, x_ax, y_ax)
    ax, ay = _sort_and_dedup(ax_raw, ay_raw)
    bx, by = _sort_and_dedup(bx_raw, by_raw)
    if len(ax) < 2 or len(bx) < 2:
        return (
            None,
            xa_name,
            ya_name,
            color,
            alpha,
            ("WARN", "fill（between）の有効系列点数が2点未満のためスキップしました。"),
        )

    x_lo = max(ax[0], bx[0])
    x_hi = min(ax[-1], bx[-1])
    if x_lo >= x_hi:
        return (
            None,
            xa_name,
            ya_name,
            color,
            alpha,
            ("WARN", f"fill（{sa.name} と {sb.name}）のx範囲が重なっていないためスキップしました。"),
        )

    tol = 1e-12 * max(1.0, abs(x_lo), abs(x_hi))
    raw_grid = sorted([x for x in ax + bx if x_lo - tol <= x <= x_hi + tol] + [x_lo, x_hi])
    common_x: List[float] = []
    for xv in raw_grid:
        if not common_x or abs(xv - common_x[-1]) > tol:
            common_x.append(xv)

    if len(common_x) < 2:
        return (
            None,
            xa_name,
            ya_name,
            color,
            alpha,
            ("WARN", "fill（between）の共通xグリッドが2点未満のためスキップしました。"),
        )

    upper = [(xv, _interp_linear(ax, ay, xv)) for xv in common_x]
    lower = [(xv, _interp_linear(bx, by, xv)) for xv in reversed(common_x)]
    return upper + lower, xa_name, ya_name, color, alpha, None


def clip_line_unit(
    x1: float, y1: float, x2: float, y2: float
) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    dx = x2 - x1
    dy = y2 - y1
    p = (-dx, dx, -dy, dy)
    q = (x1, 1.0 - x1, y1, 1.0 - y1)
    t0, t1 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if pi == 0.0:
            if qi < 0.0:
                return None
        else:
            r = qi / pi
            if pi < 0.0:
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
        (max(0.0, min(1.0, x1 + t0 * dx)), max(0.0, min(1.0, y1 + t0 * dy))),
        (max(0.0, min(1.0, x1 + t1 * dx)), max(0.0, min(1.0, y1 + t1 * dy))),
    )


def clip_polygon_unit(pts: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    if len(pts) < 3:
        return []

    def _clip_edge(poly: List[Tuple[float, float]], edge: int) -> List[Tuple[float, float]]:
        if not poly:
            return []
        out: List[Tuple[float, float]] = []

        def _inside(p: Tuple[float, float]) -> bool:
            if edge == 0:
                return p[0] >= 0.0
            if edge == 1:
                return p[0] <= 1.0
            if edge == 2:
                return p[1] >= 0.0
            return p[1] <= 1.0

        def _intersect(a: Tuple[float, float], b: Tuple[float, float]) -> Tuple[float, float]:
            x1, y1 = a
            x2, y2 = b
            if edge in (0, 1):
                bound = 0.0 if edge == 0 else 1.0
                dx = x2 - x1
                t = 0.0 if abs(dx) < 1e-15 else (bound - x1) / dx
                return (bound, y1 + t * (y2 - y1))
            bound = 0.0 if edge == 2 else 1.0
            dy = y2 - y1
            t = 0.0 if abs(dy) < 1e-15 else (bound - y1) / dy
            return (x1 + t * (x2 - x1), bound)

        prev = poly[-1]
        prev_in = _inside(prev)
        for curr in poly:
            curr_in = _inside(curr)
            if curr_in:
                if not prev_in:
                    out.append(_intersect(prev, curr))
                out.append(curr)
            elif prev_in:
                out.append(_intersect(prev, curr))
            prev = curr
            prev_in = curr_in
        return out

    result = list(pts)
    for e in range(4):
        result = _clip_edge(result, e)
        if len(result) < 3:
            return []
    return [(max(0.0, min(1.0, p[0])), max(0.0, min(1.0, p[1]))) for p in result]


@dataclass
class VectorData:
    name: str
    label: str
    label_markup: str
    source_file: str
    x_axis: str
    y_axis: str
    x: List[float]
    y: List[float]
    u: List[float]
    v: List[float]
    raw_rows: int
    selected_rows: int
    skipped_missing_or_nan: int
    skipped_every: int
    row_spec: Optional[str]
    color: str
    line_width_pt: float
    scale: Optional[float]
    head_size_mm: float
    head_angle_deg: float
    anchor: str
    ref_value: Optional[float]
    ref_label: str
    ref_unit: str
    max_len_mm: Optional[float]
    point_colors: Optional[List[str]] = None


def load_vector(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    idx: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    table_cache: Optional[Dict[Any, Any]] = None,
) -> VectorData:
    path: Path = cfg["file"]
    if not path.exists():
        raise SystemExit(f"エラー: ベクトル場ファイルが見つかりません: {path}")

    _, raw_rows_with_blocks = _read_table_file(path, cfg.get("delimiter"), table_cache=table_cache)
    explicit_has_header = cfg.get("has_header")
    specs = (cfg["x"], cfg["y"], cfg["u"], cfg["v"], cfg.get("color_col"))
    if explicit_has_header is not None:
        has_header = bool(explicit_has_header)
    elif any(_needs_header_lookup(sp) for sp in specs):
        has_header = True
    else:
        has_header = not _is_numeric_row(raw_rows_with_blocks[0][1])

    if has_header:
        headers: Optional[List[str]] = raw_rows_with_blocks[0][1]
        data_with_blocks = raw_rows_with_blocks[1:]
        num_cols = max((len(headers), *(len(r) for _, r in data_with_blocks))) if data_with_blocks else len(headers)
    else:
        headers = None
        data_with_blocks = raw_rows_with_blocks
        num_cols = max(len(r) for _, r in data_with_blocks)

    if not data_with_blocks:
        raise SystemExit(f"エラー: データ行が存在しません: {path}")

    x_eval = _build_accessor(cfg["x"], "x", headers, num_cols, default_idx0=0, source_name=path.name)
    y_eval = _build_accessor(cfg["y"], "y", headers, num_cols, default_idx0=1, source_name=path.name)
    u_eval = _build_accessor(cfg["u"], "u", headers, num_cols, default_idx0=2, source_name=path.name)
    v_eval = _build_accessor(cfg["v"], "v", headers, num_cols, default_idx0=3, source_name=path.name)
    assert x_eval is not None and y_eval is not None and u_eval is not None and v_eval is not None
    col_getter = (
        _build_color_raw_getter(cfg["color_col"], "color_col", headers, num_cols, path.name)
        if cfg.get("color_col") is not None
        else None
    )

    indexed_rows = [(i, bid, cells) for i, (bid, cells) in enumerate(data_with_blocks)]
    raw_rows = len(indexed_rows)
    picked, selected_rows, skipped_every = _select_rows(indexed_rows, cfg, path.name)

    xs: List[float] = []
    ys: List[float] = []
    us: List[float] = []
    vs: List[float] = []
    raw_colors: List[Any] = []
    skipped_missing = 0

    for orig_idx, cells, _ in picked:
        row_vals = [_parse_finite(c) for c in cells]
        xv = x_eval(row_vals, orig_idx)
        yv = y_eval(row_vals, orig_idx)
        uv = u_eval(row_vals, orig_idx)
        vv = v_eval(row_vals, orig_idx)
        if xv is None or yv is None or uv is None or vv is None:
            skipped_missing += 1
            continue
        xs.append(xv)
        ys.append(yv)
        us.append(uv)
        vs.append(vv)
        if col_getter is not None:
            raw_colors.append(col_getter(cells, row_vals, orig_idx))

    if not xs:
        raise SystemExit(f"エラー: 有効なベクトル点が0件です（{path.name} / vector '{cfg['name']}'）")

    color = str(cfg["color"]) if cfg["color"] else str(theme["frame_color"])
    point_colors: Optional[List[str]] = None
    if col_getter is not None:
        c_stops = _lookup_cmap_stops(cfg.get("color_cmap"), custom_cmaps, bool(cfg.get("color_reverse", False)))
        c_clim = tuple(cfg["color_clim"]) if cfg.get("color_clim") is not None else None
        point_colors, _, _ = resolve_variable_colors(
            raw_colors,
            mode=str(cfg.get("color_mode", "auto")),
            palette=theme["palette"],
            cmap_stops=c_stops,
            clim=c_clim,  # type: ignore[arg-type]
            norm=str(cfg.get("color_norm", "linear")),
            palette_base=int(cfg.get("color_palette_base", 0)),
            fallback_color=color,
        )

    lw = float(cfg["line_width_pt"]) if cfg["line_width_pt"] is not None else float(theme["vector_line_width_pt"])
    head_mm = float(cfg["head_size_mm"]) if cfg["head_size_mm"] is not None else float(theme["vector_head_mm"])
    head_ang = float(cfg["head_angle_deg"]) if cfg["head_angle_deg"] is not None else float(theme["vector_head_angle_deg"])
    raw_label = str(cfg.get("label", ""))
    math_mode = str(theme.get("math_mode", "latex"))

    return VectorData(
        name=str(cfg["name"]),
        label=raw_label,
        label_markup=convert_text_with_math(raw_label, math_mode=math_mode),
        source_file=path.name,
        x_axis=str(cfg.get("x_axis", "x")),
        y_axis=str(cfg.get("y_axis", "y")),
        x=xs,
        y=ys,
        u=us,
        v=vs,
        raw_rows=raw_rows,
        selected_rows=selected_rows,
        skipped_missing_or_nan=skipped_missing,
        skipped_every=skipped_every,
        row_spec=cfg.get("rows"),
        color=color,
        line_width_pt=lw,
        scale=float(cfg["scale"]) if cfg.get("scale") is not None else None,
        head_size_mm=head_mm,
        head_angle_deg=head_ang,
        anchor=str(cfg.get("anchor", "tail")),
        ref_value=float(cfg["ref_value"]) if cfg.get("ref_value") is not None else None,
        ref_label=str(cfg.get("ref_label", "")),
        ref_unit=str(cfg.get("ref_unit", "")),
        max_len_mm=float(cfg["max_len_mm"]) if cfg.get("max_len_mm") is not None else None,
        point_colors=point_colors,
    )
