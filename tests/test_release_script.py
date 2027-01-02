import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from py_project_init.cli import run_cli
from py_project_init.core.generator import TemplateManager
from py_project_init.core.release_script import (
    RELEASE_SCRIPT_OPTION_ID,
    RELEASE_SCRIPT_REL_PATH,
    RELEASE_SUPPORTED_TEMPLATES,
    is_release_script_enabled,
    render_release_script,
    supports_release_script,
)
from py_project_init.ui.main_window import MainWindow

EXPECTED_SUPPORTED = {
    "python-cli",
    "python-gui",
    "python-game",
    "python-tui",
    "rust-cli",
    "rust-gui",
    "rust-game",
    "go-app",
    "dotnet-app",
    "cpp-juce-vst",
    "godot-game",
    "unity-game",
    "android-app",
    "android-game",
}

EXPECTED_UNSUPPORTED = {
    "empty-project",
    "python-fastapi",
    "web-frontend",
    "web-fullstack",
    "ghostscript-wasm",
    "node-ts",
    "vscode-extension",
    "firefox-extension",
    "chrome-extension",
}


class TestReleaseScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.templates_dir = cls.base_dir / "templates"
        cls.assets_dir = cls.base_dir / "assets"
        cls.manager = TemplateManager(cls.templates_dir)
        cls.app = QApplication.instance() or QApplication([])

    def _base_context(self, project_name: str = "demo-app", **overrides) -> dict:
        ctx = {
            "project_name": project_name,
            "project_slug": project_name.lower().replace("-", "_").replace(" ", "_"),
            "description": "Testprojekt für Release-Skript",
            "author": "Tester",
            "author_email": "tester@example.invalid",
            "license": "MIT",
            "enable_git_hooks": False,
            "enable_agent_configs": False,
            "default_branch": "main",
            "gitlab": {"enabled": False},
            "github": {"enabled": False},
        }
        ctx.update(overrides)
        return ctx

    def test_supported_and_unsupported_sets_match_templates(self):
        """Ensures exact template coverage matches template.yaml metadata."""
        self.assertEqual(set(RELEASE_SUPPORTED_TEMPLATES), EXPECTED_SUPPORTED)
        for tid in EXPECTED_SUPPORTED:
            self.assertTrue(supports_release_script(tid), tid)
            self.assertTrue(is_release_script_enabled(tid, {}), tid)
            self.assertTrue(is_release_script_enabled(tid, {"release_script": None}), tid)
            self.assertFalse(is_release_script_enabled(tid, {"release_script": False}), tid)
        for tid in EXPECTED_UNSUPPORTED:
            self.assertFalse(supports_release_script(tid), tid)
            self.assertFalse(is_release_script_enabled(tid, {"release_script": True}), tid)

        actual_ids = set()
        for folder in sorted(self.templates_dir.iterdir()):
            yaml_path = folder / "template.yaml"
            if not folder.is_dir() or not yaml_path.is_file():
                continue
            actual_ids.add(folder.name)
            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
            options = data.get("options", [])
            rel_opts = [opt for opt in options if opt.get("id") == RELEASE_SCRIPT_OPTION_ID]
            if folder.name in EXPECTED_SUPPORTED:
                self.assertEqual(len(rel_opts), 1, f"{folder.name} must define release_script")
                self.assertEqual(rel_opts[0].get("type"), "bool", folder.name)
                self.assertIs(rel_opts[0].get("default"), True, folder.name)
            else:
                self.assertEqual(len(rel_opts), 0, f"{folder.name} must not define release_script")

        self.assertEqual(actual_ids, EXPECTED_SUPPORTED | EXPECTED_UNSUPPORTED)

    def test_preview_inclusion_and_exclusion(self):
        """Verifies preview includes scripts/release.ps1 by default only for supported templates."""
        for tid in sorted(EXPECTED_SUPPORTED):
            with self.subTest(template=tid, mode="default"):
                files = self.manager.preview(tid, self._base_context("demo-app"))
                self.assertIn("scripts", files)
                self.assertIn(RELEASE_SCRIPT_REL_PATH, files)
                content = files[RELEASE_SCRIPT_REL_PATH]["content"]
                self.assertNotIn("{{", content)
                self.assertNotIn("{%", content)
                if tid == "godot-game":
                    self.assertIn("scripts/main.gd", files)

            with self.subTest(template=tid, mode="disabled"):
                files_off = self.manager.preview(
                    tid, self._base_context("demo-app", release_script=False)
                )
                self.assertNotIn(RELEASE_SCRIPT_REL_PATH, files_off)

        for tid in sorted(EXPECTED_UNSUPPORTED):
            with self.subTest(template=tid):
                files = self.manager.preview(tid, self._base_context("demo-app"))
                self.assertNotIn(RELEASE_SCRIPT_REL_PATH, files)

    def test_python_tui_pyinstaller_dependency_tracks_release_script(self):
        """Verifies python-tui includes pyinstaller>=6.0 only when release_script is enabled."""
        files_on = self.manager.preview("python-tui", self._base_context("tui-app"))
        self.assertIn('"pyinstaller>=6.0"', files_on["pyproject.toml"]["content"])

        files_off = self.manager.preview(
            "python-tui", self._base_context("tui-app", release_script=False)
        )
        self.assertNotIn('"pyinstaller>=6.0"', files_off["pyproject.toml"]["content"])

    def test_generate_writes_utf8_bom_and_build_kind(self):
        """Verifies generate writes scripts/release.ps1 with UTF-8 BOM and expected build kind."""
        expected_markers = {
            "python-cli": ("$BuildKind = 'pyinstaller'", "$PyInstallerMode = 'console'"),
            "rust-cli": ("$BuildKind = 'cargo'", "cargo build --release"),
            "go-app": ("$BuildKind = 'go'", "go build"),
        }
        for tid, markers in expected_markers.items():
            with self.subTest(template=tid), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "demo-app"
                with patch.object(self.manager, "_run_hidden") as run_mock:
                    run_mock.return_value = subprocess.CompletedProcess([], 0, "", "")
                    problems = self.manager.generate(
                        target,
                        tid,
                        self._base_context("demo-app"),
                        log_callback=lambda _msg: None,
                    )
                self.assertEqual(problems, [])
                script_path = target / RELEASE_SCRIPT_REL_PATH
                self.assertTrue(script_path.is_file())
                raw = script_path.read_bytes()
                self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"Missing UTF-8 BOM for {tid}")
                text = raw.decode("utf-8-sig")
                self.assertNotIn("{{", text)
                self.assertNotIn("{%", text)
                for marker in markers:
                    self.assertIn(marker, text)

    def test_powershell_ast_parse_for_all_supported_templates(self):
        """Parses every rendered scripts/release.ps1 using Windows PowerShell 5.1 AST parser."""
        if sys.platform != "win32" or not shutil.which("powershell.exe"):
            self.skipTest("Windows PowerShell is required for AST parsing.")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for tid in sorted(EXPECTED_SUPPORTED):
                script_text = render_release_script(
                    tid, self._base_context("demo-app"), assets_dir=self.assets_dir
                )
                self.assertNotIn("{{", script_text)
                self.assertNotIn("{%", script_text)
                ps_file = tmp_dir / f"{tid}-release.ps1"
                ps_file.write_text(script_text, encoding="utf-8-sig")

            escaped_dir = str(tmp_dir).replace("'", "''")
            check_cmd = (
                "$errors = @(); "
                f"$files = @(Get-ChildItem -LiteralPath '{escaped_dir}' -Filter '*-release.ps1' -File); "
                "if ($files.Count -ne 14) { Write-Error \"Expected 14 files, got $($files.Count)\"; exit 2 } "
                "foreach ($f in $files) { "
                "$tokens = $null; $parseErrs = $null; "
                "[void][System.Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$tokens, [ref]$parseErrs); "
                "foreach ($e in $parseErrs) { $errors += \"$($f.Name):$($e.Extent.StartLineNumber): $($e.Message)\" } "
                "} "
                "if ($errors.Count -gt 0) { $errors | Write-Error; exit 1 } "
                "Write-Output \"PARSED:$($files.Count)\""
            )
            res = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", check_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res.returncode, 0, msg=f"PowerShell parse errors:\n{res.stderr}\n{res.stdout}")
            self.assertIn("PARSED:14", res.stdout)

    def test_powershell_dry_run_github_and_gitlab_remotes(self):
        """Executes scripts/release.ps1 -DryRun -Yes against dummy GitHub and GitLab remotes."""
        if sys.platform != "win32" or not shutil.which("powershell.exe"):
            self.skipTest("Windows PowerShell is required for -DryRun test.")

        def _make_repo(tmp_dir: Path, remote_url: str) -> Path:
            repo = tmp_dir / "demo-app"
            with patch.object(self.manager, "_run_hidden") as run_mock:
                # Only skip external template pre/post hooks (uv/cargo/etc.) so git init runs for real.
                real_run = subprocess.run

                def _selective_run(cmd, is_cancelled=None, **kwargs):
                    if isinstance(cmd, list) and cmd and cmd[0] == "git":
                        return real_run(cmd, **kwargs)
                    return subprocess.CompletedProcess(cmd, 0, "", "")

                run_mock.side_effect = _selective_run
                self.manager.generate(
                    repo,
                    "python-cli",
                    self._base_context("demo-app"),
                    log_callback=lambda _msg: None,
                )
            subprocess.run(["git", "remote", "add", "origin", remote_url], cwd=repo, check=True)
            return repo

        with tempfile.TemporaryDirectory() as tmp:
            gh_repo = _make_repo(Path(tmp) / "gh", "https://github.com/example-org/demo-app.git")
            res_gh = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(gh_repo / RELEASE_SCRIPT_REL_PATH),
                    "-Version",
                    "1.2.3",
                    "-DryRun",
                    "-Yes",
                ],
                cwd=gh_repo,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_gh.returncode, 0, msg=f"{res_gh.stdout}\n{res_gh.stderr}")
            self.assertIn("v1.2.3", res_gh.stdout)
            self.assertIn("GitHub", res_gh.stdout)
            self.assertIn("example-org/demo-app", res_gh.stdout)
            self.assertIn("demo-app.exe", res_gh.stdout)
            tags_gh = subprocess.check_output(["git", "tag"], cwd=gh_repo, text=True).strip()
            self.assertEqual(tags_gh, "")

            gl_repo = _make_repo(Path(tmp) / "gl", "git@gitlab.example.com:team/sub/demo-app.git")
            res_gl = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(gl_repo / RELEASE_SCRIPT_REL_PATH),
                    "-Version",
                    "2.0.0",
                    "-DryRun",
                    "-Yes",
                ],
                cwd=gl_repo,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_gl.returncode, 0, msg=f"{res_gl.stdout}\n{res_gl.stderr}")
            self.assertIn("v2.0.0", res_gl.stdout)
            self.assertIn("GitLab", res_gl.stdout)
            self.assertIn("team/sub/demo-app", res_gl.stdout)
            self.assertIn("demo-app.exe", res_gl.stdout)
            tags_gl = subprocess.check_output(["git", "tag"], cwd=gl_repo, text=True).strip()
            self.assertEqual(tags_gl, "")

    def test_cli_preview_with_and_without_release_script(self):
        """Verifies CLI preview includes scripts/release.ps1 by default and honors --no-release-script."""
        with tempfile.TemporaryDirectory() as tmp:
            out_default = io.StringIO()
            with patch("sys.stdout", out_default):
                rc = run_cli(["demo", "-t", "python-cli", "-p", tmp, "--preview"])
            self.assertEqual(rc, 0)
            self.assertIn("scripts/release.ps1", out_default.getvalue())

            out_off = io.StringIO()
            with patch("sys.stdout", out_off):
                rc = run_cli(
                    ["demo", "-t", "python-cli", "-p", tmp, "--preview", "--no-release-script"]
                )
            self.assertEqual(rc, 0)
            self.assertNotIn("scripts/release.ps1", out_off.getvalue())

            out_web = io.StringIO()
            with patch("sys.stdout", out_web):
                rc = run_cli(["demo", "-t", "web-frontend", "-p", tmp, "--preview"])
            self.assertEqual(rc, 0)
            self.assertNotIn("scripts/release.ps1", out_web.getvalue())

    def test_gui_release_script_checkbox_and_summary(self):
        """Verifies MainWindow shows release_script checked by default only for supported templates."""
        with tempfile.TemporaryDirectory() as settings_tmp:
            settings = QSettings(str(Path(settings_tmp) / "settings.ini"), QSettings.IniFormat)
            with (
                patch("py_project_init.ui.main_window.load_github_token", return_value=""),
                patch("py_project_init.ui.main_window.load_gitlab_token", return_value=""),
            ):
                window = MainWindow(settings=settings)
                try:
                    # Default empty-project: no release_script checkbox
                    self.assertNotIn("release_script", window.option_checkboxes)
                    self.assertNotIn("Release-Skript", window.summary_features_label.text())

                    # Supported templates: checked by default and reflected in summary & context
                    for tid in ("python-gui", "rust-cli", "godot-game"):
                        idx = window.template_combo.findData(tid)
                        self.assertGreaterEqual(idx, 0, tid)
                        window.template_combo.setCurrentIndex(idx)
                        cb = window.option_checkboxes.get("release_script")
                        self.assertIsNotNone(cb, tid)
                        self.assertTrue(cb.isChecked(), tid)
                        self.assertIn("Release-Skript", window.summary_features_label.text())
                        self.assertTrue(window._collect_context().get("release_script"))

                        cb.setChecked(False)
                        self.assertNotIn("Release-Skript", window.summary_features_label.text())
                        self.assertFalse(window._collect_context().get("release_script"))

                    # Unsupported template: no release_script checkbox
                    idx_web = window.template_combo.findData("web-frontend")
                    self.assertGreaterEqual(idx_web, 0)
                    window.template_combo.setCurrentIndex(idx_web)
                    self.assertNotIn("release_script", window.option_checkboxes)
                    self.assertNotIn("Release-Skript", window.summary_features_label.text())
                finally:
                    window.close()

    def test_powershell_set_readme_version_badge(self):
        """Verifies rendered release.ps1 defines and executes Set-ReadmeVersionBadge properly."""
        script_text = render_release_script(
            "python-cli",
            self._base_context("demo-app"),
            assets_dir=self.assets_dir,
        )
        self.assertIn("function Set-ReadmeVersionBadge", script_text)

        if sys.platform != "win32" or not shutil.which("powershell.exe"):
            self.skipTest("Windows PowerShell is required for Set-ReadmeVersionBadge execution test.")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ps_script = tmp_dir / "release.ps1"
            ps_script.write_text(script_text, encoding="utf-8-sig")

            # Case 1: README with version + license badges
            repo_badges = tmp_dir / "with_badges"
            repo_badges.mkdir()
            readme_badges = repo_badges / "README.md"
            readme_badges.write_text(
                "# demo-app\n\n"
                "![Version](https://img.shields.io/badge/version-0.1.0-blue?style=flat)\n"
                "![Lizenz](https://img.shields.io/badge/license-MIT-green?style=flat)\n",
                encoding="utf-8",
            )

            # Case 2: README without Shields.io version badge
            repo_plain = tmp_dir / "plain"
            repo_plain.mkdir()
            plain_text = "# plain-app\n\nNo badges here.\n"
            readme_plain = repo_plain / "README.md"
            readme_plain.write_text(plain_text, encoding="utf-8")

            escaped_ps = str(ps_script).replace("'", "''")
            escaped_b = str(repo_badges).replace("'", "''")
            escaped_p = str(repo_plain).replace("'", "''")
            run_cmd = (
                "$tokens = $null; $errs = $null; "
                f"$ast = [System.Management.Automation.Language.Parser]::ParseFile('{escaped_ps}', [ref]$tokens, [ref]$errs); "
                "if ($errs.Count -gt 0) { Write-Error 'Parse failed'; exit 1 }; "
                "$fnNames = @('Write-Utf8NoBom', 'Set-ReadmeVersionBadge'); "
                "$fns = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $fnNames -contains $n.Name }, $true); "
                "foreach ($f in $fns) { Invoke-Expression $f.Extent.Text }; "
                f"$r1 = Set-ReadmeVersionBadge -RepoRoot '{escaped_b}' -NewVersion '1.2.3'; "
                f"$r2 = Set-ReadmeVersionBadge -RepoRoot '{escaped_p}' -NewVersion '1.2.3'; "
                "Write-Output \"R1:$([bool]$r1)\"; "
                "Write-Output \"R2:$([bool]$r2)\""
            )
            res = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", run_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res.returncode, 0, msg=f"{res.stdout}\n{res.stderr}")
            self.assertIn("R1:True", res.stdout)
            self.assertIn("R2:False", res.stdout)

            updated_txt = readme_badges.read_text(encoding="utf-8")
            self.assertIn("https://img.shields.io/badge/version-1.2.3-blue?style=flat", updated_txt)
            self.assertIn("https://img.shields.io/badge/license-MIT-green?style=flat", updated_txt)
            self.assertEqual(readme_plain.read_text(encoding="utf-8"), plain_text)


if __name__ == "__main__":
    unittest.main()
