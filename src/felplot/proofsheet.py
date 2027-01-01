from __future__ import annotations

import copy
import json
import math
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .batch import _build_frame_specs, _prepare_frame_cfg, _resolve_batch_files
from .linter import LintMessage
from .raster import _CMAP_STOPS, _parse_hex_rgb, parse_custom_cmap
from .render import _query_typst_fonts, build_figure
from .theme import DEFAULT_MARKER_CYCLE, select_fonts

RgbLin = Tuple[float, float, float]
ColorTransform = Callable[[RgbLin], RgbLin]

VALID_PROOF_MODES = ("all", "size", "cvd")
VALID_PROOF_PAPERS = ("a4", "slide-16x9")
VALID_PROOF_EMBEDS = ("auto", "pdf", "svg", "png")

def _typst_supports_pdf_image() -> bool:
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / "a.typ").write_text("#set page(width: 10mm, height: 10mm, margin: 0pt)\n#rect(width: 5mm, height: 5mm)", encoding="utf-8")
            r1 = subprocess.run(["typst", "compile", "a.typ", "a.pdf"], cwd=tmp, capture_output=True, text=True, timeout=10)
            if r1.returncode != 0 or not (tmp / "a.pdf").exists():
                return False
            (tmp / "b.typ").write_text('#set page(width: 10mm, height: 10mm, margin: 0pt)\n#image("a.pdf", width: 10mm)', encoding="utf-8")
            r2 = subprocess.run(["typst", "compile", "b.typ", "b.pdf"], cwd=tmp, capture_output=True, text=True, timeout=10)
            return r2.returncode == 0 and (tmp / "b.pdf").exists()
    except (OSError, subprocess.SubprocessError):
        return False

# Machado, Oliveira & Fernandes (2009) severity = 1.0（線形 RGB 空間での近似行列）
_CVD_MATRICES: Dict[str, Tuple[Tuple[float, float, float], ...]] = {
    "protan": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deutan": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritan": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}

_PROOF_TEMPLATE = r'''#let payload = json("payload.json")
#let body-fonts = payload.body_fonts

#set text(font: body-fonts, fill: rgb("#1F2937"))

#let ruler(len-mm) = {
  box(width: (len-mm + 6) * 1mm, height: 6.2mm, {
    place(top + left, dx: 2mm, dy: 3.3mm, line(start: (0mm, 0mm), end: (len-mm * 1mm, 0mm), stroke: (paint: rgb("#374151"), thickness: 0.5pt)))
    for k in range(len-mm + 1) {
      let tk-h = if calc.rem(k, 10) == 0 { 2.4mm } else if calc.rem(k, 5) == 0 { 1.6mm } else { 1.0mm }
      place(top + left, dx: (2 + k) * 1mm, dy: 3.3mm - tk-h, line(start: (0mm, 0mm), end: (0mm, tk-h), stroke: (paint: rgb("#374151"), thickness: if calc.rem(k, 10) == 0 { 0.55pt } else { 0.35pt })))
      if calc.rem(k, 10) == 0 {
        place(top + left, dx: (k - 2) * 1mm, dy: 3.7mm, box(width: 8mm, align(center, text(size: 5.5pt, fill: rgb("#4B5563"), [#k]))))
      }
    }
    place(top + left, dx: (len-mm + 2.5) * 1mm, dy: 3.7mm, text(size: 5.5pt, fill: rgb("#4B5563"), [mm]))
  })
}

#let dummy-lines = (
  "Figure placement preview at 1:1 physical scale. Axis labels, tick marks, and legend text should remain clearly legible alongside typical body text without squinting or overlapping.",
  "本段落は論文2段組本文（9 pt）との文字サイズ・余白・線幅のバランスを目視で確認するためのダミーテキストです。印刷時は倍率100%で出力し、下部の50 mm定規を実測してご確認ください。",
  "Numerical simulations and experimental measurements are plotted using the configured theme preset. Verify that curve styles, open markers, and subscripts remain sharp at publication size.",
  "誤差棒や破線パターン、凡例の文字サイズ、上付き・下付きの指数表記が本文と並んだ際に過度に小さく、あるいは大きく見えないかを確認できます。",
)

#let lint-badge(lvl) = {
  if lvl == "OK" { rgb("#15803D") }
  else if lvl == "WARN" { rgb("#B45309") }
  else { rgb("#4B5563") }
}

#if payload.include_size {
  let sp = payload.size_page
  page(width: sp.w_mm * 1mm, height: sp.h_mm * 1mm, margin: 0pt)[
    #if sp.paper == "a4" {
      // A4 原寸確認（左右 16.5 mm / 段間 7 mm -> 1段幅 85.0 mm）
      place(top + left, dx: 16.5mm, dy: 12mm, box(width: 177mm, {
        grid(
          columns: (1fr, auto),
          align: (left + horizon, right + horizon),
          [
            #text(size: 11pt, weight: "bold")[felplot 原寸確認シート（A4・1:1 スケール）]
            #linebreak()
            #text(size: 7.5pt, fill: rgb("#4B5563"))[#payload.meta.header_line]
          ],
          ruler(50),
        )
        v(2mm)
        line(start: (0mm, 0mm), end: (177mm, 0mm), stroke: (paint: rgb("#D1D5DB"), thickness: 0.6pt))
      }))

      // 図の配置（1段幅 / 全幅 / はみ出し警告）
      let fig-box = box(
        width: sp.disp_w_mm * 1mm,
        height: sp.disp_h_mm * 1mm,
        {
          image(payload.orig_path, width: sp.disp_w_mm * 1mm, height: sp.disp_h_mm * 1mm, fit: "contain")
          place(top + left, rect(width: sp.disp_w_mm * 1mm, height: sp.disp_h_mm * 1mm, stroke: (paint: rgb("#9CA3AF"), thickness: 0.45pt, dash: (2.5pt, 2pt)), fill: none))
        },
      )

      let body-style = (size: 9pt, fill: rgb("#6B7280"))
      if sp.layout_kind == "1col" {
        place(top + left, dx: 16.5mm, dy: 30mm, box(width: 85mm, {
          fig-box
          v(1.2mm)
          text(size: 6.5pt, fill: rgb("#4B5563"))[#sp.caption_line]
          v(3.5mm)
          set par(leading: 0.65em, justify: false)
          text(..body-style)[#dummy-lines.at(0)]
          v(2.5mm)
          text(..body-style)[#dummy-lines.at(1)]
          v(2.5mm)
          text(..body-style)[#dummy-lines.at(2)]
        }))
        place(top + left, dx: 108.5mm, dy: 30mm, box(width: 85mm, {
          set par(leading: 0.65em, justify: false)
          text(size: 6.5pt, fill: rgb("#9CA3AF"))[右段ダミー本文（9 pt / 段幅 85.0 mm）]
          v(2mm)
          text(..body-style)[#dummy-lines.at(1)]
          v(2.5mm)
          text(..body-style)[#dummy-lines.at(0)]
          v(2.5mm)
          text(..body-style)[#dummy-lines.at(3)]
          v(2.5mm)
          text(..body-style)[#dummy-lines.at(2)]
        }))
      } else {
        let fig-x = (210.0 - sp.disp_w_mm) / 2.0
        place(top + left, dx: fig-x * 1mm, dy: 30mm, fig-box)
        let cap-y = 30.0 + sp.disp_h_mm + 1.5
        place(top + left, dx: 16.5mm, dy: cap-y * 1mm, box(width: 177mm, {
          align(center, text(size: 6.8pt, fill: if sp.scaled { rgb("#B45309") } else { rgb("#4B5563") })[#sp.caption_line])
          v(3mm)
          grid(
            columns: (85mm, 85mm),
            column-gutter: 7mm,
            [
              #set par(leading: 0.65em)
              #text(..body-style)[#dummy-lines.at(0)]
              #v(2mm)
              #text(..body-style)[#dummy-lines.at(1)]
            ],
            [
              #set par(leading: 0.65em)
              #text(..body-style)[#dummy-lines.at(2)]
              #v(2mm)
              #text(..body-style)[#dummy-lines.at(3)]
            ],
          )
        }))
      }

      // 下部メタ情報・Linter 結果ボックス
      place(bottom + left, dx: 16.5mm, dy: -14mm, box(width: 177mm, {
        rect(width: 177mm, fill: rgb("#F9FAFB"), stroke: (paint: rgb("#D1D5DB"), thickness: 0.5pt), inset: 3mm, {
          text(size: 8pt, weight: "bold")[図の仕様・チェック結果]
          v(1.2mm)
          text(size: 7pt, fill: rgb("#374151"))[#payload.meta.spec_line]
          v(1.8mm)
          for item in payload.lint_items {
            text(size: 6.6pt, weight: "bold", fill: lint-badge(item.level))[\[#item.level\] (#item.code)]
            text(size: 6.6pt, fill: rgb("#1F2937"))[ #item.message]
            linebreak()
          }
        })
      }))
    } else {
      // 16:9 ワイドスライド原寸確認（338.67 × 190.5 mm）
      place(top + left, dx: 0mm, dy: 0mm, rect(width: 338.67mm, height: 24mm, fill: rgb("#F3F4F6"), stroke: none))
      place(top + left, dx: 0mm, dy: 24mm, line(start: (0mm, 0mm), end: (338.67mm, 0mm), stroke: (paint: rgb("#D1D5DB"), thickness: 0.7pt)))
      place(top + left, dx: 16mm, dy: 6mm, box(width: 245mm, {
        text(size: 16pt, weight: "bold")[felplot 原寸確認シート（16:9 スライド・1:1 スケール）]
        linebreak()
        text(size: 9pt, fill: rgb("#4B5563"))[#payload.meta.header_line]
      }))
      place(top + right, dx: -16mm, dy: 8mm, ruler(50))

      let max-avail-w = 205.0
      let fx = 16.0
      let fy = 36.0
      place(top + left, dx: fx * 1mm, dy: fy * 1mm, box(width: sp.disp_w_mm * 1mm, height: sp.disp_h_mm * 1mm, {
        image(payload.orig_path, width: sp.disp_w_mm * 1mm, height: sp.disp_h_mm * 1mm, fit: "contain")
        place(top + left, rect(width: sp.disp_w_mm * 1mm, height: sp.disp_h_mm * 1mm, stroke: (paint: rgb("#9CA3AF"), thickness: 0.5pt, dash: (3pt, 2pt)), fill: none))
      }))
      place(top + left, dx: fx * 1mm, dy: (fy + sp.disp_h_mm + 2.0) * 1mm, text(size: 8.5pt, fill: if sp.scaled { rgb("#B45309") } else { rgb("#4B5563") })[#sp.caption_line])

      if sp.disp_w_mm <= max-avail-w {
        place(top + left, dx: (fx + sp.disp_w_mm + 12.0) * 1mm, dy: fy * 1mm, box(width: (322.67 - fx - sp.disp_w_mm - 12.0) * 1mm, {
          text(size: 16pt, weight: "bold", fill: rgb("#6B7280"))[発表本文サイズ参考（16 pt）]
          v(4mm)
          set par(leading: 0.7em)
          text(size: 15pt, fill: rgb("#6B7280"))[・軸ラベルや目盛が後方の席からでも読めるか確認]
          v(3mm)
          text(size: 15pt, fill: rgb("#6B7280"))[・凡例・単位・指数表示が潰れていないか確認]
          v(6mm)
          rect(width: 100%, fill: rgb("#F9FAFB"), stroke: (paint: rgb("#D1D5DB"), thickness: 0.5pt), inset: 3mm, {
            text(size: 8.5pt, fill: rgb("#374151"))[#payload.meta.spec_line]
            v(2mm)
            for item in payload.lint_items {
              text(size: 7.5pt, weight: "bold", fill: lint-badge(item.level))[\[#item.level\] (#item.code)]
              text(size: 7.5pt, fill: rgb("#1F2937"))[ #item.message]
              linebreak()
            }
          })
        }))
      }
    }
  ]
}

#if payload.include_cvd {
  page(width: 210mm, height: 297mm, margin: 0pt)[
    #place(top + left, dx: 12mm, dy: 11mm, box(width: 186mm, {
      text(size: 11pt, weight: "bold")[felplot 白黒・色覚多様性 確認シート]
      linebreak()
      text(size: 7pt, fill: rgb("#4B5563"))[#payload.meta.header_line  /  色覚シミュレーションは Machado et al. (2009) に基づく近似表示（severity = 1.0）]
      v(1.8mm)
      line(start: (0mm, 0mm), end: (186mm, 0mm), stroke: (paint: rgb("#D1D5DB"), thickness: 0.6pt))
    }))

    #place(top + left, dx: 12mm, dy: 26mm, box(width: 186mm, {
      let cell-w = 90mm
      let cell-img-h = 72mm
      let panel-cell(p) = rect(
        width: cell-w,
        height: 81mm,
        stroke: (paint: rgb("#E5E7EB"), thickness: 0.55pt),
        fill: white,
        inset: 1.5mm,
        {
          text(size: 7.6pt, weight: "bold", fill: rgb("#111827"))[#p.title]
          h(1.5mm)
          text(size: 6.3pt, fill: rgb("#6B7280"))[#p.subtitle]
          v(1.0mm)
          align(center + horizon, box(width: cell-w - 3mm, height: cell-img-h, image(p.path, width: cell-w - 3mm, height: cell-img-h, fit: "contain")))
        },
      )

      let swatch-cell = rect(
        width: cell-w,
        height: 81mm,
        stroke: (paint: rgb("#E5E7EB"), thickness: 0.55pt),
        fill: rgb("#F9FAFB"),
        inset: 2.5mm,
        {
          text(size: 7.6pt, weight: "bold", fill: rgb("#111827"))[配色・識別チェック（系列スウォッチ）]
          v(1.5mm)
          if payload.series_swatches.len() == 0 {
            text(size: 6.6pt, fill: rgb("#4B5563"))[[[series]] が定義されていないため、カラーマップ / ベクトル場の上記5パネルのコントラストと単調性を確認してください。]
          } else {
            let rows = ()
            rows.push(text(size: 6pt, weight: "bold")[系列])
            rows.push(align(center, text(size: 6pt, weight: "bold")[通常]))
            rows.push(align(center, text(size: 6pt, weight: "bold")[白黒]))
            rows.push(align(center, text(size: 6pt, weight: "bold")[P型]))
            rows.push(align(center, text(size: 6pt, weight: "bold")[D型]))
            rows.push(align(center, text(size: 6pt, weight: "bold")[T型]))
            for sw in payload.series_swatches {
              rows.push(text(size: 5.8pt, fill: rgb("#1F2937"))[#sw.label])
              for col in sw.colors {
                rows.push(align(center + horizon, rect(width: 8mm, height: 3.1mm, fill: rgb(col), stroke: (paint: rgb("#9CA3AF"), thickness: 0.25pt))))
              }
            }
            grid(columns: (1fr, 9mm, 9mm, 9mm, 9mm, 9mm), row-gutter: 1.2mm, align: left + horizon, ..rows)
          }
          v(2.5mm)
          line(start: (0mm, 0mm), end: (cell-w - 5mm, 0mm), stroke: (paint: rgb("#D1D5DB"), thickness: 0.4pt))
          v(1.8mm)
          text(size: 6.8pt, weight: "bold", fill: rgb("#111827"))[識別性メモ]
          v(0.8mm)
          for note in payload.contrast_notes {
            text(size: 6.0pt, weight: "bold", fill: lint-badge(note.level))[\[#note.level\]]
            text(size: 6.0pt, fill: rgb("#374151"))[ #note.message]
            linebreak()
          }
        },
      )

      let panels = payload.cvd_panels
      grid(
        columns: (cell-w, cell-w),
        column-gutter: 6mm,
        row-gutter: 5mm,
        panel-cell(panels.at(0)),
        panel-cell(panels.at(1)),
        panel-cell(panels.at(2)),
        panel-cell(panels.at(3)),
        panel-cell(panels.at(4)),
        swatch-cell,
      )
    }))

    #place(bottom + left, dx: 12mm, dy: -8mm, box(width: 186mm, align(center, text(size: 6.2pt, fill: rgb("#6B7280"))[
      グレースケールは ITU-R BT.709 輝度係数（0.2126R + 0.7152G + 0.0722B）で変換しています。色が近い系列がある場合は破線（linestyle）やマーカー（marker）を併用すると識別しやすくなります。
    ])))
  ]
}
'''


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    cl = max(0.0, min(1.0, c))
    return 12.92 * cl if cl <= 0.0031308 else 1.055 * (cl ** (1.0 / 2.4)) - 0.055


def _grayscale_transform(rgb_lin: RgbLin) -> RgbLin:
    y = 0.2126 * rgb_lin[0] + 0.7152 * rgb_lin[1] + 0.0722 * rgb_lin[2]
    return (y, y, y)


def _make_cvd_transform(kind: str) -> ColorTransform:
    mat = _CVD_MATRICES[kind]

    def _fn(rgb_lin: RgbLin) -> RgbLin:
        r, g, b = rgb_lin
        return (
            max(0.0, min(1.0, mat[0][0] * r + mat[0][1] * g + mat[0][2] * b)),
            max(0.0, min(1.0, mat[1][0] * r + mat[1][1] * g + mat[1][2] * b)),
            max(0.0, min(1.0, mat[2][0] * r + mat[2][1] * g + mat[2][2] * b)),
        )

    return _fn


_TRANSFORMS: Dict[str, ColorTransform] = {
    "orig": lambda rgb: rgb,
    "gray": _grayscale_transform,
    "protan": _make_cvd_transform("protan"),
    "deutan": _make_cvd_transform("deutan"),
    "tritan": _make_cvd_transform("tritan"),
}


def _hex_to_rgb_lin(hex_str: str) -> Tuple[RgbLin, str]:
    s = hex_str.strip().lstrip("#")
    alpha_suffix = ""
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    elif len(s) == 8:
        alpha_suffix = s[6:8].upper()
        s = s[:6]
    elif len(s) != 6:
        raise ValueError(f"Invalid hex color: {hex_str}")
    r = _srgb_to_linear(int(s[0:2], 16) / 255.0)
    g = _srgb_to_linear(int(s[2:4], 16) / 255.0)
    b = _srgb_to_linear(int(s[4:6], 16) / 255.0)
    return (r, g, b), alpha_suffix


def _rgb_lin_to_hex(rgb_lin: RgbLin, alpha_suffix: str = "") -> str:
    r = int(round(_linear_to_srgb(rgb_lin[0]) * 255.0))
    g = int(round(_linear_to_srgb(rgb_lin[1]) * 255.0))
    b = int(round(_linear_to_srgb(rgb_lin[2]) * 255.0))
    return f"#{r:02X}{g:02X}{b:02X}{alpha_suffix}"


def _transform_hex(raw: Optional[str], fn: ColorTransform) -> Optional[str]:
    if raw is None or not str(raw).strip():
        return raw
    try:
        rgb_lin, alpha_suf = _hex_to_rgb_lin(str(raw))
    except ValueError:
        return raw
    return _rgb_lin_to_hex(fn(rgb_lin), alpha_suf)


def _resolve_colormap_stops(
    cc: Dict[str, Any],
    custom_cmaps: Dict[str, List[Tuple[float, Tuple[int, int, int]]]],
) -> List[Tuple[float, Tuple[int, int, int]]]:
    if cc.get("colors") is not None or cc.get("stops") is not None:
        base_stops = parse_custom_cmap(cc.get("colors"), cc.get("stops"), f"colormap '{cc.get('name', '')}'")
        is_rev_suffix = False
    else:
        norm = str(cc.get("norm", "linear")).strip().lower()
        default_cmap = "coolwarm" if norm == "diverging-zero" else "viridis"
        cname = str(cc.get("cmap") or default_cmap).strip().lower()
        is_rev_suffix = cname.endswith("_r")
        base_key = cname[:-2] if is_rev_suffix else cname
        if base_key in custom_cmaps:
            base_stops = custom_cmaps[base_key]
        else:
            cs = _CMAP_STOPS[base_key]
            m = len(cs) - 1
            base_stops = [(i / m, rgb) for i, rgb in enumerate(cs)]

    if bool(cc.get("reverse", False)) ^ is_rev_suffix:
        flipped: List[Tuple[float, Tuple[int, int, int]]] = []
        prev_p = 0.0
        for p, rgb in reversed(base_stops):
            np = max(prev_p, min(1.0, 1.0 - p))
            flipped.append((np, rgb))
            prev_p = np
        return flipped
    return list(base_stops)


def _apply_color_transform(cfg: Dict[str, Any], fn: ColorTransform) -> Dict[str, Any]:
    out = copy.deepcopy(cfg)
    out.pop("batch", None)

    theme = out["theme"]
    theme["palette"] = [_transform_hex(c, fn) or c for c in theme["palette"]]
    for tk in ("frame_color", "grid_major_color", "grid_minor_color"):
        if theme.get(tk):
            theme[tk] = _transform_hex(theme[tk], fn)

    for sc in out.get("series", []):
        if sc.get("color"):
            sc["color"] = _transform_hex(sc["color"], fn)

    for fc in out.get("fills", []):
        if fc.get("color"):
            fc["color"] = _transform_hex(fc["color"], fn)

    for vc in out.get("vectors", []):
        if vc.get("color"):
            vc["color"] = _transform_hex(vc["color"], fn)

    for ac in out.get("annotations", []):
        if ac.get("color"):
            ac["color"] = _transform_hex(ac["color"], fn)
        if ac.get("fill"):
            ac["fill"] = _transform_hex(ac["fill"], fn)
        if ac.get("box_fill"):
            ac["box_fill"] = _transform_hex(ac["box_fill"], fn)

    for ic in out.get("insets", []):
        if ic.get("zoom_color"):
            ic["zoom_color"] = _transform_hex(ic["zoom_color"], fn)
        if ic.get("frame_fill"):
            ic["frame_fill"] = _transform_hex(ic["frame_fill"], fn)

    custom_cmaps = out.get("custom_colormaps", {}) or {}
    for cc in out.get("colormaps", []):
        stops = _resolve_colormap_stops(cc, custom_cmaps)
        t_stops: List[List[Any]] = []
        for pos, (r, g, b) in stops:
            rgb_lin = (_srgb_to_linear(r / 255.0), _srgb_to_linear(g / 255.0), _srgb_to_linear(b / 255.0))
            t_stops.append([float(pos), _rgb_lin_to_hex(fn(rgb_lin))])
        cc["cmap"] = None
        cc["colors"] = None
        cc["reverse"] = False
        cc["stops"] = t_stops

    return out


def _read_png_dims_mm(png_path: Path, dpi: int) -> Tuple[float, float]:
    data = png_path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"エラー: PNGヘッダを読み取れませんでした: {png_path}")
    w_px, h_px = struct.unpack(">II", data[16:24])
    return (w_px / dpi) * 25.4, (h_px / dpi) * 25.4


def _analyze_series_contrast(cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    palette = cfg["theme"]["palette"]
    swatches: List[Dict[str, Any]] = []
    entries: List[Dict[str, Any]] = []
    for i, sc in enumerate(cfg.get("series", [])):
        raw_col = sc.get("color") or palette[i % len(palette)]
        try:
            r, g, b = _parse_hex_rgb(str(raw_col), f"series[{i}].color")
            hex_norm = f"#{r:02X}{g:02X}{b:02X}"
            rgb_lin = (_srgb_to_linear(r / 255.0), _srgb_to_linear(g / 255.0), _srgb_to_linear(b / 255.0))
        except SystemExit:
            continue
        style = str(sc.get("style", "lines"))
        linestyle = str(sc.get("linestyle", "solid"))
        marker = str(sc.get("marker") or DEFAULT_MARKER_CYCLE[i % len(DEFAULT_MARKER_CYCLE)])
        label = str(sc.get("name") or f"s{i + 1}")
        if len(label) > 12:
            label = label[:11] + "…"
        t_hex = [_rgb_lin_to_hex(_TRANSFORMS[k](rgb_lin)) for k in ("orig", "gray", "protan", "deutan", "tritan")]
        swatches.append({"label": label, "colors": t_hex})
        entries.append({
            "label": label,
            "style": style,
            "linestyle": linestyle,
            "marker": marker,
            "rgb_lin": rgb_lin,
        })

    notes: List[Dict[str, str]] = []
    if len(entries) >= 2:
        def _same_noncolor(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
            if a["style"] == "lines" and b["style"] == "lines":
                return a["linestyle"] == b["linestyle"]
            if a["style"] == "points" and b["style"] == "points":
                return a["marker"] == b["marker"]
            if a["style"] == "linespoints" and b["style"] == "linespoints":
                return a["linestyle"] == b["linestyle"] and a["marker"] == b["marker"]
            return False

        def _dist(c1: RgbLin, c2: RgbLin) -> float:
            return math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)

        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                a, b = entries[i], entries[j]
                if not _same_noncolor(a, b):
                    continue
                ya = _grayscale_transform(a["rgb_lin"])[0]
                yb = _grayscale_transform(b["rgb_lin"])[0]
                if abs(ya - yb) < 0.09:
                    notes.append({
                        "level": "WARN",
                        "message": f"白黒印刷で '{a['label']}' と '{b['label']}' の輝度差が接近（ΔY={abs(ya - yb):.2f}）。線種またはマーカーの変更を推奨。",
                    })
                for key, lbl in (("protan", "P型"), ("deutan", "D型"), ("tritan", "T型")):
                    d = _dist(_TRANSFORMS[key](a["rgb_lin"]), _TRANSFORMS[key](b["rgb_lin"]))
                    if d < 0.14:
                        notes.append({
                            "level": "WARN",
                            "message": f"{lbl}色覚近似で '{a['label']}' と '{b['label']}' が識別しにくい可能性（Δ={d:.2f}）。",
                        })

    if not notes:
        notes.append({
            "level": "OK",
            "message": "同種スタイル系列間で大きな輝度・色覚上の近接は検出されませんでした（参考値）。",
        })
    elif len(notes) > 6:
        extra = len(notes) - 5
        notes = notes[:5] + [{"level": "INFO", "message": f"ほか {extra} 件の近接ペアがあります。"}]

    return swatches, notes


def _prepare_base_cfg(cfg: Dict[str, Any], frame_index: int) -> Tuple[Dict[str, Any], str]:
    bcfg = cfg.get("batch")
    if bcfg is None:
        return copy.deepcopy(cfg), ""
    files = _resolve_batch_files(str(bcfg["files"]), bcfg["base_dir"], bcfg.get("frame_range"))
    frames = _build_frame_specs(files, bcfg)
    if not (1 <= frame_index <= len(frames)):
        raise SystemExit(
            f"エラー: --frame {frame_index} が範囲外です（1〜{len(frames)}）。"
        )
    fr = frames[frame_index - 1]
    frame_cfg, _ = _prepare_frame_cfg(cfg, fr, bcfg)
    note = f"フレーム {frame_index}/{len(frames)}: {fr.input_path.name}"
    return frame_cfg, note


def build_proofsheet(
    cfg: Dict[str, Any],
    output_pdf: Path,
    source_name: str,
    mode: str = "all",
    paper: str = "a4",
    proof_dpi: int = 300,
    frame_index: int = 1,
    embed: str = "auto",
) -> Tuple[Path, List[LintMessage], List[Dict[str, str]], str]:
    if mode not in VALID_PROOF_MODES:
        raise SystemExit(f"エラー: mode='{mode}' は不正です（候補: {VALID_PROOF_MODES}）。")
    if paper not in VALID_PROOF_PAPERS:
        raise SystemExit(f"エラー: paper='{paper}' は不正です（候補: {VALID_PROOF_PAPERS}）。")
    if embed not in VALID_PROOF_EMBEDS:
        raise SystemExit(f"エラー: embed='{embed}' は不正です（候補: {VALID_PROOF_EMBEDS}）。")
    if proof_dpi < 72:
        raise SystemExit("エラー: --dpi は 72 以上で指定してください。")

    base_cfg, frame_note = _prepare_base_cfg(cfg, frame_index)
    primary_ext = Path(str(base_cfg["output"])).suffix.lower()
    if embed == "auto":
        if primary_ext == ".png":
            resolved_embed = "png"
        else:
            resolved_embed = "pdf" if _typst_supports_pdf_image() else "svg"
    elif embed == "pdf":
        resolved_embed = "pdf" if _typst_supports_pdf_image() else "svg"
    else:
        resolved_embed = embed

    ext_out = f".{resolved_embed}"
    fonts_set = _query_typst_fonts()
    body_fonts, _, _ = select_fonts(base_cfg["theme"], fonts_set)
    include_size = mode in ("all", "size")
    include_cvd = mode in ("all", "cvd")

    variant_defs = [
        ("orig", "通常（Original）", "元の配色"),
        ("gray", "グレースケール（白黒印刷）", "BT.709 輝度"),
        ("protan", "1型色覚（Protanopia / P型）", "赤感低下・近似"),
        ("deutan", "2型色覚（Deuteranopia / D型）", "緑感低下・近似"),
        ("tritan", "3型色覚（Tritanopia / T型）", "青感低下・近似"),
    ]
    needed = variant_defs if include_cvd else [variant_defs[0]]

    out_pdf = output_pdf.resolve()
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    orig_lint: List[LintMessage] = []
    swatches, contrast_notes = _analyze_series_contrast(base_cfg)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        cvd_panels: List[Dict[str, str]] = []
        actual_w_mm = float(base_cfg["theme"]["width_mm"])
        actual_h_mm = float(base_cfg["theme"]["height_mm"])

        for key, title, subtitle in needed:
            vcfg = _apply_color_transform(base_cfg, _TRANSFORMS[key])
            variant_path = tmp / f"variant_{key}{ext_out}"
            vcfg["outputs"] = [variant_path]
            vcfg["output"] = variant_path
            if resolved_embed == "png":
                vcfg["theme"]["png_dpi"] = int(proof_dpi)
            info: Dict[str, Any] = {}
            _, msgs = build_figure(vcfg, available_fonts=fonts_set, quiet=True, out_info=info, run_lint=(key == "orig"),)
            if key == "orig":
                orig_lint = msgs
                actual_w_mm = float(info.get("width_mm", actual_w_mm))
                actual_h_mm = float(info.get("height_mm", actual_h_mm))
            cvd_panels.append({
                "path": variant_path.name,
                "title": title,
                "subtitle": subtitle,
            })

        # （ページ寸法計算はそのまま。spec_parts と orig_path のみ以下のように更新）
        embed_lbl = (
            "PDF（ベクター）" if resolved_embed == "pdf"
            else ("SVG（ベクター）" if resolved_embed == "svg" else f"PNG（{proof_dpi} dpi）")
        )

        # ページ寸法・実寸/縮小判定
        if paper == "a4":
            page_w, page_h = 210.0, 297.0
            max_w_fit, max_h_fit = 196.0, 185.0
            layout_kind = "1col" if actual_w_mm <= 90.0 else "2col"
        else:
            page_w, page_h = 338.67, 190.5
            max_w_fit, max_h_fit = 306.0, 134.0
            layout_kind = "slide"

        scale_fit = min(1.0, max_w_fit / max(actual_w_mm, 1e-6), max_h_fit / max(actual_h_mm, 1e-6))
        disp_w_mm = round(actual_w_mm * scale_fit, 2)
        disp_h_mm = round(actual_h_mm * scale_fit, 2)
        scaled = scale_fit < 0.999
        if scaled:
            caption_line = (
                f"実測 {actual_w_mm:.1f} × {actual_h_mm:.1f} mm"
                f"（用紙枠超過のため {scale_fit * 100:.0f}% 縮小表示）"
            )
        else:
            caption_line = f"実寸 1:1 表示（実測 {actual_w_mm:.1f} × {actual_h_mm:.1f} mm）"

        th = base_cfg["theme"]
        header_parts = [f"設定: {source_name}", f"プリセット: {base_cfg['preset']}"]
        if frame_note:
            header_parts.append(frame_note)
        spec_parts = [
            f"サイズ: {actual_w_mm:.1f} × {actual_h_mm:.1f} mm",
            f"フォント系統: {th['font_family']}",
            f"文字サイズ: 軸 {th['font_size_pt']:g} pt / 目盛 {th['tick_size_pt']:g} pt / 凡例 {th['legend_size_pt']:g} pt",
            f"埋め込み形式: {embed_lbl}",
        ]
        if base_cfg.get("title"):
            spec_parts.append(f"タイトル {th.get('title_size_pt', th['font_size_pt']):g} pt")

        payload = {
            "body_fonts": body_fonts,
            "include_size": include_size,
            "include_cvd": include_cvd,
            "orig_path": f"variant_orig{ext_out}",
            "size_page": {
                "paper": paper,
                "w_mm": page_w,
                "h_mm": page_h,
                "disp_w_mm": disp_w_mm,
                "disp_h_mm": disp_h_mm,
                "scaled": scaled,
                "layout_kind": layout_kind,
                "caption_line": caption_line,
            },
            "meta": {
                "header_line": "  /  ".join(header_parts),
                "spec_line": "  |  ".join(spec_parts),
            },
            "lint_items": [
                {"level": m.level, "code": m.code, "message": m.message}
                for m in orig_lint[:8]
            ],
            "cvd_panels": cvd_panels if include_cvd else [],
            "series_swatches": swatches,
            "contrast_notes": contrast_notes,
        }

        (tmp / "proof.typ").write_text(_PROOF_TEMPLATE, encoding="utf-8")
        (tmp / "payload.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        res = subprocess.run(
            ["typst", "compile", "proof.typ", str(out_pdf)],
            cwd=tmp,
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise SystemExit(f"確認シートの Typst コンパイルに失敗しました:\n{res.stderr}")

    return out_pdf, orig_lint, contrast_notes, resolved_embed