"""Regression tests: tokens stay with their server, secrets and existing files are protected."""
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from py_project_init.core import github
from py_project_init.core.generator import TemplateManager
from py_project_init.ui import main_window as mw
from py_project_init.ui.dialogs import CreateTemplateDialog, RetrofitDialog

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def manager(tmp_path):
    return TemplateManager(ROOT / "templates", user_templates_dir=tmp_path / "own_templates",
                           custom_dirs=[tmp_path / "own_templates"])


@pytest.fixture
def source_project(tmp_path):
    src = tmp_path / "demo-tool"
    (src / "src").mkdir(parents=True)
    (src / "src" / "app.py").write_text(
        "NAME = 'demo-tool'\nimport demo_tool\nX = f'{demo_tool}'\nY = 'demo-toolbox'\n", encoding="utf-8")
    (src / "ci.yml").write_text("name: demo-tool\nkey: ${{ secrets.KEY }}\n# {% raw %} {# x #}\n", encoding="utf-8")
    (src / "plain.vue").write_text("<b>{{ value }}</b>\n", encoding="utf-8")
    (src / "demo-tool.csproj").write_text("<Project/>\n", encoding="utf-8")
    (src / "AGENTS.md").write_text("alt", encoding="utf-8")
    (src / ".env").write_text("PASSWORD=x", encoding="utf-8")
    (src / ".env.local").write_text("PASSWORD=x", encoding="utf-8")
    (src / ".env.example").write_text("PASSWORD=", encoding="utf-8")
    (src / "server.key").write_text("secret", encoding="utf-8")
    return src


# ── Tokens ──────────────────────────────────────────────────────────────────

@pytest.fixture
def window(app, tmp_path):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    settings.setValue("gitlab_url", "https://a.intern")
    stored = {"https://a.intern": "TOKEN-A"}
    saved = {}
    with patch.object(mw, "load_gitlab_token", side_effect=lambda u: stored.get(u, "")), \
         patch.object(mw, "save_gitlab_token", side_effect=lambda u, t: saved.update({u: t}) or True), \
         patch.object(mw, "load_github_token", side_effect=lambda u: "GH" if u == "https://github.com" else ""), \
         patch.object(mw, "save_github_token", side_effect=lambda u, t: saved.update({u: t}) or True):
        win = mw.MainWindow(settings=settings)
        win.stored, win.saved = stored, saved
        yield win
        win.close()


def test_gitlab_token_is_not_carried_to_another_server(window):
    assert window.gitlab_token_input.text() == "TOKEN-A"
    window.gitlab_url_input.setText("https://b.extern")
    # Even without leaving the field, neither the project nor the vault gets the old token
    assert window._collect_context()["gitlab"]["token"] == ""
    window._save_gitlab_settings()
    assert "https://b.extern" not in window.saved


def test_gitlab_url_change_loads_the_token_of_the_new_server(window):
    window.stored["https://b.extern"] = "TOKEN-B"
    window.gitlab_url_input.setText("https://b.extern")
    window.gitlab_url_input.editingFinished.emit()
    assert window.gitlab_token_input.text() == "TOKEN-B"


def test_connection_test_does_not_send_the_old_token(window):
    window.gitlab_url_input.setText("https://b.extern")
    with patch.object(mw, "GitLabClient") as client, patch.object(mw.QMessageBox, "warning"):
        window._test_gitlab_connection()
    client.assert_not_called()


def test_token_survives_same_server_and_manual_entry(window):
    window.gitlab_url_input.setText("https://a.intern/")
    window.gitlab_url_input.editingFinished.emit()
    assert window.gitlab_token_input.text() == "TOKEN-A"
    window.gitlab_url_input.setText("https://b.extern")
    window.gitlab_token_input.setText("TYPED")
    window._save_gitlab_settings()
    assert window.saved["https://b.extern"] == "TYPED"


def test_github_token_is_not_carried_to_enterprise_server(window):
    assert window.github_token_input.text() == "GH"
    window.github_url_input.setText("https://github.com/TGBox")
    window.github_url_input.editingFinished.emit()
    assert window.github_token_input.text() == "GH"
    window.github_url_input.setText("https://ghe.example.com")
    assert window._collect_context()["github"]["token"] == ""


@pytest.mark.parametrize("url, host", [
    ("https://github.com/TGBox", "github.com"), ("https://ghe.example.com", "ghe.example.com")])
def test_gh_cli_is_asked_for_the_matching_host(monkeypatch, url, host):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    with patch.object(github.shutil, "which", return_value="gh"), patch.object(github.subprocess, "run") as run:
        run.return_value = subprocess.CompletedProcess([], 1, "", "")
        github.load_token(url)
    assert run.call_args.args[0] == ["gh", "auth", "token", "--hostname", host]


# ── Template creator ────────────────────────────────────────────────────────

def test_template_dialog_creates_usable_template(app, manager, source_project, tmp_path):
    dialog = CreateTemplateDialog(manager)
    dialog.source_path_input.setText(str(source_project))
    dialog.id_input.setText("Meine Vorlage")
    with patch.object(QMessageBox, "critical") as critical, patch.object(QMessageBox, "information"):
        dialog._run_create()
    critical.assert_not_called()
    assert "meine-vorlage" in manager.templates
    assert (tmp_path / "own_templates" / "meine-vorlage" / "template.yaml").is_file()
    assert ".env" in dialog.log_view.toPlainText()

    target = tmp_path / "neu"
    manager.generate(target, "meine-vorlage", {"project_name": "neu-app", "project_slug": "neu_app"},
                     log_callback=lambda _m: None)
    assert (target / "src" / "app.py").read_text(encoding="utf-8") == (
        "NAME = 'neu-app'\nimport neu_app\nX = f'{neu_app}'\nY = 'demo-toolbox'\n")
    assert (target / "ci.yml").read_text(encoding="utf-8") == (
        "name: neu-app\nkey: ${{ secrets.KEY }}\n# {% raw %} {# x #}\n")
    assert (target / "plain.vue").read_text(encoding="utf-8") == "<b>{{ value }}</b>\n"
    assert (target / "neu-app.csproj").is_file()
    assert (target / ".env.example").is_file()
    for name in (".env", ".env.local", "server.key", "AGENTS.md"):
        assert not (target / name).exists()


def test_template_dialog_does_not_touch_existing_template(app, manager, source_project):
    dialog = CreateTemplateDialog(manager)
    dialog.source_path_input.setText(str(source_project))
    dialog.id_input.setText("python-cli")
    with patch.object(QMessageBox, "warning") as warning, \
         patch.object(manager, "create_template_from_project") as create:
        dialog._run_create()
    warning.assert_called_once()
    create.assert_not_called()


def test_exe_stores_templates_permanently(monkeypatch, tmp_path):
    assert mw.get_user_templates_dir() is None
    monkeypatch.setattr(mw.sys, "frozen", True, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert mw.get_user_templates_dir() == tmp_path / "ProjectScaffolder" / "templates"


# ── Retrofit ────────────────────────────────────────────────────────────────

@pytest.fixture
def existing_project(tmp_path):
    proj = tmp_path / "bestand"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    (proj / ".git" / "hooks").mkdir(exist_ok=True)
    (proj / ".git" / "hooks" / "pre-commit").write_text("MEIN HOOK", encoding="utf-8")
    (proj / "AGENTS.md").write_text("MEINE REGELN", encoding="utf-8")
    own = proj / ".agents" / "skills" / "code-review"
    own.mkdir(parents=True)
    (own / "eigen.md").write_text("EIGEN", encoding="utf-8")
    return proj


def _backups(proj):
    root = proj / ".git" / "scaffolder-backup"
    return {p.name: p.read_text(encoding="utf-8") for p in root.rglob("*") if p.is_file()} if root.exists() else {}


def _run_dialog(manager, proj, answer):
    dialog = RetrofitDialog(manager)
    dialog.target_path_input.setText(str(proj))
    with patch.object(QMessageBox, "question", return_value=answer) as question, \
         patch.object(QMessageBox, "information"):
        dialog._run_retrofit()
    return question


def test_retrofit_declined_changes_nothing(app, manager, existing_project):
    question = _run_dialog(manager, existing_project, QMessageBox.No)
    text = question.call_args.args[2]
    assert "AGENTS.md" in text and ".git/hooks/pre-commit" in text and "eigen.md" in text
    assert (existing_project / "AGENTS.md").read_text(encoding="utf-8") == "MEINE REGELN"
    assert (existing_project / ".git/hooks/pre-commit").read_text(encoding="utf-8") == "MEIN HOOK"
    assert not (existing_project / ".agents" / "rules").exists()


def test_retrofit_accepted_backs_up_and_second_run_does_not_ask(app, manager, existing_project):
    _run_dialog(manager, existing_project, QMessageBox.Yes)
    assert (existing_project / "AGENTS.md").read_text(encoding="utf-8") != "MEINE REGELN"
    backups = _backups(existing_project)
    assert backups["AGENTS.md"] == "MEINE REGELN"
    assert backups["pre-commit"] == "MEIN HOOK"
    assert backups["eigen.md"] == "EIGEN"
    _run_dialog(manager, existing_project, QMessageBox.Yes).assert_not_called()
    assert _backups(existing_project) == backups


def test_pre_push_also_reports_implicit_pre_commit(manager, existing_project):
    conflicts = manager.find_retrofit_conflicts(existing_project, selected_hooks=["pre-push"])
    assert conflicts == [Path(".git/hooks/pre-commit")]
