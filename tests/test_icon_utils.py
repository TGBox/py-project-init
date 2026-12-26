"""Unit tests for optional application icon validation, conversion, and installation."""

import os
import struct
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QImageReader

from py_project_init.core.icon_utils import (
    ANDROID_MIPMAP_SIZES,
    ICO_SIZES,
    build_ico_bytes,
    build_png_bytes,
    compute_icon_context,
    get_planned_icon_entries,
    load_best_qimage,
    validate_icon_path,
    write_project_icon_files,
)


def _create_sample_png(path: Path, width: int = 128, height: int = 64) -> Path:
    img = QImage(width, height, QImage.Format.Format_RGBA8888)
    img.fill(QColor(60, 140, 240, 255))
    assert img.save(str(path), "PNG")
    return path


class TestIconUtils(unittest.TestCase):
    def setUp(self) -> None:
        self.base_dir = Path(__file__).resolve().parent.parent
        self.sample_ico = self.base_dir / "assets" / "ProjectScaffolder.ico"
        self.sample_svg = self.base_dir / "templates" / "godot-game" / "icon.svg"

    def test_validate_icon_path(self) -> None:
        """Validates empty, valid, missing, directory, unsupported, and corrupt icon paths."""
        self.assertEqual(validate_icon_path(None), (True, ""))
        self.assertEqual(validate_icon_path(""), (True, ""))
        self.assertEqual(validate_icon_path("   "), (True, ""))
        self.assertEqual(validate_icon_path(self.sample_ico), (True, ""))
        self.assertEqual(validate_icon_path(self.sample_svg), (True, ""))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            png_path = _create_sample_png(tmp_path / "logo.png")
            self.assertEqual(validate_icon_path(png_path), (True, ""))

            ok, err = validate_icon_path(tmp_path / "does_not_exist.ico")
            self.assertFalse(ok)
            self.assertIn("existiert nicht", err)

            ok, err = validate_icon_path(tmp_path)
            self.assertFalse(ok)
            self.assertIn("existiert nicht", err)

            txt_file = tmp_path / "notes.txt"
            txt_file.write_text("not an icon", encoding="utf-8")
            ok, err = validate_icon_path(txt_file)
            self.assertFalse(ok)
            self.assertIn("Nicht unterstütztes Icon-Format", err)

            corrupt_png = tmp_path / "corrupt.png"
            corrupt_png.write_bytes(b"definitely not a png")
            ok, err = validate_icon_path(corrupt_png)
            self.assertFalse(ok)
            self.assertIn("gültiges Bild", err)

    def test_load_best_qimage_picks_largest_ico_frame_and_renders_svg(self) -> None:
        """Ensures multi-frame ICO selects largest frame and SVG renders at requested size."""
        ico_img = load_best_qimage(self.sample_ico)
        self.assertFalse(ico_img.isNull())
        self.assertEqual(ico_img.size(), QSize(256, 256))

        svg_img = load_best_qimage(self.sample_svg, target_size=256)
        self.assertFalse(svg_img.isNull())
        self.assertEqual(svg_img.size(), QSize(256, 256))

    def test_build_png_and_ico_bytes(self) -> None:
        """Ensures PNG centering and multi-resolution PNG-in-ICO encoding are valid."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_png = _create_sample_png(tmp_path / "wide.png", width=200, height=100)
            image = load_best_qimage(src_png)

            png_bytes = build_png_bytes(image, size=128)
            png_out = tmp_path / "square.png"
            png_out.write_bytes(png_bytes)
            loaded_png = QImage(str(png_out))
            self.assertFalse(loaded_png.isNull())
            self.assertEqual(loaded_png.size(), QSize(128, 128))

            ico_bytes = build_ico_bytes(image)
            reserved, img_type, count = struct.unpack_from("<HHH", ico_bytes, 0)
            self.assertEqual((reserved, img_type, count), (0, 1, len(ICO_SIZES)))

            ico_out = tmp_path / "multi.ico"
            ico_out.write_bytes(ico_bytes)
            reader = QImageReader(str(ico_out))
            frame_count = reader.imageCount()
            device = reader.device()
            if device is not None and device.isOpen():
                device.close()
            del reader
            self.assertEqual(frame_count, len(ICO_SIZES))
            self.assertEqual(load_best_qimage(ico_out).size(), QSize(256, 256))

    def test_compute_icon_context_defaults_and_templates(self) -> None:
        """Checks computed template context flags and paths with and without icons."""
        empty_ctx = compute_icon_context("", "python-gui", "MyApp")
        self.assertFalse(empty_ctx["has_app_icon"])
        self.assertEqual(empty_ctx["app_icon_ico"], "")
        self.assertEqual(empty_ctx["app_icon_godot_path"], "icon.svg")

        gui_ctx = compute_icon_context(self.sample_ico, "python-gui", "MyApp")
        self.assertTrue(gui_ctx["has_app_icon"])
        self.assertEqual(gui_ctx["app_icon_ico"], "assets/MyApp.ico")
        self.assertEqual(gui_ctx["app_icon_png"], "assets/MyApp.png")

        web_svg_ctx = compute_icon_context(self.sample_svg, "web-frontend", "MyWeb")
        self.assertEqual(web_svg_ctx["app_icon_favicon"], "/favicon.svg")
        self.assertEqual(web_svg_ctx["app_icon_favicon_type"], "image/svg+xml")

        web_ico_ctx = compute_icon_context(self.sample_ico, "web-fullstack", "MyFull")
        self.assertEqual(web_ico_ctx["app_icon_favicon"], "/favicon.ico")
        self.assertEqual(web_ico_ctx["app_icon_favicon_type"], "image/x-icon")

        godot_png_ctx = compute_icon_context("logo.png", "godot-game", "MyGame")
        self.assertEqual(godot_png_ctx["app_icon_godot_path"], "assets/MyGame.png")

        godot_svg_ctx = compute_icon_context(self.sample_svg, "godot-game", "MyGame")
        self.assertEqual(godot_svg_ctx["app_icon_godot_path"], "icon.svg")

        unity_ctx = compute_icon_context(self.sample_ico, "unity-game", "MyUnity")
        self.assertEqual(unity_ctx["app_icon_png"], "Assets/Sprites/MyUnity_icon.png")

    def test_write_project_icon_files_preserves_and_converts(self) -> None:
        """Verifies exact output files and formats for multiple template types."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            png_src = _create_sample_png(tmp_path / "src_logo.png", width=128, height=128)

            # 1. python-gui with .ico preserves original .ico bytes verbatim
            gui_dir = tmp_path / "py_gui"
            logs: list[str] = []
            written = write_project_icon_files(
                self.sample_ico, gui_dir, "python-gui", "DemoGui", log_callback=logs.append
            )
            self.assertEqual(len(written), 2)
            self.assertEqual((gui_dir / "assets" / "DemoGui.ico").read_bytes(), self.sample_ico.read_bytes())
            self.assertTrue((gui_dir / "assets" / "DemoGui.png").is_file())
            self.assertEqual(len(logs), 2)

            # 2. python-cli with .png converts to multi-resolution .ico
            cli_dir = tmp_path / "py_cli"
            write_project_icon_files(png_src, cli_dir, "python-cli", "DemoCli", log_callback=lambda _m: None)
            cli_ico = cli_dir / "assets" / "DemoCli.ico"
            self.assertTrue(cli_ico.is_file())
            self.assertEqual(QImageReader(str(cli_ico)).imageCount(), len(ICO_SIZES))

            # 3. godot-game with .svg preserves icon.svg and creates .ico
            godot_dir = tmp_path / "godot"
            write_project_icon_files(
                self.sample_svg, godot_dir, "godot-game", "DemoGodot", log_callback=lambda _m: None
            )
            self.assertEqual((godot_dir / "icon.svg").read_bytes(), self.sample_svg.read_bytes())
            self.assertTrue((godot_dir / "assets" / "DemoGodot.ico").is_file())

            # 4. android-app writes all 5 mipmap densities
            android_dir = tmp_path / "android"
            write_project_icon_files(
                png_src, android_dir, "android-app", "DemoAndroid", log_callback=lambda _m: None
            )
            for mipmap_dir, expected_size in ANDROID_MIPMAP_SIZES.items():
                icon_file = android_dir / "app" / "src" / "main" / "res" / mipmap_dir / "ic_launcher.png"
                self.assertTrue(icon_file.is_file(), f"Missing {icon_file}")
                loaded = QImage(str(icon_file))
                self.assertEqual(loaded.size(), QSize(expected_size, expected_size))

            # 5. unity-game writes Assets/Sprites/<name>_icon.png and .meta (no lowercase assets/)
            unity_dir = tmp_path / "unity"
            write_project_icon_files(
                png_src, unity_dir, "unity-game", "DemoUnity", log_callback=lambda _m: None
            )
            unity_png = unity_dir / "Assets" / "Sprites" / "DemoUnity_icon.png"
            unity_meta = unity_dir / "Assets" / "Sprites" / "DemoUnity_icon.png.meta"
            self.assertTrue(unity_png.is_file())
            self.assertTrue(unity_meta.is_file())
            meta_text = unity_meta.read_text(encoding="utf-8")
            self.assertIn("TextureImporter:", meta_text)
            self.assertIn("guid:", meta_text)
            self.assertEqual(
                sorted(get_planned_icon_entries(png_src, "unity-game", "DemoUnity").keys()),
                [
                    "Assets/Sprites/DemoUnity_icon.png",
                    "Assets/Sprites/DemoUnity_icon.png.meta",
                ],
            )


if __name__ == "__main__":
    unittest.main()
