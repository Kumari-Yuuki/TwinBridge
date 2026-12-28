# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

datas = []
binaries = []
hiddenimports = []

# ViGEmBus ViGEmClient.dll & data inside vgamepad
datas += collect_data_files("vgamepad")
datas += [
    ("assets/sponsor-wechat.png", "assets"),
    ("assets/sponsor-alipay.png", "assets"),
]
binaries += collect_dynamic_libs("vgamepad")
hiddenimports += collect_submodules("vgamepad")

# Bleak + WinRT native BLE projections
datas += collect_data_files("bleak")
hiddenimports += collect_submodules("bleak")
datas += collect_data_files("winrt")
binaries += collect_dynamic_libs("winrt")
hiddenimports += collect_submodules("winrt")

a = Analysis(
    ["gui_main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["sdl2", "sdl2dll", "tkinter", "matplotlib", "scipy"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Hyperion3PC",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
    icon="assets/hyperion3.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Hyperion3PC",
)
