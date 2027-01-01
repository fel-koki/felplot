from __future__ import annotations

import importlib.metadata
import importlib.resources
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Set, Tuple

from .theme import FONT_CANDIDATES


def _run_cmd_first_line(cmd: List[str], timeout: int = 8) -> Tuple[bool, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    out = (res.stdout or res.stderr).strip().splitlines()
    first = out[0].strip() if out else ""
    return res.returncode == 0, first


def _check_typst_fonts() -> Optional[Set[str]]:
    from .render import _query_typst_fonts
    return _query_typst_fonts(force_refresh=True)

def _pick_matches(options: Tuple[str, ...], avail_lower: dict[str, str]) -> List[str]:
    found: List[str] = []
    for opt in options:
        real = avail_lower.get(opt.lower())
        if real is not None and real not in found:
            found.append(real)
    return found


def _typst_smoke_test() -> Tuple[bool, str]:
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            src = tmp / "smoke.typ"
            dst = tmp / "smoke.pdf"
            src.write_text("#set page(width: 20mm, height: 10mm, margin: 1mm)\nok", encoding="utf-8")
            res = subprocess.run(
                ["typst", "compile", str(src), str(dst)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if res.returncode == 0 and dst.exists():
                return True, f"PDF生成OK（{dst.stat().st_size} B）"
            return False, res.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def run_doctor() -> int:
    failures = 0
    print("=== felplot 環境診断 ===")
    print(f"OS / Python : {platform.system()} {platform.release()} ({platform.machine()}) / Python {sys.version.split()[0]}")

    try:
        ver = importlib.metadata.version("felplot")
        print(f"felplot      : {ver}")
    except importlib.metadata.PackageNotFoundError:
        print("felplot      : ソースツリー直接実行（メタデータ未登録）")

    # 1. TOML パーサ
    try:
        import tomllib  # noqa: F401
        print("[OK  ] TOML    : 標準ライブラリ tomllib が利用可能です。")
    except ModuleNotFoundError:
        try:
            import tomli  # noqa: F401
            print("[OK  ] TOML    : tomli が利用可能です。")
        except ModuleNotFoundError:
            print("[FAIL] TOML    : Python 3.10 以下では tomli パッケージが必要です（pip install tomli）。")
            failures += 1

    # 2. テンプレートファイル
    tpl_ok = importlib.resources.files("felplot").joinpath("templates", "plot.typ").is_file()
    if tpl_ok:
        print("[OK  ] 描画雛形 : templates/plot.typ を確認しました。")
    else:
        print("[FAIL] 描画雛形 : templates/plot.typ が見つかりません（パッケージ配置を確認してください）。")
        failures += 1

    # 3. Typst CLI & スモークテスト
    typst_path = shutil.which("typst")
    fonts: Optional[Set[str]] = None
    if typst_path is None:
        print("[FAIL] typst   : コマンドが見つかりません（PATH またはインストールを確認してください）。")
        failures += 1
    else:
        ok_ver, ver_line = _run_cmd_first_line(["typst", "--version"])
        print(f"[OK  ] typst   : {ver_line if ok_ver else 'バージョン取得失敗'} ({typst_path})")
        ok_smoke, smoke_msg = _typst_smoke_test()
        if ok_smoke:
            print(f"[OK  ] コンパイル: {smoke_msg}")
        else:
            print(f"[FAIL] コンパイル: テストビルドに失敗しました -> {smoke_msg}")
            failures += 1
        fonts = _check_typst_fonts()

    # 4. フォントチェック
    if fonts is None:
        if typst_path is not None:
            print("[WARN] フォント : `typst fonts` の取得に失敗しました。")
    else:
        avail_lower = {f.lower(): f for f in fonts}
        print(f"[INFO] フォント : 認識済みフォント {len(fonts)} 種")
        for fam in ("serif", "sans"):
            cands = FONT_CANDIDATES[fam]
            body_hits = _pick_matches(cands["body"], avail_lower)
            cjk_hits = _pick_matches(cands["cjk"], avail_lower)
            math_hits = _pick_matches(cands["math"], avail_lower)
            print(
                f"  - {fam:<5}: 本文={body_hits[0] if body_hits else '未検出（fallback使用）'} / "
                f"日本語={cjk_hits[0] if cjk_hits else '未検出'} / "
                f"数式={math_hits[0] if math_hits else '未検出（fallback使用）'}"
            )
            if fam == "sans" and math_hits and math_hits[0] in (
                "New Computer Modern Math",
                "STIX Two Math",
                "Latin Modern Math",
            ):
                print(
                    "    [INFO] sans 時の数式本体もサンセリフ化したい場合は、"
                    "Fira Math 等の OpenType Math フォントを導入してください（10^k の目盛指数は既に本文書体で描画されます）。"
                )
            if not cjk_hits:
                print(f"    [WARN] {fam} 向けの日本語フォント候補が見つかりません。")

    # 5. オプション外部ツール
    print("\n--- オプションツール ---")
    opt_tools = [
        ("ffmpeg", ["ffmpeg", "-version"], "[batch].video（mp4/gif出力）用。Mac: brew install ffmpeg"),
        ("pdftops", ["pdftops", "-v"], ".eps 出力用（Poppler）。Mac: brew install poppler"),
        ("gs", ["gs", "--version"], ".eps 出力用（Ghostscript・pdftops 代替）。Mac: brew install ghostscript"),
        ("gnuplot", ["gnuplot", "--version"], "既存 .plt との描画比較用（felplot 自体の実行には不要）"),
    ]
    for name, ver_cmd, note in opt_tools:
        found = shutil.which(name)
        if found:
            _, vline = _run_cmd_first_line(ver_cmd)
            label = f"{vline}" if vline else found
            print(f"[OK  ] {name:<8}: {label}")
        else:
            print(f"[----] {name:<8}: 未導入（{note}）")

    print("")
    if failures == 0:
        print("診断結果: 必須コンポーネントはすべて正常です。")
        return 0
    print(f"診断結果: 必須コンポーネントに {failures} 件の問題が見つかりました。")
    return 1