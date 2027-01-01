from __future__ import annotations

import ast
import math
import operator
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

_NAMED_COLORS: Dict[str, str] = {
    "black": "#000000",
    "white": "#FFFFFF",
    "red": "#FF0000",
    "green": "#008000",
    "blue": "#0000FF",
    "yellow": "#FFFF00",
    "cyan": "#00FFFF",
    "magenta": "#FF00FF",
    "orange": "#FFA500",
    "purple": "#800080",
    "brown": "#A52A2A",
    "gray": "#808080",
    "grey": "#808080",
    "dark-gray": "#4D4D4D",
    "dark-grey": "#4D4D4D",
    "light-gray": "#C0C0C0",
    "light-grey": "#C0C0C0",
    "dark-red": "#8B0000",
    "dark-green": "#006400",
    "dark-blue": "#00008B",
    "navy": "#000080",
    "web-green": "#00C000",
    "web-blue": "#0080FF",
    "steelblue": "#4682B4",
    "royalblue": "#4169E1",
}

_SYMBOL_LATEX_MAP: Dict[str, str] = {
    "a": r"\alpha", "b": r"\beta", "g": r"\gamma", "G": r"\Gamma",
    "d": r"\delta", "D": r"\Delta", "e": r"\epsilon", "z": r"\zeta",
    "h": r"\eta", "q": r"\theta", "Q": r"\Theta", "i": r"\iota",
    "k": r"\kappa", "l": r"\lambda", "L": r"\Lambda", "m": r"\mu",
    "n": r"\nu", "x": r"\xi", "X": r"\Xi", "p": r"\pi", "P": r"\Pi",
    "r": r"\rho", "s": r"\sigma", "S": r"\Sigma", "t": r"\tau",
    "u": r"\upsilon", "U": r"\Upsilon", "f": r"\phi", "F": r"\Phi",
    "c": r"\chi", "y": r"\psi", "Y": r"\Psi", "w": r"\omega", "W": r"\Omega",
    "~": r"\sim",
}

# pdfcairo / cairolatex / epslatex 系の代表 pointtype 対応
_PT_MAP: Dict[int, Tuple[str, Optional[str]]] = {
    0: ("circle", "dot -> 小さめの circle に代替"),
    1: ("plus", None),
    2: ("cross", None),
    3: ("cross", "pt 3 (*) -> cross に代替"),
    4: ("square-open", None),
    5: ("square", None),
    6: ("circle-open", None),
    7: ("circle", None),
    8: ("triangle-open", None),
    9: ("triangle", None),
    10: ("triangle-down-open", None),
    11: ("triangle-down", None),
    12: ("diamond-open", None),
    13: ("diamond", None),
    14: ("diamond-open", "pt 14 (五角形白抜き) -> diamond-open に代替"),
    15: ("diamond", "pt 15 (五角形塗り) -> diamond に代替"),
}

_SIZE_CMDS_RE = re.compile(
    r"\\(?:tiny|scriptsize|footnotesize|small|normalsize|large|Large|LARGE|huge|Huge|displaystyle|textstyle)\b\s*"
)
_TEXTCOLOR_RE = re.compile(r"\\textcolor\{([^}]+)\}\{([^{}]*)\}")
_TEXTBF_RE = re.compile(r"\\textbf\{([^{}]*)\}")
_TEXTSF_RE = re.compile(r"\\textsf\{([^{}]*)\}")
_TEXTRM_IN_MATH_RE = re.compile(r"\\textrm\{([0-9.]+)\}")
_TEXTRM_RE = re.compile(r"\\textrm\{([^{}]*)\}")
_SI_MICRO_RE = re.compile(r"\\SI\{\}\{\\micro\s*([A-Za-z]+)\}")
_SI_EMPTY_RE = re.compile(r"\\SI\{\}\{([^}]*)\}")
_SYMBOL_ENH_RE = re.compile(r"\{/Symbol\s+([A-Za-z~])\}")
_COLUMN_FN_RE = re.compile(r"\bcolumn\s*\(\s*([1-9]\d*)\s*\)", re.IGNORECASE)
_RANGE_ATTACHED_RE = re.compile(r"^(xrange|yrange|x2range|y2range|cbrange)\s*(\[.*)$", re.IGNORECASE)
_IDENT_FUNC_RE = re.compile(r"^([A-Za-z_]\w*)\s*\(\s*([A-Za-z_]\w*)\s*\)\s*=\s*(.+)$")
_VAR_ASSIGN_RE = re.compile(r"^([A-Za-z_]\w*)\s*=\s*(.+)$")
_IF_NOT_EXISTS_RE = re.compile(
    r'^if\s*\(\s*!\s*exists\s*\(\s*["\']([^"\']+)["\']\s*\)\s*\)\s*(.+)$',
    re.IGNORECASE,
)
_UNIT_TAIL_RE = re.compile(r"^(.*?)\s*\[\s*([^\]]+)\s*\]\s*$")
_NUM_UNIT_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*(cm|mm|in|pt)?$", re.IGNORECASE)
_RGB_RE = re.compile(r"(?:lc|linecolor)\s+(?:rgb\s+)?(['\"][^'\"]+['\"]|#[0-9A-Fa-f]{3,8}|[A-Za-z\-]+)", re.IGNORECASE)
_FC_RGB_RE = re.compile(r"(?:fc|fillcolor)\s+(?:rgb\s+)?(['\"][^'\"]+['\"]|#[0-9A-Fa-f]{3,8}|[A-Za-z\-]+)", re.IGNORECASE)
_DT_TAIL_RE = re.compile(r"\b(?:dt|dashtype)\s*(\([^)]*\)|'[^']*'|\"[^\"]*\"|\S+)", re.IGNORECASE)
_LW_SCALE_PT = 0.5
_PS_SCALE_PT = 3.6
_DT_SCALE_PT = 0.5

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}

_DATA_ONLY_DEF_KEYS = frozenset({"file", "delimiter", "x", "y", "x_err", "y_err", "rows"})
_ALL_EQUAL_ONLY_KEYS = frozenset({
    "x_axis", "y_axis", "linestyle", "marker", "color", "rows", "x_err", "y_err",
    "marker_every", "marker_count", "box_width", "fill_alpha",
})
_DEFAULT_KEY_ORDER = (
    "file",
    "delimiter",
    "x",
    "y",
    "x_err",
    "y_err",
    "rows",
    "x_axis",
    "y_axis",
    "style",
    "linestyle",
    "marker",
    "marker_every",
    "marker_count",
    "box_width",
    "fill_alpha",
    "color",
    "lw",
    "marker_size_pt",
)
_SERIES_BUILTIN_DEFAULTS: Dict[str, Any] = {
    "x_axis": "x",
    "y_axis": "y",
    "style": "lines",
    "linestyle": "solid",
}


@dataclass
class LineStyle:
    color: Optional[str] = None
    lw: Optional[float] = None
    ps: Optional[float] = None
    pt: Optional[int] = None
    dt: Optional[Any] = None


@dataclass
class AxisState:
    label: str = ""
    unit: str = ""
    scale: str = "linear"
    lim: Optional[List[float]] = None
    lim_todo: Optional[str] = None
    tick_step: Optional[float] = None
    tick_values: Optional[List[float]] = None
    tick_labels: Optional[List[str]] = None
    tick_todo: Optional[str] = None
    minor_ticks: Union[bool, int] = True
    grid: str = "none"
    log_format: str = "power"
    zero_line: Any = False
    enabled: bool = False


@dataclass
class PanelState:
    index: int
    margins: Tuple[float, float, float, float]  # (l, r, t, b) screen 0..1
    width_mm: float
    height_mm: Optional[float]
    aspect_ratio: Optional[float]
    axes: Dict[str, AxisState]
    legend: Dict[str, Any]
    isotropic: bool = False
    border: Optional[int] = None
    has_sub_placement: bool = False
    series_items: List[Dict[str, Any]] = field(default_factory=list)
    colormap_items: List[Dict[str, Any]] = field(default_factory=list)
    vector_items: List[Dict[str, Any]] = field(default_factory=list)
    annotations: List[Dict[str, Any]] = field(default_factory=list)
    insets: List[Dict[str, Any]] = field(default_factory=list)
    todos: List[str] = field(default_factory=list)
    palette: List[str] = field(default_factory=list)
    custom_cmaps: Dict[str, List[Tuple[float, str]]] = field(default_factory=dict)
    font_family: str = "serif"
    font_body: Optional[str] = None
    font_size_note: Optional[str] = None
    output_path: Optional[str] = None
    delimiter: Optional[str] = None
    default_ps: float = 1.0
    title: str = ""


def _strip_comment(line: str) -> str:
    in_quote: Optional[str] = None
    esc = False
    for i, ch in enumerate(line):
        if in_quote == '"':
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_quote = None
        elif in_quote == "'":
            if ch == "'":
                if i + 1 < len(line) and line[i + 1] == "'":
                    continue
                in_quote = None
        else:
            if ch in ('"', "'"):
                in_quote = ch
            elif ch == "#":
                return line[:i]
    return line


def _join_logical_lines(raw_text: str) -> List[str]:
    logical: List[str] = []
    buf = ""
    for raw_line in raw_text.splitlines():
        no_comment = _strip_comment(raw_line)
        stripped_r = no_comment.rstrip()
        if stripped_r.endswith("\\"):
            buf += stripped_r[:-1] + " "
        else:
            buf += stripped_r
            cmd = buf.strip()
            if cmd:
                logical.append(cmd)
            buf = ""
    if buf.strip():
        logical.append(buf.strip())
    return logical


def _split_top_level(text: str, sep: str) -> List[str]:
    parts: List[str] = []
    in_quote: Optional[str] = None
    esc = False
    depth = 0
    start = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if in_quote == '"':
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_quote = None
        elif in_quote == "'":
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                in_quote = None
        else:
            if ch in ('"', "'"):
                in_quote = ch
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth = max(0, depth - 1)
            elif ch == sep and depth == 0:
                parts.append(text[start:i].strip())
                start = i + 1
        i += 1
    parts.append(text[start:].strip())
    return parts


def _read_quoted(text: str, pos: int) -> Tuple[str, int]:
    q = text[pos]
    i = pos + 1
    out: List[str] = []
    if q == '"':
        while i < len(text):
            ch = text[i]
            if ch == "\\" and i + 1 < len(text):
                nxt = text[i + 1]
                if nxt == "n":
                    out.append("\n")
                elif nxt == "t":
                    out.append("\t")
                elif nxt == '"':
                    out.append('"')
                elif nxt == "\\":
                    out.append("\\")
                else:
                    out.append("\\" + nxt)
                i += 2
            elif ch == '"':
                return "".join(out), i + 1
            else:
                out.append(ch)
                i += 1
        return "".join(out), i
    while i < len(text):
        if text[i] == "'":
            if i + 1 < len(text) and text[i + 1] == "'":
                out.append("'")
                i += 2
            else:
                return "".join(out), i + 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out), i


def _tokenize_gp(text: str) -> List[str]:
    """引用符・丸括弧塊・コンマ・文字列連結 '.' を保ちながら gnuplot の句をトークン化する。"""
    tokens: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        ch = text[i]
        if ch in ('"', "'"):
            _, end = _read_quoted(text, i)
            tokens.append(text[i:end])
            i = end
        elif ch == ",":
            tokens.append(",")
            i += 1
        elif ch == ".":
            if i + 1 < n and text[i + 1].isdigit():
                j = i + 1
                while j < n and (text[j].isdigit() or text[j] in "eE+-"):
                    if text[j] in "+-" and text[j - 1] not in "eE":
                        break
                    j += 1
                tokens.append(text[i:j])
                i = j
            else:
                tokens.append(".")
                i += 1
        elif ch == "(":
            depth = 1
            j = i + 1
            in_q: Optional[str] = None
            esc = False
            while j < n and depth > 0:
                c = text[j]
                if in_q == '"':
                    if esc:
                        esc = False
                    elif c == "\\":
                        esc = True
                    elif c == '"':
                        in_q = None
                elif in_q == "'":
                    if c == "'":
                        if j + 1 < n and text[j + 1] == "'":
                            j += 2
                            continue
                        in_q = None
                else:
                    if c in ('"', "'"):
                        in_q = c
                    elif c == "(":
                        depth += 1
                    elif c == ")":
                        depth -= 1
                j += 1
            tokens.append(text[i:j])
            i = j
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in (",", "(", '"', "'"):
                if text[j] == ".":
                    m_num = re.search(r"(?:^|[^A-Za-z0-9_])([0-9]+)$", text[i:j])
                    nxt_ch = text[j + 1] if j + 1 < n else ""
                    is_decimal_dot = bool(m_num) and (
                        nxt_ch.isdigit()
                        or (nxt_ch in ("e", "E") and j + 2 < n and (text[j + 2].isdigit() or text[j + 2] in "+-"))
                        or not nxt_ch
                        or nxt_ch in " \t,):"
                    )
                    if is_decimal_dot:
                        j += 1
                        continue
                    break
                j += 1
            if j == i:
                tokens.append(text[i])
                i += 1
            else:
                tokens.append(text[i:j])
                i = j
    return tokens


def _normalize_color(raw: str) -> Optional[str]:
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = _read_quoted(s, 0)[0].strip()
    if re.match(r"^#[0-9A-Fa-f]{3}$", s):
        return "#" + "".join(c * 2 for c in s[1:]).upper()
    if re.match(r"^#[0-9A-Fa-f]{6}$", s):
        return s.upper()
    if re.match(r"^#[0-9A-Fa-f]{8}$", s):
        return s.upper()
    return _NAMED_COLORS.get(s.lower())


def _eval_num_expr(expr: str, num_vars: Dict[str, float]) -> Optional[float]:
    s = expr.strip().replace("^", "**")
    if not s:
        return None
    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError:
        return None

    def _ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id == "pi":
                return math.pi
            if node.id in num_vars:
                return num_vars[node.id]
            raise ValueError("unknown")
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            return _BIN_OPS[type(node.op)](_ev(node.left), _ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](_ev(node.operand))
        raise ValueError("unsupported")

    try:
        val = _ev(tree)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    return val if math.isfinite(val) else None


def _eval_str_expr(expr: str, str_vars: Dict[str, str], num_vars: Dict[str, float]) -> Optional[str]:
    s = expr.strip()
    if not s:
        return None
    if s.lower().startswith("sprintf(") and s.endswith(")"):
        inner = s[8:-1]
        args = _split_top_level(inner, ",")
        if not args:
            return None
        fmt = _eval_str_expr(args[0], str_vars, num_vars)
        if fmt is None:
            return None
        fargs: List[Any] = []
        for a in args[1:]:
            sv = _eval_str_expr(a, str_vars, num_vars)
            if sv is not None:
                fargs.append(sv)
            else:
                nv = _eval_num_expr(a, num_vars)
                if nv is not None:
                    fargs.append(nv)
                else:
                    return None
        try:
            return fmt % tuple(fargs) if fargs else fmt
        except (TypeError, ValueError):
            return fmt
    if "." in s:
        parts = _split_str_concat(s)
        if len(parts) > 1:
            joined: List[str] = []
            for p in parts:
                val = _eval_str_expr(p, str_vars, num_vars)
                if val is None:
                    return None
                joined.append(val)
            return "".join(joined)
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return _read_quoted(s, 0)[0]
    if s in str_vars:
        return str_vars[s]
    return None


def _split_str_concat(text: str) -> List[str]:
    parts: List[str] = []
    in_quote: Optional[str] = None
    esc = False
    depth = 0
    start = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if in_quote == '"':
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_quote = None
        elif in_quote == "'":
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                in_quote = None
        else:
            if ch in ('"', "'"):
                in_quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "." and depth == 0:
                prev_ch = text[i - 1] if i > 0 else ""
                next_ch = text[i + 1] if i + 1 < len(text) else ""
                if not (prev_ch.isdigit() and next_ch.isdigit()) and not (prev_ch in (" ", "\t", "") and next_ch.isdigit()):
                    parts.append(text[start:i].strip())
                    start = i + 1
        i += 1
    parts.append(text[start:].strip())
    return parts


def _convert_enhanced_symbols(text: str) -> Tuple[str, bool]:
    changed = False
    if "{/Symbol" not in text:
        return text, False
    out: List[str] = []
    in_math = False
    pos = 0
    for m in _SYMBOL_ENH_RE.finditer(text):
        chunk = text[pos : m.start()]
        out.append(chunk)
        in_math ^= (chunk.count("$") - chunk.count(r"\$")) % 2 == 1
        key = m.group(1)
        cmd = _SYMBOL_LATEX_MAP.get(key)
        if cmd:
            out.append(cmd if in_math else f"${cmd}$")
            changed = True
        else:
            out.append(m.group(0))
        pos = m.end()
    out.append(text[pos:])
    return "".join(out), changed


def _clean_latex_text(raw: str) -> Tuple[str, Optional[str], List[str]]:
    notes: List[str] = []
    s = raw.strip()
    color_found: Optional[str] = None

    if len(s) >= 2 and s[0] == "{" and s[-1] == "}":
        depth = 0
        wraps_all = True
        for i, ch in enumerate(s):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0 and i < len(s) - 1:
                    wraps_all = False
                    break
        if wraps_all:
            s = s[1:-1].strip()

    s = _SIZE_CMDS_RE.sub("", s)
    if "\\SI{" in s:
        s = _SI_MICRO_RE.sub(r"\\mu\\mathrm{\1}", s)
        s = _SI_EMPTY_RE.sub(r"\\mathrm{\1}", s)
        notes.append("\\SI{...} を近似変換しました（必要なら表記を確認してください）")

    m_tc = _TEXTCOLOR_RE.fullmatch(s.strip())
    if m_tc:
        color_found = _normalize_color(m_tc.group(1))
        s = m_tc.group(2)
    else:
        while _TEXTCOLOR_RE.search(s):
            s = _TEXTCOLOR_RE.sub(r"\2", s)
            notes.append("\\textcolor{...} をプレーン文字化しました")

    while _TEXTBF_RE.search(s):
        s = _TEXTBF_RE.sub(r"\1", s)
        notes.append("\\textbf{...} の太字装飾を省略しました")
    while _TEXTSF_RE.search(s):
        s = _TEXTSF_RE.sub(r"\1", s)
    s = _TEXTRM_IN_MATH_RE.sub(r"\1", s)
    s = _TEXTRM_RE.sub(r"\\mathrm{\1}", s)
    s, sym_ok = _convert_enhanced_symbols(s)
    if sym_ok:
        notes.append("gnuplot {/Symbol ...} 記法を LaTeX 数式に変換しました")
    s = s.replace("\\#", "#")
    s = re.sub(r"\$\s*~\s*", "$", s)
    s = s.replace("$$", "")
    if len(s) >= 2 and s[0] == "{" and s[-1] == "}":
        s = s[1:-1].strip()
    return s.strip(), color_found, notes


def _split_label_and_unit(raw: str) -> Tuple[str, str, List[str]]:
    cleaned, _, notes = _clean_latex_text(raw)
    m = _UNIT_TAIL_RE.match(cleaned)
    if not m:
        return cleaned, "", notes
    lbl = m.group(1).strip()
    unit_raw = m.group(2).strip()
    if len(unit_raw) >= 2 and unit_raw[0] == "$" and unit_raw[-1] == "$":
        inner = unit_raw[1:-1].strip()
        if "\\" not in inner and "^" not in inner and "_" not in inner:
            unit = inner
        else:
            unit = unit_raw
    else:
        unit = unit_raw
    if unit in ("-", "--", "−", "–"):
        unit = "-"
    return lbl, unit, notes


def _parse_length_to_mm(token: str, default_unit: str) -> Optional[float]:
    m = _NUM_UNIT_RE.match(token.strip())
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or default_unit).lower()
    if unit == "cm":
        return val * 10.0
    if unit == "mm":
        return val
    if unit == "in":
        return val * 25.4
    if unit == "pt":
        return val * 25.4 / 72.0
    return val * 10.0


def _parse_range(raw: str, num_vars: Dict[str, float]) -> Tuple[Optional[List[float]], Optional[str]]:
    s = raw.strip()
    if not (s.startswith("[") and "]" in s):
        return None, None
    inner = s[1 : s.index("]")]
    parts = _split_top_level(inner, ":")
    if len(parts) != 2:
        return None, s
    lo = _eval_num_expr(parts[0], num_vars)
    hi = _eval_num_expr(parts[1], num_vars)
    if lo is None or hi is None or lo == hi:
        return None, s
    return [lo, hi], None


def _parse_dashtype(raw: str) -> Tuple[Any, Optional[str]]:
    s = raw.strip()
    if not s:
        return "solid", None
    low = s.lower()
    if low in ("1", "solid"):
        return "solid", None
    if low in ("2", "dashed"):
        return "dashed", None
    if low in ("3", "dotted"):
        return "dotted", None
    if low in ("4", "dashdot"):
        return "dashdot", None
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        inner = _read_quoted(s, 0)[0].strip()
        if re.fullmatch(r"[.\-_\s]+", inner) and any(ch in ".-_" for ch in inner):
            return inner, None
        return "dashed", f"dashtype {s} を dashed に近似しました"
    if s.startswith("(") and s.endswith(")"):
        parts = [p.strip() for p in s[1:-1].split(",") if p.strip()]
        vals: List[float] = []
        for p in parts:
            nv = _eval_num_expr(p, {})
            if nv is not None and nv > 0:
                vals.append(round(max(0.3, nv * _DT_SCALE_PT), 2))
            else:
                vals = []
                break
        if vals:
            if len(vals) % 2 == 1:
                vals.append(vals[-1])
            return vals, f"dashtype {s} を {vals} pt（{_DT_SCALE_PT:g}倍換算）に変換しました"
    return "dashed", f"dashtype {s} を dashed に近似しました"


def _parse_tics_spec(
    body: str,
    num_vars: Dict[str, float],
    str_vars: Dict[str, str],
) -> Tuple[Optional[List[float]], Optional[List[str]], Optional[str]]:
    m = re.search(r"\((.*)\)", body)
    if not m:
        return None, None, body
    entries = _split_top_level(m.group(1), ",")
    vals: List[float] = []
    lbls: List[str] = []
    raw_lbls: List[str] = []
    raw_exprs: List[str] = []
    has_lbl = False
    all_ok = True
    for ent in entries:
        toks = _tokenize_gp(ent.strip())
        if not toks:
            continue
        if (toks[0].startswith('"') or toks[0].startswith("'")) and len(toks) >= 2:
            has_lbl = True
            sv = _eval_str_expr(toks[0], str_vars, num_vars)
            raw_t = sv if sv is not None else toks[0].strip("\"'")
            cl_t, _, _ = _clean_latex_text(raw_t)
            pos_expr = " ".join(toks[1:]).strip()
            nv = _eval_num_expr(pos_expr, num_vars)
            raw_lbls.append(cl_t)
            raw_exprs.append(pos_expr)
            if nv is None:
                all_ok = False
            else:
                vals.append(nv)
                lbls.append(cl_t)
        else:
            pos_expr = ent.strip()
            nv = _eval_num_expr(pos_expr, num_vars)
            raw_exprs.append(pos_expr)
            if nv is None:
                all_ok = False
            else:
                vals.append(nv)
                lbls.append(f"{nv:g}")
    if all_ok and vals:
        if has_lbl:
            paired = sorted(zip(vals, lbls), key=lambda p: p[0])
            return [p[0] for p in paired], [p[1] for p in paired], None
        return sorted(vals), None, None
    hint = f"tick_labels = {_toml_val(raw_lbls)}" if has_lbl else ""
    return None, None, f"手動目盛（要数値化: {raw_exprs} {hint}）"


def _parse_every(spec: str) -> Tuple[Optional[str], Optional[str]]:
    fields = spec.split(":")
    if len(fields) == 1:
        if fields[0].isdigit() and int(fields[0]) >= 1:
            return f"::{int(fields[0])}", None
        return None, f"every {spec} は手動確認が必要です"
    p_inc = fields[0].strip()
    b_inc = fields[1].strip() if len(fields) > 1 else ""
    p_start = fields[2].strip() if len(fields) > 2 else ""
    b_start = fields[3].strip() if len(fields) > 3 else ""
    p_end = fields[4].strip() if len(fields) > 4 else ""
    b_end = fields[5].strip() if len(fields) > 5 else ""

    if b_inc or b_start or b_end:
        return None, f"every {spec}（ブロック指定）は手動で rows へ変換してください"
    if p_start and not p_start.isdigit():
        return None, f"every {spec} は手動確認が必要です"
    if p_end and not p_end.isdigit():
        return None, f"every {spec} は手動確認が必要です"
    if p_inc and (not p_inc.isdigit() or int(p_inc) < 1):
        return None, f"every {spec} は手動確認が必要です"

    parts = [p_start, p_end]
    if p_inc and int(p_inc) > 1:
        parts.append(p_inc)
    rows_str = ":".join(parts)
    note = "gnuplot every の0始まり番号をそのまま変換しています（ヘッダーなしファイルの場合は +1 してください）"
    return rows_str, note


def _normalize_col_expr(expr: str) -> str:
    return _COLUMN_FN_RE.sub(r"$\1", expr)


def _parse_using(spec: str) -> Tuple[List[Any], List[str]]:
    notes: List[str] = []
    cols = _split_top_level(spec, ":")
    parsed: List[Any] = []
    for c in cols:
        tok = c.strip()
        if tok.startswith("(") and tok.endswith(")"):
            inner = _normalize_col_expr(tok[1:-1].strip())
            if re.match(r"^\$[1-9]\d*$", inner):
                parsed.append(int(inner[1:]))
            else:
                parsed.append(inner)
        elif re.match(r"^[1-9]\d*$", tok):
            parsed.append(int(tok))
        elif re.match(r"^\$[1-9]\d*$", tok):
            parsed.append(int(tok[1:]))
        else:
            norm = _normalize_col_expr(tok)
            parsed.append(norm)
            if norm == tok:
                notes.append(f"using の '{tok}' は手動確認してください")
    return parsed, notes


def _expand_user_funcs(expr: str, user_funcs: Dict[str, Tuple[str, str]]) -> str:
    cur = expr.strip()
    for _ in range(4):
        m = re.fullmatch(r"([A-Za-z_]\w*)\s*\(([^()]*)\)", cur)
        if not m or m.group(1) not in user_funcs:
            break
        param, body = user_funcs[m.group(1)]
        arg = m.group(2).strip()
        if arg == param:
            cur = body
        else:
            cur = re.sub(rf"\b{re.escape(param)}\b", f"({arg})", body)
    return cur


def _parse_plot_item(
    raw_item: str,
    last_file: Optional[str],
    str_vars: Dict[str, str],
    num_vars: Dict[str, float],
    user_funcs: Dict[str, Tuple[str, str]],
    linetypes: Dict[int, LineStyle],
    style_lines: Dict[int, LineStyle],
    palette: List[str],
    default_ps: float,
    default_box_width: Optional[float],
    panel_idx: int,
    item_idx: int,
) -> Tuple[Optional[Dict[str, Any]], Optional[str], List[str], str]:
    tokens = _tokenize_gp(raw_item)
    if not tokens:
        return None, last_file, [], "skip"

    notes: List[str] = []
    head_tok = tokens[0]
    consume = 1
    while consume + 1 < len(tokens) and tokens[consume] == ".":
        head_tok += "." + tokens[consume + 1]
        consume += 2

    is_func = False
    file_val: Optional[str] = None
    func_expr: Optional[str] = None

    if head_tok in ('""', "''"):
        if last_file is None:
            return None, last_file, [f"直前ファイル参照 {head_tok} が解決できませんでした: {raw_item}"], "skip"
        file_val = last_file
    else:
        sv = _eval_str_expr(head_tok, str_vars, num_vars)
        if sv is not None:
            file_val = sv
            last_file = sv
        elif "." in head_tok and ('"' in head_tok or "'" in head_tok):
            return (
                None,
                last_file,
                [f"ファイルパス式 '{head_tok}' を展開できませんでした（変数を手動展開してください）"],
                "skip",
            )
        else:
            _MOD_KEYS = {
                "using", "u", "every", "matrix", "with", "w", "title", "t",
                "notitle", "not", "axis", "axes", "lc", "lw", "lt", "ls",
                "pt", "ps", "pi", "pn", "dt", "dashtype", "linecolor", "linewidth",
                "linetype", "linestyle", "pointtype", "pointsize", "pointinterval",
                "pointnumber", "fs", "fillstyle", "boxwidth", "binary",
            }
            expr_parts = [head_tok]
            while consume < len(tokens) and tokens[consume].lower() not in _MOD_KEYS:
                expr_parts.append(tokens[consume])
                consume += 1
            raw_expr = "".join(expr_parts)
            func_expr = _expand_user_funcs(raw_expr, user_funcs)
            is_func = True

    using_cols: List[Any] = []
    is_matrix = False
    is_binary = False
    rows_spec: Optional[str] = None
    x_axis, y_axis = "x", "y"
    style = "lines"
    kind = "series"
    title_str = ""
    notitle = False
    ls_id: Optional[int] = None
    lt_id: Optional[int] = None
    color: Optional[str] = None
    lw_gp: Optional[float] = None
    pt_id: Optional[int] = None
    ps_gp: Optional[float] = None
    marker_every: Optional[int] = None
    marker_count: Optional[int] = None
    fill_alpha: Optional[float] = None
    box_width: Optional[float] = None
    linestyle: Any = None

    i = consume
    while i < len(tokens):
        kw = tokens[i].lower()
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if kw == "matrix":
            is_matrix = True
            i += 1
        elif kw == "binary":
            is_binary = True
            notes.append("gnuplot binary 構文は手動で shape/dtype 等を確認してください")
            i += 1
        elif kw in ("using", "u") and i + 1 < len(tokens):
            using_parts = [tokens[i + 1]]
            i += 2
            while i < len(tokens):
                prev_s = using_parts[-1]
                cur_s = tokens[i]
                if prev_s.endswith(":") or cur_s.startswith(":"):
                    using_parts.append(cur_s)
                    i += 1
                    continue
                break
            using_raw = "".join(using_parts)
            using_cols, u_notes = _parse_using(using_raw)
            notes.extend(u_notes)
        elif kw == "every" or kw.startswith("every:"):
            if kw == "every" and i + 1 < len(tokens):
                ev_raw = nxt
                i += 2
            else:
                ev_raw = tokens[i][5:]
                i += 1
            rows_spec, ev_note = _parse_every(ev_raw)
            if ev_note:
                notes.append(ev_note)
        elif kw in ("axis", "axes") and i + 1 < len(tokens):
            ax_t = nxt.lower()
            if ax_t == "x1y2":
                x_axis, y_axis = "x", "y2"
            elif ax_t == "x2y1":
                x_axis, y_axis = "x2", "y"
            elif ax_t == "x2y2":
                x_axis, y_axis = "x2", "y2"
            else:
                x_axis, y_axis = "x", "y"
            i += 2
        elif kw in ("with", "w") and i + 1 < len(tokens):
            w = nxt.lower()
            if w in ("l", "lines", "line"):
                style = "lines"
            elif w in ("p", "points", "point"):
                style = "points"
            elif w in ("lp", "linespoints"):
                style = "linespoints"
            elif w == "steps":
                style = "steps"
            elif w == "fsteps":
                style = "fsteps"
            elif w == "histeps":
                style = "histeps"
            elif w == "boxes":
                style = "boxes"
            elif w in ("e", "yerrorbars", "errorbars", "err"):
                style = "points"
            elif w in ("yerrorlines", "errorlines"):
                style = "linespoints"
            elif w == "filledcurves":
                style = "lines"
                notes.append("filledcurves は series として出力しました（必要なら [[fill]] の where='above'/'below' を追加してください）")
            elif w in ("image", "rgbimage", "pm3d"):
                kind = "colormap"
            elif w in ("vec", "vector", "vectors"):
                kind = "vector"
            else:
                notes.append(f"with {nxt} は未対応のため lines として出力しました")
                style = "lines"
            i += 2
        elif kw in ("ls", "linestyle") and i + 1 < len(tokens):
            if nxt.isdigit():
                ls_id = int(nxt)
            i += 2
        elif kw in ("lt", "linetype") and i + 1 < len(tokens):
            if nxt.isdigit():
                lt_id = int(nxt)
            i += 2
        elif kw in ("lw", "linewidth") and i + 1 < len(tokens):
            nv = _eval_num_expr(nxt, num_vars)
            if nv is not None:
                lw_gp = nv
            i += 2
        elif kw in ("pt", "pointtype") and i + 1 < len(tokens):
            if re.match(r"^-?\d+$", nxt):
                pt_id = int(nxt)
            i += 2
        elif kw in ("ps", "pointsize") and i + 1 < len(tokens):
            nv = _eval_num_expr(nxt, num_vars)
            if nv is not None:
                ps_gp = nv
            i += 2
        elif kw in ("pi", "pointinterval") and i + 1 < len(tokens):
            if re.match(r"^-?\d+$", nxt) and int(nxt) != 0:
                marker_every = int(nxt)
            i += 2
        elif kw in ("pn", "pointnumber") and i + 1 < len(tokens):
            if re.match(r"^-?\d+$", nxt) and int(nxt) != 0:
                marker_count = int(nxt)
            i += 2
        elif kw in ("fs", "fillstyle") and i + 1 < len(tokens):
            if nxt.lower() == "solid" and i + 2 < len(tokens):
                nv = _eval_num_expr(tokens[i + 2], num_vars)
                if nv is not None and 0.0 <= nv <= 1.0:
                    fill_alpha = nv
                    i += 3
                    continue
            i += 2
        elif kw == "boxwidth" and i + 1 < len(tokens):
            nv = _eval_num_expr(nxt, num_vars)
            if nv is not None and nv > 0:
                box_width = nv
            i += 2
        elif kw in ("lc", "linecolor") and i + 1 < len(tokens):
            if nxt.lower() == "rgb" and i + 2 < len(tokens):
                col_tok = tokens[i + 2]
                c = _normalize_color(col_tok)
                if c:
                    color = c
                else:
                    notes.append(f"色指定 lc rgb {col_tok} を解決できませんでした")
                i += 3
            else:
                c = _normalize_color(nxt)
                if c:
                    color = c
                else:
                    notes.append(f"色指定 lc {nxt} を解決できませんでした")
                i += 2
        elif kw in ("dt", "dashtype") or kw.startswith("dt("):
            if kw.startswith("dt("):
                dt_raw = tokens[i][2:]
                i += 1
            elif i + 1 < len(tokens):
                dt_raw = nxt
                i += 2
            else:
                dt_raw = ""
                i += 1
            linestyle, dt_note = _parse_dashtype(dt_raw)
            if dt_note:
                notes.append(dt_note)
        elif kw in ("notitle", "not"):
            notitle = True
            title_str = ""
            i += 1
            if i < len(tokens) and (tokens[i].startswith('"') or tokens[i].startswith("'")):
                i += 1
        elif kw in ("title", "t") and i + 1 < len(tokens):
            sv = _eval_str_expr(nxt, str_vars, num_vars)
            raw_t = sv if sv is not None else nxt.strip("\"'")
            cl_t, _, t_notes = _clean_latex_text(raw_t)
            title_str = cl_t
            notes.extend(t_notes)
            i += 2
        else:
            if kw.startswith("notitle"):
                notitle = True
                title_str = ""
                i += 1
                if i < len(tokens) and (tokens[i].startswith('"') or tokens[i].startswith("'")):
                    i += 1
            else:
                notes.append(f"未解釈オプション '{tokens[i]}' をスキップしました")
                i += 1

    base_st = style_lines.get(ls_id) if ls_id is not None else None
    if base_st is None and lt_id is not None:
        base_st = linetypes.get(lt_id)
    if base_st is None and lt_id is None and ls_id is None:
        auto_idx = (item_idx % len(palette)) + 1 if palette else None
        if auto_idx is not None and auto_idx in linetypes:
            base_st = linetypes[auto_idx]

    if color is None and base_st and base_st.color:
        color = base_st.color
    if lw_gp is None and base_st and base_st.lw is not None:
        lw_gp = base_st.lw
    if ps_gp is None:
        ps_gp = base_st.ps if (base_st and base_st.ps is not None) else default_ps
    if pt_id is None and base_st and base_st.pt is not None:
        pt_id = base_st.pt
    if linestyle is None:
        linestyle = base_st.dt if (base_st and base_st.dt is not None) else "solid"

    if kind == "colormap":
        item: Dict[str, Any] = {
            "name": f"cmap_{panel_idx}_{item_idx}",
            "file": file_val or "",
            "is_matrix": is_matrix,
            "is_binary": is_binary,
            "using": using_cols,
            "notes": notes,
        }
        if is_matrix and is_binary:
            item["notes"].append("binary matrix 形式は手動で shape/dtype/order 等を設定してください")
        return item, last_file, notes, "colormap"

    if kind == "vector":
        item = {
            "name": f"vec_{panel_idx}_{item_idx}",
            "file": file_val or "",
            "x": using_cols[0] if len(using_cols) >= 1 else 1,
            "y": using_cols[1] if len(using_cols) >= 2 else 2,
            "u": using_cols[2] if len(using_cols) >= 3 else 3,
            "v": using_cols[3] if len(using_cols) >= 4 else 4,
            "x_axis": x_axis,
            "y_axis": y_axis,
            "color": color,
            "lw": round(max(0.25, lw_gp * _LW_SCALE_PT), 2) if lw_gp is not None else None,
            "notes": notes,
        }
        return item, last_file, notes, "vector"

    marker_name: Optional[str] = None
    if pt_id is not None and style in ("points", "linespoints"):
        if pt_id in _PT_MAP:
            marker_name, m_note = _PT_MAP[pt_id]
            if m_note:
                notes.append(m_note)
        else:
            notes.append(f"pt {pt_id} は未登録のため既定マーカーにフォールバックしました")

    if style == "boxes" and box_width is None and default_box_width is not None:
        box_width = default_box_width

    s_dict: Dict[str, Any] = {
        "name": f"s{item_idx + 1}",
        "is_func": is_func,
        "file": file_val,
        "func": func_expr,
        "x": using_cols[0] if (not is_func and len(using_cols) >= 1) else None,
        "y": using_cols[1] if (not is_func and len(using_cols) >= 2) else None,
        "y_err": using_cols[2] if (not is_func and len(using_cols) >= 3 and "err" in raw_item.lower()) else None,
        "rows": rows_spec,
        "x_axis": x_axis,
        "y_axis": y_axis,
        "style": style,
        "linestyle": linestyle,
        "marker": marker_name,
        "marker_size_pt": round(ps_gp * _PS_SCALE_PT, 2) if (style in ("points", "linespoints") and ps_gp != 1.0) else None,
        "marker_every": marker_every if (style in ("points", "linespoints")) else None,
        "marker_count": marker_count if (style in ("points", "linespoints")) else None,
        "box_width": box_width if style == "boxes" else None,
        "fill_alpha": fill_alpha if style == "boxes" else None,
        "lw": round(max(0.25, lw_gp * _LW_SCALE_PT), 2) if lw_gp is not None else None,
        "color": color,
        "label": "" if notitle else title_str,
        "notes": notes,
    }
    return s_dict, last_file, notes, "series"


def _make_blank_panel(idx: int, width_mm: float, height_mm: Optional[float]) -> PanelState:
    return PanelState(
        index=idx,
        margins=(0.15, 0.95, 0.95, 0.18),
        width_mm=width_mm,
        height_mm=height_mm,
        aspect_ratio=None,
        axes={
            "x": AxisState(enabled=True),
            "y": AxisState(enabled=True),
            "x2": AxisState(enabled=False),
            "y2": AxisState(enabled=False),
        },
        legend={"enabled": True, "position": "auto", "label_side": "left", "label_align": "left", "frame": True},
    )


def _compute_panel_margins(
    screen_margins: List[Optional[float]],
    origin: Optional[Tuple[float, float]],
    sub_size: Optional[Tuple[float, float]],
    aspect_ratio: Optional[float],
    width_mm: float,
    height_mm: Optional[float],
) -> Tuple[float, float, float, float]:
    # (l, r, t, b)
    if origin is not None or sub_size is not None:
        ox, oy = origin if origin is not None else (0.0, 0.0)
        sx, sy = sub_size if sub_size is not None else (1.0, 1.0)
        bl, br, bb, bt = ox, ox + sx, oy, oy + sy
    else:
        bl, br, bb, bt = 0.15, 0.95, 0.18, 0.95

    ml = screen_margins[0] if screen_margins[0] is not None else bl
    mr = screen_margins[1] if screen_margins[1] is not None else br
    mt = screen_margins[2] if screen_margins[2] is not None else bt
    mb = screen_margins[3] if screen_margins[3] is not None else bb

    if mr <= ml:
        ml, mr = bl, br
    if mt <= mb:
        mb, mt = bb, bt

    if aspect_ratio is not None and aspect_ratio > 0 and width_mm > 0 and height_mm and height_mm > 0:
        cw_mm = (mr - ml) * width_mm
        ch_mm = (mt - mb) * height_mm
        if cw_mm > 0 and ch_mm > 0:
            if aspect_ratio * cw_mm <= ch_mm:
                eh_mm = aspect_ratio * cw_mm
                pad_y = (ch_mm - eh_mm) * 0.5 / height_mm
                mb += pad_y
                mt -= pad_y
            else:
                ew_mm = ch_mm / aspect_ratio
                pad_x = (cw_mm - ew_mm) * 0.5 / width_mm
                ml += pad_x
                mr -= pad_x

    return (ml, mr, mt, mb)


def _rect_overlap_area(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    al, ar, at, ab = a
    bl, br, bt, bb = b
    ox = max(0.0, min(ar, br) - max(al, bl))
    oy = max(0.0, min(at, bt) - max(ab, bb))
    return ox * oy


def _is_inside(
    inner: Tuple[float, float, float, float],
    outer: Tuple[float, float, float, float],
    *,
    allow_overlap: bool = False,
) -> bool:
    il, ir, it, ib = inner
    ol, or_, ot, ob = outer
    in_area = max(0.0, ir - il) * max(0.0, it - ib)
    out_area = max(0.0, or_ - ol) * max(0.0, ot - ob)
    if in_area <= 0.0 or out_area <= 0.0 or in_area >= out_area * 0.85:
        return False
    strict_ok = (
        il >= ol - 0.02
        and ir <= or_ + 0.02
        and ib >= ob - 0.02
        and it <= ot + 0.02
    )
    if strict_ok:
        return True
    if allow_overlap:
        return _rect_overlap_area(inner, outer) >= in_area * 0.5
    return False


def _parse_palette_defined(arg: str) -> Tuple[Optional[List[Tuple[float, str]]], List[str]]:
    m = re.search(r"\((.*)\)", arg)
    if not m:
        return None, [f"palette defined の括弧内を解析できませんでした: {arg}"]
    entries = _split_top_level(m.group(1), ",")
    raw_stops: List[Tuple[float, str]] = []
    notes: List[str] = []
    for ent in entries:
        toks = _tokenize_gp(ent)
        if len(toks) < 2:
            continue
        pos = _eval_num_expr(toks[0], {})
        col = _normalize_color(toks[1])
        if pos is None or col is None:
            notes.append(f"palette stop '{ent}' をスキップしました")
            continue
        raw_stops.append((pos, col))
    if len(raw_stops) < 2:
        return None, notes + ["palette defined の有効な色が2色未満でした"]
    lo, hi = raw_stops[0][0], raw_stops[-1][0]
    span = hi - lo if hi > lo else 1.0
    norm_stops = [(round((p - lo) / span, 4), c) for p, c in raw_stops]
    return norm_stops, notes


def _parse_object_rect(
    rest: str,
    num_vars: Dict[str, float],
) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    notes: List[str] = []
    m = re.match(
        r"^object\s+(?:\d+\s+)?rect(?:angle)?\s+from\s+(?:(screen|graph|first)\s+)?([^,]+),\s*(\S+)\s+to\s+(?:(screen|graph|first)\s+)?([^,]+),\s*(\S+)(.*)$",
        rest,
        re.IGNORECASE,
    )
    if not m:
        return None, [f"set object は手動で [[annotate]] (type='rect') 等へ変換してください: {rest}"]
    ck1 = (m.group(1) or "first").lower()
    x1, y1 = _eval_num_expr(m.group(2), num_vars), _eval_num_expr(m.group(3), num_vars)
    x2, y2 = _eval_num_expr(m.group(5), num_vars), _eval_num_expr(m.group(6), num_vars)
    tail = m.group(7) or ""
    if None in (x1, y1, x2, y2):
        return None, [f"set object rect の座標が展開できませんでした: {rest}"]

    fill_col: Optional[str] = None
    m_fc = _FC_RGB_RE.search(tail)
    if m_fc:
        fill_col = _normalize_color(m_fc.group(1))
    m_lc = _RGB_RE.search(tail)
    stroke_col = _normalize_color(m_lc.group(1)) if m_lc else None

    fill_alpha = 0.2
    m_fs = re.search(r"\b(?:fillstyle|fs)\s+solid\s+([0-9.]+)", tail, re.IGNORECASE)
    if m_fs:
        fill_alpha = max(0.0, min(1.0, float(m_fs.group(1))))
    elif re.search(r"\b(?:fillstyle|fs)\s+empty\b", tail, re.IGNORECASE):
        fill_col = None

    stroke = not bool(re.search(r"\bnoborder\b", tail, re.IGNORECASE))
    lw_val: Optional[float] = None
    m_lw = re.search(r"\blw\s+([0-9.]+)", tail, re.IGNORECASE)
    if m_lw:
        lw_val = round(max(0.25, float(m_lw.group(1)) * _LW_SCALE_PT), 2)

    ls_val: Any = None
    m_dt = _DT_TAIL_RE.search(tail)
    if m_dt:
        ls_val, dt_note = _parse_dashtype(m_dt.group(1))
        if dt_note:
            notes.append(dt_note)

    if re.search(r"\bbehind\b", tail, re.IGNORECASE):
        notes.append("set object の behind 指定は注釈レイヤー（前面）として描画されます")

    item: Dict[str, Any] = {
        "type": "rect",
        "raw_coord": ck1,
        "from": [x1, y1],
        "to": [x2, y2],
        "stroke": stroke,
        "color": stroke_col,
        "lw": lw_val,
    }
    if fill_col is not None:
        item["fill"] = fill_col
        item["fill_alpha"] = fill_alpha
    if ls_val is not None:
        item["linestyle"] = ls_val
    return item, notes


def _parse_style_line_props(rest: str, ls: LineStyle) -> None:
    m_c = _RGB_RE.search(rest)
    if m_c:
        ls.color = _normalize_color(m_c.group(1))
    m_lw = re.search(r"\blw\s+([0-9.]+)", rest, re.IGNORECASE)
    if m_lw:
        ls.lw = float(m_lw.group(1))
    m_ps = re.search(r"\bps\s+([0-9.]+)", rest, re.IGNORECASE)
    if m_ps:
        ls.ps = float(m_ps.group(1))
    m_pt = re.search(r"\bpt\s+(\d+)", rest, re.IGNORECASE)
    if m_pt:
        ls.pt = int(m_pt.group(1))
    m_dt = _DT_TAIL_RE.search(rest)
    if m_dt:
        dt_val, _ = _parse_dashtype(m_dt.group(1))
        ls.dt = dt_val


def parse_gnuplot_script(
    plt_path: Path,
) -> Tuple[List[PanelState], List[str], Optional[Tuple[int, int]]]:
    raw_text = plt_path.read_text(encoding="utf-8-sig", errors="replace")
    lines = _join_logical_lines(raw_text)

    str_vars: Dict[str, str] = {}
    num_vars: Dict[str, float] = {}
    user_funcs: Dict[str, Tuple[str, str]] = {}
    linetypes: Dict[int, LineStyle] = {}
    style_lines: Dict[int, LineStyle] = {}
    custom_cmaps: Dict[str, List[Tuple[float, str]]] = {}
    global_todos: List[str] = []

    width_mm = 85.0
    height_mm: Optional[float] = 61.0
    aspect_ratio: Optional[float] = None
    isotropic = False
    border_mask: Optional[int] = None
    font_family = "serif"
    font_body: Optional[str] = None
    font_size_note: Optional[str] = None
    output_path: Optional[str] = None
    delimiter: Optional[str] = None
    default_ps = 1.0
    default_box_width: Optional[float] = None

    screen_margins: List[Optional[float]] = [None, None, None, None]  # l, r, t, b
    origin: Optional[Tuple[float, float]] = None
    sub_size: Optional[Tuple[float, float]] = None
    has_sub_placement = False

    axes: Dict[str, AxisState] = {
        "x": AxisState(enabled=True),
        "y": AxisState(enabled=True),
        "x2": AxisState(enabled=False),
        "y2": AxisState(enabled=False),
    }
    legend: Dict[str, Any] = {
        "enabled": True,
        "position": "auto",
        "label_side": "left",
        "label_align": "left",
        "frame": True,
    }
    cb_info: Dict[str, Any] = {
        "colorbar": True,
        "colorbar_label": "",
        "colorbar_unit": "",
        "clim": None,
        "tick_step": None,
    }
    pending_annots: List[Dict[str, Any]] = []
    panel_todos: List[str] = []
    panels: List[PanelState] = []
    in_multiplot = False
    multiplot_layout: Optional[Tuple[int, int]] = None
    last_file: Optional[str] = None

    for line in lines:
        m_if = _IF_NOT_EXISTS_RE.match(line)
        if m_if:
            line = m_if.group(2).strip()

        low = line.lower()
        if low.startswith("reset") or low.startswith("show "):
            continue
        if low.startswith("stats "):
            panel_todos.append(f"stats コマンドは未対応（定数値や clim を直接指定してください）: {line}")
            continue
        if low.startswith("fit "):
            panel_todos.append(f"fit コマンドは未対応（フィッティング係数を func に転記してください）: {line}")
            continue
        if low.startswith("load "):
            panel_todos.append(f"外部スクリプト読込（[colormaps.*] 等へ手動移植）: {line}")
            continue
        if low.startswith("system"):
            global_todos.append(f"外部コマンド実行はスキップしました: {line}")
            continue

        m_fn = _IDENT_FUNC_RE.match(line)
        if m_fn and not low.startswith(("set ", "unset ", "plot ", "replot ")):
            user_funcs[m_fn.group(1)] = (m_fn.group(2), m_fn.group(3).strip())
            continue

        m_var = _VAR_ASSIGN_RE.match(line)
        if m_var and not low.startswith(("set ", "unset ", "plot ", "replot ")):
            vname, vexpr = m_var.group(1), m_var.group(2).strip()
            sv = _eval_str_expr(vexpr, str_vars, num_vars)
            if sv is not None:
                str_vars[vname] = sv
            else:
                nv = _eval_num_expr(vexpr, num_vars)
                if nv is not None:
                    num_vars[vname] = nv
                else:
                    panel_todos.append(f"変数代入 '{line}' は動的値（STATS等）のため展開できませんでした")
            continue

        if low.startswith("unset "):
            target = line[6:].strip().lower()
            if target.startswith("key"):
                legend["enabled"] = False
            elif target.startswith("multiplot"):
                in_multiplot = False
            elif target.startswith("mxtics"):
                axes["x"].minor_ticks = False
            elif target.startswith("mytics"):
                axes["y"].minor_ticks = False
            elif target.startswith("mx2tics"):
                axes["x2"].minor_ticks = False
            elif target.startswith("my2tics"):
                axes["y2"].minor_ticks = False
            elif target.startswith("xlabel"):
                axes["x"].label = ""
                axes["x"].unit = ""
            elif target.startswith("ylabel"):
                axes["y"].label = ""
                axes["y"].unit = ""
            elif target.startswith("y2label"):
                axes["y2"].label = ""
                axes["y2"].unit = ""
            elif target.startswith("y2tics"):
                axes["y2"].enabled = False
                axes["y2"].tick_step = None
                axes["y2"].tick_values = None
                axes["y2"].tick_labels = None
            elif target.startswith("x2label"):
                axes["x2"].label = ""
                axes["x2"].unit = ""
            elif target.startswith("x2tics"):
                axes["x2"].enabled = False
                axes["x2"].tick_step = None
                axes["x2"].tick_values = None
                axes["x2"].tick_labels = None
            elif target.startswith("logscale"):
                for axk in target[8:].split():
                    if axk in axes:
                        axes[axk].scale = "linear"
            elif target.startswith("grid"):
                for axk in ("x", "y", "x2", "y2"):
                    axes[axk].grid = "none"
            elif target.startswith("colorbox"):
                cb_info["colorbar"] = False
            elif target.startswith("xzeroaxis"):
                axes["x"].zero_line = False
            elif target.startswith("yzeroaxis"):
                axes["y"].zero_line = False
            elif target.startswith("origin"):
                origin = None
            elif target.startswith("border"):
                border_mask = 0
            continue

        if low.startswith("set "):
            rest = line[4:].strip()
            m_rng_att = _RANGE_ATTACHED_RE.match(rest)
            if m_rng_att:
                cmd = m_rng_att.group(1).lower()
                rng_txt = m_rng_att.group(2).strip()
                parsed_r, todo_r = _parse_range(rng_txt, num_vars)
                if cmd == "cbrange":
                    if parsed_r:
                        cb_info["clim"] = parsed_r
                    elif todo_r:
                        panel_todos.append(f"cbrange {todo_r} は変数未解決のため手動設定してください")
                else:
                    axk = cmd[:-5]
                    if parsed_r:
                        axes[axk].lim = parsed_r
                        axes[axk].lim_todo = None
                    elif todo_r:
                        axes[axk].lim_todo = f"{cmd} {todo_r}"
                        panel_todos.append(f"{cmd} {todo_r} は変数未解決のため lim を手動設定してください")
                continue

            toks = _tokenize_gp(rest)
            if not toks:
                continue
            cmd = toks[0].lower()

            if cmd in ("terminal", "term"):
                term_name = toks[1].lower() if len(toks) > 1 else ""
                default_unit = "in" if term_name in ("epslatex", "postscript") else "cm"
                m_sz = re.search(r"size\s+([^,\s]+)\s*,\s*([^,\s]+)", rest, re.IGNORECASE)
                if m_sz:
                    w_mm = _parse_length_to_mm(m_sz.group(1), default_unit)
                    h_mm = _parse_length_to_mm(m_sz.group(2), default_unit)
                    if w_mm:
                        width_mm = round(w_mm, 1)
                    if h_mm:
                        height_mm = round(h_mm, 1)
                m_ft = re.search(r'font\s+["\']([^"\']*)["\']', rest, re.IGNORECASE)
                if m_ft:
                    fspec = m_ft.group(1).split(",")
                    fname = fspec[0].strip()
                    if fname:
                        if any(k in fname.lower() for k in ("arial", "helvetica", "sans", "fira", "roboto")):
                            font_family = "sans"
                            font_body = fname
                        else:
                            font_family = "serif"
                            font_body = fname
                    if len(fspec) > 1 and fspec[1].strip():
                        font_size_note = f"元スクリプトの font '{m_ft.group(1)}' は論文プリセット基準サイズを確認の上で調整してください"
                if "header" in rest.lower():
                    global_todos.append("terminal header 内の LaTeX パッケージ指定はスキップしました")

            elif cmd == "output" and len(toks) > 1:
                sv = _eval_str_expr(toks[1], str_vars, num_vars)
                raw_out = sv if sv is not None else toks[1].strip("\"'")
                if raw_out.lower().endswith(".tex"):
                    output_path = str(Path(raw_out).with_suffix(".pdf"))
                    global_todos.append(f"output '{raw_out}' を '{output_path}' に変更しました")
                else:
                    output_path = raw_out

            elif cmd == "multiplot":
                in_multiplot = True
                m_lay = re.search(r"\blayout\s+(\d+)\s*,\s*(\d+)", rest, re.IGNORECASE)
                if m_lay:
                    multiplot_layout = (int(m_lay.group(1)), int(m_lay.group(2)))

            elif cmd == "datafile" and len(toks) >= 3 and toks[1].lower() == "separator":
                sep_raw = _eval_str_expr(toks[2], str_vars, num_vars) or toks[2].strip("\"'")
                if sep_raw == ",":
                    delimiter = "comma"
                elif sep_raw in ("\\t", "\t"):
                    delimiter = "tab"
                elif sep_raw == ";":
                    delimiter = "semicolon"
                else:
                    delimiter = "whitespace"

            elif cmd in ("lmargin", "rmargin", "tmargin", "bmargin"):
                idx_m = {"lmargin": 0, "rmargin": 1, "tmargin": 2, "bmargin": 3}[cmd]
                m_sc = re.search(r"screen\s+([+-]?(?:\d+\.?\d*|\.\d+))", rest, re.IGNORECASE)
                if m_sc:
                    screen_margins[idx_m] = float(m_sc.group(1))
                else:
                    screen_margins[idx_m] = None
                    m_val = re.search(r"^[lrtb]margin\s+([+-]?(?:\d+\.?\d*|\.\d+))", rest, re.IGNORECASE)
                    if m_val and float(m_val.group(1)) > 0:
                        panel_todos.append(f"set {rest}（非 screen マージン）はサブキャンバス端として近似しました")

            elif cmd == "origin":
                m_or = re.match(r"^origin\s+([^,]+),\s*(.+)$", rest, re.IGNORECASE)
                if m_or:
                    ox = _eval_num_expr(m_or.group(1), num_vars)
                    oy = _eval_num_expr(m_or.group(2), num_vars)
                    if ox is not None and oy is not None:
                        origin = (ox, oy)
                        has_sub_placement = True

            elif cmd == "size" and len(toks) >= 2:
                if toks[1].lower() == "nosquare":
                    aspect_ratio = None
                    isotropic = False
                elif toks[1].lower() == "square":
                    aspect_ratio = 1.0
                    isotropic = False
                elif toks[1].lower() == "ratio" and len(toks) >= 3:
                    rv = _eval_num_expr(toks[2], num_vars)
                    if rv is not None and rv > 0:
                        aspect_ratio = rv
                        isotropic = False
                    elif rv == -1.0:
                        aspect_ratio = None
                        isotropic = True
                else:
                    m_ss = re.match(r"^size\s+([^,]+),\s*(.+)$", rest, re.IGNORECASE)
                    if m_ss:
                        sx = _eval_num_expr(m_ss.group(1), num_vars)
                        sy = _eval_num_expr(m_ss.group(2), num_vars)
                        if sx is not None and sy is not None and sx > 0 and sy > 0:
                            sub_size = (sx, sy)
                            has_sub_placement = True

            elif cmd == "border":
                m_bd = re.match(r"^border\s+(\d+)\b", rest, re.IGNORECASE)
                if m_bd:
                    bv = int(m_bd.group(1))
                    if 0 <= bv <= 15:
                        border_mask = bv
                    else:
                        panel_todos.append(f"set border {bv} は 0〜15 の範囲外のためスキップしました")

            elif cmd in ("xzeroaxis", "yzeroaxis"):
                axk = cmd[0]
                m_c = _RGB_RE.search(rest)
                m_lw = re.search(r"\blw\s+([0-9.]+)", rest, re.IGNORECASE)
                m_dt = _DT_TAIL_RE.search(rest)
                if m_c or m_lw or m_dt:
                    zdict: Dict[str, Any] = {"enabled": True}
                    if m_c:
                        col_z = _normalize_color(m_c.group(1))
                        if col_z:
                            zdict["color"] = col_z
                    if m_lw:
                        zdict["lw"] = round(max(0.25, float(m_lw.group(1)) * _LW_SCALE_PT), 2)
                    if m_dt:
                        dt_z, _ = _parse_dashtype(m_dt.group(1))
                        zdict["linestyle"] = dt_z
                    axes[axk].zero_line = zdict
                else:
                    axes[axk].zero_line = True

            elif cmd == "boxwidth" and len(toks) >= 2:
                nv = _eval_num_expr(toks[1], num_vars)
                if nv is not None and nv > 0:
                    default_box_width = nv

            elif cmd == "contour":
                panel_todos.append(f"set contour は手動で [[contour]] セクションへ移植してください: {rest}")

            elif cmd in ("xlabel", "ylabel", "x2label", "y2label") and len(toks) >= 2:
                axk = cmd[:-5]
                sv = _eval_str_expr(toks[1], str_vars, num_vars)
                raw_lbl = sv if sv is not None else toks[1].strip("\"'")
                lbl, unit, notes = _split_label_and_unit(raw_lbl)
                axes[axk].label = lbl
                axes[axk].unit = unit
                if axk in ("x2", "y2"):
                    axes[axk].enabled = True
                panel_todos.extend(notes)

            elif cmd == "cblabel" and len(toks) >= 2:
                sv = _eval_str_expr(toks[1], str_vars, num_vars)
                raw_lbl = sv if sv is not None else toks[1].strip("\"'")
                lbl, unit, notes = _split_label_and_unit(raw_lbl)
                cb_info["colorbar_label"] = lbl
                cb_info["colorbar_unit"] = unit
                panel_todos.extend(notes)

            elif cmd in ("xtics", "ytics", "x2tics", "y2tics", "cbtics"):
                body = rest[len(cmd):].strip()
                if cmd != "cbtics":
                    axk = cmd[:-4]
                    if axk in ("x2", "y2"):
                        axes[axk].enabled = True
                    if "(" in body:
                        tv, tl, t_todo = _parse_tics_spec(body, num_vars, str_vars)
                        if tv is not None:
                            axes[axk].tick_values = tv
                            axes[axk].tick_labels = tl
                            axes[axk].tick_step = None
                            axes[axk].tick_todo = None
                        else:
                            axes[axk].tick_todo = t_todo
                            panel_todos.append(f"カスタム目盛 {cmd} の位置を手動指定してください: {t_todo}")
                    else:
                        first_tok = _tokenize_gp(body)[0] if body else ""
                        nv = _eval_num_expr(first_tok, num_vars)
                        if nv is not None and nv > 0:
                            axes[axk].tick_step = nv
                            axes[axk].tick_values = None
                            axes[axk].tick_labels = None
                            axes[axk].tick_todo = None
                else:
                    first_tok = _tokenize_gp(body)[0] if body else ""
                    nv = _eval_num_expr(first_tok, num_vars)
                    if nv is not None and nv > 0:
                        cb_info["tick_step"] = nv

            elif cmd in ("mxtics", "mytics", "mx2tics", "my2tics"):
                axk = cmd[1:-4]
                mbody = rest[len(cmd):].strip()
                if not mbody or mbody.lower() == "default":
                    axes[axk].minor_ticks = True
                else:
                    nv = _eval_num_expr(mbody, num_vars)
                    if nv is not None and math.isfinite(nv) and abs(nv - round(nv)) < 1e-9:
                        iv = int(round(nv))
                        if 0 <= iv <= 100:
                            axes[axk].minor_ticks = False if iv <= 1 else iv
                        else:
                            panel_todos.append(f"set {rest} は 0〜100 の範囲外のため自動（true）にしました")
                            axes[axk].minor_ticks = True
                    else:
                        panel_todos.append(
                            f"set {rest} の補助目盛分割数を解決できませんでした（手動で minor_ticks を指定してください）"
                        )
                        axes[axk].minor_ticks = True

            elif cmd == "logscale":
                for tok in toks[1:]:
                    tk = tok.lower()
                    if tk in axes:
                        axes[tk].scale = "log"
                    elif tk == "xy":
                        axes["x"].scale = "log"
                        axes["y"].scale = "log"

            elif cmd == "grid":
                gtxt = rest[4:].lower()
                if "mxtics" in gtxt or "mytics" in gtxt:
                    axes["x"].grid = "both"
                    axes["y"].grid = "both"
                else:
                    axes["x"].grid = "major"
                    axes["y"].grid = "major"

            elif cmd == "format" and len(toks) >= 2:
                if toks[1].lower() in axes and len(toks) >= 3:
                    fmt_s = _eval_str_expr(toks[2], str_vars, num_vars) or toks[2].strip("\"'")
                    if "10^" in fmt_s or "%L" in fmt_s:
                        axes[toks[1].lower()].log_format = "power"

            elif cmd == "pointsize" and len(toks) >= 2:
                nv = _eval_num_expr(toks[1], num_vars)
                if nv is not None:
                    default_ps = nv

            elif cmd in ("linetype", "lt") and len(toks) >= 2 and toks[1].isdigit():
                ls = linetypes.setdefault(int(toks[1]), LineStyle())
                _parse_style_line_props(rest, ls)

            elif cmd == "style" and len(toks) >= 3 and toks[1].lower() == "line" and toks[2].isdigit():
                ls = style_lines.setdefault(int(toks[2]), LineStyle())
                _parse_style_line_props(rest, ls)

            elif cmd == "palette" and "defined" in rest.lower():
                stops, p_notes = _parse_palette_defined(rest)
                panel_todos.extend(p_notes)
                if stops:
                    custom_cmaps["imported"] = stops

            elif cmd == "key":
                k_low = rest.lower()
                raw_toks = toks[1:]
                low_toks = [t.lower() for t in raw_toks]
                if "off" in low_toks:
                    legend["enabled"] = False
                else:
                    legend["enabled"] = True
                if "nobox" in k_low:
                    legend["frame"] = False
                elif "box" in k_low:
                    legend["frame"] = True
                if "noopaque" in low_toks:
                    legend["fill_alpha"] = 0.0
                elif "opaque" in low_toks:
                    legend["fill"] = "#FFFFFF"
                    legend["fill_alpha"] = 1.0
                if "left" in raw_toks:
                    hpos = "left"
                elif "right" in raw_toks:
                    hpos = "right"
                elif "center" in low_toks:
                    hpos = "center"
                else:
                    hpos = None
                if "top" in low_toks:
                    vpos = "upper"
                elif "bottom" in low_toks:
                    vpos = "lower"
                else:
                    vpos = None
                if "outside" in k_low:
                    legend["position"] = "outside-bottom" if vpos == "lower" else "outside-top"
                elif hpos and vpos:
                    legend["position"] = f"{vpos}-{hpos}"
                elif hpos in ("left", "right") and "center" in low_toks:
                    legend["position"] = f"upper-{hpos}"
                    panel_todos.append(
                        f"key '{hpos} center' は 'upper-{hpos}' に近似しました（必要なら at / anchor で調整）"
                    )
                if "Left" in raw_toks:
                    legend["label_align"] = "left"
                if "reverse" in k_low:
                    legend["label_side"] = "left"

            elif cmd == "label":
                m_lbl = re.match(
                    r"^label\s+(?:\d+\s+)?(.*?)\s+at\s+(?:(screen|graph|first)\s+)?([^,]+),\s*(\S+)(.*)$",
                    rest,
                    re.IGNORECASE,
                )
                if m_lbl:
                    text_expr = m_lbl.group(1).strip()
                    coord_kind = (m_lbl.group(2) or "first").lower()
                    x_raw, y_raw = m_lbl.group(3).strip(), m_lbl.group(4).strip()
                    tail = m_lbl.group(5).strip()
                    prefix_align = None
                    t_parts = _tokenize_gp(text_expr)
                    if t_parts and t_parts[0].lower() in ("left", "center", "right"):
                        prefix_align = t_parts[0].lower()
                        text_expr = " ".join(t_parts[1:]).strip()
                    sv = _eval_str_expr(text_expr, str_vars, num_vars)
                    raw_t = sv if sv is not None else text_expr.strip("\"'")
                    cl_t, col_t, l_notes = _clean_latex_text(raw_t)
                    panel_todos.extend(l_notes)
                    xv, yv = _eval_num_expr(x_raw, num_vars), _eval_num_expr(y_raw, num_vars)
                    if xv is not None and yv is not None and cl_t:
                        align = prefix_align or "left"
                        if "center" in tail.lower():
                            align = "center"
                        elif "right" in tail.lower():
                            align = "right"
                        sz_pt: Optional[float] = None
                        m_fs = re.search(r'font\s+["\'][^"\']*,(\d+(?:\.\d+)?)["\']', tail, re.IGNORECASE)
                        if m_fs:
                            sz_pt = float(m_fs.group(1))
                        pending_annots.append({
                            "type": "text",
                            "raw_coord": coord_kind,
                            "at": [xv, yv],
                            "text": cl_t,
                            "align": align,
                            "valign": "middle",
                            "color": col_t,
                            "size_pt": sz_pt,
                        })
                    else:
                        panel_todos.append(f"set label を手動調整してください: {rest}")

            elif cmd == "arrow":
                m_arr = re.match(
                    r"^arrow\s+(?:\d+\s+)?from\s+(?:(screen|graph|first)\s+)?([^,]+),\s*(\S+)\s+to\s+(?:(screen|graph|first)\s+)?([^,]+),\s*(\S+)(.*)$",
                    rest,
                    re.IGNORECASE,
                )
                if m_arr:
                    ck1 = (m_arr.group(1) or "first").lower()
                    x1, y1 = _eval_num_expr(m_arr.group(2), num_vars), _eval_num_expr(m_arr.group(3), num_vars)
                    x2, y2 = _eval_num_expr(m_arr.group(5), num_vars), _eval_num_expr(m_arr.group(6), num_vars)
                    tail = m_arr.group(7)
                    if None not in (x1, y1, x2, y2):
                        atype = "line" if "nohead" in tail.lower() else "arrow"
                        m_c = _RGB_RE.search(tail)
                        col_a = _normalize_color(m_c.group(1)) if m_c else None
                        m_lw = re.search(r"\blw\s+([0-9.]+)", tail, re.IGNORECASE)
                        lw_a = round(max(0.25, float(m_lw.group(1)) * _LW_SCALE_PT), 2) if m_lw else None
                        pending_annots.append({
                            "type": atype,
                            "raw_coord": ck1,
                            "from": [x1, y1],
                            "to": [x2, y2],
                            "color": col_a,
                            "lw": lw_a,
                        })
                    else:
                        panel_todos.append(f"set arrow を手動調整してください: {rest}")

            elif cmd == "object":
                obj_item, obj_notes = _parse_object_rect(rest, num_vars)
                panel_todos.extend(obj_notes)
                if obj_item is not None:
                    pending_annots.append(obj_item)

            elif cmd == "title" and len(toks) > 1:
                sv = _eval_str_expr(toks[1], str_vars, num_vars)
                raw_tt = sv if sv is not None else toks[1].strip("\"'")
                cl_tt, _, t_notes = _clean_latex_text(raw_tt)
                panel_todos.extend(t_notes)
                str_vars["__title__"] = cl_tt
            continue

        if low.startswith("plot ") or low.startswith("replot "):
            body = line[line.index(" ") + 1 :].strip()
            raw_items = [it for it in _split_top_level(body, ",") if it.strip()]
            panel_palette = [
                linetypes[k].color for k in sorted(linetypes.keys()) if linetypes[k].color
            ]
            eff_margins = _compute_panel_margins(
                screen_margins, origin, sub_size, aspect_ratio, width_mm, height_mm
            )
            p = PanelState(
                index=len(panels),
                margins=eff_margins,
                width_mm=width_mm,
                height_mm=None if (aspect_ratio is not None or isotropic) else height_mm,
                aspect_ratio=None if isotropic else aspect_ratio,
                isotropic=isotropic,
                border=border_mask,
                has_sub_placement=has_sub_placement,
                axes={k: AxisState(**vars(v)) for k, v in axes.items()},
                legend=dict(legend),
                palette=panel_palette,
                custom_cmaps={k: list(v) for k, v in custom_cmaps.items()},
                font_family=font_family,
                font_body=font_body,
                font_size_note=font_size_note,
                output_path=output_path,
                delimiter=delimiter,
                default_ps=default_ps,
                title=str_vars.get("__title__", ""),
                todos=list(global_todos if not panels else []) + list(panel_todos),
            )
            ml, mr, mt, mb = p.margins
            pw_f = max(mr - ml, 1e-6)
            ph_f = max(mt - mb, 1e-6)
            for an in pending_annots:
                a_copy = dict(an)
                rc = a_copy.pop("raw_coord")
                if rc == "screen":
                    a_copy["coord"] = "axes"
                    if "at" in a_copy:
                        sx, sy = a_copy["at"]
                        a_copy["at"] = [round((sx - ml) / pw_f, 3), round((sy - mb) / ph_f, 3)]
                        a_copy["note"] = "screen 座標を axes (0..1) 比率へ換算しました"
                    else:
                        for pk in ("from", "to"):
                            sx, sy = a_copy[pk]
                            a_copy[pk] = [round((sx - ml) / pw_f, 3), round((sy - mb) / ph_f, 3)]
                        a_copy["note"] = "screen 座標を axes (0..1) 比率へ換算しました"
                elif rc == "graph":
                    a_copy["coord"] = "axes"
                else:
                    a_copy["coord"] = "data"
                p.annotations.append(a_copy)
            pending_annots.clear()
            panel_todos.clear()

            for item_idx, raw_it in enumerate(raw_items):
                parsed_item, last_file, it_notes, kind = _parse_plot_item(
                    raw_it, last_file, str_vars, num_vars, user_funcs,
                    linetypes, style_lines, panel_palette, default_ps, default_box_width,
                    p.index, item_idx,
                )
                if parsed_item is None:
                    p.todos.extend(it_notes)
                    continue
                if kind == "colormap":
                    if cb_info["clim"] is not None:
                        parsed_item["clim"] = cb_info["clim"]
                    parsed_item["colorbar"] = cb_info["colorbar"]
                    parsed_item["colorbar_label"] = cb_info["colorbar_label"]
                    parsed_item["colorbar_unit"] = cb_info["colorbar_unit"]
                    parsed_item["colorbar_tick_step"] = cb_info["tick_step"]
                    if "imported" in p.custom_cmaps:
                        parsed_item["cmap"] = "imported"
                    p.colormap_items.append(parsed_item)
                elif kind == "vector":
                    p.vector_items.append(parsed_item)
                else:
                    p.series_items.append(parsed_item)

            panels.append(p)
            if not in_multiplot:
                break

    if not panels:
        empty = _make_blank_panel(0, width_mm, height_mm)
        empty.todos = global_todos + panel_todos + ["有効な plot 文が見つかりませんでした"]
        return [empty], ["有効な plot 文が見つかりませんでした"], None

    warnings: List[str] = list(global_todos)
    root_panels: List[PanelState] = [panels[0]]
    for p in panels[1:]:
        parent = (
            None
            if multiplot_layout is not None
            else next(
                (rp for rp in root_panels if _is_inside(p.margins, rp.margins, allow_overlap=p.has_sub_placement)),
                None,
            )
        )
        if parent is not None:
            ol, or_, ot, ob = parent.margins
            il, ir, it, ib = p.margins
            pw_f, ph_f = max(or_ - ol, 1e-6), max(ot - ob, 1e-6)
            raw_px, raw_py = (il - ol) / pw_f, (ib - ob) / ph_f
            raw_sw, raw_sh = (ir - il) / pw_f, (it - ib) / ph_f
            px = max(0.0, min(1.0, raw_px))
            py = max(0.0, min(1.0, raw_py))
            sw = max(0.05, min(1.0 - px, raw_sw))
            sh = max(0.05, min(1.0 - py, raw_sh))
            if any(abs(a - b) > 1e-3 for a, b in ((raw_px, px), (raw_py, py), (raw_sw, sw), (raw_sh, sh))):
                p.todos.append("インセット位置/サイズが親枠からはみ出すため [0, 1] 内にクランプしました（必要に応じて調整してください）")
            inset_dict: Dict[str, Any] = {
                "name": f"inset_{len(parent.insets) + 1}",
                "position": [round(px, 3), round(py, 3)],
                "size": [round(sw, 3), round(sh, 3)],
                "original_panel": p,
            }
            parent.insets.append(inset_dict)
            warnings.append(
                f"multiplot の重ね枠を [[inset]] として同一ファイル内に統合しました（inset_{len(parent.insets)}）"
            )
        else:
            root_panels.append(p)

    return root_panels, warnings, multiplot_layout

def _toml_str(val: str) -> str:
    if "\n" not in val and "\r" not in val:
        if ("\\" in val or '"' in val) and "'" not in val:
            return f"'{val}'"
        escaped = val.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    escaped = val.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n")
    return f'"{escaped}"'


def _toml_val(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        return f"{val:g}"
    if isinstance(val, list):
        return "[" + ", ".join(_toml_val(v) for v in val) + "]"
    if isinstance(val, dict):
        return _toml_inline(list(val.items()))
    return _toml_str(str(val))


def _toml_inline(pairs: List[Tuple[str, Any]]) -> str:
    return "{ " + ", ".join(f"{k} = {_toml_val(v)}" for k, v in pairs) + " }"


def _typed_key(val: Any) -> Tuple[str, str]:
    return (type(val).__name__, repr(val))


def _merge_series_by_rows(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    連続し、every(rows) と空/同一ラベル以外がすべて一致するデータ系列を
    rows = "1:3|4:7|8:11" の1系列へ統合する。
    """
    merged: List[Dict[str, Any]] = []
    _MATCH_KEYS = (
        "file", "x", "y", "x_err", "y_err",
        "x_axis", "y_axis", "style", "linestyle",
        "marker", "marker_size_pt", "marker_every", "marker_count",
        "box_width", "fill_alpha", "lw", "color",
    )
    for cur in items:
        if merged and not cur["is_func"] and not merged[-1]["is_func"]:
            prev = merged[-1]
            same_props = all(prev.get(k) == cur.get(k) for k in _MATCH_KEYS)
            both_have_rows = bool(prev.get("rows")) and bool(cur.get("rows"))
            lbl_ok = (not cur.get("label")) or (cur.get("label") == prev.get("label"))
            if same_props and both_have_rows and lbl_ok:
                prev["rows"] = f"{prev['rows']}|{cur['rows']}"
                prev_notes = list(prev.get("notes", []))
                for n in cur.get("notes", []):
                    if n not in prev_notes:
                        prev_notes.append(n)
                prev["notes"] = prev_notes
                continue
        copy_item = dict(cur)
        copy_item["notes"] = list(cur.get("notes", []))
        merged.append(copy_item)
    return merged


def _prepare_series_dict(
    s: Dict[str, Any],
    delimiter: Optional[str],
    include_axes: bool = True,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {"is_func": bool(s["is_func"])}
    if s["is_func"]:
        out["func"] = s["func"]
    else:
        f = s["file"] or ""
        out["file"] = f
        if delimiter and delimiter != "auto":
            ext = Path(f).suffix.lower()
            if not ((ext == ".csv" and delimiter == "comma") or (ext == ".tsv" and delimiter == "tab")):
                out["delimiter"] = delimiter
        for k in ("x", "y", "x_err", "y_err", "rows"):
            if s.get(k) is not None:
                out[k] = s[k]
    if include_axes:
        out["x_axis"] = s.get("x_axis", "x")
        out["y_axis"] = s.get("y_axis", "y")
    out["style"] = s["style"]
    out["linestyle"] = s.get("linestyle", "solid")
    for k in ("marker", "marker_every", "marker_count", "box_width", "fill_alpha", "color", "lw", "marker_size_pt"):
        if s.get(k) is not None:
            out[k] = s[k]
    if s.get("label"):
        out["label"] = s["label"]
    return out


def _extract_defaults(
    series_dicts: List[Dict[str, Any]],
    child_series_groups: List[List[Dict[str, Any]]],
    inherited_defaults: Dict[str, Any],
    allow_axes: bool,
) -> Dict[str, Any]:
    extracted: Dict[str, Any] = {}
    if len(series_dicts) < 2:
        return extracted

    for k in _DEFAULT_KEY_ORDER:
        if not allow_axes and k in ("x_axis", "y_axis"):
            continue
        is_data_only = k in _DATA_ONLY_DEF_KEYS
        elig = [d for d in series_dicts if (not is_data_only or not d["is_func"])]
        if len(elig) < 2:
            continue

        if k in ("x_axis", "y_axis"):
            all_elig = elig
        else:
            all_elig = list(elig)
            for grp in child_series_groups:
                all_elig.extend(d for d in grp if (not is_data_only or not d["is_func"]))

        # いずれかの系列（子インセット含む）が未指定なら、意図しない継承を防ぐためスキップ
        if any(d.get(k) is None for d in all_elig):
            continue

        counts = Counter(_typed_key(d[k]) for d in elig)
        best_tk, best_cnt = counts.most_common(1)[0]
        best_val = next(d[k] for d in elig if _typed_key(d[k]) == best_tk)

        if k in _ALL_EQUAL_ONLY_KEYS:
            if best_cnt != len(elig):
                continue
        else:
            if best_cnt < 2 or best_cnt < len(elig) * 0.5:
                continue

        # 親 defaults または組み込み既定値と同じなら再宣言不要
        if k in inherited_defaults:
            if _typed_key(inherited_defaults[k]) == best_tk:
                continue
        elif k in _SERIES_BUILTIN_DEFAULTS and _typed_key(_SERIES_BUILTIN_DEFAULTS[k]) == best_tk:
            continue

        extracted[k] = best_val

    return extracted


def _format_series_inline(
    d: Dict[str, Any],
    eff_defaults: Dict[str, Any],
    include_axes: bool,
) -> str:
    pairs: List[Tuple[str, Any]] = []
    if d["is_func"]:
        pairs.append(("func", d["func"]))
    else:
        for k in ("file", "delimiter", "x", "y", "x_err", "y_err", "rows"):
            if k not in d:
                continue
            if k in eff_defaults and _typed_key(eff_defaults[k]) == _typed_key(d[k]):
                continue
            pairs.append((k, d[k]))

    if include_axes:
        for ak in ("x_axis", "y_axis"):
            cur_v = d.get(ak, _SERIES_BUILTIN_DEFAULTS[ak])
            eff_v = eff_defaults.get(ak, _SERIES_BUILTIN_DEFAULTS[ak])
            if cur_v != eff_v:
                pairs.append((ak, cur_v))

    for sk in ("style", "linestyle"):
        cur_v = d.get(sk, _SERIES_BUILTIN_DEFAULTS[sk])
        eff_v = eff_defaults.get(sk, _SERIES_BUILTIN_DEFAULTS[sk])
        if cur_v != eff_v:
            pairs.append((sk, cur_v))

    for k in ("marker", "marker_size_pt", "marker_every", "marker_count", "box_width", "fill_alpha", "lw", "color"):
        if k not in d:
            continue
        if k in eff_defaults and _typed_key(eff_defaults[k]) == _typed_key(d[k]):
            continue
        pairs.append((k, d[k]))

    if d.get("label"):
        pairs.append(("label", d["label"]))

    return _toml_inline(pairs)


def _axis_pairs(
    ax: AxisState,
    is_inset: bool,
    parent_scale: str = "linear",
) -> List[Tuple[str, Any]]:
    pairs: List[Tuple[str, Any]] = []
    if ax.label:
        pairs.append(("label", ax.label))
    if ax.unit:
        pairs.append(("unit", ax.unit))
    if is_inset:
        if ax.scale != "linear" or parent_scale != "linear":
            pairs.append(("scale", ax.scale))
    elif ax.scale != "linear":
        pairs.append(("scale", ax.scale))
    if ax.lim is not None:
        pairs.append(("lim", ax.lim))
    if ax.tick_values is not None:
        pairs.append(("tick_values", ax.tick_values))
        if ax.tick_labels is not None:
            pairs.append(("tick_labels", ax.tick_labels))
    elif ax.tick_step is not None:
        pairs.append(("tick_step", ax.tick_step))
    if isinstance(ax.minor_ticks, int) and not isinstance(ax.minor_ticks, bool):
        pairs.append(("minor_ticks", ax.minor_ticks))
    elif is_inset:
        if ax.minor_ticks:
            pairs.append(("minor_ticks", True))
    elif not ax.minor_ticks:
        pairs.append(("minor_ticks", False))
    if ax.grid != "none":
        pairs.append(("grid", ax.grid))
    if ax.scale == "log" and ax.log_format != "power":
        pairs.append(("log_format", ax.log_format))
    if ax.zero_line is True:
        pairs.append(("zero_line", True))
    elif isinstance(ax.zero_line, dict) and ax.zero_line.get("enabled", True):
        pairs.append(("zero_line", ax.zero_line))
    return pairs


def _format_colormap_inline(cm: Dict[str, Any]) -> str:
    pairs: List[Tuple[str, Any]] = [("file", cm["file"])]
    if cm.get("is_matrix"):
        if not cm.get("is_binary"):
            pairs.append(("format", "matrix"))
    else:
        u = cm.get("using", [])
        pairs.append(("x", u[0] if len(u) >= 1 else 1))
        pairs.append(("y", u[1] if len(u) >= 2 else 2))
        pairs.append(("z", u[2] if len(u) >= 3 else 3))
    if cm.get("cmap"):
        pairs.append(("cmap", cm["cmap"]))
    if cm.get("clim") is not None:
        pairs.append(("clim", cm["clim"]))
    if not cm.get("colorbar", True):
        pairs.append(("colorbar", False))
    if cm.get("colorbar_label"):
        pairs.append(("colorbar_label", cm["colorbar_label"]))
    if cm.get("colorbar_unit"):
        pairs.append(("colorbar_unit", cm["colorbar_unit"]))
    if cm.get("colorbar_tick_step") is not None:
        pairs.append(("colorbar_tick_step", cm["colorbar_tick_step"]))
    return _toml_inline(pairs)


def _format_vector_inline(vc: Dict[str, Any]) -> str:
    pairs: List[Tuple[str, Any]] = [("file", vc["file"])]
    for k in ("x", "y", "u", "v"):
        pairs.append((k, vc[k]))
    if vc.get("color"):
        pairs.append(("color", vc["color"]))
    if vc.get("lw") is not None:
        pairs.append(("lw", vc["lw"]))
    return _toml_inline(pairs)


def _format_annot_inline(a: Dict[str, Any]) -> str:
    pairs: List[Tuple[str, Any]] = [("type", a["type"])]
    if a.get("coord", "data") != "data":
        pairs.append(("coord", a["coord"]))
    if a["type"] == "text":
        pairs.append(("at", a["at"]))
        pairs.append(("text", a["text"]))
        if a.get("align", "left") != "left":
            pairs.append(("align", a["align"]))
        if a.get("valign", "bottom") != "bottom":
            pairs.append(("valign", a["valign"]))
        if a.get("size_pt") is not None:
            pairs.append(("size_pt", a["size_pt"]))
    elif a["type"] == "rect":
        pairs.append(("from", a["from"]))
        pairs.append(("to", a["to"]))
        if a.get("fill") is not None:
            pairs.append(("fill", a["fill"]))
            pairs.append(("fill_alpha", a.get("fill_alpha", 0.2)))
        if not a.get("stroke", True):
            pairs.append(("stroke", False))
        if a.get("linestyle") is not None and a["linestyle"] != "solid":
            pairs.append(("linestyle", a["linestyle"]))
        if a.get("lw") is not None:
            pairs.append(("lw", a["lw"]))
    else:
        pairs.append(("from", a["from"]))
        pairs.append(("to", a["to"]))
        if a.get("linestyle") is not None and a["linestyle"] != "solid":
            pairs.append(("linestyle", a["linestyle"]))
        if a.get("lw") is not None:
            pairs.append(("lw", a["lw"]))
    if a.get("color"):
        pairs.append(("color", a["color"]))
    return _toml_inline(pairs)


def _legend_pairs(leg: Dict[str, Any]) -> List[Tuple[str, Any]]:
    if not leg.get("enabled", True):
        return [("enabled", False)]
    pairs: List[Tuple[str, Any]] = []
    if leg.get("position", "auto") != "auto":
        pairs.append(("position", leg["position"]))
    if leg.get("label_side", "left") != "left":
        pairs.append(("label_side", leg["label_side"]))
    if leg.get("label_align", "left") != "left":
        pairs.append(("label_align", leg["label_align"]))
    if not leg.get("frame", True):
        pairs.append(("frame", False))
    if leg.get("fill") is not None and str(leg["fill"]).strip().upper() != "#FFFFFF":
        pairs.append(("fill", leg["fill"]))
    if leg.get("fill_alpha") is not None:
        pairs.append(("fill_alpha", float(leg["fill_alpha"])))
    return pairs


def _collect_unique_todos(
    p: PanelState,
    merged_root_series: List[Dict[str, Any]],
    prepared_insets: List[Dict[str, Any]],
    *,
    check_units: bool = True,
) -> List[str]:
    raw_todos: List[str] = []
    if p.font_size_note:
        raw_todos.append(p.font_size_note)
    raw_todos.extend(p.todos)

    for ax_name in ("x", "y", "x2", "y2"):
        ax = p.axes[ax_name]
        if ax_name in ("x2", "y2") and not ax.enabled:
            continue
        if check_units and not ax.unit:
            raw_todos.append(f"axes.{ax_name} の単位が未指定です（無次元なら unit = \"-\" を追加）")
        if ax.lim is None and ax.lim_todo:
            raw_todos.append(ax.lim_todo)
        if ax.tick_values is None and ax.tick_step is None and ax.tick_todo:
            raw_todos.append(f"axes.{ax_name}: {ax.tick_todo}")

    for cm in p.colormap_items:
        raw_todos.extend(cm.get("notes", []))
        if cm.get("colorbar", True) and not cm.get("colorbar_unit"):
            raw_todos.append("colormap の colorbar_unit が未指定です（無次元なら \"-\" を追加）")
    for vc in p.vector_items:
        raw_todos.extend(vc.get("notes", []))
    for s in merged_root_series:
        raw_todos.extend(s.get("notes", []))
    for a in p.annotations:
        if a.get("note"):
            raw_todos.append(a["note"])

    for pin in prepared_insets:
        sub_p: PanelState = pin["sub_p"]
        for td in sub_p.todos:
            raw_todos.append(f"({pin['name']}) {td}")
        for cm in sub_p.colormap_items:
            raw_todos.extend(cm.get("notes", []))
        for vc in sub_p.vector_items:
            raw_todos.extend(vc.get("notes", []))
        for s in pin["merged_series"]:
            raw_todos.extend(s.get("notes", []))
        for a in sub_p.annotations:
            if a.get("note"):
                raw_todos.append(a["note"])

    return list(dict.fromkeys(raw_todos))


def _prepare_panel_data(p: PanelState) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    merged_root = _merge_series_by_rows(p.series_items)
    root_dicts = [_prepare_series_dict(s, p.delimiter, include_axes=True) for s in merged_root]

    prepared_insets: List[Dict[str, Any]] = []
    for ins in p.insets:
        sub_p: PanelState = ins["original_panel"]
        merged_sub = _merge_series_by_rows(sub_p.series_items)
        sub_dicts = [_prepare_series_dict(s, sub_p.delimiter, include_axes=False) for s in merged_sub]
        prepared_insets.append({
            "name": ins["name"],
            "position": ins["position"],
            "size": ins["size"],
            "sub_p": sub_p,
            "merged_series": merged_sub,
            "series_dicts": sub_dicts,
        })

    child_groups = [pin["series_dicts"] for pin in prepared_insets if pin["series_dicts"]]
    root_defaults = _extract_defaults(root_dicts, child_groups, inherited_defaults={}, allow_axes=True)
    return root_dicts, prepared_insets, root_defaults


def _emit_insets_lines(
    lines: List[str],
    p: PanelState,
    prepared_insets: List[Dict[str, Any]],
    root_defaults: Dict[str, Any],
) -> None:
    for pin in prepared_insets:
        sub_p: PanelState = pin["sub_p"]
        sub_dicts: List[Dict[str, Any]] = pin["series_dicts"]
        has_own = bool(sub_dicts or sub_p.colormap_items or sub_p.vector_items)

        inherited_for_inset = {k: v for k, v in root_defaults.items() if k not in ("x_axis", "y_axis")}
        inset_defaults = (
            _extract_defaults(sub_dicts, [], inherited_defaults=inherited_for_inset, allow_axes=False)
            if sub_dicts
            else {}
        )
        eff_inset_defaults = {**inherited_for_inset, **inset_defaults}

        lines.append("[[inset]]")
        lines.append(f'name = "{pin["name"]}"')
        lines.append(f"position = {_toml_val(pin['position'])}")
        lines.append(f"size = {_toml_val(pin['size'])}")
        if sub_p.border is not None and sub_p.border != 15:
            lines.append(f"border = {sub_p.border}")
        if inset_defaults:
            def_pairs = [(k, inset_defaults[k]) for k in _DEFAULT_KEY_ORDER if k in inset_defaults]
            lines.append(f"defaults = {_toml_inline(def_pairs)}")

        ix_pairs = _axis_pairs(sub_p.axes["x"], is_inset=True, parent_scale=p.axes["x"].scale)
        iy_pairs = _axis_pairs(sub_p.axes["y"], is_inset=True, parent_scale=p.axes["y"].scale)
        ax_inline_parts: List[str] = []
        if ix_pairs:
            ax_inline_parts.append(f"x = {_toml_inline(ix_pairs)}")
        if iy_pairs:
            ax_inline_parts.append(f"y = {_toml_inline(iy_pairs)}")
        if ax_inline_parts:
            lines.append("axes = { " + ", ".join(ax_inline_parts) + " }")

        if has_own:
            if sub_p.colormap_items:
                lines.append("colormap = [")
                for cm in sub_p.colormap_items:
                    lines.append(f"  {_format_colormap_inline(cm)},")
                lines.append("]")
            if sub_p.vector_items:
                lines.append("vector = [")
                for vc in sub_p.vector_items:
                    lines.append(f"  {_format_vector_inline(vc)},")
                lines.append("]")
            if sub_dicts:
                lines.append("series = [")
                for d in sub_dicts:
                    lines.append(f"  {_format_series_inline(d, eff_inset_defaults, include_axes=False)},")
                lines.append("]")
            if sub_p.annotations:
                lines.append("annotate = [")
                for a in sub_p.annotations:
                    lines.append(f"  {_format_annot_inline(a)},")
                lines.append("]")
            if sub_p.legend["enabled"] and any(s.get("label") for s in pin["merged_series"]):
                ileg_pairs = _legend_pairs(sub_p.legend)
                lines.append(f"legend = {_toml_inline(ileg_pairs) if ileg_pairs else '{ enabled = true }'}")
        else:
            lines.append("zoom_box = false")
            lines.append("connectors = false")
        lines.append("")


def render_panel_toml(p: PanelState, source_plt: Path, output_override: Optional[str] = None) -> str:
    merged_root = _merge_series_by_rows(p.series_items)
    root_dicts, prepared_insets, root_defaults = _prepare_panel_data(p)
    unique_todos = _collect_unique_todos(p, merged_root, prepared_insets)

    lines: List[str] = [
        f"# felplot import-gnuplot で変換: {source_plt.name}（lw ≈ 0.5 pt/lw, ps ≈ 3.6 pt/ps 換算）",
    ]
    for td in unique_todos:
        lines.append(f"# TODO: {td}")
    lines.append("")

    # [figure]
    lines.append("[figure]")
    lines.append(f"width_mm = {p.width_mm:g}")
    if p.isotropic:
        lines.append("isotropic = true")
    elif p.aspect_ratio is not None:
        lines.append(f"aspect_ratio = {p.aspect_ratio:g}")
    elif p.height_mm is not None:
        lines.append(f"height_mm = {p.height_mm:g}")
    if p.border is not None and p.border != 15:
        lines.append(f"border = {p.border}")
    if p.font_family != "serif":
        lines.append(f'font_family = "{p.font_family}"')
    if p.font_body:
        lines.append(f"# font_body = {_toml_str(p.font_body)}")
    if p.title:
        lines.append(f"title = {_toml_str(p.title)}")
    if p.palette:
        lines.append(f"palette = {_toml_val(p.palette)}")
    out_val = output_override or p.output_path or f"{source_plt.stem}.pdf"
    lines.append(f"output = {_toml_str(out_val)}")
    lines.append("")

    # [defaults]
    if root_defaults:
        lines.append("[defaults]")
        for k in _DEFAULT_KEY_ORDER:
            if k in root_defaults:
                lines.append(f"{k} = {_toml_val(root_defaults[k])}")
        lines.append("")

    # [axes]
    lines.append("[axes]")
    for ax_name in ("x", "y", "x2", "y2"):
        ax = p.axes[ax_name]
        if ax_name in ("x2", "y2") and not ax.enabled:
            continue
        pairs = _axis_pairs(ax, is_inset=False)
        if pairs:
            lines.append(f"{ax_name} = {_toml_inline(pairs)}")
        elif ax_name in ("x2", "y2"):
            lines.append(f"{ax_name} = {{ enabled = true }}")
    lines.append("")

    # [colormaps.*]
    for cname, stops in p.custom_cmaps.items():
        stops_inline = ", ".join(f'[{pos:g}, "{col}"]' for pos, col in stops)
        lines.append(f"[colormaps.{cname}]")
        lines.append(f"stops = [{stops_inline}]")
        lines.append("")

    # [legend]
    leg_pairs = _legend_pairs(p.legend)
    if leg_pairs:
        lines.append("[legend]")
        for k, v in leg_pairs:
            lines.append(f"{k} = {_toml_val(v)}")
        lines.append("")

    # [plot]
    if p.colormap_items or p.vector_items or root_dicts or p.annotations:
        lines.append("[plot]")
        if p.colormap_items:
            lines.append("colormap = [")
            for cm in p.colormap_items:
                lines.append(f"  {_format_colormap_inline(cm)},")
            lines.append("]")
        if p.vector_items:
            lines.append("vector = [")
            for vc in p.vector_items:
                lines.append(f"  {_format_vector_inline(vc)},")
            lines.append("]")
        if root_dicts:
            lines.append("series = [")
            for d in root_dicts:
                lines.append(f"  {_format_series_inline(d, root_defaults, include_axes=True)},")
            lines.append("]")
        if p.annotations:
            lines.append("annotate = [")
            for a in p.annotations:
                lines.append(f"  {_format_annot_inline(a)},")
            lines.append("]")
        lines.append("")

    # [[inset]]
    _emit_insets_lines(lines, p, prepared_insets, root_defaults)
    return "\n".join(lines)


def render_multiplot_toml(
    panels: List[PanelState],
    layout_rc: Tuple[int, int],
    source_plt: Path,
    output_override: Optional[str] = None,
) -> str:
    first = panels[0]
    rows, cols = layout_rc
    all_todos: List[str] = []
    merged_by_panel: List[List[Dict[str, Any]]] = []
    dicts_by_panel: List[List[Dict[str, Any]]] = []

    for idx, p in enumerate(panels, start=1):
        mp = _merge_series_by_rows(p.series_items)
        pd = [_prepare_series_dict(s, p.delimiter, include_axes=True) for s in mp]
        merged_by_panel.append(mp)
        dicts_by_panel.append(pd)
        for td in _collect_unique_todos(p, mp, []):
            all_todos.append(f"(panel_{idx}) {td}")
    unique_todos = list(dict.fromkeys(all_todos))

    # 全パネルに共通のカスタムカラーマップ
    merged_cmaps: Dict[str, List[Tuple[float, str]]] = {}
    for p in panels:
        merged_cmaps.update(p.custom_cmaps)

    lines: List[str] = [
        f"# felplot import-gnuplot で変換: {source_plt.name}（multiplot layout {rows},{cols} -> [layout]/[[panel]]）",
    ]
    for td in unique_todos:
        lines.append(f"# TODO: {td}")
    lines.append("")

    # [figure]
    lines.append("[figure]")
    lines.append(f"width_mm = {first.width_mm:g}")
    if first.font_family != "serif":
        lines.append(f'font_family = "{first.font_family}"')
    if first.font_body:
        lines.append(f"# font_body = {_toml_str(first.font_body)}")
    if first.palette:
        lines.append(f"palette = {_toml_val(first.palette)}")
    out_val = output_override or first.output_path or f"{source_plt.stem}.pdf"
    lines.append(f"output = {_toml_str(out_val)}")
    lines.append("")

    # [layout]
    lines.append("[layout]")
    lines.append(f"rows = {rows}")
    lines.append(f"cols = {cols}")
    lines.append("align_axes = true")
    lines.append('labels = "auto"')
    lines.append("")

    # [colormaps.*]
    for cname, stops in merged_cmaps.items():
        stops_inline = ", ".join(f'[{pos:g}, "{col}"]' for pos, col in stops)
        lines.append(f"[colormaps.{cname}]")
        lines.append(f"stops = [{stops_inline}]")
        lines.append("")

    # [[panel]]
    for idx, (p, p_dicts) in enumerate(zip(panels, dicts_by_panel), start=1):
        p_defaults = _extract_defaults(p_dicts, [], inherited_defaults={}, allow_axes=True)
        lines.append("[[panel]]")
        lines.append(f'name = "panel_{idx}"')
        if p.title:
            lines.append(f"title = {_toml_str(p.title)}")
        if p.isotropic:
            lines.append("isotropic = true")
        elif p.aspect_ratio is not None:
            lines.append(f"aspect_ratio = {p.aspect_ratio:g}")
        if p.border is not None and p.border != 15:
            lines.append(f"border = {p.border}")
        if p_defaults:
            def_pairs = [(k, p_defaults[k]) for k in _DEFAULT_KEY_ORDER if k in p_defaults]
            lines.append(f"defaults = {_toml_inline(def_pairs)}")

        ax_inline_parts: List[str] = []
        for ax_name in ("x", "y", "x2", "y2"):
            ax = p.axes[ax_name]
            if ax_name in ("x2", "y2") and not ax.enabled:
                continue
            pairs = _axis_pairs(ax, is_inset=False)
            if pairs:
                ax_inline_parts.append(f"{ax_name} = {_toml_inline(pairs)}")
            elif ax_name in ("x2", "y2"):
                ax_inline_parts.append(f"{ax_name} = {{ enabled = true }}")
        if ax_inline_parts:
            lines.append("axes = { " + ", ".join(ax_inline_parts) + " }")

        leg_pairs = _legend_pairs(p.legend)
        if leg_pairs:
            lines.append(f"legend = {_toml_inline(leg_pairs)}")

        if p.colormap_items:
            lines.append("colormap = [")
            for cm in p.colormap_items:
                lines.append(f"  {_format_colormap_inline(cm)},")
            lines.append("]")
        if p.vector_items:
            lines.append("vector = [")
            for vc in p.vector_items:
                lines.append(f"  {_format_vector_inline(vc)},")
            lines.append("]")
        if p_dicts:
            lines.append("series = [")
            for d in p_dicts:
                lines.append(f"  {_format_series_inline(d, p_defaults, include_axes=True)},")
            lines.append("]")
        if p.annotations:
            lines.append("annotate = [")
            for a in p.annotations:
                lines.append(f"  {_format_annot_inline(a)},")
            lines.append("]")
        lines.append("")

    return "\n".join(lines)


def import_gnuplot_file(plt_path: Path, output_toml: Optional[Path] = None) -> Tuple[List[Path], List[str]]:
    resolved = plt_path.resolve()
    if not resolved.exists():
        raise SystemExit(f"エラー: .plt ファイルが見つかりません: {resolved}")

    panels, warnings, multiplot_layout = parse_gnuplot_script(resolved)
    base_out = output_toml.resolve() if output_toml is not None else resolved.with_suffix(".toml")
    base_out.parent.mkdir(parents=True, exist_ok=True)

    written: List[Path] = []
    if len(panels) == 1:
        base_out.write_text(render_panel_toml(panels[0], resolved), encoding="utf-8")
        written.append(base_out)
    elif multiplot_layout is not None:
        base_out.write_text(render_multiplot_toml(panels, multiplot_layout, resolved), encoding="utf-8")
        written.append(base_out)
        warnings.append(
            f"multiplot layout {multiplot_layout[0]},{multiplot_layout[1]} を 1 ファイル（[layout] + [[panel]]）として出力しました"
        )
    else:
        for idx, p in enumerate(panels, start=1):
            ml, mr, _, _ = p.margins
            panel_out = base_out.with_name(f"{base_out.stem}_p{idx}.toml")
            panel_pdf = f"{base_out.stem}_p{idx}.pdf"
            if mr - ml < 0.65:
                p.width_mm = round(max(65.0, p.width_mm * (mr - ml) * 1.2), 1)
            panel_out.write_text(render_panel_toml(p, resolved, output_override=panel_pdf), encoding="utf-8")
            written.append(panel_out)

    return written, warnings