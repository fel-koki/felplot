from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .axes import format_axis_label
from .linter import LintMessage, estimate_text_width_mm
from .math_tex import convert_text_with_math
from .render import _convert_pdf_to_eps, _query_typst_fonts, _resolve_fill_rgba, build_figure
from .theme import select_fonts

_PT_TO_MM = 25.4 / 72.0

_MULTIPLOT_TYP_TEMPLATE = r"""
#let payload = json("multiplot.json")
#let t = payload.theme

#let w = payload.width_mm * 1mm
#let h = payload.height_mm * 1mm

#set page(width: w, height: h, margin: 0pt)
#set text(font: t.body_fonts, size: t.font_size_pt * 1pt, weight: t.at("font_weight", default: "regular"), fill: rgb(t.frame_color))
#show math.equation: set text(font: t.math_fonts)

#let draw-seg(x1, y1, x2, y2, st) = {
  let ox = calc.min(x1, x2)
  let oy = calc.min(y1, y2)
  place(top + left, dx: ox * 1mm, dy: oy * 1mm, line(start: ((x1 - ox) * 1mm, (y1 - oy) * 1mm), end: ((x2 - ox) * 1mm, (y2 - oy) * 1mm), stroke: st))
}

#let draw-dot(cx, cy, dr, col) = {
  place(top + left, dx: (cx - dr) * 1mm, dy: (cy - dr) * 1mm, circle(radius: dr * 1mm, fill: col, stroke: none))
}

#let draw-marker(cx, cy, r, kind, col, st_pt) = {
  let open-stroke = (paint: col, thickness: st_pt * 1pt)
  if kind == "circle" {
    place(top + left, dx: (cx - r) * 1mm, dy: (cy - r) * 1mm, circle(radius: r * 1mm, fill: col, stroke: none))
  } else if kind == "circle-open" or kind == "circle-dot" or kind == "circle-plus" {
    place(top + left, dx: (cx - r) * 1mm, dy: (cy - r) * 1mm, circle(radius: r * 1mm, fill: none, stroke: open-stroke))
    if kind == "circle-dot" {
      draw-dot(cx, cy, 0.28 * r, col)
    } else if kind == "circle-plus" {
      let pst = (paint: col, thickness: (st_pt * 0.85) * 1pt, cap: "butt")
      place(top + left, dx: (cx - r) * 1mm, dy: cy * 1mm, line(start: (0mm, 0mm), end: (2 * r * 1mm, 0mm), stroke: pst))
      place(top + left, dx: cx * 1mm, dy: (cy - r) * 1mm, line(start: (0mm, 0mm), end: (0mm, 2 * r * 1mm), stroke: pst))
    }
  } else if kind == "square" or kind == "square-open" or kind == "square-dot" {
    let s = 0.88 * r
    let fc = if kind == "square" { col } else { none }
    let sc = if kind == "square" { none } else { open-stroke }
    place(top + left, dx: (cx - s) * 1mm, dy: (cy - s) * 1mm, rect(width: 2 * s * 1mm, height: 2 * s * 1mm, fill: fc, stroke: sc))
    if kind == "square-dot" {
      draw-dot(cx, cy, 0.28 * r, col)
    }
  } else if kind == "triangle" or kind == "triangle-open" or kind == "triangle-dot" {
    let fc = if kind == "triangle" { col } else { none }
    let sc = if kind == "triangle" { none } else { open-stroke }
    let verts = ((1.02 * r * 1mm, 0mm), (0mm, 1.77 * r * 1mm), (2.04 * r * 1mm, 1.77 * r * 1mm))
    place(top + left, dx: (cx - 1.02 * r) * 1mm, dy: (cy - 1.18 * r) * 1mm, polygon(fill: fc, stroke: sc, ..verts))
    if kind == "triangle-dot" {
      draw-dot(cx, cy, 0.23 * r, col)
    }
  } else if kind == "triangle-down" or kind == "triangle-down-open" or kind == "triangle-down-dot" {
    let fc = if kind == "triangle-down" { col } else { none }
    let sc = if kind == "triangle-down" { none } else { open-stroke }
    let verts = ((0mm, 0mm), (2.04 * r * 1mm, 0mm), (1.02 * r * 1mm, 1.77 * r * 1mm))
    place(top + left, dx: (cx - 1.02 * r) * 1mm, dy: (cy - 0.59 * r) * 1mm, polygon(fill: fc, stroke: sc, ..verts))
    if kind == "triangle-down-dot" {
      draw-dot(cx, cy, 0.23 * r, col)
    }
  } else if kind == "diamond" or kind == "diamond-open" or kind == "diamond-dot" {
    let s = 1.18 * r
    let fc = if kind == "diamond" { col } else { none }
    let sc = if kind == "diamond" { none } else { open-stroke }
    let verts = ((s * 1mm, 0mm), (2 * s * 1mm, s * 1mm), (s * 1mm, 2 * s * 1mm), (0mm, s * 1mm))
    place(top + left, dx: (cx - s) * 1mm, dy: (cy - s) * 1mm, polygon(fill: fc, stroke: sc, ..verts))
    if kind == "diamond-dot" {
      draw-dot(cx, cy, 0.28 * r, col)
    }
  } else if kind == "plus" {
    let st = (paint: col, thickness: st_pt * 1pt, cap: "round")
    place(top + left, dx: (cx - r) * 1mm, dy: cy * 1mm, line(start: (0mm, 0mm), end: (2 * r * 1mm, 0mm), stroke: st))
    place(top + left, dx: cx * 1mm, dy: (cy - r) * 1mm, line(start: (0mm, 0mm), end: (0mm, 2 * r * 1mm), stroke: st))
  } else if kind == "cross" {
    let s = 0.85 * r
    let st = (paint: col, thickness: st_pt * 1pt, cap: "round")
    place(top + left, dx: (cx - s) * 1mm, dy: (cy - s) * 1mm, line(start: (0mm, 0mm), end: (2 * s * 1mm, 2 * s * 1mm), stroke: st))
    place(top + left, dx: (cx - s) * 1mm, dy: (cy - s) * 1mm, line(start: (0mm, 2 * s * 1mm), end: (2 * s * 1mm, 0mm), stroke: st))
  }
}

#let draw-legend-box(lg, lsize-pt) = {
  let cells = ()
  let cols-spec = ()
  let aligns-spec = ()
  let lbl-al = if lg.label_align == "right" { right + horizon } else { left + horizon }
  for _ in range(lg.columns) {
    cols-spec.push(auto)
    cols-spec.push(auto)
    if lg.label_side == "left" {
      aligns-spec.push(lbl-al)
      aligns-spec.push(left + horizon)
    } else {
      aligns-spec.push(left + horizon)
      aligns-spec.push(lbl-al)
    }
  }
  let idx = 0
  for item in lg.items {
    let is-last-col = (calc.rem(idx, lg.columns) == lg.columns - 1)
    let item-kind = item.at("kind", default: "line")
    let sample = box(width: lg.sample_w_mm * 1mm, height: lg.sample_h_mm * 1mm, {
      if item-kind == "box" {
        let bx-y = item.box_y_mm * 1mm
        let bx-h = item.box_h_mm * 1mm
        place(top + left, dx: 0mm, dy: bx-y, rect(width: lg.sample_w_mm * 1mm, height: bx-h, fill: rgb(item.fill_rgba), stroke: none))
        let hs = item.at("hatch_segments", default: ())
        if hs.len() > 0 {
          let hst = (paint: rgb(item.border_color), thickness: 0.4pt, cap: "butt")
          for seg in hs { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), hst) }
        }
        if item.has_border {
          let bst = (paint: rgb(item.border_color), thickness: calc.min(item.line_width_pt, 0.9) * 1pt)
          place(top + left, dx: 0mm, dy: bx-y, rect(width: lg.sample_w_mm * 1mm, height: bx-h, fill: none, stroke: bst))
        }
      } else {
        let col = rgb(item.color)
        if item.segments.len() > 0 {
          let lst = (paint: col, thickness: item.line_width_pt * 1pt, cap: item.line_cap)
          for seg in item.segments { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), lst) }
        }
        for d in item.dots { draw-dot(d.at(0), d.at(1), d.at(2), col) }
        if item.marker_kind != "" { draw-marker(lg.sample_w_mm / 2.0, lg.sample_h_mm / 2.0, item.marker_r_mm, item.marker_kind, col, item.marker_stroke_pt) }
      }
    })
    let lbl = text(size: lsize-pt * 1pt, eval(item.label, mode: "markup"))
    if lg.label_side == "left" {
      cells.push(pad(right: lg.label_gap_mm * 1mm, lbl))
      cells.push(if is-last-col { sample } else { pad(right: lg.col_gutter_mm * 1mm, sample) })
    } else {
      cells.push(pad(right: lg.label_gap_mm * 1mm, sample))
      cells.push(if is-last-col { lbl } else { pad(right: lg.col_gutter_mm * 1mm, lbl) })
    }
    idx += 1
  }
  rect(
    fill: rgb(lg.at("fill_rgba", default: "#FFFFFFEA")),
    stroke: if lg.frame { (paint: rgb(t.frame_color), thickness: 0.45pt) } else { none },
    inset: lg.inset_mm * 1mm,
    grid(columns: cols-spec, column-gutter: 0pt, row-gutter: lg.row_gutter_mm * 1mm, align: aligns-spec, ..cells),
  )
}

// 1. 全体タイトル
#if payload.title != "" {
  let t-al = if t.title_align == "left" { left } else if t.title_align == "right" { right } else { center }
  place(
    top + left,
    dx: payload.grid_x_mm * 1mm,
    dy: payload.pad_mm * 1mm,
    box(
      width: payload.grid_w_mm * 1mm,
      height: payload.title_band_mm * 1mm,
      align(t-al + top, text(size: t.title_size_pt * 1pt, number-type: "lining", number-width: "tabular", eval(payload.title, mode: "markup"))),
    ),
  )
}

// 2. パネル画像
#for p in payload.panels {
  place(
    top + left,
    dx: p.x_mm * 1mm,
    dy: p.y_mm * 1mm,
    image(p.path, width: p.w_mm * 1mm, height: p.h_mm * 1mm, fit: "stretch"),
  )
}

// 3. パネルラベル ((a), (b), ...)
#for lb in payload.labels {
  let inner = text(
    size: lb.size_pt * 1pt,
    weight: if lb.bold { "bold" } else { t.at("font_weight", default: "regular") },
    fill: rgb(t.frame_color),
    eval(lb.text, mode: "markup"),
  )
  let body = if lb.bg != "" {
    box(fill: rgb(lb.bg), inset: 0.45mm, radius: 0.3mm, inner)
  } else {
    box(inner)
  }
  context {
    let sz = measure(body)
    let dx-off = if lb.align == "right" { -sz.width } else if lb.align == "center" { -sz.width / 2.0 } else { 0pt }
    place(top + left, dx: lb.x_mm * 1mm + dx-off, dy: lb.y_mm * 1mm, body)
  }
}

// 4. 共通 x / y ラベル
#if payload.shared_xlabel != "" {
  place(
    top + left,
    dx: payload.grid_x_mm * 1mm,
    dy: payload.shared_xlabel_y_mm * 1mm,
    box(width: payload.grid_w_mm * 1mm, height: payload.shared_xlabel_h_mm * 1mm, align(center + top, eval(payload.shared_xlabel, mode: "markup"))),
  )
}
#if payload.shared_ylabel != "" {
  place(
    top + left,
    dx: payload.shared_ylabel_x_mm * 1mm,
    dy: payload.grid_y_mm * 1mm,
    box(
      width: payload.shared_ylabel_w_mm * 1mm,
      height: payload.grid_h_mm * 1mm,
      align(center + horizon, rotate(-90deg, reflow: false, box(width: payload.grid_h_mm * 1mm, align(center, eval(payload.shared_ylabel, mode: "markup"))))),
    ),
  )
}

// 5. 共通凡例
#if payload.shared_legend != none {
  let sl = payload.shared_legend
  let lbox = draw-legend-box(sl.legend, sl.size_pt)
  let v-al = if sl.pos == "left" or sl.pos == "right" { horizon } else { horizon }
  let h-al = center
  place(
    top + left,
    dx: sl.x_mm * 1mm,
    dy: sl.y_mm * 1mm,
    box(width: sl.w_mm * 1mm, height: sl.h_mm * 1mm, align(h-al + v-al, lbox)),
  )
}
"""


def _alpha_token(idx: int, upper: bool = False) -> str:
    base = ord("A") if upper else ord("a")
    s = ""
    n = idx
    while True:
        s = chr(base + (n % 26)) + s
        n = n // 26 - 1
        if n < 0:
            break
    return s


def _resolve_panel_label(
    order_idx: int,
    labels_spec: Any,
    override: Optional[str],
    math_mode: str,
) -> str:
    if override is not None:
        return convert_text_with_math(override, math_mode=math_mode) if override.strip() else ""
    if labels_spec is None or labels_spec is False or labels_spec == "none":
        return ""
    if isinstance(labels_spec, list):
        raw = str(labels_spec[order_idx]) if order_idx < len(labels_spec) else ""
        return convert_text_with_math(raw, math_mode=math_mode) if raw.strip() else ""
    mode = str(labels_spec).strip().lower()
    if mode in ("auto", "paren-lower"):
        return f"({_alpha_token(order_idx, upper=False)})"
    if mode == "paren-upper":
        return f"({_alpha_token(order_idx, upper=True)})"
    if mode in ("alpha", "lower"):
        return _alpha_token(order_idx, upper=False)
    if mode in ("alpha-upper", "upper"):
        return _alpha_token(order_idx, upper=True)
    return ""


def _assign_panel_cells(
    panels: List[Dict[str, Any]],
    rows: int,
    cols: int,
) -> List[Tuple[int, int, int, int]]:
    occupied = [[False] * cols for _ in range(rows)]
    placed: List[Optional[Tuple[int, int, int, int]]] = [None] * len(panels)

    def _mark(r0: int, c0: int, rs: int, cs: int, p_name: str) -> None:
        if r0 < 0 or c0 < 0 or r0 + rs > rows or c0 + cs > cols:
            raise SystemExit(
                f"エラー: panel '{p_name}' の配置（row={r0 + 1}, col={c0 + 1}, rowspan={rs}, colspan={cs}）が"
                f" layout（{rows}×{cols}）の範囲外です。"
            )
        for rr in range(r0, r0 + rs):
            for cc in range(c0, c0 + cs):
                if occupied[rr][cc]:
                    raise SystemExit(
                        f"エラー: panel '{p_name}' の配置が他パネルと重複しています（row={rr + 1}, col={cc + 1}）。"
                    )
        for rr in range(r0, r0 + rs):
            for cc in range(c0, c0 + cs):
                occupied[rr][cc] = True

    def _is_free(r0: int, c0: int, rs: int, cs: int) -> bool:
        for rr in range(r0, r0 + rs):
            for cc in range(c0, c0 + cs):
                if occupied[rr][cc]:
                    return False
        return True

    # 明示指定（row / col）を先に確定
    for i, p in enumerate(panels):
        if p.get("row") is None and p.get("col") is None:
            continue
        rs = int(p.get("rowspan", 1))
        cs = int(p.get("colspan", 1))
        if p.get("row") is not None and p.get("col") is not None:
            r0 = int(p["row"]) - 1
            c0 = int(p["col"]) - 1
            _mark(r0, c0, rs, cs, p["name"])
            placed[i] = (r0, c0, rs, cs)
        elif p.get("row") is not None:
            r0 = int(p["row"]) - 1
            found: Optional[int] = None
            for c0 in range(0, cols - cs + 1):
                if r0 + rs <= rows and _is_free(r0, c0, rs, cs):
                    found = c0
                    break
            if found is None:
                raise SystemExit(f"エラー: panel '{p['name']}' を row={r0 + 1} に配置できる空きがありません。")
            _mark(r0, found, rs, cs, p["name"])
            placed[i] = (r0, found, rs, cs)
        else:
            c0 = int(p["col"]) - 1
            found_r: Optional[int] = None
            for r0 in range(0, rows - rs + 1):
                if c0 + cs <= cols and _is_free(r0, c0, rs, cs):
                    found_r = r0
                    break
            if found_r is None:
                raise SystemExit(f"エラー: panel '{p['name']}' を col={c0 + 1} に配置できる空きがありません。")
            _mark(found_r, c0, rs, cs, p["name"])
            placed[i] = (found_r, c0, rs, cs)

    # 残りを左上から自動配置
    for i, p in enumerate(panels):
        if placed[i] is not None:
            continue
        rs = int(p.get("rowspan", 1))
        cs = int(p.get("colspan", 1))
        found_pos: Optional[Tuple[int, int]] = None
        for r0 in range(0, rows - rs + 1):
            for c0 in range(0, cols - cs + 1):
                if _is_free(r0, c0, rs, cs):
                    found_pos = (r0, c0)
                    break
            if found_pos is not None:
                break
        if found_pos is None:
            raise SystemExit(
                f"エラー: panel '{p['name']}'（rowspan={rs}, colspan={cs}）を layout（{rows}×{cols}）に配置できません。"
                " [layout] の rows または cols を増やしてください。"
            )
        _mark(found_pos[0], found_pos[1], rs, cs, p["name"])
        placed[i] = (found_pos[0], found_pos[1], rs, cs)

    return [pos for pos in placed if pos is not None]


def _has_occupied_below(r0: int, c0: int, rs: int, cs: int, cells: List[Tuple[int, int, int, int]], rows: int) -> bool:
    if r0 + rs >= rows:
        return False
    target_r = r0 + rs
    for pr, pc, prs, pcs in cells:
        if pr <= target_r < pr + prs and not (pc + pcs <= c0 or pc >= c0 + cs):
            return True
    return False


def _has_occupied_left(r0: int, c0: int, rs: int, cs: int, cells: List[Tuple[int, int, int, int]]) -> bool:
    if c0 <= 0:
        return False
    target_c = c0 - 1
    for pr, pc, prs, pcs in cells:
        if pc <= target_c < pc + pcs and not (pr + prs <= r0 or pr >= r0 + rs):
            return True
    return False


def _estimate_shared_legend(
    items: List[Dict[str, Any]],
    theme: Dict[str, Any],
    layout: Dict[str, Any],
    pos: str,
    cols: int,
) -> Tuple[Dict[str, Any], float, float]:
    lsize_pt = float(theme["legend_size_pt"])
    l_mm = lsize_pt * _PT_TO_MM
    n_items = len(items)
    if layout.get("legend_columns") is not None:
        n_cols = max(1, min(int(layout["legend_columns"]), n_items))
    elif pos in ("top", "bottom"):
        n_cols = max(1, min(n_items, max(cols, 2)))
    else:
        n_cols = 1
    n_rows = math.ceil(n_items / n_cols)

    sample_w = max(5.2, l_mm * 2.1)
    sample_h = max(2.8, l_mm * 1.15)
    row_h = max(sample_h, l_mm * 1.55)
    row_gutter = max(0.8, l_mm * 0.42)
    col_gutter = max(2.8, l_mm * 1.1)
    label_gap = max(1.4, l_mm * 0.55)
    inset = max(1.4, l_mm * 0.55)

    col_ws: List[float] = []
    for c in range(n_cols):
        col_items = [items[i] for i in range(n_items) if i % n_cols == c]
        max_lw = max((estimate_text_width_mm(it["label"], lsize_pt) for it in col_items), default=6.0)
        col_ws.append(max_lw + label_gap + sample_w)

    box_w = 2.0 * inset + sum(col_ws) + max(0, n_cols - 1) * col_gutter + 1.0
    box_h = 2.0 * inset + n_rows * row_h + max(0, n_rows - 1) * row_gutter + 0.6

    leg_payload = {
        "enabled": True,
        "label_side": str(layout.get("legend_label_side", "left")),
        "label_align": str(layout.get("legend_label_align", "left")),
        "frame": bool(layout.get("legend_frame", True)),
        "fill_rgba": _resolve_fill_rgba(
            str(layout.get("legend_fill", "#FFFFFF")),
            layout.get("legend_fill_alpha"),
            fallback_alpha=234.0 / 255.0,
        ),
        "columns": n_cols,
        "inset_mm": round(inset, 3),
        "label_gap_mm": round(label_gap, 3),
        "sample_w_mm": round(sample_w, 3),
        "sample_h_mm": round(sample_h, 3),
        "row_gutter_mm": round(row_gutter, 3),
        "col_gutter_mm": round(col_gutter, 3),
        "items": items,
    }
    return leg_payload, box_w, box_h


def _build_panel_svg(
    pcfg: Dict[str, Any],
    out_svg: Path,
    fonts_set: Optional[Set[str]],
    do_lint: bool,
) -> Tuple[Dict[str, Any], List[LintMessage]]:
    run_cfg = copy.deepcopy(pcfg)
    run_cfg["outputs"] = [out_svg]
    run_cfg["output"] = out_svg
    info: Dict[str, Any] = {}
    _, msgs = build_figure(run_cfg, available_fonts=fonts_set, quiet=True, out_info=info, run_lint=do_lint)
    return info, msgs


def _fallback_margins(info: Dict[str, Any]) -> Dict[str, float]:
    if "ml_mm" in info:
        return {
            "ml": float(info["ml_mm"]),
            "mr": float(info["mr_mm"]),
            "mt": float(info["mt_mm"]),
            "mb": float(info["mb_mm"]),
        }
    dw = max(0.0, float(info["width_mm"]) - float(info["pw_mm"]))
    dh = max(0.0, float(info["height_mm"]) - float(info["ph_mm"]))
    return {"ml": dw * 0.72, "mr": dw * 0.28, "mt": dh * 0.25, "mb": dh * 0.75}


def build_multiplot(
    cfg: Dict[str, Any],
    available_fonts: Optional[Set[str]] = None,
    quiet: bool = False,
    run_lint: Optional[bool] = None,
) -> Tuple[List[Path], List[LintMessage]]:
    if shutil.which("typst") is None:
        raise SystemExit("エラー: typst コマンドが見つかりません。PATHを確認してください。")

    layout = dict(cfg["layout"])
    panels_meta: List[Dict[str, Any]] = list(cfg["panels"])
    if not panels_meta:
        raise SystemExit("エラー: [[panel]] が 1 つも定義されていません。")

    rows = int(layout["rows"])
    cols = int(layout["cols"])
    cells = _assign_panel_cells(panels_meta, rows, cols)
    n_panels = len(panels_meta)

    theme = dict(cfg["theme"])
    math_mode = str(theme.get("math_mode", "latex"))
    do_lint = bool(cfg.get("lint", False)) if run_lint is None else bool(run_lint)
    fonts_set = available_fonts if available_fonts is not None else _query_typst_fonts()
    body_fonts, math_fonts, font_note = select_fonts(theme, fonts_set)
    theme["body_fonts"] = body_fonts
    theme["math_fonts"] = math_fonts

    all_lint: List[LintMessage] = []
    if font_note:
        all_lint.append(LintMessage("INFO", "MATH", font_note))

    total_w = float(theme["width_mm"])
    pad = float(layout.get("pad_mm", 1.0))
    col_gap = float(layout.get("col_gap_mm", 4.0))
    row_gap = float(layout.get("row_gap_mm", 4.0))
    col_ratios = [float(v) for v in (layout.get("col_ratios") or [1.0] * cols)]
    row_ratios = [float(v) for v in (layout.get("row_ratios") or [1.0] * rows)]
    col_rsum = sum(col_ratios)
    row_rsum = sum(row_ratios)
    align_axes = bool(layout.get("align_axes", True))
    shared_leg_pos = str(layout.get("shared_legend", "none"))
    label_pos = str(layout.get("label_position", "outer-top-left"))
    label_bold = bool(layout.get("label_bold", True))
    label_off = layout.get("label_offset_mm") or [0.0, 0.0]
    label_sz_pt = (
        float(layout["label_size_pt"])
        if layout.get("label_size_pt") is not None
        else round(float(theme["font_size_pt"]) * 1.1, 2)
    )

    title_raw = str(cfg.get("title", ""))
    title_markup = convert_text_with_math(title_raw, math_mode=math_mode) if title_raw.strip() else ""
    title_band_mm = (float(theme["title_size_pt"]) * _PT_TO_MM * 1.55 + 1.6) if title_markup else 0.0

    shared_xlabel_m, _ = format_axis_label(
        str(layout.get("xlabel", "")), str(layout.get("xunit", "")), True, math_mode=math_mode
    )
    shared_ylabel_m, _ = format_axis_label(
        str(layout.get("ylabel", "")), str(layout.get("yunit", "")), True, math_mode=math_mode
    )
    font_mm = float(theme["font_size_pt"]) * _PT_TO_MM
    shared_xlabel_h = (font_mm * (2.0 if "frac(" in shared_xlabel_m else 1.55) + 1.2) if shared_xlabel_m else 0.0
    shared_ylabel_w = (font_mm * 1.9 + 1.2) if shared_ylabel_m else 0.0

    # 表示順（左上→右下）でサブパネルラベルを確定
    order = sorted(range(n_panels), key=lambda i: (cells[i][0], cells[i][1]))
    panel_labels: List[str] = [""] * n_panels
    for rank, p_idx in enumerate(order):
        panel_labels[p_idx] = _resolve_panel_label(
            rank, layout.get("labels", "auto"), panels_meta[p_idx].get("label"), math_mode
        )
    has_outer_label = [False] * rows
    if label_pos in ("outer-top-left", "top-left"):
        for i, (r0, _, _, _) in enumerate(cells):
            if panel_labels[i]:
                has_outer_label[r0] = True
    outer_lbl_h = [
        (label_sz_pt * _PT_TO_MM * 1.45 + 0.8) if has_outer_label[r] else 0.0
        for r in range(rows)
    ]

    # Pass 1 用の各パネル設定を準備
    est_grid_w = max(25.0 * cols, total_w - 2.0 * pad - shared_ylabel_w - (cols - 1) * col_gap)
    est_col_w = [est_grid_w * (cr / col_rsum) for cr in col_ratios]

    panel_cfgs: List[Dict[str, Any]] = []
    for i, pmeta in enumerate(panels_meta):
        r0, c0, rs, cs = cells[i]
        pcfg = copy.deepcopy(pmeta["cfg"])
        span_est_w = sum(est_col_w[c0 : c0 + cs]) + (cs - 1) * col_gap
        pcfg["theme"]["width_mm"] = round(span_est_w, 3)

        if not pmeta["has_explicit_height"] and not pmeta["has_explicit_aspect"] and not pcfg.get("isotropic"):
            if layout.get("panel_aspect_ratio") is not None:
                pcfg["aspect_ratio"] = float(layout["panel_aspect_ratio"])
            elif layout.get("height_explicit"):
                est_gh = max(25.0 * rows, float(theme["height_mm"]) - 2.0 * pad - title_band_mm - shared_xlabel_h - sum(outer_lbl_h) - (rows - 1) * row_gap)
                pcfg["theme"]["height_mm"] = round(sum(est_gh * (row_ratios[rr] / row_rsum) for rr in range(r0, r0 + rs)) + (rs - 1) * row_gap, 3)
            else:
                pcfg["theme"]["height_mm"] = round(max(30.0, span_est_w * 0.72), 3)

        if shared_leg_pos != "none" and not pmeta.get("has_explicit_legend"):
            pcfg["legend"]["enabled"] = False
        if layout.get("share_x") and _has_occupied_below(r0, c0, rs, cs, cells, rows):
            pcfg["axes"]["x"]["show_tick_labels"] = False
            pcfg["axes"]["x"]["label"] = ""
            pcfg["axes"]["x"]["unit"] = ""
        if layout.get("share_y") and _has_occupied_left(r0, c0, rs, cs, cells):
            pcfg["axes"]["y"]["show_tick_labels"] = False
            pcfg["axes"]["y"]["label"] = ""
            pcfg["axes"]["y"]["unit"] = ""
        panel_cfgs.append(pcfg)

    outputs: List[Path] = list(cfg.get("outputs", [cfg["output"]]))
    written_paths: List[Path] = []
    png_dpi = int(theme.get("png_dpi", 300))

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        pass1_svgs = [tmp / f"p1_{i}.svg" for i in range(n_panels)]
        infos: List[Dict[str, Any]] = []
        panel_msgs: List[List[LintMessage]] = []

        # Pass 1: 全パネルの自然余白・軸範囲・凡例要素を収集
        for i, pcfg in enumerate(panel_cfgs):
            info, msgs = _build_panel_svg(pcfg, pass1_svgs[i], fonts_set, do_lint=False)
            infos.append(info)
            panel_msgs.append(msgs)

        # 軸範囲の共通化（share_xlim / share_ylim）
        lims_changed = [False] * n_panels
        if layout.get("share_xlim"):
            x_scales = {str(inf.get("x_scale", "linear")) for inf in infos}
            if len(x_scales) == 1 and "x_lo" in infos[0]:
                gx_lo = min(float(inf["x_lo"]) for inf in infos)
                gx_hi = max(float(inf["x_hi"]) for inf in infos)
                if gx_hi > gx_lo:
                    for i, pcfg in enumerate(panel_cfgs):
                        if not panels_meta[i]["has_explicit_xlim"]:
                            cur_lo = float(infos[i]["x_lo"])
                            cur_hi = float(infos[i]["x_hi"])
                            if abs(cur_lo - gx_lo) > 1e-9 or abs(cur_hi - gx_hi) > 1e-9:
                                pcfg["axes"]["x"]["lim"] = [gx_lo, gx_hi]
                                lims_changed[i] = True
            elif len(x_scales) > 1:
                all_lint.append(LintMessage("WARN", "LAYOUT", "share_xlim: パネル間で x 軸スケール（linear/log）が混在しているためスキップしました。"))

        if layout.get("share_ylim"):
            y_scales = {str(inf.get("y_scale", "linear")) for inf in infos}
            if len(y_scales) == 1 and "y_lo" in infos[0]:
                gy_lo = min(float(inf["y_lo"]) for inf in infos)
                gy_hi = max(float(inf["y_hi"]) for inf in infos)
                if gy_hi > gy_lo:
                    for i, pcfg in enumerate(panel_cfgs):
                        if not panels_meta[i]["has_explicit_ylim"]:
                            cur_lo = float(infos[i]["y_lo"])
                            cur_hi = float(infos[i]["y_hi"])
                            if abs(cur_lo - gy_lo) > 1e-9 or abs(cur_hi - gy_hi) > 1e-9:
                                pcfg["axes"]["y"]["lim"] = [gy_lo, gy_hi]
                                lims_changed[i] = True
            elif len(y_scales) > 1:
                all_lint.append(LintMessage("WARN", "LAYOUT", "share_ylim: パネル間で y 軸スケール（linear/log）が混在しているためスキップしました。"))

        for i in range(n_panels):
            if lims_changed[i]:
                info, msgs = _build_panel_svg(panel_cfgs[i], pass1_svgs[i], fonts_set, do_lint=False)
                infos[i] = info
                panel_msgs[i] = msgs

        # 共通凡例の要素集約・サイズ推定
        shared_leg_payload: Optional[Dict[str, Any]] = None
        leg_top_h = leg_bot_h = leg_left_w = leg_right_w = 0.0
        leg_box_w = leg_box_h = 0.0
        leg_gap = 2.2
        if shared_leg_pos != "none":
            seen_lbls: Set[str] = set()
            dedup_items: List[Dict[str, Any]] = []
            for p_idx in order:
                raw_items = infos[p_idx].get("legend_items") or []
                raw_lbls = infos[p_idx].get("legend_labels") or [it.get("label", "") for it in raw_items]
                for it, key_lbl in zip(raw_items, raw_lbls):
                    k = str(key_lbl).strip() or str(it.get("label", "")).strip()
                    if not k or k in seen_lbls:
                        continue
                    seen_lbls.add(k)
                    dedup_items.append(it)
            if dedup_items:
                shared_leg_payload, leg_box_w, leg_box_h = _estimate_shared_legend(
                    dedup_items, theme, layout, shared_leg_pos, cols
                )
                if shared_leg_pos == "top":
                    leg_top_h = leg_box_h + leg_gap
                elif shared_leg_pos == "bottom":
                    leg_bot_h = leg_box_h + leg_gap
                elif shared_leg_pos == "left":
                    leg_left_w = leg_box_w + leg_gap
                else:
                    leg_right_w = leg_box_w + leg_gap

        # 余白集約 & Pass 2 サイズ決定
        margins_p1 = [_fallback_margins(inf) for inf in infos]
        if align_axes:
            col_ml = [0.0] * cols
            col_mr = [0.0] * cols
            row_mt = [0.0] * rows
            row_mb = [0.0] * rows
            for i, (r0, c0, rs, cs) in enumerate(cells):
                m = margins_p1[i]
                col_ml[c0] = max(col_ml[c0], m["ml"])
                col_mr[c0 + cs - 1] = max(col_mr[c0 + cs - 1], m["mr"])
                row_mt[r0] = max(row_mt[r0], m["mt"])
                row_mb[r0 + rs - 1] = max(row_mb[r0 + rs - 1], m["mb"])
        else:
            col_ml = [0.0] * cols
            col_mr = [0.0] * cols
            row_mt = [0.0] * rows
            row_mb = [0.0] * rows

        avail_w = total_w - 2.0 * pad - shared_ylabel_w - leg_left_w - leg_right_w - (cols - 1) * col_gap
        if align_axes:
            avail_pw = avail_w - sum(col_ml) - sum(col_mr)
            if avail_pw < 10.0 * cols:
                raise SystemExit(
                    f"エラー: パネル余白とギャップが大きく、プロット領域を確保できません（残り幅 {avail_pw:.1f} mm）。"
                    " [figure].width_mm を広げるか [layout].col_gap_mm を小さくしてください。"
                )
            col_pw = [avail_pw * (cr / col_rsum) for cr in col_ratios]
            col_w = [col_ml[c] + col_pw[c] + col_mr[c] for c in range(cols)]
        else:
            if avail_w < 12.0 * cols:
                raise SystemExit(
                    f"エラー: [figure].width_mm（{total_w:.1f} mm）に対して列数 {cols} が多すぎます。"
                )
            col_w = [avail_w * (cr / col_rsum) for cr in col_ratios]
            col_pw = list(col_w)

        # 行高さを決定
        if layout.get("height_explicit"):
            avail_h = (
                float(theme["height_mm"])
                - 2.0 * pad
                - title_band_mm
                - shared_xlabel_h
                - leg_top_h
                - leg_bot_h
                - sum(outer_lbl_h)
                - (rows - 1) * row_gap
            )
            if align_axes:
                avail_ph = avail_h - sum(row_mt) - sum(row_mb)
                if avail_ph < 10.0 * rows:
                    raise SystemExit(
                        f"エラー: [figure].height_mm（{float(theme['height_mm']):.1f} mm）が小さすぎて"
                        " 全行のプロット領域を確保できません（height_mm を広げるか省略して自動計算にしてください）。"
                    )
                row_ph = [avail_ph * (rr / row_rsum) for rr in row_ratios]
                row_h = [outer_lbl_h[r] + row_mt[r] + row_ph[r] + row_mb[r] for r in range(rows)]
            else:
                row_ph = [max(10.0, avail_h * (rr / row_rsum)) for rr in row_ratios]
                row_h = [outer_lbl_h[r] + row_ph[r] for r in range(rows)]
        else:
            row_ph = [0.0] * rows
            default_pw = sum(col_pw) / max(cols, 1)
            for r in range(rows):
                cand_hs: List[float] = []
                for i, (r0, c0, rs, cs) in enumerate(cells):
                    if r0 != r or rs != 1:
                        continue
                    inf = infos[i]
                    span_pw = sum(col_w[c0 : c0 + cs]) + (cs - 1) * col_gap - (col_ml[c0] + col_mr[c0 + cs - 1] if align_axes else 0.0)
                    if panel_cfgs[i].get("isotropic") or panel_cfgs[i].get("aspect_ratio") is not None:
                        scale_f = span_pw / max(float(inf["pw_mm"]), 1e-6)
                        cand_hs.append(float(inf["ph_mm"]) * scale_f)
                    elif panels_meta[i]["has_explicit_height"]:
                        cand_hs.append(float(inf["ph_mm"]) if align_axes else float(inf["height_mm"]))
                    else:
                        cand_hs.append(max(24.0, default_pw * 0.72 * (row_ratios[r] / (row_rsum / rows))))
                if not cand_hs:
                    cand_hs.append(max(24.0, default_pw * 0.72 * (row_ratios[r] / (row_rsum / rows))))
                row_ph[r] = max(cand_hs)
            row_h = [
                outer_lbl_h[r] + ((row_mt[r] + row_ph[r] + row_mb[r]) if align_axes else row_ph[r])
                for r in range(rows)
            ]

        # Pass 2: 揃えた余白・寸法で再ビルド（変更のないパネルは再利用）
        final_svgs: List[Path] = []
        final_infos: List[Dict[str, Any]] = []
        final_msgs: List[List[LintMessage]] = []

        for i, (r0, c0, rs, cs) in enumerate(cells):
            pcfg = copy.deepcopy(panel_cfgs[i])
            pmeta = panels_meta[i]
            inf1 = infos[i]
            m1 = margins_p1[i]

            span_w = sum(col_w[c0 : c0 + cs]) + (cs - 1) * col_gap
            span_h = sum(row_h[r0 : r0 + rs]) + (rs - 1) * row_gap
            need_rebuild = do_lint

            if align_axes:
                span_ml = col_ml[c0]
                span_mr = col_mr[c0 + cs - 1]
                span_mt = row_mt[r0]
                span_mb = row_mb[r0 + rs - 1]
                span_pw = span_w - span_ml - span_mr
                span_ph = span_h - outer_lbl_h[r0] - span_mt - span_mb
                title_b = float(inf1.get("title_band_mm", 0.0))
                extra_mt = float(inf1.get("extra_mt_mm", title_b))
                extra_mb = float(inf1.get("extra_mb_mm", 0.0))

                target_w = round(span_pw + span_ml + span_mr, 4)
                target_ml = round(span_ml, 4)
                target_mr = round(span_mr, 4)
                target_mt_base = round(max(0.0, span_mt - extra_mt), 4)
                target_mb_base = round(max(0.0, span_mb - extra_mb), 4)
                is_locked_ratio = bool(pcfg.get("isotropic")) or (pcfg.get("aspect_ratio") is not None)

                pcfg["theme"]["width_mm"] = target_w
                pcfg["theme"]["margin"]["left_mm"] = target_ml
                pcfg["theme"]["margin"]["right_mm"] = target_mr
                pcfg["theme"]["margin"]["top_mm"] = target_mt_base
                pcfg["theme"]["margin"]["bottom_mm"] = target_mb_base

                if not is_locked_ratio:
                    target_h_theme = round(max(12.0, span_ph + span_mt + span_mb - title_b), 4)
                    pcfg["theme"]["height_mm"] = target_h_theme
                    if abs(float(inf1["height_mm"]) - (span_ph + span_mt + span_mb)) > 0.08:
                        need_rebuild = True
                if (
                    abs(float(inf1["width_mm"]) - target_w) > 0.08
                    or abs(m1["ml"] - span_ml) > 0.08
                    or abs(m1["mr"] - span_mr) > 0.08
                    or abs(m1["mt"] - span_mt) > 0.08
                    or abs(m1["mb"] - span_mb) > 0.08
                ):
                    need_rebuild = True
            else:
                if abs(float(inf1["width_mm"]) - span_w) > 0.5 and not pmeta["has_explicit_height"]:
                    pcfg["theme"]["width_mm"] = round(span_w, 4)
                    need_rebuild = True

            if need_rebuild:
                p2_svg = tmp / f"p2_{i}.svg"
                f_info, f_msgs = _build_panel_svg(pcfg, p2_svg, fonts_set, do_lint=do_lint)
                final_svgs.append(p2_svg)
                final_infos.append(f_info)
                final_msgs.append(f_msgs)
            else:
                final_svgs.append(pass1_svgs[i])
                final_infos.append(inf1)
                final_msgs.append(panel_msgs[i])

        for pmeta, msgs in zip(panels_meta, final_msgs):
            for m in msgs:
                all_lint.append(LintMessage(m.level, m.code, f"[{pmeta['name']}] {m.message}"))

        # 全体キャンバス座標を計算
        grid_w = sum(col_w) + (cols - 1) * col_gap
        grid_h = sum(row_h) + (rows - 1) * row_gap
        total_h = 2.0 * pad + title_band_mm + leg_top_h + grid_h + shared_xlabel_h + leg_bot_h
        final_total_w = 2.0 * pad + leg_left_w + shared_ylabel_w + grid_w + leg_right_w

        grid_x = pad + leg_left_w + shared_ylabel_w
        grid_y = pad + title_band_mm + leg_top_h

        col_x = [grid_x]
        for c in range(cols - 1):
            col_x.append(col_x[-1] + col_w[c] + col_gap)
        row_y = [grid_y]
        for r in range(rows - 1):
            row_y.append(row_y[-1] + row_h[r] + row_gap)

        panels_payload: List[Dict[str, Any]] = []
        labels_payload: List[Dict[str, Any]] = []
        for i, (r0, c0, rs, cs) in enumerate(cells):
            inf = final_infos[i]
            m = _fallback_margins(inf)
            span_w = sum(col_w[c0 : c0 + cs]) + (cs - 1) * col_gap
            span_h = sum(row_h[r0 : r0 + rs]) + (rs - 1) * row_gap
            iw = float(inf["width_mm"])
            ih = float(inf["height_mm"])
            cx = col_x[c0]
            cy = row_y[r0]

            if align_axes:
                px = cx + (span_w - iw) * 0.5 if abs(iw - span_w) > 0.2 else cx
                span_ph_box = span_h - outer_lbl_h[r0] - row_mt[r0] - row_mb[r0 + rs - 1]
                dy_in = max(0.0, (span_ph_box - float(inf["ph_mm"])) * 0.5) if float(inf["ph_mm"]) < span_ph_box - 0.1 else 0.0
                py = cy + outer_lbl_h[r0] + dy_in
            else:
                px = cx + max(0.0, (span_w - iw) * 0.5)
                py = cy + outer_lbl_h[r0] + max(0.0, (span_h - outer_lbl_h[r0] - ih) * 0.5)

            panels_payload.append({
                "path": final_svgs[i].name,
                "x_mm": round(px, 4),
                "y_mm": round(py, 4),
                "w_mm": round(iw, 4),
                "h_mm": round(ih, 4),
            })

            lbl_txt = panel_labels[i]
            if lbl_txt:
                l_dx, l_dy = float(label_off[0]), float(label_off[1])
                has_raster = bool(panels_meta[i]["cfg"].get("colormaps") or any(c.get("filled") for c in panels_meta[i]["cfg"].get("contours", [])))
                if label_pos == "inner-top-left":
                    labels_payload.append({
                        "text": lbl_txt,
                        "x_mm": round(px + m["ml"] + 1.8 + l_dx, 4),
                        "y_mm": round(py + m["mt"] + 1.6 + l_dy, 4),
                        "size_pt": label_sz_pt,
                        "bold": label_bold,
                        "align": "left",
                        "bg": "#FFFFFFCC" if has_raster else "",
                    })
                elif label_pos == "inner-top-right":
                    labels_payload.append({
                        "text": lbl_txt,
                        "x_mm": round(px + m["ml"] + float(inf["pw_mm"]) - 1.8 + l_dx, 4),
                        "y_mm": round(py + m["mt"] + 1.6 + l_dy, 4),
                        "size_pt": label_sz_pt,
                        "bold": label_bold,
                        "align": "right",
                        "bg": "#FFFFFFCC" if has_raster else "",
                    })
                else:  # outer-top-left / top-left
                    labels_payload.append({
                        "text": lbl_txt,
                        "x_mm": round(cx + 0.4 + l_dx, 4),
                        "y_mm": round(cy + 0.2 + l_dy, 4),
                        "size_pt": label_sz_pt,
                        "bold": label_bold,
                        "align": "left",
                        "bg": "",
                    })

        shared_leg_out: Optional[Dict[str, Any]] = None
        if shared_leg_payload is not None:
            if shared_leg_pos == "top":
                lx, ly, lw, lh = grid_x, pad + title_band_mm, grid_w, leg_box_h
            elif shared_leg_pos == "bottom":
                lx, ly, lw, lh = grid_x, grid_y + grid_h + shared_xlabel_h + leg_gap, grid_w, leg_box_h
            elif shared_leg_pos == "left":
                lx, ly, lw, lh = pad, grid_y, leg_box_w, grid_h
            else:  # right
                lx, ly, lw, lh = grid_x + grid_w + leg_gap, grid_y, leg_box_w, grid_h
            shared_leg_out = {
                "pos": shared_leg_pos,
                "x_mm": round(lx, 4),
                "y_mm": round(ly, 4),
                "w_mm": round(lw, 4),
                "h_mm": round(lh, 4),
                "size_pt": float(theme["legend_size_pt"]),
                "legend": shared_leg_payload,
            }

        mp_payload = {
            "theme": theme,
            "width_mm": round(final_total_w, 4),
            "height_mm": round(total_h, 4),
            "pad_mm": round(pad, 4),
            "title": title_markup,
            "title_band_mm": round(title_band_mm, 4),
            "grid_x_mm": round(grid_x, 4),
            "grid_y_mm": round(grid_y, 4),
            "grid_w_mm": round(grid_w, 4),
            "grid_h_mm": round(grid_h, 4),
            "shared_xlabel": shared_xlabel_m,
            "shared_xlabel_y_mm": round(grid_y + grid_h + 0.6, 4),
            "shared_xlabel_h_mm": round(shared_xlabel_h, 4),
            "shared_ylabel": shared_ylabel_m,
            "shared_ylabel_x_mm": round(pad + leg_left_w, 4),
            "shared_ylabel_w_mm": round(shared_ylabel_w, 4),
            "shared_legend": shared_leg_out,
            "panels": panels_payload,
            "labels": labels_payload,
        }

        (tmp / "multiplot.typ").write_text(_MULTIPLOT_TYP_TEMPLATE, encoding="utf-8")
        (tmp / "multiplot.json").write_text(json.dumps(mp_payload, ensure_ascii=False), encoding="utf-8")

        pdf_source: Optional[Path] = None
        for out_p in outputs:
            ext = out_p.suffix.lower()
            if ext == ".eps":
                continue
            out_p.parent.mkdir(parents=True, exist_ok=True)
            cmd = ["typst", "compile", "multiplot.typ", str(out_p)]
            if ext == ".png":
                cmd.extend(["--ppi", str(png_dpi)])
            res = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
            if res.returncode != 0:
                raise SystemExit(f"並列パネルのTypstコンパイルに失敗しました（{out_p.name}）:\n{res.stderr}")
            written_paths.append(out_p)
            if ext == ".pdf":
                pdf_source = out_p

        eps_targets = [p for p in outputs if p.suffix.lower() == ".eps"]
        if eps_targets:
            if pdf_source is None:
                temp_pdf = tmp / "_eps_source.pdf"
                res = subprocess.run(
                    ["typst", "compile", "multiplot.typ", str(temp_pdf)],
                    cwd=tmp, capture_output=True, text=True,
                )
                if res.returncode != 0:
                    raise SystemExit(f"EPS変換用PDFの生成に失敗しました:\n{res.stderr}")
                pdf_source = temp_pdf
            for eps_p in eps_targets:
                err = _convert_pdf_to_eps(pdf_source, eps_p)
                if err is not None:
                    all_lint.append(LintMessage("WARN", "EXPORT", err))
                else:
                    written_paths.append(eps_p)

    return written_paths, all_lint