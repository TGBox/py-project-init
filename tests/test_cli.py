import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from py_project_init.cli import run_cli
from py_project_init.core.launcher import LaunchResult


class TestCLI(unittest.TestCase):
    def test_list_templates(self):
        """Verifies --list displays all templates."""
        out = io.StringIO()
        with patch("sys.stdout", out):
            code = run_cli(["--list"])
        self.assertEqual(code, 0)
        output = out.getvalue()
        self.assertIn("empty-project", output)
        self.assertIn("python-cli", output)
        self.assertIn("node-ts", output)
        self.assertIn("rust-cli", output)
        self.assertIn("cpp-juce-vst", output)
        self.assertIn("rust-game", output)
        self.assertIn("godot-game", output)
        self.assertIn("ghostscript-wasm", output)
        self.assertIn("android-app", output)

    def test_generate_default_empty_project_via_cli(self):
        """Verifies generating a project from CLI without -t uses empty-project by default."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "default_empty_app",
                    "-p", temp_dir,
                    "-d", "Ohne Sprachwahl erstellt",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "default_empty_app"
            self.assertTrue(target.is_dir())
            self.assertTrue((target / ".git").is_dir())
            self.assertTrue((target / "README.md").exists())
            self.assertTrue((target / ".gitignore").exists())
            self.assertFalse((target / "pyproject.toml").exists())

    def test_generate_project_via_cli(self):
        """Verifies generating a project from command line."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "cli_test_app",
                    "-t", "python-cli",
                    "-p", temp_dir,
                    "-a", "CLI Developer",
                    "-e", "dev@example.com",
                    "-l", "MIT",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "cli_test_app"
            self.assertTrue(target.is_dir())
            self.assertTrue((target / "pyproject.toml").exists())
            self.assertTrue((target / ".git" / "hooks" / "pre-commit").exists())
            self.assertTrue((target / ".agents" / "rules").exists())

            pyproject_txt = (target / "pyproject.toml").read_text(encoding="utf-8")
            self.assertIn("CLI Developer", pyproject_txt)

            smarttests_val = subprocess.check_output(
                ["git", "config", "--get", "hooks.smarttests"], cwd=target, text=True
            ).strip()
            self.assertEqual(smarttests_val, "true")

    def test_no_smart_tests_flag(self):
        """Verifies --no-smart-tests configures hooks.smarttests to false."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "no_smart_app",
                    "-t", "python-cli",
                    "-p", temp_dir,
                    "--no-smart-tests",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "no_smart_app"
            smarttests_val = subprocess.check_output(
                ["git", "config", "--get", "hooks.smarttests"], cwd=target, text=True
            ).strip()
            self.assertEqual(smarttests_val, "false")

    def test_preview_via_cli(self):
        """Verifies --preview flag prints simulated files without writing to disk."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "preview_app",
                    "-t", "python-cli",
                    "-p", temp_dir,
                    "--preview"
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "preview_app"
            # Since it was preview only, the folder should not exist
            self.assertFalse(target.exists())
            output = out.getvalue()
            self.assertIn("pyproject.toml", output)
            self.assertIn("Vorschau:", output)

    def test_preview_cpp_juce_vst_via_cli(self):
        """Verifies --preview with -t cpp-juce-vst outputs CMake and C++ JUCE files."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "my-synth",
                    "-t", "cpp-juce-vst",
                    "-p", temp_dir,
                    "--preview"
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "my-synth"
            self.assertFalse(target.exists())
            output = out.getvalue()
            self.assertIn("CMakeLists.txt", output)
            self.assertIn("source/PluginProcessor.cpp", output)

    def test_preview_ghostscript_wasm_via_cli(self):
        """Verifies --preview with -t ghostscript-wasm outputs Vite, Worker, and TypeScript files."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "gs-pdf-app",
                    "-t", "ghostscript-wasm",
                    "-p", temp_dir,
                    "--preview"
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "gs-pdf-app"
            self.assertFalse(target.exists())
            output = out.getvalue()
            self.assertIn("vite.config.ts", output)
            self.assertIn("src/ghostscript/worker.ts", output)
            self.assertIn("src/ui.ts", output)

    def test_preview_android_app_via_cli(self):
        """Verifies --preview with -t android-app outputs Gradle KTS and Kotlin files."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "my-android-app",
                    "-t", "android-app",
                    "-p", temp_dir,
                    "--preview",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "my-android-app"
            self.assertFalse(target.exists())
            output = out.getvalue()
            self.assertIn("app/build.gradle.kts", output)
            self.assertIn("gradle/libs.versions.toml", output)
            self.assertIn("app/src/main/java/com/example/myandroidapp/MainActivity.kt", output)

    def test_cli_open_android_studio_dispatch(self):
        """Verifies --open android-studio is accepted and dispatches to launch_project."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out), patch(
                "py_project_init.cli.launch_project",
                return_value=LaunchResult(True, "In Android Studio geöffnet."),
            ) as mock_launch:
                code = run_cli([
                    "studio_app",
                    "-t", "android-app",
                    "-p", temp_dir,
                    "--open", "android-studio",
                ])
            self.assertEqual(code, 0)
            mock_launch.assert_called_once()
            self.assertEqual(mock_launch.call_args.args[0], "android-studio")

    def test_preview_godot_game_via_cli(self):
        """Verifies --preview with -t godot-game outputs Godot 4 project and GDScript files."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "my-godot-game",
                    "-t", "godot-game",
                    "-p", temp_dir,
                    "--preview",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "my-godot-game"
            self.assertFalse(target.exists())
            output = out.getvalue()
            self.assertIn("project.godot", output)
            self.assertIn("scenes/main.tscn", output)
            self.assertIn("scripts/core/game_state.gd", output)
            self.assertIn("tests/run_tests.gd", output)

    def test_cli_open_godot_dispatch(self):
        """Verifies --open godot is accepted and dispatches to launch_project."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out), patch(
                "py_project_init.cli.launch_project",
                return_value=LaunchResult(True, "Im Godot Editor geöffnet."),
            ) as mock_launch:
                code = run_cli([
                    "godot_open_app",
                    "-t", "godot-game",
                    "-p", temp_dir,
                    "--open", "godot",
                ])
            self.assertEqual(code, 0)
            mock_launch.assert_called_once()
            self.assertEqual(mock_launch.call_args.args[0], "godot")


    def test_cli_github_and_gitlab_mutually_exclusive(self):
        """Verifies error when both GitLab and GitHub are specified."""
        err = io.StringIO()
        with patch("sys.stderr", err):
            code = run_cli([
                "mutually_exclusive_app",
                "--gitlab-url", "https://gitlab.example.com",
                "--github",
            ])
        self.assertEqual(code, 1)
        self.assertIn("nicht beides gleichzeitig", err.getvalue())

    def test_cli_github_missing_token(self):
        """Verifies error when GitHub is requested but no token is found."""
        err = io.StringIO()
        with patch("py_project_init.cli.load_github_token", return_value=""), patch("sys.stderr", err):
            code = run_cli([
                "github_no_token_app",
                "--github",
            ])
        self.assertEqual(code, 1)
        self.assertIn("Kein GitHub-Token gefunden", err.getvalue())


    def test_cli_push_pipeline_options(self):
        """Verifies generating project with granular push pipeline CLI flags."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "cli_pipeline_app",
                    "-t", "python-cli",
                    "-p", temp_dir,
                    "--renew-tag-on-push",
                    "--test-cmd", "pytest -q",
                    "--build-exe",
                    "--build-cmd", "uv run pyinstaller main.py",
                    "--artifact-pattern", "dist/cli_pipeline_app.exe",
                    "--deploy-artifact",
                    "--external-repo", "https://example.com/repo-artifacts.git",
                    "--external-repo-branch", "release",
                    "--external-repo-dir", "downloads",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "cli_pipeline_app"
            self.assertTrue(target.is_dir())

            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.renewtagonpush"], cwd=target, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.testcmd"], cwd=target, text=True).strip(),
                "pytest -q"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.buildexe"], cwd=target, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.buildcmd"], cwd=target, text=True).strip(),
                "uv run pyinstaller main.py"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.artifactpattern"], cwd=target, text=True).strip(),
                "dist/cli_pipeline_app.exe"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.deployartifact"], cwd=target, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.externalrepo"], cwd=target, text=True).strip(),
                "https://example.com/repo-artifacts.git"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.externalrepobranch"], cwd=target, text=True).strip(),
                "release"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.externalrepodir"], cwd=target, text=True).strip(),
                "downloads"
            )

    def test_cli_retrofit_hooks_with_pipeline_flags(self):
        """Verifies retrofitting existing project with push pipeline CLI flags."""
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir) / "my_retrofit_cli_proj"
            proj.mkdir()
            (proj / "main.py").write_text("print('test')", encoding="utf-8")

            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "--retrofit-hooks", str(proj),
                    "--renew-tag-on-push",
                    "--build-exe",
                    "--build-cmd", "cargo build --release",
                    "--deploy-artifact",
                    "--external-repo", "git@github.com:myorg/binaries.git",
                ])
            self.assertEqual(code, 0)
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.renewtagonpush"], cwd=proj, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.buildexe"], cwd=proj, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.buildcmd"], cwd=proj, text=True).strip(),
                "cargo build --release"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.deployartifact"], cwd=proj, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.externalrepo"], cwd=proj, text=True).strip(),
                "git@github.com:myorg/binaries.git"
            )


    def test_cli_linter_options(self):
        """Verifies CLI flags for markdownlint, jsonlint, yamllint, and lintgate."""
        with tempfile.TemporaryDirectory() as temp_dir:
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "cli_linter_app",
                    "-t", "python-cli",
                    "-p", temp_dir,
                    "--markdown-lint-cmd", "markdownlint-cli2 **/*.md",
                    "--json-lint-cmd", "python -m json.tool",
                    "--yaml-lint",
                    "--yaml-lint-cmd", "yamllint .",
                    "--lint-gate",
                    "--lint-cmd", "uv run ruff check",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "cli_linter_app"
            self.assertTrue(target.is_dir())

            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.markdownlint"], cwd=target, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.markdownlintcmd"], cwd=target, text=True).strip(),
                "markdownlint-cli2 **/*.md"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.jsonlint"], cwd=target, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.jsonlintcmd"], cwd=target, text=True).strip(),
                "python -m json.tool"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.yamllint"], cwd=target, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.yamllintcmd"], cwd=target, text=True).strip(),
                "yamllint ."
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.lintgate"], cwd=target, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.lintcmd"], cwd=target, text=True).strip(),
                "uv run ruff check"
            )

    def test_cli_open_antigravity_and_claude(self):
        """Verifies --open triggers post-creation transfer for Antigravity IDE and Claude targets."""
        with tempfile.TemporaryDirectory() as temp_dir:
            for idx, open_target in enumerate(["antigravity", "claude-desktop", "claude-web"]):
                proj_name = f"cli_open_app_{idx}"
                out = io.StringIO()
                with patch("sys.stdout", out), \
                     patch(
                         "py_project_init.cli.launch_project",
                         return_value=LaunchResult(True, f"Geöffnet: {open_target}"),
                     ) as mock_launch:
                    code = run_cli([
                        proj_name,
                        "-t", "empty-project",
                        "-p", temp_dir,
                        "-d", "Open flag test",
                        "--no-hooks",
                        "--no-agents",
                        "--open", open_target,
                    ])
                self.assertEqual(code, 0)
                expected_dir = (Path(temp_dir) / proj_name).resolve()
                mock_launch.assert_called_once_with(
                    open_target,
                    expected_dir,
                    project_name=proj_name,
                    description="Open flag test",
                    template_id="empty-project",
                    language="Keine",
                )
                self.assertIn(f"Geöffnet: {open_target}", out.getvalue())

            # Failed launch prints warning to stderr but keeps exit code 0
            out = io.StringIO()
            err = io.StringIO()
            with patch("sys.stdout", out), \
                 patch("sys.stderr", err), \
                 patch(
                     "py_project_init.cli.launch_project",
                     return_value=LaunchResult(False, "Launcher nicht verfügbar"),
                 ):
                code = run_cli([
                    "cli_open_warn_app",
                    "-t", "empty-project",
                    "-p", temp_dir,
                    "--no-hooks",
                    "--no-agents",
                    "--open", "antigravity",
                ])
            self.assertEqual(code, 0)
            self.assertIn("Launcher nicht verfügbar", err.getvalue())

    def test_cli_icon_preview_generate_and_validation(self):
        """Verifies --icon flag works for preview, generation, and rejects missing files."""
        icon_path = Path(__file__).resolve().parent.parent / "assets" / "ProjectScaffolder.ico"
        with tempfile.TemporaryDirectory() as temp_dir:
            # Preview includes icon asset
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "cli_icon_preview",
                    "-t", "python-gui",
                    "-p", temp_dir,
                    "--icon", str(icon_path),
                    "--preview",
                ])
            self.assertEqual(code, 0)
            self.assertIn("assets/cli_icon_preview.ico", out.getvalue())

            # Full generation copies icon and sets hooks.appicon
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "cli_icon_app",
                    "-t", "empty-project",
                    "-p", temp_dir,
                    "--icon", str(icon_path),
                    "--no-agents",
                ])
            self.assertEqual(code, 0)
            target = Path(temp_dir) / "cli_icon_app"
            self.assertTrue((target / "assets" / "cli_icon_app.ico").is_file())
            self.assertEqual(
                subprocess.check_output(
                    ["git", "config", "--get", "hooks.appicon"], cwd=target, text=True
                ).strip(),
                "assets/cli_icon_app.ico",
            )

            # Missing icon returns exit code 1 with German error
            err = io.StringIO()
            with patch("sys.stderr", err):
                code = run_cli([
                    "cli_bad_icon",
                    "-t", "empty-project",
                    "-p", temp_dir,
                    "--icon", str(Path(temp_dir) / "missing.ico"),
                ])
            self.assertEqual(code, 1)
            self.assertIn("Ungültiges App-Icon", err.getvalue())

    def test_readme_badges_cli_flags(self):
        """Verifies README Shields.io badges are enabled by default and controlled by CLI flags."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # Default: version + MIT license badges
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "cli_badges_default",
                    "-t", "empty-project",
                    "-p", temp_dir,
                    "-l", "MIT",
                    "--no-hooks",
                    "--no-agents",
                ])
            self.assertEqual(code, 0)
            readme_default = (Path(temp_dir) / "cli_badges_default" / "README.md").read_text(encoding="utf-8")
            self.assertIn("![Version](https://img.shields.io/badge/version-0.1.0-blue?style=flat)", readme_default)
            self.assertIn("![Lizenz](https://img.shields.io/badge/license-MIT-green?style=flat)", readme_default)

            # --no-readme-badges: no badges inserted
            out = io.StringIO()
            with patch("sys.stdout", out):
                code = run_cli([
                    "cli_badges_off",
                    "-t", "empty-project",
                    "-p", temp_dir,
                    "-l", "MIT",
                    "--no-readme-badges",
                    "--no-hooks",
                    "--no-agents",
                ])
            self.assertEqual(code, 0)
            readme_off = (Path(temp_dir) / "cli_badges_off" / "README.md").read_text(encoding="utf-8")
            self.assertNotIn("img.shields.io/badge/", readme_off)

            # Empty / Keine license: version badge only
            for lic in ("", "Keine"):
                slug = "cli_badges_empty" if lic == "" else "cli_badges_keine"
                out = io.StringIO()
                with patch("sys.stdout", out):
                    code = run_cli([
                        slug,
                        "-t", "empty-project",
                        "-p", temp_dir,
                        "-l", lic,
                        "--no-hooks",
                        "--no-agents",
                    ])
                self.assertEqual(code, 0)
                readme_txt = (Path(temp_dir) / slug / "README.md").read_text(encoding="utf-8")
                self.assertIn("img.shields.io/badge/version-0.1.0-blue?style=flat", readme_txt)
                self.assertNotIn("img.shields.io/badge/license-", readme_txt)


if __name__ == "__main__":
    unittest.main()
