import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py_project_init.core.launcher import (
    CLAUDE_WEB_PROJECTS_URL,
    LaunchResult,
    build_claude_desktop_uri,
    build_claude_project_brief,
    find_android_studio_executable,
    find_antigravity_ide_executable,
    find_godot_executable,
    launch_project,
    open_claude_web_project,
    open_in_android_studio,
    open_in_antigravity,
    open_in_claude_desktop,
    open_in_cursor,
    open_in_godot,
    open_in_vscode,
)


class TestLauncher(unittest.TestCase):
    def test_find_antigravity_ide_prefers_sibling_exe_for_cmd_wrapper(self):
        with tempfile.TemporaryDirectory() as td:
            install_dir = Path(td) / "Antigravity IDE"
            bin_dir = install_dir / "bin"
            bin_dir.mkdir(parents=True)
            cmd_path = bin_dir / "antigravity-ide.cmd"
            exe_path = install_dir / "Antigravity IDE.exe"
            cmd_path.write_text("@echo off\n", encoding="utf-8")
            exe_path.write_text("", encoding="utf-8")

            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=str(cmd_path)):
                found = find_antigravity_ide_executable()

            self.assertEqual(found, str(exe_path))

    def test_find_antigravity_ide_falls_back_to_localappdata_and_none(self):
        with tempfile.TemporaryDirectory() as td:
            local_app = Path(td)
            install_dir = local_app / "Programs" / "Antigravity IDE"
            install_dir.mkdir(parents=True)
            exe_path = install_dir / "Antigravity IDE.exe"
            exe_path.write_text("", encoding="utf-8")

            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=None), \
                 patch.dict("os.environ", {"LOCALAPPDATA": str(local_app), "ProgramFiles": str(local_app / "pf")}, clear=False):
                found = find_antigravity_ide_executable()
                self.assertEqual(found, str(exe_path))

            exe_path.unlink()
            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=None), \
                 patch.dict("os.environ", {"LOCALAPPDATA": str(local_app), "ProgramFiles": str(local_app / "pf")}, clear=False):
                missing = find_antigravity_ide_executable()
                self.assertIsNone(missing)

    def test_open_in_antigravity_success_and_errors(self):
        with tempfile.TemporaryDirectory() as td:
            project_dir = Path(td) / "my app"
            project_dir.mkdir()

            with patch("py_project_init.core.launcher.find_antigravity_ide_executable", return_value="C:/IDE/Antigravity IDE.exe"), \
                 patch("py_project_init.core.launcher._popen_gui_or_cli") as mock_popen:
                res = open_in_antigravity(project_dir)

            self.assertTrue(res.ok)
            mock_popen.assert_called_once_with(
                "C:/IDE/Antigravity IDE.exe",
                ["--new-window", str(project_dir.resolve())],
            )

            with patch("py_project_init.core.launcher.find_antigravity_ide_executable", return_value=None):
                res_missing_bin = open_in_antigravity(project_dir)
            self.assertFalse(res_missing_bin.ok)
            self.assertIn("Antigravity IDE", res_missing_bin.message)

        res_missing_dir = open_in_antigravity(Path(td) / "nonexistent")
        self.assertFalse(res_missing_dir.ok)
        self.assertIn("nicht gefunden", res_missing_dir.message)

    def test_build_claude_desktop_uri_uses_percent_encoding(self):
        with tempfile.TemporaryDirectory() as td:
            spaced_dir = Path(td) / "My Cool Project"
            spaced_dir.mkdir()
            uri = build_claude_desktop_uri(spaced_dir)

        self.assertTrue(uri.startswith("claude://code/new?folder="))
        self.assertIn("My%20Cool%20Project", uri)
        self.assertNotIn("+", uri)

    def test_open_in_claude_desktop_success_and_missing(self):
        with tempfile.TemporaryDirectory() as td:
            project_dir = Path(td) / "claude proj"
            project_dir.mkdir()

            with patch("py_project_init.core.launcher.is_claude_desktop_available", return_value=True), \
                 patch("py_project_init.core.launcher._open_uri") as mock_open_uri:
                res = open_in_claude_desktop(project_dir)

            self.assertTrue(res.ok)
            mock_open_uri.assert_called_once()
            opened_uri = mock_open_uri.call_args[0][0]
            self.assertTrue(opened_uri.startswith("claude://code/new?folder="))
            self.assertIn("claude%20proj", opened_uri)

            with patch("py_project_init.core.launcher.is_claude_desktop_available", return_value=False):
                res_missing = open_in_claude_desktop(project_dir)
            self.assertFalse(res_missing.ok)
            self.assertIn("Claude Desktop", res_missing.message)

    def test_build_claude_project_brief_and_web_launch(self):
        with tempfile.TemporaryDirectory() as td:
            project_dir = Path(td) / "demo_proj"
            project_dir.mkdir()
            (project_dir / ".git").mkdir()
            (project_dir / ".venv").mkdir()
            (project_dir / "src").mkdir()
            (project_dir / "README.md").write_text("# Demo\n" + ("A" * 5000), encoding="utf-8")
            (project_dir / "AGENTS.md").write_text("# Agent Rules\nUse English code.", encoding="utf-8")

            brief = build_claude_project_brief(
                project_dir,
                project_name="demo_proj",
                description="Ein Testprojekt",
                template_id="python-cli",
                language="Python",
            )
            self.assertIn("# Projekt: demo_proj", brief)
            self.assertIn("Ein Testprojekt", brief)
            self.assertIn("python-cli", brief)
            self.assertIn("Python", brief)
            self.assertIn(str(project_dir.resolve()), brief)
            self.assertIn("`src/`", brief)
            self.assertNotIn(".git/", brief)
            self.assertNotIn(".venv/", brief)
            self.assertIn("Agent Rules", brief)
            self.assertLessEqual(len(brief), 4000)

            copied_texts: list[str] = []

            def fake_copy(text: str) -> bool:
                copied_texts.append(text)
                return True

            with patch("py_project_init.core.launcher.webbrowser.open", return_value=True) as mock_browser:
                res = open_claude_web_project(
                    project_dir,
                    project_name="demo_proj",
                    description="Ein Testprojekt",
                    template_id="python-cli",
                    language="Python",
                    clipboard_callback=fake_copy,
                )

            self.assertTrue(res.ok)
            self.assertEqual(len(copied_texts), 1)
            self.assertIn("# Projekt: demo_proj", copied_texts[0])
            mock_browser.assert_called_once_with(CLAUDE_WEB_PROJECTS_URL)

    def test_vscode_and_cursor_use_new_window_flag(self):
        with tempfile.TemporaryDirectory() as td:
            project_dir = Path(td) / "editor_proj"
            project_dir.mkdir()

            with patch("py_project_init.core.launcher.shutil.which", return_value="code.cmd"), \
                 patch("py_project_init.core.launcher._popen_gui_or_cli") as mock_popen:
                res_vs = open_in_vscode(project_dir)
            self.assertTrue(res_vs.ok)
            mock_popen.assert_called_once_with("code.cmd", ["--new-window", str(project_dir.resolve())])

            with patch("py_project_init.core.launcher.shutil.which", return_value="cursor.exe"), \
                 patch("py_project_init.core.launcher._popen_gui_or_cli") as mock_popen:
                res_cur = open_in_cursor(project_dir)
            self.assertTrue(res_cur.ok)
            mock_popen.assert_called_once_with("cursor.exe", ["--new-window", str(project_dir.resolve())])

    def test_launch_project_dispatch(self):
        with tempfile.TemporaryDirectory() as td:
            project_dir = Path(td)
            none_res = launch_project("none", project_dir)
            self.assertTrue(none_res.ok)

            unknown_res = launch_project("does-not-exist", project_dir)
            self.assertFalse(unknown_res.ok)
            self.assertIn("Unbekanntes Ziel", unknown_res.message)

            with patch("py_project_init.core.launcher.open_in_antigravity", return_value=LaunchResult(True, "ok")) as mock_ag:
                ag_res = launch_project("antigravity", project_dir)
            self.assertTrue(ag_res.ok)
            mock_ag.assert_called_once_with(project_dir)

            with patch("py_project_init.core.launcher.open_in_android_studio", return_value=LaunchResult(True, "ok")) as mock_as:
                as_res = launch_project("android-studio", project_dir)
            self.assertTrue(as_res.ok)
            mock_as.assert_called_once_with(project_dir)

    def test_find_and_open_android_studio(self):
        with tempfile.TemporaryDirectory() as td:
            studio_dir = Path(td) / "Android" / "Android Studio" / "bin"
            studio_dir.mkdir(parents=True)
            studio_exe = studio_dir / "studio64.exe"
            studio_exe.write_text("", encoding="utf-8")

            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=str(studio_exe)):
                self.assertEqual(find_android_studio_executable(), str(studio_exe))

            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=None), \
                 patch.dict("os.environ", {"ProgramFiles": td, "ProgramFiles(x86)": td, "LOCALAPPDATA": td}, clear=False):
                self.assertEqual(find_android_studio_executable(), str(studio_exe))

            studio_exe.unlink()
            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=None), \
                 patch.dict("os.environ", {"ProgramFiles": td, "ProgramFiles(x86)": td, "LOCALAPPDATA": td}, clear=False):
                self.assertIsNone(find_android_studio_executable())

            project_dir = Path(td) / "android_app"
            project_dir.mkdir()
            with patch("py_project_init.core.launcher.find_android_studio_executable", return_value="C:/Android/studio64.exe"), \
                 patch("py_project_init.core.launcher._popen_gui_or_cli") as mock_popen:
                res_ok = open_in_android_studio(project_dir)
            self.assertTrue(res_ok.ok)
            mock_popen.assert_called_once_with("C:/Android/studio64.exe", [str(project_dir.resolve())])

            with patch("py_project_init.core.launcher.find_android_studio_executable", return_value=None):
                res_missing = open_in_android_studio(project_dir)
            self.assertFalse(res_missing.ok)
            self.assertIn("Android Studio", res_missing.message)

    def test_find_and_open_godot(self):
        with tempfile.TemporaryDirectory() as td:
            godot_dir = Path(td) / "Programs" / "Godot"
            godot_dir.mkdir(parents=True)
            console_exe = godot_dir / "Godot_v4.4-stable_win64_console.exe"
            gui_exe = godot_dir / "Godot_v4.4-stable_win64.exe"
            console_exe.write_text("", encoding="utf-8")
            gui_exe.write_text("", encoding="utf-8")

            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=str(gui_exe)):
                self.assertEqual(find_godot_executable(), str(gui_exe))

            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=None), \
                 patch.dict("os.environ", {"LOCALAPPDATA": td, "ProgramFiles": td}, clear=False):
                self.assertEqual(find_godot_executable(), str(gui_exe))

            gui_exe.unlink()
            console_exe.unlink()
            with patch("py_project_init.core.launcher.sys.platform", "win32"), \
                 patch("py_project_init.core.launcher.shutil.which", return_value=None), \
                 patch.dict("os.environ", {"LOCALAPPDATA": td, "ProgramFiles": td}, clear=False):
                self.assertIsNone(find_godot_executable())

            project_dir = Path(td) / "godot_app"
            project_dir.mkdir()
            with patch("py_project_init.core.launcher.find_godot_executable", return_value="C:/Godot/godot.exe"), \
                 patch("py_project_init.core.launcher._popen_gui_or_cli") as mock_popen:
                res_ok = open_in_godot(project_dir)
            self.assertTrue(res_ok.ok)
            mock_popen.assert_called_once_with(
                "C:/Godot/godot.exe",
                ["--editor", "--path", str(project_dir.resolve())],
            )

            with patch("py_project_init.core.launcher.open_in_godot", return_value=LaunchResult(True, "ok")) as mock_godot:
                dispatch_res = launch_project("godot", project_dir)
            self.assertTrue(dispatch_res.ok)
            mock_godot.assert_called_once_with(project_dir)

            with patch("py_project_init.core.launcher.find_godot_executable", return_value=None):
                res_missing = open_in_godot(project_dir)
            self.assertFalse(res_missing.ok)
            self.assertIn("Godot", res_missing.message)

            res_missing_dir = open_in_godot(Path(td) / "missing_godot_dir")
            self.assertFalse(res_missing_dir.ok)
            self.assertIn("nicht gefunden", res_missing_dir.message)


if __name__ == "__main__":
    unittest.main()
