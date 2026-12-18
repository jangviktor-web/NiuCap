# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置 —— 由 .github/workflows/build-desktop.yml 调用。

用法：pyinstaller NiuCap.spec --noconfirm
产物：dist/NiuCap/（onedir，方便签名与 Inno Setup 封装）
"""
# 前端单页应用随包携带；web/ 在冻结态由 sys._MEIPASS 定位
datas = [("web", "web")]

# 这些依赖在源码里按可用性降级导入，静态分析抓不到，显式列出。
# 打包机上若没装，PyInstaller 只警告不失败，桌面版自动降级到腾讯源。
hiddenimports = [
    "eltdx", "quantalib", "pytdx",
    "pymysql", "uvicorn", "fastapi",
    "webview",                      # 内嵌窗口，动态选择平台后端
]

a = Analysis(
    ["desktop_entry.py"],
    pathex=["server"],          # server/*.py 按裸名导入
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],                # 保留标准库全量，避免动态 import 漏收
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NiuCap",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,              # 无黑框；日志写数据目录
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    icon="docs/logo.ico",       # 与 README 同款图标
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="NiuCap",
)
