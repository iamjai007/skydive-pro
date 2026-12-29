# Optional PyInstaller packaging specification for Skydive Pro (Windows/macOS)
# Build after all source tests pass:
#   .venv\Scripts\python.exe -m pip install pyinstaller
#   .venv\Scripts\pyinstaller.exe skydive_pro.spec
# Note: Packaged executables require re-granting OS permissions & code signing for distribution.

a = Analysis(
    ["src/skydive_pro/__main__.py"],
    pathex=["src"],
    binaries=[],
    datas=[],
    hiddenimports=[
        "keyring.backends.Windows",
        "keyring.backends.macOS",
        "google.genai",
        "PIL",
        "pydantic",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas", "scipy"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SkydivePro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="SkydivePro",
)
