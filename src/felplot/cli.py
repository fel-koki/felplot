from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path


def _print_result(written_paths: list[Path], lint_msgs: list, show_lint: bool) -> None:
    for p in written_paths:
        print(f"出力しました: {p}")
    if lint_msgs:
        if show_lint:
            from .linter import format_lint_report
            print(format_lint_report(lint_msgs))
        else:
            for m in lint_msgs:
                print(f"[{m.level:<4}] ({m.code:<6}) {m.message}")


def _count_todos(toml_path: Path) -> int:
    return sum(
        1 for line in toml_path.read_text(encoding="utf-8").splitlines()
        if line.lstrip().startswith("# TODO:")
    )


def _run_batch(argv: list[str]) -> None:
    from .batch import run_batch
    from .config import load_config
    from .data import parse_row_spec

    parser = argparse.ArgumentParser(
        prog="felplot batch",
        description="[batch] 設定に従って連番ファイルを並列処理し、任意で動画（mp4/gif）を出力します",
    )
    parser.add_argument("config", type=Path, help="fig.toml のパス")
    parser.add_argument("-j", "--jobs", type=int, default=None, help="並列ワーカー数（0で自動）")
    parser.add_argument(
        "--executor",
        choices=("thread", "process"),
        default=None,
        help="並列実行方式（既定: thread。大規模バイナリ/CSVなら process）",
    )
    skip_grp = parser.add_mutually_exclusive_group()
    skip_grp.add_argument("--skip-existing", action="store_true", help="最新出力済みのフレームをスキップ")
    skip_grp.add_argument("--force", action="store_true", help="skip_existing を無効化して全フレーム再生成")
    parser.add_argument("--frame-range", default=None, help="対象フレーム範囲を上書き（例: '1:10', '::5'）")
    parser.add_argument("--no-lock", action="store_true", help="共通範囲ロック（lock_limits）を無効化")
    parser.add_argument("--video", type=Path, default=None, help="動画出力パスを上書き（.mp4 / .gif 等）")
    parser.add_argument("--lint", action="store_true", help="品質チェック（Linter）と警告集計を表示")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if cfg.get("batch") is None:
        raise SystemExit(
            f"エラー: {args.config} に [batch] セクションがありません。単発ビルドには 'felplot build' を使用してください。"
        )
    if args.frame_range is not None:
        parse_row_spec(args.frame_range)
        cfg["batch"]["frame_range"] = args.frame_range
    if args.no_lock:
        cfg["batch"]["lock_limits"] = False

    skip_ov: bool | None = True if args.skip_existing else (False if args.force else None)
    code = run_batch(
        cfg,
        jobs_override=args.jobs,
        executor_override=args.executor,
        skip_existing_override=skip_ov,
        video_override=args.video,
        lint_override=True if args.lint else None,
    )
    if code != 0:
        sys.exit(code)


def _run_build(argv: list[str]) -> None:
    from .batch import run_batch
    from .config import load_config
    from .multiplot import build_multiplot
    from .render import _query_typst_fonts, build_figure

    parser = argparse.ArgumentParser(
        prog="felplot build",
        description="fig.toml から論文品質のグラフ（PDF/SVG/PNG/EPS）を生成します",
    )
    parser.add_argument("config", type=Path, help="fig.toml のパス")
    parser.add_argument("-o", "--output", type=Path, default=None, help="出力パスを上書き（拡張子で形式判定）")
    parser.add_argument("--lint", action="store_true", help="品質チェック（Linter）を実行して結果を表示")
    parser.add_argument("--refresh-fonts", action="store_true", help="Typst フォントキャッシュを再取得")
    args = parser.parse_args(argv)

    cfg = load_config(args.config, output_override=args.output)
    if cfg.get("batch") is not None:
        if args.output is not None:
            raise SystemExit(
                "エラー: [batch] を含む設定では -o/--output を指定できません。"
                "batch.output を編集するか、単発確認は 'felplot batch --frame-range 1' を使用してください。"
            )
        if args.refresh_fonts:
            _query_typst_fonts(force_refresh=True)
        code = run_batch(cfg, lint_override=True if args.lint else None)
        if code != 0:
            sys.exit(code)
        return

    fonts = _query_typst_fonts(force_refresh=True) if args.refresh_fonts else None
    do_lint = True if args.lint else bool(cfg.get("lint", False))
    if cfg.get("layout") is not None:
        written_paths, lint_msgs = build_multiplot(cfg, available_fonts=fonts, run_lint=do_lint)
    else:
        written_paths, lint_msgs = build_figure(cfg, available_fonts=fonts, run_lint=do_lint)
    _print_result(written_paths, lint_msgs, show_lint=do_lint)


def _run_lint(argv: list[str]) -> None:
    from .config import load_config
    from .linter import format_lint_report
    from .multiplot import build_multiplot
    from .render import build_figure

    parser = argparse.ArgumentParser(
        prog="felplot lint",
        description="出力ファイルを上書きせず fig.toml の品質チェック（Linter）を実行します",
    )
    parser.add_argument("config", type=Path, help="fig.toml のパス（[batch] 設定も1フレーム抽出で対応）")
    parser.add_argument("--frame", type=int, default=1, help="[batch] 設定時の対象フレーム番号（1始まり）")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if cfg.get("batch") is not None:
        from .batch import _build_frame_specs, _prepare_frame_cfg, _resolve_batch_files
        bcfg = cfg["batch"]
        files = _resolve_batch_files(str(bcfg["files"]), bcfg["base_dir"], bcfg.get("frame_range"))
        frames = _build_frame_specs(files, bcfg)
        if not (1 <= args.frame <= len(frames)):
            raise SystemExit(f"エラー: --frame {args.frame} が範囲外です（1〜{len(frames)}）。")
        cfg, _ = _prepare_frame_cfg(cfg, frames[args.frame - 1], bcfg)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_pdf = Path(tmpdir) / "_lint.pdf"
        cfg["outputs"] = [tmp_pdf]
        cfg["output"] = tmp_pdf
        if cfg.get("layout") is not None:
            _, lint_msgs = build_multiplot(cfg, quiet=True, run_lint=True)
        else:
            _, lint_msgs = build_figure(cfg, quiet=True, run_lint=True)
    print(format_lint_report(lint_msgs))


def _run_template(argv: list[str]) -> None:
    from .templates_builtin import (
        delete_user_template,
        format_template_list,
        get_template_text,
        save_user_template,
        user_template_dir,
    )

    parser = argparse.ArgumentParser(
        prog="felplot template",
        description="fig.toml のテンプレートを出力、または自分の設定をテンプレート保存します",
    )
    parser.add_argument("name", nargs="?", default=None, help="出力するテンプレート名（省略時は一覧表示）")
    parser.add_argument("-o", "--output", type=Path, default=None, help="出力先 TOML ファイル（省略時は fig.toml）")
    parser.add_argument("--preset", default=None, help="preset を上書き（paper-1col / paper-2col / slide-16x9）")
    parser.add_argument("--fig-output", default=None, help="[figure].output の値を上書き（例: fig2.pdf）")
    parser.add_argument("--stdout", action="store_true", help="ファイルに書かず標準出力へ表示")
    parser.add_argument("--force", action="store_true", help="既存ファイル・既存テンプレートを上書き")
    parser.add_argument("--list", action="store_true", help="利用可能なテンプレート一覧を表示")
    parser.add_argument("--save", nargs=2, metavar=("NAME", "SRC"), default=None, help="SRC の TOML を NAME として保存")
    parser.add_argument("--delete", metavar="NAME", default=None, help="保存済みユーザーテンプレートを削除")
    parser.add_argument("--dir", action="store_true", help="ユーザーテンプレート保存先ディレクトリを表示")
    args = parser.parse_args(argv)

    actions = sum(bool(x) for x in (args.list, args.save, args.delete, args.dir))
    if actions > 1:
        raise SystemExit("エラー: --list / --save / --delete / --dir は同時に指定できません。")

    if args.dir:
        print(user_template_dir())
        return
    if args.save is not None:
        dst = save_user_template(args.save[0], Path(args.save[1]), force=args.force)
        print(f"テンプレートを保存しました: {args.save[0]} -> {dst}")
        return
    if args.delete is not None:
        dst = delete_user_template(args.delete)
        print(f"テンプレートを削除しました: {args.delete} ({dst})")
        return
    if args.list or args.name is None:
        print(format_template_list())
        return

    out_path = None if args.stdout else (args.output if args.output is not None else Path("fig.toml"))
    text, _ = get_template_text(
        args.name,
        preset=args.preset,
        fig_output=args.fig_output,
        out_toml=out_path,
    )
    if args.stdout:
        print(text, end="")
        return

    assert out_path is not None
    resolved = out_path.resolve()
    if resolved.exists() and not args.force:
        raise SystemExit(
            f"エラー: 既にファイルが存在します: {resolved}（上書きする場合は --force を指定）。"
        )
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(text, encoding="utf-8")
    print(f"テンプレートを出力しました: {resolved}（元: {args.name}）")


def _run_params(argv: list[str]) -> None:
    from .params import format_param_results, search_params

    parser = argparse.ArgumentParser(
        prog="felplot params",
        description="fig.toml で設定可能なパラメータを検索・一覧表示します（英語・日本語対応）",
    )
    parser.add_argument("keywords", nargs="*", help="検索キーワード（複数指定時は AND 検索、inset.tick 形式可）")
    parser.add_argument("-s", "--section", default=None, help="セクション名で絞り込み（figure, axes, inset 等）")
    parser.add_argument("--all", action="store_true", help="全パラメータを一覧表示")
    parser.add_argument("--markdown", "--md", dest="markdown", action="store_true", help="Markdown 表形式で出力")
    args = parser.parse_args(argv)

    entries, overview = search_params(args.keywords, section=args.section, show_all=args.all)
    if overview is not None:
        print(overview)
        return
    print(format_param_results(entries, as_markdown=args.markdown))


def _run_proof(argv: list[str]) -> None:
    from .config import load_config
    from .linter import format_lint_report
    from .proofsheet import VALID_PROOF_EMBEDS, VALID_PROOF_MODES, VALID_PROOF_PAPERS, build_proofsheet

    parser = argparse.ArgumentParser(
        prog="felplot proof",
        description="原寸確認シート（A4/16:9スライド）と白黒・色弱確認シート（PDF）を生成します",
    )
    parser.add_argument("config", type=Path, help="fig.toml のパス（[batch] 設定も1フレーム抽出で対応）")
    parser.add_argument("-o", "--output", type=Path, default=None, help="確認シート PDF の出力先")
    parser.add_argument(
        "--mode",
        choices=VALID_PROOF_MODES,
        default="all",
        help="出力内容: all（両方）/ size（原寸のみ）/ cvd（白黒・色弱のみ）",
    )
    parser.add_argument(
        "--paper",
        choices=VALID_PROOF_PAPERS,
        default=None,
        help="原寸確認の用紙（省略時は preset が slide-16x9 ならスライド、それ以外は a4）",
    )
    parser.add_argument("--dpi", type=int, default=300, help="確認シート埋め込み画像の解像度（dpi、既定: 300）")
    parser.add_argument("--frame", type=int, default=1, help="[batch] 設定時の対象フレーム番号（1始まり）")
    parser.add_argument(
        "--embed",
        choices=VALID_PROOF_EMBEDS,
        default="auto",
        help="確認シート内の図の埋め込み形式（auto: pdf/svg指定時はベクター、png指定時はpng）",
    )
    args = parser.parse_args(argv)

    cfg_path = args.config.resolve()
    cfg = load_config(cfg_path)
    if cfg.get("layout") is not None:
        raise SystemExit(
            "エラー: 並列パネル（[layout]/[[panel]]）の proof シート出力は未対応です。"
            " 'felplot build' または 'felplot lint' を使用してください。"
        )
    paper = args.paper if args.paper is not None else ("slide-16x9" if cfg["preset"] == "slide-16x9" else "a4")

    if args.output is not None:
        out_pdf = args.output
    else:
        suffix = "_proof.pdf" if args.mode == "all" else f"_proof_{args.mode}.pdf"
        out_pdf = cfg_path.with_name(f"{cfg_path.stem}{suffix}")

    written_pdf, orig_lint, contrast_notes, resolved_embed = build_proofsheet(
        cfg=cfg,
        output_pdf=out_pdf,
        source_name=cfg_path.name,
        mode=args.mode,
        paper=paper,
        proof_dpi=args.dpi,
        frame_index=args.frame,
        embed=args.embed,
    )
    print(f"確認シートを出力しました: {written_pdf}（mode={args.mode}, paper={paper}, embed={resolved_embed}）")
    print(format_lint_report(orig_lint))
    if args.mode in ("all", "cvd") and contrast_notes:
        print("\n--- 配色・色覚チェックメモ ---")
        for note in contrast_notes:
            print(f"[{note['level']:<4}] {note['message']}")


def _run_import_gnuplot(argv: list[str]) -> None:
    from .import_gnuplot import import_gnuplot_file

    parser = argparse.ArgumentParser(
        prog="felplot import-gnuplot",
        description="gnuplot の .plt スクリプトを fig.toml へ変換します（未対応箇所は # TODO: コメントで出力）",
    )
    parser.add_argument("script", type=Path, help="変換元の .plt ファイル")
    parser.add_argument("-o", "--output", type=Path, default=None, help="出力先 fig.toml（省略時は同ディレクトリ）")
    args = parser.parse_args(argv)

    written, warnings = import_gnuplot_file(args.script, output_toml=args.output)
    print(f"変換が完了しました（生成ファイル: {len(written)} 件）:")
    for p in written:
        todos = _count_todos(p)
        todo_note = f"（# TODO: {todos} 件）" if todos > 0 else "（# TODO: なし）"
        print(f"  - {p} {todo_note}")
    if warnings:
        print("\n--- 変換時の注意 ---")
        for w in warnings:
            print(f"[INFO] {w}")
    if written:
        first = written[0]
        print(f"\n次の手順: '# TODO:' 箇所を確認した上で `felplot build {first}` または `felplot proof {first}` を実行してください。")


def _run_doctor(argv: list[str]) -> None:
    from .doctor import run_doctor

    parser = argparse.ArgumentParser(
        prog="felplot doctor",
        description="felplot の実行環境（Python / typst / フォント / オプションツール）を診断します",
    )
    parser.parse_args(argv)
    code = run_doctor()
    if code != 0:
        sys.exit(code)


def _dispatch_main() -> None:
    argv = sys.argv[1:]
    if argv:
        cmd = argv[0]
        if cmd == "batch":
            _run_batch(argv[1:])
            return
        if cmd == "build":
            _run_build(argv[1:])
            return
        if cmd == "lint":
            _run_lint(argv[1:])
            return
        if cmd == "template":
            _run_template(argv[1:])
            return
        if cmd == "params":
            _run_params(argv[1:])
            return
        if cmd == "proof":
            _run_proof(argv[1:])
            return
        if cmd == "import-gnuplot":
            _run_import_gnuplot(argv[1:])
            return
        if cmd == "doctor":
            _run_doctor(argv[1:])
            return

    epilog = (
        "サブコマンド:\n"
        "  felplot template [name] [-o fig.toml]         テンプレート一覧・出力・保存\n"
        "  felplot params [keyword...] [-s section]      fig.toml パラメータ検索\n"
        "  felplot build fig.toml [-o out.pdf] [--lint]  単発・並列パネルビルド（--lint で品質チェック）\n"
        "  felplot lint fig.toml [--frame 1]             出力上書きなしで品質チェックのみ\n"
        "  felplot batch fig.toml [-j 4] [--video a.mp4] 連番並列ビルド＋動画出力\n"
        "  felplot proof fig.toml [--mode all|size|cvd]  原寸・白黒・色弱確認シート\n"
        "  felplot import-gnuplot old.plt [-o fig.toml]  gnuplot .plt -> fig.toml 変換\n"
        "  felplot doctor                                実行環境の診断＋フォントキャッシュ更新\n"
    )
    parser = argparse.ArgumentParser(
        prog="felplot",
        description="fig.toml または単一データファイルから論文品質のグラフを生成します",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", type=Path, help="fig.toml または入力CSV/DATファイルのパス")
    parser.add_argument("-o", "--output", type=Path, default=None, help="出力ファイルのパス（.pdf/.svg/.png/.eps）")
    parser.add_argument("--x", default=None, help="CSV/DATモード: x軸の列名・列番号・'$1'式")
    parser.add_argument("--y", default=None, help="CSV/DATモード: y軸の列名・列番号・'$1'式")
    parser.add_argument("--xlabel", default="", help="CSV/DATモード: x軸ラベル（LaTeX数式可）")
    parser.add_argument("--ylabel", default="", help="CSV/DATモード: y軸ラベル（LaTeX数式可）")
    parser.add_argument("--xunit", default="", help="CSV/DATモード: x軸の単位（無次元なら '-'）")
    parser.add_argument("--yunit", default="", help="CSV/DATモード: y軸の単位（無次元なら '-'）")
    parser.add_argument("--xscale", default="linear", choices=("linear", "log"), help="CSV/DATモード: x軸スケール")
    parser.add_argument("--yscale", default="linear", choices=("linear", "log"), help="CSV/DATモード: y軸スケール")
    parser.add_argument("--grid", default="none", choices=("none", "major", "both"), help="CSV/DATモード: グリッド")
    parser.add_argument("--font-family", default=None, choices=("serif", "sans"), help="フォント系統")
    parser.add_argument("--math-mode", default=None, choices=("latex", "typst"), help="数式記法モード")
    parser.add_argument("--dpi", type=int, default=None, help="PNG出力解像度（dpi）")
    parser.add_argument("--lw", "--linewidth", dest="lw", type=float, default=None, help="線の太さ（pt）")
    parser.add_argument(
        "--delimiter",
        default=None,
        choices=("auto", "comma", "tab", "semicolon", "whitespace"),
        help="CSV/DATモード: 区切り文字（省略時は自動判定）",
    )
    parser.add_argument("--title", default=None, help="図のタイトル（LaTeX数式可）")
    parser.add_argument("--preset", default="paper-1col", help="プリセット（paper-1col / paper-2col / slide-16x9）")
    parser.add_argument("--lint", action="store_true", help="品質チェック（Linter）を実行して結果を表示")
    parser.add_argument("--refresh-fonts", action="store_true", help="Typst フォントキャッシュを再取得")
    args = parser.parse_args(argv)

    from .config import config_from_cli, load_config
    from .multiplot import build_multiplot
    from .render import _query_typst_fonts, build_figure

    if args.input.suffix.lower() == ".toml":
        cfg = load_config(args.input, output_override=args.output)
        if cfg.get("batch") is not None:
            from .batch import run_batch
            if args.output is not None:
                raise SystemExit(
                    "エラー: [batch] を含む設定では -o/--output を指定できません。"
                    "batch.output を編集するか、単発確認は 'felplot batch --frame-range 1' を使用してください。"
                )
            if args.refresh_fonts:
                _query_typst_fonts(force_refresh=True)
            code = run_batch(cfg, lint_override=True if args.lint else None)
            if code != 0:
                sys.exit(code)
            return
    else:
        out = args.output if args.output is not None else Path("out.pdf")
        cfg = config_from_cli(
            input_csv=args.input,
            output=out,
            x_col=args.x,
            y_col=args.y,
            xlabel=args.xlabel,
            ylabel=args.ylabel,
            xunit=args.xunit,
            yunit=args.yunit,
            preset=args.preset,
            xscale=args.xscale,
            yscale=args.yscale,
            grid=args.grid,
            font_family=args.font_family,
            math_mode=args.math_mode,
            png_dpi=args.dpi,
            line_width_pt=args.lw,
            delimiter=args.delimiter,
        )

    if args.title is not None:
        cfg["title"] = args.title

    fonts = _query_typst_fonts(force_refresh=True) if args.refresh_fonts else None
    do_lint = True if args.lint else bool(cfg.get("lint", False))
    if cfg.get("layout") is not None:
        written_paths, lint_msgs = build_multiplot(cfg, available_fonts=fonts, run_lint=do_lint)
    else:
        written_paths, lint_msgs = build_figure(cfg, available_fonts=fonts, run_lint=do_lint)
    _print_result(written_paths, lint_msgs, show_lint=do_lint)


def main() -> None:
    import os
    try:
        _dispatch_main()
    except KeyboardInterrupt:
        print("中断しました。", file=sys.stderr)
        sys.exit(130)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        if os.environ.get("FELPLOT_DEBUG") == "1":
            raise
        print(f"エラー: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("詳細トレースバックが必要な場合は `FELPLOT_DEBUG=1` を付けて再実行してください。", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()