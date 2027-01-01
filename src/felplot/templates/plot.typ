#let payload = json("payload.json")
#let t = payload.theme
#let fr = payload.frame
#let gr = payload.grid
#let leg = payload.legend
#let sp = payload.at("spines", default: (left: true, right: true, top: true, bottom: true))

#let w = t.width_mm * 1mm
#let page-h = t.height_mm * 1mm
#let ml = t.margin.left_mm * 1mm
#let mt = t.margin.top_mm * 1mm
#let pw = fr.pw_mm * 1mm
#let ph = fr.ph_mm * 1mm

#let make-stroke(col, thick-pt, style, cap: "butt", dash-pt: ()) = {
  if dash-pt.len() >= 2 {
    (paint: col, thickness: thick-pt * 1pt, dash: dash-pt.map(v => v * 1pt), cap: cap)
  } else if style == "dashed" {
    (paint: col, thickness: thick-pt * 1pt, dash: (3.2pt, 1.8pt), cap: cap)
  } else if style == "dotted" {
    (paint: col, thickness: thick-pt * 1pt, dash: (0.8pt, 1.4pt), cap: cap)
  } else if style == "dashdot" {
    (paint: col, thickness: thick-pt * 1pt, dash: (3.6pt, 1.5pt, 0.8pt, 1.5pt), cap: cap)
  } else {
    (paint: col, thickness: thick-pt * 1pt, cap: cap)
  }
}

#let frame-stroke = (paint: rgb(t.frame_color), thickness: t.frame_stroke_pt * 1pt)
#let minor-stroke = (paint: rgb(t.frame_color), thickness: (t.frame_stroke_pt * t.minor_tick_stroke_scale) * 1pt)
#let tlen = t.tick_len_mm * 1mm
#let mlen = (t.tick_len_mm * t.minor_tick_scale) * 1mm
#let g-maj-stroke = make-stroke(rgb(t.grid_major_color), t.grid_major_width_pt, t.grid_major_style)
#let g-min-stroke = make-stroke(rgb(t.grid_minor_color), t.grid_minor_width_pt, t.grid_minor_style)

#set page(width: w, height: page-h, margin: 0pt)
#set text(font: t.body_fonts, size: t.font_size_pt * 1pt, weight: t.at("font_weight", default: "regular"), fill: rgb(t.frame_color))
#show math.equation: set text(font: t.math_fonts)

#let make-pow(pt-size) = (base, exp) => {
  let exp-pt = (pt-size * 0.70) * 1pt
  let lift-pt = (pt-size * 0.38) * 1pt
  let gap-pt = (pt-size * 0.04) * 1pt
  [#base#h(gap-pt)#text(size: exp-pt, baseline: -lift-pt, number-width: "proportional", exp)]
}

#let tick-txt-sz(lbl, pt-size) = text(
  size: pt-size * 1pt,
  number-type: "lining",
  number-width: "tabular",
  eval(lbl, mode: "markup", scope: (pow: make-pow(pt-size))),
)

#let draw-seg(x1, y1, x2, y2, st) = {
  let ox = calc.min(x1, x2)
  let oy = calc.min(y1, y2)
  place(top + left, dx: ox * 1mm, dy: oy * 1mm, line(start: ((x1 - ox) * 1mm, (y1 - oy) * 1mm), end: ((x2 - ox) * 1mm, (y2 - oy) * 1mm), stroke: st))
}

#let draw-poly(pts, fill-col, stroke-st) = {
  let xs = pts.map(p => p.at(0))
  let ys = pts.map(p => p.at(1))
  let ox = calc.min(..xs)
  let oy = calc.min(..ys)
  let rel = pts.map(p => ((p.at(0) - ox) * 1mm, (p.at(1) - oy) * 1mm))
  place(top + left, dx: ox * 1mm, dy: oy * 1mm, polygon(fill: fill-col, stroke: stroke-st, ..rel))
}

#let draw-dot(cx, cy, dr, col) = {
  place(top + left, dx: (cx - dr) * 1mm, dy: (cy - dr) * 1mm, circle(radius: dr * 1mm, fill: col, stroke: none))
}

#let draw-frame-spines(ox, oy, box-w, box-h, sp-cfg, st) = {
  if sp-cfg.left and sp-cfg.right and sp-cfg.top and sp-cfg.bottom {
    place(top + left, dx: ox, dy: oy, rect(width: box-w, height: box-h, stroke: st, fill: none))
  } else {
    let est = (paint: st.paint, thickness: st.thickness, cap: "square")
    if sp-cfg.bottom {
      place(top + left, dx: ox, dy: oy + box-h, line(start: (0pt, 0pt), end: (box-w, 0pt), stroke: est))
    }
    if sp-cfg.top {
      place(top + left, dx: ox, dy: oy, line(start: (0pt, 0pt), end: (box-w, 0pt), stroke: est))
    }
    if sp-cfg.left {
      place(top + left, dx: ox, dy: oy, line(start: (0pt, 0pt), end: (0pt, box-h), stroke: est))
    }
    if sp-cfg.right {
      place(top + left, dx: ox + box-w, dy: oy, line(start: (0pt, 0pt), end: (0pt, box-h), stroke: est))
    }
  }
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

#let draw-layer-contents(cmaps, fills, series-list, vectors, box-w, box-h, grid-d, zero-lines: (), contour-lines: (), series-svg: "", contour-svg: "") = {
  for cm in cmaps {
    place(top + left, dx: cm.x_mm * 1mm, dy: cm.y_mm * 1mm, image(cm.path, width: cm.w_mm * 1mm, height: cm.h_mm * 1mm, fit: "stretch"))
  }
  for x in grid-d.x_minor {
    place(top + left, dx: x * 1mm, dy: 0mm, line(start: (0mm, 0mm), end: (0mm, box-h), stroke: g-min-stroke))
  }
  for y in grid-d.y_minor {
    place(top + left, dx: 0mm, dy: y * 1mm, line(start: (0mm, 0mm), end: (box-w, 0mm), stroke: g-min-stroke))
  }
  for x in grid-d.x_major {
    place(top + left, dx: x * 1mm, dy: 0mm, line(start: (0mm, 0mm), end: (0mm, box-h), stroke: g-maj-stroke))
  }
  for y in grid-d.y_major {
    place(top + left, dx: 0mm, dy: y * 1mm, line(start: (0mm, 0mm), end: (box-w, 0mm), stroke: g-maj-stroke))
  }
  for zl in zero-lines {
    let zst = make-stroke(rgb(zl.color_rgba), zl.lw_pt, zl.linestyle, cap: "butt", dash-pt: zl.at("dash_pt", default: ()))
    draw-seg(zl.x1, zl.y1, zl.x2, zl.y2, zst)
  }
  for f in fills {
    if f.points.len() >= 3 {
      let pts = f.points.map(p => (p.at(0) * 1mm, p.at(1) * 1mm))
      place(top + left, dx: f.ox * 1mm, dy: f.oy * 1mm, polygon(fill: rgb(f.color_rgba), stroke: none, ..pts))
      let hs = f.at("hatch_segments", default: ())
      if hs.len() > 0 {
        let hst = (paint: rgb(f.at("hatch_color", default: f.color_rgba)), thickness: f.at("hatch_lw_pt", default: 0.45) * 1pt, cap: "butt")
        for seg in hs { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), hst) }
      }
      if f.at("border", default: false) {
        let bst = (paint: rgb(f.at("border_color", default: f.color_rgba)), thickness: f.at("border_lw_pt", default: 0.6) * 1pt)
        place(top + left, dx: f.ox * 1mm, dy: f.oy * 1mm, polygon(fill: none, stroke: bst, ..pts))
      }
    }
  }
  if contour-svg != "" {
    place(top + left, dx: 0mm, dy: 0mm, image(contour-svg, width: box-w, height: box-h, fit: "stretch"))
  } else {
    for cl in contour-lines {
      let col = rgb(cl.color)
      if cl.segments.len() > 0 {
        let lst = (paint: col, thickness: cl.line_width_pt * 1pt, cap: cl.line_cap)
        for seg in cl.segments { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), lst) }
      }
      for d in cl.dots { draw-dot(d.at(0), d.at(1), d.at(2), col) }
    }
  }
  if series-svg != "" {
    place(top + left, dx: 0mm, dy: 0mm, image(series-svg, width: box-w, height: box-h, fit: "stretch"))
  } else {
    for s in series-list {
      let bs = s.at("boxes", default: ())
      if bs.len() > 0 {
        for b in bs {
          place(top + left, dx: b.x_mm * 1mm, dy: b.y_mm * 1mm, rect(width: b.w_mm * 1mm, height: b.h_mm * 1mm, fill: rgb(b.fill_rgba), stroke: none))
          let hs = b.at("hatch_segments", default: ())
          if hs.len() > 0 {
            let hst = (paint: rgb(b.border_color), thickness: calc.max(0.35, s.line_width_pt * 0.45) * 1pt, cap: "butt")
            for seg in hs { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), hst) }
          }
          if b.has_border {
            let bst = (paint: rgb(b.border_color), thickness: s.line_width_pt * 1pt)
            place(top + left, dx: b.x_mm * 1mm, dy: b.y_mm * 1mm, rect(width: b.w_mm * 1mm, height: b.h_mm * 1mm, fill: none, stroke: bst))
          }
        }
      }
    }
    for s in series-list {
      let clines = s.at("colored_lines", default: ())
      if clines.len() > 0 {
        for cg in clines {
          let col = rgb(cg.color)
          if cg.segments.len() > 0 {
            let lst = (paint: col, thickness: s.line_width_pt * 1pt, cap: s.line_cap)
            for seg in cg.segments { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), lst) }
          }
          for d in cg.dots { draw-dot(d.at(0), d.at(1), d.at(2), col) }
        }
      } else {
        let col = rgb(s.color)
        if s.segments.len() > 0 {
          let lst = (paint: col, thickness: s.line_width_pt * 1pt, cap: s.line_cap)
          for seg in s.segments { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), lst) }
        }
        for d in s.dots { draw-dot(d.at(0), d.at(1), d.at(2), col) }
      }
    }
    for s in series-list {
      if s.error_segments.len() > 0 {
        let est = (paint: rgb(s.color), thickness: s.error_width_pt * 1pt, cap: "butt")
        for seg in s.error_segments { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), est) }
      }
      let ecol = s.at("error_colored", default: ())
      if ecol.len() > 0 {
        for eg in ecol {
          let est = (paint: rgb(eg.color), thickness: s.error_width_pt * 1pt, cap: "butt")
          for seg in eg.segments { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), est) }
        }
      }
    }
    for s in series-list {
      if s.marker_kind != "" {
        let col = rgb(s.color)
        let do-clear = s.at("marker_clear_under", default: false)
        let mitems = s.at("marker_items", default: ())
        if mitems.len() > 0 {
          for m in mitems {
            if do-clear { draw-dot(m.x, m.y, m.r * 1.38, white) }
            draw-marker(m.x, m.y, m.r, s.marker_kind, rgb(m.color), s.marker_stroke_pt)
          }
        } else {
          for m in s.markers {
            if do-clear { draw-dot(m.at(0), m.at(1), s.marker_r_mm * 1.38, white) }
            draw-marker(m.at(0), m.at(1), s.marker_r_mm, s.marker_kind, col, s.marker_stroke_pt)
          }
        }
      }
    }
  } 
  for v in vectors {
    let vc = v.at("colored", default: ())
    if vc.len() > 0 {
      for vg in vc {
        let col = rgb(vg.color)
        let vst = (paint: col, thickness: v.line_width_pt * 1pt, cap: "butt")
        for seg in vg.shafts { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), vst) }
        for hp in vg.heads { draw-poly(hp, col, none) }
      }
    } else {
      let col = rgb(v.color)
      let vst = (paint: col, thickness: v.line_width_pt * 1pt, cap: "butt")
      for seg in v.shafts { draw-seg(seg.at(0), seg.at(1), seg.at(2), seg.at(3), vst) }
      for hp in v.heads { draw-poly(hp, col, none) }
    }
  }
}

#let draw-annot-item(a) = {
  let col = rgb(a.color_rgba)
  if a.type == "rect" {
    let fc = if a.fill_rgba != "" { rgb(a.fill_rgba) } else { none }
    let sc = if a.stroke { make-stroke(col, a.lw_pt, a.linestyle, dash-pt: a.at("dash_pt", default: ())) } else { none }
    place(top + left, dx: a.x_mm * 1mm, dy: a.y_mm * 1mm, rect(width: a.w_mm * 1mm, height: a.h_mm * 1mm, fill: fc, stroke: sc))
  } else if a.type == "line" or a.type == "arrow" {
    let st = make-stroke(col, a.lw_pt, a.linestyle, cap: "butt", dash-pt: a.at("dash_pt", default: ()))
    draw-seg(a.x1, a.y1, a.x2, a.y2, st)
    for hp in a.heads { draw-poly(hp, col, none) }
  } else if a.type == "text" {
    let inner = text(
      size: a.size_pt * 1pt, fill: col,
      number-type: "lining",
      number-width: if a.tabular { "tabular" } else { "proportional" },
      eval(a.text, mode: "markup"),
    )
    let body = if a.box {
      box(
        fill: rgb(a.box_fill),
        stroke: if a.box_stroke { (paint: rgb(t.frame_color), thickness: 0.45pt) } else { none },
        inset: a.box_pad_mm * 1mm,
        inner,
      )
    } else {
      box(inner)
    }
    let ax = a.x_mm * 1mm
    let ay = a.y_mm * 1mm
    context {
      let sz = measure(body)
      let dx-off = if a.align == "center" { -sz.width / 2.0 } else if a.align == "right" { -sz.width } else { 0pt }
      let dy-off = if a.valign == "middle" { -sz.height / 2.0 } else if a.valign == "bottom" { -sz.height } else { 0pt }
      let placed = if a.rotate_deg != 0 { rotate(-a.rotate_deg * 1deg, reflow: false, body) } else { body }
      place(top + left, dx: ax + dx-off, dy: ay + dy-off, placed)
    }
  }
}

// 0. タイトル（タイマー値でもブレない等幅ライニング数字）
#if payload.title != "" {
  let t-al = if t.title_align == "left" { left } else if t.title_align == "right" { right } else { center }
  place(
    top + left, dx: ml, dy: 0.8mm,
    box(width: pw, height: t.title_band_mm * 1mm, align(t-al + top, text(size: t.title_size_pt * 1pt, number-type: "lining", number-width: "tabular", eval(payload.title, mode: "markup")))),
  )
}

// 1. プロット本体（枠内クリップ）
#place(
  top + left, dx: ml, dy: mt,
  box(width: pw, height: ph, clip: true, {
    draw-layer-contents(
      payload.colormaps, payload.fills, payload.series, payload.vectors, pw, ph, gr,
      zero-lines: payload.at("zero_lines", default: ()),
      contour-lines: payload.at("contour_lines", default: ()),
      series-svg: payload.at("series_svg", default: ""),
      contour-svg: payload.at("contour_svg", default: ""),
    )
    for a in payload.annotations {
      if a.clip { draw-annot-item(a) }
    }
  }),
)

// 2. 外枠（spines 個別制御）
#draw-frame-spines(ml, mt, pw, ph, sp, frame-stroke)

// 3. 補助目盛（非表示の辺は省略）
#for x in payload.x_minor_ticks {
  if sp.bottom { place(top + left, dx: ml + x * 1mm, dy: mt + ph - mlen, line(start: (0pt, 0pt), end: (0pt, mlen), stroke: minor-stroke)) }
  if not payload.x2_enabled and sp.top { place(top + left, dx: ml + x * 1mm, dy: mt, line(start: (0pt, 0pt), end: (0pt, mlen), stroke: minor-stroke)) }
}
#for x in payload.x2_minor_ticks {
  if sp.top { place(top + left, dx: ml + x * 1mm, dy: mt, line(start: (0pt, 0pt), end: (0pt, mlen), stroke: minor-stroke)) }
}
#for y in payload.y_minor_ticks {
  if sp.left { place(top + left, dx: ml, dy: mt + y * 1mm, line(start: (0pt, 0pt), end: (mlen, 0pt), stroke: minor-stroke)) }
  if not payload.y2_enabled and sp.right { place(top + left, dx: ml + pw - mlen, dy: mt + y * 1mm, line(start: (0pt, 0pt), end: (mlen, 0pt), stroke: minor-stroke)) }
}
#for y in payload.y2_minor_ticks {
  if sp.right { place(top + left, dx: ml + pw - mlen, dy: mt + y * 1mm, line(start: (0pt, 0pt), end: (mlen, 0pt), stroke: minor-stroke)) }
}

// 4. 主目盛＋数値（x, x2, y, y2）
#for tick in payload.xticks {
  let x = tick.pos_mm * 1mm
  if sp.bottom { place(top + left, dx: ml + x, dy: mt + ph - tlen, line(start: (0pt, 0pt), end: (0pt, tlen), stroke: frame-stroke)) }
  if not payload.x2_enabled and sp.top { place(top + left, dx: ml + x, dy: mt, line(start: (0pt, 0pt), end: (0pt, tlen), stroke: frame-stroke)) }
  place(top + left, dx: ml + x - (t.xtick_box_w_mm / 2.0) * 1mm, dy: mt + ph + t.x_tick_pad_mm * 1mm, box(width: t.xtick_box_w_mm * 1mm, align(center, tick-txt-sz(tick.label, t.tick_size_pt))))
}
#let x2tick-box-h = (t.tick_size_pt * 0.3528 * 1.6) * 1mm
#if payload.x2_enabled {
  for tick in payload.x2ticks {
    let x = tick.pos_mm * 1mm
    if sp.top { place(top + left, dx: ml + x, dy: mt, line(start: (0pt, 0pt), end: (0pt, tlen), stroke: frame-stroke)) }
    place(top + left, dx: ml + x - (t.xtick_box_w_mm / 2.0) * 1mm, dy: mt - t.x2_tick_pad_mm * 1mm - x2tick-box-h, box(width: t.xtick_box_w_mm * 1mm, height: x2tick-box-h, align(center + bottom, tick-txt-sz(tick.label, t.tick_size_pt))))
  }
}
#let ytick-box-w = t.ytick_box_w_mm * 1mm
#let ytick-box-h = (t.tick_size_pt * 0.3528 * 1.9) * 1mm
#for tick in payload.yticks {
  let y = tick.pos_mm * 1mm
  if sp.left { place(top + left, dx: ml, dy: mt + y, line(start: (0pt, 0pt), end: (tlen, 0pt), stroke: frame-stroke)) }
  if not payload.y2_enabled and sp.right { place(top + left, dx: ml + pw - tlen, dy: mt + y, line(start: (0pt, 0pt), end: (tlen, 0pt), stroke: frame-stroke)) }
  place(top + left, dx: ml - (t.y_tick_pad_mm + t.ytick_box_w_mm) * 1mm, dy: mt + y - ytick-box-h / 2.0, box(width: ytick-box-w, height: ytick-box-h, align(right + horizon, tick-txt-sz(tick.label, t.tick_size_pt))))
}
#if payload.y2_enabled {
  for tick in payload.y2ticks {
    let y = tick.pos_mm * 1mm
    if sp.right { place(top + left, dx: ml + pw - tlen, dy: mt + y, line(start: (0pt, 0pt), end: (tlen, 0pt), stroke: frame-stroke)) }
    place(top + left, dx: ml + pw + t.y2_tick_pad_mm * 1mm, dy: mt + y - ytick-box-h / 2.0, box(width: t.y2_tick_w_mm * 1mm, height: ytick-box-h, align(left + horizon, tick-txt-sz(tick.label, t.tick_size_pt))))
  }
}

// 5. 軸ラベル（x, y, x2, y2）
#if payload.xlabel != "" {
  place(top + left, dx: ml, dy: mt + ph + t.xlabel_dy_mm * 1mm, box(width: pw, align(center, eval(payload.xlabel, mode: "markup"))))
}
#if payload.ylabel != "" {
  place(top + left, dx: ml - (t.y_tick_pad_mm + t.ytick_box_w_mm + t.ylabel_gap_mm + t.ylabel_band_mm) * 1mm, dy: mt, box(width: t.ylabel_band_mm * 1mm, height: ph, align(center + horizon, rotate(-90deg, reflow: false, box(width: ph, align(center, eval(payload.ylabel, mode: "markup")))))))
}
#if payload.x2_enabled and payload.x2label != "" {
  place(top + left, dx: ml, dy: mt - (t.x2_tick_area_mm + t.xlabel_gap_mm + t.x2_label_band_mm) * 1mm, box(width: pw, height: t.x2_label_band_mm * 1mm, align(center + bottom, eval(payload.x2label, mode: "markup"))))
}
#if payload.y2_enabled and payload.y2label != "" {
  place(top + left, dx: ml + pw + (t.y2_tick_pad_mm + t.y2_tick_w_mm + t.ylabel_gap_mm) * 1mm, dy: mt, box(width: t.y2_label_band_mm * 1mm, height: ph, align(center + horizon, rotate(-90deg, reflow: false, box(width: ph, align(center, eval(payload.y2label, mode: "markup")))))))
}

// 6. カラーバー（垂直: right / 水平: bottom）
#for cb in payload.colorbars {
  let orient = cb.at("orientation", default: "vertical")
  let cbx = cb.x_mm * 1mm
  let cby = cb.at("y_mm", default: t.margin.top_mm) * 1mm
  let cbw = cb.w_mm * 1mm
  let cbh = cb.at("h_mm", default: fr.ph_mm) * 1mm
  let cbt-len = tlen * 0.75
  place(top + left, dx: cbx, dy: cby, image(cb.path, width: cbw, height: cbh, fit: "stretch"))
  place(top + left, dx: cbx, dy: cby, rect(width: cbw, height: cbh, stroke: frame-stroke, fill: none))
  if orient == "horizontal" {
    for tk in cb.ticks {
      let tx = tk.pos_mm * 1mm
      place(top + left, dx: cbx + tx, dy: cby + cbh - cbt-len, line(start: (0pt, 0pt), end: (0pt, cbt-len), stroke: frame-stroke))
      place(top + left, dx: cbx + tx - (cb.tick_w_mm / 2.0) * 1mm, dy: cby + cbh + 1.2mm, box(width: cb.tick_w_mm * 1mm, align(center, tick-txt-sz(tk.label, t.tick_size_pt))))
    }
    if cb.label != "" {
      place(top + left, dx: cbx, dy: cby + cbh + (1.4 + cb.tick_h_mm + 0.8) * 1mm, box(width: cbw, align(center, eval(cb.label, mode: "markup"))))
    }
  } else {
    for tk in cb.ticks {
      let ty = tk.pos_mm * 1mm
      place(top + left, dx: cbx + cbw - cbt-len, dy: cby + ty, line(start: (0pt, 0pt), end: (cbt-len, 0pt), stroke: frame-stroke))
      place(top + left, dx: cbx + cbw + 1.3mm, dy: cby + ty - ytick-box-h / 2.0, box(width: cb.tick_w_mm * 1mm, height: ytick-box-h, align(left + horizon, tick-txt-sz(tk.label, t.tick_size_pt))))
    }
    if cb.label != "" {
      place(top + left, dx: cbx + cbw + (cb.tick_w_mm + 1.7) * 1mm, dy: cby, box(width: cb.label_band_mm * 1mm, height: cbh, align(center + horizon, rotate(-90deg, reflow: false, box(width: cbh, align(center, eval(cb.label, mode: "markup")))))))
    }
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

#let place-legend(lg, ox, oy, box-w, box-h, lsize-pt) = {
  let lbox = draw-legend-box(lg, lsize-pt)
  if lg.position == "custom" {
    let ax = lg.at_x_mm * 1mm
    let ay = lg.at_y_mm * 1mm
    let anc = lg.anchor
    context {
      let sz = measure(lbox)
      let dx-off = if anc.ends-with("right") { -sz.width } else if anc.ends-with("center") { -sz.width / 2.0 } else { 0pt }
      let dy-off = if anc.starts-with("bottom") { -sz.height } else if anc.starts-with("middle") or anc == "center" { -sz.height / 2.0 } else { 0pt }
      place(top + left, dx: ox + ax + dx-off, dy: oy + ay + dy-off, lbox)
    }
  } else {
    let p = lg.pad_mm * 1mm
    let al = top + right
    let dxp = -p
    let dyp = p
    if lg.position == "upper-left" { al = top + left; dxp = p; dyp = p }
    else if lg.position == "lower-right" { al = bottom + right; dxp = -p; dyp = -p }
    else if lg.position == "lower-left" { al = bottom + left; dxp = p; dyp = -p }
    else if lg.position == "upper-center" { al = top + center; dxp = 0mm; dyp = p }
    else if lg.position == "lower-center" { al = bottom + center; dxp = 0mm; dyp = -p }
    place(top + left, dx: ox, dy: oy, box(width: box-w, height: box-h, place(al, dx: dxp, dy: dyp, lbox)))
  }
}

// 7. インセット（拡大枠＋引き出し線＋子プロット＋独立凡例・注釈）
#for ins in payload.insets {
  let zst = (paint: rgb(ins.zoom_color), thickness: ins.zoom_lw_pt * 1pt)
  if ins.zoom_rect != none {
    let zr = ins.zoom_rect
    place(top + left, dx: ml + zr.x_mm * 1mm, dy: mt + zr.y_mm * 1mm, rect(width: zr.w_mm * 1mm, height: zr.h_mm * 1mm, stroke: zst, fill: none))
  }
  for c in ins.connectors {
    place(top + left, dx: ml, dy: mt, draw-seg(c.at(0), c.at(1), c.at(2), c.at(3), zst))
  }
  let ix = ml + ins.x_mm * 1mm
  let iy = mt + ins.y_mm * 1mm
  let iw = ins.w_mm * 1mm
  let ih = ins.h_mm * 1mm
  let isp = ins.at("spines", default: (left: true, right: true, top: true, bottom: true))
  place(top + left, dx: ix, dy: iy, rect(width: iw, height: ih, fill: rgb(ins.frame_fill), stroke: none))
  place(top + left, dx: ix, dy: iy, box(width: iw, height: ih, clip: true, {
    draw-layer-contents(
      ins.colormaps, ins.fills, ins.series, ins.vectors, iw, ih, ins.grid,
      zero-lines: ins.at("zero_lines", default: ()),
      contour-lines: ins.at("contour_lines", default: ()),
      series-svg: ins.at("series_svg", default: ""),
      contour-svg: ins.at("contour_svg", default: ""),
    )
    for a in ins.annotations {
      if a.clip { draw-annot-item(a) }
    }
  }))
  draw-frame-spines(ix, iy, iw, ih, isp, frame-stroke)
  let itlen = tlen * 0.72
  let imlen = mlen * 0.72
  for x in ins.x_minor_ticks {
    if isp.bottom { place(top + left, dx: ix + x * 1mm, dy: iy + ih - imlen, line(start: (0pt, 0pt), end: (0pt, imlen), stroke: minor-stroke)) }
    if isp.top { place(top + left, dx: ix + x * 1mm, dy: iy, line(start: (0pt, 0pt), end: (0pt, imlen), stroke: minor-stroke)) }
  }
  for y in ins.y_minor_ticks {
    if isp.left { place(top + left, dx: ix, dy: iy + y * 1mm, line(start: (0pt, 0pt), end: (imlen, 0pt), stroke: minor-stroke)) }
    if isp.right { place(top + left, dx: ix + iw - imlen, dy: iy + y * 1mm, line(start: (0pt, 0pt), end: (imlen, 0pt), stroke: minor-stroke)) }
  }
  for tk in ins.xticks {
    let tx = tk.pos_mm * 1mm
    if isp.bottom { place(top + left, dx: ix + tx, dy: iy + ih - itlen, line(start: (0pt, 0pt), end: (0pt, itlen), stroke: frame-stroke)) }
    if isp.top { place(top + left, dx: ix + tx, dy: iy, line(start: (0pt, 0pt), end: (0pt, itlen), stroke: frame-stroke)) }
    place(top + left, dx: ix + tx - (ins.xtick_box_w_mm / 2.0) * 1mm, dy: iy + ih + ins.x_tick_pad_mm * 1mm, box(width: ins.xtick_box_w_mm * 1mm, align(center, tick-txt-sz(tk.label, ins.tick_size_pt))))
  }
  let iyh = (ins.tick_size_pt * 0.3528 * 1.8) * 1mm
  let iybw = ins.ytick_box_w_mm * 1mm
  for tk in ins.yticks {
    let ty = tk.pos_mm * 1mm
    if isp.left { place(top + left, dx: ix, dy: iy + ty, line(start: (0pt, 0pt), end: (itlen, 0pt), stroke: frame-stroke)) }
    if isp.right { place(top + left, dx: ix + iw - itlen, dy: iy + ty, line(start: (0pt, 0pt), end: (itlen, 0pt), stroke: frame-stroke)) }
    place(top + left, dx: ix - (ins.y_tick_pad_mm + ins.ytick_box_w_mm) * 1mm, dy: iy + ty - iyh / 2.0, box(width: iybw, height: iyh, align(right + horizon, tick-txt-sz(tk.label, ins.tick_size_pt))))
  }
  if ins.xlabel != "" {
    place(top + left, dx: ix, dy: iy + ih + ins.xlabel_dy_mm * 1mm, box(width: iw, align(center, text(size: ins.label_size_pt * 1pt, eval(ins.xlabel, mode: "markup")))))
  }
  if ins.ylabel != "" {
    let ilb = ins.ylabel_band_mm * 1mm
    place(top + left, dx: ix - (ins.y_tick_pad_mm + ins.ytick_box_w_mm + ins.ylabel_gap_mm + ins.ylabel_band_mm) * 1mm, dy: iy, box(width: ilb, height: ih, align(center + horizon, rotate(-90deg, reflow: false, box(width: ih, align(center, text(size: ins.label_size_pt * 1pt, eval(ins.ylabel, mode: "markup"))))))))
  }
  place(top + left, dx: ix, dy: iy, {
    for a in ins.annotations {
      if not a.clip { draw-annot-item(a) }
    }
  })
  if ins.legend.enabled and ins.legend.items.len() > 0 {
    if ins.legend.position == "outside-top" or ins.legend.position == "outside-bottom" {
      let lbox = draw-legend-box(ins.legend, ins.legend_size_pt)
      context {
        let sz = measure(lbox)
        let dy-out = if ins.legend.position == "outside-top" { iy - sz.height - 1.2mm } else { iy + ih + 1.2mm }
        place(top + left, dx: ix, dy: dy-out, box(width: iw, align(center, lbox)))
      }
    } else {
      place-legend(ins.legend, ix, iy, iw, ih, ins.legend_size_pt)
    }
  }
}

// 8. 非クリップ注釈（text および coord="axes"）
#place(top + left, dx: ml, dy: mt, {
  for a in payload.annotations {
    if not a.clip { draw-annot-item(a) }
  }
})

// 9. ベクトル参照矢印
#for vr in payload.vector_refs {
  let pad = 2.0mm
  let al = if vr.corner == "upper-left" { top + left } else if vr.corner == "lower-right" { bottom + right } else { top + right }
  let dxp = if vr.corner == "upper-left" { pad } else { -pad }
  let dyp = if vr.corner == "lower-right" { -pad } else { pad }
  let ref-box = rect(
    fill: rgb("#FFFFFFDC"), stroke: (paint: rgb(t.frame_color), thickness: 0.4pt), inset: 1.4mm,
    stack(
      dir: ttb, spacing: 0.8mm,
      box(width: vr.len_mm * 1mm, height: 2.4mm, {
        let col = rgb(vr.color)
        draw-seg(0.0, 1.2, vr.shaft_end_mm, 1.2, (paint: col, thickness: vr.line_width_pt * 1pt, cap: "butt"))
        if vr.head.len() >= 3 {
          let shifted = vr.head.map(p => (p.at(0), p.at(1) + 1.2))
          draw-poly(shifted, col, none)
        }
      }),
      align(center, text(size: t.legend_size_pt * 1pt, number-type: "lining", number-width: "tabular", eval(vr.label, mode: "markup"))),
    ),
  )
  place(top + left, dx: ml, dy: mt, box(width: pw, height: ph, place(al, dx: dxp, dy: dyp, ref-box)))
}

// 10. 凡例（文字左・左揃え / 記号右・縦一直線揃え / 線端フラット）
#if leg.enabled and leg.items.len() > 0 {
  if leg.position == "outside-top" {
    let lbox = draw-legend-box(leg, t.legend_size_pt)
    place(top + left, dx: ml, dy: t.title_band_mm * 1mm + 0.4mm, box(width: pw, height: mt - t.title_band_mm * 1mm - t.x2_band_mm * 1mm - 2.0mm, align(center + bottom, lbox)))
  } else if leg.position == "outside-bottom" {
    let lbox = draw-legend-box(leg, t.legend_size_pt)
    place(bottom + left, dx: ml, dy: -0.6mm, box(width: pw, align(center, lbox)))
  } else {
    place-legend(leg, ml, mt, pw, ph, t.legend_size_pt)
  }
}