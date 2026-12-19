#!/usr/bin/env python3
"""由 CI 注入的版本生成 PyInstaller 版本资源与运行时 version.txt。

用法：python desktop/shared/gen_build_version.py "1.2.0"（或设环境变量 NIUCAP_VERSION）
输出：build/version.txt、build/version_info.txt（Windows EXE 版本信息）
"""
import os
import re
import sys


def version_tuple(v: str):
    """取 semver 数字段成 4 元组；dev 后缀（-dev+sha）只影响字符串，不参与数字。"""
    core = v.split("-", 1)[0].split("+", 1)[0]
    nums = []
    for part in core.split(".")[:4]:
        m = re.match(r"\d+", part.strip())
        nums.append(min(65535, int(m.group(0))) if m else 0)
    while len(nums) < 4:
        nums.append(0)
    return tuple(nums[:4])


def main():
    version = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("NIUCAP_VERSION") or "").strip()
    if not version:
        version = "0.0.0-dev"
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out = os.path.join(root, "build")
    os.makedirs(out, exist_ok=True)

    with open(os.path.join(out, "version.txt"), "w", encoding="utf-8") as f:
        f.write(version + "\n")

    a, b, c, d = version_tuple(version)
    ver = version.replace("\\", "\\\\").replace('"', '\\"')
    info = f'''# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({a}, {b}, {c}, {d}),
    prodvers=({a}, {b}, {c}, {d}),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(u'040904B0', [
        StringStruct(u'CompanyName', u'NiuCap'),
        StringStruct(u'FileDescription', u'NiuCap'),
        StringStruct(u'FileVersion', u'{ver}'),
        StringStruct(u'InternalName', u'NiuCap'),
        StringStruct(u'OriginalFilename', u'NiuCap.exe'),
        StringStruct(u'ProductName', u'NiuCap'),
        StringStruct(u'ProductVersion', u'{ver}'),
      ])
    ]),
    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])
  ]
)
'''
    with open(os.path.join(out, "version_info.txt"), "w", encoding="utf-8") as f:
        f.write(info)
    print(f"[version] {version} -> filevers=({a},{b},{c},{d})")


if __name__ == "__main__":
    main()
