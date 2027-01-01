from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Tuple, Union
from .math_tex import convert_text_with_math


_UNIT_IN_LABEL_RE = re.compile(r"(\[[^\[\]]+\]|\([^()]+\))\s*$")


@dataclass
class AxisSpec:
    lo: float
    hi: float
    t_lo: float
    t_hi: float
    scale: str
    grid: str
    step: float
    ticks: List[Dict[str, Any]]
    minor_values: List[float]
    minor_t_values: List[float]
    is_custom_lim: bool = False
    is_custom_step: bool = False
    manual: bool = False
    reversed: bool = False

    def in_domain(self, v: float) -> bool:
        if not math.isfinite(v):
            return False
        if self.scale == "log":
            return v > 0.0
        return True

    def transform(self, v: float) -> float:
        if self.scale == "log":
            return math.log10(v)
        return v

    def inverse_transform(self, tv: float) -> float:
        if self.scale == "log":
            return 10.0 ** tv
        return tv

    def to_norm(self, v: float) -> float:
        span = self.t_hi - self.t_lo
        if span == 0.0:
            return 0.0
        u = (self.transform(v) - self.t_lo) / span
        return (1.0 - u) if self.reversed else u

    def norm_to_data(self, n: float) -> float:
        u = (1.0 - n) if self.reversed else n
        return self.inverse_transform(self.t_lo + u * (self.t_hi - self.t_lo))

def nice_step(span: float, target_ticks: int) -> float:
    if span <= 0:
        return 1.0
    raw = span / max(target_ticks - 1, 1)
    mag = 10.0 ** math.floor(math.log10(raw))
    norm = raw / mag
    if norm <= 1.2:
        nice = 1.0
    elif norm <= 2.2:
        nice = 2.0
    elif norm <= 3.0:
        nice = 2.5
    elif norm <= 6.0:
        nice = 5.0
    else:
        nice = 10.0
    return nice * mag


def format_tick_value(val: float, step: float) -> str:
    if abs(val) < abs(step) * 1e-9:
        return "0"
    if abs(step) >= 1e-4 and max(abs(val), abs(step)) < 1e6:
        if step >= 1.0 and abs(step - round(step)) < 1e-9:
            dec = 0
        else:
            dec = max(0, -math.floor(math.log10(abs(step))) + 1)
        s = f"{round(val, dec):.{dec}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        if s == "-0":
            s = "0"
    else:
        s = f"{val:.4g}"
    return s.replace("-", "\u2212")  # 正しいマイナス記号 −


def format_log_tick(exp: int, log_format: str = "power") -> str:
    if log_format == "plain" and -3 <= exp <= 3:
        if exp >= 0:
            return str(10 ** exp)
        return f"{10.0 ** exp:.{-exp}f}"
    exp_str = str(exp).replace("-", "\u2212")  # 正しいマイナス記号 −
    return f"#pow([10], [{exp_str}])"


def _minor_subdivisions(step: float) -> int:
    mag = 10.0 ** math.floor(math.log10(step))
    norm = step / mag
    if abs(norm - 2.0) < 1e-6:
        return 4
    if abs(norm - 1.0) < 1e-6 or abs(norm - 2.5) < 1e-6 or abs(norm - 5.0) < 1e-6:
        return 5
    return 2


def _resolve_minor_sub(minor_ticks: Union[bool, int], auto_sub: int) -> int:
    """gnuplot準拠: True=自動 / False・0・1=非表示 / N>=2=主目盛間をN等分(N-1本)。"""
    if isinstance(minor_ticks, bool):
        return auto_sub if minor_ticks else 0
    if isinstance(minor_ticks, int):
        return minor_ticks if minor_ticks >= 2 else 0
    return auto_sub if minor_ticks else 0


def _compute_log_minors(
    t_lo: float,
    t_hi: float,
    dec_step: int,
    major_t_vals: List[float],
    minor_ticks: Union[bool, int],
    tol: float = 1e-9,
) -> Tuple[List[float], List[float]]:
    if isinstance(minor_ticks, bool):
        if not minor_ticks:
            return [], []
        mode_n: Optional[int] = None
    elif isinstance(minor_ticks, int):
        if minor_ticks < 2:
            return [], []
        mode_n = minor_ticks
    else:
        return [], []

    minor_values: List[float] = []
    minor_t_values: List[float] = []

    def _append_t(tmv: float) -> None:
        if t_lo + tol < tmv < t_hi - tol:
            if not any(abs(tmv - maj) < 1e-6 for maj in major_t_vals):
                minor_values.append(10.0 ** tmv)
                minor_t_values.append(tmv)

    if dec_step == 1 and (mode_n is None or mode_n == 10):
        k_lo = math.floor(t_lo)
        k_hi = math.ceil(t_hi)
        for k in range(k_lo, k_hi + 1):
            base = 10.0 ** k
            for m in range(2, 10):
                mv = m * base
                tmv = math.log10(mv)
                if t_lo + tol < tmv < t_hi - tol:
                    if not any(abs(tmv - maj) < 1e-6 for maj in major_t_vals):
                        minor_values.append(mv)
                        minor_t_values.append(tmv)
    elif mode_n is None:
        # decadeステップが2以上の自動設定時は中間の10の冪乗のみ補助目盛に置く
        k_lo = math.ceil(t_lo + tol)
        k_hi = math.floor(t_hi - tol)
        for k in range(k_lo, k_hi + 1):
            _append_t(float(k))
    else:
        # 明示指定 N>=2（10以外、または dec_step>=2）は対数空間で主目盛間を N 等分
        mstep = float(dec_step) / float(mode_n)
        anchor = major_t_vals[0] if major_t_vals else float(math.floor(t_lo))
        m_first = math.floor((t_lo - anchor) / mstep)
        m_last = math.ceil((t_hi - anchor) / mstep)
        for idx in range(m_first, m_last + 1):
            _append_t(anchor + idx * mstep)

    return minor_values, minor_t_values


def _compute_log_step(span_dec: float, target_ticks: int) -> int:
    if span_dec <= max(6.0, float(target_ticks) + 1.0):
        return 1
    if span_dec <= 12.0:
        return 2
    if span_dec <= 18.0:
        return 3
    if span_dec <= 24.0:
        return 4
    raw = math.ceil(span_dec / max(target_ticks, 5))
    return max(5, int(math.ceil(raw / 5.0) * 5))


def _compute_log_axis(
    vmin: float,
    vmax: float,
    lim: Optional[List[float]],
    target_ticks: int,
    tick_step: Optional[float],
    minor_ticks: Union[bool, int],
    grid: str,
    log_format: str,
) -> AxisSpec:
    is_custom_lim = lim is not None
    is_custom_step = tick_step is not None

    if is_custom_lim:
        assert lim is not None
        lo, hi = float(lim[0]), float(lim[1])
        if lo <= 0.0 or hi <= 0.0 or lo >= hi:
            raise SystemExit(
                f"エラー: 対数軸の lim は正の値かつ [最小 < 最大] で指定してください（指定値: {lim}）。"
            )
        t_lo = math.log10(lo)
        t_hi = math.log10(hi)
    else:
        if vmin <= 0.0 or vmax <= 0.0:
            raise SystemExit("エラー: 対数軸に正の有効データがありません。")
        if vmin == vmax:
            exp_lo = math.floor(math.log10(vmin)) - 1
            exp_hi = math.ceil(math.log10(vmax)) + 1
        else:
            exp_lo = math.floor(math.log10(vmin) + 1e-12)
            exp_hi = math.ceil(math.log10(vmax) - 1e-12)
            if exp_lo == exp_hi:
                exp_hi = exp_lo + 1
        t_lo = float(exp_lo)
        t_hi = float(exp_hi)
        lo = 10.0 ** t_lo
        hi = 10.0 ** t_hi

    span_dec = t_hi - t_lo
    if tick_step is not None:
        dec_step = max(1, int(round(tick_step)))
    else:
        dec_step = _compute_log_step(span_dec, target_ticks)

    tol = 1e-9
    e_first = int(math.ceil((t_lo - tol) / dec_step) * dec_step)
    e_last = int(math.floor((t_hi + tol) / dec_step) * dec_step)

    ticks: List[Dict[str, Any]] = []
    if e_first <= e_last:
        for exp in range(e_first, e_last + 1, dec_step):
            val = 10.0 ** exp
            ticks.append({
                "value": val,
                "t_value": float(exp),
                "label": format_log_tick(exp, log_format),
            })
    else:
        # 例: lim = [2, 8] のように10の冪乗を含まない狭い対数範囲へのフォールバック
        k_lo = math.floor(t_lo)
        k_hi = math.ceil(t_hi)
        for mult_set in ((1, 2, 5), (1, 2, 3, 4, 5, 6, 7, 8, 9)):
            cand: List[Dict[str, Any]] = []
            for k in range(k_lo, k_hi + 1):
                for m in mult_set:
                    mv = m * (10.0 ** k)
                    tmv = math.log10(mv)
                    if t_lo - tol <= tmv <= t_hi + tol:
                        cand.append({
                            "value": mv,
                            "t_value": tmv,
                            "label": format_tick_value(mv, 10.0 ** k),
                        })
            if len(cand) >= 2:
                ticks = cand
                break
        if not ticks:
            for val in (lo, hi):
                ticks.append({
                    "value": val,
                    "t_value": math.log10(val),
                    "label": f"{val:.3g}",
                })

    major_t_vals = [float(t["t_value"]) for t in ticks]
    minor_values, minor_t_values = _compute_log_minors(
        t_lo=t_lo,
        t_hi=t_hi,
        dec_step=dec_step,
        major_t_vals=major_t_vals,
        minor_ticks=minor_ticks,
        tol=tol,
    )

    return AxisSpec(
        lo=lo,
        hi=hi,
        t_lo=t_lo,
        t_hi=t_hi,
        scale="log",
        grid=grid,
        step=float(dec_step),
        ticks=ticks,
        minor_values=minor_values,
        minor_t_values=minor_t_values,
        is_custom_lim=is_custom_lim,
        is_custom_step=is_custom_step,
    )

_PURE_NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)$")


def _format_auto_tick(val: float, scale: str, log_format: str) -> str:
    if scale == "log" and val > 0.0:
        exp = math.log10(val)
        if abs(exp - round(exp)) < 1e-9:
            return format_log_tick(int(round(exp)), log_format)
    if abs(val) < 1e-12:
        return "0"
    return f"{val:g}".replace("-", "\u2212")


def _format_manual_label(raw_lbl: str, math_mode: str) -> str:
    s = raw_lbl.strip()
    if _PURE_NUM_RE.match(s):
        return s.replace("-", "\u2212")
    return convert_text_with_math(s, math_mode=math_mode)


def _build_manual_ticks(
    tick_values: List[float],
    tick_labels: Optional[List[str]],
    lo: float,
    hi: float,
    scale: str,
    log_format: str,
    minor_ticks: Union[bool, int],
    math_mode: str,
) -> Tuple[List[Dict[str, Any]], List[float], float]:
    t_fn = math.log10 if scale == "log" else (lambda x: x)
    t_lo, t_hi = t_fn(lo), t_fn(hi)
    tol = max(1e-12, (t_hi - t_lo) * 1e-9)

    pairs: List[Tuple[float, Optional[str]]] = []
    for idx, v in enumerate(tick_values):
        fv = float(v)
        if scale == "log" and fv <= 0.0:
            raise SystemExit(f"エラー: 対数軸の tick_values に非正値（{fv:g}）が含まれています。")
        lbl = tick_labels[idx] if tick_labels is not None else None
        pairs.append((fv, lbl))
    pairs.sort(key=lambda p: p[0])

    ticks: List[Dict[str, Any]] = []
    in_vals: List[float] = []
    for fv, raw_lbl in pairs:
        tv = t_fn(fv)
        if tv < t_lo - tol or tv > t_hi + tol:
            continue
        lbl = _format_manual_label(raw_lbl, math_mode) if raw_lbl is not None else _format_auto_tick(fv, scale, log_format)
        ticks.append({"value": fv, "t_value": tv, "label": lbl})
        in_vals.append(fv)

    # 補助目盛は log 軸か等間隔の手動目盛のときだけ生成
    minors: List[float] = []
    if minor_ticks and not (isinstance(minor_ticks, int) and not isinstance(minor_ticks, bool) and minor_ticks < 2):
        if scale == "log":
            major_t_vals = [float(t["t_value"]) for t in ticks]
            dec_step = 1
            if len(major_t_vals) >= 2:
                tdiffs = [major_t_vals[i + 1] - major_t_vals[i] for i in range(len(major_t_vals) - 1)]
                dt0 = tdiffs[0]
                if dt0 >= 1.0 - 1e-6 and all(abs(d - dt0) <= 1e-6 * max(1.0, abs(dt0)) for d in tdiffs) and abs(dt0 - round(dt0)) < 1e-6:
                    dec_step = max(1, int(round(dt0)))
            _, minors = _compute_log_minors(
                t_lo=t_lo,
                t_hi=t_hi,
                dec_step=dec_step,
                major_t_vals=major_t_vals,
                minor_ticks=minor_ticks,
                tol=tol,
            )
        elif len(in_vals) >= 2:
            diffs = [in_vals[i + 1] - in_vals[i] for i in range(len(in_vals) - 1)]
            d0 = diffs[0]
            if d0 > 0 and all(abs(d - d0) <= 1e-6 * max(1.0, abs(d0)) for d in diffs):
                auto_sub = 5 if any(abs((d0 / (10.0 ** math.floor(math.log10(d0)))) - m) < 1e-6 for m in (1.0, 2.0, 5.0)) else 4
                sub = _resolve_minor_sub(minor_ticks, auto_sub)
                if sub >= 2:
                    start_k = math.floor((lo - in_vals[0]) / (d0 / sub))
                    end_k = math.ceil((hi - in_vals[0]) / (d0 / sub))
                    for k in range(start_k, end_k + 1):
                        if k % sub == 0:
                            continue
                        mv = in_vals[0] + k * (d0 / sub)
                        if lo + tol < mv < hi - tol:
                            minors.append(mv)

    if len(in_vals) >= 2:
        step = max((in_vals[-1] - in_vals[0]) / max(len(in_vals) - 1, 1), 1e-12)
    else:
        step = max((hi - lo), 1e-12)
    return ticks, minors, step

def _compute_axis_auto(
    vmin: float,
    vmax: float,
    lim: Optional[List[float]] = None,
    target_ticks: int = 5,
    tick_step: Optional[float] = None,
    minor_ticks: Union[bool, int] = True,
    scale: str = "linear",
    grid: str = "none",
    log_format: str = "power",
) -> AxisSpec:
    if scale == "log":
        return _compute_log_axis(
            vmin=vmin,
            vmax=vmax,
            lim=lim,
            target_ticks=target_ticks,
            tick_step=tick_step,
            minor_ticks=minor_ticks,
            grid=grid,
            log_format=log_format,
        )

    is_custom_lim = lim is not None
    is_custom_step = tick_step is not None
    if vmin == vmax:
        vmin -= 1.0
        vmax += 1.0

    if lim is not None:
        lo, hi = float(lim[0]), float(lim[1])
        step = tick_step if tick_step is not None else nice_step(hi - lo, target_ticks)
        first_idx = math.ceil((lo - step * 1e-9) / step)
        last_idx = math.floor((hi + step * 1e-9) / step)
    else:
        step = tick_step if tick_step is not None else nice_step(vmax - vmin, target_ticks)
        first_idx = math.floor((vmin + step * 1e-9) / step)
        last_idx = math.ceil((vmax - step * 1e-9) / step)
        lo = first_idx * step
        hi = last_idx * step

    tol = step * 1e-9
    ticks: List[Dict[str, Any]] = []
    for idx in range(first_idx, last_idx + 1):
        val = idx * step
        if abs(val) < tol:
            val = 0.0
        if lo - tol <= val <= hi + tol:
            ticks.append({
                "value": val,
                "t_value": val,
                "label": format_tick_value(val, step),
            })

    minor_values: List[float] = []
    sub = _resolve_minor_sub(minor_ticks, _minor_subdivisions(step))
    if sub >= 2 and step > 0:
        mstep = step / sub
        m_first = math.ceil((lo - tol) / mstep)
        m_last = math.floor((hi + tol) / mstep)
        major_vals = [float(t["value"]) for t in ticks]
        for idx in range(m_first, m_last + 1):
            mv = idx * mstep
            if lo + tol < mv < hi - tol:
                if not any(abs(mv - maj) < mstep * 1e-6 for maj in major_vals):
                    minor_values.append(mv)

    return AxisSpec(
        lo=lo,
        hi=hi,
        t_lo=lo,
        t_hi=hi,
        scale="linear",
        grid=grid,
        step=step,
        ticks=ticks,
        minor_values=minor_values,
        minor_t_values=list(minor_values),
        is_custom_lim=is_custom_lim,
        is_custom_step=is_custom_step,
    )



_UNIT_MU_CMDS = frozenset({"mu", "upmu", "micro", "textmu"})
_UNIT_UNWRAP_CMDS = frozenset({"mathrm", "text", "textrm", "textup", "operatorname", "unit"})
_UNIT_DEGREE_CMDS = frozenset({"circ", "degree", "deg"})
_UNIT_SKIP_CMDS = frozenset({
    "left", "right", "displaystyle", "textstyle", "scriptstyle",
    "tiny", "scriptsize", "footnotesize", "small", "normalsize",
    "large", "Large", "LARGE", "huge", "Huge",
})
_UNIT_GREEK_CMDS = frozenset({
    "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon",
    "zeta", "eta", "theta", "vartheta", "iota", "kappa", "lambda",
    "nu", "xi", "pi", "varpi", "rho", "varrho", "sigma", "varsigma",
    "tau", "upsilon", "phi", "varphi", "chi", "psi", "omega",
    "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma",
    "Upsilon", "Phi", "Psi", "Omega",
})
_UNIT_SI_ALIAS: Dict[str, str] = {
    "meter": "m",
    "metre": "m",
    "second": "s",
    "kilogram": "kg",
    "gram": "g",
    "ampere": "A",
    "kelvin": "K",
    "mole": "mol",
    "newton": "N",
    "pascal": "Pa",
    "joule": "J",
    "watt": "W",
    "hertz": "Hz",
    "volt": "V",
    "farad": "F",
    "henry": "H",
    "tesla": "T",
    "liter": "L",
    "litre": "L",
    "percent": "%",
    "degree": "°",
    "celsius": "°C",
}
_UNIT_TYPST_ESCAPE: Dict[str, str] = {
    "#": r"\#",
    "@": r"\@",
    "*": r"\*",
    "_": r"\_",
    "[": r"\[",
    "]": r"\]",
    "<": r"\<",
    ">": r"\>",
    "\\": r"\\",
}


def _skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos] in (" ", "\t"):
        pos += 1
    return pos


def _read_braced(text: str, pos: int) -> Tuple[str, int]:
    depth = 1
    i = pos + 1
    n = len(text)
    while i < n and depth > 0:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[pos + 1 : i], i + 1
        i += 1
    return text[pos + 1 :], n


def _read_script_arg(text: str, pos: int) -> Tuple[str, int]:
    n = len(text)
    if pos >= n:
        return "", pos
    ch = text[pos]
    if ch == "{":
        return _read_braced(text, pos)
    if ch == "\\":
        j = pos + 1
        while j < n and text[j].isalpha():
            j += 1
        if j == pos + 1 and j < n:
            j += 1
        return text[pos:j], j
    # 符号付き数値（例: ^-1, ^-2, ^10, ^-0.5）をひとまとめに取得
    m = re.match(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", text[pos:])
    if m:
        return m.group(0), pos + m.end()
    return ch, pos + 1


def _skip_space_after_mu(text: str, pos: int) -> int:
    j = pos
    n = len(text)
    while j < n and text[j] in (" ", "\t", "$"):
        j += 1
    if j == pos or j >= n:
        return pos
    nxt = text[j]
    if nxt.isalpha():
        return j
    if nxt == "\\":
        k = j + 1
        while k < n and text[k].isalpha():
            k += 1
        cmd = text[j + 1 : k]
        if cmd in _UNIT_UNWRAP_CMDS or cmd in _UNIT_SI_ALIAS or cmd in ("Omega", "ohm", "SI", "si"):
            return j
    return pos


def _skip_space_before_temp(text: str, pos: int) -> int:
    j = _skip_ws(text, pos)
    if j > pos and j < len(text) and text[j] in ("C", "F"):
        return j
    return pos


def _convert_unit_segment(text: str, mu_markup: str) -> str:
    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        # '$' はコマンド名の区切りとして機能させつつ除去（例: '$\mu$m' -> '\mu' + 'm'）
        if ch == "$":
            i += 1
            continue
        if ch == "{":
            inner, i = _read_braced(text, i)
            out.append(_convert_unit_segment(inner, mu_markup))
            continue
        if ch == "}":
            i += 1
            continue
        if ch == "^":
            arg, i = _read_script_arg(text, i + 1)
            stripped = arg.strip()
            if stripped.startswith("\\") and stripped[1:].strip() in _UNIT_DEGREE_CMDS:
                out.append("°")
                i = _skip_space_before_temp(text, i)
            elif stripped:
                exp_m = _convert_unit_segment(arg.replace("-", "\u2212"), mu_markup)
                out.append(f"#super[{exp_m}]")
            continue
        if ch == "_":
            arg, i = _read_script_arg(text, i + 1)
            if arg.strip():
                sub_m = _convert_unit_segment(arg.replace("-", "\u2212"), mu_markup)
                out.append(f"#sub[{sub_m}]")
            continue
        if ch in ("\u00b5", "\u03bc"):
            out.append(mu_markup)
            i += 1
            continue
        if ch == "°":
            out.append("°")
            i = _skip_space_before_temp(text, i + 1)
            continue
        if ch == "\\":
            if i + 1 >= n:
                i += 1
                continue
            j = i + 1
            while j < n and text[j].isalpha():
                j += 1
            if j == i + 1:
                sym = text[i + 1]
                if sym == ",":
                    out.append("#h(0.10em)")
                elif sym == ";":
                    out.append("#h(0.16em)")
                elif sym == ":":
                    out.append("#h(0.12em)")
                elif sym == "!":
                    pass
                elif sym in (" ", "~", "\\"):
                    out.append(" ")
                elif sym == "$":
                    pass
                elif sym in ("%", "{", "}"):
                    out.append(sym)
                else:
                    out.append(_UNIT_TYPST_ESCAPE.get(sym, sym))
                i += 2
                continue

            cmd = text[i + 1 : j]
            i = j
            if cmd in _UNIT_MU_CMDS:
                out.append(mu_markup)
                i = _skip_space_after_mu(text, i)
            elif cmd in _UNIT_UNWRAP_CMDS:
                k = _skip_ws(text, i)
                if k < n and text[k] == "{":
                    inner, i = _read_braced(text, k)
                    out.append(_convert_unit_segment(inner, mu_markup))
            elif cmd == "SI":
                k = _skip_ws(text, i)
                if k < n and text[k] == "{":
                    val_raw, k = _read_braced(text, k)
                    k = _skip_ws(text, k)
                    if k < n and text[k] == "{":
                        unit_arg, i = _read_braced(text, k)
                        if val_raw.strip():
                            out.append(_convert_unit_segment(val_raw, mu_markup) + " ")
                        out.append(_convert_unit_segment(unit_arg, mu_markup))
                        continue
            elif cmd == "si":
                k = _skip_ws(text, i)
                if k < n and text[k] == "{":
                    inner, i = _read_braced(text, k)
                    out.append(_convert_unit_segment(inner, mu_markup))
            elif cmd == "frac":
                k = _skip_ws(text, i)
                if k < n and text[k] == "{":
                    num_raw, k = _read_braced(text, k)
                    k = _skip_ws(text, k)
                    if k < n and text[k] == "{":
                        den_raw, i = _read_braced(text, k)
                        num_s = _convert_unit_segment(num_raw, mu_markup)
                        den_s = _convert_unit_segment(den_raw, mu_markup)
                        if any(tok in den_s for tok in (" ", "$dot.op$", "$times$", "/")):
                            den_s = f"({den_s})"
                        out.append(f"{num_s}/{den_s}")
                        continue
            elif cmd in ("cdot", "cdotp", "centerdot"):
                out.append("$dot.op$")
            elif cmd == "times":
                out.append("$times$")
            elif cmd == "pm":
                out.append("±")
            elif cmd == "per":
                out.append("/")
            elif cmd == "ohm":
                out.append("$upright(Omega)$")
            elif cmd in _UNIT_DEGREE_CMDS:
                out.append("°")
                i = _skip_space_before_temp(text, i)
            elif cmd in _UNIT_GREEK_CMDS:
                out.append(f"$upright({cmd})$")
            elif cmd in _UNIT_SI_ALIAS:
                out.append(_UNIT_SI_ALIAS[cmd])
            elif cmd in _UNIT_SKIP_CMDS:
                continue
            else:
                out.append(cmd)
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            out.append(r"\/\/")
            i += 2
            continue
        out.append(_UNIT_TYPST_ESCAPE.get(ch, ch))
        i += 1
    return "".join(out)


def format_unit_markup(
    unit_raw: str,
    math_mode: str = "latex",
    unit_mu: str = "text",
) -> str:
    """単位文字列を常に立体の Typst マークアップへ変換する（unit_mu='math' なら $upright(mu)$）。"""
    s = unit_raw.strip()
    if len(s) >= 2 and s.startswith("[") and s.endswith("]"):
        s = s[1:-1].strip()
    if not s:
        return ""
    if math_mode == "typst" and "$" in s:
        return convert_text_with_math(s, math_mode="typst")
    mu_markup = "$upright(mu)$" if unit_mu == "math" else "\u00b5"
    return _convert_unit_segment(s, mu_markup)


def format_axis_label(
    label: str,
    unit: str,
    show_unit: bool = True,
    math_mode: str = "latex",
    unit_mu: str = "text",
) -> Tuple[str, bool]:
    lbl_raw = label.strip()
    unit_raw = unit.strip()
    if len(unit_raw) >= 2 and unit_raw.startswith("[") and unit_raw.endswith("]"):
        unit_raw = unit_raw[1:-1].strip()

    lbl_markup = convert_text_with_math(lbl_raw, math_mode=math_mode) if lbl_raw else ""

    if not unit_raw:
        return lbl_markup, False
    if unit_raw.lower() == "none" or not show_unit:
        return lbl_markup, True

    unit_markup = format_unit_markup(unit_raw, math_mode=math_mode, unit_mu=unit_mu)
    if not unit_markup:
        return lbl_markup, True
    if lbl_markup:
        return f"{lbl_markup} [{unit_markup}]", True
    return f"[{unit_markup}]", True

def compute_axis(
    vmin: float,
    vmax: float,
    lim: Optional[List[float]] = None,
    target_ticks: int = 5,
    tick_step: Optional[float] = None,
    minor_ticks: Union[bool, int] = True,
    scale: str = "linear",
    grid: str = "none",
    log_format: str = "power",
    tick_values: Optional[List[float]] = None,
    tick_labels: Optional[List[str]] = None,
    math_mode: str = "latex",
    reverse: bool = False,
) -> AxisSpec:
    eff_lim = lim
    eff_rev = bool(reverse)
    if lim is not None and float(lim[0]) > float(lim[1]):
        eff_lim = [float(lim[1]), float(lim[0])]
        eff_rev = True

    spec = _compute_axis_auto(
        vmin,
        vmax,
        lim=eff_lim,
        target_ticks=target_ticks,
        tick_step=tick_step,
        minor_ticks=minor_ticks,
        scale=scale,
        grid=grid,
        log_format=log_format,
    )
    if tick_values is None:
        return replace(spec, reversed=eff_rev) if eff_rev else spec

    m_ticks, m_minors, m_step = _build_manual_ticks(
        tick_values=tick_values,
        tick_labels=tick_labels,
        lo=spec.lo,
        hi=spec.hi,
        scale=spec.scale,
        log_format=log_format,
        minor_ticks=minor_ticks,
        math_mode=math_mode,
    )
    return replace(
        spec,
        step=m_step,
        ticks=m_ticks,
        minor_t_values=m_minors,
        manual=True,
        reversed=eff_rev,
    )