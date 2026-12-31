"""Dialogs for project preview, retrofit mode, and template creation."""

import os
import shutil
from pathlib import Path
from typing import Any
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTreeWidget, QTreeWidgetItem, QTextEdit, QSplitter,
    QFileDialog, QGroupBox, QCheckBox, QLineEdit, QComboBox,
    QMessageBox, QScrollArea, QWidget, QProgressBar
)
from py_project_init.core.generator import TemplateManager
from py_project_init.core.tool_installer import (
    InstallMethod,
    format_command,
    get_available_install_methods,
    get_tool_info,
    refresh_process_path,
    run_tool_install,
)
from py_project_init.ui.ai_dialog import AiAdvisorDialog


class PreviewDialog(QDialog):
    """Dialog displaying a virtual preview of generated files and folders."""

    def __init__(self, files_map: dict[str, Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Live-Vorschau: Projektstruktur & Dateien")
        self.resize(960, 640)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.files_map = files_map or {}

        self._init_ui()
        self._populate_tree()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(14, 14, 14, 14)

        info_label = QLabel(
            "<b>Virtuelle Vorschau:</b> Alle Dateien werden simuliert gerendert, "
            "ohne das Dateisystem zu verändern."
        )
        info_label.setObjectName("mutedLabel")
        layout.addWidget(info_label)

        splitter = QSplitter(Qt.Horizontal)

        # Left: Tree Widget
        self.tree_widget = QTreeWidget()
        self.tree_widget.setHeaderLabels(["Datei / Ordner"])
        self.tree_widget.setColumnWidth(0, 280)
        self.tree_widget.itemSelectionChanged.connect(self._on_item_selected)
        self.tree_widget.itemClicked.connect(self._on_item_clicked)
        splitter.addWidget(self.tree_widget)

        # Right: File Content Preview
        content_container = QGroupBox("Dateiinhalt")
        content_layout = QVBoxLayout(content_container)
        self.file_title_label = QLabel("<i>Keine Datei ausgewählt</i>")
        self.file_title_label.setStyleSheet("font-weight: 600; color: #7aa2f7;")
        self.content_view = QTextEdit()
        self.content_view.setReadOnly(True)
        self.content_view.setPlaceholderText(
            "Wähle links eine Datei aus, um deren Inhalt anzuzeigen..."
        )
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(10)
        self.content_view.setFont(font)

        content_layout.addWidget(self.file_title_label)
        content_layout.addWidget(self.content_view)
        splitter.addWidget(content_container)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter)

        # Footer
        footer_layout = QHBoxLayout()
        file_count = sum(
            1 for p, info in self.files_map.items()
            if not (isinstance(info, dict) and info.get("is_dir", False))
        )
        dir_count = sum(
            1 for p, info in self.files_map.items()
            if (isinstance(info, dict) and info.get("is_dir", False))
        )
        if dir_count > 0:
            count_label = QLabel(
                f"<b>{file_count}</b> Datei{'en' if file_count != 1 else ''} in "
                f"<b>{dir_count}</b> Ordner{'n' if dir_count != 1 else ''} generiert"
            )
        else:
            count_label = QLabel(
                f"<b>{file_count}</b> Datei{'en' if file_count != 1 else ''} insgesamt generiert"
            )
        count_label.setObjectName("mutedLabel")

        close_btn = QPushButton("Schließen")
        close_btn.clicked.connect(self.accept)

        footer_layout.addWidget(count_label)
        footer_layout.addStretch()
        footer_layout.addWidget(close_btn)
        layout.addLayout(footer_layout)

    def _populate_tree(self):
        """Builds a hierarchical tree from flat relative paths."""
        self.tree_widget.clear()
        nodes: dict[str, QTreeWidgetItem] = {}

        # Sort paths so parent folders are processed before files
        sorted_paths = sorted(self.files_map.keys())

        for rel_path in sorted_paths:
            normalized_path = rel_path.replace("\\", "/").strip("/")
            parts = [p for p in normalized_path.split("/") if p]
            if not parts:
                continue

            current_path = ""
            parent_item = None

            for i, part in enumerate(parts):
                current_path = f"{current_path}/{part}" if current_path else part
                is_leaf = (i == len(parts) - 1)

                entry = self.files_map.get(current_path) or self.files_map.get(rel_path)
                if not is_leaf:
                    is_folder = True
                else:
                    is_folder = isinstance(entry, dict) and entry.get("is_dir", False)

                if current_path in nodes:
                    parent_item = nodes[current_path]
                else:
                    item = QTreeWidgetItem()
                    if is_folder:
                        item.setText(0, f"📁 {part}")
                        item.setData(0, Qt.UserRole, None)
                    else:
                        item.setText(0, f"📄 {part}")
                        item.setData(0, Qt.UserRole, rel_path)

                    if parent_item is None:
                        self.tree_widget.addTopLevelItem(item)
                    else:
                        parent_item.addChild(item)

                    nodes[current_path] = item
                    parent_item = item

        self.tree_widget.expandAll()

        # Select and show first file if available
        for i in range(self.tree_widget.topLevelItemCount()):
            top = self.tree_widget.topLevelItem(i)
            first_file = self._find_first_file_item(top)
            if first_file:
                self.tree_widget.setCurrentItem(first_file)
                self._show_item_content(first_file)
                break

    def _find_first_file_item(self, item: QTreeWidgetItem) -> QTreeWidgetItem | None:
        if item.data(0, Qt.UserRole):
            return item
        for i in range(item.childCount()):
            res = self._find_first_file_item(item.child(i))
            if res:
                return res
        return None

    def _on_item_selected(self):
        selected = self.tree_widget.selectedItems()
        if not selected:
            self.file_title_label.setText("<i>Keine Datei ausgewählt</i>")
            self.content_view.clear()
            return
        self._show_item_content(selected[0])

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int = 0):
        self._show_item_content(item)

    def _show_item_content(self, item: QTreeWidgetItem):
        rel_path = item.data(0, Qt.UserRole)
        if not rel_path or (rel_path not in self.files_map and rel_path.replace("\\", "/") not in self.files_map):
            folder_name = item.text(0).replace("📁 ", "").replace("📄 ", "").strip()
            self.file_title_label.setText(f"📁 {folder_name} (Ordner)")
            self.content_view.setPlainText(
                "Dieser Ordner enthält Unterdateien oder Verzeichnisse.\n"
                "Klicke auf eine Datei in der Baumstruktur links, um deren Inhalt anzuzeigen."
            )
            return

        entry = self.files_map.get(rel_path)
        if entry is None:
            entry = self.files_map.get(rel_path.replace("\\", "/"))

        if isinstance(entry, dict):
            if entry.get("is_dir"):
                folder_name = item.text(0).replace("📁 ", "").replace("📄 ", "").strip()
                self.file_title_label.setText(f"📁 {folder_name} (Ordner)")
                self.content_view.setPlainText(
                    "Dieser Ordner enthält Unterdateien oder Verzeichnisse.\n"
                    "Klicke auf eine Datei in der Baumstruktur links, um deren Inhalt anzuzeigen."
                )
                return

            raw_content = entry.get("content")
            source = entry.get("source", "")
        else:
            raw_content = entry
            source = ""

        content = "" if raw_content is None else str(raw_content)
        lines = content.count("\n") + 1 if content else 0
        size_bytes = len(content.encode("utf-8"))
        source_info = f" • Quelle: {source}" if source else ""
        self.file_title_label.setText(f"📄 {rel_path}  ({lines} Zeilen, {size_bytes} Bytes{source_info})")
        self.content_view.setPlainText(content)


class RetrofitDialog(QDialog):
    """Dialog to retrofit Git hooks and agent configs to an existing project."""

    def __init__(self, template_manager: TemplateManager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bestehendes Projekt nachrüsten")
        self.resize(760, 700)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.template_manager = template_manager
        self.hook_checkboxes: dict[str, QCheckBox] = {}
        self.rule_checkboxes: dict[str, QCheckBox] = {}
        self.skill_checkboxes: dict[str, QCheckBox] = {}

        self._init_ui()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(12, 12, 12, 12)
        root_layout.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        container = QWidget()
        scroll.setWidget(container)
        layout = QVBoxLayout(container)
        layout.setSpacing(12)
        layout.setContentsMargins(6, 6, 6, 6)

        # Target Directory
        target_group = QGroupBox("Zielprojekt (Bestehender Ordner)")
        target_layout = QHBoxLayout(target_group)
        self.target_path_input = QLineEdit()
        self.target_path_input.setPlaceholderText("Pfad zum bestehenden Projektordner auswählen...")
        browse_btn = QPushButton("Durchsuchen...")
        browse_btn.clicked.connect(self._select_target_dir)
        target_layout.addWidget(self.target_path_input)
        target_layout.addWidget(browse_btn)
        layout.addWidget(target_group)

        # Git Hooks Selection
        hooks_group = QGroupBox("Git Hooks nachrüsten (.git/hooks/)")
        hooks_layout = QVBoxLayout(hooks_group)
        self.enable_hooks_cb = QCheckBox("Git Hooks im Zielprojekt installieren")
        self.enable_hooks_cb.setChecked(True)
        hooks_layout.addWidget(self.enable_hooks_cb)

        hooks_list_layout = QVBoxLayout()
        for hook in self.template_manager.get_available_hooks():
            h_id = hook["id"]
            cb = QCheckBox(f"{hook['name']} ({h_id}) – {hook.get('description', '')}")
            cb.setChecked(hook.get("default", True))
            hooks_list_layout.addWidget(cb)
            self.hook_checkboxes[h_id] = cb

        self.enable_tags_cb = QCheckBox("Automatische Git-Tags bei Versionserhöhung aktivieren (hooks.autotag & push.followTags)")
        self.enable_tags_cb.setChecked(True)
        hooks_layout.addWidget(self.enable_tags_cb)

        self.enable_smart_tests_cb = QCheckBox("Smarte Testausführung aktivieren (hooks.smarttests: Test-Gate bei reinen Config-/Doku-Änderungen überspringen)")
        self.enable_smart_tests_cb.setChecked(True)
        self.enable_smart_tests_cb.setToolTip("Führt im Pre-Push-Hook alle Tests aus, wenn Codedateien geändert wurden. Überspringt das Test-Gate, wenn nur Konfigurations- oder Dokumentationsdateien geändert wurden.")
        hooks_layout.addWidget(self.enable_smart_tests_cb)

        # Erweiterte Push-Pipeline- & Automatisierungs-Optionen
        self.advanced_hooks_group = QGroupBox("▼ Erweiterte Push-Pipeline- && Automatisierungs-Optionen")
        adv_hooks_layout = QVBoxLayout(self.advanced_hooks_group)

        self.enable_renew_tag_cb = QCheckBox("Tag bei Push immer auf HEAD erneuern & mitpushen (hooks.renewtagonpush)")
        self.enable_renew_tag_cb.setToolTip("Prüft vor dem Push, ob neuere Commits seit dem letzten Versions-Tag vorliegen oder HEAD ungetaggt ist. Setzt den Versions-Tag per 'git tag -f' auf HEAD und pusht ihn mit.")
        adv_hooks_layout.addWidget(self.enable_renew_tag_cb)

        # Custom Test Command
        self.enable_custom_test_cb = QCheckBox("Benutzerdefinierten Testbefehl im Pre-Push verwenden (hooks.testcmd)")
        self.enable_custom_test_cb.setToolTip("Überschreibt die Standard-Testsuite-Erkennung mit einem individuellen Befehl.")
        self.test_cmd_input = QLineEdit()
        self.test_cmd_input.setPlaceholderText("z. B. uv run pytest -q oder cargo test")
        self.test_cmd_input.setEnabled(False)
        self.enable_custom_test_cb.toggled.connect(self.test_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.enable_custom_test_cb)
        adv_hooks_layout.addWidget(self.test_cmd_input)

        # Exe Build before push
        self.enable_build_exe_cb = QCheckBox("Exe-Build vor jedem Push ausführen (hooks.buildexe)")
        self.enable_build_exe_cb.setToolTip("Baut vor dem Push eine ausführbare Exe-Datei. Schlägt der Build fehl, wird der Push sofort abgebrochen (Fail-Fast).")
        self.build_cmd_input = QLineEdit()
        self.build_cmd_input.setPlaceholderText("Build-Befehl (leer lassen für automatische Erkennung, z.B. PyInstaller, Cargo, .NET)")
        self.build_cmd_input.setEnabled(False)

        self.artifact_pattern_input = QLineEdit()
        self.artifact_pattern_input.setPlaceholderText("Artefakt-Muster (Standard: dist/*.exe)")
        self.artifact_pattern_input.setEnabled(False)

        self.enable_build_exe_cb.toggled.connect(self.build_cmd_input.setEnabled)
        self.enable_build_exe_cb.toggled.connect(self.artifact_pattern_input.setEnabled)
        adv_hooks_layout.addWidget(self.enable_build_exe_cb)
        adv_hooks_layout.addWidget(self.build_cmd_input)
        adv_hooks_layout.addWidget(self.artifact_pattern_input)

        # Deploy Artifact to external repository
        self.enable_deploy_artifact_cb = QCheckBox("Gebautes Artefakt in externes Repository übertragen (hooks.deployartifact)")
        self.enable_deploy_artifact_cb.setToolTip("Kopiert das erstellte Artefakt in ein externes Repository, committet es mit Versions-Tag und pusht auf den Ziel-Branch.")
        self.external_repo_input = QLineEdit()
        self.external_repo_input.setPlaceholderText("Externes Git-Repository (z. B. git@github.com:org/releases.git oder lokaler Pfad)")
        self.external_repo_input.setEnabled(False)

        ext_repo_row = QHBoxLayout()
        self.external_branch_input = QLineEdit()
        self.external_branch_input.setPlaceholderText("Ziel-Branch (Standard: main)")
        self.external_branch_input.setEnabled(False)

        self.external_dir_input = QLineEdit()
        self.external_dir_input.setPlaceholderText("Unterordner im externen Repo (Standard: releases)")
        self.external_dir_input.setEnabled(False)

        ext_repo_row.addWidget(self.external_branch_input)
        ext_repo_row.addWidget(self.external_dir_input)

        self.enable_deploy_artifact_cb.toggled.connect(self.external_repo_input.setEnabled)
        self.enable_deploy_artifact_cb.toggled.connect(self.external_branch_input.setEnabled)
        self.enable_deploy_artifact_cb.toggled.connect(self.external_dir_input.setEnabled)
        adv_hooks_layout.addWidget(self.enable_deploy_artifact_cb)
        adv_hooks_layout.addWidget(self.external_repo_input)
        adv_hooks_layout.addLayout(ext_repo_row)

        # Markdown-Linter (Standard: aktiv)
        self.enable_markdown_lint_cb = QCheckBox("Markdown-Linter vor Push ausführen (hooks.markdownlint)")
        self.enable_markdown_lint_cb.setChecked(True)
        self.enable_markdown_lint_cb.setToolTip("Validiert vor dem Push geänderte oder vorhandene Markdown-Dateien (*.md) auf Syntax, UTF-8 und defekte Links.")
        self.markdown_lint_cmd_input = QLineEdit()
        self.markdown_lint_cmd_input.setPlaceholderText("Markdown-Linter-Befehl (leer lassen für Auto-Erkennung / Built-in)")
        self.markdown_lint_cmd_input.setEnabled(True)
        self.enable_markdown_lint_cb.toggled.connect(self.markdown_lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.enable_markdown_lint_cb)
        adv_hooks_layout.addWidget(self.markdown_lint_cmd_input)

        # JSON-Linter (Standard: aktiv)
        self.enable_json_lint_cb = QCheckBox("JSON-Linter vor Push ausführen (hooks.jsonlint)")
        self.enable_json_lint_cb.setChecked(True)
        self.enable_json_lint_cb.setToolTip("Validiert vor dem Push geänderte oder vorhandene JSON-Dateien (*.json) auf syntaktische Gültigkeit.")
        self.json_lint_cmd_input = QLineEdit()
        self.json_lint_cmd_input.setPlaceholderText("JSON-Linter-Befehl (leer lassen für Python json.tool / jq)")
        self.json_lint_cmd_input.setEnabled(True)
        self.enable_json_lint_cb.toggled.connect(self.json_lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.enable_json_lint_cb)
        adv_hooks_layout.addWidget(self.json_lint_cmd_input)

        # YAML-Linter (Standard: inaktiv)
        self.enable_yaml_lint_cb = QCheckBox("YAML-Linter vor Push ausführen (hooks.yamllint)")
        self.enable_yaml_lint_cb.setChecked(False)
        self.enable_yaml_lint_cb.setToolTip("Validiert vor dem Push geänderte oder vorhandene YAML-Dateien (*.yaml, *.yml) auf syntaktische Korrektheit.")
        self.yaml_lint_cmd_input = QLineEdit()
        self.yaml_lint_cmd_input.setPlaceholderText("YAML-Linter-Befehl (leer lassen für PyYAML / yamllint)")
        self.yaml_lint_cmd_input.setEnabled(False)
        self.enable_yaml_lint_cb.toggled.connect(self.yaml_lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.enable_yaml_lint_cb)
        adv_hooks_layout.addWidget(self.yaml_lint_cmd_input)

        # Code-Linter Gate (Standard: inaktiv)
        self.enable_lint_gate_cb = QCheckBox("Code-Linter Gate vor Push erzwingen (hooks.lintgate)")
        self.enable_lint_gate_cb.setChecked(False)
        self.enable_lint_gate_cb.setToolTip("Führt vor dem Push einen Code-Linter (z. B. ruff check, eslint, clippy) aus und bricht bei Fehlern ab.")
        self.lint_cmd_input = QLineEdit()
        self.lint_cmd_input.setPlaceholderText("z. B. uv run ruff check oder npm run lint (leer lassen für Auto-Erkennung)")
        self.lint_cmd_input.setEnabled(False)
        self.enable_lint_gate_cb.toggled.connect(self.lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.enable_lint_gate_cb)
        adv_hooks_layout.addWidget(self.lint_cmd_input)

        hooks_layout.addWidget(self.advanced_hooks_group)

        self.enable_hooks_cb.toggled.connect(
            lambda checked: (
                [cb.setEnabled(checked) for cb in self.hook_checkboxes.values()],
                self.enable_tags_cb.setEnabled(checked),
                self.enable_smart_tests_cb.setEnabled(checked),
                self.advanced_hooks_group.setEnabled(checked)
            )
        )
        hooks_layout.addLayout(hooks_list_layout)
        layout.addWidget(hooks_group)

        # Agent Configs Selection
        agent_group = QGroupBox("Agent-Konfigurationen nachrüsten (.agents/ && AGENTS.md)")
        agent_layout = QVBoxLayout(agent_group)
        self.enable_agent_cb = QCheckBox("Agenten-Regeln & Skills installieren")
        self.enable_agent_cb.setChecked(True)
        agent_layout.addWidget(self.enable_agent_cb)

        manifest = self.template_manager.get_agent_manifest()

        # Rules
        lbl_rules = QLabel("<b>Regeln (.agents/rules/):</b>")
        agent_layout.addWidget(lbl_rules)
        for rule in manifest.get("rules", []):
            r_id = rule.get("id")
            cb = QCheckBox(f"{rule.get('name')} – {rule.get('description', '')}")
            cb.setChecked(True)
            agent_layout.addWidget(cb)
            self.rule_checkboxes[r_id] = cb

        # Skills
        lbl_skills = QLabel("<b>Skills (.agents/skills/):</b>")
        agent_layout.addWidget(lbl_skills)
        for skill in manifest.get("skills", []):
            s_id = skill.get("id")
            cb = QCheckBox(f"{skill.get('name')} – {skill.get('description', '')}")
            cb.setChecked(True)
            agent_layout.addWidget(cb)
            self.skill_checkboxes[s_id] = cb

        self.enable_agent_cb.toggled.connect(
            lambda checked: (
                [cb.setEnabled(checked) for cb in self.rule_checkboxes.values()],
                [cb.setEnabled(checked) for cb in self.skill_checkboxes.values()]
            )
        )
        layout.addWidget(agent_group)

        root_layout.addWidget(scroll)

        # Log View
        lbl_log = QLabel("<b>Ausführungsprotokoll:</b>")
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(130)
        root_layout.addWidget(lbl_log)
        root_layout.addWidget(self.log_view)

        # Buttons
        btn_layout = QHBoxLayout()
        self.run_btn = QPushButton("▶ Nachrüsten starten")
        self.run_btn.setObjectName("primaryButton")
        self.run_btn.clicked.connect(self._run_retrofit)

        close_btn = QPushButton("Schließen")
        close_btn.clicked.connect(self.accept)

        btn_layout.addWidget(self.run_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        root_layout.addLayout(btn_layout)

    def _select_target_dir(self):
        selected = QFileDialog.getExistingDirectory(self, "Bestehendes Projekt auswählen")
        if selected:
            self.target_path_input.setText(selected)

    def _confirm_overwrite(self, conflicts: list[Path]) -> bool:
        """Asks before existing, differing files are replaced. Returns True to continue."""
        shown = "\n".join(f"• {p.as_posix()}" for p in conflicts[:12])
        if len(conflicts) > 12:
            shown += f"\n… und {len(conflicts) - 12} weitere"
        res = QMessageBox.question(
            self,
            "Vorhandene Dateien ersetzen?",
            f"Diese Dateien gibt es bereits mit anderem Inhalt:\n\n{shown}\n\n"
            "Beim Fortfahren werden sie gesichert und dann ersetzt. "
            "Der Sicherungsordner steht danach im Protokoll. Fortfahren?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        return res == QMessageBox.Yes

    def _run_retrofit(self):
        target_str = self.target_path_input.text().strip()
        if not target_str:
            QMessageBox.warning(self, "Eingabe fehlt", "Bitte wähle zuerst einen Zielordner aus.")
            return

        target_path = Path(target_str)
        if not target_path.is_dir():
            QMessageBox.warning(self, "Ungültiger Pfad", f"Der Ordner '{target_path}' existiert nicht.")
            return

        conflicts = self.template_manager.find_retrofit_conflicts(
            target_path,
            selected_hooks=[h for h, cb in self.hook_checkboxes.items() if cb.isChecked()]
            if self.enable_hooks_cb.isChecked() else [],
            selected_rules=[r for r, cb in self.rule_checkboxes.items() if cb.isChecked()]
            if self.enable_agent_cb.isChecked() else [],
            selected_skills=[s for s, cb in self.skill_checkboxes.items() if cb.isChecked()]
            if self.enable_agent_cb.isChecked() else [],
        )
        if conflicts and not self._confirm_overwrite(conflicts):
            return

        self.log_view.clear()
        self.log_view.append(f"Starte Nachrüstung für: {target_path}\n")

        # 1. Retrofit hooks
        if self.enable_hooks_cb.isChecked():
            selected_hooks = [h_id for h_id, cb in self.hook_checkboxes.items() if cb.isChecked()]
            if selected_hooks:
                self.template_manager.retrofit_hooks(
                    target_path,
                    selected_hooks,
                    log_callback=self.log_view.append,
                    enable_autotag=self.enable_tags_cb.isChecked(),
                    enable_smart_tests=self.enable_smart_tests_cb.isChecked(),
                    enable_renew_tag_on_push=self.enable_renew_tag_cb.isChecked(),
                    test_cmd=self.test_cmd_input.text().strip() if self.enable_custom_test_cb.isChecked() else None,
                    enable_build_exe=self.enable_build_exe_cb.isChecked(),
                    build_cmd=self.build_cmd_input.text().strip() if self.enable_build_exe_cb.isChecked() else None,
                    artifact_pattern=self.artifact_pattern_input.text().strip() if (self.enable_build_exe_cb.isChecked() or self.enable_deploy_artifact_cb.isChecked()) else None,
                    enable_deploy_artifact=self.enable_deploy_artifact_cb.isChecked(),
                    external_repo=self.external_repo_input.text().strip() if self.enable_deploy_artifact_cb.isChecked() else None,
                    external_repo_branch=self.external_branch_input.text().strip() if self.enable_deploy_artifact_cb.isChecked() else None,
                    external_repo_dir=self.external_dir_input.text().strip() if self.enable_deploy_artifact_cb.isChecked() else None,
                    enable_markdown_lint=self.enable_markdown_lint_cb.isChecked(),
                    markdown_lint_cmd=self.markdown_lint_cmd_input.text().strip() if self.enable_markdown_lint_cb.isChecked() and self.markdown_lint_cmd_input.text().strip() else None,
                    enable_json_lint=self.enable_json_lint_cb.isChecked(),
                    json_lint_cmd=self.json_lint_cmd_input.text().strip() if self.enable_json_lint_cb.isChecked() and self.json_lint_cmd_input.text().strip() else None,
                    enable_yaml_lint=self.enable_yaml_lint_cb.isChecked(),
                    yaml_lint_cmd=self.yaml_lint_cmd_input.text().strip() if self.enable_yaml_lint_cb.isChecked() and self.yaml_lint_cmd_input.text().strip() else None,
                    enable_lint_gate=self.enable_lint_gate_cb.isChecked(),
                    lint_cmd=self.lint_cmd_input.text().strip() if self.enable_lint_gate_cb.isChecked() and self.lint_cmd_input.text().strip() else None,
                )
            else:
                self.log_view.append("Keine Git Hooks ausgewählt.")

        # 2. Retrofit agent configs
        if self.enable_agent_cb.isChecked():
            selected_rules = [r_id for r_id, cb in self.rule_checkboxes.items() if cb.isChecked()]
            selected_skills = [s_id for s_id, cb in self.skill_checkboxes.items() if cb.isChecked()]
            if selected_rules or selected_skills:
                self.template_manager.retrofit_agent_configs(
                    target_path,
                    selected_rules=selected_rules,
                    selected_skills=selected_skills,
                    log_callback=self.log_view.append,
                )
            else:
                self.log_view.append("Keine Agenten-Regeln oder Skills ausgewählt.")

        self.log_view.append("\n✔ Nachrüstung abgeschlossen!")
        QMessageBox.information(self, "Erfolg", "Nachrüstung erfolgreich abgeschlossen!")


class CreateTemplateDialog(QDialog):
    """Dialog to create a new reusable template from an existing project directory."""

    def __init__(self, template_manager: TemplateManager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Neue Vorlage aus bestehendem Projekt erstellen")
        self.resize(620, 520)
        self.template_manager = template_manager

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(14, 14, 14, 14)

        # Source Project Directory
        source_group = QGroupBox("Quell-Projektordner")
        source_layout = QHBoxLayout(source_group)
        self.source_path_input = QLineEdit()
        self.source_path_input.setPlaceholderText("Bestehenden Projektordner auswählen...")
        browse_btn = QPushButton("Durchsuchen...")
        browse_btn.clicked.connect(self._select_source_dir)
        source_layout.addWidget(self.source_path_input)
        source_layout.addWidget(browse_btn)
        layout.addWidget(source_group)

        # Template Metadata
        meta_group = QGroupBox("Vorlagen-Metadaten")
        meta_layout = QVBoxLayout(meta_group)

        lbl_id = QLabel("Vorlagen-ID (Ordnername):")
        lbl_id.setObjectName("formLabel")
        self.id_input = QLineEdit()
        self.id_input.setPlaceholderText("z. B. python-data-pipeline (Kleinbuchstaben, Bindestrich)")

        lbl_lang = QLabel("Programmiersprache:")
        lbl_lang.setObjectName("formLabel")
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["Keine", "Python", "Rust", "Node / TypeScript", "Go", "C#", "C++", "Kotlin", "Andere"])

        lbl_desc = QLabel("Beschreibung:")
        lbl_desc.setObjectName("formLabel")
        self.desc_input = QLineEdit()
        self.desc_input.setPlaceholderText("Kurzbeschreibung der neuen Vorlage...")

        meta_layout.addWidget(lbl_id)
        meta_layout.addWidget(self.id_input)
        meta_layout.addWidget(lbl_lang)
        meta_layout.addWidget(self.lang_combo)
        meta_layout.addWidget(lbl_desc)
        meta_layout.addWidget(self.desc_input)
        layout.addWidget(meta_group)

        # Log View
        lbl_log = QLabel("<b>Ausführungsprotokoll:</b>")
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(120)
        layout.addWidget(lbl_log)
        layout.addWidget(self.log_view)

        # Buttons
        btn_layout = QHBoxLayout()
        self.create_btn = QPushButton("✨ Vorlage erstellen")
        self.create_btn.setObjectName("primaryButton")
        self.create_btn.clicked.connect(self._run_create)

        close_btn = QPushButton("Schließen")
        close_btn.clicked.connect(self.accept)

        btn_layout.addWidget(self.create_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

    def _select_source_dir(self):
        selected = QFileDialog.getExistingDirectory(self, "Quell-Projektordner auswählen")
        if selected:
            self.source_path_input.setText(selected)
            if not self.id_input.text():
                folder_name = Path(selected).name.lower().replace(" ", "-")
                self.id_input.setText(folder_name)

    def _run_create(self):
        src_str = self.source_path_input.text().strip()
        tpl_name = self.id_input.text().strip()
        desc = self.desc_input.text().strip() or f"Vorlage basierend auf {tpl_name}"
        lang = self.lang_combo.currentText().lower()
        if "node" in lang:
            lang = "node"

        if not src_str or not tpl_name:
            QMessageBox.warning(
                self, "Eingabe fehlt", "Bitte Quellordner und Vorlagen-ID angeben."
            )
            return

        src_path = Path(src_str)
        if not src_path.is_dir():
            QMessageBox.warning(self, "Ungültiger Pfad", f"'{src_path}' ist kein Verzeichnis.")
            return

        templates_dir = self.template_manager.user_templates_dir
        tpl_id = self.template_manager.template_id_from_name(tpl_name)
        out_dir = templates_dir / tpl_id
        if out_dir.exists() or tpl_id in self.template_manager.templates:
            QMessageBox.warning(
                self,
                "Vorlage existiert bereits",
                f"Eine Vorlage mit der ID '{tpl_id}' existiert bereits. "
                f"Bitte wähle eine andere ID oder entferne zuerst den alten Ordner:\n{out_dir}",
            )
            return

        self.log_view.clear()
        self.log_view.append(f"Erstelle Vorlage '{tpl_name}' in {out_dir}...")

        try:
            self.template_manager.create_template_from_project(
                source_dir=src_path,
                output_dir=templates_dir,
                template_name=tpl_name,
                language=lang,
                description=desc,
                log_callback=self.log_view.append
            )
            if tpl_id not in self.template_manager.templates:
                raise RuntimeError(f"Die Vorlage wurde in '{out_dir}' angelegt, aber nicht in der Liste gefunden.")
            self.log_view.append("\n✔ Vorlage erfolgreich erstellt und registriert!")
            QMessageBox.information(
                self, "Erfolg", f"Vorlage '{tpl_name}' wurde erfolgreich erstellt!"
            )
        except Exception as e:
            self.log_view.append(f"\nFehler: {e}")
            QMessageBox.critical(self, "Fehler", f"Erstellung fehlgeschlagen:\n{e}")


class ToolInstallWorker(QThread):
    """Runs a CLI tool installation command in a background thread."""

    log_signal = Signal(str)
    finished_signal = Signal(bool, int, bool)

    def __init__(self, command: list[str], parent=None):
        super().__init__(parent)
        self.command = list(command)
        self._cancelled = False

    def cancel(self):
        """Requests cancellation of the running installation."""
        self._cancelled = True
        self.requestInterruption()

    def run(self):
        try:
            ok, returncode = run_tool_install(
                self.command,
                log_callback=self.log_signal.emit,
                is_cancelled=lambda: self._cancelled or self.isInterruptionRequested(),
            )
            self.finished_signal.emit(ok, returncode, False)
        except InterruptedError:
            self.log_signal.emit("\n⚠ Installation durch den Benutzer abgebrochen.")
            self.finished_signal.emit(False, -1, True)
        except Exception as exc:
            self.log_signal.emit(f"\n✖ Fehler bei der Installation: {exc}")
            self.finished_signal.emit(False, -1, False)


class ToolInstallDialog(QDialog):
    """Dialog to install a missing CLI tool or open its official download page."""

    tool_installed = Signal(str)

    def __init__(self, tool_id: str, parent=None):
        super().__init__(parent)
        self.tool_id = tool_id
        self.tool_info = get_tool_info(tool_id)
        self.methods: list[InstallMethod] = get_available_install_methods(tool_id)
        self.worker: ToolInstallWorker | None = None
        self.installed = False

        self.setWindowTitle(f"Werkzeug installieren: {self.tool_info.display_name}")
        self.resize(680, 480)
        self.setMinimumSize(560, 400)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)

        # F11 Fullscreen support (adheres to GUI rules)
        self.fullscreen_shortcut = QShortcut(QKeySequence(Qt.Key_F11), self)
        self.fullscreen_shortcut.activated.connect(self.toggle_fullscreen)

        self._init_ui()
        self._on_method_changed()

    def toggle_fullscreen(self):
        """Toggles fullscreen and windowed mode (F11)."""
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F11:
            self.toggle_fullscreen()
            event.accept()
        else:
            super().keyPressEvent(event)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Header card
        header_card = QWidget()
        header_card.setStyleSheet(
            "background: #24283b; border: 1px solid #414868; border-radius: 6px; padding: 10px;"
        )
        header_layout = QVBoxLayout(header_card)
        header_layout.setSpacing(4)

        title_lbl = QLabel(f"🔧 {self.tool_info.display_name} ({self.tool_info.tool_id})")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #7aa2f7;")
        desc_lbl = QLabel(self.tool_info.description)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet("color: #c0caf5;")

        self.status_label = QLabel(
            f"✖ '{self.tool_info.tool_id}' wurde aktuell nicht im System-PATH gefunden."
        )
        self.status_label.setStyleSheet("color: #f7768e; font-weight: 600;")
        self.status_label.setWordWrap(True)

        header_layout.addWidget(title_lbl)
        header_layout.addWidget(desc_lbl)
        header_layout.addWidget(self.status_label)
        layout.addWidget(header_card)

        # Installation method box
        method_group = QGroupBox("Installationsmethode")
        method_layout = QVBoxLayout(method_group)
        method_layout.setSpacing(8)

        self.method_combo = QComboBox()
        for method in self.methods:
            self.method_combo.addItem(method.label, method)
        self.method_combo.currentIndexChanged.connect(self._on_method_changed)
        method_layout.addWidget(self.method_combo)

        cmd_lbl = QLabel("Auszuführender Befehl:")
        cmd_lbl.setObjectName("formLabel")
        method_layout.addWidget(cmd_lbl)

        self.command_preview = QLineEdit()
        self.command_preview.setReadOnly(True)
        method_layout.addWidget(self.command_preview)

        self.no_method_label = QLabel(
            "Kein unterstützter Paketmanager (z. B. winget, Scoop, Chocolatey, Homebrew, APT) gefunden. "
            "Bitte nutzen Sie die offizielle Download-Seite."
        )
        self.no_method_label.setWordWrap(True)
        self.no_method_label.setStyleSheet("color: #ff9e64;")
        self.no_method_label.setVisible(not self.methods)
        method_layout.addWidget(self.no_method_label)

        layout.addWidget(method_group)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        # Log output
        log_lbl = QLabel("<b>Installationsprotokoll:</b>")
        layout.addWidget(log_lbl)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("Klicken Sie auf 'Jetzt installieren', um die Installation zu starten...")
        layout.addWidget(self.log_view, 1)

        # Footer buttons
        footer = QHBoxLayout()
        self.install_btn = QPushButton("⬇ Jetzt installieren")
        self.install_btn.setObjectName("primaryButton")
        self.install_btn.setEnabled(bool(self.methods))
        self.install_btn.clicked.connect(self._start_install)
        footer.addWidget(self.install_btn)

        self.cancel_btn = QPushButton("✖ Abbrechen")
        self.cancel_btn.setObjectName("cancelButton")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_install)
        footer.addWidget(self.cancel_btn)

        self.download_btn = QPushButton("🌐 Download-Seite öffnen")
        self.download_btn.setObjectName("toolButton")
        self.download_btn.clicked.connect(self._open_download_page)
        footer.addWidget(self.download_btn)

        footer.addStretch()

        self.close_btn = QPushButton("Schließen")
        self.close_btn.clicked.connect(self.accept)
        footer.addWidget(self.close_btn)

        layout.addLayout(footer)

    def _on_method_changed(self):
        method = self.method_combo.currentData()
        if isinstance(method, InstallMethod):
            self.command_preview.setText(format_command(method.command))
            self.command_preview.setVisible(True)
        else:
            self.command_preview.clear()
            self.command_preview.setVisible(False)

    def _open_download_page(self):
        QDesktopServices.openUrl(QUrl(self.tool_info.download_url))

    def _start_install(self):
        method = self.method_combo.currentData()
        if not isinstance(method, InstallMethod):
            return

        self.install_btn.setEnabled(False)
        self.method_combo.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("✖ Abbrechen")
        self.progress_bar.setVisible(True)
        self.status_label.setText(f"⏳ Installiere {self.tool_info.display_name} über {method.label}...")
        self.status_label.setStyleSheet("color: #7aa2f7; font-weight: 600;")

        self.log_view.clear()
        self.log_view.append(f"$ {format_command(method.command)}\n")

        self.worker = ToolInstallWorker(method.command, parent=self)
        self.worker.log_signal.connect(self.log_view.append)
        self.worker.finished_signal.connect(self._on_install_finished)
        self.worker.start()

    def _cancel_install(self):
        if self.worker and self.worker.isRunning():
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setText("Breche ab...")
            self.log_view.append("⏳ Abbruch angefordert...")
            self.worker.cancel()

    def _on_install_finished(self, ok: bool, returncode: int, was_cancelled: bool):
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.method_combo.setEnabled(True)
        self.install_btn.setEnabled(bool(self.methods))

        refresh_process_path()
        now_available = bool(shutil.which(self.tool_id))

        if was_cancelled:
            self.status_label.setText("⚠ Installation wurde abgebrochen.")
            self.status_label.setStyleSheet("color: #e0af68; font-weight: 600;")
            return

        if ok or now_available:
            self.installed = True
            self.tool_installed.emit(self.tool_id)
            if now_available:
                self.status_label.setText("✔ Erfolgreich installiert und im PATH erkannt!")
                self.status_label.setStyleSheet("color: #9ece6a; font-weight: 600;")
                self.log_view.append(
                    f"\n✔ '{self.tool_info.display_name}' wurde installiert und im PATH erkannt."
                )
            else:
                self.status_label.setText(
                    "✔ Installation abgeschlossen – eventuell ist ein Neustart der App nötig, damit der neue PATH greift."
                )
                self.status_label.setStyleSheet("color: #e0af68; font-weight: 600;")
                self.log_view.append(
                    "\n✔ Installation beendet. Falls das Werkzeug noch nicht erkannt wird, starten Sie die App neu."
                )
        else:
            self.status_label.setText(f"✖ Installation fehlgeschlagen (Exit-Code {returncode}).")
            self.status_label.setStyleSheet("color: #f7768e; font-weight: 600;")
            self.log_view.append(f"\n✖ Vorgang mit Exit-Code {returncode} fehlgeschlagen.")

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(2000)
        super().closeEvent(event)
