"""Utilities for validating, converting, and installing optional application icons."""

from __future__ import annotations

import os
import re
import struct
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter

SUPPORTED_ICON_EXTENSIONS = (
    ".ico",
    ".png",
    ".svg",
    ".icns",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".webp",
)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
ANDROID_MIPMAP_SIZES: dict[str, int] = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}
BROWSER_EXTENSION_TEMPLATES = ("chrome-extension", "firefox-extension")
BROWSER_ICON_SIZES = (16, 32, 48, 128)
ICON_FILE_DIALOG_FILTER = (
    "Icon- & Bilddateien (*.ico *.png *.svg *.icns *.jpg *.jpeg *.bmp *.webp);;"
    "ICO-Icons (*.ico);;"
    "PNG-Bilder (*.png);;"
    "SVG-Vektorgrafiken (*.svg);;"
    "Alle Dateien (*)"
)


_INVALID_ICON_NAME_CHARS = re.compile(r"[^a-zA-Z0-9_-]+")


def get_generated_icons_dir() -> Path:
    """Returns the persistent directory where pyIco-generated icons are stored."""
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            return Path(local_app_data) / "PyProjectInit" / "generated_icons"
        return Path.home() / ".py-project-init" / "generated_icons"
    return Path.home() / ".local" / "share" / "py-project-init" / "generated_icons"


def build_generated_icon_path(
    name_hint: str = "icon",
    output_dir: Path | None = None,
    timestamp: str | None = None,
) -> Path:
    """Builds a unique, sanitized .ico output path inside the managed icons directory."""
    target_dir = output_dir if output_dir is not None else get_generated_icons_dir()
    raw_name = (name_hint or "").strip()
    stem = Path(raw_name).stem if raw_name else "icon"
    sanitized = _INVALID_ICON_NAME_CHARS.sub("_", stem).strip("_-")
    if not sanitized:
        sanitized = "icon"
    sanitized = sanitized[:64]

    ts = timestamp if timestamp is not None else datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = target_dir / f"{sanitized}_{ts}.ico"
    if not candidate.exists():
        return candidate

    counter = 2
    while True:
        candidate = target_dir / f"{sanitized}_{ts}_{counter}.ico"
        if not candidate.exists():
            return candidate
        counter += 1


def _safe_project_name(project_name: str) -> str:
    return (project_name or "app").strip() or "app"


def compute_unity_icon_guid(project_name: str) -> str:
    """Computes a deterministic Unity asset GUID for the project's generated icon."""
    return uuid.uuid5(
        uuid.NAMESPACE_DNS,
        f"py-project-init.unity-icon.{_safe_project_name(project_name)}",
    ).hex


def load_best_qimage(icon_path: Path, target_size: int = 256) -> QImage:
    """Loads an image or icon file, selecting the largest frame for multi-size formats."""
    reader = QImageReader(str(icon_path))
    try:
        ext = icon_path.suffix.lower()

        if ext in (".svg", ".svgz"):
            reader.setScaledSize(QSize(target_size, target_size))
            image = reader.read()
        else:
            frame_count = reader.imageCount()
            if frame_count > 1:
                best_index = 0
                best_area = -1
                for idx in range(frame_count):
                    if reader.jumpToImage(idx):
                        size = reader.size()
                        area = size.width() * size.height() if size.isValid() else 0
                        if area > best_area:
                            best_area = area
                            best_index = idx
                reader.jumpToImage(best_index)
            image = reader.read()
    finally:
        device = reader.device()
        if device is not None and device.isOpen():
            device.close()

    if image.isNull():
        return QImage()
    return image.convertToFormat(QImage.Format.Format_RGBA8888)


def validate_icon_path(icon_path: str | Path | None) -> tuple[bool, str]:
    """Validates an optional icon path and returns (is_valid, german_error_message)."""
    if icon_path is None:
        return True, ""
    raw = str(icon_path).strip()
    if not raw:
        return True, ""

    path = Path(raw)
    if not path.exists() or not path.is_file():
        return False, "Die ausgewählte Icon-Datei existiert nicht."

    ext = path.suffix.lower()
    if ext not in SUPPORTED_ICON_EXTENSIONS:
        supported = ", ".join(SUPPORTED_ICON_EXTENSIONS)
        return False, f"Nicht unterstütztes Icon-Format '{ext}'. Unterstützt: {supported}"

    image = load_best_qimage(path)
    if image.isNull():
        return (
            False,
            "Die ausgewählte Datei konnte nicht als gültiges Bild oder Icon gelesen werden.",
        )

    return True, ""


def build_png_bytes(image: QImage, size: int | None = None) -> bytes:
    """Encodes a QImage as PNG bytes, optionally centered on a transparent square canvas."""
    if image.isNull():
        raise ValueError("Bilddaten sind leer oder ungültig.")

    if size is not None:
        canvas = QImage(size, size, QImage.Format.Format_RGBA8888)
        canvas.fill(Qt.GlobalColor.transparent)
        scaled = image.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter = QPainter(canvas)
        offset_x = (size - scaled.width()) // 2
        offset_y = (size - scaled.height()) // 2
        painter.drawImage(offset_x, offset_y, scaled)
        painter.end()
        target = canvas
    else:
        target = image

    byte_array = QByteArray()
    buffer = QBuffer(byte_array)
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("PNG-Puffer konnte nicht geöffnet werden.")
    try:
        if not target.save(buffer, "PNG"):
            raise RuntimeError("PNG-Kodierung ist fehlgeschlagen.")
    finally:
        buffer.close()
    return bytes(byte_array.data())


def build_ico_bytes(image: QImage, sizes: tuple[int, ...] = ICO_SIZES) -> bytes:
    """Packs a multi-resolution Windows ICO containing PNG-encoded frames."""
    if image.isNull():
        raise ValueError("Bilddaten sind leer oder ungültig.")

    frames: list[tuple[int, bytes]] = [(s, build_png_bytes(image, s)) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)

    directory_entries: list[bytes] = []
    payloads: list[bytes] = []
    for size, png_data in frames:
        width_byte = size if size < 256 else 0
        height_byte = size if size < 256 else 0
        directory_entries.append(
            struct.pack(
                "<BBBBHHII",
                width_byte,
                height_byte,
                0,
                0,
                1,
                32,
                len(png_data),
                offset,
            )
        )
        payloads.append(png_data)
        offset += len(png_data)

    return header + b"".join(directory_entries) + b"".join(payloads)


def compute_icon_context(
    icon_path: str | Path | None,
    template_id: str,
    project_name: str,
) -> dict[str, Any]:
    """Computes Jinja2 template context variables describing the optional app icon."""
    ctx: dict[str, Any] = {
        "has_app_icon": False,
        "app_icon_path": "",
        "app_icon_ico": "",
        "app_icon_png": "",
        "app_icon_favicon": "",
        "app_icon_favicon_type": "",
        "app_icon_godot_path": "icon.svg",
        "unity_icon_guid": "",
    }

    if icon_path is None:
        return ctx
    raw = str(icon_path).strip()
    if not raw:
        return ctx

    safe_name = _safe_project_name(project_name)
    ext = Path(raw).suffix.lower()

    ctx["has_app_icon"] = True
    ctx["app_icon_path"] = raw

    if template_id in ("python-gui", "python-game"):
        ctx["app_icon_ico"] = f"assets/{safe_name}.ico"
        ctx["app_icon_png"] = f"assets/{safe_name}.png"
    elif template_id in ("python-cli", "dotnet-app", "rust-gui", "rust-game", "rust-cli"):
        ctx["app_icon_ico"] = f"assets/{safe_name}.ico"
    elif template_id == "godot-game":
        ctx["app_icon_ico"] = f"assets/{safe_name}.ico"
        if ext == ".svg":
            ctx["app_icon_godot_path"] = "icon.svg"
        else:
            ctx["app_icon_png"] = f"assets/{safe_name}.png"
            ctx["app_icon_godot_path"] = f"assets/{safe_name}.png"
    elif template_id in ("android-app", "android-game"):
        ctx["app_icon_png"] = "app/src/main/res/mipmap-xxxhdpi/ic_launcher.png"
    elif template_id in ("web-frontend", "ghostscript-wasm", "web-fullstack"):
        if ext == ".svg":
            ctx["app_icon_favicon"] = "/favicon.svg"
            ctx["app_icon_favicon_type"] = "image/svg+xml"
        else:
            ctx["app_icon_favicon"] = "/favicon.ico"
            ctx["app_icon_favicon_type"] = "image/x-icon"
    elif template_id == "vscode-extension":
        ctx["app_icon_png"] = f"assets/{safe_name}.png"
    elif template_id in BROWSER_EXTENSION_TEMPLATES:
        ctx["app_icon_png"] = "static/icons/icon-128.png"
    elif template_id == "cpp-juce-vst":
        ctx["app_icon_png"] = f"assets/{safe_name}.png"
        ctx["app_icon_ico"] = f"assets/{safe_name}.ico"
    elif template_id == "unity-game":
        ctx["app_icon_png"] = f"Assets/Sprites/{safe_name}_icon.png"
        ctx["unity_icon_guid"] = compute_unity_icon_guid(project_name)
    else:
        ctx["app_icon_ico"] = f"assets/{safe_name}.ico"
        if ext in (".png", ".svg"):
            ctx["app_icon_png"] = f"assets/{safe_name}{ext}"

    return ctx


def _unity_texture_meta_content(guid: str | None = None) -> str:
    """Returns a minimal valid Unity TextureImporter .meta file."""
    asset_guid = guid or uuid.uuid4().hex
    return (
        "fileFormatVersion: 2\n"
        f"guid: {asset_guid}\n"
        "TextureImporter:\n"
        "  internalIDToNameTable: []\n"
        "  externalObjects: {}\n"
        "  serializedVersion: 12\n"
        "  mipmaps:\n"
        "    mipMapMode: 0\n"
        "    enableMipMap: 0\n"
        "  isReadable: 0\n"
        "  textureType: 8\n"
        "  spriteMode: 1\n"
        "  alphaIsTransparency: 1\n"
        "  userData: \n"
        "  assetBundleName: \n"
        "  assetBundleVariant: \n"
    )


def get_planned_icon_entries(
    source_path: Path,
    template_id: str,
    project_name: str,
) -> dict[str, str]:
    """Returns a mapping of relative POSIX paths to descriptions for icon preview."""
    safe_name = _safe_project_name(project_name)
    ext = source_path.suffix.lower()
    entries: dict[str, str] = {}

    if template_id in ("python-gui", "python-game"):
        entries[f"assets/{safe_name}.ico"] = "App-Icon (ICO, Multi-Resolution)"
        entries[f"assets/{safe_name}.png"] = "App-Icon (PNG, 256×256)"
    elif template_id in ("python-cli", "dotnet-app", "rust-gui", "rust-game", "rust-cli"):
        entries[f"assets/{safe_name}.ico"] = "App-Icon (ICO, Multi-Resolution)"
    elif template_id == "godot-game":
        if ext == ".svg":
            entries["icon.svg"] = "Godot App-Icon (SVG)"
        else:
            entries[f"assets/{safe_name}.png"] = "Godot App-Icon (PNG, 256×256)"
        entries[f"assets/{safe_name}.ico"] = "App-Icon (ICO, Multi-Resolution)"
    elif template_id in ("android-app", "android-game"):
        for mipmap_dir, size in ANDROID_MIPMAP_SIZES.items():
            entries[f"app/src/main/res/{mipmap_dir}/ic_launcher.png"] = (
                f"Android Launcher-Icon ({size}×{size} PNG)"
            )
    elif template_id in ("web-frontend", "ghostscript-wasm"):
        entries["public/favicon.ico"] = "Web Favicon (ICO, Multi-Resolution)"
        if ext == ".svg":
            entries["public/favicon.svg"] = "Web Favicon (SVG)"
        else:
            entries["public/favicon.png"] = "Web App-Icon (PNG, 256×256)"
    elif template_id == "web-fullstack":
        entries["frontend/public/favicon.ico"] = "Web Favicon (ICO, Multi-Resolution)"
        if ext == ".svg":
            entries["frontend/public/favicon.svg"] = "Web Favicon (SVG)"
        else:
            entries["frontend/public/favicon.png"] = "Web App-Icon (PNG, 256×256)"
    elif template_id == "vscode-extension":
        entries[f"assets/{safe_name}.png"] = "Extension-Icon (PNG, 256×256)"
    elif template_id in BROWSER_EXTENSION_TEMPLATES:
        for size in BROWSER_ICON_SIZES:
            entries[f"static/icons/icon-{size}.png"] = f"Erweiterungs-Icon ({size}×{size} PNG)"
    elif template_id == "cpp-juce-vst":
        entries[f"assets/{safe_name}.png"] = "Plugin-Icon (PNG, 256×256)"
        entries[f"assets/{safe_name}.ico"] = "App-Icon (ICO, Multi-Resolution)"
    elif template_id == "unity-game":
        rel_png = f"Assets/Sprites/{safe_name}_icon.png"
        entries[rel_png] = "Unity App-Icon (PNG, 256×256)"
        entries[f"{rel_png}.meta"] = "Unity Meta-Datei (TextureImporter)"
    else:
        entries[f"assets/{safe_name}.ico"] = "App-Icon (ICO, Multi-Resolution)"
        if ext in (".png", ".svg"):
            entries[f"assets/{safe_name}{ext}"] = f"App-Icon ({ext.lstrip('.').upper()})"

    return entries


def _write_ico(dst: Path, source_path: Path, source_ext: str, cached_image: QImage) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if source_ext == ".ico":
        dst.write_bytes(source_path.read_bytes())
    else:
        dst.write_bytes(build_ico_bytes(cached_image))


def _write_png(dst: Path, cached_image: QImage, size: int = 256) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(build_png_bytes(cached_image, size=size))


def _write_svg(dst: Path, source_path: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(source_path.read_bytes())


def write_project_icon_files(
    source_path: Path,
    target_dir: Path,
    template_id: str,
    project_name: str,
    log_callback=print,
) -> list[Path]:
    """Converts and writes the optional app icon files into the generated project."""
    valid, error_msg = validate_icon_path(source_path)
    if not valid:
        raise ValueError(error_msg)

    safe_name = _safe_project_name(project_name)
    ext = source_path.suffix.lower()
    image = load_best_qimage(source_path)
    if image.isNull():
        raise ValueError(
            "Die ausgewählte Datei konnte nicht als gültiges Bild oder Icon gelesen werden."
        )

    written: list[Path] = []

    def _record(dst: Path) -> None:
        written.append(dst)
        rel = dst.relative_to(target_dir).as_posix()
        log_callback(f"App-Icon angelegt: {rel}")

    if template_id in ("python-gui", "python-game"):
        ico_dst = target_dir / "assets" / f"{safe_name}.ico"
        png_dst = target_dir / "assets" / f"{safe_name}.png"
        _write_ico(ico_dst, source_path, ext, image)
        _record(ico_dst)
        _write_png(png_dst, image, 256)
        _record(png_dst)
    elif template_id in ("python-cli", "dotnet-app", "rust-gui", "rust-game", "rust-cli"):
        ico_dst = target_dir / "assets" / f"{safe_name}.ico"
        _write_ico(ico_dst, source_path, ext, image)
        _record(ico_dst)
    elif template_id == "godot-game":
        if ext == ".svg":
            svg_dst = target_dir / "icon.svg"
            _write_svg(svg_dst, source_path)
            _record(svg_dst)
        else:
            png_dst = target_dir / "assets" / f"{safe_name}.png"
            _write_png(png_dst, image, 256)
            _record(png_dst)
        ico_dst = target_dir / "assets" / f"{safe_name}.ico"
        _write_ico(ico_dst, source_path, ext, image)
        _record(ico_dst)
    elif template_id in ("android-app", "android-game"):
        for mipmap_dir, size in ANDROID_MIPMAP_SIZES.items():
            dst = target_dir / "app" / "src" / "main" / "res" / mipmap_dir / "ic_launcher.png"
            _write_png(dst, image, size)
            _record(dst)
    elif template_id in ("web-frontend", "ghostscript-wasm"):
        public_dir = target_dir / "public"
        ico_dst = public_dir / "favicon.ico"
        _write_ico(ico_dst, source_path, ext, image)
        _record(ico_dst)
        if ext == ".svg":
            svg_dst = public_dir / "favicon.svg"
            _write_svg(svg_dst, source_path)
            _record(svg_dst)
        else:
            png_dst = public_dir / "favicon.png"
            _write_png(png_dst, image, 256)
            _record(png_dst)
    elif template_id == "web-fullstack":
        public_dir = target_dir / "frontend" / "public"
        ico_dst = public_dir / "favicon.ico"
        _write_ico(ico_dst, source_path, ext, image)
        _record(ico_dst)
        if ext == ".svg":
            svg_dst = public_dir / "favicon.svg"
            _write_svg(svg_dst, source_path)
            _record(svg_dst)
        else:
            png_dst = public_dir / "favicon.png"
            _write_png(png_dst, image, 256)
            _record(png_dst)
    elif template_id == "vscode-extension":
        png_dst = target_dir / "assets" / f"{safe_name}.png"
        _write_png(png_dst, image, 256)
        _record(png_dst)
    elif template_id in BROWSER_EXTENSION_TEMPLATES:
        for size in BROWSER_ICON_SIZES:
            dst = target_dir / "static" / "icons" / f"icon-{size}.png"
            _write_png(dst, image, size)
            _record(dst)
    elif template_id == "cpp-juce-vst":
        png_dst = target_dir / "assets" / f"{safe_name}.png"
        ico_dst = target_dir / "assets" / f"{safe_name}.ico"
        _write_png(png_dst, image, 256)
        _record(png_dst)
        _write_ico(ico_dst, source_path, ext, image)
        _record(ico_dst)
    elif template_id == "unity-game":
        png_dst = target_dir / "Assets" / "Sprites" / f"{safe_name}_icon.png"
        meta_dst = target_dir / "Assets" / "Sprites" / f"{safe_name}_icon.png.meta"
        _write_png(png_dst, image, 256)
        _record(png_dst)
        meta_dst.parent.mkdir(parents=True, exist_ok=True)
        meta_dst.write_text(
            _unity_texture_meta_content(guid=compute_unity_icon_guid(project_name)),
            encoding="utf-8",
        )
        _record(meta_dst)
    else:
        ico_dst = target_dir / "assets" / f"{safe_name}.ico"
        _write_ico(ico_dst, source_path, ext, image)
        _record(ico_dst)
        if ext == ".png":
            png_dst = target_dir / "assets" / f"{safe_name}.png"
            _write_png(png_dst, image, 256)
            _record(png_dst)
        elif ext == ".svg":
            svg_dst = target_dir / "assets" / f"{safe_name}.svg"
            _write_svg(svg_dst, source_path)
            _record(svg_dst)

    return written
