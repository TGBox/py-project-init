"""Tests for the main page: hook levels, dialogs, missing tools and the open button."""
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from py_project_init.core.launcher import LaunchResult
from py_project_init.ui.main_window import MainWindow

MODULE = "py_project_init.ui.main_window"


@pytest.fixture
def window(tmp_path: Path) -> Iterator[MainWindow]:
    app = QApplication.instance() or QApplication([])
    with (
        patch(f"{MODULE}.load_github_token", return_value=""),
        patch(f"{MODULE}.load_gitlab_token", return_value=""),
        patch(f"{MODULE}.save_github_token", return_value=True),
        patch(f"{MODULE}.save_gitlab_token", return_value=True),
        patch(f"{MODULE}.delete_github_token"),
        patch(f"{MODULE}.delete_gitlab_token"),
        patch(f"{MODULE}.shutil.which", side_effect=lambda name: f"/bin/{name}"),
    ):
        win = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
        win.show()
        app.processEvents()
        yield win
        win.close()


def _choose_level(window: MainWindow, level: str) -> None:
    index = window.hook_level_combo.findData(level)
    window.hook_level_combo.setCurrentIndex(index)
    window.hook_level_combo.activated.emit(index)


def _select_template(window: MainWindow, template_id: str) -> None:
    index = window.template_combo.findData(template_id)
    assert index >= 0
    window.template_combo.setCurrentIndex(index)
    QApplication.processEvents()


def test_default_level_is_strict_and_matches_the_previous_defaults(window: MainWindow) -> None:
    context = window._collect_context()
    assert window.hook_level_combo.currentData() == "strict"
    assert set(context["selected_git_hooks"]) == {
        hook["id"] for hook in window.template_manager.get_available_hooks() if hook["default"]
    }
    for key in ("enable_git_hooks", "enable_git_tags", "enable_smart_tests", "enable_markdown_lint", "enable_json_lint"):
        assert context[key] is True


def test_basic_level_leaves_main_unprotected(window: MainWindow, tmp_path: Path) -> None:
    _choose_level(window, "basic")
    window.name_input.setText("demo")
    context = window._collect_context()
    assert "pre-commit" in context["selected_git_hooks"]
    assert not {"pre-push", "pre-rebase"} & set(context["selected_git_hooks"])

    target = tmp_path / "demo"
    window.template_manager.generate(target, "empty-project", context, log_callback=lambda _: None)
    assert (target / ".git/hooks/pre-commit").is_file()
    assert not (target / ".git/hooks/pre-push").exists()
    assert "protectmaincommit = false" in (target / ".git/config").read_text(encoding="utf-8")


def test_no_hooks_level(window: MainWindow) -> None:
    _choose_level(window, "none")
    assert window._collect_context()["enable_git_hooks"] is False
    # Turning the hooks back on in the details starts with the default selection
    window.git_hooks_enable_cb.setChecked(True)
    assert window.hook_level_combo.currentData() == "strict"


def test_single_change_becomes_own_selection_and_is_not_stored(window: MainWindow) -> None:
    _choose_level(window, "basic")
    window.hook_checkboxes["commit-msg"].setChecked(False)
    assert window.hook_level_combo.currentData() == "custom"
    window.hook_checkboxes["commit-msg"].setChecked(True)
    assert window.hook_level_combo.currentData() == "basic"

    window.git_build_exe_cb.setChecked(True)
    assert window.hook_level_combo.currentData() == "custom"
    window._reload_templates()
    assert window.git_build_exe_cb.isChecked()
    window.reset_for_new_project()
    assert window.hook_level_combo.currentData() == "basic"
    assert not window.git_build_exe_cb.isChecked()


def test_own_selection_opens_the_details(window: MainWindow) -> None:
    _choose_level(window, "custom")
    assert window.details_dialog.isVisible()
    assert window.details_tabs.currentIndex() == 0
    # Nothing was changed, so the level shows again what is really set
    window.details_dialog.accept()
    assert window.hook_level_combo.currentData() == "strict"


def test_level_belongs_to_the_profile_and_survives_restart(window: MainWindow) -> None:
    _choose_level(window, "none")
    window._switch_profile("arbeit")
    assert window.hook_level_combo.currentData() == "strict"
    _choose_level(window, "basic")
    window._switch_profile("privat")
    assert window.hook_level_combo.currentData() == "none"
    window._switch_profile("arbeit")
    window.close()

    restarted = MainWindow(settings=window.settings)
    assert restarted.hook_level_combo.currentData() == "basic"
    restarted.close()


def test_profile_switch_keeps_the_own_selection_of_the_project(window: MainWindow) -> None:
    window.git_custom_test_cb.setChecked(True)
    window.git_test_cmd_input.setText("pytest -q")
    window._switch_profile("arbeit")
    assert window.git_test_cmd_input.text() == "pytest -q"
    assert window._collect_context()["test_cmd"] == "pytest -q"


def test_only_tools_missing_for_the_template_are_offered(window: MainWindow) -> None:
    with patch(f"{MODULE}.shutil.which", side_effect=lambda name: None if name in {"cargo", "uv"} else name):
        window._refresh_tool_status()
    assert not window.missing_tools_box.isVisible()
    _select_template(window, "python-cli")
    assert list(window.missing_tool_buttons) == ["uv"]
    assert window.missing_tools_box.isVisible()
    _select_template(window, "rust-cli")
    assert list(window.missing_tool_buttons) == ["cargo"]
    _select_template(window, "go-app")
    assert not window.missing_tools_box.isVisible()

    _select_template(window, "rust-cli")
    with patch(f"{MODULE}.ToolInstallDialog") as dialog:
        window.missing_tool_buttons["cargo"].click()
    dialog.assert_called_once_with("cargo", parent=window)


def test_only_recommended_agent_rules_are_listed(window: MainWindow) -> None:
    _select_template(window, "python-cli")
    hidden = window.agent_rule_checkboxes["unity_csharp_standards"].parentWidget()
    assert hidden.isHidden()
    assert not window.agent_rule_checkboxes["python_standards"].parentWidget().isHidden()
    window.agent_show_all_cb.setChecked(True)
    assert not hidden.isHidden()


def test_missing_token_leads_to_the_settings(window: MainWindow, tmp_path: Path) -> None:
    window.name_input.setText("demo")
    window.path_input.setText(str(tmp_path))
    window.remote_gitlab_rb.setChecked(True)
    assert window.remote_status_label.text() == "⚠ Server fehlt"
    with patch.object(QMessageBox, "warning"):
        window._start_generation()
    assert window.settings_dialog.isVisible()
    assert window.settings_tabs.currentIndex() == 1

    window.gitlab_url_input.setText("https://gitlab.example.com")
    assert window.remote_status_label.text() == "⚠ Token fehlt"
    window.gitlab_token_input.setText("secret")
    assert window.remote_status_label.text() == "✔ Eingerichtet"
    window.settings_dialog.accept()
    assert window.settings.value("gitlab_url") == "https://gitlab.example.com"


def test_return_key_in_dialogs_triggers_no_button(window: MainWindow) -> None:
    window._open_settings(1)
    window.gitlab_url_input.setFocus()
    with patch.object(QMessageBox, "warning") as warning:
        QTest.keyClick(window.gitlab_url_input, Qt.Key.Key_Return)
    warning.assert_not_called()
    assert window.settings_dialog.isVisible()
    window.settings_dialog.accept()

    window._open_details(2)
    window.script_name_input.setText("hello")
    window.script_cmd_input.setText("echo hello")
    QTest.keyClick(window.script_cmd_input, Qt.Key.Key_Return)
    assert window._get_custom_scripts_dict() == {"hello": "echo hello"}


def test_log_appears_only_with_content(window: MainWindow) -> None:
    assert not window.log_box.isVisible()
    window.run_btn.click()  # name is missing
    assert window.log_box.isVisible()
    assert "Bitte Name" in window.log_view.toPlainText()
    window.log_view.clear()
    assert not window.log_box.isVisible()


def test_open_button_uses_the_preferred_target(window: MainWindow, tmp_path: Path) -> None:
    with (
        patch.object(QMessageBox, "information"),
        patch(f"{MODULE}.launch_project", return_value=LaunchResult(True, "OK")) as launch,
    ):
        window._on_generation_finished(True, str(tmp_path), False)
        assert "Explorer" in window.open_btn.text()
        window.launch_actions["cursor"].trigger()
        assert "Cursor" in window.open_btn.text()
        window.open_btn.click()
        assert [call.args[0] for call in launch.call_args_list] == ["cursor", "cursor"]
        window.auto_open_combo.setCurrentIndex(window.auto_open_combo.findData("vscode"))
        assert "VS Code" in window.open_btn.text()


@pytest.mark.parametrize("template_id", ["empty-project", "python-cli", "python-gui", "dotnet-app", "web-frontend"])
def test_main_page_needs_no_scrolling_at_default_size(window: MainWindow, template_id: str) -> None:
    window.resize(1080, 800)
    window.remote_gitlab_rb.setChecked(True)
    _select_template(window, template_id)
    QApplication.processEvents()
    assert window.main_scroll.verticalScrollBar().maximum() == 0
