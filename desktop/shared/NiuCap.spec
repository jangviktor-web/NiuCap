# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置 —— 由 .github/workflows/build-desktop.yml 调用。

用法：pyinstaller desktop/shared/NiuCap.spec --noconfirm
产物：dist/NiuCap/（onedir，方便签名与 Inno Setup 封装）

构建前由 desktop/shared/gen_build_version.py 生成 build/version.txt 与 build/version_info.txt，
版本号来自 CI 注入（tag / workflow_dispatch 输入 / 0.0.0-dev+短SHA）。
"""
import os
import re
import sys

from PyInstaller.utils.hooks import collect_all

_SPEC_DIR = os.path.abspath(globals().get("SPECPATH") or os.path.dirname(SPEC))
_REPO_ROOT = os.path.dirname(os.path.dirname(_SPEC_DIR))   # desktop/shared -> 仓库根

def _repo(*parts):
    return os.path.join(_REPO_ROOT, *parts)

def _desktop(*parts):
    return os.path.join(_SPEC_DIR, *parts)

# 前端单页应用随包携带；web/ 在冻结态由 sys._MEIPASS 定位
# 桌面专用文件全部从 desktop/ 下取；在线应用文件只读取不修改
datas = [
    (_repo("web"), "web"),
    # app.py / scheduler.py 会 import scripts/ 下的这两个模块（在函数内动态导入），
    # 按数据文件带到 _MEIPASS/scripts，运行期由 server 代码把该目录加入 sys.path
    (_repo("scripts", "health_check.py"), "scripts"),
    (_repo("scripts", "sync_bars.py"), "scripts"),
    # 指数成分股种子池（沪深300/中证500/中证1000/中证2000，共 3800 只）：
    # 桌面首次启动由 desktop_entry 复制到用户数据目录，避免全新安装行情为空
    (_desktop("seed", "index_pools.json"), "seed"),
]

# 运行时版本信息（供更新检查对比）；仅在构建生成后存在
_VERSION_TXT = os.path.join(_REPO_ROOT, "build", "version.txt")
if os.path.exists(_VERSION_TXT):
    datas.append((_VERSION_TXT, "."))

# 这些依赖在源码里按可用性降级导入，静态分析抓不到，显式列出。
# 打包机上若没装，PyInstaller 只警告不失败，桌面版自动降级到腾讯源。
hiddenimports = [
    "eltdx", "quantalib", "pytdx",
    "uvicorn", "fastapi",
    "webview",                      # 内嵌窗口，动态选择平台后端
]

binaries = []

# eltdx 等包含原生扩展（eltdx/_native.pyd）与 JSON 资源（tdx_server.json 等），
# 且在函数内动态 import（importlib.import_module），PyInstaller 静态分析抓不到；
# 用 collect_all 把 datas/binaries/hiddenimports 一并收进来，否则冻结态连不上 eltdx。
for _pkg in ("eltdx", "quantalib", "pytdx"):
    try:
        _d, _b, _h = collect_all(_pkg)
        datas += _d
        binaries += _b
        hiddenimports += _h
    except Exception as _e:
        print(f"[spec] collect_all({_pkg}) 跳过：{_e}")
hiddenimports.append("eltdx._native")

# 桌面包瘦身：排除用不到的标准库与云数据库驱动（冒烟测试兜底验证不影响运行）。
# pymysql 仅 TICK_DB_HOST 云数据库模式使用，桌面默认 SQLite 不需要；
# 若桌面用户需要连云数据库，可从源码运行或另行安装。
excludes = [
    "tkinter", "_tkinter", "tcl", "tk",
    "test", "unittest", "pydoc", "pydoc_data",
    "lib2to3", "ensurepip", "idlelib", "turtledemo", "turtle",
    "venv", "distutils", "setuptools", "pip", "wheel",
    "pymysql",
]

a = Analysis(
    [_desktop("desktop_entry.py")],
    pathex=[_repo("server")],   # server/*.py 按裸名导入
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

_VERSION_INFO = os.path.join(_REPO_ROOT, "build", "version_info.txt")

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NiuCap",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                  # 关 UPX：避免杀毒误报/SmartScreen，Inno 已 lzma2 压缩
    console=False,              # 无黑框；日志写数据目录
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    icon={"win32": _repo("desktop", "windows", "logo.ico"),
          "darwin": _repo("desktop", "macos", "logo.icns")}.get(sys.platform),  # 与 README 同款图标
    version=_VERSION_INFO if os.path.exists(_VERSION_INFO) else None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NiuCap",
)

# macOS: 生成带 .icns 图标的 NiuCap.app bundle（dmg 打包这个 .app）
if sys.platform == "darwin":
    _bundle_version = "0.0.0"
    if os.path.exists(_VERSION_TXT):
        try:
            with open(_VERSION_TXT, encoding="utf-8") as _vf:
                _raw_ver = _vf.read().strip()
            _m = re.match(r"\d+(?:\.\d+){0,2}", _raw_ver)
            if _m:
                _bundle_version = _m.group(0)
        except OSError:
            pass
    app = BUNDLE(
        coll,
        name="NiuCap.app",
        icon=_repo("desktop", "macos", "logo.icns"),
        bundle_identifier="com.niucap.desktop",
        version=_bundle_version,
        info_plist={
            "CFBundleDisplayName": "NiuCap",
            "CFBundleName": "NiuCap",
            "CFBundleShortVersionString": _bundle_version,
            "NSHighResolutionCapable": True,
        },
    )
