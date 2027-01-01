use std::collections::HashMap;
use std::fs::{self, File};
use std::io::BufWriter;

use pyo3::exceptions::{PyFileNotFoundError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use rayon::prelude::*;

struct StackBuf {
    buf: [u8; 48],
    len: usize,
}

impl std::fmt::Write for StackBuf {
    fn write_str(&mut self, s: &str) -> std::fmt::Result {
        let b = s.as_bytes();
        if self.len + b.len() > self.buf.len() {
            return Err(std::fmt::Error);
        }
        self.buf[self.len..self.len + b.len()].copy_from_slice(b);
        self.len += b.len();
        Ok(())
    }
}

#[inline]
fn push_fmt_mm(out: &mut String, v: f64) {
    use std::fmt::Write;
    let mut sb = StackBuf {
        buf: [0u8; 48],
        len: 0,
    };
    if write!(&mut sb, "{:.3}", v).is_ok() {
        let mut s = std::str::from_utf8(&sb.buf[..sb.len]).unwrap_or("0");
        if s.contains('.') {
            s = s.trim_end_matches('0').trim_end_matches('.');
        }
        if s == "-0" || s.is_empty() {
            out.push('0');
        } else {
            out.push_str(s);
        }
    } else {
        out.push('0');
    }
}

#[inline]
fn strip_inline_ws_comment(line: &str) -> &str {
    let bytes = line.as_bytes();
    for i in 1..bytes.len() {
        if bytes[i] == b'#' && bytes[i - 1].is_ascii_whitespace() {
            return line[..i].trim();
        }
    }
    line
}

#[inline]
fn extract_two_tokens<'a>(
    line: &'a str,
    delim: Option<u8>,
    c0: usize,
    c1: usize,
) -> Option<(&'a str, &'a str)> {
    let need_max = c0.max(c1);
    let mut t0: Option<&'a str> = None;
    let mut t1: Option<&'a str> = None;
    match delim {
        None => {
            for (idx, tok) in line.split_ascii_whitespace().enumerate() {
                if idx == c0 {
                    t0 = Some(tok);
                }
                if idx == c1 {
                    t1 = Some(tok);
                }
                if idx >= need_max {
                    break;
                }
            }
        }
        Some(d) => {
            for (idx, tok) in line.split(d as char).enumerate() {
                let tr = tok.trim();
                if idx == c0 {
                    t0 = Some(tr);
                }
                if idx == c1 {
                    t1 = Some(tr);
                }
                if idx >= need_max {
                    break;
                }
            }
        }
    }
    match (t0, t1) {
        (Some(a), Some(b)) => Some((a, b)),
        _ => None,
    }
}

type SeriesXyTuple = (Vec<f64>, Vec<f64>, Vec<bool>, usize, usize, usize, usize);

/// 単一パスの高速 (x, y) 読み込み（アフィン変換: (col * mul) / div + offset）。
/// クォート付き CSV などの特殊形式に遭遇した場合は None を返し、Python 側へフォールバックする。
#[pyfunction]
#[pyo3(signature = (
    path, delim, has_header,
    col_x, mul_x, div_x, offset_x,
    col_y, mul_y, div_y, offset_y,
    row_start=0, row_end=None, every=1
))]
#[allow(clippy::too_many_arguments)]
fn load_series_xy_affine(
    py: Python<'_>,
    path: String,
    delim: String,
    has_header: bool,
    col_x: usize,
    mul_x: f64,
    div_x: f64,
    offset_x: f64,
    col_y: usize,
    mul_y: f64,
    div_y: f64,
    offset_y: f64,
    row_start: usize,
    row_end: Option<usize>,
    every: usize,
) -> PyResult<Option<SeriesXyTuple>> {
    if !std::path::Path::new(&path).exists() {
        return Err(PyFileNotFoundError::new_err(format!(
            "データファイルが見つかりません: {}",
            path
        )));
    }
    let delim_opt: Option<u8> = match delim.as_str() {
        "whitespace" | "space" | "ws" => None,
        "," | "comma" => Some(b','),
        "\t" | "tab" => Some(b'\t'),
        ";" | "semicolon" => Some(b';'),
        _ => return Err(PyValueError::new_err(format!("未対応の delimiter: {}", delim))),
    };
    let step = every.max(1);

    let res = py.allow_threads(move || -> Result<Option<SeriesXyTuple>, String> {
        let raw = fs::read_to_string(&path).map_err(|e| format!("読込エラー ({}): {}", path, e))?;
        let text = raw.strip_prefix('\u{feff}').unwrap_or(&raw);

        let est = ((text.len() / 28) / step).min(2_000_000);
        let mut xs: Vec<f64> = Vec::with_capacity(est);
        let mut ys: Vec<f64> = Vec::with_capacity(est);
        let mut gaps: Vec<bool> = Vec::with_capacity(est);

        let mut raw_rows: usize = 0;
        let mut selected_rows: usize = 0;
        let mut skipped_missing: usize = 0;
        let mut skipped_every: usize = 0;
        let mut had_gap = false;
        let mut pending_break = false;
        let mut skipped_header = false;
        let is_ws = delim_opt.is_none();

        for line in text.lines() {
            let mut s = line.trim();
            if s.is_empty() {
                if is_ws && raw_rows > 0 {
                    pending_break = true;
                }
                continue;
            }
            if s.starts_with('#') {
                continue;
            }
            if is_ws {
                if s.contains('#') {
                    s = strip_inline_ws_comment(s);
                    if s.is_empty() {
                        continue;
                    }
                }
            } else {
                if line.contains('"') {
                    return Ok(None);
                }
                let d = delim_opt.unwrap();
                if s.bytes().all(|b| b == d || b.is_ascii_whitespace()) {
                    continue;
                }
            }

            if has_header && !skipped_header {
                skipped_header = true;
                continue;
            }
            if is_ws && pending_break {
                had_gap = true;
                pending_break = false;
            }

            let data_i = raw_rows;
            raw_rows += 1;
            if data_i < row_start {
                continue;
            }
            if let Some(end_i) = row_end {
                if data_i >= end_i {
                    continue;
                }
            }
            let sel_i = selected_rows;
            selected_rows += 1;
            if step > 1 && (sel_i % step != 0) {
                skipped_every += 1;
                continue;
            }

            let Some((tx, ty)) = extract_two_tokens(s, delim_opt, col_x, col_y) else {
                skipped_missing += 1;
                had_gap = true;
                continue;
            };
            let Ok(rx) = tx.parse::<f64>() else {
                skipped_missing += 1;
                had_gap = true;
                continue;
            };
            let Ok(ry) = ty.parse::<f64>() else {
                skipped_missing += 1;
                had_gap = true;
                continue;
            };
            if !rx.is_finite() || !ry.is_finite() {
                skipped_missing += 1;
                had_gap = true;
                continue;
            }

            let xv = (rx * mul_x) / div_x + offset_x;
            let yv = (ry * mul_y) / div_y + offset_y;
            if !xv.is_finite() || !yv.is_finite() {
                skipped_missing += 1;
                had_gap = true;
                continue;
            }

            gaps.push(had_gap && !xs.is_empty());
            xs.push(xv);
            ys.push(yv);
            had_gap = false;
        }

        Ok(Some((
            xs,
            ys,
            gaps,
            raw_rows,
            selected_rows,
            skipped_missing,
            skipped_every,
        )))
    });

    res.map_err(PyValueError::new_err)
}

#[inline]
fn clip_segment_box(
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    w: f64,
    h: f64,
) -> Option<((f64, f64), (f64, f64))> {
    let dx = x2 - x1;
    let dy = y2 - y1;
    let mut t0 = 0.0_f64;
    let mut t1 = 1.0_f64;
    let pairs = [(-dx, x1), (dx, w - x1), (-dy, y1), (dy, h - y1)];
    for (p, q) in pairs {
        if p == 0.0 {
            if q < 0.0 {
                return None;
            }
        } else {
            let r = q / p;
            if p < 0.0 {
                if r > t1 {
                    return None;
                }
                if r > t0 {
                    t0 = r;
                }
            } else {
                if r < t0 {
                    return None;
                }
                if r < t1 {
                    t1 = r;
                }
            }
        }
    }
    Some((
        ((x1 + t0 * dx).clamp(0.0, w), (y1 + t0 * dy).clamp(0.0, h)),
        ((x1 + t1 * dx).clamp(0.0, w), (y1 + t1 * dy).clamp(0.0, h)),
    ))
}

fn is_monotone_x(pts: &[(f64, f64)]) -> i8 {
    let mut inc = true;
    let mut dec = true;
    let mut px = pts[0].0;
    for &(x, _) in &pts[1..] {
        if x < px - 1e-12 {
            inc = false;
        } else if x > px + 1e-12 {
            dec = false;
        }
        if !inc && !dec {
            return 0;
        }
        px = x;
    }
    if inc {
        1
    } else {
        -1
    }
}

#[inline]
fn flush_m4_bucket(
    pts: &[(f64, f64)],
    out: &mut Vec<(f64, f64)>,
    first_i: usize,
    min_i: usize,
    max_i: usize,
    last_i: usize,
) {
    let mut idxs = [first_i, min_i, max_i, last_i];
    idxs.sort_unstable();
    let mut prev = usize::MAX;
    for k in idxs {
        if k != prev {
            out.push(pts[k]);
            prev = k;
        }
    }
}

fn simplify_m4(pts: &[(f64, f64)], bin_w_mm: f64, direction: f64) -> Vec<(f64, f64)> {
    let n = pts.len();
    if n <= 4 || bin_w_mm <= 0.0 {
        return pts.to_vec();
    }
    let inv_w = 1.0 / bin_w_mm;
    let x_ref = pts[0].0;
    let mut out = Vec::with_capacity(n.min(16_384));

    let mut b_cur = ((pts[0].0 - x_ref) * direction * inv_w) as i64;
    let mut first_i = 0_usize;
    let mut last_i = 0_usize;
    let mut min_i = 0_usize;
    let mut max_i = 0_usize;
    let mut min_y = pts[0].1;
    let mut max_y = pts[0].1;

    for (i, &(xi, yi)) in pts.iter().enumerate().skip(1) {
        let bi = ((xi - x_ref) * direction * inv_w) as i64;
        if bi == b_cur {
            last_i = i;
            if yi < min_y {
                min_y = yi;
                min_i = i;
            } else if yi > max_y {
                max_y = yi;
                max_i = i;
            }
        } else {
            flush_m4_bucket(pts, &mut out, first_i, min_i, max_i, last_i);
            b_cur = bi;
            first_i = i;
            last_i = i;
            min_i = i;
            max_i = i;
            min_y = yi;
            max_y = yi;
        }
    }
    flush_m4_bucket(pts, &mut out, first_i, min_i, max_i, last_i);
    out
}

fn simplify_radial(pts: &[(f64, f64)], tol_mm: f64) -> Vec<(f64, f64)> {
    let n = pts.len();
    if n <= 2 || tol_mm <= 0.0 {
        return pts.to_vec();
    }
    let tol_sq = tol_mm * tol_mm;
    let mut out = Vec::with_capacity(n.min(16_384));
    out.push(pts[0]);
    let (mut lx, mut ly) = pts[0];
    for &(px, py) in &pts[1..n - 1] {
        let dx = px - lx;
        let dy = py - ly;
        if dx * dx + dy * dy >= tol_sq {
            out.push((px, py));
            lx = px;
            ly = py;
        }
    }
    let last = pts[n - 1];
    if last.0 != lx || last.1 != ly {
        out.push(last);
    }
    out
}

fn append_polyline_d(
    out: &mut String,
    cur: &mut Vec<(f64, f64)>,
    pw_mm: f64,
    ph_mm: f64,
    decimate: bool,
    target_bins: usize,
) {
    if cur.len() < 2 {
        cur.clear();
        return;
    }
    let simp_storage: Vec<(f64, f64)>;
    let slice: &[(f64, f64)] = if decimate && cur.len() > (target_bins / 2).max(400) {
        let mono = is_monotone_x(cur);
        simp_storage = if mono != 0 {
            let bin_w = (pw_mm / (target_bins.max(100) as f64)).clamp(0.015, 0.04);
            simplify_m4(cur, bin_w, mono as f64)
        } else {
            let tol = (pw_mm.min(ph_mm) / (target_bins.max(100) as f64)).clamp(0.012, 0.035);
            simplify_radial(cur, tol)
        };
        &simp_storage
    } else {
        cur.as_slice()
    };
    if slice.len() >= 2 {
        out.push('M');
        push_fmt_mm(out, slice[0].0);
        out.push(' ');
        push_fmt_mm(out, slice[0].1);
        for &(x, y) in &slice[1..] {
            out.push('L');
            push_fmt_mm(out, x);
            out.push(' ');
            push_fmt_mm(out, y);
        }
    }
    cur.clear();
}

/// クリップ + M4/放射距離間引き + SVG `<path d="...">` 生成をまとめて実行する。
#[pyfunction]
#[pyo3(signature = (
    xs, ys, gaps,
    x_tlo, x_thi, x_is_log, x_rev,
    y_tlo, y_thi, y_is_log, y_rev,
    pw_mm, ph_mm, decimate=true, target_bins=2400
))]
#[allow(clippy::too_many_arguments)]
fn build_line_path_d_rs(
    py: Python<'_>,
    xs: Vec<f64>,
    ys: Vec<f64>,
    gaps: Vec<bool>,
    x_tlo: f64,
    x_thi: f64,
    x_is_log: bool,
    x_rev: bool,
    y_tlo: f64,
    y_thi: f64,
    y_is_log: bool,
    y_rev: bool,
    pw_mm: f64,
    ph_mm: f64,
    decimate: bool,
    target_bins: usize,
) -> String {
    py.allow_threads(move || {
        let n = xs.len().min(ys.len());
        let x_inv = pw_mm / (x_thi - x_tlo).max(1e-15);
        let y_inv = ph_mm / (y_thi - y_tlo).max(1e-15);

        let mut out = String::with_capacity((target_bins * 28).min(262_144));
        let mut cur: Vec<(f64, f64)> = Vec::new();
        let mut has_prev = false;
        let mut px = 0.0_f64;
        let mut py_c = 0.0_f64;
        let mut prev_in = false;

        for i in 0..n {
            if gaps.get(i).copied().unwrap_or(false) {
                append_polyline_d(&mut out, &mut cur, pw_mm, ph_mm, decimate, target_bins);
                has_prev = false;
            }
            let xv = xs[i];
            let yv = ys[i];
            if (x_is_log && xv <= 0.0) || (y_is_log && yv <= 0.0) || !xv.is_finite() || !yv.is_finite()
            {
                append_polyline_d(&mut out, &mut cur, pw_mm, ph_mm, decimate, target_bins);
                has_prev = false;
                continue;
            }
            let tx = (if x_is_log { xv.log10() } else { xv }) - x_tlo;
            let mx = if x_rev { pw_mm - tx * x_inv } else { tx * x_inv };
            let ty = (if y_is_log { yv.log10() } else { yv }) - y_tlo;
            let my = if y_rev { ty * y_inv } else { ph_mm - ty * y_inv };
            let cur_in = (0.0..=pw_mm).contains(&mx) && (0.0..=ph_mm).contains(&my);

            if !has_prev {
                has_prev = true;
                px = mx;
                py_c = my;
                prev_in = cur_in;
                continue;
            }

            if prev_in && cur_in {
                if cur.is_empty() {
                    cur.push((px, py_c));
                }
                cur.push((mx, my));
            } else if (px < 0.0 && mx < 0.0)
                || (px > pw_mm && mx > pw_mm)
                || (py_c < 0.0 && my < 0.0)
                || (py_c > ph_mm && my > ph_mm)
            {
                append_polyline_d(&mut out, &mut cur, pw_mm, ph_mm, decimate, target_bins);
            } else if let Some((a_pt, b_pt)) = clip_segment_box(px, py_c, mx, my, pw_mm, ph_mm) {
                if cur.is_empty() {
                    cur.push(a_pt);
                    cur.push(b_pt);
                } else {
                    let last = cur[cur.len() - 1];
                    if (a_pt.0 - last.0).abs() < 1e-4 && (a_pt.1 - last.1).abs() < 1e-4 {
                        cur.push(b_pt);
                    } else {
                        append_polyline_d(&mut out, &mut cur, pw_mm, ph_mm, decimate, target_bins);
                        cur.push(a_pt);
                        cur.push(b_pt);
                    }
                }
            } else {
                append_polyline_d(&mut out, &mut cur, pw_mm, ph_mm, decimate, target_bins);
            }

            px = mx;
            py_c = my;
            prev_in = cur_in;
        }
        append_polyline_d(&mut out, &mut cur, pw_mm, ph_mm, decimate, target_bins);
        out
    })
}

#[inline]
fn read_bin_f64(data: &[u8], idx: usize, is_f64: bool, is_big: bool) -> f64 {
    if is_f64 {
        let off = idx * 8;
        let b: [u8; 8] = [
            data[off],
            data[off + 1],
            data[off + 2],
            data[off + 3],
            data[off + 4],
            data[off + 5],
            data[off + 6],
            data[off + 7],
        ];
        if is_big {
            f64::from_be_bytes(b)
        } else {
            f64::from_le_bytes(b)
        }
    } else {
        let off = idx * 4;
        let b: [u8; 4] = [data[off], data[off + 1], data[off + 2], data[off + 3]];
        (if is_big {
            f32::from_be_bytes(b)
        } else {
            f32::from_le_bytes(b)
        }) as f64
    }
}

#[inline]
fn map_value_to_t(val: f64, vmin: f64, vmax: f64, norm_mode: u8) -> f64 {
    match norm_mode {
        1 => {
            if val <= 0.0 {
                0.0
            } else {
                let lo = vmin.log10();
                let hi = vmax.log10();
                (val.log10() - lo) / (hi - lo).max(1e-15)
            }
        }
        2 if vmin < 0.0 && vmax > 0.0 => {
            if val >= 0.0 {
                0.5 + 0.5 * (val / vmax)
            } else {
                0.5 * (val - vmin) / (-vmin)
            }
        }
        _ => (val - vmin) / (vmax - vmin).max(1e-15),
    }
}

/// 生バイナリ 2D グリッド（1024x1024 等）を並列 RGBA 変換し PNG で直接書き出す。
/// Python 側に 100 万要素の list を作らずに完了する。戻り値は実際に使った (vmin, vmax)。
#[pyfunction]
#[pyo3(signature = (
    bin_path, out_path, nx, ny, dtype, endian, order,
    flip_x, flip_y, skip_bytes, nan_value,
    vmin, vmax, norm, alpha, lut_rgba,
    out_w_px, out_h_px,
    reverse_x=false, reverse_y=false
))]
#[allow(clippy::too_many_arguments)]
fn render_binary_grid_png_rs(
    py: Python<'_>,
    bin_path: String,
    out_path: String,
    nx: usize,
    ny: usize,
    dtype: String,
    endian: String,
    order: String,
    flip_x: bool,
    flip_y: bool,
    skip_bytes: usize,
    nan_value: Option<f64>,
    vmin: Option<f64>,
    vmax: Option<f64>,
    norm: String,
    alpha: f64,
    lut_rgba: Vec<u8>,
    out_w_px: usize,
    out_h_px: usize,
    reverse_x: bool,
    reverse_y: bool,
) -> PyResult<(f64, f64)> {
    if nx < 2 || ny < 2 || out_w_px < 1 || out_h_px < 1 {
        return Err(PyValueError::new_err("nx/ny >= 2 かつ out_w_px/out_h_px >= 1 が必要です。"));
    }
    if lut_rgba.len() != 256 * 4 {
        return Err(PyValueError::new_err("lut_rgba は 256 * 4 = 1024 バイトで渡してください。"));
    }
    let is_f64 = match dtype.as_str() {
        "f64" | "float64" | "double" => true,
        "f32" | "float32" | "float" => false,
        _ => return Err(PyValueError::new_err(format!("未対応の dtype: {}", dtype))),
    };
    let is_big = match endian.as_str() {
        "big" => true,
        "little" => false,
        "native" => cfg!(target_endian = "big"),
        _ => return Err(PyValueError::new_err(format!("未対応の endian: {}", endian))),
    };
    let x_fast = match order.as_str() {
        "x-fast" | "c" | "row" | "row-major" => true,
        "y-fast" | "fortran" | "f" | "col" | "col-major" => false,
        _ => return Err(PyValueError::new_err(format!("未対応の order: {}", order))),
    };
    let norm_mode: u8 = match norm.as_str() {
        "log" => 1,
        "diverging-zero" => 2,
        _ => 0,
    };
    let a_byte = (alpha.clamp(0.0, 1.0) * 255.0).round() as u8;

    let res = py.allow_threads(move || -> Result<(f64, f64), String> {
        let raw = fs::read(&bin_path).map_err(|e| format!("バイナリ読込エラー: {}", e))?;
        let body = raw
            .get(skip_bytes..)
            .ok_or_else(|| "skip_bytes がファイルサイズを超えています。".to_string())?;
        let itemsize = if is_f64 { 8 } else { 4 };
        let expected = nx
            .checked_mul(ny)
            .and_then(|n| n.checked_mul(itemsize))
            .ok_or_else(|| "グリッドサイズが大きすぎます。".to_string())?;
        if body.len() != expected {
            return Err(format!(
                "サイズ不一致: 実際 {} B != 期待 {} B ({}x{}, {} B/要素)",
                body.len(),
                expected,
                nx,
                ny,
                itemsize
            ));
        }

        let (lo_v, hi_v) = match (vmin, vmax) {
            (Some(a), Some(b)) => (a, b),
            _ => {
                let n_tot = nx * ny;
                let (dmin, dmax) = (0..n_tot)
                    .into_par_iter()
                    .fold(
                        || (f64::INFINITY, f64::NEG_INFINITY),
                        |(mn, mx), idx| {
                            let zv = read_bin_f64(body, idx, is_f64, is_big);
                            if !zv.is_finite() {
                                return (mn, mx);
                            }
                            if let Some(nv) = nan_value {
                                if (zv - nv).abs() <= 1e-12 * nv.abs().max(1.0) {
                                    return (mn, mx);
                                }
                            }
                            if norm_mode == 1 && zv <= 0.0 {
                                return (mn, mx);
                            }
                            (mn.min(zv), mx.max(zv))
                        },
                    )
                    .reduce(
                        || (f64::INFINITY, f64::NEG_INFINITY),
                        |(a0, b0), (a1, b1)| (a0.min(a1), b0.max(b1)),
                    );
                if !dmin.is_finite() || !dmax.is_finite() {
                    return Err("有効な有限 z 値がありません。".to_string());
                }
                if norm_mode == 2 {
                    let m = dmin.abs().max(dmax.abs());
                    if m == 0.0 {
                        (-1.0, 1.0)
                    } else {
                        (-m, m)
                    }
                } else if norm_mode == 1 {
                    if dmin == dmax {
                        (dmin * 0.1, dmax * 10.0)
                    } else {
                        (10.0_f64.powf(dmin.log10().floor()), 10.0_f64.powf(dmax.log10().ceil()))
                    }
                } else if dmin == dmax {
                    (dmin - 1.0, dmax + 1.0)
                } else {
                    (dmin, dmax)
                }
            }
        };

        let mut rgba = vec![0u8; out_w_px * out_h_px * 4];
        let stride = out_w_px * 4;
        rgba.par_chunks_mut(stride).enumerate().for_each(|(py_i, row)| {
            let v_frac = (py_i as f64 + 0.5) / (out_h_px as f64);
            let y_norm = if reverse_y { v_frac } else { 1.0 - v_frac };
            let dst_y = ((y_norm * ny as f64) as usize).min(ny - 1);
            let iy = if flip_y { ny - 1 - dst_y } else { dst_y };
            for px_i in 0..out_w_px {
                let u_frac = (px_i as f64 + 0.5) / (out_w_px as f64);
                let x_norm = if reverse_x { 1.0 - u_frac } else { u_frac };
                let dst_x = ((x_norm * nx as f64) as usize).min(nx - 1);
                let ix = if flip_x { nx - 1 - dst_x } else { dst_x };
                let src_idx = if x_fast { iy * nx + ix } else { ix * ny + iy };
                let zv = read_bin_f64(body, src_idx, is_f64, is_big);

                let is_nan = !zv.is_finite()
                    || nan_value
                        .map(|nv| (zv - nv).abs() <= 1e-12 * nv.abs().max(1.0))
                        .unwrap_or(false)
                    || (norm_mode == 1 && zv <= 0.0);
                let off = px_i * 4;
                if is_nan {
                    row[off..off + 4].copy_from_slice(&[0, 0, 0, 0]);
                } else {
                    let t = map_value_to_t(zv, lo_v, hi_v, norm_mode).clamp(0.0, 1.0);
                    let li = ((t * 255.0).round() as usize).min(255) * 4;
                    row[off] = lut_rgba[li];
                    row[off + 1] = lut_rgba[li + 1];
                    row[off + 2] = lut_rgba[li + 2];
                    row[off + 3] = a_byte;
                }
            }
        });

        let file = File::create(&out_path).map_err(|e| format!("PNG 作成エラー: {}", e))?;
        let bw = BufWriter::new(file);
        let mut encoder = png::Encoder::new(bw, out_w_px as u32, out_h_px as u32);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        encoder.set_compression(png::Compression::Fast);
        let mut writer = encoder
            .write_header()
            .map_err(|e| format!("PNG ヘッダ書込エラー: {}", e))?;
        writer
            .write_image_data(&rgba)
            .map_err(|e| format!("PNG データ書込エラー: {}", e))?;

        Ok((lo_v, hi_v))
    });

    res.map_err(PyValueError::new_err)
}

#[inline]
fn interp_edge(
    edge_id: u8,
    level: f64,
    x0: f64,
    x1: f64,
    y0: f64,
    y1: f64,
    z0: f64,
    z1: f64,
    z2: f64,
    z3: f64,
) -> (f64, f64) {
    let frac = |a: f64, b: f64| -> f64 {
        let d = b - a;
        if d.abs() < 1e-15 {
            0.5
        } else {
            ((level - a) / d).clamp(0.0, 1.0)
        }
    };
    match edge_id {
        0 => (x0 + frac(z0, z1) * (x1 - x0), y0),
        1 => (x1, y0 + frac(z1, z2) * (y1 - y0)),
        2 => (x1 + frac(z2, z3) * (x0 - x1), y1),
        _ => (x0, y1 + frac(z3, z0) * (y0 - y1)),
    }
}

/// 1024x1024 等高線向け並列 marching squares（asymptotic decider 付き）。
/// 戻り値はフラットな [x1, y1, x2, y2, ...] 配列。
#[pyfunction]
fn marching_squares_segments_rs(
    py: Python<'_>,
    xs: Vec<f64>,
    ys: Vec<f64>,
    z_flat: Vec<f64>,
    nx: usize,
    ny: usize,
    level: f64,
) -> PyResult<Vec<f64>> {
    if nx < 2 || ny < 2 || xs.len() != nx || ys.len() != ny || z_flat.len() != nx * ny {
        return Err(PyValueError::new_err("xs/ys/z_flat の形状が nx, ny と一致しません。"));
    }
    let out = py.allow_threads(move || {
        let row_segs: Vec<Vec<f64>> = (0..ny - 1)
            .into_par_iter()
            .map(|j| {
                let mut local: Vec<f64> = Vec::new();
                let y0 = ys[j];
                let y1 = ys[j + 1];
                let r0 = j * nx;
                let r1 = (j + 1) * nx;
                for i in 0..nx - 1 {
                    let z0 = z_flat[r0 + i];
                    let z1 = z_flat[r0 + i + 1];
                    let z2 = z_flat[r1 + i + 1];
                    let z3 = z_flat[r1 + i];
                    if !(z0.is_finite() && z1.is_finite() && z2.is_finite() && z3.is_finite()) {
                        continue;
                    }
                    let code = (if z0 >= level { 1u8 } else { 0 })
                        | (if z1 >= level { 2u8 } else { 0 })
                        | (if z2 >= level { 4u8 } else { 0 })
                        | (if z3 >= level { 8u8 } else { 0 });
                    if code == 0 || code == 15 {
                        continue;
                    }
                    let mut pbuf = [(0u8, 0u8); 2];
                    let npairs = match code {
                        1 => { pbuf[0] = (3, 0); 1 }
                        2 => { pbuf[0] = (0, 1); 1 }
                        3 => { pbuf[0] = (3, 1); 1 }
                        4 => { pbuf[0] = (1, 2); 1 }
                        5 => {
                            let disc = (z0 - level) * (z2 - level) - (z1 - level) * (z3 - level);
                            if disc >= 0.0 {
                                pbuf = [(0, 1), (2, 3)];
                            } else {
                                pbuf = [(3, 0), (1, 2)];
                            }
                            2
                        }
                        6 => { pbuf[0] = (0, 2); 1 }
                        7 => { pbuf[0] = (3, 2); 1 }
                        8 => { pbuf[0] = (2, 3); 1 }
                        9 => { pbuf[0] = (2, 0); 1 }
                        10 => {
                            let disc = (z1 - level) * (z3 - level) - (z0 - level) * (z2 - level);
                            if disc >= 0.0 {
                                pbuf = [(3, 0), (1, 2)];
                            } else {
                                pbuf = [(0, 1), (2, 3)];
                            }
                            2
                        }
                        11 => { pbuf[0] = (2, 1); 1 }
                        12 => { pbuf[0] = (1, 3); 1 }
                        13 => { pbuf[0] = (1, 0); 1 }
                        14 => { pbuf[0] = (0, 3); 1 }
                        _ => 0,
                    };
                    let x0 = xs[i];
                    let x1 = xs[i + 1];
                    for &(ea, eb) in &pbuf[..npairs] {
                        let pa = interp_edge(ea, level, x0, x1, y0, y1, z0, z1, z2, z3);
                        let pb = interp_edge(eb, level, x0, x1, y0, y1, z0, z1, z2, z3);
                        if (pa.0 - pb.0).abs() + (pa.1 - pb.1).abs() > 1e-13 {
                            local.push(pa.0);
                            local.push(pa.1);
                            local.push(pb.0);
                            local.push(pb.1);
                        }
                    }
                }
                local
            })
            .collect();
        let total: usize = row_segs.iter().map(|v| v.len()).sum();
        let mut flat = Vec::with_capacity(total);
        for segs in row_segs {
            flat.extend_from_slice(&segs);
        }
        flat
    });
    Ok(out)
}


// ---------------------------------------------------------------------------
// Shared helpers for 2D grid / CSV / contour acceleration
// ---------------------------------------------------------------------------

#[inline]
fn f64_vec_to_le_bytes(vals: &[f64]) -> Vec<u8> {
    let mut out = Vec::with_capacity(vals.len() * 8);
    for &v in vals {
        out.extend_from_slice(&v.to_le_bytes());
    }
    out
}

#[inline]
fn get_le_f64(bytes: &[u8], idx: usize) -> f64 {
    let off = idx * 8;
    let b: [u8; 8] = [
        bytes[off],
        bytes[off + 1],
        bytes[off + 2],
        bytes[off + 3],
        bytes[off + 4],
        bytes[off + 5],
        bytes[off + 6],
        bytes[off + 7],
    ];
    f64::from_le_bytes(b)
}

#[inline]
fn parse_delim_spec(delimiter: &str, sample_line: &str) -> Result<Option<u8>, String> {
    match delimiter.trim().to_ascii_lowercase().as_str() {
        "comma" | "," => Ok(Some(b',')),
        "tab" | "\t" | "\\t" => Ok(Some(b'\t')),
        "semicolon" | ";" => Ok(Some(b';')),
        "whitespace" | "space" | "ws" | " " => Ok(None),
        "auto" | "" => {
            if sample_line.contains(',') {
                Ok(Some(b','))
            } else if sample_line.contains('\t') {
                Ok(Some(b'\t'))
            } else if sample_line.contains(';') {
                Ok(Some(b';'))
            } else {
                Ok(None)
            }
        }
        other => Err(format!("未対応の delimiter: {}", other)),
    }
}

/// Split UTF-8 text into byte-aligned chunks ending on '\n' (always valid UTF-8).
fn split_text_chunks(text: &str, target_chunks: usize) -> Vec<&str> {
    let bytes = text.as_bytes();
    let total = bytes.len();
    if total == 0 {
        return Vec::new();
    }
    let chunk_size = (total / target_chunks.max(1)).max(64 * 1024);
    if total <= chunk_size {
        return vec![text];
    }
    let mut chunks = Vec::with_capacity(total / chunk_size + 2);
    let mut pos = 0usize;
    while pos < total {
        let mut end = (pos + chunk_size).min(total);
        if end < total {
            while end < total && bytes[end] != b'\n' {
                end += 1;
            }
            if end < total {
                end += 1;
            }
        }
        chunks.push(&text[pos..end]);
        pos = end;
    }
    chunks
}

#[inline]
fn is_nan_match(v: f64, nan_value: Option<f64>) -> bool {
    !v.is_finite()
        || nan_value
            .map(|nv| (v - nv).abs() <= 1e-12 * nv.abs().max(1.0))
            .unwrap_or(false)
}

#[inline]
fn write_rgba_png_fast(path: &str, width: usize, height: usize, rgba: &[u8]) -> Result<(), String> {
    let file = File::create(path).map_err(|e| format!("PNG 作成エラー ({}): {}", path, e))?;
    let bw = BufWriter::new(file);
    let mut encoder = png::Encoder::new(bw, width as u32, height as u32);
    encoder.set_color(png::ColorType::Rgba);
    encoder.set_depth(png::BitDepth::Eight);
    encoder.set_compression(png::Compression::Fast);
    let mut writer = encoder
        .write_header()
        .map_err(|e| format!("PNG ヘッダ書込エラー: {}", e))?;
    writer
        .write_image_data(rgba)
        .map_err(|e| format!("PNG データ書込エラー: {}", e))?;
    Ok(())
}

fn check_strict_monotonic(coords: &[f64], axis_label: &str) -> Result<bool, String> {
    if coords.len() < 2 {
        return Err(format!("{} 座標は 2 点以上必要です。", axis_label));
    }
    if coords.iter().any(|v| !v.is_finite()) {
        return Err(format!("{} 座標に NaN/Inf が含まれています。", axis_label));
    }
    let rev = coords[0] > coords[coords.len() - 1];
    if rev {
        if coords.windows(2).any(|w| w[0] <= w[1]) {
            return Err(format!(
                "格子の {} 座標は単調増加または単調減少である必要があります。",
                axis_label
            ));
        }
    } else if coords.windows(2).any(|w| w[0] >= w[1]) {
        return Err(format!(
            "格子の {} 座標は単調増加または単調減少である必要があります。",
            axis_label
        ));
    }
    Ok(rev)
}

fn linspace_vec(lo: f64, hi: f64, n: usize) -> Vec<f64> {
    if n <= 1 {
        return vec![lo];
    }
    let step = (hi - lo) / ((n - 1) as f64);
    (0..n).map(|i| lo + (i as f64) * step).collect()
}

fn cluster_coords_rs(vals: &mut [f64]) -> Result<Vec<f64>, String> {
    if vals.is_empty() {
        return Err("座標点が空です。".to_string());
    }
    vals.sort_unstable_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let span = vals[vals.len() - 1] - vals[0];
    let tol = 1e-12_f64.max(span * 1e-9);
    let mut centers: Vec<f64> = Vec::with_capacity(2048);
    let mut grp_sum = vals[0];
    let mut grp_cnt = 1usize;
    let mut grp_ref = vals[0];
    for &v in &vals[1..] {
        if v - grp_ref <= tol {
            grp_sum += v;
            grp_cnt += 1;
        } else {
            centers.push(grp_sum / (grp_cnt as f64));
            grp_ref = v;
            grp_sum = v;
            grp_cnt = 1;
        }
    }
    centers.push(grp_sum / (grp_cnt as f64));
    Ok(centers)
}

#[inline]
fn nearest_center_idx(centers: &[f64], v: f64) -> usize {
    let pos = centers.partition_point(|&c| c < v);
    if pos == 0 {
        0
    } else if pos >= centers.len() {
        centers.len() - 1
    } else if (v - centers[pos - 1]).abs() <= (centers[pos] - v).abs() {
        pos - 1
    } else {
        pos
    }
}

fn compute_edges_vec(centers: &[f64]) -> Vec<f64> {
    let n = centers.len();
    if n == 1 {
        return vec![centers[0] - 0.5, centers[0] + 0.5];
    }
    let mut edges = vec![0.0_f64; n + 1];
    for i in 0..n - 1 {
        edges[i + 1] = 0.5 * (centers[i] + centers[i + 1]);
    }
    edges[0] = centers[0] - 0.5 * (centers[1] - centers[0]);
    edges[n] = centers[n - 1] + 0.5 * (centers[n - 1] - centers[n - 2]);
    edges
}

#[inline]
fn parse_matrix_row_tokens(
    line: &str,
    sep: Option<u8>,
    allow_first_non_num: bool,
) -> Result<(f64, Vec<f64>), String> {
    let mut vals: Vec<f64> = Vec::new();
    let mut corner = 0.0_f64;
    let mut idx = 0usize;
    match sep {
        None => {
            for tok in line.split_ascii_whitespace() {
                if allow_first_non_num && idx == 0 {
                    corner = tok.parse::<f64>().unwrap_or(f64::NAN);
                } else {
                    let v = tok
                        .parse::<f64>()
                        .map_err(|_| format!("数値変換に失敗しました: '{}'", tok))?;
                    vals.push(v);
                }
                idx += 1;
            }
        }
        Some(d) => {
            for raw_tok in line.split(d as char) {
                let tok = raw_tok.trim();
                if tok.is_empty() {
                    if allow_first_non_num && idx == 0 {
                        corner = f64::NAN;
                        idx += 1;
                    }
                    continue;
                }
                if allow_first_non_num && idx == 0 {
                    corner = tok.parse::<f64>().unwrap_or(f64::NAN);
                } else {
                    let v = tok
                        .parse::<f64>()
                        .map_err(|_| format!("数値変換に失敗しました: '{}'", tok))?;
                    vals.push(v);
                }
                idx += 1;
            }
        }
    }
    Ok((corner, vals))
}

type MatrixGridOut = (
    Vec<f64>,
    Vec<f64>,
    Py<PyBytes>,
    usize,
    usize,
    Option<f64>,
    Option<f64>,
    usize,
    usize,
);

/// 1024x1024 等の matrix CSV/DAT/TSV を rayon 並列パースし、
/// canonical 昇順グリッドの (xs, ys, z_flat_le_f64_bytes, nx, ny, zmin, zmax, nan_count, skipped_z_nonpos) を返す。
#[pyfunction]
#[pyo3(signature = (
    path, delimiter="auto", transpose=false, nonuniform=false, skip_rows=0,
    x_range=None, y_range=None, dx=None, dy=None, origin=(0.0, 0.0),
    x_coords=None, y_coords=None,
    flip_x=false, flip_y=false, nan_value=None,
    normalize="none", z_scale=1.0, z_offset=0.0, norm_log=false
))]
#[allow(clippy::too_many_arguments)]
fn load_matrix_csv_rs(
    py: Python<'_>,
    path: String,
    delimiter: &str,
    transpose: bool,
    nonuniform: bool,
    skip_rows: usize,
    x_range: Option<(f64, f64)>,
    y_range: Option<(f64, f64)>,
    dx: Option<f64>,
    dy: Option<f64>,
    origin: (f64, f64),
    x_coords: Option<Vec<f64>>,
    y_coords: Option<Vec<f64>>,
    flip_x: bool,
    flip_y: bool,
    nan_value: Option<f64>,
    normalize: &str,
    z_scale: f64,
    z_offset: f64,
    norm_log: bool,
) -> PyResult<MatrixGridOut> {
    let delimiter = delimiter.to_owned();
    if !std::path::Path::new(&path).exists() {
        return Err(PyFileNotFoundError::new_err(format!(
            "matrix ファイルが見つかりません: {}",
            path
        )));
    }
    let norm_kind: u8 = match normalize {
        "none" => 0,
        "max" => 1,
        "absmax" => 2,
        "minmax" => 3,
        other => {
            return Err(PyValueError::new_err(format!(
                "未対応の normalize 指定です: {}",
                other
            )));
        }
    };

    let result = py.allow_threads(move || -> Result<(Vec<f64>, Vec<f64>, Vec<u8>, usize, usize, Option<f64>, Option<f64>, usize, usize), String> {
        let raw = fs::read_to_string(&path).map_err(|e| format!("読込エラー ({}): {}", path, e))?;
        let text = raw.strip_prefix('\u{feff}').unwrap_or(&raw);

        // Skip empty / comment / skip_rows lines and capture the first active line
        let mut line_iter = text.lines();
        let mut skipped = 0usize;
        let mut first_line: Option<&str> = None;
        let mut body_offset = 0usize;
        let mut cur_off = 0usize;
        for raw_ln in &mut line_iter {
            let line_len = raw_ln.len();
            let s = raw_ln.trim();
            if !s.is_empty() && !s.starts_with('#') {
                if skipped < skip_rows {
                    skipped += 1;
                } else {
                    first_line = Some(s);
                    body_offset = (cur_off + line_len).min(text.len());
                    if body_offset < text.len() {
                        let b = text.as_bytes()[body_offset];
                        if b == b'\r' {
                            body_offset += 1;
                            if body_offset < text.len() && text.as_bytes()[body_offset] == b'\n' {
                                body_offset += 1;
                            }
                        } else if b == b'\n' {
                            body_offset += 1;
                        }
                    }
                    break;
                }
            }
            cur_off += line_len;
            if cur_off < text.len() {
                let b = text.as_bytes()[cur_off];
                if b == b'\r' {
                    cur_off += 1;
                    if cur_off < text.len() && text.as_bytes()[cur_off] == b'\n' {
                        cur_off += 1;
                    }
                } else if b == b'\n' {
                    cur_off += 1;
                }
            }
        }

        let header_line = first_line
            .ok_or_else(|| format!("matrix ファイルの有効行数が不足しています: {}", path))?;
        let sep = parse_delim_spec(&delimiter, header_line)?;

        let (_, first_vals) = parse_matrix_row_tokens(header_line, sep, nonuniform)?;
        let expected_z_cols = first_vals.len();
        if expected_z_cols < 2 {
            return Err("matrix データが 2 列未満です。".to_string());
        }

        let body_text = if body_offset < text.len() {
            &text[body_offset..]
        } else {
            ""
        };
        let n_threads = rayon::current_num_threads().max(1);
        let chunks = split_text_chunks(body_text, n_threads * 4);

        let chunk_results: Result<Vec<(Vec<f64>, Vec<f64>, usize)>, String> = chunks
            .into_par_iter()
            .map(|chunk| {
                let mut local_y: Vec<f64> = Vec::new();
                let mut local_z: Vec<f64> = Vec::new();
                let mut local_rows = 0usize;
                for raw_ln in chunk.lines() {
                    let s = raw_ln.trim();
                    if s.is_empty() || s.starts_with('#') {
                        continue;
                    }
                    if nonuniform {
                        let (yv, row_vals) = parse_matrix_row_tokens(s, sep, true)?;
                        if row_vals.len() != expected_z_cols {
                            return Err(format!(
                                "行列列数が不揃いです（期待: {} 列, 実際: {} 列）。",
                                expected_z_cols + 1,
                                row_vals.len() + 1
                            ));
                        }
                        if !yv.is_finite() {
                            return Err("nonuniform matrix の y 座標に非有限値が含まれています。".to_string());
                        }
                        local_y.push(yv);
                        local_z.extend_from_slice(&row_vals);
                    } else {
                        let (_, row_vals) = parse_matrix_row_tokens(s, sep, false)?;
                        if row_vals.len() != expected_z_cols {
                            return Err(format!(
                                "行列列数が不揃いです（期待: {} 列, 実際: {} 列）。",
                                expected_z_cols,
                                row_vals.len()
                            ));
                        }
                        local_z.extend_from_slice(&row_vals);
                    }
                    local_rows += 1;
                }
                Ok((local_y, local_z, local_rows))
            })
            .collect();

        let parsed_chunks = chunk_results?;
        let data_rows: usize = parsed_chunks.iter().map(|c| c.2).sum();

        let (mut raw_file_x, mut raw_file_y, raw_z, raw_ny, raw_nx): (
            Option<Vec<f64>>,
            Option<Vec<f64>>,
            Vec<f64>,
            usize,
            usize,
        ) = if nonuniform {
            if data_rows < 2 || expected_z_cols < 2 {
                return Err("nonuniform matrix はヘッダ行・列を除き 2×2 以上必要です。".to_string());
            }
            let mut fy = Vec::with_capacity(data_rows);
            let mut fz = Vec::with_capacity(data_rows * expected_z_cols);
            for (ly, lz, _) in parsed_chunks {
                fy.extend_from_slice(&ly);
                fz.extend_from_slice(&lz);
            }
            (Some(first_vals), Some(fy), fz, data_rows, expected_z_cols)
        } else {
            let total_rows = data_rows + 1;
            if total_rows < 2 {
                return Err(format!("matrix データが 2 行未満です: {}", path));
            }
            let mut fz = Vec::with_capacity(total_rows * expected_z_cols);
            fz.extend_from_slice(&first_vals);
            for (_, lz, _) in parsed_chunks {
                fz.extend_from_slice(&lz);
            }
            (None, None, fz, total_rows, expected_z_cols)
        };

        let (nx, ny) = if transpose {
            std::mem::swap(&mut raw_file_x, &mut raw_file_y);
            (raw_ny, raw_nx)
        } else {
            (raw_nx, raw_ny)
        };

        let mut xs = if let Some(xc) = x_coords {
            xc
        } else if let Some(fx) = raw_file_x {
            fx
        } else if let Some((lo, hi)) = x_range {
            linspace_vec(lo, hi, nx)
        } else if let Some(step) = dx {
            (0..nx).map(|i| origin.0 + (i as f64) * step).collect()
        } else {
            (0..nx).map(|i| i as f64).collect()
        };

        let mut ys = if let Some(yc) = y_coords {
            yc
        } else if let Some(fy) = raw_file_y {
            fy
        } else if let Some((lo, hi)) = y_range {
            linspace_vec(lo, hi, ny)
        } else if let Some(step) = dy {
            (0..ny).map(|j| origin.1 + (j as f64) * step).collect()
        } else {
            (0..ny).map(|j| j as f64).collect()
        };

        if xs.len() != nx {
            return Err(format!(
                "x 座標数（{}）が matrix の x 方向点数（{}）と一致しません。",
                xs.len(),
                nx
            ));
        }
        if ys.len() != ny {
            return Err(format!(
                "y 座標数（{}）が matrix の y 方向点数（{}）と一致しません。",
                ys.len(),
                ny
            ));
        }

        let rev_x = check_strict_monotonic(&xs, "x")?;
        let rev_y = check_strict_monotonic(&ys, "y")?;
        if rev_x {
            xs.reverse();
        }
        if rev_y {
            ys.reverse();
        }
        let eff_flip_x = flip_x ^ rev_x;
        let eff_flip_y = flip_y ^ rev_y;

        // First pass: transpose + flip + nan_value replacement + raw stats
        let n_cells = nx
            .checked_mul(ny)
            .ok_or_else(|| "グリッドサイズが大きすぎます。".to_string())?;
        let mut z_out = vec![0.0_f64; n_cells];
        let (raw_min, raw_max, nan_count) = z_out
            .par_chunks_mut(nx)
            .enumerate()
            .map(|(dst_iy, dst_row)| {
                let src_y = if eff_flip_y { ny - 1 - dst_iy } else { dst_iy };
                let mut lmin = f64::INFINITY;
                let mut lmax = f64::NEG_INFINITY;
                let mut lnan = 0usize;
                for (dst_ix, slot) in dst_row.iter_mut().enumerate() {
                    let src_x = if eff_flip_x { nx - 1 - dst_ix } else { dst_ix };
                    let s_idx = if transpose {
                        src_x * raw_nx + src_y
                    } else {
                        src_y * raw_nx + src_x
                    };
                    let v = raw_z[s_idx];
                    if is_nan_match(v, nan_value) {
                        *slot = f64::NAN;
                        lnan += 1;
                    } else {
                        *slot = v;
                        if v < lmin {
                            lmin = v;
                        }
                        if v > lmax {
                            lmax = v;
                        }
                    }
                }
                (lmin, lmax, lnan)
            })
            .reduce(
                || (f64::INFINITY, f64::NEG_INFINITY, 0usize),
                |(a0, b0, n0), (a1, b1, n1)| (a0.min(a1), b0.max(b1), n0 + n1),
            );

        // Second pass (only if normalize / scale / offset / norm_log needed)
        let has_finite = raw_min.is_finite() && raw_max.is_finite();
        let (mul, add) = if has_finite {
            match norm_kind {
                1 if raw_max.abs() > 1e-30 => (1.0 / raw_max, 0.0),
                2 => {
                    let amax = raw_min.abs().max(raw_max.abs());
                    if amax > 1e-30 {
                        (1.0 / amax, 0.0)
                    } else {
                        (1.0, 0.0)
                    }
                }
                3 if raw_max > raw_min => {
                    let span = raw_max - raw_min;
                    (1.0 / span, -raw_min / span)
                }
                _ => (1.0, 0.0),
            }
        } else {
            (1.0, 0.0)
        };
        let eff_mul = mul * z_scale;
        let eff_add = add * z_scale + z_offset;

        let (final_min, final_max, skipped_nonpos) = if eff_mul != 1.0 || eff_add != 0.0 || norm_log {
            z_out
                .par_chunks_mut(nx)
                .map(|row| {
                    let mut lmin = f64::INFINITY;
                    let mut lmax = f64::NEG_INFINITY;
                    let mut lnonpos = 0usize;
                    for slot in row.iter_mut() {
                        let v = *slot;
                        if !v.is_finite() {
                            continue;
                        }
                        let tv = v * eff_mul + eff_add;
                        if !tv.is_finite() {
                            *slot = f64::NAN;
                        } else if norm_log && tv <= 0.0 {
                            *slot = f64::NAN;
                            lnonpos += 1;
                        } else {
                            *slot = tv;
                            if tv < lmin {
                                lmin = tv;
                            }
                            if tv > lmax {
                                lmax = tv;
                            }
                        }
                    }
                    (lmin, lmax, lnonpos)
                })
                .reduce(
                    || (f64::INFINITY, f64::NEG_INFINITY, 0usize),
                    |(a0, b0, n0), (a1, b1, n1)| (a0.min(a1), b0.max(b1), n0 + n1),
                )
        } else {
            (raw_min, raw_max, 0usize)
        };

        let zmin = if final_min.is_finite() { Some(final_min) } else { None };
        let zmax = if final_max.is_finite() { Some(final_max) } else { None };
        let z_bytes = f64_vec_to_le_bytes(&z_out);
        Ok((xs, ys, z_bytes, nx, ny, zmin, zmax, nan_count, skipped_nonpos))
    });

    match result {
        Ok((xs, ys, z_bytes, nx, ny, zmin, zmax, nan_count, skipped_nonpos)) => Ok((
            xs,
            ys,
            PyBytes::new(py, &z_bytes).unbind(),
            nx,
            ny,
            zmin,
            zmax,
            nan_count,
            skipped_nonpos,
        )),
        Err(msg) => Err(PyValueError::new_err(msg)),
    }
}

#[inline]
fn extract_three_tokens<'a>(
    line: &'a str,
    delim: Option<u8>,
    c0: usize,
    c1: usize,
    c2: usize,
) -> Option<(&'a str, &'a str, &'a str)> {
    let need_max = c0.max(c1).max(c2);
    let mut t0: Option<&'a str> = None;
    let mut t1: Option<&'a str> = None;
    let mut t2: Option<&'a str> = None;
    match delim {
        None => {
            for (idx, tok) in line.split_ascii_whitespace().enumerate() {
                if idx == c0 {
                    t0 = Some(tok);
                }
                if idx == c1 {
                    t1 = Some(tok);
                }
                if idx == c2 {
                    t2 = Some(tok);
                }
                if idx >= need_max {
                    break;
                }
            }
        }
        Some(d) => {
            for (idx, tok) in line.split(d as char).enumerate() {
                let tr = tok.trim();
                if idx == c0 {
                    t0 = Some(tr);
                }
                if idx == c1 {
                    t1 = Some(tr);
                }
                if idx == c2 {
                    t2 = Some(tr);
                }
                if idx >= need_max {
                    break;
                }
            }
        }
    }
    match (t0, t1, t2) {
        (Some(a), Some(b), Some(c)) => Some((a, b, c)),
        _ => None,
    }
}

type XyzGridOut = (
    Vec<f64>,
    Vec<f64>,
    Py<PyBytes>,
    usize,
    usize,
    usize,
    usize,
    usize,
    Option<f64>,
    Option<f64>,
);

/// 1024x1024 等の 3 列テキスト (x, y, z) を並列パース・高速クラスタリング・平均化グリッド化する。
/// クォート付き CSV などの場合は Ok(None) を返して Python 経路へフォールバックする。
#[pyfunction]
#[pyo3(signature = (
    path, delim, has_header,
    col_x, mul_x, div_x, off_x,
    col_y, mul_y, div_y, off_y,
    col_z, mul_z, div_z, off_z,
    nan_value=None, norm_log=false
))]
#[allow(clippy::too_many_arguments)]
fn load_xyz_text_rs(
    py: Python<'_>,
    path: String,
    delim: String,
    has_header: bool,
    col_x: usize,
    mul_x: f64,
    div_x: f64,
    off_x: f64,
    col_y: usize,
    mul_y: f64,
    div_y: f64,
    off_y: f64,
    col_z: usize,
    mul_z: f64,
    div_z: f64,
    off_z: f64,
    nan_value: Option<f64>,
    norm_log: bool,
) -> PyResult<Option<XyzGridOut>> {
    if !std::path::Path::new(&path).exists() {
        return Err(PyFileNotFoundError::new_err(format!(
            "カラーマップファイルが見つかりません: {}",
            path
        )));
    }
    let delim_opt: Option<u8> = match delim.as_str() {
        "whitespace" | "space" | "ws" => None,
        "," | "comma" => Some(b','),
        "\t" | "tab" => Some(b'\t'),
        ";" | "semicolon" => Some(b';'),
        _ => return Err(PyValueError::new_err(format!("未対応の delimiter: {}", delim))),
    };
    let is_ws = delim_opt.is_none();

    let res = py.allow_threads(move || -> Result<Option<(Vec<f64>, Vec<f64>, Vec<u8>, usize, usize, usize, usize, usize, Option<f64>, Option<f64>)>, String> {
        let raw = fs::read_to_string(&path).map_err(|e| format!("読込エラー ({}): {}", path, e))?;
        let text = raw.strip_prefix('\u{feff}').unwrap_or(&raw);

        let mut start_off = 0usize;
        if has_header {
            let mut cur_off = 0usize;
            for raw_ln in text.lines() {
                let ll = raw_ln.len();
                let s = raw_ln.trim();
                let mut next_off = cur_off + ll;
                if next_off < text.len() {
                    let b = text.as_bytes()[next_off];
                    if b == b'\r' {
                        next_off += 1;
                        if next_off < text.len() && text.as_bytes()[next_off] == b'\n' {
                            next_off += 1;
                        }
                    } else if b == b'\n' {
                        next_off += 1;
                    }
                }
                if !s.is_empty() && !s.starts_with('#') {
                    start_off = next_off;
                    break;
                }
                cur_off = next_off;
            }
        }
        let body = if start_off < text.len() { &text[start_off..] } else { "" };
        if body.is_empty() {
            return Err(format!("データ行が存在しません: {}", path));
        }

        let n_threads = rayon::current_num_threads().max(1);
        let chunks = split_text_chunks(body, n_threads * 4);

        struct ChunkData {
            pts: Vec<(f64, f64, f64)>,
            ux: Vec<f64>,
            uy: Vec<f64>,
            raw_rows: usize,
            skipped_missing: usize,
            skipped_z_nonpos: usize,
            has_quote: bool,
        }

        let parsed: Vec<ChunkData> = chunks
            .into_par_iter()
            .map(|chunk| {
                let est = chunk.len() / 36;
                let mut pts: Vec<(f64, f64, f64)> = Vec::with_capacity(est);
                let mut ux: Vec<f64> = Vec::with_capacity(2048);
                let mut uy: Vec<f64> = Vec::with_capacity(2048);
                let mut raw_rows = 0usize;
                let mut skipped_missing = 0usize;
                let mut skipped_z_nonpos = 0usize;

                for raw_ln in chunk.lines() {
                    let mut s = raw_ln.trim();
                    if s.is_empty() || s.starts_with('#') {
                        continue;
                    }
                    if is_ws {
                        if s.contains('#') {
                            s = strip_inline_ws_comment(s);
                            if s.is_empty() {
                                continue;
                            }
                        }
                    } else {
                        if raw_ln.contains('"') {
                            return ChunkData {
                                pts,
                                ux,
                                uy,
                                raw_rows,
                                skipped_missing,
                                skipped_z_nonpos,
                                has_quote: true,
                            };
                        }
                        let d = delim_opt.unwrap();
                        if s.bytes().all(|b| b == d || b.is_ascii_whitespace()) {
                            continue;
                        }
                    }
                    raw_rows += 1;

                    let Some((tx, ty, tz)) = extract_three_tokens(s, delim_opt, col_x, col_y, col_z)
                    else {
                        skipped_missing += 1;
                        continue;
                    };
                    let (Ok(rx), Ok(ry)) = (tx.parse::<f64>(), ty.parse::<f64>()) else {
                        skipped_missing += 1;
                        continue;
                    };
                    if !rx.is_finite() || !ry.is_finite() {
                        skipped_missing += 1;
                        continue;
                    }
                    let xv = (rx * mul_x) / div_x + off_x;
                    let yv = (ry * mul_y) / div_y + off_y;
                    if !xv.is_finite() || !yv.is_finite() {
                        skipped_missing += 1;
                        continue;
                    }
                    ux.push(xv);
                    uy.push(yv);

                    let zv_opt = tz.parse::<f64>().ok().and_then(|rz| {
                        if !rz.is_finite() {
                            return None;
                        }
                        let zv = (rz * mul_z) / div_z + off_z;
                        if is_nan_match(zv, nan_value) {
                            None
                        } else {
                            Some(zv)
                        }
                    });
                    match zv_opt {
                        None => {
                            skipped_missing += 1;
                        }
                        Some(zv) if norm_log && zv <= 0.0 => {
                            skipped_z_nonpos += 1;
                        }
                        Some(zv) => {
                            pts.push((xv, yv, zv));
                        }
                    }
                }

                // Per-chunk dedup shrinks 1M coords down to ~1024 unique values immediately
                ux.sort_unstable_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
                ux.dedup_by(|a, b| a.to_bits() == b.to_bits());
                uy.sort_unstable_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
                uy.dedup_by(|a, b| a.to_bits() == b.to_bits());

                ChunkData {
                    pts,
                    ux,
                    uy,
                    raw_rows,
                    skipped_missing,
                    skipped_z_nonpos,
                    has_quote: false,
                }
            })
            .collect();

        if parsed.iter().any(|c| c.has_quote) {
            return Ok(None);
        }

        let mut all_ux: Vec<f64> = Vec::new();
        let mut all_uy: Vec<f64> = Vec::new();
        let mut raw_rows = 0usize;
        let mut skipped_missing = 0usize;
        let mut skipped_z_nonpos = 0usize;
        let mut total_valid_pts = 0usize;
        for c in &parsed {
            all_ux.extend_from_slice(&c.ux);
            all_uy.extend_from_slice(&c.uy);
            raw_rows += c.raw_rows;
            skipped_missing += c.skipped_missing;
            skipped_z_nonpos += c.skipped_z_nonpos;
            total_valid_pts += c.pts.len();
        }
        if raw_rows == 0 {
            return Err(format!("データ行が存在しません: {}", path));
        }
        if all_ux.is_empty() || all_uy.is_empty() {
            return Err(format!("カラーマップの有効な座標点が0件です: {}", path));
        }

        let x_centers = cluster_coords_rs(&mut all_ux)?;
        let y_centers = cluster_coords_rs(&mut all_uy)?;
        let nx = x_centers.len();
        let ny = y_centers.len();
        if nx < 2 || ny < 2 {
            return Err(format!(
                "カラーマップには異なるx・y座標がそれぞれ2点以上必要です（nx={}, ny={}）。",
                nx, ny
            ));
        }
        if total_valid_pts == 0 {
            return Err(format!("カラーマップの有効な z 値がありません: {}", path));
        }

        let n_cells = nx
            .checked_mul(ny)
            .ok_or_else(|| "グリッドサイズが大きすぎます。".to_string())?;
        let mut sums = vec![0.0_f64; n_cells];
        let mut counts = vec![0u32; n_cells];
        for c in &parsed {
            for &(xv, yv, zv) in &c.pts {
                let ix = nearest_center_idx(&x_centers, xv);
                let iy = nearest_center_idx(&y_centers, yv);
                let idx = iy * nx + ix;
                sums[idx] += zv;
                counts[idx] = counts[idx].saturating_add(1);
            }
        }

        let mut z_out = vec![f64::NAN; n_cells];
        let (zmin_f, zmax_f) = z_out
            .par_iter_mut()
            .zip(sums.par_iter().zip(counts.par_iter()))
            .fold(
                || (f64::INFINITY, f64::NEG_INFINITY),
                |(mn, mx), (dst, (&s_val, &cnt))| {
                    if cnt > 0 {
                        let v = s_val / (cnt as f64);
                        *dst = v;
                        (mn.min(v), mx.max(v))
                    } else {
                        (mn, mx)
                    }
                },
            )
            .reduce(
                || (f64::INFINITY, f64::NEG_INFINITY),
                |(a0, b0), (a1, b1)| (a0.min(a1), b0.max(b1)),
            );

        let zmin = if zmin_f.is_finite() { Some(zmin_f) } else { None };
        let zmax = if zmax_f.is_finite() { Some(zmax_f) } else { None };
        let z_bytes = f64_vec_to_le_bytes(&z_out);
        Ok(Some((
            x_centers,
            y_centers,
            z_bytes,
            nx,
            ny,
            raw_rows,
            skipped_missing,
            skipped_z_nonpos,
            zmin,
            zmax,
        )))
    });

    match res {
        Ok(Some((xc, yc, z_bytes, nx, ny, rr, sm, szn, zmin, zmax))) => Ok(Some((
            xc,
            yc,
            PyBytes::new(py, &z_bytes).unbind(),
            nx,
            ny,
            rr,
            sm,
            szn,
            zmin,
            zmax,
        ))),
        Ok(None) => Ok(None),
        Err(msg) => Err(PyValueError::new_err(msg)),
    }
}

#[inline]
fn decode_scalar_as_f64(data: &[u8], off: usize, dtype_id: u8, is_big: bool) -> f64 {
    match dtype_id {
        0 => {
            let b: [u8; 8] = [data[off], data[off + 1], data[off + 2], data[off + 3], data[off + 4], data[off + 5], data[off + 6], data[off + 7]];
            if is_big { f64::from_be_bytes(b) } else { f64::from_le_bytes(b) }
        }
        1 => {
            let b: [u8; 4] = [data[off], data[off + 1], data[off + 2], data[off + 3]];
            (if is_big { f32::from_be_bytes(b) } else { f32::from_le_bytes(b) }) as f64
        }
        2 => {
            let b: [u8; 4] = [data[off], data[off + 1], data[off + 2], data[off + 3]];
            (if is_big { i32::from_be_bytes(b) } else { i32::from_le_bytes(b) }) as f64
        }
        3 => {
            let b: [u8; 4] = [data[off], data[off + 1], data[off + 2], data[off + 3]];
            (if is_big { u32::from_be_bytes(b) } else { u32::from_le_bytes(b) }) as f64
        }
        4 => {
            let b: [u8; 2] = [data[off], data[off + 1]];
            (if is_big { i16::from_be_bytes(b) } else { i16::from_le_bytes(b) }) as f64
        }
        5 => {
            let b: [u8; 2] = [data[off], data[off + 1]];
            (if is_big { u16::from_be_bytes(b) } else { u16::from_le_bytes(b) }) as f64
        }
        6 => (data[off] as i8) as f64,
        7 => data[off] as f64,
        8 => {
            let b: [u8; 8] = [data[off], data[off + 1], data[off + 2], data[off + 3], data[off + 4], data[off + 5], data[off + 6], data[off + 7]];
            (if is_big { i64::from_be_bytes(b) } else { i64::from_le_bytes(b) }) as f64
        }
        _ => {
            let b: [u8; 8] = [data[off], data[off + 1], data[off + 2], data[off + 3], data[off + 4], data[off + 5], data[off + 6], data[off + 7]];
            (if is_big { u64::from_be_bytes(b) } else { u64::from_le_bytes(b) }) as f64
        }
    }
}

fn strip_fortran_records_rs(raw: &[u8], is_big: bool) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(raw.len());
    let mut pos = 0usize;
    let total = raw.len();
    let mut rec_idx = 0usize;
    while pos < total {
        if pos + 4 > total {
            return Err(format!("Fortranレコード長ヘッダが途中で切れています（record #{}）。", rec_idx));
        }
        let b: [u8; 4] = [raw[pos], raw[pos + 1], raw[pos + 2], raw[pos + 3]];
        let rec_len = (if is_big { u32::from_be_bytes(b) } else { u32::from_le_bytes(b) }) as usize;
        pos += 4;
        if pos + rec_len + 4 > total {
            return Err(format!("Fortranレコード長がファイルサイズを超えています（len={}）。", rec_len));
        }
        out.extend_from_slice(&raw[pos..pos + rec_len]);
        pos += rec_len;
        let e: [u8; 4] = [raw[pos], raw[pos + 1], raw[pos + 2], raw[pos + 3]];
        let rec_end = (if is_big { u32::from_be_bytes(e) } else { u32::from_le_bytes(e) }) as usize;
        pos += 4;
        if rec_end != rec_len {
            return Err(format!("Fortranレコードの前後マーカーが一致しません: {} != {}", rec_len, rec_end));
        }
        rec_idx += 1;
    }
    Ok(out)
}

type BinGridOut = (Py<PyBytes>, usize, usize, Option<f64>, Option<f64>, usize, usize);

/// 生バイナリ 2D グリッド（2048x2048+ 等）を並列に LE f64 flat bytes へ変換し統計量も返す。
#[pyfunction]
#[pyo3(signature = (
    bin_path, nx, ny, dtype, endian="little", order="x-fast",
    flip_x=false, flip_y=false, skip_bytes=0, fortran_record=false,
    nan_value=None, norm_log=false
))]
#[allow(clippy::too_many_arguments)]
fn load_binary_grid_rs(
    py: Python<'_>,
    bin_path: String,
    nx: usize,
    ny: usize,
    dtype: String,
    endian: &str,
    order: &str,
    flip_x: bool,
    flip_y: bool,
    skip_bytes: usize,
    fortran_record: bool,
    nan_value: Option<f64>,
    norm_log: bool,
) -> PyResult<BinGridOut> {
    if !std::path::Path::new(&bin_path).exists() {
        return Err(PyFileNotFoundError::new_err(format!(
            "バイナリファイルが見つかりません: {}",
            bin_path
        )));
    }
    if nx < 2 || ny < 2 {
        return Err(PyValueError::new_err("shape は [2以上, 2以上] で指定してください。"));
    }
    let (dtype_id, itemsize): (u8, usize) = match dtype.trim().to_ascii_lowercase().as_str() {
        "f64" | "float64" | "double" => (0, 8),
        "f32" | "float32" | "float" => (1, 4),
        "i32" | "int32" | "int" => (2, 4),
        "u32" | "uint32" => (3, 4),
        "i16" | "int16" => (4, 2),
        "u16" | "uint16" => (5, 2),
        "i8" | "int8" => (6, 1),
        "u8" | "uint8" | "byte" => (7, 1),
        "i64" | "int64" => (8, 8),
        "u64" | "uint64" => (9, 8),
        other => return Err(PyValueError::new_err(format!("未対応の dtype: {}", other))),
    };
    let is_big = match endian.trim().to_ascii_lowercase().as_str() {
        "big" => true,
        "little" => false,
        "native" => cfg!(target_endian = "big"),
        other => return Err(PyValueError::new_err(format!("未対応の endian: {}", other))),
    };
    let x_fast = match order.trim().to_ascii_lowercase().as_str() {
        "x-fast" | "c" | "row" | "row-major" => true,
        "y-fast" | "fortran" | "f" | "col" | "col-major" => false,
        other => return Err(PyValueError::new_err(format!("未対応の order: {}", other))),
    };

    let res = py.allow_threads(move || -> Result<(Vec<u8>, usize, usize, Option<f64>, Option<f64>, usize, usize), String> {
        let raw = fs::read(&bin_path).map_err(|e| format!("バイナリ読込エラー: {}", e))?;
        let sliced = raw
            .get(skip_bytes..)
            .ok_or_else(|| format!("skip_bytes={} がファイルサイズ（{} B）に対して不正です。", skip_bytes, raw.len()))?;
        let stripped_buf: Vec<u8>;
        let body: &[u8] = if fortran_record {
            stripped_buf = strip_fortran_records_rs(sliced, is_big)?;
            &stripped_buf
        } else {
            sliced
        };
        let n_tot = nx
            .checked_mul(ny)
            .ok_or_else(|| "グリッドサイズが大きすぎます。".to_string())?;
        let expected_bytes = n_tot
            .checked_mul(itemsize)
            .ok_or_else(|| "グリッドサイズが大きすぎます。".to_string())?;
        if body.len() != expected_bytes {
            return Err(format!(
                "バイナリサイズ不一致: 実際 {} B != 期待 {} B（shape=[{}, {}], dtype={}）",
                body.len(),
                expected_bytes,
                nx,
                ny,
                dtype
            ));
        }

        let mut z_out = vec![f64::NAN; n_tot];
        let (lmin, lmax, smiss, snonpos) = z_out
            .par_chunks_mut(nx)
            .enumerate()
            .map(|(dst_y, row)| {
                let iy = if flip_y { ny - 1 - dst_y } else { dst_y };
                let mut mn = f64::INFINITY;
                let mut mx = f64::NEG_INFINITY;
                let mut ms = 0usize;
                let mut np = 0usize;
                for (dst_x, slot) in row.iter_mut().enumerate() {
                    let ix = if flip_x { nx - 1 - dst_x } else { dst_x };
                    let src_idx = if x_fast { iy * nx + ix } else { ix * ny + iy };
                    let zv = decode_scalar_as_f64(body, src_idx * itemsize, dtype_id, is_big);
                    if is_nan_match(zv, nan_value) {
                        ms += 1;
                    } else if norm_log && zv <= 0.0 {
                        np += 1;
                    } else {
                        *slot = zv;
                        if zv < mn {
                            mn = zv;
                        }
                        if zv > mx {
                            mx = zv;
                        }
                    }
                }
                (mn, mx, ms, np)
            })
            .reduce(
                || (f64::INFINITY, f64::NEG_INFINITY, 0usize, 0usize),
                |(a0, b0, m0, p0), (a1, b1, m1, p1)| (a0.min(a1), b0.max(b1), m0 + m1, p0 + p1),
            );

        let zmin = if lmin.is_finite() { Some(lmin) } else { None };
        let zmax = if lmax.is_finite() { Some(lmax) } else { None };
        Ok((f64_vec_to_le_bytes(&z_out), nx, ny, zmin, zmax, smiss, snonpos))
    });

    match res {
        Ok((zb, nx_o, ny_o, zmin, zmax, smiss, snonpos)) => Ok((
            PyBytes::new(py, &zb).unbind(),
            nx_o,
            ny_o,
            zmin,
            zmax,
            smiss,
            snonpos,
        )),
        Err(msg) => Err(PyValueError::new_err(msg)),
    }
}

/// CSV/Matrix/Binary 共通の高速 2D グリッド PNG レンダラ。
/// z_flat (LE f64 bytes, ny * nx * 8) を直接受け取り、軸ズーム・対数・反転・非等間隔・nearest/bilinear すべてに対応。
#[pyfunction]
#[pyo3(signature = (
    x_centers, y_centers, z_flat, nx, ny,
    x_tlo, x_thi, x_is_log, x_rev,
    y_tlo, y_thi, y_is_log, y_rev,
    pw_mm, ph_mm, raster_dpi,
    vmin, vmax, norm, alpha, interpolation, lut_rgba,
    out_path, max_nearest_px=2048, max_bilinear_px=1024
))]
#[allow(clippy::too_many_arguments)]
fn render_grid_png_rs(
    py: Python<'_>,
    x_centers: Vec<f64>,
    y_centers: Vec<f64>,
    z_flat: &Bound<'_, PyBytes>,
    nx: usize,
    ny: usize,
    x_tlo: f64,
    x_thi: f64,
    x_is_log: bool,
    x_rev: bool,
    y_tlo: f64,
    y_thi: f64,
    y_is_log: bool,
    y_rev: bool,
    pw_mm: f64,
    ph_mm: f64,
    raster_dpi: usize,
    vmin: f64,
    vmax: f64,
    norm: String,
    alpha: f64,
    interpolation: String,
    lut_rgba: Vec<u8>,
    out_path: String,
    max_nearest_px: usize,
    max_bilinear_px: usize,
) -> PyResult<Option<(f64, f64, f64, f64)>> {
    let z_bytes: &[u8] = z_flat.as_bytes();
    if nx.checked_mul(ny).and_then(|v| v.checked_mul(8)) != Some(z_bytes.len()) || x_centers.len() != nx || y_centers.len() != ny {
        return Err(PyValueError::new_err("x_centers / y_centers / z_flat のサイズが nx, ny と一致しません。"));
    }
    if lut_rgba.len() != 256 * 4 {
        return Err(PyValueError::new_err("lut_rgba は 1024 バイトである必要があります。"));
    }
    let norm_mode: u8 = match norm.as_str() {
        "log" => 1,
        "diverging-zero" => 2,
        _ => 0,
    };
    let use_bilinear = interpolation == "bilinear";
    let a_byte = (alpha.clamp(0.0, 1.0) * 255.0).round() as u8;

    let res = py.allow_threads(move || -> Result<Option<(f64, f64, f64, f64)>, String> {
        let valid_ix: Vec<usize> = (0..nx)
            .filter(|&i| x_centers[i].is_finite() && (!x_is_log || x_centers[i] > 0.0))
            .collect();
        let valid_iy: Vec<usize> = (0..ny)
            .filter(|&j| y_centers[j].is_finite() && (!y_is_log || y_centers[j] > 0.0))
            .collect();
        if valid_ix.is_empty() || valid_iy.is_empty() {
            return Ok(None);
        }

        let sub_xc: Vec<f64> = valid_ix
            .iter()
            .map(|&i| if x_is_log { x_centers[i].log10() } else { x_centers[i] })
            .collect();
        let sub_yc: Vec<f64> = valid_iy
            .iter()
            .map(|&j| if y_is_log { y_centers[j].log10() } else { y_centers[j] })
            .collect();
        let tx_edges = compute_edges_vec(&sub_xc);
        let ty_edges = compute_edges_vec(&sub_yc);

        let x_span = (x_thi - x_tlo).max(1e-15);
        let y_span = (y_thi - y_tlo).max(1e-15);
        let norm_xe: Vec<f64> = tx_edges.iter().map(|&e| (e - x_tlo) / x_span).collect();
        let norm_ye: Vec<f64> = ty_edges.iter().map(|&e| (e - y_tlo) / y_span).collect();
        let norm_xc: Vec<f64> = sub_xc.iter().map(|&c| (c - x_tlo) / x_span).collect();
        let norm_yc: Vec<f64> = sub_yc.iter().map(|&c| (c - y_tlo) / y_span).collect();

        let vx0 = norm_xe[0].max(0.0);
        let vx1 = norm_xe[norm_xe.len() - 1].min(1.0);
        let vy0 = norm_ye[0].max(0.0);
        let vy1 = norm_ye[norm_ye.len() - 1].min(1.0);
        if vx1 <= vx0 || vy1 <= vy0 {
            return Ok(None);
        }

        let vis_w_mm = (vx1 - vx0) * pw_mm;
        let vis_h_mm = (vy1 - vy0) * ph_mm;
        let raw_w = ((vis_w_mm / 25.4) * (raster_dpi as f64)).round().max(1.0) as usize;
        let raw_h = ((vis_h_mm / 25.4) * (raster_dpi as f64)).round().max(1.0) as usize;

        let do_bilerp = use_bilinear && valid_ix.len() >= 2 && valid_iy.len() >= 2;
        let (img_w, img_h) = if do_bilerp {
            let cap = max_bilinear_px.max(64);
            (raw_w.max(64).min(cap), raw_h.max(64).min(cap))
        } else {
            let cap = max_nearest_px.max(64);
            (raw_w.max(valid_ix.len()).min(cap), raw_h.max(valid_iy.len()).min(cap))
        };

        let mut rgba = vec![0u8; img_w * img_h * 4];
        let stride = img_w * 4;

        if do_bilerp {
            let bilerp_axis = |coords: &[f64], img_n: usize, v0: f64, v1: f64, flip: bool| -> Vec<(usize, usize, f64)> {
                let m = coords.len();
                (0..img_n)
                    .map(|p| {
                        let frac = (p as f64 + 0.5) / (img_n as f64);
                        let nc = if flip { v1 - frac * (v1 - v0) } else { v0 + frac * (v1 - v0) };
                        if nc <= coords[0] {
                            (0, 0, 0.0)
                        } else if nc >= coords[m - 1] {
                            (m - 1, m - 1, 0.0)
                        } else {
                            let j = coords.partition_point(|&c| c <= nc).saturating_sub(1).min(m - 2);
                            let span = coords[j + 1] - coords[j];
                            let w = if span > 0.0 { (nc - coords[j]) / span } else { 0.0 };
                            (j, j + 1, w)
                        }
                    })
                    .collect()
            };

            let x_map = bilerp_axis(&norm_xc, img_w, vx0, vx1, x_rev);
            let y_map = bilerp_axis(&norm_yc, img_h, vy0, vy1, !y_rev);
            let t_lo = if norm_mode == 1 { vmin.log10() } else { vmin };
            let t_hi = if norm_mode == 1 { vmax.log10() } else { vmax };
            let tz_span = (t_hi - t_lo).max(1e-15);

            rgba.par_chunks_mut(stride).enumerate().for_each(|(py_i, row)| {
                let (iy0, iy1, wy) = y_map[py_i];
                let ow_y = 1.0 - wy;
                let gy0 = valid_iy[iy0] * nx;
                let gy1 = valid_iy[iy1] * nx;
                let g_yn = if wy < 0.5 { gy0 } else { gy1 };
                for (px_i, &(ix0, ix1, wx)) in x_map.iter().enumerate() {
                    let gx0 = valid_ix[ix0];
                    let gx1 = valid_ix[ix1];
                    let g_xn = if wx < 0.5 { gx0 } else { gx1 };
                    let zn = get_le_f64(z_bytes, g_yn + g_xn);
                    let off = px_i * 4;
                    if !zn.is_finite() || (norm_mode == 1 && zn <= 0.0) {
                        row[off..off + 4].copy_from_slice(&[0, 0, 0, 0]);
                        continue;
                    }
                    let ow_x = 1.0 - wx;
                    let mut acc = 0.0_f64;
                    let mut wsum = 0.0_f64;
                    for (gidx, wc) in [
                        (gy0 + gx0, ow_x * ow_y),
                        (gy0 + gx1, wx * ow_y),
                        (gy1 + gx0, ow_x * wy),
                        (gy1 + gx1, wx * wy),
                    ] {
                        if wc > 0.0 {
                            let zv = get_le_f64(z_bytes, gidx);
                            if zv.is_finite() && (norm_mode != 1 || zv > 0.0) {
                                let tv = if norm_mode == 1 { zv.log10() } else { zv };
                                acc += tv * wc;
                                wsum += wc;
                            }
                        }
                    }
                    if wsum <= 0.0 {
                        row[off..off + 4].copy_from_slice(&[0, 0, 0, 0]);
                    } else {
                        let val = acc / wsum;
                        let t = if norm_mode == 1 {
                            (val - t_lo) / tz_span
                        } else {
                            map_value_to_t(val, t_lo, t_hi, norm_mode)
                        }
                        .clamp(0.0, 1.0);
                        let li = ((t * 255.0).round() as usize).min(255) * 4;
                        row[off] = lut_rgba[li];
                        row[off + 1] = lut_rgba[li + 1];
                        row[off + 2] = lut_rgba[li + 2];
                        row[off + 3] = a_byte;
                    }
                }
            });
        } else {
            let max_ix = valid_ix.len() - 1;
            let max_iy = valid_iy.len() - 1;
            let ix_map: Vec<usize> = (0..img_w)
                .map(|px| {
                    let frac = (px as f64 + 0.5) / (img_w as f64);
                    let nc = if x_rev { vx1 - frac * (vx1 - vx0) } else { vx0 + frac * (vx1 - vx0) };
                    let j = norm_xe.partition_point(|&e| e <= nc).saturating_sub(1).min(max_ix);
                    valid_ix[j]
                })
                .collect();
            let iy_map: Vec<usize> = (0..img_h)
                .map(|py_i| {
                    let frac = (py_i as f64 + 0.5) / (img_h as f64);
                    let nc = if y_rev { vy0 + frac * (vy1 - vy0) } else { vy1 - frac * (vy1 - vy0) };
                    let j = norm_ye.partition_point(|&e| e <= nc).saturating_sub(1).min(max_iy);
                    valid_iy[j]
                })
                .collect();

            rgba.par_chunks_mut(stride).enumerate().for_each(|(py_i, row)| {
                let row_off = iy_map[py_i] * nx;
                for (px_i, &gx) in ix_map.iter().enumerate() {
                    let zv = get_le_f64(z_bytes, row_off + gx);
                    let off = px_i * 4;
                    if !zv.is_finite() || (norm_mode == 1 && zv <= 0.0) {
                        row[off..off + 4].copy_from_slice(&[0, 0, 0, 0]);
                    } else {
                        let t = map_value_to_t(zv, vmin, vmax, norm_mode).clamp(0.0, 1.0);
                        let li = ((t * 255.0).round() as usize).min(255) * 4;
                        row[off] = lut_rgba[li];
                        row[off + 1] = lut_rgba[li + 1];
                        row[off + 2] = lut_rgba[li + 2];
                        row[off + 3] = a_byte;
                    }
                }
            });
        }

        write_rgba_png_fast(&out_path, img_w, img_h, &rgba)?;
        let x_mm = (if x_rev { 1.0 - vx1 } else { vx0 }) * pw_mm;
        let y_mm = (if y_rev { vy0 } else { 1.0 - vy1 }) * ph_mm;
        Ok(Some((x_mm, y_mm, vis_w_mm, vis_h_mm)))
    });

    res.map_err(PyValueError::new_err)
}

/// 等高線塗り分け (contourfill) の高速並列レンダラ。z_flat は LE f64 bytes。
#[pyfunction]
#[pyo3(signature = (
    xs, ys, z_flat, nx, ny, levels, band_rgba,
    x_lo, x_hi, y_lo, y_hi, out_w_px, out_h_px, out_path,
    x_scale="linear", y_scale="linear", reverse_x=false, reverse_y=false,
    has_lo=true, has_hi=true
))]
#[allow(clippy::too_many_arguments)]
fn render_contourfill_png_rs(
    py: Python<'_>,
    xs: Vec<f64>,
    ys: Vec<f64>,
    z_flat: &Bound<'_, PyBytes>,
    nx: usize,
    ny: usize,
    levels: Vec<f64>,
    band_rgba: Vec<u8>,
    x_lo: f64,
    x_hi: f64,
    y_lo: f64,
    y_hi: f64,
    out_w_px: usize,
    out_h_px: usize,
    out_path: String,
    x_scale: &str,
    y_scale: &str,
    reverse_x: bool,
    reverse_y: bool,
    has_lo: bool,
    has_hi: bool,
) -> PyResult<bool> {
    let z_bytes: &[u8] = z_flat.as_bytes();
    if nx < 2 || ny < 2 || xs.len() != nx || ys.len() != ny || nx.checked_mul(ny).and_then(|v| v.checked_mul(8)) != Some(z_bytes.len()) {
        return Err(PyValueError::new_err("xs / ys / z_flat の形状が nx, ny と一致しません。"));
    }
    let k = levels.len();
    if k == 0 || out_w_px < 1 || out_h_px < 1 || band_rgba.len() % 4 != 0 || band_rgba.is_empty() {
        return Ok(false);
    }
    let x_is_log = x_scale == "log";
    let y_is_log = y_scale == "log";

    let res = py.allow_threads(move || -> Result<bool, String> {
        let inv_scale = |u: f64, lo: f64, hi: f64, is_log: bool| -> f64 {
            if is_log {
                let t0 = lo.log10();
                let t1 = hi.log10();
                10.0_f64.powf(t0 + u * (t1 - t0))
            } else {
                lo + u * (hi - lo)
            }
        };

        let x_samples: Vec<f64> = (0..out_w_px)
            .map(|px| {
                let u_raw = (px as f64 + 0.5) / (out_w_px as f64);
                let u = if reverse_x { 1.0 - u_raw } else { u_raw };
                inv_scale(u, x_lo, x_hi, x_is_log)
            })
            .collect();
        let y_samples: Vec<f64> = (0..out_h_px)
            .map(|py_i| {
                let v_raw = (py_i as f64 + 0.5) / (out_h_px as f64);
                let v = if reverse_y { v_raw } else { 1.0 - v_raw };
                inv_scale(v, y_lo, y_hi, y_is_log)
            })
            .collect();

        let n_bands = band_rgba.len() / 4;
        let x0_b = xs[0];
        let xn_b = xs[nx - 1];
        let y0_b = ys[0];
        let yn_b = ys[ny - 1];

        let mut rgba = vec![0u8; out_w_px * out_h_px * 4];
        let stride = out_w_px * 4;
        rgba.par_chunks_mut(stride).enumerate().for_each(|(py_i, row)| {
            let yv = y_samples[py_i];
            if yv < y0_b || yv > yn_b {
                return;
            }
            let iy = ys.partition_point(|&y| y <= yv).saturating_sub(1).min(ny - 2);
            let ty = (yv - ys[iy]) / (ys[iy + 1] - ys[iy]).max(1e-15);
            let r0 = iy * nx;
            let r1 = (iy + 1) * nx;

            for (px_i, &xv) in x_samples.iter().enumerate() {
                if xv < x0_b || xv > xn_b {
                    continue;
                }
                let ix = xs.partition_point(|&x| x <= xv).saturating_sub(1).min(nx - 2);
                let z00 = get_le_f64(z_bytes, r0 + ix);
                let z10 = get_le_f64(z_bytes, r0 + ix + 1);
                let z01 = get_le_f64(z_bytes, r1 + ix);
                let z11 = get_le_f64(z_bytes, r1 + ix + 1);
                if !(z00.is_finite() && z10.is_finite() && z01.is_finite() && z11.is_finite()) {
                    continue;
                }
                let tx = (xv - xs[ix]) / (xs[ix + 1] - xs[ix]).max(1e-15);
                let top = z00 + tx * (z10 - z00);
                let bot = z01 + tx * (z11 - z01);
                let zv = top + ty * (bot - top);
                if !zv.is_finite() {
                    continue;
                }
                let off = px_i * 4;
                let band_idx_opt = if k == 1 {
                    if zv < levels[0] {
                        if has_lo { Some(0usize) } else { None }
                    } else if has_hi {
                        Some(1usize)
                    } else {
                        None
                    }
                } else {
                    let idx = levels.partition_point(|&lv| lv <= zv);
                    if idx == 0 {
                        if has_lo { Some(0usize) } else { None }
                    } else if idx >= k {
                        if has_hi { Some(n_bands - 1) } else { None }
                    } else {
                        Some((idx - 1) + if has_lo { 1 } else { 0 })
                    }
                };
                if let Some(bi) = band_idx_opt {
                    let bo = bi.min(n_bands - 1) * 4;
                    row[off..off + 4].copy_from_slice(&band_rgba[bo..bo + 4]);
                }
            }
        });

        write_rgba_png_fast(&out_path, out_w_px, out_h_px, &rgba)?;
        Ok(true)
    });

    res.map_err(PyValueError::new_err)
}

fn marching_squares_bytes_level(
    xs: &[f64],
    ys: &[f64],
    z_bytes: &[u8],
    nx: usize,
    ny: usize,
    level: f64,
) -> Vec<((f64, f64), (f64, f64))> {
    let row_segs: Vec<Vec<((f64, f64), (f64, f64))>> = (0..ny - 1)
        .into_par_iter()
        .map(|j| {
            let mut local = Vec::new();
            let y0 = ys[j];
            let y1 = ys[j + 1];
            let r0 = j * nx;
            let r1 = (j + 1) * nx;
            for i in 0..nx - 1 {
                let z0 = get_le_f64(z_bytes, r0 + i);
                let z1 = get_le_f64(z_bytes, r0 + i + 1);
                let z2 = get_le_f64(z_bytes, r1 + i + 1);
                let z3 = get_le_f64(z_bytes, r1 + i);
                if !(z0.is_finite() && z1.is_finite() && z2.is_finite() && z3.is_finite()) {
                    continue;
                }
                let code = (if z0 >= level { 1u8 } else { 0 })
                    | (if z1 >= level { 2u8 } else { 0 })
                    | (if z2 >= level { 4u8 } else { 0 })
                    | (if z3 >= level { 8u8 } else { 0 });
                if code == 0 || code == 15 {
                    continue;
                }
                let mut pbuf = [(0u8, 0u8); 2];
                let npairs = match code {
                    1 => { pbuf[0] = (3, 0); 1 }
                    2 => { pbuf[0] = (0, 1); 1 }
                    3 => { pbuf[0] = (3, 1); 1 }
                    4 => { pbuf[0] = (1, 2); 1 }
                    5 => {
                        let disc = (z0 - level) * (z2 - level) - (z1 - level) * (z3 - level);
                        if disc >= 0.0 {
                            pbuf = [(0, 1), (2, 3)];
                        } else {
                            pbuf = [(3, 0), (1, 2)];
                        }
                        2
                    }
                    6 => { pbuf[0] = (0, 2); 1 }
                    7 => { pbuf[0] = (3, 2); 1 }
                    8 => { pbuf[0] = (2, 3); 1 }
                    9 => { pbuf[0] = (2, 0); 1 }
                    10 => {
                        let disc = (z1 - level) * (z3 - level) - (z0 - level) * (z2 - level);
                        if disc >= 0.0 {
                            pbuf = [(3, 0), (1, 2)];
                        } else {
                            pbuf = [(0, 1), (2, 3)];
                        }
                        2
                    }
                    11 => { pbuf[0] = (2, 1); 1 }
                    12 => { pbuf[0] = (1, 3); 1 }
                    13 => { pbuf[0] = (1, 0); 1 }
                    14 => { pbuf[0] = (0, 3); 1 }
                    _ => 0,
                };
                let x0 = xs[i];
                let x1 = xs[i + 1];
                for &(ea, eb) in &pbuf[..npairs] {
                    let pa = interp_edge(ea, level, x0, x1, y0, y1, z0, z1, z2, z3);
                    let pb = interp_edge(eb, level, x0, x1, y0, y1, z0, z1, z2, z3);
                    if (pa.0 - pb.0).abs() + (pa.1 - pb.1).abs() > 1e-13 {
                        local.push((pa, pb));
                    }
                }
            }
            local
        })
        .collect();
    let total: usize = row_segs.iter().map(|v| v.len()).sum();
    let mut segs = Vec::with_capacity(total);
    for rs in row_segs {
        segs.extend(rs);
    }
    segs
}

fn chain_segments_rs(
    segs: &[((f64, f64), (f64, f64))],
    x_ref: f64,
    y_ref: f64,
    tol_x: f64,
    tol_y: f64,
) -> Vec<(Vec<(f64, f64)>, bool)> {
    if segs.is_empty() {
        return Vec::new();
    }
    let q = |pt: (f64, f64)| -> (i64, i64) {
        (
            ((pt.0 - x_ref) / tol_x).round() as i64,
            ((pt.1 - y_ref) / tol_y).round() as i64,
        )
    };
    let mut adj: HashMap<(i64, i64), Vec<(usize, u8)>> = HashMap::with_capacity(segs.len() * 2);
    let mut keys: Vec<((i64, i64), (i64, i64))> = Vec::with_capacity(segs.len());
    for (idx, &(pa, pb)) in segs.iter().enumerate() {
        let ka = q(pa);
        let kb = q(pb);
        keys.push((ka, kb));
        adj.entry(ka).or_default().push((idx, 0));
        adj.entry(kb).or_default().push((idx, 1));
    }

    let mut used = vec![false; segs.len()];
    let mut chains: Vec<(Vec<(f64, f64)>, bool)> = Vec::new();

    let trace = |start_key: (i64, i64),
                 first_seg: usize,
                 first_end: u8,
                 used: &mut [bool],
                 chains: &mut Vec<(Vec<(f64, f64)>, bool)>| {
        used[first_seg] = true;
        let (pa, pb) = segs[first_seg];
        let mut pts = if first_end == 0 {
            vec![pa, pb]
        } else {
            vec![pb, pa]
        };
        let mut cur_k = if first_end == 0 {
            keys[first_seg].1
        } else {
            keys[first_seg].0
        };
        loop {
            let mut nxt: Option<(usize, u8)> = None;
            if let Some(lst) = adj.get(&cur_k) {
                for &(s_id, end_id) in lst {
                    if !used[s_id] {
                        nxt = Some((s_id, end_id));
                        break;
                    }
                }
            }
            let Some((s_id, end_id)) = nxt else {
                break;
            };
            used[s_id] = true;
            let (sa, sb) = segs[s_id];
            pts.push(if end_id == 0 { sb } else { sa });
            cur_k = if end_id == 0 { keys[s_id].1 } else { keys[s_id].0 };
            if cur_k == start_key {
                chains.push((pts, true));
                return;
            }
        }
        chains.push((pts, cur_k == start_key));
    };

    // Open contours first (degree == 1)
    for (&k, lst) in &adj {
        if lst.len() == 1 {
            let (s_id, end_id) = lst[0];
            if !used[s_id] {
                trace(k, s_id, end_id, &mut used, &mut chains);
            }
        }
    }
    // Remaining closed loops
    for s_id in 0..segs.len() {
        if !used[s_id] {
            trace(keys[s_id].0, s_id, 0, &mut used, &mut chains);
        }
    }
    chains
}

/// 1024x1024+ 等高線向け：z_flat (LE f64 bytes) から marching squares + ポリライン連結を一括実行する。
#[pyfunction]
fn compute_contour_lines_rs(
    py: Python<'_>,
    xs: Vec<f64>,
    ys: Vec<f64>,
    z_flat: &Bound<'_, PyBytes>,
    nx: usize,
    ny: usize,
    levels: Vec<f64>,
) -> PyResult<Vec<(f64, Vec<(f64, f64)>, bool)>> {
    let z_bytes: &[u8] = z_flat.as_bytes();
    if nx < 2 || ny < 2 || xs.len() != nx || ys.len() != ny || nx.checked_mul(ny).and_then(|v| v.checked_mul(8)) != Some(z_bytes.len()) {
        return Err(PyValueError::new_err("xs / ys / z_flat の形状が nx, ny と一致しません。"));
    }
    let out = py.allow_threads(move || {
        let dx_min = xs.windows(2).map(|w| w[1] - w[0]).fold(f64::INFINITY, f64::min);
        let dy_min = ys.windows(2).map(|w| w[1] - w[0]).fold(f64::INFINITY, f64::min);
        let tol_x = (dx_min * 1e-6).max(1e-11);
        let tol_y = (dy_min * 1e-6).max(1e-11);
        let x_ref = xs[0];
        let y_ref = ys[0];

        let mut all_polys: Vec<(f64, Vec<(f64, f64)>, bool)> = Vec::new();
        let level_segs: Vec<(f64, Vec<((f64, f64), (f64, f64))>)> = levels
            .iter()
            .map(|&lv| (lv, marching_squares_bytes_level(&xs, &ys, z_bytes, nx, ny, lv)))
            .collect();
        let chained_per_lv: Vec<(f64, Vec<(Vec<(f64, f64)>, bool)>)> = level_segs
            .into_par_iter()
            .map(|(lv, segs)| (lv, chain_segments_rs(&segs, x_ref, y_ref, tol_x, tol_y)))
            .collect();
        for (lv, chains) in chained_per_lv {
            for (pts, closed) in chains {
                all_polys.push((lv, pts, closed));
            }
        }
        all_polys
    });
    Ok(out)
}


#[pymodule]
fn _felplot_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(load_series_xy_affine, m)?)?;
    m.add_function(wrap_pyfunction!(build_line_path_d_rs, m)?)?;
    m.add_function(wrap_pyfunction!(render_binary_grid_png_rs, m)?)?;
    m.add_function(wrap_pyfunction!(marching_squares_segments_rs, m)?)?;
    m.add_function(wrap_pyfunction!(load_matrix_csv_rs, m)?)?;
    m.add_function(wrap_pyfunction!(load_xyz_text_rs, m)?)?;
    m.add_function(wrap_pyfunction!(load_binary_grid_rs, m)?)?;
    m.add_function(wrap_pyfunction!(render_grid_png_rs, m)?)?;
    m.add_function(wrap_pyfunction!(render_contourfill_png_rs, m)?)?;
    m.add_function(wrap_pyfunction!(compute_contour_lines_rs, m)?)?;
    Ok(())
}
