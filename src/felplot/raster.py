from __future__ import annotations

import array
import ast
import math
import os
import re
import struct
import sys
import zlib
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .axes import AxisSpec
from .contour import load_matrix_csv
from .data import (
    _build_accessor,
    _is_numeric_row,
    _needs_header_lookup,
    _parse_finite,
    _peek_table_header,
    _read_table_file,
)

try:
    if os.environ.get("FELPLOT_NO_RS") == "1":
        _rs = None
    else:
        import _felplot_rs as _rs
except ImportError:
    _rs = None

_COL_REF_RE = re.compile(r"\$(\d+)")
_INT_STR_RE = re.compile(r"^[1-9]\d*$")

# 各カラーマップの制御点 (RGB 0..255)
_CMAP_STOPS: Dict[str, List[Tuple[int, int, int]]] = {
    "viridis": [
        (68, 1, 84), (71, 44, 122), (59, 81, 139), (44, 113, 142),
        (33, 144, 141), (39, 173, 129), (92, 200, 99), (170, 220, 50), (253, 231, 37),
    ],
    "cividis": [
        (0, 32, 77), (31, 56, 108), (66, 78, 108), (97, 101, 111),
        (124, 123, 120), (156, 148, 118), (189, 175, 111), (223, 204, 92), (255, 234, 70),
    ],
    "plasma": [
        (13, 8, 135), (75, 3, 161), (125, 3, 168), (168, 34, 150),
        (203, 70, 121), (229, 107, 93), (248, 148, 65), (253, 195, 40), (240, 249, 33),
    ],
    "inferno": [
        (0, 0, 4), (27, 12, 65), (74, 12, 107), (120, 28, 109), (165, 44, 96),
        (207, 68, 70), (237, 105, 37), (251, 155, 6), (247, 209, 61), (252, 255, 164),
    ],
    "magma": [
        (0, 0, 4), (24, 15, 61), (68, 15, 118), (114, 31, 129), (158, 47, 127),
        (205, 64, 113), (241, 96, 93), (253, 149, 103), (254, 201, 141), (252, 253, 191),
    ],
    "coolwarm": [
        (59, 76, 192), (98, 130, 234), (141, 176, 254), (184, 208, 249),
        (221, 221, 221), (245, 196, 173), (244, 154, 123), (222, 96, 77), (180, 4, 38),
    ],
    "rdbu": [
        (33, 102, 172), (67, 147, 195), (146, 197, 222), (209, 229, 240),
        (247, 247, 247), (253, 219, 199), (244, 165, 130), (214, 96, 77), (178, 24, 43),
    ],
    "gray": [(0, 0, 0), (255, 255, 255)],
    "greys": [(0, 0, 0), (255, 255, 255)],
}


def _unpack_z_flat_to_grid(z_flat: bytes, nx: int, ny: int) -> List[List[Optional[float]]]:
    arr = array.array("d")
    arr.frombytes(z_flat)
    if sys.byteorder == "big":
        arr.byteswap()
    isfinite = math.isfinite
    return [
        [v if isfinite(v) else None for v in arr[j * nx : (j + 1) * nx]]
        for j in range(ny)
    ]


@dataclass
class ColormapData:
    name: str
    source_file: str
    x_axis: str
    y_axis: str
    x_centers: List[float]
    y_centers: List[float]
    x_edges: List[float]
    y_edges: List[float]
    z_grid: Any  # [iy][ix]。z_flat 保持時はアクセス時に遅延展開
    vmin: float
    vmax: float
    cmap: str
    norm: str
    alpha: float
    interpolation: str
    colorbar: bool
    colorbar_label: str
    colorbar_unit: str
    colorbar_ticks: int
    colorbar_tick_step: Optional[float]
    raw_rows: int
    skipped_missing: int
    skipped_z_nonpos: int
    raster_dpi: int
    stops: Optional[List[Tuple[float, Tuple[int, int, int]]]] = None
    colorbar_tick_values: Optional[List[float]] = None
    colorbar_tick_labels: Optional[List[str]] = None
    colorbar_position: str = "right"
    z_flat: Optional[bytes] = field(default=None, repr=False)
    data_zmin: Optional[float] = field(default=None, repr=False)
    data_zmax: Optional[float] = field(default=None, repr=False)
    _z_grid_cache: Optional[List[List[Optional[float]]]] = field(default=None, init=False, repr=False, compare=False)


def _cm_get_z_grid(self: ColormapData) -> List[List[Optional[float]]]:
    cached = self._z_grid_cache
    if cached is not None:
        return cached
    if self.z_flat is not None:
        grid = _unpack_z_flat_to_grid(self.z_flat, len(self.x_centers), len(self.y_centers))
        self._z_grid_cache = grid
        return grid
    return []


def _cm_set_z_grid(self: ColormapData, val: Any) -> None:
    if isinstance(val, property) or val is None:
        self._z_grid_cache = None
    else:
        self._z_grid_cache = val


ColormapData.z_grid = property(_cm_get_z_grid, _cm_set_z_grid)  # type: ignore[assignment]


def _parse_affine_col_local(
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


def _parse_hex_rgb(raw: Any, ctx: str) -> Tuple[int, int, int]:
    if not isinstance(raw, str):
        raise SystemExit(f"エラー: {ctx} は '#RRGGBB' 形式の文字列で指定してください。")
    h = raw.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        raise SystemExit(f"エラー: {ctx}='{raw}' は '#RRGGBB' または '#RGB' 形式で指定してください。")
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        raise SystemExit(f"エラー: {ctx}='{raw}' に16進数以外の文字が含まれています。")


def parse_custom_cmap(
    colors: Any = None,
    stops: Any = None,
    ctx: str = "colormap",
) -> List[Tuple[float, Tuple[int, int, int]]]:
    if colors is not None and stops is not None:
        raise SystemExit(f"エラー: {ctx} では 'colors' と 'stops' を同時指定できません。")
    if colors is not None:
        if not isinstance(colors, list) or len(colors) < 2:
            raise SystemExit(f"エラー: {ctx}.colors は2色以上の配列で指定してください。")
        m = len(colors) - 1
        return [(i / m, _parse_hex_rgb(c, f"{ctx}.colors[{i}]")) for i, c in enumerate(colors)]
    if stops is not None:
        if not isinstance(stops, list) or len(stops) < 2:
            raise SystemExit(f"エラー: {ctx}.stops は2組以上の [位置, 色] 配列で指定してください。")
        out: List[Tuple[float, Tuple[int, int, int]]] = []
        prev_pos = -1.0
        for i, item in enumerate(stops):
            if not (isinstance(item, list) and len(item) == 2):
                raise SystemExit(f"エラー: {ctx}.stops[{i}] は [位置(0..1), '#RRGGBB'] の2要素配列にしてください。")
            if isinstance(item[0], bool):
                raise SystemExit(f"エラー: {ctx}.stops[{i}][0] は数値（0.0〜1.0）で指定してください。")
            pos = float(item[0])
            if not (math.isfinite(pos) and 0.0 <= pos <= 1.0):
                raise SystemExit(f"エラー: {ctx}.stops[{i}][0]={pos} は 0.0〜1.0 の範囲で指定してください。")
            if pos < prev_pos:
                raise SystemExit(f"エラー: {ctx}.stops の位置は昇順（同値はステップ境界として可）で指定してください。")
            out.append((pos, _parse_hex_rgb(item[1], f"{ctx}.stops[{i}][1]")))
            prev_pos = pos
        return out
    raise SystemExit(f"エラー: {ctx} には 'colors' または 'stops' が必要です。")


def _build_lut_from_stops(stops: List[Tuple[float, Tuple[int, int, int]]]) -> List[bytes]:
    lut: List[bytes] = []
    for i in range(256):
        t = i / 255.0
        if t <= stops[0][0]:
            r, g, b = stops[0][1]
        elif t >= stops[-1][0]:
            r, g, b = stops[-1][1]
        else:
            r, g, b = stops[-1][1]
            for k in range(len(stops) - 1):
                p0, c0 = stops[k]
                p1, c1 = stops[k + 1]
                if p0 <= t <= p1 and p1 > p0:
                    frac = (t - p0) / (p1 - p0)
                    r = int(round(c0[0] + (c1[0] - c0[0]) * frac))
                    g = int(round(c0[1] + (c1[1] - c0[1]) * frac))
                    b = int(round(c0[2] + (c1[2] - c0[2]) * frac))
                    break
        lut.append(bytes((r, g, b, 255)))
    return lut


def _build_lut(cmap_name: str) -> List[bytes]:
    key = cmap_name.strip().lower()
    reverse = key.endswith("_r")
    base = key[:-2] if reverse else key
    if base not in _CMAP_STOPS:
        valid = ", ".join(sorted(_CMAP_STOPS.keys()))
        raise SystemExit(f"エラー: 未知のカラーマップ '{cmap_name}' です（候補: {valid}、末尾 _r で反転可）。")
    cs = list(reversed(_CMAP_STOPS[base])) if reverse else _CMAP_STOPS[base]
    m = len(cs) - 1
    return _build_lut_from_stops([(i / m, rgb) for i, rgb in enumerate(cs)])


def _apply_alpha_to_lut(lut: List[bytes], alpha: float) -> List[bytes]:
    a = int(round(max(0.0, min(1.0, alpha)) * 255))
    if a == 255:
        return lut
    return [bytes((p[0], p[1], p[2], a)) for p in lut]


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def write_rgba_png(path: Path, width: int, height: int, rgba_bytes: bytes) -> None:
    if len(rgba_bytes) != width * height * 4:
        raise ValueError("RGBAバイト長が width * height * 4 と一致しません。")
    stride = width * 4
    raw = bytearray((stride + 1) * height)
    dst = 0
    src = 0
    for _ in range(height):
        raw[dst] = 0
        raw[dst + 1 : dst + 1 + stride] = rgba_bytes[src : src + stride]
        dst += stride + 1
        src += stride

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    png_data = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_data)


def _cluster_coords(vals: List[float]) -> Tuple[List[float], float]:
    svals = sorted(vals)
    span = svals[-1] - svals[0]
    tol = max(1e-12, span * 1e-9)
    centers: List[float] = []
    grp_sum = svals[0]
    grp_cnt = 1
    grp_ref = svals[0]
    for v in svals[1:]:
        if v - grp_ref <= tol:
            grp_sum += v
            grp_cnt += 1
        else:
            centers.append(grp_sum / grp_cnt)
            grp_ref = v
            grp_sum = v
            grp_cnt = 1
    centers.append(grp_sum / grp_cnt)
    return centers, tol


def _nearest_center_idx(centers: List[float], v: float) -> int:
    pos = bisect_left(centers, v)
    if pos == 0:
        return 0
    if pos >= len(centers):
        return len(centers) - 1
    return pos - 1 if abs(v - centers[pos - 1]) <= abs(centers[pos] - v) else pos


def _compute_edges(centers: List[float]) -> List[float]:
    n = len(centers)
    edges = [0.0] * (n + 1)
    for i in range(n - 1):
        edges[i + 1] = 0.5 * (centers[i] + centers[i + 1])
    edges[0] = centers[0] - 0.5 * (centers[1] - centers[0])
    edges[n] = centers[n - 1] + 0.5 * (centers[n - 1] - centers[n - 2])
    return edges


def map_value_to_t(val: float, vmin: float, vmax: float, norm: str) -> float:
    if norm == "log":
        if val <= 0.0:
            return 0.0
        lo = math.log10(vmin)
        hi = math.log10(vmax)
        return (math.log10(val) - lo) / max(hi - lo, 1e-15)
    if norm == "diverging-zero" and vmin < 0.0 < vmax:
        if val >= 0.0:
            return 0.5 + 0.5 * (val / vmax)
        return 0.5 * (val - vmin) / (-vmin)
    return (val - vmin) / max(vmax - vmin, 1e-15)


_BINARY_EXTS = (".bin", ".raw", ".f32", ".f64")

_DTYPE_SPECS: Dict[str, Tuple[str, int, str]] = {
    "f64": ("d", 8, "d"), "float64": ("d", 8, "d"), "double": ("d", 8, "d"),
    "f32": ("f", 4, "f"), "float32": ("f", 4, "f"), "float": ("f", 4, "f"),
    "i32": ("i", 4, "i"), "int32": ("i", 4, "i"), "int": ("i", 4, "i"),
    "u32": ("I", 4, "I"), "uint32": ("I", 4, "I"),
    "i16": ("h", 2, "h"), "int16": ("h", 2, "h"),
    "u16": ("H", 2, "H"), "uint16": ("H", 2, "H"),
    "i8": ("b", 1, "b"), "int8": ("b", 1, "b"),
    "u8": ("B", 1, "B"), "uint8": ("B", 1, "B"), "byte": ("B", 1, "B"),
    "i64": ("q", 8, "q"), "int64": ("q", 8, "q"),
    "u64": ("Q", 8, "Q"), "uint64": ("Q", 8, "Q"),
}

_ORDER_ALIASES = {
    "x-fast": "x-fast", "c": "x-fast", "row": "x-fast", "row-major": "x-fast",
    "y-fast": "y-fast", "fortran": "y-fast", "f": "y-fast", "col": "y-fast", "col-major": "y-fast",
}


def is_matrix_colormap_cfg(cfg: Dict[str, Any]) -> bool:
    return str(cfg.get("bin_format") or "").strip().lower() == "matrix"


def is_binary_colormap_cfg(cfg: Dict[str, Any]) -> bool:
    if is_matrix_colormap_cfg(cfg):
        return False
    bflag = cfg.get("binary")
    if bflag is not None:
        return bool(bflag)
    if any(cfg.get(k) is not None for k in ("shape", "dtype", "bin_format", "fortran_record")):
        return True
    return Path(str(cfg["file"])).suffix.lower() in _BINARY_EXTS


def _strip_fortran_records(raw: bytes, endian: str, path: Path) -> bytes:
    fmt = ">I" if endian == "big" else ("=I" if endian == "native" else "<I")
    chunks: List[bytes] = []
    pos = 0
    total = len(raw)
    rec_idx = 0
    while pos < total:
        if pos + 4 > total:
            raise SystemExit(
                f"エラー: Fortranレコード長ヘッダが途中で切れています（{path.name} / record #{rec_idx}）。"
            )
        rec_len = struct.unpack_from(fmt, raw, pos)[0]
        pos += 4
        if pos + rec_len + 4 > total:
            raise SystemExit(
                f"エラー: Fortranレコード長がファイルサイズを超えています（{path.name} / len={rec_len}）。"
                f"endian 設定（現在: '{endian}'）や fortran_record 指定を確認してください。"
            )
        payload = raw[pos : pos + rec_len]
        pos += rec_len
        rec_len_end = struct.unpack_from(fmt, raw, pos)[0]
        pos += 4
        if rec_len_end != rec_len:
            raise SystemExit(
                f"エラー: Fortranレコードの前後マーカーが一致しません（{path.name}: {rec_len} != {rec_len_end}）。"
                f"endian = 'big' / 'little' や skip_bytes を確認してください。"
            )
        chunks.append(payload)
        rec_idx += 1
    return b"".join(chunks)


def _unpack_binary_values(
    raw: bytes,
    dtype: str,
    endian: str,
    ctx: str,
) -> List[float]:
    key = dtype.strip().lower()
    if key not in _DTYPE_SPECS:
        raise SystemExit(f"エラー: {ctx} の dtype='{dtype}' は未対応です。")
    tc, itemsize, sfmt = _DTYPE_SPECS[key]
    if len(raw) % itemsize != 0:
        raise SystemExit(
            f"エラー: {ctx} のバイト数（{len(raw)} B）が dtype='{dtype}'（{itemsize} B/要素）の倍数ではありません。"
            f"skip_bytes・fortran_record・dtype を確認してください。"
        )
    if not raw:
        return []

    probe = array.array(tc)
    if probe.itemsize == itemsize:
        probe.frombytes(raw)
        if endian != "native" and (endian == "big") != (sys.byteorder == "big"):
            probe.byteswap()
        return list(probe)

    prefix = ">" if endian == "big" else ("=" if endian == "native" else "<")
    return [float(t[0]) for t in struct.iter_unpack(prefix + sfmt, raw)]


def _read_binary_payload(
    path: Path,
    dtype: str,
    endian: str,
    skip_bytes: int,
    fortran_record: bool,
) -> Tuple[bytes, List[float]]:
    data = path.read_bytes()
    if skip_bytes < 0 or skip_bytes > len(data):
        raise SystemExit(
            f"エラー: skip_bytes={skip_bytes} がファイルサイズ（{len(data)} B）に対して不正です（{path.name}）。"
        )
    body = data[skip_bytes:]
    if fortran_record:
        body = _strip_fortran_records(body, endian, path)
    vals = _unpack_binary_values(body, dtype, endian, path.name)
    return body, vals


def _read_coord_file(
    path: Path,
    dtype: str,
    endian: str,
    fortran_record: bool,
    axis_name: str,
) -> Tuple[List[float], bool]:
    if not path.exists():
        raise SystemExit(f"エラー: {axis_name}_file が見つかりません: {path}")
    if path.suffix.lower() in _BINARY_EXTS:
        _, vals = _read_binary_payload(path, dtype, endian, skip_bytes=0, fortran_record=fortran_record)
    else:
        vals = []
        for ln in path.read_text(encoding="utf-8-sig").splitlines():
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            tokens = [tok for tok in s.replace(",", " ").replace(";", " ").split() if tok]
            if len(tokens) == 1:
                v = _parse_finite(tokens[0])
                if v is not None:
                    vals.append(v)
            else:
                for tok in tokens:
                    v = _parse_finite(tok)
                    if v is not None:
                        vals.append(v)
                if len(vals) >= 2 and len(tokens) > 2:
                    break

    if len(vals) < 2:
        raise SystemExit(f"エラー: {axis_name}_file（{path.name}）には2点以上の有限な座標が必要です。")
    if any(not math.isfinite(v) for v in vals):
        raise SystemExit(f"エラー: {axis_name}_file（{path.name}）に NaN/Inf が含まれています。")

    inc = all(vals[i] < vals[i + 1] for i in range(len(vals) - 1))
    dec = all(vals[i] > vals[i + 1] for i in range(len(vals) - 1))
    if dec:
        return list(reversed(vals)), True
    if not inc:
        raise SystemExit(
            f"エラー: {axis_name}_file（{path.name}）の座標が狭義単調（重複なし昇順/降順）ではありません。"
        )
    return vals, False


def _finalize_colormap(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    path: Path,
    x_centers: List[float],
    y_centers: List[float],
    z_grid: Any,
    valid_zs: Optional[List[float]],
    raw_rows: int,
    skipped_missing: int,
    skipped_z_nonpos: int,
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
    *,
    z_flat: Optional[bytes] = None,
    data_zmin: Optional[float] = None,
    data_zmax: Optional[float] = None,
) -> ColormapData:
    if data_zmin is None or data_zmax is None:
        if valid_zs:
            data_zmin = min(valid_zs)
            data_zmax = max(valid_zs)

    norm = str(cfg.get("norm", "linear"))
    clim = cfg.get("clim")
    if clim is not None:
        vmin, vmax = float(clim[0]), float(clim[1])
        if norm == "log" and (vmin <= 0.0 or vmax <= 0.0):
            raise SystemExit("エラー: 対数カラーマップの clim は正の値で指定してください。")
    else:
        if data_zmin is None or data_zmax is None:
            raise SystemExit(f"エラー: カラーマップ '{cfg['name']}' の有効な z 値がありません。")
        dmin, dmax = data_zmin, data_zmax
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

    if cfg.get("colors") is not None or cfg.get("stops") is not None:
        base_stops = parse_custom_cmap(cfg.get("colors"), cfg.get("stops"), f"colormap '{cfg['name']}'")
        cmap_name = str(cfg["name"])
        is_rev_suffix = False
    else:
        default_cmap = "coolwarm" if norm == "diverging-zero" else "viridis"
        cmap_name = str(cfg.get("cmap") or default_cmap).strip().lower()
        is_rev_suffix = cmap_name.endswith("_r")
        base_key = cmap_name[:-2] if is_rev_suffix else cmap_name
        if custom_cmaps and base_key in custom_cmaps:
            base_stops = custom_cmaps[base_key]
        elif base_key in _CMAP_STOPS:
            cs = _CMAP_STOPS[base_key]
            m = len(cs) - 1
            base_stops = [(i / m, rgb) for i, rgb in enumerate(cs)]
        else:
            valid = ", ".join(sorted(_CMAP_STOPS.keys()))
            raise SystemExit(
                f"エラー: 未知のカラーマップ '{cmap_name}' です（候補: {valid}、または [colormaps.*] 定義名）。"
            )

    if bool(cfg.get("reverse", False)) ^ is_rev_suffix:
        resolved_stops = [(1.0 - p, rgb) for p, rgb in reversed(base_stops)]
    else:
        resolved_stops = list(base_stops)

    return ColormapData(
        name=str(cfg["name"]),
        source_file=path.name,
        x_axis=str(cfg.get("x_axis", "x")),
        y_axis=str(cfg.get("y_axis", "y")),
        x_centers=x_centers,
        y_centers=y_centers,
        x_edges=_compute_edges(x_centers),
        y_edges=_compute_edges(y_centers),
        z_grid=z_grid,
        vmin=vmin,
        vmax=vmax,
        cmap=cmap_name,
        norm=norm,
        alpha=float(cfg.get("alpha", 1.0)),
        interpolation=str(cfg.get("interpolation", "nearest")),
        colorbar=bool(cfg.get("colorbar", True)),
        colorbar_label=str(cfg.get("colorbar_label", "")),
        colorbar_unit=str(cfg.get("colorbar_unit", "")),
        colorbar_ticks=int(cfg.get("colorbar_ticks", 5)),
        colorbar_tick_step=float(cfg["colorbar_tick_step"]) if cfg.get("colorbar_tick_step") is not None else None,
        raw_rows=raw_rows,
        skipped_missing=skipped_missing,
        skipped_z_nonpos=skipped_z_nonpos,
        raster_dpi=int(cfg.get("raster_dpi") or theme.get("cmap_raster_dpi", 300)),
        stops=resolved_stops,
        colorbar_tick_values=cfg.get("colorbar_tick_values"),
        colorbar_tick_labels=cfg.get("colorbar_tick_labels"),
        colorbar_position=str(cfg.get("colorbar_position", "right")),
        z_flat=z_flat,
        data_zmin=data_zmin,
        data_zmax=data_zmax,
    )


def _load_colormap_matrix(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
) -> ColormapData:
    path: Path = cfg["file"]
    dtype = str(cfg.get("dtype") or "f64").strip().lower()
    endian = str(cfg.get("endian") or "little").strip().lower()
    fortran_record = bool(cfg.get("fortran_record", False))
    flip_x = bool(cfg.get("flip_x", False))
    flip_y = bool(cfg.get("flip_y", False))
    norm = str(cfg.get("norm", "linear"))

    x_coords: Optional[List[float]] = None
    y_coords: Optional[List[float]] = None
    if cfg.get("x_file") is not None:
        x_coords, rev_x = _read_coord_file(cfg["x_file"], dtype, endian, fortran_record, "x")
        flip_x = flip_x ^ rev_x
    if cfg.get("y_file") is not None:
        y_coords, rev_y = _read_coord_file(cfg["y_file"], dtype, endian, fortran_record, "y")
        flip_y = flip_y ^ rev_y

    x_range = tuple(cfg["x_range"]) if cfg.get("x_range") is not None else None
    y_range = tuple(cfg["y_range"]) if cfg.get("y_range") is not None else None
    origin_raw = cfg.get("origin")
    origin = (float(origin_raw[0]), float(origin_raw[1])) if origin_raw is not None else (0.0, 0.0)

    # Rust 直結経路（1024x1024 matrix CSV を Python 2D list 化せず z_flat で保持）
    if _rs is not None and hasattr(_rs, "load_matrix_csv_rs"):
        try:
            xs_rs, ys_rs, z_flat, nx_rs, ny_rs, zmin_rs, zmax_rs, nan_cnt_rs, nonpos_rs = _rs.load_matrix_csv_rs(
                str(path),
                str(cfg.get("delimiter") or "auto"),
                bool(cfg.get("transpose", False)),
                bool(cfg.get("nonuniform", False)),
                int(cfg.get("skip_rows", 0)),
                (float(x_range[0]), float(x_range[1])) if x_range is not None else None,
                (float(y_range[0]), float(y_range[1])) if y_range is not None else None,
                float(cfg["dx"]) if cfg.get("dx") is not None else None,
                float(cfg["dy"]) if cfg.get("dy") is not None else None,
                origin,
                x_coords,
                y_coords,
                flip_x,
                flip_y,
                float(cfg["nan_value"]) if cfg.get("nan_value") is not None else None,
                str(cfg.get("normalize", "none")),
                float(cfg.get("z_scale", 1.0)),
                float(cfg.get("z_offset", 0.0)),
                norm == "log",
            )
        except (ValueError, FileNotFoundError) as exc:
            raise SystemExit(f"エラー: {exc}")
        return _finalize_colormap(
            cfg, theme, path, xs_rs, ys_rs, None, None,
            nx_rs * ny_rs, nan_cnt_rs, nonpos_rs, custom_cmaps,
            z_flat=z_flat, data_zmin=zmin_rs, data_zmax=zmax_rs,
        )

    try:
        mg = load_matrix_csv(
            path,
            delimiter=str(cfg.get("delimiter") or "auto"),
            transpose=bool(cfg.get("transpose", False)),
            nonuniform=bool(cfg.get("nonuniform", False)),
            skip_rows=int(cfg.get("skip_rows", 0)),
            x_range=x_range,  # type: ignore[arg-type]
            y_range=y_range,  # type: ignore[arg-type]
            dx=float(cfg["dx"]) if cfg.get("dx") is not None else None,
            dy=float(cfg["dy"]) if cfg.get("dy") is not None else None,
            origin=origin,
            x_coords=x_coords,
            y_coords=y_coords,
            flip_x=flip_x,
            flip_y=flip_y,
            nan_value=cfg.get("nan_value"),
            normalize=str(cfg.get("normalize", "none")),
            z_scale=float(cfg.get("z_scale", 1.0)),
            z_offset=float(cfg.get("z_offset", 0.0)),
        )
    except (ValueError, FileNotFoundError) as exc:
        raise SystemExit(f"エラー: {exc}")

    z_grid: List[List[Optional[float]]] = []
    valid_zs: List[float] = []
    skipped_missing = 0
    skipped_z_nonpos = 0
    for row in mg.z:
        out_row: List[Optional[float]] = []
        for zv in row:
            if not math.isfinite(zv):
                skipped_missing += 1
                out_row.append(None)
            elif norm == "log" and zv <= 0.0:
                skipped_z_nonpos += 1
                out_row.append(None)
            else:
                out_row.append(zv)
                valid_zs.append(zv)
        z_grid.append(out_row)

    return _finalize_colormap(
        cfg, theme, path, mg.x, mg.y, z_grid, valid_zs,
        mg.nx * mg.ny, skipped_missing, skipped_z_nonpos, custom_cmaps,
    )


def _bin_size_hint(actual_bytes: int, nx: int, ny: int, itemsize: int, dtype: str) -> str:
    n = nx * ny
    if n <= 0:
        return ""
    if actual_bytes == n * 4 and itemsize != 4:
        return " ヒント: dtype = \"f32\"（4バイト）の可能性があります。"
    if actual_bytes == n * 8 and itemsize != 8:
        return " ヒント: dtype = \"f64\"（8バイト）の可能性があります。"
    if actual_bytes == n * itemsize + 8:
        return " ヒント: 先頭・末尾に4バイトのレコード長が付いているため fortran_record = true の可能性があります。"
    if actual_bytes == n * itemsize + ny * 8:
        return " ヒント: 各行がFortranレコードになっているため fortran_record = true の可能性があります。"
    diff = actual_bytes - n * itemsize
    if diff > 0:
        return f" ヒント: 余剰 {diff} バイトがあります（skip_bytes = {diff} や shape = [{nx}, {ny}] を確認）。"
    return f" ヒント: {abs(diff)} バイト不足しています（shape = [{nx}, {ny}] や dtype='{dtype}' を確認）。"


def _load_colormap_binary(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
) -> ColormapData:
    path: Path = cfg["file"]
    dtype = str(cfg.get("dtype") or "f64").strip().lower()
    endian = str(cfg.get("endian") or "little").strip().lower()
    skip_bytes = int(cfg.get("skip_bytes") or 0)
    fortran_record = bool(cfg.get("fortran_record", False))
    bin_format = str(cfg.get("bin_format") or "grid").strip().lower()
    order_key = str(cfg.get("order") or "x-fast").strip().lower()
    order = _ORDER_ALIASES.get(order_key, "x-fast")
    flip_x = bool(cfg.get("flip_x", False))
    flip_y = bool(cfg.get("flip_y", False))
    nan_val = float(cfg["nan_value"]) if cfg.get("nan_value") is not None else None
    norm = str(cfg.get("norm", "linear"))
    _, itemsize, _ = _DTYPE_SPECS[dtype]

    if bin_format == "records":
        _, vals = _read_binary_payload(path, dtype, endian, skip_bytes, fortran_record)
        rec_cols = int(cfg.get("record_cols") or 3)
        if rec_cols < 3:
            raise SystemExit("エラー: bin_format='records' では record_cols は 3 以上を指定してください。")
        if len(vals) % rec_cols != 0:
            raise SystemExit(
                f"エラー: 要素数（{len(vals)}）が record_cols（{rec_cols}）で割り切れません（{path.name}）。"
            )
        n_rows = len(vals) // rec_cols
        x_eval = _build_accessor(cfg["x"], "x", None, rec_cols, default_idx0=0, source_name=path.name)
        y_eval = _build_accessor(cfg["y"], "y", None, rec_cols, default_idx0=1, source_name=path.name)
        z_eval = _build_accessor(cfg["z"], "z", None, rec_cols, default_idx0=2, source_name=path.name)
        assert x_eval is not None and y_eval is not None and z_eval is not None

        pts: List[Tuple[float, float, Optional[float]]] = []
        raw_xs: List[float] = []
        raw_ys: List[float] = []
        valid_zs: List[float] = []
        skipped_missing = skipped_z_nonpos = 0
        for r_i in range(n_rows):
            base = r_i * rec_cols
            row_vals: List[Optional[float]] = [
                v if math.isfinite(v) else None for v in vals[base : base + rec_cols]
            ]
            xv, yv, zv = x_eval(row_vals, r_i), y_eval(row_vals, r_i), z_eval(row_vals, r_i)
            if xv is None or yv is None:
                skipped_missing += 1
                continue
            raw_xs.append(xv)
            raw_ys.append(yv)
            if zv is None or (nan_val is not None and abs(zv - nan_val) <= 1e-12 * max(1.0, abs(nan_val))):
                skipped_missing += 1
                pts.append((xv, yv, None))
            elif norm == "log" and zv <= 0.0:
                skipped_z_nonpos += 1
                pts.append((xv, yv, None))
            else:
                valid_zs.append(zv)
                pts.append((xv, yv, zv))

        if not pts:
            raise SystemExit(f"エラー: 有効なバイナリ座標点が0件です: {path.name}")
        x_centers, _ = _cluster_coords(raw_xs)
        y_centers, _ = _cluster_coords(raw_ys)
        nx, ny = len(x_centers), len(y_centers)
        if nx < 2 or ny < 2:
            raise SystemExit(f"エラー: カラーマップには異なるx・y座標が各2点以上必要です（{path.name}: nx={nx}, ny={ny}）。")
        sums = [[0.0] * nx for _ in range(ny)]
        counts = [[0] * nx for _ in range(ny)]
        for xv, yv, zv in pts:
            if zv is None:
                continue
            ix, iy = _nearest_center_idx(x_centers, xv), _nearest_center_idx(y_centers, yv)
            sums[iy][ix] += zv
            counts[iy][ix] += 1
        z_grid = [[sums[iy][ix] / counts[iy][ix] if counts[iy][ix] > 0 else None for ix in range(nx)] for iy in range(ny)]
        return _finalize_colormap(cfg, theme, path, x_centers, y_centers, z_grid, valid_zs, n_rows, skipped_missing, skipped_z_nonpos, custom_cmaps)

    # bin_format == "grid"
    x_centers_file: Optional[List[float]] = None
    y_centers_file: Optional[List[float]] = None
    if cfg.get("x_file") is not None:
        x_centers_file, rev_x = _read_coord_file(cfg["x_file"], dtype, endian, fortran_record, "x")
        flip_x = flip_x ^ rev_x
    if cfg.get("y_file") is not None:
        y_centers_file, rev_y = _read_coord_file(cfg["y_file"], dtype, endian, fortran_record, "y")
        flip_y = flip_y ^ rev_y

    shape = cfg.get("shape")
    if shape is not None:
        nx, ny = int(shape[0]), int(shape[1])
        if x_centers_file is not None and len(x_centers_file) != nx:
            raise SystemExit(f"エラー: shape[0]={nx} と x_file の点数（{len(x_centers_file)}）が一致しません。")
        if y_centers_file is not None and len(y_centers_file) != ny:
            raise SystemExit(f"エラー: shape[1]={ny} と y_file の点数（{len(y_centers_file)}）が一致しません。")
    elif x_centers_file is not None and y_centers_file is not None:
        nx, ny = len(x_centers_file), len(y_centers_file)
    else:
        raise SystemExit(
            f"エラー: バイナリグリッド '{path.name}' には shape = [nx, ny]（または x_file と y_file の両方）の指定が必要です。"
        )
    if nx < 2 or ny < 2:
        raise SystemExit(f"エラー: shape は [2以上, 2以上] で指定してください（指定: [{nx}, {ny}]）。")

    if x_centers_file is not None:
        x_centers = x_centers_file
    elif cfg.get("x_range") is not None:
        x0, x1 = float(cfg["x_range"][0]), float(cfg["x_range"][1])
        x_centers = [x0 + (x1 - x0) * i / (nx - 1) for i in range(nx)]
    else:
        x_centers = [float(i) for i in range(nx)]

    if y_centers_file is not None:
        y_centers = y_centers_file
    elif cfg.get("y_range") is not None:
        y0, y1 = float(cfg["y_range"][0]), float(cfg["y_range"][1])
        y_centers = [y0 + (y1 - y0) * j / (ny - 1) for j in range(ny)]
    else:
        y_centers = [float(j) for j in range(ny)]

    # Rust 直結経路（2048x2048+ の生バイナリを並列デコードして z_flat に保持）
    if _rs is not None and hasattr(_rs, "load_binary_grid_rs"):
        try:
            z_flat, nx_rs, ny_rs, zmin_rs, zmax_rs, smiss_rs, snonpos_rs = _rs.load_binary_grid_rs(
                str(path),
                nx,
                ny,
                dtype,
                endian,
                order,
                flip_x,
                flip_y,
                skip_bytes,
                fortran_record,
                nan_val,
                norm == "log",
            )
        except ValueError as exc:
            msg = str(exc)
            if "バイナリサイズ不一致" in msg:
                actual_b = max(0, path.stat().st_size - skip_bytes)
                msg += _bin_size_hint(actual_b, nx, ny, itemsize, dtype)
            raise SystemExit(f"エラー: {msg}（{path.name}）")
        except FileNotFoundError as exc:
            raise SystemExit(f"エラー: {exc}")
        return _finalize_colormap(
            cfg, theme, path, x_centers, y_centers, None, None,
            nx_rs * ny_rs, smiss_rs, snonpos_rs, custom_cmaps,
            z_flat=z_flat, data_zmin=zmin_rs, data_zmax=zmax_rs,
        )

    body, vals = _read_binary_payload(path, dtype, endian, skip_bytes, fortran_record)
    if len(vals) != nx * ny:
        hint = _bin_size_hint(len(body), nx, ny, itemsize, dtype)
        raise SystemExit(
            f"エラー: バイナリ要素数（{len(vals)}）が shape = [{nx}, {ny}]（計 {nx * ny}）と一致しません（{path.name}）。{hint}"
        )

    z_grid = [[None] * nx for _ in range(ny)]
    valid_zs = []
    skipped_missing = skipped_z_nonpos = 0
    for iy in range(ny):
        dst_y = (ny - 1 - iy) if flip_y else iy
        row = z_grid[dst_y]
        for ix in range(nx):
            src_idx = (iy * nx + ix) if order == "x-fast" else (ix * ny + iy)
            zv = vals[src_idx]
            dst_x = (nx - 1 - ix) if flip_x else ix
            if not math.isfinite(zv) or (nan_val is not None and abs(zv - nan_val) <= 1e-12 * max(1.0, abs(nan_val))):
                skipped_missing += 1
                row[dst_x] = None
            elif norm == "log" and zv <= 0.0:
                skipped_z_nonpos += 1
                row[dst_x] = None
            else:
                row[dst_x] = zv
                valid_zs.append(zv)

    return _finalize_colormap(
        cfg, theme, path, x_centers, y_centers, z_grid, valid_zs,
        nx * ny, skipped_missing, skipped_z_nonpos, custom_cmaps,
    )


def load_colormap(
    cfg: Dict[str, Any],
    theme: Dict[str, Any],
    custom_cmaps: Optional[Dict[str, List[Tuple[float, Tuple[int, int, int]]]]] = None,
) -> ColormapData:
    path: Path = cfg["file"]
    if not path.exists():
        raise SystemExit(f"エラー: カラーマップファイルが見つかりません: {path}")
    if is_matrix_colormap_cfg(cfg):
        return _load_colormap_matrix(cfg, theme, custom_cmaps=custom_cmaps)
    if is_binary_colormap_cfg(cfg):
        return _load_colormap_binary(cfg, theme, custom_cmaps=custom_cmaps)

    norm = str(cfg.get("norm", "linear"))

    # Rust 直結経路（1024x1024 等の 3 列テキスト x, y, z を並列パース＋高速クラスタリング）
    if _rs is not None and hasattr(_rs, "load_xyz_text_rs"):
        delim, sample_cells = _peek_table_header(path, cfg.get("delimiter"))
        explicit_has_header = cfg.get("has_header")
        specs = (cfg["x"], cfg["y"], cfg["z"])
        if explicit_has_header is not None:
            has_header = bool(explicit_has_header)
        elif any(_needs_header_lookup(sp) for sp in specs):
            has_header = True
        else:
            has_header = not _is_numeric_row(sample_cells[0])

        headers_p: Optional[List[str]] = sample_cells[0] if has_header else None
        num_cols_p = max(len(r) for r in sample_cells)
        ax_aff = _parse_affine_col_local(cfg["x"], headers_p, num_cols_p, 0)
        ay_aff = _parse_affine_col_local(cfg["y"], headers_p, num_cols_p, 1)
        az_aff = _parse_affine_col_local(cfg["z"], headers_p, num_cols_p, 2)
        if ax_aff is not None and ay_aff is not None and az_aff is not None:
            try:
                rs_out = _rs.load_xyz_text_rs(
                    str(path),
                    delim,
                    has_header,
                    ax_aff[0], ax_aff[1], ax_aff[2], ax_aff[3],
                    ay_aff[0], ay_aff[1], ay_aff[2], ay_aff[3],
                    az_aff[0], az_aff[1], az_aff[2], az_aff[3],
                    float(cfg["nan_value"]) if cfg.get("nan_value") is not None else None,
                    norm == "log",
                )
            except (ValueError, FileNotFoundError) as exc:
                raise SystemExit(f"エラー: {exc}")
            if rs_out is not None:
                xc_rs, yc_rs, z_flat, _nx, _ny, raw_rows, sk_miss, sk_nonpos, zmin_rs, zmax_rs = rs_out
                return _finalize_colormap(
                    cfg, theme, path, xc_rs, yc_rs, None, None,
                    raw_rows, sk_miss, sk_nonpos, custom_cmaps,
                    z_flat=z_flat, data_zmin=zmin_rs, data_zmax=zmax_rs,
                )

    _, raw_rows_with_blocks = _read_table_file(path, cfg.get("delimiter"))
    explicit_has_header = cfg.get("has_header")
    specs = (cfg["x"], cfg["y"], cfg["z"])
    if explicit_has_header is not None:
        has_header = bool(explicit_has_header)
    elif any(_needs_header_lookup(sp) for sp in specs):
        has_header = True
    else:
        has_header = not _is_numeric_row(raw_rows_with_blocks[0][1])

    if has_header:
        headers: Optional[List[str]] = raw_rows_with_blocks[0][1]
        data_rows = [cells for _, cells in raw_rows_with_blocks[1:]]
        num_cols = max((len(headers), *(len(r) for r in data_rows))) if data_rows else len(headers)
    else:
        headers = None
        data_rows = [cells for _, cells in raw_rows_with_blocks]
        num_cols = max(len(r) for r in data_rows)

    if not data_rows:
        raise SystemExit(f"エラー: データ行が存在しません: {path}")

    x_eval = _build_accessor(cfg["x"], "x", headers, num_cols, default_idx0=0, source_name=path.name)
    y_eval = _build_accessor(cfg["y"], "y", headers, num_cols, default_idx0=1, source_name=path.name)
    z_eval = _build_accessor(cfg["z"], "z", headers, num_cols, default_idx0=2, source_name=path.name)
    assert x_eval is not None and y_eval is not None and z_eval is not None

    nan_val = float(cfg["nan_value"]) if cfg.get("nan_value") is not None else None
    pts: List[Tuple[float, float, Optional[float]]] = []
    raw_xs: List[float] = []
    raw_ys: List[float] = []
    valid_zs: List[float] = []
    skipped_missing = 0
    skipped_z_nonpos = 0

    for idx, cells in enumerate(data_rows):
        row_vals = [_parse_finite(c) for c in cells]
        xv = x_eval(row_vals, idx)
        yv = y_eval(row_vals, idx)
        zv = z_eval(row_vals, idx)
        if xv is None or yv is None:
            skipped_missing += 1
            continue
        raw_xs.append(xv)
        raw_ys.append(yv)
        if zv is None or (nan_val is not None and abs(zv - nan_val) <= 1e-12 * max(1.0, abs(nan_val))):
            skipped_missing += 1
            pts.append((xv, yv, None))
        elif norm == "log" and zv <= 0.0:
            skipped_z_nonpos += 1
            pts.append((xv, yv, None))
        else:
            valid_zs.append(zv)
            pts.append((xv, yv, zv))

    if not pts:
        raise SystemExit(f"エラー: カラーマップの有効な座標点が0件です: {path}")

    x_centers, _ = _cluster_coords(raw_xs)
    y_centers, _ = _cluster_coords(raw_ys)
    nx, ny = len(x_centers), len(y_centers)
    if nx < 2 or ny < 2:
        raise SystemExit(
            f"エラー: カラーマップには異なるx・y座標がそれぞれ2点以上必要です（{path.name}: nx={nx}, ny={ny}）。"
        )

    sums = [[0.0] * nx for _ in range(ny)]
    counts = [[0] * nx for _ in range(ny)]
    for xv, yv, zv in pts:
        if zv is None:
            continue
        ix = _nearest_center_idx(x_centers, xv)
        iy = _nearest_center_idx(y_centers, yv)
        sums[iy][ix] += zv
        counts[iy][ix] += 1

    z_grid: List[List[Optional[float]]] = [
        [sums[iy][ix] / counts[iy][ix] if counts[iy][ix] > 0 else None for ix in range(nx)]
        for iy in range(ny)
    ]

    return _finalize_colormap(
        cfg, theme, path, x_centers, y_centers, z_grid, valid_zs,
        len(data_rows), skipped_missing, skipped_z_nonpos, custom_cmaps,
    )


def render_colormap_png(
    cm: ColormapData,
    xa: AxisSpec,
    ya: AxisSpec,
    pw_mm: float,
    ph_mm: float,
    out_path: Path,
) -> Optional[Dict[str, float]]:
    base_lut = _build_lut_from_stops(cm.stops) if cm.stops else _build_lut(cm.cmap)
    lut = _apply_alpha_to_lut(base_lut, cm.alpha)

    env_cap = os.environ.get("FELPLOT_MAX_CMAP_PX", "").strip()
    max_nearest_px = max(1000, int(env_cap)) if env_cap.isdigit() else 2048
    max_bilinear_px = 1024 if _rs is not None else 400

    # Rust 高速経路（z_flat をゼロコピー参照し、1024x1024 / 2048x2048 を縮小せず並列 PNG 出力）
    if _rs is not None and hasattr(_rs, "render_grid_png_rs") and cm.z_flat is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        lut_bytes = b"".join(lut)
        res = _rs.render_grid_png_rs(
            cm.x_centers,
            cm.y_centers,
            cm.z_flat,
            len(cm.x_centers),
            len(cm.y_centers),
            float(xa.t_lo),
            float(xa.t_hi),
            xa.scale == "log",
            bool(xa.reversed),
            float(ya.t_lo),
            float(ya.t_hi),
            ya.scale == "log",
            bool(ya.reversed),
            float(pw_mm),
            float(ph_mm),
            int(cm.raster_dpi),
            float(cm.vmin),
            float(cm.vmax),
            str(cm.norm),
            float(cm.alpha),
            str(cm.interpolation),
            lut_bytes,
            str(out_path),
            max_nearest_px,
            max_bilinear_px,
        )
        if res is None:
            return None
        x_mm, y_mm, vis_w_mm, vis_h_mm = res
        return {
            "x_mm": round(x_mm, 4),
            "y_mm": round(y_mm, 4),
            "w_mm": round(vis_w_mm, 4),
            "h_mm": round(vis_h_mm, 4),
        }

    valid_ix = [i for i, xc in enumerate(cm.x_centers) if xa.in_domain(xc)]
    valid_iy = [j for j, yc in enumerate(cm.y_centers) if ya.in_domain(yc)]
    if len(valid_ix) < 1 or len(valid_iy) < 1:
        return None

    sub_xc = [xa.transform(cm.x_centers[i]) for i in valid_ix]
    sub_yc = [ya.transform(cm.y_centers[j]) for j in valid_iy]
    tx_edges = _compute_edges(sub_xc) if len(sub_xc) >= 2 else [sub_xc[0] - 0.5, sub_xc[0] + 0.5]
    ty_edges = _compute_edges(sub_yc) if len(sub_yc) >= 2 else [sub_yc[0] - 0.5, sub_yc[0] + 0.5]

    norm_xe = [(e - xa.t_lo) / (xa.t_hi - xa.t_lo) for e in tx_edges]
    norm_ye = [(e - ya.t_lo) / (ya.t_hi - ya.t_lo) for e in ty_edges]
    norm_xc = [(c - xa.t_lo) / (xa.t_hi - xa.t_lo) for c in sub_xc]
    norm_yc = [(c - ya.t_lo) / (ya.t_hi - ya.t_lo) for c in sub_yc]

    vx0 = max(0.0, norm_xe[0])
    vx1 = min(1.0, norm_xe[-1])
    vy0 = max(0.0, norm_ye[0])
    vy1 = min(1.0, norm_ye[-1])
    if vx1 <= vx0 or vy1 <= vy0:
        return None

    vis_w_mm = (vx1 - vx0) * pw_mm
    vis_h_mm = (vy1 - vy0) * ph_mm
    raw_w = max(1, int(round(vis_w_mm / 25.4 * cm.raster_dpi)))
    raw_h = max(1, int(round(vis_h_mm / 25.4 * cm.raster_dpi)))

    if cm.interpolation == "bilinear" and len(valid_ix) >= 2 and len(valid_iy) >= 2:
        img_w = min(max(raw_w, 64), 400)
        img_h = min(max(raw_h, 64), 400)
    else:
        img_w = min(max(raw_w, len(valid_ix)), 1000)
        img_h = min(max(raw_h, len(valid_iy)), 1000)

    transparent = b"\x00\x00\x00\x00"
    rgba = bytearray(img_w * img_h * 4)

    if cm.interpolation == "bilinear" and len(valid_ix) >= 2 and len(valid_iy) >= 2:
        def _bilerp_axis(coords: List[float], img_n: int, v0: float, v1: float, flip: bool) -> List[Tuple[int, int, float]]:
            res: List[Tuple[int, int, float]] = []
            m = len(coords)
            for p in range(img_n):
                frac = (p + 0.5) / img_n
                nc = (v1 - frac * (v1 - v0)) if flip else (v0 + frac * (v1 - v0))
                if nc <= coords[0]:
                    res.append((0, 0, 0.0))
                elif nc >= coords[-1]:
                    res.append((m - 1, m - 1, 0.0))
                else:
                    j = bisect_right(coords, nc) - 1
                    span = coords[j + 1] - coords[j]
                    w = (nc - coords[j]) / span if span > 0 else 0.0
                    res.append((j, j + 1, w))
            return res

        x_map = _bilerp_axis(norm_xc, img_w, vx0, vx1, flip=xa.reversed)
        y_map = _bilerp_axis(norm_yc, img_h, vy0, vy1, flip=(not ya.reversed))
        tz = [
            [
                (
                    math.log10(cm.z_grid[j][i])  # type: ignore[arg-type]
                    if (cm.z_grid[j][i] is not None and cm.norm == "log")
                    else cm.z_grid[j][i]
                )
                for i in valid_ix
            ]
            for j in valid_iy
        ]
        t_lo = math.log10(cm.vmin) if cm.norm == "log" else cm.vmin
        t_hi = math.log10(cm.vmax) if cm.norm == "log" else cm.vmax

        pos = 0
        for iy0, iy1, wy in y_map:
            row0 = tz[iy0]
            row1 = tz[iy1]
            in_y = iy0 if wy < 0.5 else iy1
            row_n = tz[in_y]
            ow_y = 1.0 - wy
            for ix0, ix1, wx in x_map:
                in_x = ix0 if wx < 0.5 else ix1
                if row_n[in_x] is None:
                    rgba[pos : pos + 4] = transparent
                    pos += 4
                    continue
                ow_x = 1.0 - wx
                acc = 0.0
                wsum = 0.0
                for v_c, wc in (
                    (row0[ix0], ow_x * ow_y),
                    (row0[ix1], wx * ow_y),
                    (row1[ix0], ow_x * wy),
                    (row1[ix1], wx * wy),
                ):
                    if v_c is not None and wc > 0.0:
                        acc += v_c * wc
                        wsum += wc
                if wsum <= 0.0:
                    rgba[pos : pos + 4] = transparent
                else:
                    val = acc / wsum
                    if cm.norm == "log":
                        t = (val - t_lo) / max(t_hi - t_lo, 1e-15)
                    else:
                        t = map_value_to_t(val, t_lo, t_hi, cm.norm)
                    rgba[pos : pos + 4] = lut[int(round(max(0.0, min(1.0, t)) * 255.0))]
                pos += 4
    else:
        ix_map: List[int] = []
        for px in range(img_w):
            frac = (px + 0.5) / img_w
            nc = (vx1 - frac * (vx1 - vx0)) if xa.reversed else (vx0 + frac * (vx1 - vx0))
            j = bisect_right(norm_xe, nc) - 1
            ix_map.append(max(0, min(len(valid_ix) - 1, j)))
        iy_map: List[int] = []
        for py in range(img_h):
            frac = (py + 0.5) / img_h
            nc = (vy0 + frac * (vy1 - vy0)) if ya.reversed else (vy1 - frac * (vy1 - vy0))
            j = bisect_right(norm_ye, nc) - 1
            iy_map.append(max(0, min(len(valid_iy) - 1, j)))

        idx_grid: List[List[bytes]] = []
        for j in valid_iy:
            row_px: List[bytes] = []
            for i in valid_ix:
                zv = cm.z_grid[j][i]
                if zv is None:
                    row_px.append(transparent)
                else:
                    t = map_value_to_t(zv, cm.vmin, cm.vmax, cm.norm)
                    row_px.append(lut[int(round(max(0.0, min(1.0, t)) * 255.0))])
            idx_grid.append(row_px)

        pos = 0
        for iy in iy_map:
            src_row = idx_grid[iy]
            for ix in ix_map:
                rgba[pos : pos + 4] = src_row[ix]
                pos += 4

    write_rgba_png(out_path, img_w, img_h, bytes(rgba))
    x_mm = ((1.0 - vx1) if xa.reversed else vx0) * pw_mm
    y_mm = (vy0 if ya.reversed else (1.0 - vy1)) * ph_mm
    return {
        "x_mm": round(x_mm, 4),
        "y_mm": round(y_mm, 4),
        "w_mm": round(vis_w_mm, 4),
        "h_mm": round(vis_h_mm, 4),
    }


def render_colorbar_png(
    out_path: Path,
    cmap_name: str,
    vmin: float,
    vmax: float,
    norm: str,
    height_px: int = 256,
    width_px: int = 4,
    stops: Optional[List[Tuple[float, Tuple[int, int, int]]]] = None,
    orientation: str = "vertical",
) -> None:
    lut = _build_lut_from_stops(stops) if stops else _build_lut(cmap_name)
    if orientation == "horizontal":
        w = max(height_px, width_px)
        h = min(height_px, width_px)
        row_buf = bytearray(w * 4)
        for px_i in range(w):
            frac = px_i / max(w - 1, 1)
            if norm == "diverging-zero":
                val = vmin + frac * (vmax - vmin)
                t = map_value_to_t(val, vmin, vmax, "diverging-zero")
            else:
                t = frac
            row_buf[px_i * 4 : px_i * 4 + 4] = lut[int(round(max(0.0, min(1.0, t)) * 255.0))]
        write_rgba_png(out_path, w, h, bytes(row_buf) * h)
        return

    rgba = bytearray(width_px * height_px * 4)
    pos = 0
    for py in range(height_px):
        frac = 1.0 - py / max(height_px - 1, 1)
        if norm == "diverging-zero":
            val = vmin + frac * (vmax - vmin)
            t = map_value_to_t(val, vmin, vmax, "diverging-zero")
        else:
            t = frac
        px = lut[int(round(max(0.0, min(1.0, t)) * 255.0))]
        for _ in range(width_px):
            rgba[pos : pos + 4] = px
            pos += 4
    write_rgba_png(out_path, width_px, height_px, bytes(rgba))
