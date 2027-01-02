import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py_project_init.core.generator import TemplateManager
from py_project_init.core.subprocess_utils import hidden_subprocess_kwargs


class TestTemplateManager(unittest.TestCase):
    def setUp(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.templates_dir = self.base_dir / "templates"
        self.manager = TemplateManager(self.templates_dir)

    def test_templates_loaded(self):
        """Ensures all standard templates are loaded and empty-project is first."""
        self.assertIn("empty-project", self.manager.templates)
        self.assertEqual(next(iter(self.manager.templates.keys())), "empty-project")
        self.assertEqual(self.manager.templates["empty-project"].get("language"), "Keine")
        self.assertIn("python-cli", self.manager.templates)
        self.assertIn("python-fastapi", self.manager.templates)
        self.assertIn("python-gui", self.manager.templates)
        self.assertIn("python-game", self.manager.templates)
        self.assertIn("python-tui", self.manager.templates)
        self.assertIn("web-frontend", self.manager.templates)
        self.assertIn("web-fullstack", self.manager.templates)
        self.assertIn("go-app", self.manager.templates)
        self.assertIn("dotnet-app", self.manager.templates)
        self.assertIn("rust-cli", self.manager.templates)
        self.assertIn("rust-gui", self.manager.templates)
        self.assertIn("rust-game", self.manager.templates)
        self.assertIn("node-ts", self.manager.templates)
        self.assertIn("unity-game", self.manager.templates)
        self.assertIn("godot-game", self.manager.templates)
        self.assertIn("vscode-extension", self.manager.templates)
        self.assertIn("cpp-juce-vst", self.manager.templates)
        self.assertIn("ghostscript-wasm", self.manager.templates)
        self.assertIn("android-app", self.manager.templates)

    def test_get_available_hooks(self):
        """Ensures hooks are discovered with metadata."""
        hooks = self.manager.get_available_hooks()
        hook_ids = [h["id"] for h in hooks]
        self.assertIn("pre-commit", hook_ids)
        self.assertIn("post-commit", hook_ids)

        # Check metadata
        pre_commit = next(h for h in hooks if h["id"] == "pre-commit")
        self.assertTrue(len(pre_commit["name"]) > 0)
        self.assertTrue(len(pre_commit["description"]) > 0)

    def test_get_agent_manifest_and_recommendations(self):
        """Ensures agent rules and skills are discovered and recommended correctly."""
        manifest = self.manager.get_agent_manifest()
        self.assertTrue(len(manifest.get("rules", [])) > 0)
        self.assertTrue(len(manifest.get("skills", [])) > 0)

        # Python CLI recommendations
        py_rec = self.manager.get_recommended_agent_configs("python-cli", "Python")
        self.assertIn("general_guidelines", py_rec["rules"])
        self.assertIn("python_standards", py_rec["rules"])
        self.assertNotIn("fastapi_best_practices", py_rec["rules"])

        # Python FastAPI recommendations
        fastapi_rec = self.manager.get_recommended_agent_configs(
            "python-fastapi", "Python"
        )
        self.assertIn("fastapi_best_practices", fastapi_rec["rules"])

        # PySide6 GUI recommendations
        gui_rec = self.manager.get_recommended_agent_configs("python-gui", "Python")
        self.assertIn("pyside6_gui_conventions", gui_rec["rules"])

        # Python Game recommendations
        game_rec = self.manager.get_recommended_agent_configs("python-game", "Python")
        self.assertIn("game_development_guidelines", game_rec["rules"])

        # Web Frontend recommendations
        web_rec = self.manager.get_recommended_agent_configs(
            "web-frontend", "TypeScript"
        )
        self.assertIn("web_frontend_standards", web_rec["rules"])

        # Go recommendations
        go_rec = self.manager.get_recommended_agent_configs("go-app", "Go")
        self.assertIn("go_standards", go_rec["rules"])

        # .NET C# recommendations
        dotnet_rec = self.manager.get_recommended_agent_configs("dotnet-app", "C#")
        self.assertIn("csharp_standards", dotnet_rec["rules"])

        # Unity C# recommendations
        unity_rec = self.manager.get_recommended_agent_configs("unity-game", "C#")
        self.assertIn("unity_csharp_standards", unity_rec["rules"])
        self.assertIn("unity-meta-checker", unity_rec["skills"])

        # Godot 4 recommendations
        godot_rec = self.manager.get_recommended_agent_configs(
            "godot-game", "GDScript / C#"
        )
        self.assertIn("general_guidelines", godot_rec["rules"])
        self.assertIn("godot_game_standards", godot_rec["rules"])
        self.assertIn("godot-scene-checker", godot_rec["skills"])
        self.assertIn("test-runner", godot_rec["skills"])

        # VS Code Extension recommendations
        vscode_rec = self.manager.get_recommended_agent_configs("vscode-extension", "TypeScript")
        self.assertIn("typescript_standards", vscode_rec["rules"])
        self.assertIn("vscode_extension_guidelines", vscode_rec["rules"])
        self.assertNotIn("web_frontend_standards", vscode_rec["rules"])

        # C++ JUCE VST recommendations
        juce_rec = self.manager.get_recommended_agent_configs("cpp-juce-vst", "C++")
        self.assertIn("general_guidelines", juce_rec["rules"])
        self.assertIn("cpp_juce_vst_standards", juce_rec["rules"])
        self.assertIn("code-review", juce_rec["skills"])
        self.assertIn("test-runner", juce_rec["skills"])

        # Empty Project recommendations (no language chosen)
        empty_rec = self.manager.get_recommended_agent_configs("empty-project", "Keine")
        self.assertEqual(empty_rec["rules"], ["general_guidelines"])
        self.assertEqual(empty_rec["skills"], ["code-review", "test-runner"])

        # Rust Game recommendations
        rust_game_rec = self.manager.get_recommended_agent_configs("rust-game", "Rust")
        self.assertIn("general_guidelines", rust_game_rec["rules"])
        self.assertIn("rust_standards", rust_game_rec["rules"])
        self.assertIn("rust_game_standards", rust_game_rec["rules"])

        # Ghostscript WASM recommendations
        gs_wasm_rec = self.manager.get_recommended_agent_configs(
            "ghostscript-wasm", "TypeScript"
        )
        self.assertIn("general_guidelines", gs_wasm_rec["rules"])
        self.assertIn("typescript_standards", gs_wasm_rec["rules"])
        self.assertIn("web_frontend_standards", gs_wasm_rec["rules"])
        self.assertIn("ghostscript_wasm_standards", gs_wasm_rec["rules"])
        self.assertIn("code-review", gs_wasm_rec["skills"])
        self.assertIn("test-runner", gs_wasm_rec["skills"])

        # Android Kotlin recommendations
        android_rec = self.manager.get_recommended_agent_configs("android-app", "Kotlin")
        self.assertIn("general_guidelines", android_rec["rules"])
        self.assertIn("android_kotlin_standards", android_rec["rules"])
        self.assertIn("code-review", android_rec["skills"])
        self.assertIn("test-runner", android_rec["skills"])

    def test_merge_gitignore(self):
        """Verifies intelligent merging of gitignore without duplicates."""
        existing = ".venv/\n__pycache__/\nbuild/\n"
        incoming = "__pycache__\ndist\n.venv\ncustom_secret.env\n"
        merged = self.manager._merge_gitignore(existing, incoming)
        lines = merged.splitlines()

        self.assertIn(".venv/", lines)
        self.assertIn("custom_secret.env", lines)
        # Verify no duplicate entries
        self.assertEqual(lines.count(".venv/"), 1)
        self.assertEqual(lines.count("custom_secret.env"), 1)

    def test_generation_with_hooks_and_agent_configs(self):
        """Performs a real generation test in a temp directory."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target_dir = Path(temp_dir) / "test_app"
            context = {
                "project_name": "test_app",
                "project_slug": "test_app",
                "description": "Test project for automated verification",
                "author": "Tester",
                "author_email": "tester@example.com",
                "license": "MIT",
                "custom_scripts": {"lint": "ruff check .", "format": "ruff format ."},
                "docker": False,
                "github_actions": True,
                "vscode": True,
                "enable_git_hooks": True,
                "selected_git_hooks": ["pre-commit", "post-commit"],
                "enable_agent_configs": True,
                "selected_agent_rules": ["general_guidelines", "python_standards"],
                "selected_agent_skills": ["code-review"],
            }

            self.manager.generate(
                target_dir=target_dir,
                template_id="python-cli",
                context=context,
                log_callback=lambda msg: None,
            )

            # Check git repo was initialized
            self.assertTrue((target_dir / ".git").exists())

            # Check hooks installed
            self.assertTrue((target_dir / ".git" / "hooks" / "pre-commit").exists())
            self.assertTrue((target_dir / ".git" / "hooks" / "post-commit").exists())

            # Check agent configs generated
            self.assertTrue(
                (target_dir / ".agents" / "rules" / "general_guidelines.md").exists()
            )
            self.assertTrue(
                (target_dir / ".agents" / "rules" / "python_standards.md").exists()
            )
            self.assertTrue(
                (
                    target_dir / ".agents" / "skills" / "code-review" / "SKILL.md"
                ).exists()
            )
            self.assertTrue((target_dir / "AGENTS.md").exists())

            # Check pyproject.toml rendered with author, license, and scripts
            pyproject_content = (target_dir / "pyproject.toml").read_text(
                encoding="utf-8"
            )
            self.assertIn("Tester", pyproject_content)
            self.assertIn("tester@example.com", pyproject_content)
            self.assertIn("MIT", pyproject_content)
            # Shell commands are not allowed there and would make "uv sync" fail
            self.assertNotIn("ruff check .", pyproject_content)
            self.assertIn('lint = "src.tools:lint_code"', pyproject_content)

    def test_generate_empty_project(self):
        """Verifies generating a project with the language-agnostic empty-project template."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target_dir = Path(temp_dir) / "blank_repo"
            context = {
                "project_name": "blank-repo",
                "project_slug": "blank_repo",
                "description": "Leeres Projekt ohne spezifische Sprache",
                "language": "Keine",
                "author": "Tester",
                "author_email": "tester@example.com",
                "license": "MIT",
                "custom_scripts": {},
                "enable_git_hooks": True,
                "selected_git_hooks": ["pre-commit", "commit-msg", "post-commit"],
                "enable_agent_configs": True,
                "selected_agent_rules": ["general_guidelines"],
                "selected_agent_skills": ["code-review"],
            }

            problems = self.manager.generate(
                target_dir=target_dir,
                template_id="empty-project",
                context=context,
                log_callback=lambda msg: None,
            )
            self.assertEqual(problems, [])
            self.assertTrue((target_dir / ".git").exists())
            self.assertTrue((target_dir / "README.md").exists())
            self.assertTrue((target_dir / ".gitignore").exists())
            self.assertTrue((target_dir / "AGENTS.md").exists())
            self.assertTrue((target_dir / ".git" / "hooks" / "pre-commit").exists())
            self.assertFalse((target_dir / "pyproject.toml").exists())
            self.assertFalse((target_dir / "package.json").exists())
            self.assertFalse((target_dir / "Cargo.toml").exists())

            readme_txt = (target_dir / "README.md").read_text(encoding="utf-8")
            self.assertIn("# blank-repo", readme_txt)
            self.assertIn("Leeres Projekt ohne spezifische Sprache", readme_txt)
            self._assert_markdownlint_compliant(readme_txt)

    def test_generate_node_ts_project(self):
        """Verifies that a TypeScript project generates correct package.json scripts and test files."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target_dir = Path(temp_dir) / "ts_app"
            context = {
                "project_name": "ts-app",
                "project_slug": "ts_app",
                "description": "TypeScript test application",
                "author": "TS Tester",
                "author_email": "ts@example.com",
                "license": "MIT",
                "custom_scripts": {
                    "main": "node dist/index.js",
                    "test": "vitest run",
                    "build": "tsc",
                    "format": "prettier --write .",
                    "lint": "eslint .",
                },
                "docker": False,
                "github_actions": True,
                "vscode": True,
                "enable_git_hooks": True,
                "selected_git_hooks": ["pre-push", "post-commit"],
                "enable_agent_configs": True,
                "selected_agent_rules": ["general_guidelines", "typescript_standards"],
                "selected_agent_skills": ["code-review", "test-runner"],
            }

            self.manager.generate(
                target_dir=target_dir,
                template_id="node-ts",
                context=context,
                log_callback=lambda msg: None,
            )

            # Check files created
            self.assertTrue((target_dir / "package.json").exists())
            self.assertTrue((target_dir / "tsconfig.json").exists())
            self.assertTrue((target_dir / "src" / "index.ts").exists())
            self.assertTrue((target_dir / "tests" / "index.test.ts").exists())
            self.assertTrue((target_dir / ".git" / "hooks" / "pre-push").exists())

            # Check package.json scripts contain vitest and no pytest
            pkg_content = (target_dir / "package.json").read_text(encoding="utf-8")
            self.assertIn('"test": "vitest run"', pkg_content)
            self.assertNotIn("pytest", pkg_content)

    def test_hyphen_project_naming_and_flat_structure(self):
        """Verifies projects with hyphens retain exact name in commands and use flat src structure."""
        with tempfile.TemporaryDirectory() as temp_dir:
            proj_name = "py-aether-forge"
            target_dir = Path(temp_dir) / proj_name
            context = {
                "project_name": proj_name,
                "project_slug": "py_aether_forge",
                "description": "Aether Forge Project",
                "author": "Aether Dev",
                "author_email": "dev@aether.org",
                "license": "MIT",
                "custom_scripts": {},
                "docker": False,
                "github_actions": False,
                "vscode": False,
                "enable_git_hooks": False,
                "enable_agent_configs": False,
            }

            self.manager.generate(
                target_dir=target_dir,
                template_id="python-cli",
                context=context,
                log_callback=lambda msg: None,
            )

            # 1. Target directory has exact hyphenated name
            self.assertEqual(target_dir.name, "py-aether-forge")

            # 2. Structure inside src/ is flat: src/main.py, src/build.py, etc.
            self.assertTrue((target_dir / "src" / "main.py").exists())
            self.assertTrue((target_dir / "src" / "build.py").exists())
            self.assertTrue((target_dir / "src" / "tools.py").exists())

            # 3. No internal folder with swapped characters exists
            self.assertFalse((target_dir / "src" / "py_aether_forge").exists())

            # 4. pyproject.toml contains exact name and commands without character swapping
            pyproject_txt = (target_dir / "pyproject.toml").read_text(encoding="utf-8")
            self.assertIn('name = "py-aether-forge"', pyproject_txt)
            self.assertIn('py-aether-forge = "src.main:main"', pyproject_txt)
            self.assertIn('main = "src.main:main"', pyproject_txt)
            self.assertIn('test = "pytest:main"', pyproject_txt)
            self.assertIn('build = "src.build:main"', pyproject_txt)

    def test_preview_simulation(self):
        """Verifies in-memory preview simulates generation without touching disk."""
        context = {
            "project_name": "preview_project",
            "project_slug": "preview_project",
            "description": "Preview test description",
            "author": "Preview Tester",
            "author_email": "preview@example.com",
            "license": "MIT",
            "custom_scripts": {"start": "python main.py"},
            "docker": False,
            "github_actions": True,
            "vscode": True,
            "enable_git_hooks": True,
            "selected_git_hooks": ["pre-commit", "commit-msg"],
            "enable_agent_configs": True,
            "selected_agent_rules": ["general_guidelines"],
            "selected_agent_skills": ["code-review"],
        }
        files_map = self.manager.preview("python-cli", context)
        self.assertIn("pyproject.toml", files_map)
        self.assertIn(".git/hooks/pre-commit", files_map)
        self.assertIn(".git/hooks/commit-msg", files_map)
        self.assertIn(".agents/rules/general_guidelines.md", files_map)
        self.assertIn("AGENTS.md", files_map)

        # Check rendered content in preview
        pyproject_preview = files_map["pyproject.toml"]["content"]
        self.assertIn("preview_project", pyproject_preview)
        self.assertIn("Preview Tester", pyproject_preview)

    def test_preview_python_game_and_tui(self):
        """Verifies template rendering and preview for python-game and python-tui."""
        # 1. python-game with Pygame-ce
        game_ctx = {
            "project_name": "space_invaders",
            "project_slug": "space_invaders",
            "description": "2D Space Shooter",
            "framework": "pygame-ce",
            "github_actions": True,
            "vscode": True,
            "enable_git_hooks": False,
            "enable_agent_configs": True,
            "selected_agent_rules": [
                "general_guidelines",
                "game_development_guidelines",
            ],
            "selected_agent_skills": ["code-review"],
        }
        game_files = self.manager.preview("python-game", game_ctx)
        self.assertIn("pyproject.toml", game_files)
        self.assertIn("src/main.py", game_files)
        self.assertIn("src/settings.py", game_files)
        self.assertIn("tests/test_game.py", game_files)
        self.assertIn(".agents/rules/game_development_guidelines.md", game_files)
        self.assertIn("pygame-ce", game_files["pyproject.toml"]["content"])
        self.assertIn("F11", game_files["src/main.py"]["content"])

        # 2. python-game with Arcade
        game_ctx["framework"] = "arcade"
        arcade_files = self.manager.preview("python-game", game_ctx)
        self.assertIn("arcade", arcade_files["pyproject.toml"]["content"])
        self.assertIn("arcade.Window", arcade_files["src/main.py"]["content"])

        # 3. python-tui
        tui_ctx = {
            "project_name": "system_monitor",
            "project_slug": "system_monitor",
            "description": "Terminal Monitor",
            "github_actions": True,
            "vscode": True,
            "enable_git_hooks": False,
            "enable_agent_configs": False,
        }
        tui_files = self.manager.preview("python-tui", tui_ctx)
        self.assertIn("pyproject.toml", tui_files)
        self.assertIn("src/app.py", tui_files)
        self.assertIn("src/main.py", tui_files)
        self.assertIn("tests/test_app.py", tui_files)
        self.assertIn("textual", tui_files["pyproject.toml"]["content"])
        self.assertIn("SystemMonitorApp", tui_files["src/app.py"]["content"])
        self.assertIn("__test__ = False", tui_files["src/app.py"]["content"])
        self.assertNotIn("font-size", tui_files["src/app.py"]["content"])
        self.assertIn("TestAppLifecycle", tui_files["tests/test_app.py"]["content"])

    def test_preview_web_frontend_and_fullstack(self):
        """Verifies template rendering and preview for web-frontend and web-fullstack."""
        # 1. web-frontend (React)
        react_ctx = {
            "project_name": "dashboard_app",
            "project_slug": "dashboard_app",
            "description": "React Dashboard",
            "framework": "react",
            "github_actions": True,
            "docker": True,
            "enable_git_hooks": False,
            "enable_agent_configs": True,
            "selected_agent_rules": ["web_frontend_standards"],
            "selected_agent_skills": ["code-review"],
        }
        react_files = self.manager.preview("web-frontend", react_ctx)
        self.assertIn("package.json", react_files)
        self.assertIn("src/App.tsx", react_files)
        self.assertIn("src/main.tsx", react_files)
        self.assertIn("src/vite-env.d.ts", react_files)
        self.assertIn("tests/App.test.tsx", react_files)
        self.assertIn("Dockerfile", react_files)
        self.assertIn("nginx.conf", react_files)
        self.assertIn(".agents/rules/web_frontend_standards.md", react_files)
        self.assertIn("react", react_files["package.json"]["content"])
        # Ensure no unused React imports that trigger TS6133
        self.assertNotIn("import React", react_files["src/App.tsx"]["content"])
        self.assertNotIn("import React", react_files["tests/App.test.tsx"]["content"])

        # 2. web-frontend (Vue)
        vue_ctx = dict(react_ctx, framework="vue", docker=False)
        vue_files = self.manager.preview("web-frontend", vue_ctx)
        self.assertIn("src/App.vue", vue_files)
        self.assertIn("src/main.ts", vue_files)
        self.assertIn("src/vite-env.d.ts", vue_files)
        self.assertIn("*.vue", vue_files["src/vite-env.d.ts"]["content"])
        self.assertNotIn("Dockerfile", vue_files)

        # 3. web-fullstack
        fullstack_ctx = {
            "project_name": "saas_platform",
            "project_slug": "saas_platform",
            "description": "Fullstack Platform",
            "docker": True,
            "github_actions": True,
            "vscode": True,
            "enable_git_hooks": False,
            "enable_agent_configs": True,
            "selected_agent_rules": [
                "fastapi_best_practices",
                "web_frontend_standards",
            ],
            "selected_agent_skills": ["code-review"],
        }
        fs_files = self.manager.preview("web-fullstack", fullstack_ctx)
        self.assertIn("docker-compose.yml", fs_files)
        self.assertIn("backend/pyproject.toml", fs_files)
        self.assertIn("backend/src/main.py", fs_files)
        self.assertIn("backend/tests/test_api.py", fs_files)
        self.assertIn("frontend/package.json", fs_files)
        self.assertIn("frontend/src/App.tsx", fs_files)
        self.assertIn("frontend/src/vite-env.d.ts", fs_files)
        self.assertIn("frontend/tests/App.test.tsx", fs_files)
        self.assertIn("frontend/vite.config.ts", fs_files)
        self.assertIn("/api/health", fs_files["backend/src/main.py"]["content"])
        self.assertIn("proxy", fs_files["frontend/vite.config.ts"]["content"])
        # Ensure no unused React imports that trigger TS6133
        self.assertNotIn("import React", fs_files["frontend/src/App.tsx"]["content"])
        self.assertNotIn(
            "import React", fs_files["frontend/tests/App.test.tsx"]["content"]
        )

    def test_preview_go_and_dotnet_app(self):
        """Verifies template rendering and preview for go-app and dotnet-app."""
        # 1. go-app (CLI)
        go_ctx = {
            "project_name": "backup_tool",
            "project_slug": "backup_tool",
            "description": "Go Backup CLI",
            "app_type": "cli",
            "github_actions": True,
            "docker": False,
            "enable_git_hooks": False,
            "enable_agent_configs": True,
            "selected_agent_rules": ["go_standards"],
            "selected_agent_skills": ["code-review"],
        }
        go_files = self.manager.preview("go-app", go_ctx)
        self.assertIn("go.mod", go_files)
        self.assertIn("main.go", go_files)
        self.assertIn("main_test.go", go_files)
        self.assertIn(".agents/rules/go_standards.md", go_files)
        self.assertIn("module backup_tool", go_files["go.mod"]["content"])
        self.assertNotIn("chi", go_files["go.mod"]["content"])

        # 2. go-app (Service)
        go_svc_ctx = dict(go_ctx, app_type="service", docker=True)
        go_svc_files = self.manager.preview("go-app", go_svc_ctx)
        self.assertIn("chi", go_svc_files["go.mod"]["content"])
        self.assertIn("SetupRouter", go_svc_files["main.go"]["content"])
        self.assertIn("Dockerfile", go_svc_files)

        # 3. dotnet-app (Web API)
        dotnet_ctx = {
            "project_name": "InvoiceService",
            "project_slug": "invoice_service",
            "description": "Invoice API",
            "app_type": "webapi",
            "dotnet_version": "net8.0",
            "github_actions": True,
            "docker": True,
            "enable_git_hooks": False,
            "enable_agent_configs": True,
            "selected_agent_rules": ["csharp_standards"],
            "selected_agent_skills": ["code-review"],
        }
        dotnet_files = self.manager.preview("dotnet-app", dotnet_ctx)
        self.assertIn("InvoiceService.sln", dotnet_files)
        self.assertIn("src/InvoiceService.csproj", dotnet_files)
        self.assertIn("src/Program.cs", dotnet_files)
        self.assertIn("tests/InvoiceService.Tests.csproj", dotnet_files)
        self.assertIn("tests/UnitTest1.cs", dotnet_files)
        self.assertIn(".agents/rules/csharp_standards.md", dotnet_files)
        self.assertIn("net8.0", dotnet_files["src/InvoiceService.csproj"]["content"])
        self.assertIn(
            "WebApplication.CreateBuilder", dotnet_files["src/Program.cs"]["content"]
        )
        self.assertIn("using Xunit;", dotnet_files["tests/UnitTest1.cs"]["content"])
        self.assertIn(
            "InvoiceService.csproj", dotnet_files["InvoiceService.sln"]["content"]
        )
        self.assertIn("Dockerfile", dotnet_files)

    def test_preview_unity_game(self):
        """Verifies template rendering and preview for unity-game."""
        ctx = {
            "project_name": "AetherForge",
            "project_slug": "aether_forge",
            "unity_version": "6000.0",
            "render_pipeline": "urp",
            "dimension": "3d",
            "new_input_system": True,
            "test_framework": True,
            "github_actions": True,
            "vscode": True,
            "enable_git_hooks": True,
            "selected_git_hooks": ["pre-commit", "commit-msg", "post-commit"],
            "enable_agent_configs": True,
            "selected_agent_rules": ["unity_csharp_standards"],
            "selected_agent_skills": ["unity-meta-checker"],
        }
        files = self.manager.preview("unity-game", ctx)
        self.assertIn("Assets/Scripts/AetherForge.asmdef", files)
        self.assertIn("Assets/Scripts/AetherForge.asmdef.meta", files)
        self.assertIn("Assets/Scripts/Core/GameManager.cs", files)
        self.assertIn("Assets/Scripts/Core/GameManager.cs.meta", files)
        self.assertIn("Assets/Scripts/Core/ScreenModeController.cs", files)
        self.assertIn("Assets/Scripts/Core/ScreenModeController.cs.meta", files)
        self.assertIn("Assets/Scripts/Gameplay/PlayerController.cs", files)
        self.assertIn("Assets/Scripts/Gameplay/PlayerController.cs.meta", files)
        self.assertIn("Assets/Scenes/MainScene.unity", files)
        self.assertIn("Assets/Scenes/MainScene.unity.meta", files)
        self.assertIn("Assets/Tests/AetherForge.Tests.asmdef", files)
        self.assertIn("Assets/Tests/AetherForge.Tests.asmdef.meta", files)
        self.assertIn("Assets/Tests/EditMode/GameManagerEditModeTests.cs", files)
        self.assertIn("Assets/Tests/EditMode/GameManagerEditModeTests.cs.meta", files)
        self.assertIn("Assets/Tests/PlayMode/GameManagerPlayModeTests.cs", files)
        self.assertIn("Assets/Tests/PlayMode/GameManagerPlayModeTests.cs.meta", files)
        self.assertIn("ProjectSettings/ProjectVersion.txt", files)
        self.assertIn("ProjectSettings/ProjectSettings.asset", files)
        self.assertIn("ProjectSettings/EditorSettings.asset", files)
        self.assertIn("Packages/manifest.json", files)
        self.assertIn(".gitignore", files)
        self.assertIn(".gitattributes", files)
        self.assertIn(".agents/rules/unity_csharp_standards.md", files)
        self.assertIn(".agents/skills/unity-meta-checker/SKILL.md", files)
        self.assertIn(".github/workflows/unity-ci.yml", files)
        self.assertIn(".vscode/extensions.json", files)
        self.assertIn(".vscode/settings.json", files)
        self.assertIn("6000.0", files["ProjectSettings/ProjectVersion.txt"]["content"])
        self.assertIn("AetherForge", files["ProjectSettings/ProjectSettings.asset"]["content"])
        self.assertIn("ScreenModeController", files["Assets/Scripts/Core/ScreenModeController.cs"]["content"])
        self.assertIn("KeyCode.F11", files["Assets/Scripts/Core/ScreenModeController.cs"]["content"])
        self.assertIn("com.unity.inputsystem", files["Packages/manifest.json"]["content"])

    def test_preview_godot_game(self):
        """Verifies template rendering and conditional files for godot-game variants."""
        import json

        # 1. GDScript + 2D + Forward+ (full setup)
        ctx_gd = {
            "project_name": "SkyRunner",
            "project_slug": "sky_runner",
            "description": "Ein Godot-Testspiel",
            "godot_version": "4.4",
            "scripting_language": "gdscript",
            "dimension": "2d",
            "renderer": "forward_plus",
            "enable_tests": True,
            "github_actions": True,
            "vscode": True,
            "enable_agent_configs": True,
            "selected_agent_rules": ["general_guidelines", "godot_game_standards"],
            "selected_agent_skills": ["godot-scene-checker", "test-runner"],
        }
        files_gd = self.manager.preview("godot-game", ctx_gd)
        self.assertIn("project.godot", files_gd)
        self.assertIn("icon.svg", files_gd)
        self.assertIn("scenes/main.tscn", files_gd)
        self.assertIn("scripts/main.gd", files_gd)
        self.assertIn("scripts/core/game_state.gd", files_gd)
        self.assertIn("scripts/core/game_manager.gd", files_gd)
        self.assertIn("scripts/core/screen_mode_controller.gd", files_gd)
        self.assertIn("scripts/gameplay/player_controller.gd", files_gd)
        self.assertIn("tests/run_tests.gd", files_gd)
        self.assertIn("tests/test_game_state.gd", files_gd)
        self.assertIn(".github/workflows/godot-ci.yml", files_gd)
        self.assertIn(".vscode/extensions.json", files_gd)
        self.assertIn(".vscode/settings.json", files_gd)
        self.assertIn(".vscode/tasks.json", files_gd)
        self.assertIn(".vscode/launch.json", files_gd)
        self.assertIn(".agents/rules/godot_game_standards.md", files_gd)
        self.assertIn(".agents/skills/godot-scene-checker/SKILL.md", files_gd)
        # Ensure no C# files leaked into GDScript variant
        self.assertFalse(
            any(p.endswith((".cs", ".csproj", ".sln")) for p in files_gd),
            f"Unexpected C# files in GDScript variant: {[p for p in files_gd if p.endswith(('.cs', '.csproj', '.sln'))]}",
        )
        # Ensure no .gdignore in asset directories
        self.assertFalse(any(p.endswith(".gdignore") for p in files_gd))
        # Ensure all .vscode/*.json files are strict valid JSON
        for rel_path, entry in files_gd.items():
            if rel_path.startswith(".vscode/") and rel_path.endswith(".json"):
                parsed = json.loads(entry["content"])
                self.assertIsInstance(parsed, dict)
        project_godot_gd = files_gd["project.godot"]["content"]
        self.assertIn('config/version="0.1.0"', project_godot_gd)
        self.assertIn("toggle_fullscreen", project_godot_gd)
        self.assertIn("KEY_F11", files_gd["scripts/core/screen_mode_controller.gd"]["content"])

        # 2. C# + 3D + Compatibility (with hyphen in project_name)
        ctx_cs = {
            "project_name": "neon-orbit",
            "project_slug": "neon_orbit",
            "godot_version": "4.3",
            "scripting_language": "csharp",
            "dimension": "3d",
            "renderer": "compatibility",
            "enable_tests": True,
            "github_actions": True,
            "vscode": True,
        }
        files_cs = self.manager.preview("godot-game", ctx_cs)
        self.assertIn("neon-orbit.csproj", files_cs)
        self.assertIn("neon-orbit.sln", files_cs)
        self.assertIn("scripts/Main.cs", files_cs)
        self.assertIn("scripts/core/GameState.cs", files_cs)
        self.assertIn("scripts/core/GameManager.cs", files_cs)
        self.assertIn("scripts/core/ScreenModeController.cs", files_cs)
        self.assertIn("scripts/gameplay/PlayerController.cs", files_cs)
        self.assertIn("tests/csharp/neon-orbit.Tests.csproj", files_cs)
        self.assertIn("tests/csharp/GameStateTests.cs", files_cs)
        # Ensure no GDScript files leaked into C# variant
        self.assertFalse(
            any(p.endswith(".gd") for p in files_cs),
            f"Unexpected GDScript files in C# variant: {[p for p in files_cs if p.endswith('.gd')]}",
        )
        # Strict JSON validation for C# VS Code configs
        for rel_path, entry in files_cs.items():
            if rel_path.startswith(".vscode/") and rel_path.endswith(".json"):
                parsed = json.loads(entry["content"])
                self.assertIsInstance(parsed, dict)
        self.assertIn("gl_compatibility", files_cs["project.godot"]["content"])
        self.assertIn("namespace NeonOrbit.Core;", files_cs["scripts/core/GameState.cs"]["content"])
        self.assertNotIn("using Godot;", files_cs["scripts/core/GameState.cs"]["content"])
        self.assertIn("DefaultItemExcludes", files_cs["neon-orbit.csproj"]["content"])
        self.assertIn("tests/**", files_cs["neon-orbit.csproj"]["content"])

        # 3. Minimal (tests, CI, VS Code disabled)
        ctx_min = {
            "project_name": "TinyGodot",
            "project_slug": "tiny_godot",
            "godot_version": "4.4",
            "scripting_language": "gdscript",
            "dimension": "3d",
            "renderer": "mobile",
            "enable_tests": False,
            "github_actions": False,
            "vscode": False,
        }
        files_min = self.manager.preview("godot-game", ctx_min)
        self.assertNotIn("tests/run_tests.gd", files_min)
        self.assertNotIn(".github/workflows/godot-ci.yml", files_min)
        self.assertNotIn(".vscode/settings.json", files_min)
        self.assertIn("CharacterBody3D", files_min["scenes/main.tscn"]["content"])

    def test_preview_vscode_extension(self):
        """Verifies template rendering and preview for vscode-extension variants."""
        import json

        # 1. Webview + esbuild variant
        ctx_webview = {
            "project_name": "my-vscode-ext",
            "project_slug": "my_vscode_ext",
            "description": "Test VS Code Extension",
            "author": "Dev Author",
            "license": "MIT",
            "extension_type": "webview",
            "bundler": "esbuild",
            "github_actions": True,
            "enable_agent_configs": True,
            "selected_agent_rules": ["vscode_extension_guidelines"],
        }
        files_wv = self.manager.preview("vscode-extension", ctx_webview)
        self.assertIn("package.json", files_wv)
        self.assertIn("tsconfig.json", files_wv)
        self.assertIn("esbuild.mjs", files_wv)
        self.assertIn(".vscode/launch.json", files_wv)
        self.assertIn(".vscode/tasks.json", files_wv)
        self.assertIn(".vscode/extensions.json", files_wv)
        self.assertIn("src/extension.ts", files_wv)
        self.assertIn("src/webviewProvider.ts", files_wv)
        self.assertNotIn("src/treeDataProvider.ts", files_wv)
        self.assertIn("tests/extension.test.ts", files_wv)
        self.assertIn(".github/workflows/ci.yml", files_wv)
        self.assertIn(".agents/rules/vscode_extension_guidelines.md", files_wv)

        # Verify all JSON files in preview are valid strict JSON
        for rel_path, entry in files_wv.items():
            if rel_path.endswith(".json") and not entry["is_dir"]:
                parsed = json.loads(entry["content"])
                self.assertIsInstance(parsed, dict)

        pkg_wv = json.loads(files_wv["package.json"]["content"])
        self.assertEqual(pkg_wv["main"], "./dist/extension.js")
        self.assertIn("views", pkg_wv["contributes"])

        # 2. TreeView + tsc variant
        ctx_tree = {
            "project_name": "my-tree-ext",
            "project_slug": "my_tree_ext",
            "extension_type": "treeview",
            "bundler": "tsc",
            "github_actions": False,
        }
        files_tree = self.manager.preview("vscode-extension", ctx_tree)
        self.assertNotIn("esbuild.mjs", files_tree)
        self.assertIn("src/treeDataProvider.ts", files_tree)
        self.assertNotIn("src/webviewProvider.ts", files_tree)
        self.assertNotIn(".github/workflows/ci.yml", files_tree)
        pkg_tree = json.loads(files_tree["package.json"]["content"])
        self.assertEqual(pkg_tree["main"], "./out/extension.js")

    def test_preview_cpp_juce_vst(self):
        """Verifies template rendering and preview for cpp-juce-vst variants."""
        import json

        # 1. Audio-Effekt + FetchContent + C++20 + VST3/Standalone + Tests + CI + VS Code
        ctx_fx = {
            "project_name": "my-gain-fx",
            "project_slug": "my_gain_fx",
            "description": "Stereo Gain VST3 Plugin",
            "author": "Audio Dev",
            "plugin_type": "effect",
            "juce_source": "fetchcontent",
            "cpp_standard": "20",
            "plugin_formats": "vst3_standalone",
            "enable_tests": True,
            "github_actions": True,
            "vscode": True,
            "enable_agent_configs": True,
            "selected_agent_rules": ["general_guidelines", "cpp_juce_vst_standards"],
            "selected_agent_skills": ["code-review", "test-runner"],
        }
        files_fx = self.manager.preview("cpp-juce-vst", ctx_fx)
        self.assertIn("CMakeLists.txt", files_fx)
        self.assertIn("CMakePresets.json", files_fx)
        self.assertIn(".clang-format", files_fx)
        self.assertIn(".gitignore", files_fx)
        self.assertIn("README.md", files_fx)
        self.assertIn("source/PluginProcessor.h", files_fx)
        self.assertIn("source/PluginProcessor.cpp", files_fx)
        self.assertIn("source/PluginEditor.h", files_fx)
        self.assertIn("source/PluginEditor.cpp", files_fx)
        self.assertIn("source/dsp/GainProcessor.h", files_fx)
        self.assertNotIn("source/dsp/SynthVoice.h", files_fx)
        self.assertNotIn("source/dsp/MidiTransposer.h", files_fx)
        self.assertIn("tests/CMakeLists.txt", files_fx)
        self.assertIn("tests/PluginProcessorTest.cpp", files_fx)
        self.assertIn(".github/workflows/ci.yml", files_fx)
        self.assertIn(".vscode/extensions.json", files_fx)
        self.assertIn(".vscode/settings.json", files_fx)
        self.assertIn(".vscode/tasks.json", files_fx)
        self.assertIn(".agents/rules/cpp_juce_vst_standards.md", files_fx)

        cmake_fx = files_fx["CMakeLists.txt"]["content"]
        self.assertIn("FetchContent", cmake_fx)
        self.assertIn("JUCE", cmake_fx)
        self.assertIn("VST3 Standalone", cmake_fx)
        self.assertIn("CMAKE_CXX_STANDARD 20", cmake_fx)

        proc_cpp = files_fx["source/PluginProcessor.cpp"]["content"]
        self.assertIn("ScopedNoDenormals", proc_cpp)

        for rel_path, entry in files_fx.items():
            if rel_path.endswith(".json") and not entry["is_dir"]:
                parsed = json.loads(entry["content"])
                self.assertIsInstance(parsed, dict)

        self._assert_markdownlint_compliant(files_fx["README.md"]["content"])

        # 2. Synthesizer + Submodule + C++17 + VST3/AU/Standalone + Tests disabled
        ctx_synth = {
            "project_name": "poly-synth",
            "project_slug": "poly_synth",
            "author": "Audio Dev",
            "plugin_type": "synth",
            "juce_source": "submodule",
            "cpp_standard": "17",
            "plugin_formats": "vst3_au_standalone",
            "enable_tests": False,
            "github_actions": True,
            "vscode": False,
        }
        files_synth = self.manager.preview("cpp-juce-vst", ctx_synth)
        self.assertIn("source/dsp/SynthVoice.h", files_synth)
        self.assertNotIn("source/dsp/GainProcessor.h", files_synth)
        self.assertNotIn("tests/CMakeLists.txt", files_synth)
        self.assertNotIn("tests/PluginProcessorTest.cpp", files_synth)
        self.assertNotIn(".vscode/tasks.json", files_synth)
        cmake_synth = files_synth["CMakeLists.txt"]["content"]
        self.assertIn("add_subdirectory(external/JUCE)", cmake_synth)
        self.assertIn("IS_SYNTH TRUE", cmake_synth)
        self.assertIn("AU", cmake_synth)
        self.assertIn("CMAKE_CXX_STANDARD 17", cmake_synth)
        self._assert_markdownlint_compliant(files_synth["README.md"]["content"])

        # 3. MIDI-FX + VST3 only
        ctx_midi = {
            "project_name": "midi-transposer",
            "project_slug": "midi_transposer",
            "plugin_type": "midi_fx",
            "juce_source": "fetchcontent",
            "cpp_standard": "20",
            "plugin_formats": "vst3_only",
            "enable_tests": True,
        }
        files_midi = self.manager.preview("cpp-juce-vst", ctx_midi)
        self.assertIn("source/dsp/MidiTransposer.h", files_midi)
        self.assertNotIn("source/dsp/GainProcessor.h", files_midi)
        self.assertNotIn("source/dsp/SynthVoice.h", files_midi)
        cmake_midi = files_midi["CMakeLists.txt"]["content"]
        self.assertIn("IS_MIDI_EFFECT TRUE", cmake_midi)
        self.assertIn("NEEDS_MIDI_OUTPUT TRUE", cmake_midi)
        self.assertIn("set(PLUGIN_FORMATS VST3)", cmake_midi)

    def test_preview_ghostscript_wasm(self):
        """Verifies template rendering and preview for ghostscript-wasm variants."""
        import json

        # 1. @wasmedia/wghostscript + Vanilla TS + COOP/COEP + Docker + CI + VS Code + custom scripts
        ctx_wg = {
            "project_name": "pdf-studio-wasm",
            "project_slug": "pdf_studio_wasm",
            "description": "Lokaler PDF-Kompressor",
            "author": "Web Dev",
            "author_email": "web@example.com",
            "license": "AGPL-3.0",
            "wasm_runtime": "wghostscript",
            "ui_framework": "vanilla",
            "enable_coop_coep": True,
            "github_actions": True,
            "docker": True,
            "vscode": True,
            "custom_scripts": {"analyze": "vitest --coverage"},
            "enable_agent_configs": True,
            "selected_agent_rules": [
                "general_guidelines",
                "typescript_standards",
                "web_frontend_standards",
                "ghostscript_wasm_standards",
            ],
            "selected_agent_skills": ["code-review", "test-runner"],
        }
        files_wg = self.manager.preview("ghostscript-wasm", ctx_wg)
        self.assertIn("package.json", files_wg)
        self.assertIn("tsconfig.json", files_wg)
        self.assertIn("vite.config.ts", files_wg)
        self.assertIn("eslint.config.mjs", files_wg)
        self.assertIn("src/main.ts", files_wg)
        self.assertIn("src/ui.ts", files_wg)
        self.assertNotIn("src/App.tsx", files_wg)
        self.assertIn("src/ghostscript/worker.ts", files_wg)
        self.assertIn("src/ghostscript/client.ts", files_wg)
        self.assertIn("src/ghostscript/commands.ts", files_wg)
        self.assertIn("tests/App.test.ts", files_wg)
        self.assertIn("tests/commands.test.ts", files_wg)
        self.assertIn("tests/client.test.ts", files_wg)
        self.assertIn("Dockerfile", files_wg)
        self.assertIn("nginx.conf", files_wg)
        self.assertIn(".github/workflows/ci.yml", files_wg)
        self.assertIn(".vscode/tasks.json", files_wg)
        self.assertNotIn("public/wasm/README.md", files_wg)
        self.assertIn(".agents/rules/ghostscript_wasm_standards.md", files_wg)

        pkg_wg = json.loads(files_wg["package.json"]["content"])
        self.assertIn("@wasmedia/wghostscript", pkg_wg["dependencies"])
        self.assertNotIn("react", pkg_wg["dependencies"])
        self.assertEqual(pkg_wg["scripts"]["analyze"], "vitest --coverage")
        self.assertIsInstance(json.loads(files_wg["tsconfig.json"]["content"]), dict)
        self.assertNotIn("jsx", json.loads(files_wg["tsconfig.json"]["content"])["compilerOptions"])

        self.assertIn("Cross-Origin-Opener-Policy", files_wg["vite.config.ts"]["content"])
        self.assertIn("Cross-Origin-Embedder-Policy", files_wg["nginx.conf"]["content"])
        self.assertIn("application/wasm", files_wg["nginx.conf"]["content"])
        self.assertIn("initWGhostscript", files_wg["src/ghostscript/worker.ts"]["content"])
        self.assertIn("requestFullscreen", files_wg["src/ui.ts"]["content"])
        self._assert_markdownlint_compliant(files_wg["README.md"]["content"])

        # 2. @bentopdf/gs-wasm + React 19 + no Docker + no COOP/COEP
        ctx_bp = {
            "project_name": "bento-pdf-tools",
            "project_slug": "bento_pdf_tools",
            "wasm_runtime": "bentopdf",
            "ui_framework": "react",
            "enable_coop_coep": False,
            "github_actions": False,
            "docker": False,
            "vscode": False,
        }
        files_bp = self.manager.preview("ghostscript-wasm", ctx_bp)
        self.assertIn("src/App.tsx", files_bp)
        self.assertIn("src/main.tsx", files_bp)
        self.assertIn("tests/App.test.tsx", files_bp)
        self.assertNotIn("src/ui.ts", files_bp)
        self.assertNotIn("Dockerfile", files_bp)
        self.assertNotIn("nginx.conf", files_bp)
        self.assertNotIn(".github/workflows/ci.yml", files_bp)
        self.assertNotIn(".vscode/tasks.json", files_bp)

        pkg_bp = json.loads(files_bp["package.json"]["content"])
        self.assertIn("@bentopdf/gs-wasm", pkg_bp["dependencies"])
        self.assertIn("react", pkg_bp["dependencies"])
        self.assertEqual(
            json.loads(files_bp["tsconfig.json"]["content"])["compilerOptions"]["jsx"],
            "react-jsx",
        )
        self.assertNotIn("Cross-Origin-Opener-Policy", files_bp["vite.config.ts"]["content"])
        self.assertIn("loadGhostscriptWASM", files_bp["src/ghostscript/worker.ts"]["content"])
        self.assertIn("requestFullscreen", files_bp["src/App.tsx"]["content"])
        self.assertNotIn("import React", files_bp["src/App.tsx"]["content"])
        self.assertNotIn("import React", files_bp["tests/App.test.tsx"]["content"])
        self._assert_markdownlint_compliant(files_bp["README.md"]["content"])

        # 3. local_wasm + Vanilla TS
        ctx_local = {
            "project_name": "custom-gs-wasm",
            "project_slug": "custom_gs_wasm",
            "wasm_runtime": "local_wasm",
            "ui_framework": "vanilla",
        }
        files_local = self.manager.preview("ghostscript-wasm", ctx_local)
        self.assertIn("public/wasm/README.md", files_local)
        pkg_local = json.loads(files_local["package.json"]["content"])
        self.assertEqual(pkg_local["dependencies"], {})
        self.assertIn("/wasm/", files_local["src/ghostscript/worker.ts"]["content"])
        self._assert_markdownlint_compliant(files_local["public/wasm/README.md"]["content"])
        self._assert_markdownlint_compliant(files_local["README.md"]["content"])

    def test_preview_rust_game(self):
        """Verifies template rendering and preview for all rust-game framework variants."""
        import json

        for fw, expected_dep, expected_marker in [
            ("bevy", 'bevy = "0.20"', "WindowMode::BorderlessFullscreen"),
            ("macroquad", 'macroquad = "0.4"', "set_fullscreen("),
            ("ggez", 'ggez = "0.10"', "FullscreenType::Desktop"),
        ]:
            ctx = {
                "project_name": "pixel-quest",
                "project_slug": "pixel_quest",
                "description": "Ein 2D Rust-Spiel",
                "author": "Game Dev",
                "author_email": "dev@example.com",
                "license": "MIT",
                "framework": fw,
                "github_actions": True,
                "vscode": True,
                "enable_git_hooks": False,
                "enable_agent_configs": True,
                "selected_agent_rules": [
                    "general_guidelines",
                    "rust_standards",
                    "rust_game_standards",
                ],
                "selected_agent_skills": ["code-review"],
            }
            files = self.manager.preview("rust-game", ctx)
            self.assertIn("Cargo.toml", files)
            self.assertIn("src/main.rs", files)
            self.assertIn("src/game.rs", files)
            self.assertIn("assets/audio/.gitkeep", files)
            self.assertIn("assets/fonts/.gitkeep", files)
            self.assertIn("assets/sprites/.gitkeep", files)
            self.assertIn(".github/workflows/ci.yml", files)
            self.assertIn(".vscode/settings.json", files)
            self.assertIn(".vscode/extensions.json", files)
            self.assertIn(".agents/rules/rust_game_standards.md", files)
            self.assertIn(expected_dep, files["Cargo.toml"]["content"])
            self.assertIn(expected_marker, files["src/main.rs"]["content"])
            self.assertIn("F11", files["src/main.rs"]["content"])
            self.assertIn("GameState", files["src/game.rs"]["content"])
            self._assert_markdownlint_compliant(files["README.md"]["content"])

            for json_path in (".vscode/settings.json", ".vscode/extensions.json"):
                parsed = json.loads(files[json_path]["content"])
                self.assertIsInstance(parsed, dict)

    def test_preview_android_app(self):
        """Verifies template rendering, package paths, and conditional files for android-app."""
        # 1. Navigation + MVVM + Hilt + Room + Networking + Tests + CI + Custom package_prefix
        ctx_full = {
            "project_name": "Habit Tracker",
            "project_slug": "habit_tracker",
            "description": "Meine Android App",
            "app_type": "navigation_mvvm",
            "package_prefix": "de.firma.mobile",
            "min_sdk": "26",
            "target_sdk": "36",
            "di_framework": "hilt",
            "enable_room": True,
            "enable_networking": True,
            "enable_tests": True,
            "github_actions": True,
            "enable_git_hooks": False,
            "enable_agent_configs": True,
            "selected_agent_rules": ["general_guidelines", "android_kotlin_standards"],
            "selected_agent_skills": ["code-review", "test-runner"],
        }
        files_full = self.manager.preview("android-app", ctx_full)
        pkg_dir = "app/src/main/java/de/firma/mobile/habittracker"
        self.assertIn("settings.gradle.kts", files_full)
        self.assertIn("gradle/libs.versions.toml", files_full)
        self.assertIn("app/build.gradle.kts", files_full)
        self.assertIn(f"{pkg_dir}/HabitTrackerApplication.kt", files_full)
        self.assertIn(f"{pkg_dir}/MainActivity.kt", files_full)
        self.assertIn(f"{pkg_dir}/di/AppModule.kt", files_full)
        self.assertIn(f"{pkg_dir}/data/local/AppDatabase.kt", files_full)
        self.assertIn(f"{pkg_dir}/data/remote/ApiService.kt", files_full)
        self.assertIn(f"{pkg_dir}/ui/navigation/AppNavHost.kt", files_full)
        self.assertIn(f"{pkg_dir}/ui/screens/DetailScreen.kt", files_full)
        self.assertNotIn(f"{pkg_dir}/ui/screens/ExploreScreen.kt", files_full)
        self.assertIn("app/src/test/java/de/firma/mobile/habittracker/MainViewModelTest.kt", files_full)
        self.assertIn("app/src/androidTest/java/de/firma/mobile/habittracker/MainScreenTest.kt", files_full)
        self.assertIn(".github/workflows/android-ci.yml", files_full)
        self.assertIn(".agents/rules/android_kotlin_standards.md", files_full)

        app_gradle = files_full["app/build.gradle.kts"]["content"]
        self.assertIn('applicationId = "de.firma.mobile.habittracker"', app_gradle)
        self.assertIn('versionName = "0.1.0"', app_gradle)
        self.assertIn("versionCode = 1", app_gradle)
        self.assertIn("minSdk = 26", app_gradle)
        self.assertIn("compileSdk = 36", app_gradle)
        self.assertIn("targetSdk = 36", app_gradle)
        self.assertNotIn("{{", app_gradle)

        manifest = files_full["app/src/main/AndroidManifest.xml"]["content"]
        self.assertIn("android.permission.INTERNET", manifest)
        self.assertIn('android:name=".HabitTrackerApplication"', manifest)
        self._assert_markdownlint_compliant(files_full["README.md"]["content"])

        # 2. Bottom-Nav + Koin without Room/Networking
        ctx_koin = {
            "project_name": "shop-companion",
            "project_slug": "shop_companion",
            "app_type": "bottom_nav",
            "package_prefix": "com.example",
            "min_sdk": "29",
            "target_sdk": "36",
            "di_framework": "koin",
            "enable_room": False,
            "enable_networking": False,
            "enable_tests": True,
            "github_actions": True,
        }
        files_koin = self.manager.preview("android-app", ctx_koin)
        koin_dir = "app/src/main/java/com/example/shopcompanion"
        self.assertIn(f"{koin_dir}/ShopCompanionApplication.kt", files_koin)
        self.assertIn(f"{koin_dir}/ui/screens/ExploreScreen.kt", files_koin)
        self.assertIn(f"{koin_dir}/ui/screens/SettingsScreen.kt", files_koin)
        self.assertNotIn(f"{koin_dir}/ui/screens/DetailScreen.kt", files_koin)
        self.assertNotIn(f"{koin_dir}/data/local/AppDatabase.kt", files_koin)
        self.assertNotIn(f"{koin_dir}/data/remote/ApiService.kt", files_koin)
        self.assertIn("startKoin", files_koin[f"{koin_dir}/ShopCompanionApplication.kt"]["content"])

        # 3. Single-Screen without DI, Tests or CI
        ctx_min = {
            "project_name": "mini-notes",
            "project_slug": "mini_notes",
            "app_type": "single_screen",
            "di_framework": "none",
            "enable_room": False,
            "enable_networking": False,
            "enable_tests": False,
            "github_actions": False,
        }
        files_min = self.manager.preview("android-app", ctx_min)
        min_dir = "app/src/main/java/com/example/mininotes"
        self.assertIn(f"{min_dir}/MainActivity.kt", files_min)
        self.assertNotIn(f"{min_dir}/MiniNotesApplication.kt", files_min)
        self.assertNotIn(f"{min_dir}/di/AppModule.kt", files_min)
        self.assertNotIn(f"{min_dir}/ui/navigation/AppNavHost.kt", files_min)
        self.assertNotIn(".github/workflows/android-ci.yml", files_min)
        self.assertFalse(any(p.startswith("app/src/test/") for p in files_min))
        self.assertFalse(any(p.startswith("app/src/androidTest/") for p in files_min))
        self._assert_markdownlint_compliant(files_min["README.md"]["content"])

    def test_retrofit_functionality(self):
        """Verifies retrofitting hooks and agent configs into an existing project."""
        with tempfile.TemporaryDirectory() as temp_dir:
            proj_dir = Path(temp_dir) / "existing_proj"
            proj_dir.mkdir()
            (proj_dir / "app.py").write_text("print('hello')", encoding="utf-8")

            # 1. Retrofit hooks
            self.manager.retrofit_hooks(
                proj_dir, ["pre-commit", "commit-msg"], enable_autotag=True
            )
            self.assertTrue((proj_dir / ".git").exists())
            self.assertTrue((proj_dir / ".git" / "hooks" / "pre-commit").exists())
            self.assertTrue((proj_dir / ".git" / "hooks" / "commit-msg").exists())

            # Check git config for autotag and push.followTags
            autotag_val = subprocess.check_output(
                ["git", "config", "--get", "hooks.autotag"], cwd=proj_dir, text=True
            ).strip()
            self.assertEqual(autotag_val, "true")
            followtags_val = subprocess.check_output(
                ["git", "config", "--get", "push.followTags"], cwd=proj_dir, text=True
            ).strip()
            self.assertEqual(followtags_val, "true")
            smarttests_val = subprocess.check_output(
                ["git", "config", "--get", "hooks.smarttests"], cwd=proj_dir, text=True
            ).strip()
            self.assertEqual(smarttests_val, "true")

            # Retrofit with smart tests disabled
            self.manager.retrofit_hooks(
                proj_dir, ["pre-commit"], enable_smart_tests=False
            )
            smarttests_disabled_val = subprocess.check_output(
                ["git", "config", "--get", "hooks.smarttests"], cwd=proj_dir, text=True
            ).strip()
            self.assertEqual(smarttests_disabled_val, "false")

            # 2. Retrofit agent configs
            self.manager.retrofit_agent_configs(
                proj_dir, ["general_guidelines"], ["code-review"]
            )
            self.assertTrue(
                (proj_dir / ".agents" / "rules" / "general_guidelines.md").exists()
            )
            self.assertTrue((proj_dir / ".agents" / "skills" / "code-review").exists())
            self.assertTrue((proj_dir / "AGENTS.md").exists())

    def test_retrofit_push_pipeline_options(self):
        """Verifies retrofitting hooks with push pipeline options (renewtagonpush, buildexe, deployartifact, testcmd)."""
        with tempfile.TemporaryDirectory() as temp_dir:
            proj_dir = Path(temp_dir) / "pipeline_proj"
            proj_dir.mkdir()
            (proj_dir / "app.py").write_text("print('hello')", encoding="utf-8")

            self.manager.retrofit_hooks(
                proj_dir,
                ["pre-push"],
                enable_autotag=True,
                enable_smart_tests=True,
                enable_renew_tag_on_push=True,
                test_cmd="pytest -m unit",
                enable_build_exe=True,
                build_cmd="uv run pyinstaller app.py",
                artifact_pattern="dist/app.exe",
                enable_deploy_artifact=True,
                external_repo="https://example.com/artifacts.git",
                external_repo_branch="release-v1",
                external_repo_dir="binaries",
                enable_markdown_lint=True,
                markdown_lint_cmd="markdownlint **/*.md",
                enable_json_lint=True,
                json_lint_cmd="python -m json.tool",
                enable_yaml_lint=True,
                yaml_lint_cmd="yamllint .",
                enable_lint_gate=True,
                lint_cmd="uv run ruff check",
            )

            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.renewtagonpush"], cwd=proj_dir, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.testcmd"], cwd=proj_dir, text=True).strip(),
                "pytest -m unit"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.buildexe"], cwd=proj_dir, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.buildcmd"], cwd=proj_dir, text=True).strip(),
                "uv run pyinstaller app.py"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.artifactpattern"], cwd=proj_dir, text=True).strip(),
                "dist/app.exe"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.deployartifact"], cwd=proj_dir, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.externalrepo"], cwd=proj_dir, text=True).strip(),
                "https://example.com/artifacts.git"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.externalrepobranch"], cwd=proj_dir, text=True).strip(),
                "release-v1"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.externalrepodir"], cwd=proj_dir, text=True).strip(),
                "binaries"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.markdownlint"], cwd=proj_dir, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.markdownlintcmd"], cwd=proj_dir, text=True).strip(),
                "markdownlint **/*.md"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.jsonlint"], cwd=proj_dir, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.jsonlintcmd"], cwd=proj_dir, text=True).strip(),
                "python -m json.tool"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.yamllint"], cwd=proj_dir, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.lintgate"], cwd=proj_dir, text=True).strip(),
                "true"
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.lintcmd"], cwd=proj_dir, text=True).strip(),
                "uv run ruff check"
            )

    def test_create_template_from_project(self):
        """Verifies creating a reusable template from an existing folder."""
        with tempfile.TemporaryDirectory() as temp_dir:
            src_dir = Path(temp_dir) / "my_existing_service"
            src_dir.mkdir()
            (src_dir / "README.md").write_text(
                "# my_existing_service\nSome info", encoding="utf-8"
            )
            (src_dir / "pyproject.toml").write_text(
                '[project]\nname = "my_existing_service"\nversion = "0.1.0"',
                encoding="utf-8",
            )
            (src_dir / ".venv").mkdir()  # should be ignored

            out_templates_dir = Path(temp_dir) / "custom_templates"
            out_templates_dir.mkdir()

            tpl_dir = self.manager.create_template_from_project(
                source_dir=src_dir,
                output_dir=out_templates_dir,
                template_name="My Service Template",
                language="Python",
                description="Exported template test",
            )

            self.assertTrue((tpl_dir / "template.yaml").exists())
            self.assertTrue((tpl_dir / "README.md.j2").exists())
            self.assertTrue((tpl_dir / "pyproject.toml.j2").exists())
            self.assertFalse((tpl_dir / ".venv").exists())  # Ignored

            # Verify placeholder replacement
            readme_j2 = (tpl_dir / "README.md.j2").read_text(encoding="utf-8")
            self.assertIn("{{ project_name }}", readme_j2)

    def _assert_markdownlint_compliant(self, content: str):
        # Must end with single newline
        self.assertTrue(content.endswith("\n"))
        self.assertFalse(content.endswith("\n\n"))

        lines = content.split("\n")
        for i, line in enumerate(lines):
            if line.startswith("#"):
                # Heading must be followed by a blank line
                if i + 1 < len(lines):
                    self.assertEqual(
                        lines[i + 1],
                        "",
                        f"Heading at line {i + 1} ('{line}') must be followed by a blank line.",
                    )
                # Heading must be preceded by a blank line if not first line
                if i > 0:
                    self.assertEqual(
                        lines[i - 1],
                        "",
                        f"Heading at line {i + 1} ('{line}') must be preceded by a blank line.",
                    )

    def test_agents_md_markdownlint_compliance(self):
        """Verifies that AGENTS.md complies with Markdownlint rules both on generation and retrofit."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # 1. Retrofit test
            proj_dir = Path(temp_dir) / "test_proj"
            proj_dir.mkdir()
            self.manager.retrofit_agent_configs(
                proj_dir, ["general_guidelines"], ["code-review"]
            )

            agents_md_path = proj_dir / "AGENTS.md"
            self.assertTrue(agents_md_path.exists())
            self._assert_markdownlint_compliant(
                agents_md_path.read_text(encoding="utf-8")
            )

            # 2. New project generation test
            new_proj_dir = Path(temp_dir) / "new_proj"
            context = {
                "project_name": "new_proj",
                "project_slug": "new_proj",
                "description": "Compliance test",
                "author": "Tester",
                "author_email": "tester@example.com",
                "license": "MIT",
                "custom_scripts": {},
                "docker": False,
                "github_actions": False,
                "vscode": False,
                "enable_git_hooks": False,
                "enable_agent_configs": True,
                "selected_agent_rules": ["general_guidelines", "python_standards"],
                "selected_agent_skills": ["code-review"],
            }
            self.manager.generate(
                new_proj_dir, "python-cli", context, log_callback=lambda msg: None
            )
            gen_agents_md = new_proj_dir / "AGENTS.md"
            self.assertTrue(gen_agents_md.exists())
            self._assert_markdownlint_compliant(
                gen_agents_md.read_text(encoding="utf-8")
            )

    def test_generate_reports_failed_hooks(self):
        """A failing post-create hook must be returned as a problem instead of being swallowed."""
        with tempfile.TemporaryDirectory() as temp_dir:
            tpl_root = Path(temp_dir) / "templates"
            tpl_dir = tpl_root / "broken"
            tpl_dir.mkdir(parents=True)
            (tpl_dir / "template.yaml").write_text(
                'name: "Broken"\n'
                'language: "Python"\n'
                "hooks:\n"
                "  post_create:\n"
                '    - ["git", "--definitely-not-an-option"]\n',
                encoding="utf-8",
            )
            (tpl_dir / "README.md.j2").write_text(
                "# {{ project_name }}\n", encoding="utf-8"
            )

            manager = TemplateManager(tpl_root)
            target_dir = Path(temp_dir) / "out"
            context = {"project_name": "out", "custom_scripts": {}}
            problems = manager.generate(
                target_dir, "broken", context, log_callback=lambda msg: None
            )

            self.assertTrue((target_dir / "README.md").exists())
            self.assertEqual(len(problems), 1)
            self.assertIn("git --definitely-not-an-option", problems[0])

    def test_pyproject_scripts_and_sections_whitespace_formatting(self):
        """Verifies that [project.scripts] and [dependency-groups] contain no internal blank lines,
        and have exactly one blank line separating sections."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target_dir = Path(temp_dir) / "py-forts"
            context = {
                "project_name": "py-forts",
                "project_slug": "py_forts",
                "description": "Python Forts Game Clone",
                "author": "Daniel",
                "author_email": "daniel@example.com",
                "license": "MIT",
                "framework": "pyside6",
                "custom_scripts": {},
                "docker": False,
                "github_actions": False,
                "vscode": False,
                "enable_git_hooks": False,
                "enable_agent_configs": False,
            }

            self.manager.generate(
                target_dir, "python-gui", context, log_callback=lambda msg: None
            )
            pyproject_gui = (target_dir / "pyproject.toml").read_text(encoding="utf-8")

            # Check [project.scripts] block has no empty lines and exactly one blank line before [dependency-groups]
            expected_gui_block = (
                "[project.scripts]\n"
                'py-forts = "src.main:main"\n'
                'main = "src.main:main"\n'
                'test = "pytest:main"\n'
                'build = "src.build:main"\n'
                'format = "src.tools:format_code"\n'
                'lint = "src.tools:lint_code"\n'
                "\n"
                "[dependency-groups]\n"
                "dev = [\n"
                '    "pytest>=8.0",\n'
                '    "pyinstaller>=6.0",\n'
                '    "ruff>=0.6",\n'
                "]"
            )
            self.assertIn(expected_gui_block, pyproject_gui)
            self.assertIn("]\n\n[project.scripts]\n", pyproject_gui)

            # Check preview also matches exactly
            preview_files = self.manager.preview("python-gui", context)
            self.assertIn(
                expected_gui_block, preview_files["pyproject.toml"]["content"]
            )

            # Also check python-cli
            preview_cli = self.manager.preview("python-cli", context)
            expected_cli_block = (
                "[project.scripts]\n"
                'py-forts = "src.main:main"\n'
                'main = "src.main:main"\n'
                'test = "pytest:main"\n'
                'build = "src.build:main"\n'
                'format = "src.tools:format_code"\n'
                'lint = "src.tools:lint_code"\n'
                "\n"
                "[dependency-groups]\n"
                "dev = [\n"
                '    "pytest>=8.0",\n'
                '    "pyinstaller>=6.0",\n'
                '    "ruff>=0.6",\n'
                "]"
            )
            self.assertIn(expected_cli_block, preview_cli["pyproject.toml"]["content"])

            # Also check python-fastapi
            preview_fastapi = self.manager.preview("python-fastapi", context)
            expected_fastapi_block = (
                "[project.scripts]\n"
                'py-forts = "src.main:run"\n'
                'main = "src.main:run"\n'
                'test = "pytest:main"\n'
                'format = "src.tools:format_code"\n'
                'lint = "src.tools:lint_code"\n'
                "\n"
                "[dependency-groups]\n"
                "dev = [\n"
                '    "pytest>=8.3.0",\n'
                '    "httpx>=0.27.0",\n'
                '    "ruff>=0.6.0",\n'
                "]"
            )
            self.assertIn(
                expected_fastapi_block, preview_fastapi["pyproject.toml"]["content"]
            )

    @patch("subprocess.run")
    def test_render_all_templates_and_framework_variants(self, mock_subp):
        """Verifies that all templates and framework variants render completely without Jinja2 errors."""
        mock_subp.return_value.returncode = 0
        mock_subp.return_value.stdout = ""
        mock_subp.return_value.stderr = ""

        variants = [
            ("empty-project", {}),
            ("web-frontend", {"framework": "react"}),
            ("web-frontend", {"framework": "vue"}),
            ("web-frontend", {"framework": "svelte"}),
            ("web-fullstack", {}),
            ("python-game", {"framework": "pygame-ce"}),
            ("python-game", {"framework": "arcade"}),
            ("python-tui", {}),
            ("go-app", {"app_type": "cli"}),
            ("go-app", {"app_type": "service"}),
            ("dotnet-app", {"app_type": "webapi", "dotnet_version": "net8.0"}),
            ("dotnet-app", {"app_type": "console", "dotnet_version": "net9.0"}),
            ("dotnet-app", {"app_type": "avalonia", "dotnet_version": "net8.0"}),
            ("python-cli", {}),
            ("python-fastapi", {}),
            ("python-gui", {"framework": "pyside6"}),
            ("rust-cli", {}),
            ("rust-gui", {"framework": "egui"}),
            ("rust-game", {"framework": "bevy"}),
            ("rust-game", {"framework": "macroquad"}),
            ("rust-game", {"framework": "ggez"}),
            ("node-ts", {}),
            ("unity-game", {"unity_version": "6000.0", "render_pipeline": "urp", "dimension": "3d"}),
            ("unity-game", {"unity_version": "2022.3", "render_pipeline": "builtin", "dimension": "2d"}),
            ("godot-game", {"godot_version": "4.4", "scripting_language": "gdscript", "dimension": "2d", "renderer": "forward_plus", "enable_tests": True}),
            ("godot-game", {"godot_version": "4.3", "scripting_language": "csharp", "dimension": "3d", "renderer": "compatibility", "enable_tests": True}),
            ("godot-game", {"godot_version": "4.4", "scripting_language": "gdscript", "dimension": "3d", "renderer": "mobile", "enable_tests": False, "github_actions": False, "vscode": False}),
            ("vscode-extension", {"extension_type": "command", "bundler": "esbuild"}),
            ("vscode-extension", {"extension_type": "webview", "bundler": "esbuild"}),
            ("vscode-extension", {"extension_type": "treeview", "bundler": "tsc"}),
            ("firefox-extension", {"ui_type": "popup", "options_page": True}),
            ("firefox-extension", {"ui_type": "sidebar", "content_script": True}),
            ("chrome-extension", {"ui_type": "popup", "options_page": True}),
            ("chrome-extension", {"ui_type": "sidebar", "content_script": True}),
            ("cpp-juce-vst", {"plugin_type": "effect", "juce_source": "fetchcontent", "cpp_standard": "20", "plugin_formats": "vst3_standalone", "enable_tests": True}),
            ("cpp-juce-vst", {"plugin_type": "synth", "juce_source": "submodule", "cpp_standard": "17", "plugin_formats": "vst3_au_standalone", "enable_tests": False}),
            ("cpp-juce-vst", {"plugin_type": "midi_fx", "juce_source": "fetchcontent", "cpp_standard": "20", "plugin_formats": "vst3_only", "enable_tests": True}),
            ("android-app", {"app_type": "navigation_mvvm", "package_prefix": "com.example", "min_sdk": "26", "target_sdk": "36", "di_framework": "hilt", "enable_room": True, "enable_networking": True, "enable_tests": True}),
            ("android-app", {"app_type": "bottom_nav", "package_prefix": "de.test", "min_sdk": "24", "target_sdk": "34", "di_framework": "koin", "enable_room": False, "enable_networking": False, "enable_tests": True}),
            ("android-app", {"app_type": "single_screen", "package_prefix": "com.example", "min_sdk": "31", "target_sdk": "36", "di_framework": "none", "enable_room": False, "enable_networking": False, "enable_tests": False}),
            ("android-game", {"framework": "libgdx", "orientation": "landscape", "target_sdk": "36", "enable_tests": True}),
            ("android-game", {"framework": "none", "orientation": "portrait", "target_sdk": "37", "enable_tests": False}),
            ("ghostscript-wasm", {"wasm_runtime": "wghostscript", "ui_framework": "vanilla", "enable_coop_coep": False}),
            ("ghostscript-wasm", {"wasm_runtime": "bentopdf", "ui_framework": "react", "enable_coop_coep": True}),
            ("ghostscript-wasm", {"wasm_runtime": "local_wasm", "ui_framework": "vanilla", "enable_coop_coep": False}),
        ]

        for t_id, extra_ctx in variants:
            with tempfile.TemporaryDirectory() as td:
                target = Path(td) / "test_proj"
                ctx = {
                    "project_name": "test-proj",
                    "project_slug": "test_proj",
                    "description": "A test project",
                    "author": "Tester",
                    "author_email": "tester@example.com",
                    "license": "MIT",
                    "custom_scripts": {},
                    "github_actions": True,
                    "docker": True,
                    "vscode": True,
                    "enable_git_hooks": True,
                    "enable_git_tags": True,
                    "selected_git_hooks": ["pre-commit", "commit-msg"],
                    "enable_agent_configs": True,
                    "selected_agent_rules": ["general_guidelines"],
                    "selected_agent_skills": ["code-review"],
                    "default_branch": "main",
                    "gitlab": {"enabled": False},
                }
                ctx.update(extra_ctx)
                self.manager.generate(target, t_id, ctx)
                rendered_files = [
                    str(p.relative_to(target)) for p in target.rglob("*") if p.is_file()
                ]
                self.assertGreater(
                    len(rendered_files),
                    0,
                    f"Template {t_id} ({extra_ctx}) produced no files",
                )

                # Verify absence of unused React imports that trigger TS6133
                for app_tsx in [
                    target / "src" / "App.tsx",
                    target / "frontend" / "src" / "App.tsx",
                ]:
                    if app_tsx.exists():
                        self.assertNotIn(
                            "import React", app_tsx.read_text(encoding="utf-8")
                        )
                for test_tsx in [
                    target / "tests" / "App.test.tsx",
                    target / "frontend" / "tests" / "App.test.tsx",
                ]:
                    if test_tsx.exists():
                        self.assertNotIn(
                            "import React", test_tsx.read_text(encoding="utf-8")
                        )

                # Verify python-tui CSS and test compatibility
                if t_id == "python-tui":
                    app_py = (target / "src" / "app.py").read_text(encoding="utf-8")
                    self.assertNotIn("font-size", app_py)
                    self.assertIn("__test__ = False", app_py)

                # Verify dotnet solution and Xunit imports
                if t_id == "dotnet-app":
                    self.assertTrue((target / "test-proj.sln").exists())
                    unit_test = (target / "tests" / "UnitTest1.cs").read_text(
                        encoding="utf-8"
                    )
                    self.assertIn("using Xunit;", unit_test)

    def test_hidden_subprocess_kwargs_windows_and_posix(self):
        """Verifies hidden_subprocess_kwargs returns console-hiding options on Windows and {} on POSIX."""
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(hidden_subprocess_kwargs(), {})

        with patch.object(sys, "platform", "win32"):
            kwargs = hidden_subprocess_kwargs()
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                self.assertEqual(kwargs.get("creationflags"), subprocess.CREATE_NO_WINDOW)
            if hasattr(subprocess, "STARTUPINFO") and hasattr(subprocess, "STARTF_USESHOWWINDOW"):
                si = kwargs.get("startupinfo")
                self.assertIsNotNone(si)
                self.assertTrue(si.dwFlags & subprocess.STARTF_USESHOWWINDOW)
                self.assertEqual(si.wShowWindow, subprocess.SW_HIDE)

    @patch("subprocess.run")
    def test_generate_runs_subprocesses_without_console_window(self, mock_subp):
        """Verifies all subprocess.run calls during project generation suppress console windows on Windows."""
        mock_subp.return_value.returncode = 0
        mock_subp.return_value.stdout = ""
        mock_subp.return_value.stderr = ""

        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "hidden-proc-app"
            ctx = {
                "project_name": "hidden-proc-app",
                "project_slug": "hidden_proc_app",
                "description": "Test hidden subprocesses",
                "author": "Tester",
                "author_email": "tester@example.com",
                "license": "MIT",
                "custom_scripts": {},
                "docker": False,
                "github_actions": False,
                "vscode": False,
                "enable_git_hooks": True,
                "enable_git_tags": True,
                "enable_smart_tests": True,
                "enable_markdown_lint": True,
                "enable_json_lint": True,
                "selected_git_hooks": ["pre-commit", "commit-msg", "post-commit"],
                "enable_agent_configs": False,
                "default_branch": "main",
            }
            self.manager.generate(target, "python-cli", ctx, log_callback=lambda _m: None)

        self.assertGreater(mock_subp.call_count, 0)
        if sys.platform == "win32":
            for call in mock_subp.call_args_list:
                self.assertEqual(call.kwargs.get("creationflags"), subprocess.CREATE_NO_WINDOW)
                si = call.kwargs.get("startupinfo")
                self.assertIsNotNone(si)
                self.assertEqual(si.wShowWindow, subprocess.SW_HIDE)

    def test_pre_push_enables_main_commit_guard_and_agents_notice(self):
        """Verifies pre-push configures main/master commit guard, logs hint, and documents branch protection in AGENTS.md."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "guarded_app"
            logs: list[str] = []
            context = {
                "project_name": "guarded-app",
                "project_slug": "guarded_app",
                "description": "Guarded branch test",
                "language": "Keine",
                "author": "Tester",
                "author_email": "tester@example.com",
                "license": "MIT",
                "custom_scripts": {},
                "enable_git_hooks": True,
                "selected_git_hooks": ["pre-push", "pre-commit"],
                "enable_agent_configs": True,
                "selected_agent_rules": ["general_guidelines"],
                "selected_agent_skills": ["code-review"],
                "default_branch": "main",
            }
            problems = self.manager.generate(target, "empty-project", context, log_callback=logs.append)
            self.assertEqual(problems, [])

            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.protectmaincommit"], cwd=target, text=True).strip(),
                "true",
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.precommitscans"], cwd=target, text=True).strip(),
                "true",
            )
            combined_logs = "\n".join(logs)
            self.assertIn("Pre-Push-Schutz", combined_logs)
            self.assertIn("git switch -c", combined_logs)

            agents_md = (target / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("Branch-Schutz aktiv", agents_md)
            self._assert_markdownlint_compliant(agents_md)

    def test_pre_push_without_pre_commit_installs_companion_guard(self):
        """Verifies pre-push without pre-commit installs companion guard with scans disabled and includes it in preview."""
        context = {
            "project_name": "companion-guard-app",
            "project_slug": "companion_guard_app",
            "description": "Companion guard test",
            "language": "Keine",
            "author": "Tester",
            "author_email": "tester@example.com",
            "license": "MIT",
            "custom_scripts": {},
            "enable_git_hooks": True,
            "selected_git_hooks": ["pre-push"],
            "enable_agent_configs": False,
            "default_branch": "main",
        }
        preview_files = self.manager.preview("empty-project", context)
        self.assertIn(".git/hooks/pre-commit", preview_files)

        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "companion_guard_app"
            problems = self.manager.generate(target, "empty-project", context, log_callback=lambda _m: None)
            self.assertEqual(problems, [])
            self.assertTrue((target / ".git" / "hooks" / "pre-commit").exists())
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.protectmaincommit"], cwd=target, text=True).strip(),
                "true",
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.precommitscans"], cwd=target, text=True).strip(),
                "false",
            )

    def test_pre_commit_without_pre_push_disables_main_commit_guard(self):
        """Verifies pre-commit without pre-push sets hooks.protectmaincommit=false and keeps scans enabled."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "no_pre_push_app"
            context = {
                "project_name": "no-pre-push-app",
                "project_slug": "no_pre_push_app",
                "description": "No pre-push test",
                "language": "Keine",
                "author": "Tester",
                "author_email": "tester@example.com",
                "license": "MIT",
                "custom_scripts": {},
                "enable_git_hooks": True,
                "selected_git_hooks": ["pre-commit"],
                "enable_agent_configs": False,
                "default_branch": "main",
            }
            problems = self.manager.generate(target, "empty-project", context, log_callback=lambda _m: None)
            self.assertEqual(problems, [])
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.protectmaincommit"], cwd=target, text=True).strip(),
                "false",
            )
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.precommitscans"], cwd=target, text=True).strip(),
                "true",
            )

    def test_app_icon_preview_and_generation_across_templates(self):
        """Verifies optional app icon wiring, syntax validity, preview entries, and hooks.appicon."""
        import json

        icon_ico = self.base_dir / "assets" / "ProjectScaffolder.ico"
        icon_svg = self.base_dir / "templates" / "godot-game" / "icon.svg"

        # 1. python-gui: all 5 frameworks compile cleanly with and without icon
        for fw in ("pyside6", "pyqt6", "tkinter", "wxpython", "kivy"):
            for icon_val in ("", str(icon_ico)):
                ctx = {
                    "project_name": "IconGuiApp",
                    "project_slug": "icon_gui_app",
                    "description": "GUI icon test",
                    "language": "Python",
                    "framework": fw,
                    "app_icon_path": icon_val,
                    "enable_git_hooks": False,
                    "enable_agent_configs": False,
                }
                preview = self.manager.preview("python-gui", ctx)
                main_src = preview["src/main.py"]["content"]
                build_src = preview["src/build.py"]["content"]
                compile(main_src, f"src/main.py ({fw})", "exec")
                compile(build_src, f"src/build.py ({fw})", "exec")
                if icon_val:
                    self.assertIn("--icon", build_src)
                    self.assertIn("assets/IconGuiApp.ico", build_src)
                    self.assertIn("assets/IconGuiApp.ico", preview)
                    self.assertIn("assets/IconGuiApp.png", preview)
                else:
                    self.assertNotIn("--icon", build_src)
                    self.assertNotIn("assets/IconGuiApp.ico", preview)

        # 2. python-cli & python-game compile cleanly with icon
        for tpl_id, extra in (("python-cli", {}), ("python-game", {"framework": "pygame-ce"}), ("python-game", {"framework": "arcade"})):
            ctx = {
                "project_name": "IconPyApp",
                "project_slug": "icon_py_app",
                "language": "Python",
                "app_icon_path": str(icon_ico),
                "enable_git_hooks": False,
                "enable_agent_configs": False,
                **extra,
            }
            preview = self.manager.preview(tpl_id, ctx)
            compile(preview["src/main.py"]["content"], f"{tpl_id}/src/main.py", "exec")
            compile(preview["src/build.py"]["content"], f"{tpl_id}/src/build.py", "exec")
            self.assertIn("--icon", preview["src/build.py"]["content"])

        # 3. dotnet-app .csproj ApplicationIcon
        dotnet_preview = self.manager.preview(
            "dotnet-app",
            {
                "project_name": "IconDotnet",
                "project_slug": "icon_dotnet",
                "app_type": "avalonia",
                "dotnet_version": "net8.0",
                "app_icon_path": str(icon_ico),
            },
        )
        self.assertIn(
            r"<ApplicationIcon>..\assets\IconDotnet.ico</ApplicationIcon>",
            dotnet_preview["src/IconDotnet.csproj"]["content"],
        )

        # 4. rust-gui: build.rs & winresource always included; set_icon only when icon is set
        rust_no_icon = self.manager.preview("rust-gui", {"project_name": "NoIconRust", "project_slug": "no_icon_rust", "framework": "egui"})
        self.assertIn("build.rs", rust_no_icon)
        self.assertIn("winresource", rust_no_icon["Cargo.toml"]["content"])
        self.assertNotIn("set_icon(", rust_no_icon["build.rs"]["content"])

        rust_with_icon = self.manager.preview(
            "rust-gui",
            {"project_name": "IconRust", "project_slug": "icon_rust", "framework": "egui", "app_icon_path": str(icon_ico)},
        )
        self.assertIn("build.rs", rust_with_icon)
        self.assertIn("winresource", rust_with_icon["Cargo.toml"]["content"])
        self.assertIn('set_icon("assets/IconRust.ico")', rust_with_icon["build.rs"]["content"])

        # 5. godot-game: SVG keeps icon.svg, ICO switches to PNG path
        godot_svg = self.manager.preview("godot-game", {"project_name": "GodotSvg", "project_slug": "godot_svg", "app_icon_path": str(icon_svg)})
        self.assertIn('config/icon="res://icon.svg"', godot_svg["project.godot"]["content"])
        godot_ico = self.manager.preview("godot-game", {"project_name": "GodotIco", "project_slug": "godot_ico", "app_icon_path": str(icon_ico)})
        self.assertIn('config/icon="res://assets/GodotIco.png"', godot_ico["project.godot"]["content"])

        # 6. android-app manifest
        android_preview = self.manager.preview("android-app", {"project_name": "IconDroid", "project_slug": "icon_droid", "app_icon_path": str(icon_ico)})
        self.assertIn('android:icon="@mipmap/ic_launcher"', android_preview["app/src/main/AndroidManifest.xml"]["content"])
        self.assertIn("app/src/main/res/mipmap-xxxhdpi/ic_launcher.png", android_preview)

        # 7. web-frontend & web-fullstack favicon links
        web_preview = self.manager.preview("web-frontend", {"project_name": "IconWeb", "project_slug": "icon_web", "framework": "react", "app_icon_path": str(icon_svg)})
        self.assertIn('href="/favicon.svg"', web_preview["index.html"]["content"])
        full_preview = self.manager.preview("web-fullstack", {"project_name": "IconFull", "project_slug": "icon_full", "app_icon_path": str(icon_ico)})
        self.assertIn('href="/favicon.ico"', full_preview["frontend/index.html"]["content"])

        # 8. vscode-extension produces valid JSON with icon field
        vscode_preview = self.manager.preview("vscode-extension", {"project_name": "IconExt", "project_slug": "icon_ext", "app_icon_path": str(icon_ico)})
        pkg_data = json.loads(vscode_preview["package.json"]["content"])
        self.assertEqual(pkg_data.get("icon"), "assets/IconExt.png")

        # 9. cpp-juce-vst ICON_BIG
        juce_preview = self.manager.preview("cpp-juce-vst", {"project_name": "IconVst", "project_slug": "icon_vst", "app_icon_path": str(icon_ico)})
        self.assertIn('ICON_BIG "${CMAKE_CURRENT_SOURCE_DIR}/assets/IconVst.png"', juce_preview["CMakeLists.txt"]["content"])

        # 10. unity-game includes .meta
        unity_preview = self.manager.preview("unity-game", {"project_name": "IconUnity", "project_slug": "icon_unity", "app_icon_path": str(icon_ico)})
        self.assertIn("Assets/Sprites/IconUnity_icon.png", unity_preview)
        self.assertIn("Assets/Sprites/IconUnity_icon.png.meta", unity_preview)

        # 11. Full generation sets git config hooks.appicon and writes icon files
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "gen_icon_app"
            context = {
                "project_name": "GenIconApp",
                "project_slug": "gen_icon_app",
                "description": "Icon generation test",
                "language": "Keine",
                "app_icon_path": str(icon_ico),
                "enable_git_hooks": True,
                "selected_git_hooks": ["pre-push"],
                "enable_agent_configs": False,
                "default_branch": "main",
            }
            problems = self.manager.generate(target, "empty-project", context, log_callback=lambda _m: None)
            self.assertEqual(problems, [])
            self.assertTrue((target / "assets" / "GenIconApp.ico").is_file())
            self.assertEqual(
                subprocess.check_output(["git", "config", "--get", "hooks.appicon"], cwd=target, text=True).strip(),
                "assets/GenIconApp.ico",
            )

    def test_readme_badges_helpers_and_injection(self):
        """Verifies Shields.io badge helpers, escaping, duplicate guard, and template injection."""
        from py_project_init.core.readme_badges import (
            build_readme_badges_block,
            escape_shields_segment,
            inject_readme_badges,
            update_readme_version_badge,
        )

        # Escaping rules for Shields.io static badges
        self.assertEqual(escape_shields_segment("MIT"), "MIT")
        self.assertEqual(escape_shields_segment("Apache-2.0"), "Apache--2.0")
        self.assertEqual(escape_shields_segment("GPL-3.0"), "GPL--3.0")
        self.assertEqual(escape_shields_segment("BSD-3-Clause"), "BSD--3--Clause")
        self.assertEqual(escape_shields_segment("Proprietary"), "Proprietary")

        # Badge block with and without license
        block_mit = build_readme_badges_block("0.1.0", "MIT")
        self.assertIn("https://img.shields.io/badge/version-0.1.0-blue?style=flat", block_mit)
        self.assertIn("https://img.shields.io/badge/license-MIT-green?style=flat", block_mit)

        block_apache = build_readme_badges_block("v0.2.3", "Apache-2.0")
        self.assertIn("https://img.shields.io/badge/version-0.2.3-blue?style=flat", block_apache)
        self.assertIn("https://img.shields.io/badge/license-Apache--2.0-green?style=flat", block_apache)

        for empty_lic in ("", "Keine", "none", "  "):
            block_no_lic = build_readme_badges_block("0.1.0", empty_lic)
            self.assertIn("img.shields.io/badge/version-0.1.0-blue?style=flat", block_no_lic)
            self.assertNotIn("img.shields.io/badge/license-", block_no_lic)

        # Duplicate guard
        sample = "# Demo\n\nBody text.\n"
        once = inject_readme_badges(sample, {"license": "MIT"})
        twice = inject_readme_badges(once, {"license": "MIT"})
        self.assertEqual(once, twice)
        self._assert_markdownlint_compliant(once)

        # Version update helper (with and without 'v' prefix, and no-op when absent)
        updated = update_readme_version_badge(once, "v1.4.2")
        self.assertIn("version-1.4.2-blue?style=flat", updated)
        self.assertIn("license-MIT-green?style=flat", updated)

        v_prefixed = "# Demo\n\n![Version](https://img.shields.io/badge/version-v0.1.0-blue?style=flat)\n"
        self.assertIn("version-v2.0.0-blue?style=flat", update_readme_version_badge(v_prefixed, "2.0.0"))
        self.assertEqual(update_readme_version_badge(sample, "1.0.0"), sample)

        # Preview & generate across templates
        for tid in ("empty-project", "python-cli", "node-ts", "rust-cli"):
            ctx_on = {"project_name": "badge-demo", "project_slug": "badge_demo", "license": "Apache-2.0"}
            files_on = self.manager.preview(tid, ctx_on)
            readme_on = files_on["README.md"]["content"]
            lines_on = readme_on.split("\n")
            self.assertEqual(lines_on[0], "# badge-demo")
            self.assertEqual(lines_on[1], "")
            self.assertEqual(
                lines_on[2],
                "![Version](https://img.shields.io/badge/version-0.1.0-blue?style=flat)",
            )
            self.assertEqual(
                lines_on[3],
                "![Lizenz](https://img.shields.io/badge/license-Apache--2.0-green?style=flat)",
            )
            self.assertEqual(lines_on[4], "")
            self.assertTrue(readme_on.endswith("\n"))
            self.assertFalse(readme_on.endswith("\n\n"))
            if tid in ("empty-project", "node-ts"):
                self._assert_markdownlint_compliant(readme_on)

            ctx_no_lic = {
                "project_name": "badge-demo",
                "project_slug": "badge_demo",
                "license": "Keine",
            }
            readme_no_lic = self.manager.preview(tid, ctx_no_lic)["README.md"]["content"]
            self.assertIn("img.shields.io/badge/version-0.1.0-blue?style=flat", readme_no_lic)
            self.assertNotIn("img.shields.io/badge/license-", readme_no_lic)

            ctx_off = {
                "project_name": "badge-demo",
                "project_slug": "badge_demo",
                "license": "MIT",
                "enable_readme_badges": False,
            }
            readme_off = self.manager.preview(tid, ctx_off)["README.md"]["content"]
            self.assertNotIn("img.shields.io/badge/version-", readme_off)
            self.assertNotIn("img.shields.io/badge/license-", readme_off)

        # Nested README must NOT receive root badges
        gs_files = self.manager.preview(
            "ghostscript-wasm",
            {
                "project_name": "gs-badge-demo",
                "project_slug": "gs_badge_demo",
                "wasm_runtime": "local_wasm",
                "license": "MIT",
            },
        )
        self.assertIn("img.shields.io/badge/version-0.1.0-blue?style=flat", gs_files["README.md"]["content"])
        self.assertNotIn("img.shields.io/badge/version-", gs_files["public/wasm/README.md"]["content"])

        # Real generate() writes badges when enabled and omits when disabled
        with tempfile.TemporaryDirectory() as temp_dir:
            target_on = Path(temp_dir) / "gen_badges_on"
            self.manager.generate(
                target_on,
                "empty-project",
                {
                    "project_name": "gen_badges_on",
                    "project_slug": "gen_badges_on",
                    "license": "MIT",
                    "enable_git_hooks": False,
                    "enable_agent_configs": False,
                },
                log_callback=lambda _m: None,
            )
            txt_on = (target_on / "README.md").read_text(encoding="utf-8")
            self.assertIn("img.shields.io/badge/version-0.1.0-blue?style=flat", txt_on)
            self.assertIn("img.shields.io/badge/license-MIT-green?style=flat", txt_on)
            self._assert_markdownlint_compliant(txt_on)

            target_off = Path(temp_dir) / "gen_badges_off"
            self.manager.generate(
                target_off,
                "empty-project",
                {
                    "project_name": "gen_badges_off",
                    "project_slug": "gen_badges_off",
                    "license": "MIT",
                    "enable_readme_badges": False,
                    "enable_git_hooks": False,
                    "enable_agent_configs": False,
                },
                log_callback=lambda _m: None,
            )
            txt_off = (target_off / "README.md").read_text(encoding="utf-8")
            self.assertNotIn("img.shields.io/badge/", txt_off)


if __name__ == "__main__":
    unittest.main()
