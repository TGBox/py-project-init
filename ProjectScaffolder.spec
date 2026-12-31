# -*- mode: python ; coding: utf-8 -*-
from datetime import datetime
from pathlib import Path
import re
import sys
import tomllib

import PyInstaller.config


def _build_version_info():
    """Builds Windows VSVersionInfo dynamically from pyproject.toml."""
    if sys.platform != "win32":
        return None

    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    project = {}
    pyproject_path = Path("pyproject.toml")
    if pyproject_path.is_file():
        with pyproject_path.open("rb") as fp:
            project = (tomllib.load(fp)).get("project", {}) or {}

    version_str = str(project.get("version") or "0.1.0").strip()
    description = str(project.get("description") or "ProjectScaffolder").strip()
    authors = project.get("authors") or []
    author_name = ""
    author_email = ""
    if authors and isinstance(authors[0], dict):
        author_name = str(authors[0].get("name") or "").strip()
        author_email = str(authors[0].get("email") or "").strip()
    elif authors and isinstance(authors[0], str):
        author_name = authors[0].strip()

    license_raw = project.get("license")
    license_text = ""
    if isinstance(license_raw, dict):
        license_text = str(license_raw.get("text") or license_raw.get("file") or "").strip()
    elif isinstance(license_raw, str):
        license_text = license_raw.strip()

    nums = [int(n) for n in re.findall(r"\d+", version_str)[:4]]
    while len(nums) < 4:
        nums.append(0)
    vers_tuple = (nums[0], nums[1], nums[2], nums[3])
    file_version = ".".join(str(n) for n in vers_tuple)

    year = datetime.now().year
    holder = author_name or "ProjectScaffolder"
    legal_copyright = f"© {year} {holder} ({license_text})" if license_text else f"© {year} {holder}"
    comments = " – ".join(p for p in (license_text, author_email) if p)

    entries = [
        StringStruct("CompanyName", holder),
        StringStruct("FileDescription", description),
        StringStruct("FileVersion", file_version),
        StringStruct("InternalName", "py_project_init"),
        StringStruct("LegalCopyright", legal_copyright),
        StringStruct("OriginalFilename", "ProjectScaffolder.exe"),
        StringStruct("ProductName", "ProjectScaffolder"),
        StringStruct("ProductVersion", version_str),
    ]
    if comments:
        entries.append(StringStruct("Comments", comments))

    return VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=vers_tuple,
            prodvers=vers_tuple,
            mask=0x3F,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo([StringTable("040904B0", entries)]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )


version_info = _build_version_info()

# Keine Nachfrage beim Überschreiben bestehender Builds
PyInstaller.config.CONF['noconfirm'] = True

a = Analysis(
    ['src/py_project_init/ui/main_window.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('templates', 'templates'),
        ('assets', 'assets'),
        ('hooks', 'hooks'),
    ],
    hiddenimports=['keyring.backends.Windows', 'PySide6.QtSvg', 'resvg_py'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ProjectScaffolder',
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
    icon=['assets/ProjectScaffolder.ico'],
    version=version_info,
)
