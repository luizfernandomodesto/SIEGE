# PyInstaller: empacota o programa numa pasta dist/R6Rounds com tudo dentro
# (Python, OCR, OpenCV, ffmpeg, yt-dlp, Deno). Rode a partir da raiz do repositório:
#     pyinstaller --noconfirm packaging/r6rounds.spec
# Antes, packaging/fetch_tools.ps1 coloca ffmpeg.exe, yt-dlp.exe e deno.exe em build/tools.
import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # noqa: F821 - SPECPATH vem do PyInstaller
TOOLS = os.path.join(ROOT, "build", "tools")

datas, binaries, hiddenimports = [], [], []
for package in ("rapidocr_onnxruntime", "onnxruntime"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

datas.append((os.path.join(ROOT, "r6rounds", "assets"), os.path.join("r6rounds", "assets")))
# Ferramentas externas vão como arquivos comuns (não são analisadas pelo PyInstaller).
EXT = ".exe" if sys.platform == "win32" else ""
for tool in ("ffmpeg", "yt-dlp", "deno"):
    datas.append((os.path.join(TOOLS, tool + EXT), "tools"))

a = Analysis(  # noqa: F821
    [os.path.join(SPECPATH, "app.py")],  # noqa: F821
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["r6rounds.gui", "r6rounds.selftest"],
    excludes=["yt_dlp", "imageio_ffmpeg", "pytest", "matplotlib", "IPython", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="R6Rounds",
    console=False,
    icon=os.path.join(ROOT, "r6rounds", "assets", "r6rounds.ico"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="R6Rounds", upx=False)  # noqa: F821
