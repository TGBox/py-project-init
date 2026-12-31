"""Tests for the profiles "Privat" and "Arbeit": settings, tokens and git identity stay separate."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from py_project_init.core import github, gitlab
from py_project_init.core.generator import TemplateManager
from py_project_init.ui.main_window import MainWindow

ROOT = Path(__file__).resolve().parent.parent


class FakeKeyring:
    """In-memory replacement for the OS credential store."""

    def __init__(self):
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service, key):
        return self.entries.get((service, key))

    def set_password(self, service, key, token):
        self.entries[(service, key)] = token

    def delete_password(self, service, key):
        del self.entries[(service, key)]


class ProfileTestCase(unittest.TestCase):
    def setUp(self):
        self.keyring = FakeKeyring()
        for patcher in (
            patch.dict("sys.modules", {"keyring": self.keyring}),
            patch.dict("os.environ", {"GITLAB_TOKEN": "", "GITHUB_TOKEN": "", "GH_TOKEN": ""}),
            patch("py_project_init.core.github.shutil.which", return_value=None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)


class TestTokenScope(ProfileTestCase):
    def test_scoped_token_is_separate_and_has_no_fallback(self):
        for module in (gitlab, github):
            with self.subTest(module=module.__name__):
                url = "https://git.example.com"
                module.save_token(url, "first")
                with patch.dict("os.environ", {"GITLAB_TOKEN": "env", "GITHUB_TOKEN": "env"}):
                    self.assertEqual(module.load_token(url, scope="arbeit"), "")
                module.save_token(url, "second", scope="arbeit")
                self.assertEqual(module.load_token(url), "first")
                self.assertEqual(module.load_token(url, scope="arbeit"), "second")
                module.delete_token(url, scope="arbeit")
                self.assertEqual(module.load_token(url), "first")
                self.assertEqual(module.load_token(url, scope="arbeit"), "")


class TestProfileSwitch(ProfileTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self) -> MainWindow:
        window = MainWindow(settings=QSettings(str(self.tmp / "settings.ini"), QSettings.IniFormat))
        self.addCleanup(window.close)
        return window

    def test_switch_keeps_settings_and_tokens_apart(self):
        private_dir, work_dir = self.tmp / "privat", self.tmp / "arbeit"
        private_dir.mkdir()
        work_dir.mkdir()
        w = self._window()
        w.path_input.setText(str(private_dir))
        w.author_input.setText("Max")
        w.email_input.setText("max@example.com")
        w.license_combo.setCurrentText("GPL-3.0")
        w.remote_github_rb.setChecked(True)
        w.github_token_input.setText("private-token")

        w._switch_profile("arbeit")
        self.assertEqual(w.profile_combo.currentData(), "arbeit")
        self.assertEqual(w.author_input.text(), "")
        self.assertEqual(w.email_input.text(), "")
        self.assertEqual(w.license_combo.currentText(), "MIT")
        self.assertTrue(w.remote_none_rb.isChecked())
        self.assertEqual(w.github_token_input.text(), "")

        w.path_input.setText(str(work_dir))
        w.email_input.setText("max@firma.example")
        w.gitlab_url_input.setText("https://gitlab.example.com")
        w.remote_gitlab_rb.setChecked(True)
        w.gitlab_token_input.setText("work-token")

        w._switch_profile("privat")
        self.assertEqual(w.path_input.text(), str(private_dir))
        self.assertEqual(w.author_input.text(), "Max")
        self.assertEqual(w.email_input.text(), "max@example.com")
        self.assertEqual(w.license_combo.currentText(), "GPL-3.0")
        self.assertTrue(w.remote_github_rb.isChecked())
        self.assertEqual(w.github_token_input.text(), "private-token")
        self.assertEqual(w.gitlab_url_input.text(), "")
        self.assertEqual(w.gitlab_token_input.text(), "")

        w._switch_profile("arbeit")
        self.assertEqual(w.path_input.text(), str(work_dir))
        self.assertTrue(w.remote_gitlab_rb.isChecked())
        self.assertEqual(w.gitlab_token_input.text(), "work-token")
        self.assertEqual(w.github_token_input.text(), "")

    def test_same_server_uses_the_token_of_each_profile(self):
        w = self._window()
        w.gitlab_url_input.setText("https://gitlab.example.com")
        w.gitlab_token_input.setText("private-token")
        w._switch_profile("arbeit")
        w.gitlab_url_input.setText("https://gitlab.example.com")
        w._load_gitlab_token()
        self.assertEqual(w.gitlab_token_input.text(), "")
        w.gitlab_token_input.setText("work-token")
        w._switch_profile("privat")
        self.assertEqual(w.gitlab_token_input.text(), "private-token")

    def test_not_saving_a_token_only_affects_that_profile(self):
        w = self._window()
        w.gitlab_url_input.setText("https://gitlab.example.com")
        w.gitlab_token_input.setText("private-token")
        w._switch_profile("arbeit")
        w.gitlab_url_input.setText("https://gitlab.example.com")
        w.gitlab_token_input.setText("work-token")
        w.gitlab_save_token_cb.setChecked(False)
        w._switch_profile("privat")
        self.assertTrue(w.gitlab_save_token_cb.isChecked())
        self.assertEqual(w.gitlab_token_input.text(), "private-token")
        self.assertNotIn("work-token", self.keyring.entries.values())
        w._switch_profile("arbeit")
        self.assertFalse(w.gitlab_save_token_cb.isChecked())
        self.assertEqual(w.gitlab_token_input.text(), "")

    def test_active_profile_survives_restart(self):
        w = self._window()
        w._switch_profile("arbeit")
        w.author_input.setText("Max bei der Arbeit")
        w.github_token_input.setText("work-token")
        w.close()
        w = self._window()
        self.assertEqual(w.profile_combo.currentData(), "arbeit")
        self.assertEqual(w.author_input.text(), "Max bei der Arbeit")
        self.assertEqual(w.github_token_input.text(), "work-token")

    def test_existing_settings_can_be_assigned_to_work(self):
        gitlab.save_token("https://gitlab.example.com", "old-token")
        w = self._window()
        w.gitlab_url_input.setText("https://gitlab.example.com")
        w._load_gitlab_token()
        w.close()  # writes the window geometry: marks an existing user
        w = self._window()
        with patch.object(QMessageBox, "exec"), patch.object(
            QMessageBox, "clickedButton", lambda box: next(b for b in box.buttons() if b.text() == "Arbeit")
        ):
            w.ask_initial_profile()
        self.assertEqual(w.profile_combo.currentData(), "arbeit")
        self.assertEqual(w.gitlab_token_input.text(), "old-token")
        w._switch_profile("privat")
        self.assertEqual(w.gitlab_url_input.text(), "")
        w._switch_profile("arbeit")
        self.assertEqual(w.gitlab_token_input.text(), "old-token")
        with patch.object(QMessageBox, "exec", side_effect=AssertionError("asked twice")):
            w.ask_initial_profile()

    def test_new_users_are_not_asked(self):
        w = self._window()
        with patch.object(QMessageBox, "exec", side_effect=AssertionError("asked")):
            w.ask_initial_profile()
        self.assertEqual(w._active_profile(), "privat")

    def test_summary_shows_escaped_identity(self):
        w = self._window()
        self.assertIn("globale Git-Einstellung", w.summary_profile_label.text())
        w.author_input.setText("Max")
        w.email_input.setText("max@example.com")
        self.assertIn("Max &lt;max@example.com&gt;", w.summary_profile_label.text())


class TestGitIdentity(ProfileTestCase):
    def _local(self, repo: Path, key: str) -> str:
        return subprocess.run(
            ["git", "config", "--local", key], cwd=repo, capture_output=True, text=True
        ).stdout.strip()

    def _generate(self, name: str, **context) -> tuple[Path, list[str]]:
        manager = TemplateManager(ROOT / "templates")
        target = self.tmp / name
        problems = manager.generate(
            target, "empty-project", {"project_name": name, **context}, log_callback=MagicMock()
        )
        return target, problems

    def test_identity_is_set_for_the_new_repository(self):
        target, problems = self._generate("demo", author="Max", author_email="max@example.com")
        self.assertEqual(problems, [])
        self.assertEqual(self._local(target, "user.name"), "Max")
        self.assertEqual(self._local(target, "user.email"), "max@example.com")

    def test_empty_fields_keep_the_global_identity(self):
        target, _ = self._generate("demo2", author="", author_email="")
        self.assertEqual(self._local(target, "user.name"), "")
        self.assertEqual(self._local(target, "user.email"), "")


if __name__ == "__main__":
    unittest.main()
