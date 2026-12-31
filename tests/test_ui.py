import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton, QScrollArea
from py_project_init.core.launcher import POST_CREATE_TARGETS, LaunchResult
from py_project_init.core.tool_installer import InstallMethod
from py_project_init.ui.main_window import (
    CHECKED_TOOLS,
    MainWindow,
    get_app_icon_path,
    launch_gui,
    load_app_icon,
)
from py_project_init.ui.dialogs import (
    PreviewDialog,
    RetrofitDialog,
    CreateTemplateDialog,
    ToolInstallDialog,
)


class TestMainWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._settings_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._settings_tmp.cleanup)
        self._test_settings = QSettings(
            str(Path(self._settings_tmp.name) / "settings.ini"),
            QSettings.IniFormat,
        )
        self._token_mocks = {}
        token_patches = {
            "load_github_token": "",
            "save_github_token": True,
            "delete_github_token": None,
            "load_gitlab_token": "",
            "save_gitlab_token": True,
            "delete_gitlab_token": None,
        }
        for name, return_value in token_patches.items():
            patcher = patch(f"py_project_init.ui.main_window.{name}", return_value=return_value)
            self._token_mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)

        self.window = MainWindow(settings=self._test_settings)

    def tearDown(self):
        self.window.close()
        self.window.settings.sync()

    def test_window_components(self):
        """Verifies that all widgets and new options are properly loaded."""
        self.assertIsNotNone(self.window.template_combo)
        self.assertGreater(self.window.template_combo.count(), 0)
        # Empty project template must be the default selection on startup
        self.assertEqual(self.window.template_combo.currentData(), "empty-project")
        self.assertEqual(self.window._get_recommended_scripts("empty-project"), {})
        self.assertEqual(len(self.window._get_custom_scripts_dict()), 0)
        self.assertTrue(self.window.agent_rule_checkboxes["general_guidelines"].isChecked())
        self.assertFalse(self.window.agent_rule_checkboxes["python_standards"].isChecked())

        # Check git hooks section - all 8 client hooks
        self.assertTrue(self.window.git_hooks_enable_cb.isChecked())
        self.assertTrue(self.window.git_tags_enable_cb.isChecked())
        self.assertTrue(self.window.git_smart_tests_cb.isChecked())
        self.assertTrue(hasattr(self.window, "git_renew_tag_cb"))
        self.assertTrue(hasattr(self.window, "git_build_exe_cb"))
        self.assertTrue(hasattr(self.window, "git_deploy_artifact_cb"))
        self.assertTrue(hasattr(self.window, "git_custom_test_cb"))
        expected_hooks = [
            "pre-commit", "commit-msg", "prepare-commit-msg", "post-commit",
            "post-checkout", "post-merge", "pre-rebase", "pre-push"
        ]
        for h in expected_hooks:
            self.assertIn(h, self.window.hook_checkboxes)

        # Check agent config section
        self.assertTrue(self.window.agent_configs_enable_cb.isChecked())
        self.assertIn("general_guidelines", self.window.agent_rule_checkboxes)
        self.assertIn("code-review", self.window.agent_skill_checkboxes)

        # Check script table interaction
        self.window.script_name_input.setText("my_task")
        self.window.script_cmd_input.setText("echo hello")
        self.window._add_custom_script()

        scripts = self.window._get_custom_scripts_dict()
        self.assertIn("my_task", scripts)
        self.assertEqual(scripts["my_task"], "echo hello")

        # Check script recommendations and preset actions
        recommended = self.window._get_recommended_scripts("python-cli")
        for key in ["main", "test", "build", "format", "lint"]:
            self.assertIn(key, recommended)

        self.window._apply_recommended_scripts("python-cli")
        active_scripts = self.window._get_custom_scripts_dict()
        self.assertIn("main", active_scripts)
        self.assertIn("test", active_scripts)
        self.assertIn("build", active_scripts)

        self.window._clear_all_scripts()
        self.assertEqual(len(self.window._get_custom_scripts_dict()), 0)

        # Verify template switching updates scripts table to appropriate defaults
        idx_py = self.window.template_combo.findData("python-cli")
        if idx_py >= 0:
            self.window.template_combo.setCurrentIndex(idx_py)
            py_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(py_scripts.get("test"), "pytest:main")

        idx_node = self.window.template_combo.findData("node-ts")
        if idx_node >= 0:
            self.window.template_combo.setCurrentIndex(idx_node)
            node_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(node_scripts.get("test"), "vitest run")
            self.assertEqual(node_scripts.get("build"), "tsc")

        idx_tui = self.window.template_combo.findData("python-tui")
        if idx_tui >= 0:
            self.window.template_combo.setCurrentIndex(idx_tui)
            tui_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(tui_scripts.get("dev"), "textual run --dev src/app.py")

        idx_web = self.window.template_combo.findData("web-frontend")
        if idx_web >= 0:
            self.window.template_combo.setCurrentIndex(idx_web)
            web_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(web_scripts.get("main"), "npm run dev")
            self.assertEqual(web_scripts.get("test"), "vitest run")

        idx_fs = self.window.template_combo.findData("web-fullstack")
        if idx_fs >= 0:
            self.window.template_combo.setCurrentIndex(idx_fs)
            fs_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(fs_scripts.get("main"), "docker compose up")

        idx_go = self.window.template_combo.findData("go-app")
        if idx_go >= 0:
            self.window.template_combo.setCurrentIndex(idx_go)
            go_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(go_scripts.get("main"), "go run .")
            self.assertEqual(go_scripts.get("test"), "go test ./...")

        idx_dotnet = self.window.template_combo.findData("dotnet-app")
        if idx_dotnet >= 0:
            self.window.template_combo.setCurrentIndex(idx_dotnet)
            dotnet_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(dotnet_scripts.get("main"), "dotnet run")
            self.assertEqual(dotnet_scripts.get("test"), "dotnet test")

        idx_unity = self.window.template_combo.findData("unity-game")
        if idx_unity >= 0:
            self.window.template_combo.setCurrentIndex(idx_unity)
            unity_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(unity_scripts.get("editor"), "Unity -projectPath .")
            self.assertIn("Unity -batchmode", unity_scripts.get("test"))

        idx_godot = self.window.template_combo.findData("godot-game")
        self.assertGreaterEqual(idx_godot, 0)
        self.window.template_combo.setCurrentIndex(idx_godot)
        godot_scripts = self.window._get_custom_scripts_dict()
        self.assertEqual(godot_scripts.get("editor"), "godot --editor --path .")
        self.assertEqual(godot_scripts.get("main"), "godot --path .")
        self.assertEqual(godot_scripts.get("test"), "godot --headless --path . --script res://tests/run_tests.gd")
        self.assertIn("--export-release", godot_scripts.get("build"))
        self.assertTrue(self.window.agent_rule_checkboxes["godot_game_standards"].isChecked())
        self.assertTrue(self.window.agent_skill_checkboxes["godot-scene-checker"].isChecked())
        self.assertIn("godot", self.window.launch_actions)
        self.assertGreaterEqual(self.window.auto_open_combo.findData("godot"), 0)

        idx_vscode = self.window.template_combo.findData("vscode-extension")
        if idx_vscode >= 0:
            self.window.template_combo.setCurrentIndex(idx_vscode)
            vscode_scripts = self.window._get_custom_scripts_dict()
            self.assertEqual(vscode_scripts.get("compile"), "node esbuild.mjs")
            self.assertEqual(vscode_scripts.get("package"), "npx @vscode/vsce package")

        idx_juce = self.window.template_combo.findData("cpp-juce-vst")
        self.assertGreaterEqual(idx_juce, 0)
        self.window.template_combo.setCurrentIndex(idx_juce)
        juce_scripts = self.window._get_custom_scripts_dict()
        self.assertEqual(juce_scripts.get("configure"), "cmake -B build")
        self.assertEqual(juce_scripts.get("build"), "cmake --build build --config Release")
        self.assertEqual(juce_scripts.get("test"), "ctest --test-dir build -C Release --output-on-failure")
        self.assertEqual(juce_scripts.get("format"), "clang-format -i source/*.h source/*.cpp")
        self.assertTrue(self.window.agent_rule_checkboxes["cpp_juce_vst_standards"].isChecked())
        idx_rust_game = self.window.template_combo.findData("rust-game")
        self.assertGreaterEqual(idx_rust_game, 0)
        self.window.template_combo.setCurrentIndex(idx_rust_game)
        rust_game_scripts = self.window._get_custom_scripts_dict()
        self.assertEqual(rust_game_scripts.get("main"), "cargo run")
        self.assertEqual(rust_game_scripts.get("test"), "cargo test")
        self.assertEqual(rust_game_scripts.get("build"), "cargo build --release")
        self.assertTrue(self.window.agent_rule_checkboxes["rust_game_standards"].isChecked())

        idx_gs = self.window.template_combo.findData("ghostscript-wasm")
        self.assertGreaterEqual(idx_gs, 0)
        self.window.template_combo.setCurrentIndex(idx_gs)
        gs_scripts = self.window._get_custom_scripts_dict()
        self.assertEqual(gs_scripts.get("dev"), "vite")
        self.assertEqual(gs_scripts.get("test"), "vitest run")
        self.assertEqual(gs_scripts.get("build"), "tsc --noEmit && vite build")
        self.assertEqual(gs_scripts.get("typecheck"), "tsc --noEmit")
        self.assertEqual(gs_scripts.get("lint"), "eslint .")
        self.assertEqual(gs_scripts.get("format"), "prettier --write .")
        self.assertTrue(self.window.agent_rule_checkboxes["ghostscript_wasm_standards"].isChecked())
        self.assertTrue(self.window.agent_rule_checkboxes["web_frontend_standards"].isChecked())
        self.assertTrue(self.window.agent_rule_checkboxes["typescript_standards"].isChecked())

        idx_android = self.window.template_combo.findData("android-app")
        self.assertGreaterEqual(idx_android, 0)
        self.window.template_combo.setCurrentIndex(idx_android)
        android_scripts = self.window._get_custom_scripts_dict()
        self.assertEqual(android_scripts.get("build"), "./gradlew assembleDebug")
        self.assertEqual(android_scripts.get("test"), "./gradlew testDebugUnitTest")
        self.assertEqual(android_scripts.get("lint"), "./gradlew lintDebug")
        self.assertEqual(android_scripts.get("install"), "./gradlew installDebug")
        self.assertTrue(self.window.agent_rule_checkboxes["android_kotlin_standards"].isChecked())
        self.assertIn("package_prefix", self.window.option_texts)
        self.window.option_texts["package_prefix"].setText("de.example.app")
        collected_ctx = self.window._collect_context()
        self.assertEqual(collected_ctx.get("package_prefix"), "de.example.app")

    def test_preview_dialog(self):
        """Tests that PreviewDialog loads files and displays content on selection and clicks."""
        # 1. Test dict format as produced by generator.preview()
        mock_generator_files = {
            "src": {"is_dir": True, "content": None, "source": "Template"},
            "src/main.py": {"is_dir": False, "content": "def main():\n    print('hello')\n", "source": "Template"},
            "README.md": {"is_dir": False, "content": "# Test Project\nPreview description\n", "source": "Template"},
            ".venv": {"is_dir": True, "content": None, "source": "uv venv"}
        }
        dlg = PreviewDialog(mock_generator_files, parent=self.window)
        self.assertIsNotNone(dlg.tree_widget)
        self.assertGreater(dlg.tree_widget.topLevelItemCount(), 0)

        # First file should be automatically selected and displayed
        self.assertTrue(len(dlg.content_view.toPlainText()) > 0)

        # Find README.md item in tree and trigger click
        readme_item = None
        for i in range(dlg.tree_widget.topLevelItemCount()):
            top = dlg.tree_widget.topLevelItem(i)
            if top.text(0).endswith("README.md"):
                readme_item = top
                break
        self.assertIsNotNone(readme_item)
        dlg._on_item_clicked(readme_item, 0)
        self.assertIn("Preview description", dlg.content_view.toPlainText())
        self.assertIn("README.md", dlg.file_title_label.text())

        # Click on folder item
        folder_item = None
        for i in range(dlg.tree_widget.topLevelItemCount()):
            top = dlg.tree_widget.topLevelItem(i)
            if top.text(0).startswith("📁"):
                folder_item = top
                break
        if folder_item:
            dlg._on_item_clicked(folder_item, 0)
            self.assertIn("Ordner", dlg.file_title_label.text())
        dlg.close()

        # 2. Test legacy string format for backward compatibility
        mock_simple_files = {
            "app.py": "print('simple')",
        }
        dlg_simple = PreviewDialog(mock_simple_files, parent=self.window)
        self.assertIn("print('simple')", dlg_simple.content_view.toPlainText())
        dlg_simple.close()

    def test_retrofit_dialog(self):
        """Tests that RetrofitDialog instantiates with hooks and rules checkboxes."""
        dlg = RetrofitDialog(self.window.template_manager, parent=self.window)
        self.assertIsNotNone(dlg.target_path_input)
        self.assertTrue(dlg.enable_hooks_cb.isChecked())
        self.assertTrue(dlg.enable_tags_cb.isChecked())
        self.assertTrue(dlg.enable_agent_cb.isChecked())
        self.assertIn("pre-commit", dlg.hook_checkboxes)
        self.assertIn("general_guidelines", dlg.rule_checkboxes)
        dlg.close()

    def test_create_template_dialog(self):
        """Tests that CreateTemplateDialog has input fields and language options."""
        dlg = CreateTemplateDialog(self.window.template_manager, parent=self.window)
        self.assertIsNotNone(dlg.source_path_input)
        self.assertIsNotNone(dlg.id_input)
        self.assertGreater(dlg.lang_combo.count(), 0)
        dlg.close()

    def test_launcher_row_and_preview_button(self):
        """Tests preview button availability and launcher row visibility toggle."""
        self.assertTrue(self.window.preview_btn.isEnabled())
        self.assertFalse(self.window.launcher_widget.isVisible())

        idx_none = self.window.auto_open_combo.findData("none")
        self.window.auto_open_combo.setCurrentIndex(idx_none)

        # Simulate success
        with patch("py_project_init.ui.main_window.QMessageBox.information"):
            self.window._on_generation_finished(True, "C:/fake/path", False)
            self.assertFalse(self.window.launcher_widget.isHidden())
            self.assertEqual(
                list(self.window.launch_actions), [t.id for t in POST_CREATE_TARGETS if t.id != "none"]
            )
            self.assertTrue(all(action.isEnabled() for action in self.window.launch_actions.values()))

            # Simulate cancel
            self.window._on_generation_finished(False, "", True)
            self.assertTrue(self.window.launcher_widget.isHidden())

    def test_auto_open_setting_and_automatic_transfer(self):
        """Verifies auto-open target persistence, summary display, and post-creation launch."""
        with tempfile.TemporaryDirectory() as td:
            isolated_settings = self.window.settings
            combo_ids = [
                self.window.auto_open_combo.itemData(i)
                for i in range(self.window.auto_open_combo.count())
            ]
            self.assertEqual(combo_ids, [t.id for t in POST_CREATE_TARGETS])

            idx_ag = self.window.auto_open_combo.findData("antigravity")
            self.assertGreaterEqual(idx_ag, 0)
            self.window.auto_open_combo.setCurrentIndex(idx_ag)
            self.assertEqual(isolated_settings.value("auto_open_target"), "antigravity")
            self.assertIn("Antigravity IDE", self.window.summary_features_label.text())

            # Reset selection and reload from isolated settings
            self.window.auto_open_combo.blockSignals(True)
            self.window.auto_open_combo.setCurrentIndex(0)
            self.window.auto_open_combo.blockSignals(False)
            self.window._load_saved_settings()
            self.assertEqual(self.window.auto_open_combo.currentData(), "antigravity")

            # Automatic launch after generation succeeds without blocking modal info box
            self.window._last_project_context = {
                "project_name": "auto-proj",
                "description": "Auto transfer test",
                "template_id": "python-cli",
                "language": "Python",
            }
            with patch(
                "py_project_init.ui.main_window.launch_project",
                return_value=LaunchResult(True, "In neuem Antigravity-IDE-Fenster geöffnet."),
            ) as mock_launch, \
                 patch("py_project_init.ui.main_window.QMessageBox.information") as mock_info:
                self.window._on_generation_finished(True, td, False)

            mock_info.assert_not_called()
            mock_launch.assert_called_once()
            self.assertEqual(mock_launch.call_args.args[0], "antigravity")
            self.assertEqual(mock_launch.call_args.args[1], Path(td))
            self.assertIn("Antigravity-IDE-Fenster", self.window.log_view.toPlainText())

            # Manual clicks for Claude Desktop and Claude.ai Web
            with patch(
                "py_project_init.ui.main_window.launch_project",
                return_value=LaunchResult(True, "OK"),
            ) as mock_manual:
                self.window.launch_actions["claude-desktop"].trigger()
                self.assertEqual(mock_manual.call_args.args[0], "claude-desktop")

                self.window.launch_actions["claude-web"].trigger()
                self.assertEqual(mock_manual.call_args.args[0], "claude-web")
                self.assertIsNotNone(mock_manual.call_args.kwargs.get("clipboard_callback"))

            # Failed auto-open logs warning without showing blocking modal warning
            with patch(
                "py_project_init.ui.main_window.launch_project",
                return_value=LaunchResult(False, "IDE fehlt"),
            ), \
                 patch("py_project_init.ui.main_window.QMessageBox.warning") as mock_warn:
                self.window._on_generation_finished(True, td, False)

            mock_warn.assert_not_called()
            self.assertIn("IDE fehlt", self.window.log_view.toPlainText())

    def test_pyqt6_license_warning(self):
        """Tests that selecting PyQt6 triggers a license warning dialog with switch option."""
        # Test non-PyQt6 doesn't prompt
        self.assertTrue(self.window._check_pyqt6_warning({"framework": "pyside6"}))

        # Test prompt when framework is pyqt6
        with patch("py_project_init.ui.main_window.QMessageBox.exec") as mock_exec:
            # 1. Switch to PySide6
            context = {"framework": "pyqt6"}
            with patch.object(
                self.window, "_check_pyqt6_warning", wraps=self.window._check_pyqt6_warning
            ):
                with patch("py_project_init.ui.main_window.QMessageBox.clickedButton") as mock_btn:
                    # Mock clickedButton to return the first button (switch_btn)
                    def side_effect():
                        # The switch button is the first action button
                        return mock_btn.return_value
                    
                    # We can test the logic directly:
                    # When switch_btn clicked:
                    box_patch = patch("py_project_init.ui.main_window.QMessageBox")
                    mock_box_cls = box_patch.start()
                    mock_instance = mock_box_cls.return_value
                    mock_switch = "switch_button"
                    mock_instance.addButton.side_effect = [mock_switch, "continue", "cancel"]
                    mock_instance.clickedButton.return_value = mock_switch

                    res = self.window._check_pyqt6_warning(context)
                    box_patch.stop()

                    self.assertTrue(res)
                    self.assertEqual(context["framework"], "pyside6")

    def test_dialog_tabs_and_live_inspector(self):
        """Verifies the tabs of the details and settings dialogs and the dynamic live summary card."""
        for tabs, expected in (
            (self.window.details_tabs, ["Git-Hooks", "Agenten", "Skripte"]),
            (self.window.settings_tabs, ["Allgemein", "GitLab", "GitHub"]),
        ):
            self.assertEqual([tabs.tabText(i) for i in range(tabs.count())], expected)

        # Check live inspector components
        self.assertIsNotNone(self.window.summary_card)
        self.window.name_input.setText("quantum-leap")
        self.assertIn("quantum-leap", self.window.summary_name_label.text())
        self.assertIn("Hooks", self.window.summary_features_label.text())
        self.assertIn("Regeln", self.window.summary_features_label.text())

        # Check path update in summary
        self.window.path_input.setText("C:/projects")
        self.assertIn("quantum-leap", self.window.summary_path_label.text())

    def test_remote_provider_switching(self):
        """Verifies switching between None, GitLab, and GitHub in UI and context."""
        # 1. Default: None
        self.window.remote_none_rb.setChecked(True)
        self.assertTrue(self.window.gitlab_container.isHidden())
        self.assertTrue(self.window.github_container.isHidden())
        self.assertNotIn("GitLab", self.window.summary_features_label.text())
        self.assertNotIn("GitHub", self.window.summary_features_label.text())
        ctx_none = self.window._collect_context()
        self.assertFalse(ctx_none["gitlab"]["enabled"])
        self.assertFalse(ctx_none["github"]["enabled"])

        # 2. GitLab selected
        self.window.remote_gitlab_rb.setChecked(True)
        self.assertFalse(self.window.gitlab_container.isHidden())
        self.assertTrue(self.window.github_container.isHidden())
        self.assertIn("GitLab", self.window.summary_features_label.text())
        ctx_gl = self.window._collect_context()
        self.assertTrue(ctx_gl["gitlab"]["enabled"])
        self.assertFalse(ctx_gl["github"]["enabled"])

        # 3. GitHub selected
        self.window.remote_github_rb.setChecked(True)
        self.assertTrue(self.window.gitlab_container.isHidden())
        self.assertFalse(self.window.github_container.isHidden())
        self.assertIn("GitHub", self.window.summary_features_label.text())
        self.window.github_owner_input.setText("test-org")
        ctx_gh = self.window._collect_context()
        self.assertFalse(ctx_gh["gitlab"]["enabled"])
        self.assertTrue(ctx_gh["github"]["enabled"])
        self.assertEqual(ctx_gh["github"]["owner"], "test-org")


    def test_retrofit_dialog_smart_tests_option(self):
        """Verifies RetrofitDialog exposes smart tests and push pipeline controls."""
        dialog = RetrofitDialog(self.window.template_manager, parent=self.window)
        self.assertTrue(hasattr(dialog, "enable_smart_tests_cb"))
        self.assertTrue(dialog.enable_smart_tests_cb.isChecked())
        self.assertTrue(hasattr(dialog, "enable_renew_tag_cb"))
        self.assertTrue(hasattr(dialog, "enable_custom_test_cb"))
        self.assertTrue(hasattr(dialog, "enable_build_exe_cb"))
        self.assertTrue(hasattr(dialog, "enable_deploy_artifact_cb"))
        self.assertTrue(hasattr(dialog, "advanced_hooks_group"))

        # Test sub-control enabling
        dialog.enable_custom_test_cb.setChecked(True)
        self.assertTrue(dialog.test_cmd_input.isEnabled())
        dialog.enable_custom_test_cb.setChecked(False)
        self.assertFalse(dialog.test_cmd_input.isEnabled())

        dialog.enable_build_exe_cb.setChecked(True)
        self.assertTrue(dialog.build_cmd_input.isEnabled())
        self.assertTrue(dialog.artifact_pattern_input.isEnabled())
        dialog.enable_build_exe_cb.setChecked(False)
        self.assertFalse(dialog.build_cmd_input.isEnabled())

        dialog.enable_deploy_artifact_cb.setChecked(True)
        self.assertTrue(dialog.external_repo_input.isEnabled())
        self.assertTrue(dialog.external_branch_input.isEnabled())
        self.assertTrue(dialog.external_dir_input.isEnabled())
        dialog.enable_deploy_artifact_cb.setChecked(False)
        self.assertFalse(dialog.external_repo_input.isEnabled())

        # Disable hooks -> smart tests and advanced options should be disabled
        dialog.enable_hooks_cb.setChecked(False)
        self.assertFalse(dialog.enable_smart_tests_cb.isEnabled())
        self.assertFalse(dialog.advanced_hooks_group.isEnabled())
        dialog.enable_hooks_cb.setChecked(True)
        self.assertTrue(dialog.enable_smart_tests_cb.isEnabled())
        self.assertTrue(dialog.advanced_hooks_group.isEnabled())
        dialog.close()

    def test_missing_tool_badges_are_clickable_and_open_install_dialog(self):
        """Verifies available tools use QLabel and unavailable tools use clickable QPushButton."""
        def fake_which(name: str):
            return None if name in {"go", "cmake"} else f"C:\\tools\\{name}.exe"

        with patch("py_project_init.ui.main_window.shutil.which", side_effect=fake_which):
            self.window._refresh_tool_status()

            for tool in CHECKED_TOOLS:
                badge = self.window.tool_badges[tool]
                if tool in {"go", "cmake"}:
                    self.assertIsInstance(badge, QPushButton)
                    self.assertIn(tool, badge.text())
                else:
                    self.assertIsInstance(badge, QLabel)
                    self.assertIn(tool, badge.text())

            with patch("py_project_init.ui.main_window.ToolInstallDialog") as mock_dlg_cls:
                mock_dlg = mock_dlg_cls.return_value
                mock_dlg.exec.return_value = 0

                self.window.tool_badges["go"].click()

                mock_dlg_cls.assert_called_once_with("go", parent=self.window)
                mock_dlg.exec.assert_called_once()

    def test_tool_install_dialog_states_and_signals(self):
        """Verifies ToolInstallDialog method preview, F11 toggle, and completion handling."""
        fake_methods = [
            InstallMethod(
                id="winget",
                label="winget (Empfohlen) – GoLang.Go",
                command=["winget", "install", "--id", "GoLang.Go"],
                required_binary="winget",
            ),
            InstallMethod(
                id="scoop",
                label="Scoop – go",
                command=["scoop", "install", "go"],
                required_binary="scoop",
            ),
        ]

        with patch("py_project_init.ui.dialogs.get_available_install_methods", return_value=fake_methods):
            dlg = ToolInstallDialog("go", parent=self.window)
            self.assertTrue(dlg.install_btn.isEnabled())
            self.assertFalse(dlg.no_method_label.isVisible())
            self.assertIn("GoLang.Go", dlg.command_preview.text())

            # Switching method updates command preview
            dlg.method_combo.setCurrentIndex(1)
            self.assertIn("scoop install go", dlg.command_preview.text())

            # Fullscreen toggle (F11)
            self.assertFalse(dlg.isFullScreen())
            dlg.toggle_fullscreen()
            self.assertTrue(dlg.isFullScreen())
            dlg.toggle_fullscreen()
            self.assertFalse(dlg.isFullScreen())

            # Simulate successful install & PATH detection
            emitted: list[str] = []
            dlg.tool_installed.connect(emitted.append)
            with patch("py_project_init.ui.dialogs.refresh_process_path"), \
                 patch("py_project_init.ui.dialogs.shutil.which", return_value="C:\\Program Files\\Go\\bin\\go.exe"):
                dlg._on_install_finished(True, 0, False)

            self.assertTrue(dlg.installed)
            self.assertEqual(emitted, ["go"])
            self.assertIn("Erfolgreich installiert", dlg.status_label.text())
            dlg.close()

        # Verify empty install methods disables install button and shows guidance
        with patch("py_project_init.ui.dialogs.get_available_install_methods", return_value=[]):
            dlg_empty = ToolInstallDialog("cmake", parent=self.window)
            self.assertFalse(dlg_empty.install_btn.isEnabled())
            self.assertFalse(dlg_empty.no_method_label.isHidden())
            dlg_empty.close()

    def test_github_url_preserved_and_persisted_on_connection_test(self):
        """Verifies a personal GitHub profile URL is neither stripped nor lost across test and reload."""
        isolated_settings = self.window.settings
        self.window.remote_github_rb.setChecked(True)
        self.window.github_url_input.setText("https://github.com/TGBox")
        self.window.github_token_input.setText("ghp_dummy_token")

        with patch("py_project_init.ui.main_window.GitHubClient") as mock_client_cls, \
             patch("py_project_init.ui.main_window.QMessageBox.information"):
            mock_client_cls.return_value.current_user.return_value = {
                "login": "TGBox",
                "name": "Daniel Rösch",
            }
            self.window._test_github_connection()

        self.assertEqual(self.window.github_url_input.text(), "https://github.com/TGBox")
        self.assertEqual(isolated_settings.value("github_url"), "https://github.com/TGBox")

        # Simulate restarting by clearing input and reloading settings
        self.window.github_url_input.clear()
        self.window._load_saved_settings()

        self.assertEqual(self.window.github_url_input.text(), "https://github.com/TGBox")

    def test_github_connection_test_checks_fine_grained_pat_contents_permission(self):
        """Verifies tooltip guidance and Fine-Grained PAT Contents checks during connection test."""
        tooltip = self.window.github_token_input.toolTip()
        for expected in ("Fine-Grained PAT", "Administration", "Contents", "Pull requests"):
            self.assertIn(expected, tooltip)

        self.window.remote_github_rb.setChecked(True)
        self.window.github_url_input.setText("https://github.com")
        self.window.github_owner_input.clear()
        self.window.github_token_input.setText("github_pat_dummy")

        for probe_result, expect_warning, expected_snippet in (
            (False, True, "Contents: Read-only"),
            (True, False, "'Contents'-Lesezugriff vorhanden"),
            (None, False, "Fine-Grained PAT erkannt"),
        ):
            with patch("py_project_init.ui.main_window.GitHubClient") as mock_client_cls, \
                 patch("py_project_init.ui.main_window.QMessageBox.warning") as mock_warn, \
                 patch("py_project_init.ui.main_window.QMessageBox.information") as mock_info:
                mock_client = mock_client_cls.return_value
                mock_client.current_user.return_value = {"login": "TGBox", "name": "Daniel Rösch"}
                mock_client.probe_contents_read_access.return_value = probe_result

                self.window._test_github_connection()

                mock_client.probe_contents_read_access.assert_called_once_with("")
                if expect_warning:
                    mock_warn.assert_called_once()
                    mock_info.assert_not_called()
                    self.assertIn(expected_snippet, mock_warn.call_args[0][2])
                else:
                    mock_info.assert_called_once()
                    mock_warn.assert_not_called()
                    self.assertIn(expected_snippet, mock_info.call_args[0][2])

    def test_pages_fit_without_horizontal_scroll(self):
        """Verifies all pages fit without horizontal scrolling and linked labels sync enabled state."""
        self.window.show()
        self.app.processEvents()
        pages = [(None, self.window.main_scroll)]
        for dialog, tabs in (
            (self.window.details_dialog, self.window.details_tabs),
            (self.window.settings_dialog, self.window.settings_tabs),
        ):
            pages += [(dialog, tabs.widget(i)) for i in range(tabs.count())]

        for page_idx, (dialog, scroll_area) in enumerate(pages):
            if dialog is not None:
                dialog.show()
                tabs = (
                    self.window.details_tabs
                    if dialog is self.window.details_dialog
                    else self.window.settings_tabs
                )
                tabs.setCurrentWidget(scroll_area)
            self.app.processEvents()
            self.assertIsInstance(scroll_area, QScrollArea)
            container = scroll_area.widget()
            self.assertEqual(
                scroll_area.horizontalScrollBar().maximum(),
                0,
                f"Page {page_idx} still requires horizontal scrolling",
            )
            self.assertLessEqual(
                container.minimumSizeHint().width(),
                scroll_area.viewport().width(),
                f"Page {page_idx} container minimum width exceeds viewport",
            )

        # Verify wrapping checkboxes remain QCheckBox instances and sync enabled state to linked labels
        for cb in self.window.agent_rule_checkboxes.values():
            self.assertIsInstance(cb, QCheckBox)
        for cb in self.window.agent_skill_checkboxes.values():
            self.assertIsInstance(cb, QCheckBox)
        for cb in self.window.hook_checkboxes.values():
            self.assertIsInstance(cb, QCheckBox)

        self.assertTrue(self.window.git_tags_enable_cb.isEnabled())
        self.assertTrue(all(lbl.isEnabled() for lbl in self.window.git_tags_enable_cb._linked_labels))

        self.window.git_hooks_enable_cb.setChecked(False)
        self.app.processEvents()
        self.assertFalse(self.window.git_tags_enable_cb.isEnabled())
        self.assertTrue(all(not lbl.isEnabled() for lbl in self.window.git_tags_enable_cb._linked_labels))

        self.window.git_hooks_enable_cb.setChecked(True)
        self.app.processEvents()
        self.assertTrue(self.window.git_tags_enable_cb.isEnabled())
        self.assertTrue(all(lbl.isEnabled() for lbl in self.window.git_tags_enable_cb._linked_labels))

    def test_app_icon_loading_and_window_icon(self):
        """Verifies icon resolution for source/frozen runs and icon assignment on window and app."""
        icon_path = get_app_icon_path()
        self.assertIsNotNone(icon_path)
        self.assertTrue(icon_path.is_file())
        self.assertEqual(icon_path.name, "ProjectScaffolder.ico")

        with tempfile.TemporaryDirectory() as temp_dir:
            frozen_icon = Path(temp_dir) / "assets" / "ProjectScaffolder.ico"
            frozen_icon.parent.mkdir(parents=True, exist_ok=True)
            frozen_icon.write_bytes(icon_path.read_bytes())
            with patch("py_project_init.ui.main_window.sys.frozen", True, create=True), \
                 patch("py_project_init.ui.main_window.sys._MEIPASS", temp_dir, create=True):
                resolved = get_app_icon_path()
                self.assertEqual(resolved, frozen_icon)

        icon = load_app_icon()
        self.assertFalse(icon.isNull())
        self.assertTrue(icon.availableSizes())
        self.assertFalse(self.window.windowIcon().isNull())
        app_instance = QApplication.instance()
        self.assertIsNotNone(app_instance)
        self.assertFalse(app_instance.windowIcon().isNull())

    def test_launch_gui_sets_windows_app_id_and_icon(self):
        """Verifies launch_gui configures the Windows AppUserModelID, sets app icon, and shows MainWindow."""
        app_instance = QApplication.instance()
        orig_icon = app_instance.windowIcon()
        try:
            app_instance.setWindowIcon(QIcon())
            with patch("py_project_init.ui.main_window.configure_windows_app_id") as mock_app_id, \
                 patch("py_project_init.ui.main_window.MainWindow") as mock_window_cls, \
                 patch.object(app_instance, "exec", return_value=0) as mock_exec:
                exit_code = launch_gui([])

            self.assertEqual(exit_code, 0)
            mock_app_id.assert_called_once()
            self.assertFalse(app_instance.windowIcon().isNull())
            mock_window_cls.return_value.show.assert_called_once()
            mock_exec.assert_called_once()
        finally:
            app_instance.setWindowIcon(orig_icon)

    def test_settings_and_tokens_are_isolated_from_user_profile(self):
        """Verifies MainWindow writes settings only to the temp INI and uses mocked token storage."""
        self.assertEqual(self.window.settings.format(), QSettings.IniFormat)
        settings_path = Path(self.window.settings.fileName()).resolve()
        temp_dir = Path(self._settings_tmp.name).resolve()
        self.assertEqual(settings_path.parent, temp_dir)

        self.window.author_input.setText("Test Author")
        self.window.email_input.setText("test@example.invalid")
        self.window.github_owner_input.setText("isolated-org")
        self.window.github_url_input.setText("https://github.com")
        self.window.github_token_input.setText("ghp_isolated_dummy")
        self.window.github_save_token_cb.setChecked(True)
        self.window.close()
        self.window.settings.sync()

        self.assertEqual(self.window.settings.value("author_name"), "Test Author")
        self.assertEqual(self.window.settings.value("author_email"), "test@example.invalid")
        self.assertEqual(self.window.settings.value("github_owner"), "isolated-org")
        self._token_mocks["save_github_token"].assert_called_with(
            "https://github.com",
            "ghp_isolated_dummy",
        )

    def test_optional_app_icon_picker_and_validation(self):
        """Verifies optional app icon picker controls, preview, context, summary, and validation."""
        icon_path = Path(__file__).resolve().parent.parent / "assets" / "ProjectScaffolder.ico"
        self.assertTrue(icon_path.is_file())

        # Initially empty
        self.assertEqual(self.window.icon_path_input.text(), "")
        self.assertFalse(self.window.icon_clear_btn.isEnabled())
        self.assertTrue(self.window.icon_error_label.isHidden())
        self.assertEqual(self.window._collect_context()["app_icon_path"], "")

        # Valid icon updates preview, context, clear button, and live summary
        self.window.icon_path_input.setText(str(icon_path))
        self.app.processEvents()
        self.assertTrue(self.window.icon_clear_btn.isEnabled())
        self.assertTrue(self.window.icon_error_label.isHidden())
        self.assertFalse(self.window.icon_preview_label.pixmap().isNull())
        self.assertEqual(self.window._collect_context()["app_icon_path"], str(icon_path))
        self.assertIn(icon_path.name, self.window.summary_features_label.text())

        # Invalid icon shows error message and blocks preview
        self.window.icon_path_input.setText(str(icon_path.parent / "does_not_exist.ico"))
        self.app.processEvents()
        self.assertFalse(self.window.icon_error_label.isHidden())
        self.assertIn("existiert nicht", self.window.icon_error_label.text())
        self.assertNotIn("does_not_exist.ico", self.window.summary_features_label.text())

        idx_gui = self.window.template_combo.findData("python-gui")
        self.window.template_combo.setCurrentIndex(idx_gui)
        with patch("py_project_init.ui.main_window.QMessageBox.warning") as mock_warn:
            self.window._show_preview()
            mock_warn.assert_called_once()
            self.assertEqual(mock_warn.call_args[0][1], "Ungültiges App-Icon")

        # Clearing resets state
        self.window._clear_app_icon()
        self.app.processEvents()
        self.assertEqual(self.window.icon_path_input.text(), "")
        self.assertFalse(self.window.icon_clear_btn.isEnabled())
        self.assertTrue(self.window.icon_error_label.isHidden())
        self.assertEqual(self.window.icon_preview_label.text(), "🖼️")

    def test_new_project_button_and_menu_action_reset_fields_tab_and_focus(self):
        """Verifies 'Neues Projekt' resets all non-persisted fields, keeps saved settings, and focuses name_input."""
        icon_path = Path(__file__).resolve().parent.parent / "assets" / "ProjectScaffolder.ico"
        self.assertTrue(icon_path.is_file())

        # Verify button and menu action exist and shortcut is Ctrl+N
        self.assertTrue(self.window.new_project_btn.isEnabled())
        self.assertIn("Neues Projekt", self.window.new_project_btn.text())
        self.assertTrue(self.window.new_project_action.isEnabled())
        self.assertEqual(self.window.new_project_action.text(), "Neues Projekt")
        self.assertEqual(self.window.new_project_action.shortcut().toString(), "Ctrl+N")

        # Populate persisted settings (must NOT be reset)
        self.window.path_input.setText("C:/persisted/projects")
        self.window.author_input.setText("Daniel Rösch")
        self.window.email_input.setText("daniel@example.invalid")
        idx_apache = self.window.license_combo.findText("Apache-2.0")
        self.window.license_combo.setCurrentIndex(idx_apache)
        self.window.remote_github_rb.setChecked(True)
        self.window.github_owner_input.setText("persisted-org")
        self.window.default_branch_input.setText("master")
        idx_vscode = self.window.auto_open_combo.findData("vscode")
        self.window.auto_open_combo.setCurrentIndex(idx_vscode)

        # Populate non-persisted fields (MUST be reset)
        self.window.name_input.setText("old-project")
        self.window.desc_input.setText("Old project description")
        self.window.icon_path_input.setText(str(icon_path))

        idx_android = self.window.template_combo.findData("android-app")
        self.assertGreaterEqual(idx_android, 0)
        self.window.template_combo.setCurrentIndex(idx_android)
        self.assertIn("package_prefix", self.window.option_texts)
        self.window.option_texts["package_prefix"].setText("de.old.app")

        # Modify all git-hooks & push pipeline controls
        self.window.git_hooks_enable_cb.setChecked(False)
        for cb in self.window.hook_checkboxes.values():
            cb.setChecked(False)
        self.window.git_tags_enable_cb.setChecked(False)
        self.window.git_smart_tests_cb.setChecked(False)
        self.window.git_renew_tag_cb.setChecked(True)
        self.window.git_custom_test_cb.setChecked(True)
        self.window.git_test_cmd_input.setText("custom test cmd")
        self.window.git_build_exe_cb.setChecked(True)
        self.window.git_build_cmd_input.setText("custom build cmd")
        self.window.git_artifact_pattern_input.setText("out/*.bin")
        self.window.git_deploy_artifact_cb.setChecked(True)
        self.window.git_external_repo_input.setText("git@example.com:org/repo.git")
        self.window.git_external_branch_input.setText("release")
        self.window.git_external_dir_input.setText("artifacts")
        self.window.git_markdown_lint_cb.setChecked(False)
        self.window.git_markdown_lint_cmd_input.setText("custom md lint")
        self.window.git_json_lint_cb.setChecked(False)
        self.window.git_json_lint_cmd_input.setText("custom json lint")
        self.window.git_yaml_lint_cb.setChecked(True)
        self.window.git_yaml_lint_cmd_input.setText("custom yaml lint")
        self.window.git_lint_gate_cb.setChecked(True)
        self.window.git_lint_cmd_input.setText("custom code lint")

        # Modify agent configs and draft script inputs
        self.window.agent_configs_enable_cb.setChecked(False)
        self.window.agent_rule_checkboxes["general_guidelines"].setChecked(False)
        self.window.agent_rule_checkboxes["android_kotlin_standards"].setChecked(True)
        self.window.script_name_input.setText("draft_script")
        self.window.script_cmd_input.setText("echo draft")

        # Simulate completed generation
        self.window._last_project_context = {"project_name": "old-project"}
        with patch("py_project_init.ui.main_window.launch_project", return_value=LaunchResult(True, "OK")):
            self.window._on_generation_finished(True, "C:/fake/out", False)
        self.assertFalse(self.window.launcher_widget.isHidden())
        self.assertTrue(self.window.log_view.toPlainText())

        # Show/activate window, focus another input, and click 'Neues Projekt'
        self.window.show()
        self.window.activateWindow()
        self.window.desc_input.setFocus()
        self.app.processEvents()

        self.window.new_project_btn.click()
        self.app.processEvents()

        # Verify non-persisted fields are reset to startup defaults
        self.assertEqual(self.window.name_input.text(), "")
        self.assertTrue(self.window.name_error_label.isHidden())
        self.assertEqual(self.window.desc_input.text(), "")
        self.assertEqual(self.window.icon_path_input.text(), "")
        self.assertFalse(self.window.icon_clear_btn.isEnabled())
        self.assertTrue(self.window.icon_error_label.isHidden())
        self.assertEqual(self.window.icon_preview_label.text(), "🖼️")
        self.assertEqual(self.window.template_combo.currentData(), "empty-project")
        self.assertEqual(len(self.window._get_custom_scripts_dict()), 0)

        # Verify git-hooks controls and enabled states are back to defaults
        self.assertTrue(self.window.git_hooks_enable_cb.isChecked())
        default_hooks = {
            h["id"]: h.get("default", True) for h in self.window.template_manager.get_available_hooks()
        }
        for hook_id, expected in default_hooks.items():
            self.assertEqual(self.window.hook_checkboxes[hook_id].isChecked(), expected)
        self.assertTrue(self.window.git_tags_enable_cb.isChecked())
        self.assertTrue(self.window.git_smart_tests_cb.isChecked())
        self.assertFalse(self.window.git_renew_tag_cb.isChecked())
        self.assertFalse(self.window.git_custom_test_cb.isChecked())
        self.assertEqual(self.window.git_test_cmd_input.text(), "")
        self.assertFalse(self.window.git_test_cmd_input.isEnabled())
        self.assertFalse(self.window.git_build_exe_cb.isChecked())
        self.assertEqual(self.window.git_build_cmd_input.text(), "")
        self.assertFalse(self.window.git_build_cmd_input.isEnabled())
        self.assertEqual(self.window.git_artifact_pattern_input.text(), "")
        self.assertFalse(self.window.git_artifact_pattern_input.isEnabled())
        self.assertFalse(self.window.git_deploy_artifact_cb.isChecked())
        self.assertEqual(self.window.git_external_repo_input.text(), "")
        self.assertFalse(self.window.git_external_repo_input.isEnabled())
        self.assertEqual(self.window.git_external_branch_input.text(), "")
        self.assertFalse(self.window.git_external_branch_input.isEnabled())
        self.assertEqual(self.window.git_external_dir_input.text(), "")
        self.assertFalse(self.window.git_external_dir_input.isEnabled())
        self.assertTrue(self.window.git_markdown_lint_cb.isChecked())
        self.assertEqual(self.window.git_markdown_lint_cmd_input.text(), "")
        self.assertTrue(self.window.git_markdown_lint_cmd_input.isEnabled())
        self.assertTrue(self.window.git_json_lint_cb.isChecked())
        self.assertEqual(self.window.git_json_lint_cmd_input.text(), "")
        self.assertTrue(self.window.git_json_lint_cmd_input.isEnabled())
        self.assertFalse(self.window.git_yaml_lint_cb.isChecked())
        self.assertEqual(self.window.git_yaml_lint_cmd_input.text(), "")
        self.assertFalse(self.window.git_yaml_lint_cmd_input.isEnabled())
        self.assertFalse(self.window.git_lint_gate_cb.isChecked())
        self.assertEqual(self.window.git_lint_cmd_input.text(), "")
        self.assertFalse(self.window.git_lint_cmd_input.isEnabled())

        # Verify agent configs and draft scripts reset
        self.assertTrue(self.window.agent_configs_enable_cb.isChecked())
        self.assertTrue(self.window.agent_rule_checkboxes["general_guidelines"].isChecked())
        self.assertFalse(self.window.agent_rule_checkboxes["android_kotlin_standards"].isChecked())
        self.assertEqual(self.window.script_name_input.text(), "")
        self.assertEqual(self.window.script_cmd_input.text(), "")

        # Verify right panel & session state reset
        self.assertEqual(self.window._last_target_dir, "")
        self.assertEqual(self.window._last_project_context, {})
        self.assertTrue(self.window.launcher_widget.isHidden())
        self.assertEqual(self.window.log_view.toPlainText(), "")
        self.assertIn("Noch kein Name", self.window.summary_name_label.text())

        # Verify persisted settings were preserved
        self.assertEqual(self.window.path_input.text(), "C:/persisted/projects")
        self.assertEqual(self.window.author_input.text(), "Daniel Rösch")
        self.assertEqual(self.window.email_input.text(), "daniel@example.invalid")
        self.assertEqual(self.window.license_combo.currentText(), "Apache-2.0")
        self.assertTrue(self.window.remote_github_rb.isChecked())
        self.assertEqual(self.window.github_owner_input.text(), "persisted-org")
        self.assertEqual(self.window.default_branch_input.text(), "master")
        self.assertEqual(self.window.auto_open_combo.currentData(), "vscode")

        # Verify focus is on project name input
        self.assertIs(self.window.focusWidget(), self.window.name_input)
        self.assertTrue(self.window.name_input.hasFocus())

    def test_new_project_action_resets_when_already_on_empty_project_and_respects_running_worker(self):
        """Verifies menu action resets even when empty-project is already selected and skips while running."""
        self.assertEqual(self.window.template_combo.currentData(), "empty-project")
        self.window.agent_rule_checkboxes["python_standards"].setChecked(True)
        self.window.name_input.setText("123-bad")
        self.assertFalse(self.window.name_error_label.isHidden())

        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()

        self.window.new_project_action.trigger()
        self.app.processEvents()

        self.assertEqual(self.window.name_input.text(), "")
        self.assertTrue(self.window.name_error_label.isHidden())
        self.assertFalse(self.window.agent_rule_checkboxes["python_standards"].isChecked())
        self.assertIs(self.window.focusWidget(), self.window.name_input)
        self.assertTrue(self.window.name_input.hasFocus())

        # Ignore reset while a generation worker is running
        running_worker = MagicMock()
        running_worker.isRunning.return_value = True
        self.window.worker = running_worker
        try:
            self.window.name_input.setText("keep-me")
            self.window.reset_for_new_project()
            self.assertEqual(self.window.name_input.text(), "keep-me")
        finally:
            self.window.worker = None

    def test_readme_badges_checkbox_summary_and_persistence(self):
        """Verifies README badges checkbox defaults on, updates context/summary/preview, and persists."""
        with tempfile.TemporaryDirectory() as settings_tmp:
            settings = QSettings(str(Path(settings_tmp) / "badges.ini"), QSettings.IniFormat)
            with (
                patch("py_project_init.ui.main_window.load_github_token", return_value=""),
                patch("py_project_init.ui.main_window.load_gitlab_token", return_value=""),
            ):
                win = MainWindow(settings=settings)
                try:
                    self.assertTrue(win.readme_badges_cb.isChecked())
                    self.assertTrue(win._collect_context()["enable_readme_badges"])
                    self.assertIn("README-Badges", win.summary_features_label.text())

                    preview_on = win.template_manager.preview("empty-project", win._collect_context())
                    self.assertIn(
                        "img.shields.io/badge/version-0.1.0-blue?style=flat",
                        preview_on["README.md"]["content"],
                    )

                    win.readme_badges_cb.setChecked(False)
                    self.assertFalse(win._collect_context()["enable_readme_badges"])
                    self.assertNotIn("README-Badges", win.summary_features_label.text())
                    self.assertFalse(settings.value("enable_readme_badges", True, type=bool))

                    preview_off = win.template_manager.preview("empty-project", win._collect_context())
                    self.assertNotIn("img.shields.io/badge/", preview_off["README.md"]["content"])
                finally:
                    win.close()

                # Reload from persisted settings -> remains unchecked
                reloaded = MainWindow(settings=settings)
                try:
                    self.assertFalse(reloaded.readme_badges_cb.isChecked())
                    self.assertFalse(reloaded._collect_context()["enable_readme_badges"])
                finally:
                    reloaded.close()


if __name__ == "__main__":
    unittest.main()
