"""Tests for the Firefox and Chrome extension templates."""
import json
import re
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from py_project_init.core.generator import TemplateManager
from py_project_init.ui.main_window import MainWindow

MANAGER = TemplateManager(Path(__file__).resolve().parent.parent / "templates")
TEMPLATES = ("firefox-extension", "chrome-extension")
NASTY_TEXT = 'Mit "Zitat", \\ und </title><b>'


def _preview(template_id: str, **overrides) -> dict[str, str]:
    context = {"project_name": "Mein-Addon", "project_slug": "mein_addon", "ui_type": "popup"} | overrides
    files = MANAGER.preview(template_id, context)
    return {path: entry["content"] for path, entry in files.items() if not entry["is_dir"]}


def _manifest(files: dict[str, str]) -> dict:
    return json.loads(files["static/manifest.json"])


@pytest.mark.parametrize("template_id", TEMPLATES)
def test_options_control_files_manifest_and_build(template_id: str) -> None:
    minimal = _preview(template_id)
    assert not {"src/content.ts", "src/options.ts", "static/options.html", ".github/workflows/ci.yml"} & set(minimal)
    assert not {"permissions", "content_scripts", "options_ui"} & set(_manifest(minimal))
    assert "src/content.ts" not in minimal["esbuild.mjs"] and "src/options.ts" not in minimal["esbuild.mjs"]
    assert "storage" not in minimal["src/background.ts"].replace("state in storage", "")

    full = _preview(template_id, content_script=True, options_page=True, github_actions=True)
    assert {"src/content.ts", "src/options.ts", "static/options.html", ".github/workflows/ci.yml"} <= set(full)
    manifest = _manifest(full)
    assert manifest["permissions"] == ["storage"]
    assert manifest["options_ui"]["page"] == "options.html"
    assert manifest["content_scripts"][0]["js"] == ["content.js"]
    assert "src/content.ts" in full["esbuild.mjs"] and "src/options.ts" in full["esbuild.mjs"]


def test_background_and_sidebar_match_the_browser() -> None:
    firefox = _preview("firefox-extension", ui_type="sidebar")
    manifest = _manifest(firefox)
    assert manifest["background"] == {"scripts": ["background.js"]}
    assert manifest["sidebar_action"]["default_panel"] == "panel.html"
    assert "default_popup" not in manifest["action"]
    assert "browser.sidebarAction.toggle()" in firefox["src/background.ts"]

    chrome = _preview("chrome-extension", ui_type="sidebar", options_page=True)
    manifest = _manifest(chrome)
    assert manifest["background"] == {"service_worker": "background.js"}
    assert manifest["side_panel"] == {"default_path": "panel.html"}
    assert manifest["permissions"] == ["storage", "sidePanel"]
    assert "default_popup" not in manifest["action"]
    assert "chrome.sidePanel.setPanelBehavior" in chrome["src/background.ts"]


@pytest.mark.parametrize("author", ["", "Müller & Söhne", "x" * 200])
def test_firefox_id_and_data_collection_are_valid(author: str) -> None:
    gecko = _manifest(_preview("firefox-extension", author=author))["browser_specific_settings"]["gecko"]
    assert re.fullmatch(r"[a-zA-Z0-9-._]*@[a-zA-Z0-9-._]+", gecko["id"])
    assert len(gecko["id"]) <= 80
    assert gecko["data_collection_permissions"] == {"required": ["none"]}


def test_chrome_description_respects_store_limit() -> None:
    assert len(_manifest(_preview("chrome-extension", description='"ä' * 100))["description"]) == 132
    assert _manifest(_preview("chrome-extension", description="Kurz"))["description"] == "Kurz"


@pytest.mark.parametrize("template_id", TEMPLATES)
def test_special_characters_keep_files_valid(template_id: str) -> None:
    files = _preview(template_id, description=NASTY_TEXT, author=NASTY_TEXT, options_page=True)
    assert _manifest(files)["description"] == NASTY_TEXT
    package = json.loads(files["package.json"])
    assert package["description"] == package["author"] == NASTY_TEXT


@pytest.mark.parametrize("template_id", TEMPLATES)
def test_icon_is_written_in_all_sizes_of_the_manifest(template_id: str, tmp_path: Path) -> None:
    image = QImage(64, 64, QImage.Format_ARGB32)
    image.fill(QColor("red"))
    icon = tmp_path / "icon.png"
    assert image.save(str(icon))
    assert "icons" not in _manifest(_preview(template_id))

    from py_project_init.core.icon_utils import write_project_icon_files

    files = _preview(template_id, app_icon_path=str(icon))
    icons = _manifest(files)["icons"]
    assert _manifest(files)["action"]["default_icon"] == icons
    write_project_icon_files(icon, tmp_path / "out", template_id, "Mein-Addon", log_callback=lambda _: None)
    for size, path in icons.items():
        assert f"static/{path}" in files
        assert QImage(str(tmp_path / "out" / "static" / path)).width() == int(size)


@pytest.mark.parametrize("template_id", TEMPLATES)
def test_recommended_scripts_match_the_template(template_id: str) -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        recommended = window._get_recommended_scripts(template_id)
    finally:
        window.deleteLater()
    scripts = json.loads(_preview(template_id)["package.json"])["scripts"]
    assert recommended.items() <= scripts.items()


def test_agent_rule_is_recommended_for_browser_extensions_only() -> None:
    for template_id in TEMPLATES:
        assert "browser_extension_guidelines" in MANAGER.get_recommended_agent_configs(template_id, "TypeScript")["rules"]
    assert "browser_extension_guidelines" not in MANAGER.get_recommended_agent_configs("node-ts", "TypeScript")["rules"]
