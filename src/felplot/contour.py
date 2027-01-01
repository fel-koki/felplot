from __future__ import annotations

import array
import bisect
import math
import os
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .styles_ext import interpolate_cmap_rgb

try:
    if os.environ.get("FELPLOT_NO_RS") == "1":
        _rs = None
    else:
        import _felplot_rs as _rs
except ImportError:
    _rs = None

_VALID_NORMALIZE = ("none", "max", "absmax", "minmax")
_VALID_EXTEND = ("neither", "both", "min", "max")


def _unpack_le_f64_2d(z_flat: bytes, nx: int, ny: int) -> List[List[float]]:
    arr = array.array("d")
    arr.frombytes(z_flat)
    if sys.byteorder == "big":
        arr.byteswap()
    return [list(arr[j * nx : (j + 1) * nx]) for j in range(ny)]


def _pack_le_f64_2d(z: Sequence[Sequence[float]], nx: int, ny: int) -> bytes:
    arr = array.array("d", (float(v) for row in z for v in row))
    if sys.byteorder == "big":
        arr.byteswap()
    return arr.tobytes()


@dataclass
class MatrixGrid:
    x: List[float]                # 昇順（長さ nx）
    y: List[float]                # 昇順（長さ ny）
    z: Any                        # z[iy][ix]（形状 ny × nx）。z_flat 保持時はアクセス時に遅延展開
    nx: int
    ny: int
    zmin: Optional[float]
    zmax: Optional[float]
    nan_count: int
    z_flat: Optional[bytes] = field(default=None, repr=False)
    _z_cache: Optional[List[List[float]]] = field(default=None, init=False, repr=False, compare=False)


# z_flat から遅延展開しつつ、従来どおり MatrixGrid(..., z=...) での構築・代入も維持する
def _mg_get_z(self: MatrixGrid) -> List[List[float]]:
    cached = self._z_cache
    if cached is not None:
        return cached
    if self.z_flat is not None:
        mat = _unpack_le_f64_2d(self.z_flat, self.nx, self.ny)
        self._z_cache = mat
        return mat
    return []


def _mg_set_z(self: MatrixGrid, val: Any) -> None:
    if isinstance(val, property) or val is None:
        self._z_cache = None
    else:
        self._z_cache = val


MatrixGrid.z = property(_mg_get_z, _mg_set_z)  # type: ignore[assignment]


@dataclass
class ContourPolyline:
    level: float
    points: List[Tuple[float, float]]  # データ座標 (x, y)
    closed: bool


def _detect_delimiter(lines: Sequence[str], delimiter: str) -> Optional[str]:
    d = delimiter.strip().lower()
    if d == "comma" or d == ",":
        return ","
    if d == "tab" or d in ("\t", "\\t"):
        return "\t"
    if d == "semicolon" or d == ";":
        return ";"
    if d == "whitespace" or d == " ":
        return None
    sample = lines[0]
    for cand in (",", "\t", ";"):
        if cand in sample:
            return cand
    return None


def _split_row(line: str, sep: Optional[str]) -> List[str]:
    if sep is None:
        return line.split()
    return [tok.strip() for tok in line.split(sep)]


def _read_1d_text_coords(path: Path, delimiter: str = "auto") -> List[float]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        raise ValueError(f"座標ファイルが空です: {path}")
    sep = _detect_delimiter(lines, delimiter)
    vals: List[float] = []
    for ln in lines:
        for tok in _split_row(ln, sep):
            if tok:
                vals.append(float(tok))
    if len(vals) < 2:
        raise ValueError(f"座標ファイルは 2 点以上必要です: {path}")
    return vals


def _linspace(lo: float, hi: float, n: int) -> List[float]:
    if n <= 1:
        return [float(lo)]
    step = (float(hi) - float(lo)) / (n - 1)
    return [float(lo) + i * step for i in range(n)]


def _canonicalize_grid(x: List[float], y: List[float], z: List[List[float]]) -> Tuple[List[float], List[float], List[List[float]]]:
    if x[0] > x[-1]:
        x = list(reversed(x))
        z = [list(reversed(row)) for row in z]
    if y[0] > y[-1]:
        y = list(reversed(y))
        z = list(reversed(z))
    if any(x[i] >= x[i + 1] for i in range(len(x) - 1)):
        raise ValueError("格子の x 座標は単調増加または単調減少である必要があります。")
    if any(y[j] >= y[j + 1] for j in range(len(y) - 1)):
        raise ValueError("格子の y 座標は単調増加または単調減少である必要があります。")
    return x, y, z


def load_matrix_csv(
    file_path: Path,
    *,
    delimiter: str = "auto",
    transpose: bool = False,
    nonuniform: bool = False,
    skip_rows: int = 0,
    x_range: Optional[Tuple[float, float]] = None,
    y_range: Optional[Tuple[float, float]] = None,
    dx: Optional[float] = None,
    dy: Optional[float] = None,
    origin: Tuple[float, float] = (0.0, 0.0),
    x_coords: Optional[Sequence[float]] = None,
    y_coords: Optional[Sequence[float]] = None,
    x_file: Optional[Path] = None,
    y_file: Optional[Path] = None,
    flip_x: bool = False,
    flip_y: bool = False,
    nan_value: Optional[float] = None,
    normalize: str = "none",
    z_scale: float = 1.0,
    z_offset: float = 0.0,
) -> MatrixGrid:
    """
    テキスト行列データ（gnuplot matrix CSV 互換）を MatrixGrid として読み込む。
    正規化・変換の適用順: nan_value置換 -> normalize -> z_scale -> z_offset
    """
    if normalize not in _VALID_NORMALIZE:
        raise ValueError(f"未対応の normalize 指定です: {normalize!r}（候補: {_VALID_NORMALIZE}）")
    if not file_path.is_file():
        raise FileNotFoundError(f"matrix ファイルが見つかりません: {file_path}")

    resolved_xc: Optional[List[float]] = None
    if x_coords is not None:
        resolved_xc = [float(v) for v in x_coords]
    elif x_file is not None:
        resolved_xc = _read_1d_text_coords(x_file, delimiter=delimiter)

    resolved_yc: Optional[List[float]] = None
    if y_coords is not None:
        resolved_yc = [float(v) for v in y_coords]
    elif y_file is not None:
        resolved_yc = _read_1d_text_coords(y_file, delimiter=delimiter)

    # Rust 高速経路（並列 CSV パース＋転置・反転・正規化・昇順化を一括処理し z_flat で保持）
    if _rs is not None and hasattr(_rs, "load_matrix_csv_rs"):
        xs_rs, ys_rs, z_flat, nx_rs, ny_rs, zmin_rs, zmax_rs, nan_cnt_rs, _ = _rs.load_matrix_csv_rs(
            str(file_path),
            str(delimiter),
            bool(transpose),
            bool(nonuniform),
            int(skip_rows),
            (float(x_range[0]), float(x_range[1])) if x_range is not None else None,
            (float(y_range[0]), float(y_range[1])) if y_range is not None else None,
            float(dx) if dx is not None else None,
            float(dy) if dy is not None else None,
            (float(origin[0]), float(origin[1])),
            resolved_xc,
            resolved_yc,
            bool(flip_x),
            bool(flip_y),
            float(nan_value) if nan_value is not None else None,
            str(normalize),
            float(z_scale),
            float(z_offset),
            False,
        )
        return MatrixGrid(
            x=xs_rs,
            y=ys_rs,
            z=None,
            nx=nx_rs,
            ny=ny_rs,
            zmin=zmin_rs,
            zmax=zmax_rs,
            nan_count=nan_cnt_rs,
            z_flat=z_flat,
        )

    raw = file_path.read_text(encoding="utf-8-sig", errors="replace")
    all_lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if skip_rows > 0:
        all_lines = all_lines[skip_rows:]
    if len(all_lines) < 2:
        raise ValueError(f"matrix ファイルの有効行数が不足しています（2 行以上必要）: {file_path.name}")

    sep = _detect_delimiter(all_lines, delimiter)
    rows_raw: List[List[float]] = []
    for ln_idx, ln in enumerate(all_lines, start=1):
        toks = [t for t in _split_row(ln, sep) if t != ""]
        if not toks:
            continue
        vals: List[float] = []
        for t in toks:
            try:
                vals.append(float(t))
            except ValueError as exc:
                raise ValueError(f"{file_path.name} の有効行 {ln_idx} で数値変換に失敗しました: {t!r}") from exc
        rows_raw.append(vals)

    if len(rows_raw) < 2:
        raise ValueError(f"matrix データが 2 行未満です: {file_path.name}")
    ncols = len(rows_raw[0])
    if ncols < 2:
        raise ValueError(f"matrix データが 2 列未満です: {file_path.name}")
    for r_i, r in enumerate(rows_raw):
        if len(r) != ncols:
            raise ValueError(
                f"{file_path.name} の行列列数が不揃いです（先頭行: {ncols} 列, 有効行 {r_i + 1}: {len(r)} 列）。"
            )

    file_x: Optional[List[float]] = None
    file_y: Optional[List[float]] = None
    if nonuniform:
        if len(rows_raw) < 3 or ncols < 3:
            raise ValueError("nonuniform matrix はヘッダ行・列を除き 2×2 以上必要です。")
        file_x = rows_raw[0][1:]
        file_y = [r[0] for r in rows_raw[1:]]
        z = [r[1:] for r in rows_raw[1:]]
    else:
        z = rows_raw

    ny = len(z)
    nx = len(z[0])
    if transpose:
        z = [[z[iy][ix] for iy in range(ny)] for ix in range(nx)]
        file_x, file_y = file_y, file_x
        nx, ny = ny, nx

    if resolved_xc is not None:
        xs = resolved_xc
    elif file_x is not None:
        xs = list(file_x)
    elif x_range is not None:
        xs = _linspace(float(x_range[0]), float(x_range[1]), nx)
    elif dx is not None:
        xs = [float(origin[0]) + i * float(dx) for i in range(nx)]
    else:
        xs = [float(i) for i in range(nx)]

    if resolved_yc is not None:
        ys = resolved_yc
    elif file_y is not None:
        ys = list(file_y)
    elif y_range is not None:
        ys = _linspace(float(y_range[0]), float(y_range[1]), ny)
    elif dy is not None:
        ys = [float(origin[1]) + j * float(dy) for j in range(ny)]
    else:
        ys = [float(j) for j in range(ny)]

    if len(xs) != nx:
        raise ValueError(f"x 座標数（{len(xs)}）が matrix の x 方向点数（{nx}）と一致しません。")
    if len(ys) != ny:
        raise ValueError(f"y 座標数（{len(ys)}）が matrix の y 方向点数（{ny}）と一致しません。")

    if flip_x:
        z = [list(reversed(row)) for row in z]
    if flip_y:
        z = list(reversed(z))

    finite_vals: List[float] = []
    nan_count = 0
    for iy in range(ny):
        row = z[iy]
        for ix in range(nx):
            v = row[ix]
            if nan_value is not None and math.isfinite(v) and abs(v - float(nan_value)) <= 1e-12 * max(1.0, abs(float(nan_value))):
                row[ix] = math.nan
                nan_count += 1
            elif not math.isfinite(v):
                nan_count += 1
            else:
                finite_vals.append(v)

    if finite_vals and normalize != "none":
        raw_min, raw_max = min(finite_vals), max(finite_vals)
        if normalize == "max" and abs(raw_max) > 1e-30:
            inv = 1.0 / raw_max
            z = [[v * inv if math.isfinite(v) else v for v in row] for row in z]
        elif normalize == "absmax":
            amax = max(abs(raw_min), abs(raw_max))
            if amax > 1e-30:
                inv = 1.0 / amax
                z = [[v * inv if math.isfinite(v) else v for v in row] for row in z]
        elif normalize == "minmax" and raw_max > raw_min:
            span = raw_max - raw_min
            z = [[(v - raw_min) / span if math.isfinite(v) else v for v in row] for row in z]

    if z_scale != 1.0 or z_offset != 0.0:
        z = [[v * float(z_scale) + float(z_offset) if math.isfinite(v) else v for v in row] for row in z]

    xs, ys, z = _canonicalize_grid(xs, ys, z)
    final_finite = [v for row in z for v in row if math.isfinite(v)]
    zmin = min(final_finite) if final_finite else None
    zmax = max(final_finite) if final_finite else None
    return MatrixGrid(x=xs, y=ys, z=z, nx=nx, ny=ny, zmin=zmin, zmax=zmax, nan_count=nan_count)


def compute_contour_levels(
    grid: MatrixGrid,
    *,
    levels: Optional[Sequence[float]] = None,
    level_count: int = 8,
    level_step: Optional[float] = None,
    level_range: Optional[Tuple[float, float]] = None,
) -> List[float]:
    if levels is not None:
        out = sorted({float(v) for v in levels if math.isfinite(float(v))})
        if not out:
            raise ValueError("levels に有効な数値が含まれていません。")
        return out

    if level_range is not None:
        lo, hi = float(level_range[0]), float(level_range[1])
    elif grid.zmin is not None and grid.zmax is not None:
        lo, hi = grid.zmin, grid.zmax
    else:
        return []

    if hi <= lo:
        return [lo]

    if level_step is not None:
        st = float(level_step)
        if st <= 0.0:
            raise ValueError("level_step は正の数値で指定してください。")
        start = math.ceil(lo / st) * st
        out = []
        k = 0
        while True:
            val = start + k * st
            if val > hi + 1e-12 * st or k > 500:
                break
            out.append(round(val, 12))
            k += 1
        return out

    cnt = max(1, int(level_count))
    step = (hi - lo) / (cnt + 1)
    return [lo + (i + 1) * step for i in range(cnt)]


def _interp_edge(
    edge_id: int,
    level: float,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    z2: float,
    z3: float,
) -> Tuple[float, float]:
    def _frac(a: float, b: float) -> float:
        d = b - a
        if abs(d) < 1e-15:
            return 0.5
        return max(0.0, min(1.0, (level - a) / d))

    if edge_id == 0:  # BL -> BR
        return (x0 + _frac(z0, z1) * (x1 - x0), y0)
    if edge_id == 1:  # BR -> TR
        return (x1, y0 + _frac(z1, z2) * (y1 - y0))
    if edge_id == 2:  # TR -> TL
        return (x1 + _frac(z2, z3) * (x0 - x1), y1)
    return (x0, y1 + _frac(z3, z0) * (y0 - y1))


_MS_TABLE: Dict[int, List[Tuple[int, int]]] = {
    0: [],
    1: [(3, 0)],
    2: [(0, 1)],
    3: [(3, 1)],
    4: [(1, 2)],
    6: [(0, 2)],
    7: [(3, 2)],
    8: [(2, 3)],
    9: [(2, 0)],
    11: [(2, 1)],
    12: [(1, 3)],
    13: [(1, 0)],
    14: [(0, 3)],
    15: [],
}


def _marching_squares_segments(grid: MatrixGrid, level: float) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    if _rs is not None and hasattr(_rs, "marching_squares_segments_rs"):
        z_flat_list = [float(v) for row in grid.z for v in row]
        flat = _rs.marching_squares_segments_rs(grid.x, grid.y, z_flat_list, grid.nx, grid.ny, float(level))
        return [((flat[i], flat[i + 1]), (flat[i + 2], flat[i + 3])) for i in range(0, len(flat), 4)]

    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    xs, ys, z = grid.x, grid.y, grid.z
    for j in range(grid.ny - 1):
        y0, y1 = ys[j], ys[j + 1]
        row0, row1 = z[j], z[j + 1]
        for i in range(grid.nx - 1):
            z0, z1, z2, z3 = row0[i], row0[i + 1], row1[i + 1], row1[i]
            if not (math.isfinite(z0) and math.isfinite(z1) and math.isfinite(z2) and math.isfinite(z3)):
                continue
            code = (
                (1 if z0 >= level else 0)
                | (2 if z1 >= level else 0)
                | (4 if z2 >= level else 0)
                | (8 if z3 >= level else 0)
            )
            if code in (0, 15):
                continue
            if code == 5:
                disc = (z0 - level) * (z2 - level) - (z1 - level) * (z3 - level)
                pairs = [(0, 1), (2, 3)] if disc >= 0.0 else [(3, 0), (1, 2)]
            elif code == 10:
                disc = (z1 - level) * (z3 - level) - (z0 - level) * (z2 - level)
                pairs = [(3, 0), (1, 2)] if disc >= 0.0 else [(0, 1), (2, 3)]
            else:
                pairs = _MS_TABLE[code]

            x0, x1 = xs[i], xs[i + 1]
            for ea, eb in pairs:
                pa = _interp_edge(ea, level, x0, x1, y0, y1, z0, z1, z2, z3)
                pb = _interp_edge(eb, level, x0, x1, y0, y1, z0, z1, z2, z3)
                if abs(pa[0] - pb[0]) + abs(pa[1] - pb[1]) > 1e-13:
                    segs.append((pa, pb))
    return segs


def _chain_segments(
    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]],
    tol_x: float,
    tol_y: float,
    x_ref: float = 0.0,
    y_ref: float = 0.0,
) -> List[Tuple[List[Tuple[float, float]], bool]]:
    if not segs:
        return []

    def _q(pt: Tuple[float, float]) -> Tuple[int, int]:
        return (int(round((pt[0] - x_ref) / tol_x)), int(round((pt[1] - y_ref) / tol_y)))

    adj: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    keys: List[Tuple[Tuple[int, int], Tuple[int, int]]] = []
    for idx, (pa, pb) in enumerate(segs):
        ka, kb = _q(pa), _q(pb)
        keys.append((ka, kb))
        adj.setdefault(ka, []).append((idx, 0))
        adj.setdefault(kb, []).append((idx, 1))

    used = [False] * len(segs)
    chains: List[Tuple[List[Tuple[float, float]], bool]] = []

    def _trace(start_key: Tuple[int, int], first_seg: int, first_end: int) -> None:
        used[first_seg] = True
        pa, pb = segs[first_seg]
        pts = [pa, pb] if first_end == 0 else [pb, pa]
        cur_k = keys[first_seg][1 - first_end]
        while True:
            nxt_entry: Optional[Tuple[int, int]] = None
            for s_id, end_id in adj.get(cur_k, ()):
                if not used[s_id]:
                    nxt_entry = (s_id, end_id)
                    break
            if nxt_entry is None:
                break
            s_id, end_id = nxt_entry
            used[s_id] = True
            sa, sb = segs[s_id]
            pts.append(sb if end_id == 0 else sa)
            cur_k = keys[s_id][1 - end_id]
            if cur_k == start_key:
                chains.append((pts, True))
                return
        chains.append((pts, cur_k == start_key))

    for k, lst in adj.items():
        if len(lst) == 1:
            s_id, end_id = lst[0]
            if not used[s_id]:
                _trace(k, s_id, end_id)

    for s_id in range(len(segs)):
        if not used[s_id]:
            _trace(keys[s_id][0], s_id, 0)

    return chains


def compute_contour_lines(
    grid: MatrixGrid,
    levels: Sequence[float],
) -> List[ContourPolyline]:
    """
    指定レベル列に対して 2D 等高線ポリライン群を marching squares で生成する。
    """
    lvs = [float(lv) for lv in levels]
    if not lvs:
        return []

    if _rs is not None and hasattr(_rs, "compute_contour_lines_rs"):
        z_flat = grid.z_flat if grid.z_flat is not None else _pack_le_f64_2d(grid.z, grid.nx, grid.ny)
        raw = _rs.compute_contour_lines_rs(grid.x, grid.y, z_flat, grid.nx, grid.ny, lvs)
        return [ContourPolyline(level=float(lv), points=pts, closed=bool(cl)) for lv, pts, cl in raw]

    dx_min = min(grid.x[i + 1] - grid.x[i] for i in range(grid.nx - 1))
    dy_min = min(grid.y[j + 1] - grid.y[j] for j in range(grid.ny - 1))
    tol_x = max(1e-11, dx_min * 1e-6)
    tol_y = max(1e-11, dy_min * 1e-6)
    x_ref, y_ref = grid.x[0], grid.y[0]

    out: List[ContourPolyline] = []
    for lv in lvs:
        segs = _marching_squares_segments(grid, lv)
        for pts, closed in _chain_segments(segs, tol_x, tol_y, x_ref=x_ref, y_ref=y_ref):
            out.append(ContourPolyline(level=lv, points=pts, closed=closed))
    return out


def pick_contour_label_spot(
    pts_mm: Sequence[Tuple[float, float]],
    min_length_mm: float = 16.0,
) -> Optional[Dict[str, Any]]:
    """
    Typst 画面座標（mm、y 下向き正）の等高線ポリライン上にラベル配置位置と角度を算出する。
    """
    if len(pts_mm) < 2:
        return None
    cum = [0.0]
    for i in range(len(pts_mm) - 1):
        dx = pts_mm[i + 1][0] - pts_mm[i][0]
        dy = pts_mm[i + 1][1] - pts_mm[i][1]
        cum.append(cum[-1] + math.hypot(dx, dy))
    total = cum[-1]
    if total < min_length_mm:
        return None

    lo_s, hi_s = total * 0.30, total * 0.70
    best_i = len(pts_mm) // 2
    best_score = float("inf")
    for i in range(1, len(pts_mm) - 1):
        if not (lo_s <= cum[i] <= hi_s):
            continue
        ax, ay = pts_mm[i][0] - pts_mm[i - 1][0], pts_mm[i][1] - pts_mm[i - 1][1]
        bx, by = pts_mm[i + 1][0] - pts_mm[i][0], pts_mm[i + 1][1] - pts_mm[i][1]
        la, lb = math.hypot(ax, ay), math.hypot(bx, by)
        if la < 1e-6 or lb < 1e-6:
            continue
        cos_t = max(-1.0, min(1.0, (ax * bx + ay * by) / (la * lb)))
        turn = math.acos(cos_t)
        mid_bias = 0.25 * abs((cum[i] / total) - 0.5)
        score = turn + mid_bias
        if score < best_score:
            best_score = score
            best_i = i

    px, py = pts_mm[best_i]
    p_prev = pts_mm[max(0, best_i - 1)]
    p_next = pts_mm[min(len(pts_mm) - 1, best_i + 1)]
    dx, dy = p_next[0] - p_prev[0], p_next[1] - p_prev[1]
    angle_deg = math.degrees(math.atan2(dy, dx))
    if angle_deg > 90.0:
        angle_deg -= 180.0
    elif angle_deg < -90.0:
        angle_deg += 180.0
    return {"x_mm": round(px, 4), "y_mm": round(py, 4), "angle_deg": round(angle_deg, 2)}


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _write_rgba_png(path: Path, width: int, height: int, rgba_rows: Sequence[bytes]) -> None:
    raw = b"".join(b"\x00" + row for row in rgba_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=6))
        + _png_chunk(b"IEND", b"")
    )
    path.write_bytes(png_bytes)


def _bilinear_sample(grid: MatrixGrid, xv: float, yv: float) -> float:
    xs, ys, z = grid.x, grid.y, grid.z
    if xv < xs[0] or xv > xs[-1] or yv < ys[0] or yv > ys[-1]:
        return math.nan
    ix = bisect.bisect_right(xs, xv) - 1
    iy = bisect.bisect_right(ys, yv) - 1
    ix = max(0, min(ix, grid.nx - 2))
    iy = max(0, min(iy, grid.ny - 2))
    z00 = z[iy][ix]
    z10 = z[iy][ix + 1]
    z01 = z[iy + 1][ix]
    z11 = z[iy + 1][ix + 1]
    if not (math.isfinite(z00) and math.isfinite(z10) and math.isfinite(z01) and math.isfinite(z11)):
        return math.nan
    tx = (xv - xs[ix]) / max(xs[ix + 1] - xs[ix], 1e-15)
    ty = (yv - ys[iy]) / max(ys[iy + 1] - ys[iy], 1e-15)
    top = z00 + tx * (z10 - z00)
    bot = z01 + tx * (z11 - z01)
    return top + ty * (bot - top)


def render_contourfill_png(
    grid: MatrixGrid,
    levels: Sequence[float],
    cmap_stops: Sequence[Tuple[float, Tuple[int, int, int]]],
    *,
    x_lo: float,
    x_hi: float,
    y_lo: float,
    y_hi: float,
    out_w_px: int,
    out_h_px: int,
    out_path: Path,
    x_scale: str = "linear",
    y_scale: str = "linear",
    reverse_x: bool = False,
    reverse_y: bool = False,
    extend: str = "both",
    alpha: float = 1.0,
) -> bool:
    """
    双線形補間した z(x, y) を等高線レベル帯に離散化して RGBA PNG として書き出す。
    """
    if extend not in _VALID_EXTEND:
        raise ValueError(f"未対応の extend 指定です: {extend!r}（候補: {_VALID_EXTEND}）")
    lvs = sorted({float(v) for v in levels if math.isfinite(float(v))})
    if not lvs or out_w_px < 1 or out_h_px < 1:
        return False

    a_byte = max(0, min(255, int(round(max(0.0, min(1.0, float(alpha))) * 255.0))))
    k = len(lvs)
    has_lo = extend in ("both", "min")
    has_hi = extend in ("both", "max")
    if k == 1:
        band_rgbas = [
            (*interpolate_cmap_rgb(0.25, cmap_stops), a_byte),
            (*interpolate_cmap_rgb(0.75, cmap_stops), a_byte),
        ]
    else:
        n_interior = k - 1
        total_bands = n_interior + (1 if has_lo else 0) + (1 if has_hi else 0)
        band_rgbas = []
        for bi in range(total_bands):
            u = 0.5 if total_bands == 1 else bi / (total_bands - 1)
            r, g, b = interpolate_cmap_rgb(u, cmap_stops)
            band_rgbas.append((r, g, b, a_byte))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if _rs is not None and hasattr(_rs, "render_contourfill_png_rs"):
        z_flat = grid.z_flat if grid.z_flat is not None else _pack_le_f64_2d(grid.z, grid.nx, grid.ny)
        band_bytes_flat = b"".join(bytes(rgba) for rgba in band_rgbas)
        return bool(
            _rs.render_contourfill_png_rs(
                grid.x,
                grid.y,
                z_flat,
                grid.nx,
                grid.ny,
                lvs,
                band_bytes_flat,
                float(x_lo),
                float(x_hi),
                float(y_lo),
                float(y_hi),
                int(out_w_px),
                int(out_h_px),
                str(out_path),
                str(x_scale),
                str(y_scale),
                bool(reverse_x),
                bool(reverse_y),
                bool(has_lo),
                bool(has_hi),
            )
        )

    def _inv_scale(u: float, lo: float, hi: float, sc: str) -> float:
        if sc == "log":
            t0, t1 = math.log10(lo), math.log10(hi)
            return 10.0 ** (t0 + u * (t1 - t0))
        return lo + u * (hi - lo)

    x_samples: List[float] = []
    for px in range(out_w_px):
        u_raw = (px + 0.5) / out_w_px
        u = (1.0 - u_raw) if reverse_x else u_raw
        x_samples.append(_inv_scale(u, x_lo, x_hi, x_scale))

    y_samples: List[float] = []
    for py in range(out_h_px):
        v_raw = (py + 0.5) / out_h_px
        v = v_raw if reverse_y else (1.0 - v_raw)
        y_samples.append(_inv_scale(v, y_lo, y_hi, y_scale))

    transparent = b"\x00\x00\x00\x00"
    band_bytes = [bytes(rgba) for rgba in band_rgbas]

    rgba_rows: List[bytes] = []
    for yv in y_samples:
        row_buf = bytearray()
        for xv in x_samples:
            zv = _bilinear_sample(grid, xv, yv)
            if not math.isfinite(zv):
                row_buf.extend(transparent)
                continue
            if k == 1:
                if zv < lvs[0]:
                    row_buf.extend(band_bytes[0] if has_lo else transparent)
                else:
                    row_buf.extend(band_bytes[1] if has_hi else transparent)
                continue

            idx = bisect.bisect_right(lvs, zv)
            if idx == 0:
                row_buf.extend(band_bytes[0] if has_lo else transparent)
            elif idx >= k:
                row_buf.extend(band_bytes[-1] if has_hi else transparent)
            else:
                b_idx = (idx - 1) + (1 if has_lo else 0)
                row_buf.extend(band_bytes[b_idx])
        rgba_rows.append(bytes(row_buf))

    _write_rgba_png(out_path, out_w_px, out_h_px, rgba_rows)
    return True
