from __future__ import annotations

from typing import Dict, List, Optional, Tuple

_SYMBOLS: Dict[str, str] = {
    # ギリシャ文字（小文字）
    "alpha": "alpha",
    "beta": "beta",
    "gamma": "gamma",
    "delta": "delta",
    "epsilon": "epsilon",
    "varepsilon": "epsilon.alt",
    "zeta": "zeta",
    "eta": "eta",
    "theta": "theta",
    "vartheta": "theta.alt",
    "iota": "iota",
    "kappa": "kappa",
    "varkappa": "kappa.alt",
    "lambda": "lambda",
    "mu": "mu",
    "nu": "nu",
    "xi": "xi",
    "pi": "pi",
    "varpi": "pi.alt",
    "rho": "rho",
    "varrho": "rho.alt",
    "sigma": "sigma",
    "varsigma": "sigma.alt",
    "tau": "tau",
    "upsilon": "upsilon",
    "phi": "phi",
    "varphi": "phi.alt",
    "chi": "chi",
    "psi": "psi",
    "omega": "omega",
    # ギリシャ文字（大文字）
    "Gamma": "Gamma",
    "Delta": "Delta",
    "Theta": "Theta",
    "Lambda": "Lambda",
    "Xi": "Xi",
    "Pi": "Pi",
    "Sigma": "Sigma",
    "Upsilon": "Upsilon",
    "Phi": "Phi",
    "Psi": "Psi",
    "Omega": "Omega",
    # 特殊記号
    "partial": "diff",
    "nabla": "nabla",
    "ell": "ell",
    "hbar": "planck.reduce",
    "infty": "infinity",
    "Re": "Re",
    "Im": "Im",
    "degree": "degree",
    "circ": "circle.small",
    "prime": "'",
    "ast": "ast",
    "star": "star",
    "bullet": "bullet",
    # 演算・関係記号
    "times": "times",
    "cdot": "dot.op",
    "div": "div",
    "pm": "plus.minus",
    "mp": "minus.plus",
    "le": "<=",
    "leq": "<=",
    "ge": ">=",
    "geq": ">=",
    "ne": "!=",
    "neq": "!=",
    "ll": "lt.double",
    "gg": "gt.double",
    "approx": "approx",
    "equiv": "equiv",
    "sim": "tilde.op",
    "simeq": "tilde.eq",
    "cong": "tilde.equiv",
    "propto": "prop",
    "mid": "bar.v",
    "parallel": "parallel",
    "perp": "perp",
    "in": "in",
    "notin": "in.not",
    "subset": "subset",
    "subseteq": "subset.eq",
    "supset": "supset",
    "supseteq": "supset.eq",
    "cup": "union",
    "cap": "inter",
    "forall": "forall",
    "exists": "exists",
    "emptyset": "emptyset",
    "varnothing": "diameter",
    # 矢印・括弧
    "to": "arrow.r",
    "rightarrow": "arrow.r",
    "leftarrow": "arrow.l",
    "leftrightarrow": "arrow.l.r",
    "Rightarrow": "arrow.r.double",
    "Leftarrow": "arrow.l.double",
    "Leftrightarrow": "arrow.l.r.double",
    "mapsto": "arrow.r.bar",
    "langle": "chevron.l",
    "rangle": "chevron.r",
    "lfloor": "floor.l",
    "rfloor": "floor.r",
    "lceil": "ceil.l",
    "rceil": "ceil.r",
    # ドット・大型演算子
    "dots": "dots",
    "ldots": "dots",
    "cdots": "dots.c",
    "vdots": "dots.v",
    "ddots": "dots.down",
    "sum": "sum",
    "prod": "product",
    "int": "integral",
    "iint": "integral.double",
    "iiint": "integral.triple",
    "oint": "integral.cont",
    # 標準関数
    "sin": "sin",
    "cos": "cos",
    "tan": "tan",
    "cot": "cot",
    "sec": "sec",
    "csc": "csc",
    "arcsin": "arcsin",
    "arccos": "arccos",
    "arctan": "arctan",
    "sinh": "sinh",
    "cosh": "cosh",
    "tanh": "tanh",
    "log": "log",
    "ln": "ln",
    "lg": "lg",
    "exp": "exp",
    "min": "min",
    "max": "max",
    "sup": "sup",
    "inf": "inf",
    "arg": "arg",
    "det": "det",
    "dim": "dim",
    "ker": "ker",
    "lim": "lim",
    "deg": "deg",
    # スペース
    "quad": "quad",
    "qquad": "wide",
}

_DELIMS: Dict[str, str] = {
    "(": "paren.l",
    ")": "paren.r",
    "[": "bracket.l",
    "]": "bracket.r",
    "|": "bar.v",
    ".": "",
    "{": "brace.l",
    "}": "brace.r",
    "\\|": "bar.v.double",
    "langle": "chevron.l",
    "rangle": "chevron.r",
    "lfloor": "floor.l",
    "rfloor": "floor.r",
    "lceil": "ceil.l",
    "rceil": "ceil.r",
}

_WRAP_COMMANDS: Dict[str, str] = {
    "mathbf": "bold",
    "boldsymbol": "bold",
    "bm": "bold",
    "mathit": "italic",
    "mathcal": "cal",
    "mathbb": "bb",
    "mathsf": "sans",
    "mathtt": "mono",
    "vec": "arrow",
    "hat": "hat",
    "widehat": "hat",
    "bar": "overline",
    "overline": "overline",
    "tilde": "tilde",
    "widetilde": "tilde",
    "dot": "dot",
    "ddot": "dot.double",
    "underline": "underline",
}

_TEXT_COMMANDS = ("text", "textrm", "mbox")
_ROMAN_COMMANDS = ("mathrm", "operatorname", "textup")
_IGNORED_COMMANDS = ("displaystyle", "textstyle", "scriptstyle", "limits", "nolimits")
_SINGLE_CHAR_NO_SPACE_BEFORE_OPEN = set("=+-*/<>^_~([{,;:.")


def _escape_quoted(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _needs_parens(expr: str) -> bool:
    s = expr.strip()
    if len(s) <= 1:
        return False
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        return True
    if all(ch.isdigit() for ch in s):
        return False
    return True


def _join_tokens(tokens: List[Tuple[str, str]]) -> str:
    if not tokens:
        return ""
    out: List[str] = []
    for idx, (kind, text) in enumerate(tokens):
        if not text:
            continue
        if idx == 0:
            out.append(text)
            continue
        prev_kind, prev_text = tokens[idx - 1]
        no_space = False
        if kind == "attach":
            no_space = True
        elif prev_kind == "open" or kind in ("close", "punct"):
            no_space = True
        elif (
            kind == "open"
            and prev_kind != "attach"
            and prev_text not in _SINGLE_CHAR_NO_SPACE_BEFORE_OPEN
        ):
            no_space = True
        out.append(text if no_space else " " + text)
    return "".join(out)


class _LatexParser:
    def __init__(self, src: str) -> None:
        self.src = src
        self.n = len(src)
        self.pos = 0
        self.unknown_commands: List[str] = []

    def _skip_spaces(self) -> None:
        while self.pos < self.n and self.src[self.pos].isspace():
            self.pos += 1

    def _read_cmd_name(self) -> str:
        # 先頭の '\' は既に消費済み
        if self.pos >= self.n:
            return ""
        ch = self.src[self.pos]
        if ch.isalpha():
            start = self.pos
            while self.pos < self.n and self.src[self.pos].isalpha():
                self.pos += 1
            return self.src[start : self.pos]
        self.pos += 1
        return ch

    def _read_raw_braced_or_atom(self) -> str:
        self._skip_spaces()
        if self.pos >= self.n:
            return ""
        if self.src[self.pos] == "{":
            self.pos += 1
            start = self.pos
            depth = 1
            while self.pos < self.n and depth > 0:
                c = self.src[self.pos]
                if c == "\\" and self.pos + 1 < self.n:
                    self.pos += 2
                    continue
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        raw = self.src[start : self.pos]
                        self.pos += 1
                        return raw
                self.pos += 1
            return self.src[start:]
        if self.src[self.pos] == "\\":
            self.pos += 1
            return "\\" + self._read_cmd_name()
        ch = self.src[self.pos]
        self.pos += 1
        return ch

    def _parse_arg(self) -> str:
        self._skip_spaces()
        if self.pos >= self.n:
            return ""
        if self.src[self.pos] == "{":
            self.pos += 1
            return self._parse_sequence(stop_at="}")
        if self.src[self.pos] == "\\":
            self.pos += 1
            cmd = self._read_cmd_name()
            return self._eval_command(cmd)[1]
        ch = self.src[self.pos]
        self.pos += 1
        if ch.isdigit():
            start = self.pos - 1
            while self.pos < self.n and (self.src[self.pos].isdigit() or self.src[self.pos] == "."):
                self.pos += 1
            return self.src[start : self.pos]
        if ch == "/":
            return "\\/"
        return ch

    def _parse_optional_bracket(self) -> Optional[str]:
        self._skip_spaces()
        if self.pos < self.n and self.src[self.pos] == "[":
            self.pos += 1
            return self._parse_sequence(stop_at="]")
        return None

    def _parse_delim(self) -> str:
        self._skip_spaces()
        if self.pos >= self.n:
            return ""
        ch = self.src[self.pos]
        if ch == "\\":
            self.pos += 1
            cmd = self._read_cmd_name()
            if cmd == "|":
                return _DELIMS["\\|"]
            return _DELIMS.get(cmd, cmd)
        self.pos += 1
        return _DELIMS.get(ch, ch)

    def _peek_superscript_shorthand(self) -> Optional[str]:
        save = self.pos
        self._skip_spaces()
        for prefix, out in (
            ("{\\circ}", "degree"),
            ("\\circ", "degree"),
            ("{\\prime}", "'"),
            ("\\prime", "'"),
        ):
            if self.src.startswith(prefix, self.pos):
                after = self.pos + len(prefix)
                if prefix.endswith("}") or after >= self.n or not self.src[after].isalpha():
                    self.pos = after
                    return out
        self.pos = save
        return None

    def _eval_command(self, cmd: str) -> Tuple[str, str]:
        # 1文字スペース・エスケープ記号
        if cmd == ",":
            return ("raw", "thin")
        if cmd in (";", ":"):
            return ("raw", "med")
        if cmd == "!":
            return ("raw", "#h(-0.16em)")
        if cmd == " ":
            return ("raw", "space")
        if cmd == "{":
            return ("raw", "brace.l")
        if cmd == "}":
            return ("raw", "brace.r")
        if cmd == "|":
            return ("raw", "bar.v.double")
        if cmd in ("%", "_", "&", "#", "$"):
            return ("raw", f'"{cmd}"')
        if cmd == "\\":
            return ("raw", "\\")

        # 自動サイズ括弧 \left ... \right
        if cmd == "left":
            left_d = self._parse_delim()
            inner = self._parse_sequence(stop_at="right")
            right_d = self._parse_delim()
            parts = [p for p in (left_d, inner, right_d) if p]
            return ("raw", f"lr( {' '.join(parts)} )")
        if cmd == "right":
            return ("raw", "")

        # 分数・累乗根
        if cmd == "frac":
            num = self._parse_arg()
            den = self._parse_arg()
            return ("raw", f"frac({num}, {den})")
        if cmd == "dfrac":
            num = self._parse_arg()
            den = self._parse_arg()
            return ("raw", f"display(frac({num}, {den}))")
        if cmd == "tfrac":
            num = self._parse_arg()
            den = self._parse_arg()
            return ("raw", f"inline(frac({num}, {den}))")
        if cmd == "sqrt":
            opt = self._parse_optional_bracket()
            body = self._parse_arg()
            if opt is not None:
                return ("raw", f"root({opt}, {body})")
            return ("raw", f"sqrt({body})")

        # テキスト系
        if cmd in _TEXT_COMMANDS:
            raw = self._read_raw_braced_or_atom().replace("\\ ", " ").replace("~", " ")
            return ("raw", f'"{_escape_quoted(raw)}"')

        # ローマン体（単位・添字語）
        if cmd in _ROMAN_COMMANDS:
            raw = self._read_raw_braced_or_atom()
            special = any(ch in raw for ch in ("\\", "_", "^", "$", "{", "}"))
            if not special:
                return ("raw", f'"{_escape_quoted(raw)}"')
            cleaned = raw.replace("\\ ", " ").replace("~", " ")
            if not any(ch in cleaned for ch in ("\\", "_", "^", "$", "{", "}")):
                return ("raw", f'"{_escape_quoted(cleaned)}"')
            sub = _LatexParser(raw)
            converted = sub.parse()
            self.unknown_commands.extend(sub.unknown_commands)
            return ("raw", f"upright({converted})")

        # 修飾コマンド
        if cmd in _WRAP_COMMANDS:
            body = self._parse_arg()
            return ("raw", f"{_WRAP_COMMANDS[cmd]}({body})")

        if cmd in _IGNORED_COMMANDS:
            return ("raw", "")

        # 既知シンボル
        if cmd in _SYMBOLS:
            return ("raw", _SYMBOLS[cmd])

        # 未対応コマンドはクラッシュさせず文字列化して記録
        self.unknown_commands.append(f"\\{cmd}")
        return ("raw", f'"{_escape_quoted(chr(92) + cmd)}"')

    def _parse_sequence(self, stop_at: Optional[str] = None) -> str:
        tokens: List[Tuple[str, str]] = []
        while self.pos < self.n:
            ch = self.src[self.pos]
            if ch.isspace():
                self.pos += 1
                continue
            if stop_at in ("}", "]") and ch == stop_at:
                self.pos += 1
                break
            if ch == "{":
                self.pos += 1
                inner = self._parse_sequence(stop_at="}")
                tokens.append(("raw", inner))
                continue
            if ch == "\\":
                self.pos += 1
                cmd = self._read_cmd_name()
                if stop_at == "right" and cmd == "right":
                    break
                kind, text = self._eval_command(cmd)
                if text:
                    tokens.append((kind, text))
                continue
            if ch == "^":
                self.pos += 1
                short = self._peek_superscript_shorthand()
                if short is not None:
                    tokens.append(("raw", short) if short == "degree" else ("attach", short))
                    continue
                arg = self._parse_arg()
                if _needs_parens(arg):
                    arg = f"({arg})"
                tokens.append(("attach", f"^{arg}"))
                continue
            if ch == "_":
                self.pos += 1
                arg = self._parse_arg()
                if _needs_parens(arg):
                    arg = f"({arg})"
                tokens.append(("attach", f"_{arg}"))
                continue
            if ch == "'":
                self.pos += 1
                tokens.append(("attach", "'"))
                continue
            if ch == "~":
                self.pos += 1
                tokens.append(("raw", "space"))
                continue
            if ch == "/":
                self.pos += 1
                tokens.append(("raw", "\\/"))
                continue
            if ch.isdigit():
                start = self.pos
                while self.pos < self.n and (self.src[self.pos].isdigit() or self.src[self.pos] == "."):
                    self.pos += 1
                tokens.append(("raw", self.src[start : self.pos]))
                continue
            if ch in ("(", "["):
                self.pos += 1
                tokens.append(("open", ch))
                continue
            if ch in (")", "]"):
                self.pos += 1
                tokens.append(("close", ch))
                continue
            if ch in (",", ";", ":"):
                self.pos += 1
                tokens.append(("punct", ch))
                continue
            # 1文字ずつ分離（Typstでの 'rz' -> unknown variable エラーを回避）
            self.pos += 1
            tokens.append(("raw", ch))

        return _join_tokens(tokens)

    def parse(self) -> str:
        return self._parse_sequence(stop_at=None)


def latex_math_to_typst(expr: str) -> str:
    """外側の $ を除いた LaTeX 数式文字列を Typst 数式記法へ変換する。"""
    return _LatexParser(expr).parse()


def find_unknown_latex_commands(text: str, math_mode: str = "latex") -> List[str]:
    """テキスト内の $...$ に含まれる未対応 LaTeX コマンドを重複なく返す。"""
    if math_mode != "latex" or not text:
        return []
    found: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\" and i + 1 < n and text[i + 1] == "$":
            i += 2
            continue
        if text[i] == "\\" and i + 1 < n and text[i + 1] == "(":
            end = text.find("\\)", i + 2)
            if end != -1:
                p = _LatexParser(text[i + 2 : end])
                p.parse()
                for c in p.unknown_commands:
                    if c not in found:
                        found.append(c)
                i = end + 2
                continue
        if text[i] == "$":
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "$":
                    break
                j += 1
            if j < n:
                p = _LatexParser(text[i + 1 : j])
                p.parse()
                for c in p.unknown_commands:
                    if c not in found:
                        found.append(c)
                i = j + 1
                continue
        i += 1
    return found


def escape_typst_text(text: str) -> str:
    """数式外の通常文字列で Typst マークアップの特殊文字を安全にエスケープする。"""
    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "/" and i + 1 < n and text[i + 1] == "/":
            out.append("\\/\\/")
            i += 2
            continue
        ch = text[i]
        if ch in ("#", "@", "*", "_", "<", ">", "`", "\\"):
            out.append("\\" + ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def convert_text_with_math(text: str, math_mode: str = "latex") -> str:
    """
    $...$ / \\(...\\) を含むラベル文字列を Typst マークアップへ変換する。
    math_mode == 'typst' の場合は入力をそのまま返す。
    """
    if math_mode == "typst" or not text:
        return text

    out: List[str] = []
    plain_buf: List[str] = []

    def _flush_plain() -> None:
        if plain_buf:
            out.append(escape_typst_text("".join(plain_buf)))
            plain_buf.clear()

    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\" and i + 1 < n and text[i + 1] == "$":
            _flush_plain()
            out.append("\\$")
            i += 2
            continue
        if text[i] == "\\" and i + 1 < n and text[i + 1] == "(":
            end = text.find("\\)", i + 2)
            if end != -1:
                _flush_plain()
                converted = latex_math_to_typst(text[i + 2 : end])
                out.append(f"${converted}$")
                i = end + 2
                continue
        if text[i] == "$":
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "$":
                    break
                j += 1
            if j < n:
                _flush_plain()
                converted = latex_math_to_typst(text[i + 1 : j])
                out.append(f"${converted}$")
                i = j + 1
                continue
            _flush_plain()
            out.append("\\$")
            i += 1
            continue
        plain_buf.append(text[i])
        i += 1

    _flush_plain()
    return "".join(out)