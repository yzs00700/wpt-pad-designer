# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
from PyInstaller.building.splash import Splash

datas = []
binaries = []
hiddenimports = ['wpt_find_aedt']
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pythonnet')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('clr_loader')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['wpt_launcher.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# Native splash shown immediately at process start, before WebView2/pythonnet
# initialize. Closed from wpt_launcher._close_splash() once the window is up.
splash = Splash(
    'brand/splash.png',
    binaries=a.binaries,
    datas=a.datas,
    text_pos=None,
    text_size=12,
    minify_script=True,
    always_on_top=True,
)

exe = EXE(
    pyz,
    a.scripts,
    splash,
    [],
    name='WPT Pad',
    exclude_binaries=True,          # onedir: 依赖交给 COLLECT
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['brand/wpt.ico'],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    splash.binaries,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='WPT Pad',
)

# 说明：onedir 产物在 dist/WPT Pad/{WPT Pad.exe, _internal/}
# 运行时不会再解压到 %TEMP%\_MEI*，从根上消除清理失败弹窗。
# 仍必须保证 wpt_bridge.py / wpt-pad-designer.html / materials.json /
# wpt_projects.py / seed_projects 被复制到 exe 同级（由发布打包步骤负责）。
