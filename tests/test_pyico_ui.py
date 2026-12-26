"""UI and MainWindow integration tests for the embedded pyIco icon generator dialog."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog, QDialog, QFileDialog, QMessageBox

from py_project_init.core.icon_utils import validate_icon_path
from py_project_init.core.pyico.processor import PRESET_FAVICON
from py_project_init.ui.main_window import MainWindow
from py_project_init.ui.pyico_dialog import PyIcoDialog
from py_project_init.ui.pyico_widgets import pil_to_qimage, qimage_to_pil


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    return QApplication([])


def test_pil_qimage_roundtrip() -> None:
    src = Image.new("RGBA", (32, 24), (12, 128, 250, 200))
    qimg = pil_to_qimage(src)
    restored = qimage_to_pil(qimg)
    assert restored.size == (32, 24)
    assert restored.getpixel((10, 10)) == (12, 128, 250, 200)


def test_pyico_dialog_create_and_adopt(qt_app: QApplication, tmp_path: Path) -> None:
    dialog = PyIcoDialog(suggested_name="demo-app", output_dir=tmp_path)
    try:
        assert not dialog._btn_export_cta.isEnabled()
        assert not dialog._btn_save_as_toolbar.isEnabled()

        sample = Image.new("RGBA", (160, 160), (255, 255, 255, 255))
        draw = ImageDraw.Draw(sample)
        draw.rectangle((40, 40, 120, 120), fill=(16, 185, 129, 255))

        dialog.load_image(sample, source_name="sample.png")
        assert dialog._btn_export_cta.isEnabled()
        assert dialog._btn_save_as_toolbar.isEnabled()
        assert dialog._btn_export_cta.objectName() == "primaryExportButton"

        dialog._combo_bg_mode.setCurrentIndex(dialog._combo_bg_mode.findData("corners"))
        dialog._combo_shape.setCurrentIndex(dialog._combo_shape.findData("squircle"))
        dialog._check_backplate.setChecked(True)
        dialog._check_stroke.setChecked(True)
        dialog._combo_preset.setCurrentIndex(dialog._combo_preset.findData("favicon"))
        dialog._update_preview_now()

        dialog._btn_export_cta.click()

        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.exported_icon_path is not None
        assert dialog.exported_icon_path.parent == tmp_path
        assert dialog.exported_icon_path.name.startswith("demo-app_")
        assert dialog.exported_icon_path.suffix == ".ico"
        assert dialog.exported_icon_path.is_file()
        assert validate_icon_path(dialog.exported_icon_path) == (True, "")

        with Image.open(dialog.exported_icon_path) as ico:
            assert sorted(ico.info.get("sizes", set())) == [(s, s) for s in PRESET_FAVICON]
    finally:
        dialog.close()


def test_pyico_dialog_save_as(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom_target = tmp_path / "custom_dir" / "my_icon"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (str(custom_target), "Windows Icon (*.ico)"),
    )

    dialog = PyIcoDialog(suggested_name="save-as-app", output_dir=tmp_path)
    try:
        sample = Image.new("RGBA", (128, 128), (59, 130, 246, 255))
        dialog.load_image(sample, source_name="src.png")
        dialog._btn_save_as_toolbar.click()

        expected = custom_target.with_suffix(".ico")
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.exported_icon_path == expected
        assert expected.is_file()
        assert validate_icon_path(expected) == (True, "")
    finally:
        dialog.close()


def test_pyico_dialog_svg_color_override_and_clipboard(
    qt_app: QApplication, tmp_path: Path
) -> None:
    svg_text = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect x="8" y="8" width="48" height="48" fill="currentColor"/>'
        "</svg>"
    )
    svg_path = tmp_path / "icon.svg"
    svg_path.write_text(svg_text, encoding="utf-8")

    dialog = PyIcoDialog(output_dir=tmp_path)
    try:
        assert not dialog._style_form.isRowVisible(dialog._svg_color_container)
        assert dialog.load_file(svg_path) is True
        assert dialog._style_form.isRowVisible(dialog._svg_color_container)

        dialog._svg_color = (0, 220, 0, 255)
        dialog._check_svg_color.setChecked(True)
        assert dialog._source_image is not None
        r, g, b, a = dialog._source_image.getpixel((512, 512))
        assert a == 255 and g > 200 and r < 30 and b < 30

        # Switching to raster hides SVG row again
        dialog.load_image(Image.new("RGBA", (64, 64), (10, 20, 30, 255)), source_name="r.png")
        assert not dialog._style_form.isRowVisible(dialog._svg_color_container)

        # Paste SVG markup from clipboard
        qt_app.clipboard().setText(svg_text)
        assert dialog.paste_from_clipboard() is True
        assert dialog._style_form.isRowVisible(dialog._svg_color_container)
    finally:
        dialog.close()


def test_pyico_dialog_recolor_region_by_clicking(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen = QColor(30, 60, 220)
    monkeypatch.setattr(QColorDialog, "getColor", lambda *args, **kwargs: chosen)

    sample = Image.new("RGBA", (400, 400), (255, 255, 255, 255))
    draw = ImageDraw.Draw(sample)
    draw.rectangle((40, 40, 160, 360), fill=(220, 30, 30, 255))
    draw.rectangle((240, 40, 360, 360), fill=(220, 30, 30, 255))

    dialog = PyIcoDialog(output_dir=tmp_path)
    try:
        dialog.show()
        dialog.load_image(sample)
        dialog._slider_padding.setValue(0)
        dialog._btn_recolor_pick.click()
        dialog._update_preview_now()
        dialog._canvas.grab()
        rect = dialog._canvas._image_rect
        pos = QPoint(
            rect.x() + int(0.25 * rect.width()),
            rect.y() + int(0.5 * rect.height()),
        )
        QTest.mouseClick(dialog._canvas, Qt.MouseButton.LeftButton, pos=pos)

        assert len(dialog._recolor_rules) == 1
        assert not dialog._btn_recolor_pick.isChecked()

        out = tmp_path / "recolor.ico"
        dialog.export_to_path(out)
        with Image.open(out) as ico:
            rgb = ico.convert("RGB")
        assert rgb.getpixel((64, 128)) == (30, 60, 220)
        assert rgb.getpixel((192, 128)) == (220, 30, 30)
    finally:
        dialog.close()


def test_pyico_dialog_fullscreen_and_escape_handling(
    qt_app: QApplication, tmp_path: Path
) -> None:
    dialog = PyIcoDialog(output_dir=tmp_path)
    try:
        dialog.show()
        dialog.load_image(Image.new("RGBA", (64, 64), (10, 20, 30, 255)))
        assert not dialog.isFullScreen()

        dialog.toggle_fullscreen()
        assert dialog._action_fullscreen.isChecked()
        dialog.toggle_fullscreen()
        assert not dialog._action_fullscreen.isChecked()

        # Escape cancels active pipette before rejecting the dialog
        dialog._action_pipette.setChecked(True)
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        assert not dialog._action_pipette.isChecked()
        assert dialog.result() == 0

        # Escape also cancels active recolor pick mode
        dialog._btn_recolor_pick.setChecked(True)
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        assert not dialog._btn_recolor_pick.isChecked()
        assert dialog.result() == 0
    finally:
        dialog.close()


def test_pyico_dialog_initial_image_preload_and_corrupt_silent(
    qt_app: QApplication, tmp_path: Path
) -> None:
    valid_png = tmp_path / "preload.png"
    Image.new("RGBA", (64, 64), (99, 102, 241, 255)).save(valid_png)

    dialog_ok = PyIcoDialog(initial_image_path=valid_png, output_dir=tmp_path)
    try:
        assert dialog_ok._source_image is not None
        assert dialog_ok._source_name == "preload.png"
    finally:
        dialog_ok.close()

    corrupt_png = tmp_path / "corrupt.png"
    corrupt_png.write_bytes(b"not-a-valid-image")

    with patch.object(QMessageBox, "critical") as mock_critical:
        dialog_bad = PyIcoDialog(initial_image_path=corrupt_png, output_dir=tmp_path)
        try:
            assert dialog_bad._source_image is None
            mock_critical.assert_not_called()
            assert "konnte nicht vorgeladen werden" in dialog_bad.statusBar().currentMessage()
        finally:
            dialog_bad.close()


def _make_main_window(tmp_path: Path) -> MainWindow:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    with (
        patch("py_project_init.ui.main_window.load_github_token", return_value=""),
        patch("py_project_init.ui.main_window.load_gitlab_token", return_value=""),
    ):
        return MainWindow(settings=settings)


def test_main_window_pyico_button_placement_and_integration(
    qt_app: QApplication, tmp_path: Path
) -> None:
    window = _make_main_window(tmp_path)
    try:
        # Verify pyIco button is placed directly next to browse button in the same layout
        assert hasattr(window, "icon_pyico_btn")
        assert hasattr(window, "pyico_action")
        assert window.icon_pyico_btn.parent() is window.icon_browse_btn.parent()
        # Check layout order in the parent's widget tree via geometry after show
        window.show()
        qt_app.processEvents()
        assert window.icon_pyico_btn.pos().x() > window.icon_browse_btn.pos().x()
        assert abs(window.icon_pyico_btn.pos().y() - window.icon_browse_btn.pos().y()) <= 4

        created_ico = tmp_path / "generated.ico"
        sample = Image.new("RGBA", (128, 128), (16, 185, 129, 255))
        from py_project_init.core.pyico.processor import IconConfig, export_ico

        export_ico(sample, created_ico, IconConfig(sizes=(16, 32, 256)))

        # Simulate accepted PyIcoDialog
        class _AcceptedDialog:
            def __init__(self, **_kwargs):
                self.exported_icon_path = created_ico

            def exec(self) -> int:
                return QDialog.DialogCode.Accepted

        with patch("py_project_init.ui.main_window.PyIcoDialog", _AcceptedDialog):
            window.icon_pyico_btn.click()

        assert window.icon_path_input.text() == str(created_ico)
        assert window.icon_clear_btn.isEnabled()
        assert window.icon_error_label.isHidden()
        assert not window.icon_preview_label.pixmap().isNull()
        assert window._collect_context()["app_icon_path"] == str(created_ico)

        # Verify generated icon installs into a new project via TemplateManager
        target_dir = tmp_path / "new_project"
        context = window._collect_context()
        context["project_name"] = "demo-pyico"
        context["project_slug"] = "demo_pyico"
        window.template_manager.generate(target_dir, "python-gui", context)
        assert (target_dir / "assets" / "demo-pyico.ico").is_file()
        assert (target_dir / "assets" / "demo-pyico.png").is_file()

        # Cancelled dialog leaves icon_path_input unchanged
        class _CancelledDialog:
            def __init__(self, **_kwargs):
                self.exported_icon_path = None

            def exec(self) -> int:
                return QDialog.DialogCode.Rejected

        with patch("py_project_init.ui.main_window.PyIcoDialog", _CancelledDialog):
            window.icon_pyico_btn.click()
        assert window.icon_path_input.text() == str(created_ico)

        # Overwriting the exact same path still triggers _on_icon_path_changed
        with (
            patch("py_project_init.ui.main_window.PyIcoDialog", _AcceptedDialog),
            patch.object(window, "_on_icon_path_changed") as mock_refresh,
        ):
            window.icon_pyico_btn.click()
            mock_refresh.assert_called_once_with(str(created_ico))
    finally:
        window.close()
        window.settings.sync()
