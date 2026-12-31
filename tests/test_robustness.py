"""Tests for special characters, template options, script handling, cancelling and name checks."""
import itertools
import json
import shlex
import sys
import threading
import time
import tomllib
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from py_project_init.cli import run_cli
from py_project_init.core.generator import TemplateManager
from py_project_init.core.github import load_token
from py_project_init.core.naming import folder_name_error, is_entry_point, is_reserved_windows_name
from py_project_init.ui import main_window as mw
from py_project_init.ui.main_window import GenerateWorker, MainWindow

MODULE = "py_project_init.ui.main_window"
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
MANAGER = TemplateManager(TEMPLATES_DIR)
NASTY = 'Tool "Support" für C:\\neu & <b>{x}</b> `${y}`'
AUTHOR = 'Max "Mäx" \\ Muster'


def _context(**extra: object) -> dict:
    return {
        "project_name": "demo-tool",
        "project_slug": "demo_tool",
        "description": NASTY,
        "author": AUTHOR,
        "author_email": "max@example.invalid",
        "license": "MIT",
        "language": "",
        "custom_scripts": {},
        **extra,
    }


def _variants(template_id: str) -> Iterator[dict]:
    """Yields the option values for every combination of the template's drop-downs."""
    options = MANAGER.templates[template_id].get("options", [])
    base = {o["id"]: True if o.get("type", "bool") == "bool" else o.get("default") for o in options}
    selects = [o for o in options if o.get("type") == "select"]
    for combo in itertools.product(*([c["value"] for c in o["choices"]] for o in selects)):
        yield base | dict(zip((o["id"] for o in selects), combo))


@pytest.mark.parametrize("template_id", sorted(MANAGER.templates))
def test_special_characters_keep_generated_files_valid(template_id: str) -> None:
    for options in _variants(template_id):
        for path, entry in MANAGER.preview(template_id, _context(**options)).items():
            content = entry["content"]
            if entry["is_dir"] or content is None:
                continue
            assert not content.startswith("# Fehler beim Rendern"), (path, content)
            if path.endswith(".toml"):
                data = tomllib.loads(content)
                section = data.get("project") or data.get("package") or {}
                if path in ("pyproject.toml", "Cargo.toml"):
                    assert section["description"] == NASTY
                    assert AUTHOR in str(section["authors"][0]) or section["authors"][0]["name"] == AUTHOR
            elif path == "package.json" or path.startswith(".vscode/"):
                data = json.loads(content)
                if path == "package.json" and "description" in data:
                    assert data["description"] == NASTY
            elif path.endswith((".yml", ".yaml")):
                list(yaml.safe_load_all(content))
            elif path.endswith(".py"):
                compile(content, path, "exec")
            elif path.endswith((".tsx", ".vue", ".svelte", "ui.ts")):
                assert "<b>" not in content
                assert "${y}" not in content


@pytest.mark.parametrize("template_id", sorted(MANAGER.templates))
def test_every_checkbox_changes_more_than_the_readme(template_id: str) -> None:
    options = MANAGER.templates[template_id].get("options", [])
    defaults = {o["id"]: o.get("default") for o in options}
    for option in options:
        if option.get("type", "bool") != "bool":
            continue
        on, off = (
            {
                path: entry["content"]
                for path, entry in MANAGER.preview(
                    template_id, _context(**(defaults | {option["id"]: value}))
                ).items()
                if path != "README.md"
            }
            for value in (True, False)
        )
        assert on != off, option["id"]


@pytest.mark.parametrize("template_id", ["python-cli", "python-gui", "python-game", "python-tui", "python-fastapi"])
def test_shell_commands_never_reach_project_scripts(template_id: str) -> None:
    scripts = {"fmt": "ruff format .", "report": "src.tools:lint_code", "bad name": "src.main:main"}
    files = MANAGER.preview(template_id, _context(custom_scripts=scripts))
    written = tomllib.loads(files["pyproject.toml"]["content"])["project"]["scripts"]
    assert written["report"] == "src.tools:lint_code"
    assert "fmt" not in written and "bad name" not in written
    assert all(is_entry_point(command) for command in written.values())


def test_node_scripts_keep_quotes() -> None:
    files = MANAGER.preview("node-ts", _context(custom_scripts={"say": 'echo "a\\b"'}))
    assert json.loads(files["package.json"]["content"])["scripts"]["say"] == 'echo "a\\b"'


def test_reserved_names() -> None:
    for name in ("con", "AUX", "nul", "com1", "LPT9", "nul.txt"):
        assert is_reserved_windows_name(name)
        assert folder_name_error(name)
    for name in ("console", "com10", "auxiliary", "my-tool"):
        assert folder_name_error(name) == ""
    assert folder_name_error("..") and folder_name_error("C:\\temp\\x")


def test_cli_rejects_reserved_name(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(["nul", "--path", str(tmp_path)]) == 1
    assert "reserviert" in capsys.readouterr().err
    assert not any(tmp_path.iterdir())


def test_enterprise_server_gets_its_own_env_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "public")
    monkeypatch.setenv("GH_ENTERPRISE_TOKEN", "enterprise")
    assert load_token("https://github.com") == "public"
    assert load_token("https://github.firma.test") == "enterprise"


# ── Cancelling ──────────────────────────────────────────────────────────────


@pytest.fixture
def slow_manager(tmp_path: Path) -> TemplateManager:
    """A template whose last step runs far longer than any test should take."""
    template = tmp_path / "tpl" / "slow"
    template.mkdir(parents=True)
    (template / "file.txt").write_text("x", encoding="utf-8")
    sleeper = tmp_path / "sleeper.py"
    sleeper.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    # Hooks run as a list with shell=True: Windows needs separate arguments, POSIX a single string
    command = [sys.executable, str(sleeper)]
    if sys.platform != "win32":
        command = [shlex.join(command)]
    (template / "template.yaml").write_text(
        yaml.safe_dump({"name": "Slow", "hooks": {"post_create": [command]}}), encoding="utf-8"
    )
    return TemplateManager(tmp_path / "tpl", hooks_dir=tmp_path / "none")


def _cancel_during_hook(manager: TemplateManager, target: Path) -> tuple[float, list[str]]:
    cancelled = threading.Event()
    log: list[str] = []

    def _log(message: str) -> None:
        log.append(message)
        if message.startswith("Führe Hook aus"):
            threading.Timer(0.3, cancelled.set).start()

    start = time.monotonic()
    with pytest.raises(InterruptedError):
        manager.generate(target, "slow", _context(), log_callback=_log, is_cancelled=cancelled.is_set)
    # The hook must really have been running, otherwise the test proves nothing
    assert not any("Fehler bei Hook" in line for line in log), log
    return time.monotonic() - start, log


def test_cancel_stops_the_running_command_and_removes_the_folder(
    slow_manager: TemplateManager, tmp_path: Path
) -> None:
    target = tmp_path / "out" / "demo"
    duration, log = _cancel_during_hook(slow_manager, target)
    assert duration < 20
    assert not target.exists()
    assert any("entfernt" in line for line in log)


def test_cancel_keeps_an_empty_folder_that_existed_before(slow_manager: TemplateManager, tmp_path: Path) -> None:
    target = tmp_path / "demo"
    target.mkdir()
    _cancel_during_hook(slow_manager, target)
    assert target.is_dir() and not any(target.iterdir())


def test_cancel_never_touches_existing_files(slow_manager: TemplateManager, tmp_path: Path) -> None:
    target = tmp_path / "demo"
    target.mkdir()
    (target / "mine.txt").write_text("wichtig", encoding="utf-8")
    _cancel_during_hook(slow_manager, target)
    assert (target / "mine.txt").read_text(encoding="utf-8") == "wichtig"


# ── Window ──────────────────────────────────────────────────────────────────


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


@pytest.fixture
def window(settings: QSettings) -> Iterator[MainWindow]:
    app = QApplication.instance() or QApplication([])
    with (
        patch(f"{MODULE}.load_github_token", return_value=""),
        patch(f"{MODULE}.load_gitlab_token", return_value=""),
    ):
        win = MainWindow(settings=settings)
        app.processEvents()
        yield win
        win.close()


def _select_template(window: MainWindow, template_id: str) -> None:
    window.template_combo.setCurrentIndex(window.template_combo.findData(template_id))


def test_cleared_scripts_stay_cleared(window: MainWindow) -> None:
    _select_template(window, "node-ts")
    assert window._get_custom_scripts_dict()
    window._clear_all_scripts()
    window._reload_templates()
    assert window._get_custom_scripts_dict() == {}
    _select_template(window, "rust-cli")
    _select_template(window, "node-ts")
    assert window._get_custom_scripts_dict() == {}


def test_reload_keeps_template_options(window: MainWindow) -> None:
    _select_template(window, "python-gui")
    combo = window.option_selects["framework"]
    combo.setCurrentIndex(combo.findData("tkinter"))
    window.option_checkboxes["vscode"].setChecked(False)
    window._reload_templates()
    assert window.option_selects["framework"].currentData() == "tkinter"
    assert not window.option_checkboxes["vscode"].isChecked()


def test_old_invalid_tui_suggestion_is_dropped(window: MainWindow, settings: QSettings) -> None:
    saved = {"dev": "textual run --dev src/app.py", "main": "src.main:main"}
    settings.setValue("custom_scripts_python-tui", json.dumps(saved))
    _select_template(window, "python-tui")
    assert window._get_custom_scripts_dict() == {"main": "src.main:main"}


def test_shell_command_is_refused_for_python_only(window: MainWindow) -> None:
    for template_id, warnings in (("python-cli", 1), ("node-ts", 0)):
        _select_template(window, template_id)
        window.script_name_input.setText("neu")
        window.script_cmd_input.setText("ruff format .")
        with patch.object(QMessageBox, "warning") as warning:
            window._add_custom_script()
        assert warning.call_count == warnings
        assert ("neu" in window._get_custom_scripts_dict()) is not warnings


def test_reserved_name_shows_an_error(window: MainWindow) -> None:
    window.name_input.setText("con")
    assert not window._validate_name("con")
    assert "reserviert" in window.name_error_label.text()


def test_unreachable_folder_is_not_replaced(settings: QSettings) -> None:
    QApplication.instance() or QApplication([])
    settings.setValue("last_path", "Z:/nicht-verbunden")
    win = MainWindow(settings=settings)
    assert win.path_input.text() == "Z:/nicht-verbunden"
    win.close()
    assert settings.value("last_path") == "Z:/nicht-verbunden"


def _wait_until(condition, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_closing_while_running_asks_and_cancels(
    window: MainWindow, slow_manager: TemplateManager, tmp_path: Path
) -> None:
    target = tmp_path / "demo"
    worker = GenerateWorker(slow_manager, target, "slow", _context())
    worker.log_signal.connect(window.log_view.append)
    worker.finished_signal.connect(window._on_generation_finished)
    window.worker = worker
    window.show()
    worker.start()
    assert _wait_until(lambda: "Führe Hook aus" in window.log_view.toPlainText())

    with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
        window.close()
    assert window.isVisible() and worker.isRunning()

    with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
        window.close()
    assert _wait_until(lambda: not window.isVisible())
    assert worker.isFinished()
    assert not target.exists()


def test_exe_entry_point_routes_arguments() -> None:
    with patch(f"{MODULE}.launch_gui", return_value=0) as gui, patch("py_project_init.cli.run_cli", return_value=7) as cli:
        assert mw.main(["tool.exe"]) == 0
        assert mw.main(["tool.exe", "--gui"]) == 0
        assert gui.call_count == 2
        assert mw.main(["tool.exe", "--list"]) == 7
        cli.assert_called_once_with(["--list"])


def test_publisher_id_only_contains_allowed_characters() -> None:
    files = MANAGER.preview("vscode-extension", _context())
    assert json.loads(files["package.json"]["content"])["publisher"] == "max-max-muster"


SCRIPT_TEMPLATES = {
    "python-cli", "python-gui", "python-game", "python-tui", "python-fastapi",
    "node-ts", "vscode-extension", "ghostscript-wasm", "firefox-extension", "chrome-extension",
}


@pytest.mark.parametrize("template_id", sorted(MANAGER.templates))
def test_script_table_is_only_offered_where_it_has_an_effect(window: MainWindow, template_id: str) -> None:
    command = "src.tools:lint_code"
    files = MANAGER.preview(template_id, _context(custom_scripts={"marker-script": command}))
    has_effect = any("marker-script" in (entry["content"] or "") for entry in files.values())
    assert has_effect is (template_id in SCRIPT_TEMPLATES)

    _select_template(window, template_id)
    window._update_summary()
    assert window.scripts_btn.isHidden() is not has_effect
    assert window.details_tabs.isTabVisible(window.scripts_tab_index) is has_effect
    assert ("Skripte" in window.summary_features_label.text()) is has_effect


@pytest.mark.parametrize("template_id", sorted(MANAGER.templates))
def test_ci_runs_on_main_and_master(template_id: str) -> None:
    for path, entry in MANAGER.preview(template_id, _context(github_actions=True)).items():
        if not path.startswith(".github/workflows/") or not entry["content"]:
            continue
        # YAML 1.1 reads the key "on" as True
        triggers = yaml.safe_load(entry["content"])[True]
        for event in ("push", "pull_request"):
            assert {"main", "master"} <= set(triggers[event]["branches"]), (path, event)
