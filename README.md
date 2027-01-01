## felplot v0.2.0 インストール手順

### 1. Typst の導入（未導入の場合）
- macOS: `brew install typst`
- Windows: `winget install Typst.Typst`
- Linux: GitHub Releases (typst/typst) 等からバイナリを配置

確認: `typst --version`

### 2. felplot のインストール（Python 3.10 以上）
各自の OS に合う `.whl` を `pip install` してください。

- Apple Silicon Mac (M1/M2/M3/M4):
  `pip install "https://github.com/fel-koki/felplot/releases/download/v0.2.0/felplot-0.2.0-cp310-abi3-macosx_11_0_arm64.whl"`
- Intel Mac:
  `pip install "https://github.com/fel-koki/felplot/releases/download/v0.2.0/felplot-0.2.0-cp310-abi3-macosx_11_0_x86_64.whl"`
- Linux (x86_64):
  `pip install "felplot-0.2.0-cp310-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"`
- Windows (x64):
  `pip install "felplot-0.2.0-cp310-abi3-win_amd64.whl"`


### 3. 動作確認
```bash
felplot --help
python3 -c "import _felplot_rs as rs; print(len([n for n in dir(rs) if not n.startswith('_')]))"
