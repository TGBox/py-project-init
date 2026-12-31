import ctypes
import html
import json
import os
import re
import sys
import shutil
from pathlib import Path
from urllib.parse import urlsplit
from PySide6.QtCore import QThread, Signal, QSettings, QByteArray, QUrl, Qt, QEvent
from PySide6.QtGui import QAction, QKeySequence, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QComboBox, QCheckBox, QPushButton, QTextEdit,
    QFileDialog, QLabel, QGroupBox, QMessageBox, QScrollArea,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QTabWidget, QSplitter, QFrame, QRadioButton, QButtonGroup,
    QSizePolicy, QDialog
)
from py_project_init.core.generator import TemplateManager
from py_project_init.core.icon_utils import (
    ICON_FILE_DIALOG_FILTER,
    load_best_qimage,
    validate_icon_path,
)
from py_project_init.core.launcher import (
    POST_CREATE_TARGETS,
    POST_CREATE_TARGETS_BY_ID,
    LaunchResult,
    launch_project,
)
from py_project_init.core.tool_installer import get_tool_info, refresh_process_path
from py_project_init.core.github import (
    GitHubClient,
    GitHubError,
    load_token as load_github_token,
    save_token as save_github_token,
    delete_token as delete_github_token,
)
from py_project_init.core.gitlab import (
    GitLabClient,
    GitLabError,
    load_token as load_gitlab_token,
    save_token as save_gitlab_token,
    delete_token as delete_gitlab_token,
)
from py_project_init.ui.styles import DARK_THEME
from py_project_init.ui.dialogs import (
    PreviewDialog,
    RetrofitDialog,
    CreateTemplateDialog,
    AiAdvisorDialog,
    ToolInstallDialog,
)
from py_project_init.ui.pyico_dialog import PyIcoDialog

CHECKED_TOOLS = ["git", "uv", "cargo", "npm", "go", "dotnet", "cmake", "java", "adb", "godot"]
_VALID_NAME = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]*$")
APP_USER_MODEL_ID = "DaniBani.ProjectScaffolder"
APP_ICON_FILENAME = "ProjectScaffolder.ico"

PROFILES = {"privat": "Privat", "arbeit": "Arbeit"}
DEFAULT_PROFILE = "privat"
# Settings that differ per profile; everything else (window, scripts, badges, ...) is shared
PROFILE_KEYS = (
    "last_path", "author_name", "author_email", "license", "default_branch",
    "gitlab_enabled", "gitlab_url", "gitlab_namespace", "gitlab_visibility",
    "gitlab_work_branch", "gitlab_create_mr", "gitlab_use_ssh", "gitlab_save_token",
    "github_enabled", "github_url", "github_owner", "github_visibility",
    "github_work_branch", "github_create_pr", "github_use_ssh", "github_save_token",
)


def _server_origin(url: str) -> str:
    """Returns scheme://host[:port] of a server URL, used to tie a token to exactly one server."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
    host = parsed.netloc.rpartition("@")[2].lower()
    if host in ("www.github.com", "api.github.com"):
        host = "github.com"
    return f"{parsed.scheme.lower()}://{host}"


def get_base_dir() -> Path:
    """Returns the application base directory for both source and frozen runs."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent.parent


def get_user_templates_dir() -> Path | None:
    """Returns the permanent folder for own templates in the EXE, or None when run from source.

    The bundled templates folder of a one-file EXE is a temporary directory that is deleted on exit.
    """
    if not getattr(sys, "frozen", False):
        return None
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / ".config"
    return root / "ProjectScaffolder" / "templates"


def get_app_icon_path() -> Path | None:
    """Returns the path to the application icon if it exists."""
    icon_path = get_base_dir() / "assets" / APP_ICON_FILENAME
    return icon_path if icon_path.is_file() else None


def load_app_icon() -> QIcon:
    """Loads the application icon. Call only after QApplication exists."""
    icon_path = get_app_icon_path()
    return QIcon(str(icon_path)) if icon_path is not None else QIcon()


def configure_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> None:
    """Sets an explicit Windows AppUserModelID before creating QApplication."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        pass


def launch_gui(argv: list[str] | None = None) -> int:
    """Configures process identity, loads the app icon, and starts the Qt event loop."""
    configure_windows_app_id()
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app_icon = load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    window = MainWindow()
    window.show()
    window.ask_initial_profile()
    return app.exec()


class _NoWheelComboBox(QComboBox):
    """Combo box that ignores the mouse wheel, so scrolling the page never changes the value."""

    def wheelEvent(self, event):
        event.ignore()


class _ClickableWrapLabel(QLabel):
    """Word-wrapping label that toggles its linked checkbox when clicked."""

    def __init__(self, text: str, checkbox: QCheckBox, parent: QWidget | None = None):
        super().__init__(text, parent)
        self._checkbox = checkbox
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._checkbox.isEnabled():
            self._checkbox.toggle()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _LinkedCheckBox(QCheckBox):
    """Indicator-only checkbox that syncs its enabled state to linked labels."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._linked_labels: list[QLabel] = []
        self.setObjectName("indicatorOnly")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def link_label(self, label: QLabel) -> None:
        self._linked_labels.append(label)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            enabled = self.isEnabled()
            for lbl in self._linked_labels:
                lbl.setEnabled(enabled)


def _add_wrapping_checkbox(
    parent_layout: QVBoxLayout,
    text: str,
    *,
    description: str = "",
    checked: bool = False,
    tooltip: str = "",
    bold_title: bool = False,
) -> QCheckBox:
    """Adds a checkbox whose text wraps cleanly across multiple lines inside narrow layouts."""
    row = QWidget()
    row.setObjectName("checkboxRow")
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(0, 0, 0, 0)
    row_layout.setSpacing(8)

    cb = _LinkedCheckBox()
    cb.setAccessibleName(text)
    cb.setChecked(checked)
    row_layout.addWidget(cb, 0, Qt.AlignTop)

    text_col = QVBoxLayout()
    text_col.setContentsMargins(0, 0, 0, 0)
    text_col.setSpacing(2)

    title_lbl = _ClickableWrapLabel(text, cb)
    if bold_title:
        title_lbl.setStyleSheet("font-weight: 600;")
    cb.link_label(title_lbl)
    text_col.addWidget(title_lbl)

    if description:
        desc_lbl = _ClickableWrapLabel(description, cb)
        desc_lbl.setObjectName("mutedLabel")
        cb.link_label(desc_lbl)
        text_col.addWidget(desc_lbl)

    if tooltip:
        cb.setToolTip(tooltip)
        title_lbl.setToolTip(tooltip)
        row.setToolTip(tooltip)

    row_layout.addLayout(text_col, 1)
    parent_layout.addWidget(row)
    return cb


class GenerateWorker(QThread):
    log_signal = Signal(str)
    # ok, target_dir_str, was_cancelled, problems
    finished_signal = Signal(bool, str, bool, list)

    def __init__(self, generator: TemplateManager, target_dir: Path, template_id: str, context: dict):
        super().__init__()
        self.generator = generator
        self.target_dir = target_dir
        self.template_id = template_id
        self.context = context
        self._cancelled = False

    def cancel(self):
        """Requests cancellation of running generation."""
        self._cancelled = True
        self.requestInterruption()

    def run(self):
        try:
            problems = self.generator.generate(
                self.target_dir,
                self.template_id,
                self.context,
                log_callback=self.log_signal.emit,
                is_cancelled=lambda: self._cancelled or self.isInterruptionRequested()
            )
            self.finished_signal.emit(True, str(self.target_dir), False, problems or [])
        except InterruptedError:
            self.log_signal.emit("\n⚠ Vorgang wurde durch den Benutzer abgebrochen.")
            self.finished_signal.emit(False, "", True, [])
        except Exception as e:
            self.log_signal.emit(f"\nFehler: {str(e)}")
            self.finished_signal.emit(False, "", False, [])


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.setWindowTitle("Project Scaffolder - Projekt-Initialisierung")
        self.resize(1080, 800)
        self.setMinimumSize(880, 620)

        # Persistent settings
        self.settings = settings if settings is not None else QSettings("DaniBani", "PyProjectInit")

        # Template initialization
        base_dir = get_base_dir()
        self.default_templates_dir = base_dir / "templates"

        app_icon = load_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
            app_instance = QApplication.instance()
            if app_instance is not None and app_instance.windowIcon().isNull():
                app_instance.setWindowIcon(app_icon)

        # Load any custom templates directories from settings
        custom_dirs = [Path(p) for p in self.settings.value("custom_templates_dirs", []) if Path(p).is_dir()]
        self.template_manager = self._create_template_manager(custom_dirs)
        self.generator = self.template_manager

        self.tool_statuses: dict[str, bool] = {}
        self.tool_badges: dict[str, QWidget] = {}
        self.option_checkboxes: dict[str, QCheckBox] = {}
        self.option_selects: dict[str, QComboBox] = {}
        self.option_texts: dict[str, QLineEdit] = {}
        self.hook_checkboxes: dict[str, QCheckBox] = {}
        self.agent_rule_checkboxes: dict[str, QCheckBox] = {}
        self.agent_skill_checkboxes: dict[str, QCheckBox] = {}
        # Server (origin) that the token currently in each field belongs to
        self._gitlab_token_origin: str = ""
        self._github_token_origin: str = ""
        self._last_target_dir: str = ""
        self._last_project_context: dict[str, str] = {}
        self._current_template_id: str = ""
        self.worker: GenerateWorker | None = None

        self._init_menu()
        self._init_ui()
        self._apply_theme()
        self._load_saved_settings()
        self._refresh_tool_status()
        self._populate_templates()
        self._populate_git_hooks()
        self._refresh_agent_configs()
        self._refresh_script_preset_buttons()
        self._update_summary()

    def _create_template_manager(self, custom_dirs: list[Path] | None = None) -> TemplateManager:
        """Creates the template manager including the permanent folder for own templates (EXE only)."""
        user_dir = get_user_templates_dir()
        dirs = ([user_dir] if user_dir else []) + list(custom_dirs or [])
        return TemplateManager(self.default_templates_dir, custom_dirs=dirs, user_templates_dir=user_dir)

    def _apply_theme(self):
        """Applies the modern dark stylesheet to the main window."""
        self.setStyleSheet(DARK_THEME)

    # ── Menüleiste & Aktionen ───────────────────────────────────────────────

    def _init_menu(self):
        menubar = self.menuBar()

        # Datei Menü
        file_menu = menubar.addMenu("Datei")

        self.new_project_action = QAction("Neues Projekt", self)
        self.new_project_action.setShortcut(QKeySequence("Ctrl+N"))
        self.new_project_action.setStatusTip(
            "Setzt alle projektspezifischen Eingabefelder für ein neues Projekt zurück"
        )
        self.new_project_action.triggered.connect(self.reset_for_new_project)
        file_menu.addAction(self.new_project_action)

        open_target_action = QAction("Zielordner wählen...", self)
        open_target_action.setShortcut(QKeySequence("Ctrl+O"))
        open_target_action.triggered.connect(self._select_path)
        file_menu.addAction(open_target_action)

        file_menu.addSeparator()

        exit_action = QAction("Beenden", self)
        exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # Vorlagen Menü
        template_menu = menubar.addMenu("Vorlagen")

        reload_action = QAction("Vorlagen neu laden", self)
        reload_action.setShortcut(QKeySequence("Ctrl+R"))
        reload_action.triggered.connect(self._reload_templates)
        template_menu.addAction(reload_action)

        open_tpl_folder_action = QAction("Standard-Vorlagenordner im Explorer öffnen", self)
        open_tpl_folder_action.triggered.connect(self._open_templates_dir)
        template_menu.addAction(open_tpl_folder_action)

        open_hooks_folder_action = QAction("Git-Hooks-Ordner im Explorer öffnen", self)
        open_hooks_folder_action.triggered.connect(self._open_hooks_dir)
        template_menu.addAction(open_hooks_folder_action)

        open_agents_folder_action = QAction("Agenten-Asset-Ordner im Explorer öffnen", self)
        open_agents_folder_action.triggered.connect(self._open_agents_dir)
        template_menu.addAction(open_agents_folder_action)

        add_custom_tpl_action = QAction("Benutzerdefinierten Vorlagen-Ordner hinzufügen...", self)
        add_custom_tpl_action.triggered.connect(self._add_custom_templates_dir)
        template_menu.addAction(add_custom_tpl_action)

        reset_custom_tpl_action = QAction("Zusätzliche Vorlagen-Ordner zurücksetzen", self)
        reset_custom_tpl_action.triggered.connect(self._reset_custom_templates_dirs)
        template_menu.addAction(reset_custom_tpl_action)

        template_menu.addSeparator()

        create_tpl_action = QAction("Neue Vorlage aus bestehendem Projekt erstellen...", self)
        create_tpl_action.triggered.connect(self._show_create_template_dialog)
        template_menu.addAction(create_tpl_action)

        # Werkzeuge Menü
        tools_menu = menubar.addMenu("Werkzeuge")

        retrofit_action = QAction("Bestehendes Projekt nachrüsten (Hooks & Agent-Configs)...", self)
        retrofit_action.triggered.connect(self._show_retrofit_dialog)
        tools_menu.addAction(retrofit_action)

        preview_action = QAction("Live-Vorschau generieren...", self)
        preview_action.setShortcut(QKeySequence("Ctrl+P"))
        preview_action.triggered.connect(self._show_preview)
        tools_menu.addAction(preview_action)

        self.pyico_action = QAction("🎨 Icon-Generator (pyIco)...", self)
        self.pyico_action.setStatusTip(
            "Integrierten pyIco Icon-Generator öffnen und ein App-Icon erstellen"
        )
        self.pyico_action.triggered.connect(self._open_pyico_dialog)
        tools_menu.addAction(self.pyico_action)

        tools_menu.addSeparator()

        ai_advisor_action = QAction("✨ KI-Projektberater & Entscheidungshilfe...", self)
        ai_advisor_action.setShortcut(QKeySequence("Ctrl+Shift+A"))
        ai_advisor_action.setStatusTip("KI-Assistent zur Empfehlung von Technologie, Sprache, Titel und Projektvorlage")
        ai_advisor_action.triggered.connect(self._open_ai_advisor)
        tools_menu.addAction(ai_advisor_action)

        # Ansicht Menü (Fullscreen & Windowed mode per user rule)
        view_menu = menubar.addMenu("Ansicht")

        self.fullscreen_action = QAction("Vollbildmodus", self)
        self.fullscreen_action.setCheckable(True)
        self.fullscreen_action.setShortcut(QKeySequence("F11"))
        self.fullscreen_action.triggered.connect(self.toggle_fullscreen)
        view_menu.addAction(self.fullscreen_action)

        clear_log_action = QAction("Log leeren", self)
        clear_log_action.setShortcut(QKeySequence("Ctrl+L"))
        clear_log_action.triggered.connect(lambda: self.log_view.clear())
        view_menu.addAction(clear_log_action)

        # Hilfe Menü
        help_menu = menubar.addMenu("Hilfe")
        about_action = QAction("Über PyProjectInit...", self)
        about_action.triggered.connect(self._show_about_dialog)
        help_menu.addAction(about_action)

    def toggle_fullscreen(self):
        """Toggles between fullscreen and normal windowed mode."""
        if self.isFullScreen():
            self.showNormal()
            self.fullscreen_action.setChecked(False)
            self.statusBar().showMessage("Fenstermodus aktiviert", 2500)
        else:
            self.showFullScreen()
            self.fullscreen_action.setChecked(True)
            self.statusBar().showMessage("Vollbildmodus aktiviert (Drücken Sie F11 zum Verlassen)", 2500)

    def _init_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ── 1. Header Toolbar (Titel & Tool-Status Pills) ───────────────────
        header_bar = QWidget()
        header_bar.setObjectName("headerBar")
        header_layout = QHBoxLayout(header_bar)
        header_layout.setContentsMargins(16, 8, 16, 8)
        header_layout.setSpacing(12)

        header_title = QLabel("🚀 Project Scaffolder")
        header_title.setStyleSheet("font-size: 15px; font-weight: bold; color: #7aa2f7;")
        header_sub = QLabel("Jinja2 • UV • Git-Hooks • Coding-Agents")
        header_sub.setStyleSheet("font-size: 11px; color: #565f89; margin-left: 4px;")

        title_box = QHBoxLayout()
        title_box.addWidget(header_title)
        title_box.addWidget(header_sub)
        header_layout.addLayout(title_box)
        header_layout.addStretch()

        # Tools status row inside header
        self.tools_layout = QHBoxLayout()
        self.tools_layout.setSpacing(6)
        refresh_tools_btn = QPushButton("🔄 Neu prüfen")
        refresh_tools_btn.setObjectName("toolButton")
        refresh_tools_btn.clicked.connect(lambda: self._refresh_tool_status(refresh_path=True))
        self.tools_layout.addWidget(refresh_tools_btn)
        self.tools_layout.addStretch()
        header_layout.addLayout(self.tools_layout)

        root_layout.addWidget(header_bar)

        # ── 2. Haupt-Splitter (Links: Konfiguration, Rechts: Inspektor & Aktionen) ──
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        # =====================================================================
        # LINKE SPALTE: Tabbed Configuration
        # =====================================================================
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        # ── TAB 1: 🚀 Projekt & Vorlage ──
        tab1_scroll = QScrollArea()
        tab1_scroll.setWidgetResizable(True)
        tab1_scroll.setFrameShape(QScrollArea.NoFrame)
        tab1_container = QWidget()
        tab1_scroll.setWidget(tab1_container)
        tab1_layout = QVBoxLayout(tab1_container)
        tab1_layout.setContentsMargins(14, 14, 14, 14)
        tab1_layout.setSpacing(14)

        # Stammdaten Box
        meta_group = QGroupBox("Projekt-Stammdaten")
        meta_layout = QVBoxLayout(meta_group)

        profile_row = QHBoxLayout()
        lbl_profile = QLabel("Profil:")
        lbl_profile.setObjectName("formLabel")
        self.profile_combo = _NoWheelComboBox()
        self.profile_combo.setAccessibleName("Profil")
        self.profile_combo.setToolTip(
            "Jedes Profil hat eigene Angaben für Autor, E-Mail, Zielordner, Lizenz, Git-Server und Tokens."
        )
        for profile_id, profile_label in PROFILES.items():
            self.profile_combo.addItem(profile_label, profile_id)
        self.profile_combo.setCurrentIndex(self.profile_combo.findData(self._active_profile()))
        self.profile_combo.activated.connect(self._on_profile_activated)
        profile_row.addWidget(lbl_profile)
        profile_row.addWidget(self.profile_combo, 1)
        meta_layout.addLayout(profile_row)

        lbl_name = QLabel("Projektname:")
        lbl_name.setObjectName("formLabel")
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("z. B. my-super-service (Buchstaben, Ziffern, - und _)")
        self.name_input.textChanged.connect(self._validate_name)
        self.name_error_label = QLabel()
        self.name_error_label.setStyleSheet("color: #f7768e; font-size: 11px; margin-top: 2px;")
        self.name_error_label.setVisible(False)

        lbl_desc = QLabel("Beschreibung:")
        lbl_desc.setObjectName("formLabel")
        self.desc_input = QLineEdit()
        self.desc_input.setPlaceholderText("Kurze Beschreibung des Projekts")

        lbl_path = QLabel("Speicherort (Basisordner):")
        lbl_path.setObjectName("formLabel")
        path_layout = QHBoxLayout()
        self.path_input = QLineEdit()
        self.path_input.setPlaceholderText("Verzeichnis, in dem der neue Projektordner angelegt wird...")
        self.path_input.textChanged.connect(self._save_path_setting)
        self.path_input.textChanged.connect(lambda _: self._update_summary())
        browse_btn = QPushButton("Zielordner wählen...")
        browse_btn.clicked.connect(self._select_path)
        path_layout.addWidget(self.path_input)
        path_layout.addWidget(browse_btn)

        meta_layout.addWidget(lbl_name)
        meta_layout.addWidget(self.name_input)
        meta_layout.addWidget(self.name_error_label)
        meta_layout.addWidget(lbl_desc)
        meta_layout.addWidget(self.desc_input)
        meta_layout.addWidget(lbl_path)
        meta_layout.addLayout(path_layout)

        lbl_icon = QLabel("App-Icon (optional):")
        lbl_icon.setObjectName("formLabel")
        icon_layout = QHBoxLayout()
        icon_layout.setSpacing(6)

        self.icon_preview_label = QLabel("🖼️")
        self.icon_preview_label.setFixedSize(32, 32)
        self.icon_preview_label.setAlignment(Qt.AlignCenter)
        self.icon_preview_label.setStyleSheet(
            "background-color: #1a1b26; border: 1px solid #3b4261; border-radius: 6px; font-size: 16px;"
        )
        self.icon_preview_label.setToolTip("Vorschau des ausgewählten App-Icons")

        self.icon_path_input = QLineEdit()
        self.icon_path_input.setPlaceholderText(
            "Optional: .ico, .png, .svg, ... (wird im Build als App-Icon genutzt)"
        )
        self.icon_path_input.setToolTip(
            "Optionales App-Icon für das neue Projekt.\n"
            "Wird beim Erstellen automatisch in das passende Format konvertiert "
            "und im Build-Schritt (z. B. PyInstaller, .NET, Rust, Godot, Android, Web) eingebunden."
        )
        self.icon_path_input.textChanged.connect(self._on_icon_path_changed)

        self.icon_browse_btn = QPushButton("Icon wählen...")
        self.icon_browse_btn.clicked.connect(self._select_app_icon)

        self.icon_pyico_btn = QPushButton("🎨 pyIco")
        self.icon_pyico_btn.setToolTip(
            "Integrierten pyIco Icon-Generator öffnen, um ein .ico-Icon zu erstellen "
            "und direkt als App-Icon zu übernehmen"
        )
        self.icon_pyico_btn.clicked.connect(self._open_pyico_dialog)

        self.icon_clear_btn = QPushButton("✖")
        self.icon_clear_btn.setObjectName("toolButton")
        self.icon_clear_btn.setFixedWidth(32)
        self.icon_clear_btn.setToolTip("App-Icon entfernen")
        self.icon_clear_btn.setEnabled(False)
        self.icon_clear_btn.clicked.connect(self._clear_app_icon)

        icon_layout.addWidget(self.icon_preview_label)
        icon_layout.addWidget(self.icon_path_input, 1)
        icon_layout.addWidget(self.icon_browse_btn)
        icon_layout.addWidget(self.icon_pyico_btn)
        icon_layout.addWidget(self.icon_clear_btn)

        self.icon_error_label = QLabel()
        self.icon_error_label.setStyleSheet("color: #f7768e; font-size: 11px; margin-top: 2px;")
        self.icon_error_label.setWordWrap(True)
        self.icon_error_label.setVisible(False)

        meta_layout.addWidget(lbl_icon)
        meta_layout.addLayout(icon_layout)
        meta_layout.addWidget(self.icon_error_label)
        tab1_layout.addWidget(meta_group)

        # Vorlage & Optionen Box
        tpl_group = QGroupBox("Projekt-Vorlage & Optionen")
        tpl_layout = QVBoxLayout(tpl_group)

        lbl_tpl = QLabel("Vorlage auswählen:")
        lbl_tpl.setObjectName("formLabel")

        tpl_actions_layout = QHBoxLayout()
        tpl_actions_layout.setSpacing(6)

        reload_tpl_btn = QPushButton("🔄 Neu laden")
        reload_tpl_btn.setObjectName("toolButton")
        reload_tpl_btn.clicked.connect(self._reload_templates)
        tpl_actions_layout.addWidget(reload_tpl_btn)

        open_tpl_btn = QPushButton("📁 Vorlagen-Ordner")
        open_tpl_btn.setObjectName("toolButton")
        open_tpl_btn.clicked.connect(self._open_templates_dir)
        tpl_actions_layout.addWidget(open_tpl_btn)

        self.ai_advisor_btn = QPushButton("✨ KI-Entscheidungshilfe...")
        self.ai_advisor_btn.setObjectName("toolButton")
        self.ai_advisor_btn.setToolTip("Unterstützung durch KI-Modelle bei Sprach-, Vorlagen- und Projektwahl (Ctrl+Shift+A)")
        self.ai_advisor_btn.clicked.connect(self._open_ai_advisor)
        tpl_actions_layout.addWidget(self.ai_advisor_btn)
        tpl_actions_layout.addStretch()

        self.template_combo = QComboBox()
        self.template_combo.currentIndexChanged.connect(self._on_template_changed)

        self.template_desc_label = QLabel()
        self.template_desc_label.setObjectName("mutedLabel")
        self.template_desc_label.setWordWrap(True)

        self.options_box = QGroupBox("Vorlagenspezifische Zusatzoptionen")
        self.options_layout = QVBoxLayout(self.options_box)

        tpl_layout.addWidget(lbl_tpl)
        tpl_layout.addLayout(tpl_actions_layout)
        tpl_layout.addWidget(self.template_combo)
        tpl_layout.addWidget(self.template_desc_label)
        tpl_layout.addWidget(self.options_box)
        tab1_layout.addWidget(tpl_group)
        tab1_layout.addStretch()

        self.tabs.addTab(tab1_scroll, "🚀 Projekt & Vorlage")

        # ── TAB 2: 🛡️ Git-Hooks & Agenten ──
        tab2_scroll = QScrollArea()
        tab2_scroll.setWidgetResizable(True)
        tab2_scroll.setFrameShape(QScrollArea.NoFrame)
        tab2_container = QWidget()
        tab2_scroll.setWidget(tab2_container)
        tab2_layout = QVBoxLayout(tab2_container)
        tab2_layout.setContentsMargins(14, 14, 14, 14)
        tab2_layout.setSpacing(14)

        # ── Git-Remote Box (GitLab / GitHub) ──
        self.remote_box = QGroupBox("Git-Remote-Anbindung (optional)")
        remote_layout = QVBoxLayout(self.remote_box)

        # Provider-Auswahl
        provider_row = QHBoxLayout()
        provider_lbl = QLabel("Remote-Plattform:")
        provider_lbl.setMinimumWidth(130)
        provider_lbl.setStyleSheet("font-weight: 600; color: #7aa2f7;")
        provider_row.addWidget(provider_lbl)

        self.remote_none_rb = QRadioButton("Keine")
        self.remote_none_rb.setChecked(True)
        self.remote_gitlab_rb = QRadioButton("🦊 GitLab")
        self.remote_github_rb = QRadioButton("🐙 GitHub")

        self.remote_provider_group = QButtonGroup(self)
        self.remote_provider_group.addButton(self.remote_none_rb, 0)
        self.remote_provider_group.addButton(self.remote_gitlab_rb, 1)
        self.remote_provider_group.addButton(self.remote_github_rb, 2)

        provider_row.addWidget(self.remote_none_rb)
        provider_row.addWidget(self.remote_gitlab_rb)
        provider_row.addWidget(self.remote_github_rb)
        provider_row.addStretch()
        remote_layout.addLayout(provider_row)

        # Gemeinsamer Default-Branch
        def_branch_row = QHBoxLayout()
        def_branch_lbl = QLabel("Default-Branch:")
        def_branch_lbl.setMinimumWidth(130)
        def_branch_row.addWidget(def_branch_lbl)
        self.default_branch_input = QLineEdit("main")
        self.default_branch_input.setToolTip("Default-Branch des Projekts (wird auch ohne Remote für 'git init -b' verwendet).")
        def_branch_row.addWidget(self.default_branch_input, 1)
        remote_layout.addLayout(def_branch_row)

        # ── GitLab Container ──
        self.gitlab_container = QWidget()
        gl_form = QVBoxLayout(self.gitlab_container)
        gl_form.setContentsMargins(0, 6, 0, 0)

        def _gl_row(label: str, widget: QWidget) -> QHBoxLayout:
            row = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setMinimumWidth(130)
            row.addWidget(lbl)
            row.addWidget(widget, 1)
            gl_form.addLayout(row)
            return row

        self.gitlab_url_input = QLineEdit()
        self.gitlab_url_input.setPlaceholderText("https://gitlab.example.com")
        _gl_row("GitLab-URL:", self.gitlab_url_input)

        self.gitlab_namespace_input = QLineEdit()
        self.gitlab_namespace_input.setPlaceholderText("z. B. development (leer = persönlicher Namespace)")
        _gl_row("Gruppe/Namespace:", self.gitlab_namespace_input)

        self.gitlab_token_input = QLineEdit()
        self.gitlab_token_input.setEchoMode(QLineEdit.Password)
        self.gitlab_token_input.setPlaceholderText("Personal Access Token mit Scope 'api'")
        gl_token_row = _gl_row("Access Token:", self.gitlab_token_input)
        self.gitlab_test_btn = QPushButton("Verbindung testen")
        self.gitlab_test_btn.setObjectName("toolButton")
        self.gitlab_test_btn.clicked.connect(self._test_gitlab_connection)
        gl_token_row.addWidget(self.gitlab_test_btn)

        self.gitlab_save_token_cb = _add_wrapping_checkbox(
            gl_form,
            "Token sicher im Windows-Anmeldeinformationsspeicher merken",
            checked=True,
        )

        self.gitlab_visibility_combo = QComboBox()
        for label, value in [("Privat", "private"), ("Intern", "internal"), ("Öffentlich", "public")]:
            self.gitlab_visibility_combo.addItem(label, value)
        _gl_row("Sichtbarkeit:", self.gitlab_visibility_combo)

        self.gitlab_work_branch_input = QLineEdit("develop")
        self.gitlab_work_branch_input.setToolTip("Auf diesen Branch wird der initiale Commit gepusht (der Default-Branch ist geschützt).")
        _gl_row("Arbeits-Branch:", self.gitlab_work_branch_input)

        self.gitlab_mr_cb = _add_wrapping_checkbox(
            gl_form,
            "Merge Request Arbeits-Branch → Default-Branch automatisch anlegen",
            checked=True,
        )

        self.gitlab_ssh_cb = _add_wrapping_checkbox(
            gl_form,
            "SSH- statt HTTPS-URL für Git-Remote verwenden",
            checked=False,
        )

        self.gitlab_url_input.editingFinished.connect(self._load_gitlab_token)
        self.gitlab_token_input.textChanged.connect(self._bind_gitlab_token)
        remote_layout.addWidget(self.gitlab_container)

        # ── GitHub Container ──
        self.github_container = QWidget()
        gh_form = QVBoxLayout(self.github_container)
        gh_form.setContentsMargins(0, 6, 0, 0)

        def _gh_row(label: str, widget: QWidget) -> QHBoxLayout:
            row = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setMinimumWidth(130)
            row.addWidget(lbl)
            row.addWidget(widget, 1)
            gh_form.addLayout(row)
            return row

        self.github_url_input = QLineEdit("https://github.com")
        self.github_url_input.setPlaceholderText("https://github.com (oder GitHub Enterprise URL)")
        _gh_row("GitHub-Instanz:", self.github_url_input)

        self.github_owner_input = QLineEdit()
        self.github_owner_input.setPlaceholderText("z. B. my-org (leer = persönlicher Account)")
        _gh_row("Owner / Org:", self.github_owner_input)

        self.github_token_input = QLineEdit()
        self.github_token_input.setEchoMode(QLineEdit.Password)
        self.github_token_input.setPlaceholderText(
            "Classic PAT ('repo') oder Fine-Grained PAT ('Administration', 'Contents', 'Pull requests')"
        )
        self.github_token_input.setToolTip(
            "Benötigte Berechtigungen:\n"
            "• Classic PAT: Scope 'repo'\n"
            "• Fine-Grained PAT (Repository access: 'All repositories'):\n"
            "  - Administration: Read and write (Repository anlegen)\n"
            "  - Contents: Read-only oder Read and write (Branches/Refs für Pull Requests lesen)\n"
            "  - Pull requests: Read and write (Pull Request erstellen)"
        )
        gh_token_row = _gh_row("Access Token:", self.github_token_input)
        self.github_test_btn = QPushButton("Verbindung testen")
        self.github_test_btn.setObjectName("toolButton")
        self.github_test_btn.clicked.connect(self._test_github_connection)
        gh_token_row.addWidget(self.github_test_btn)

        self.github_save_token_cb = _add_wrapping_checkbox(
            gh_form,
            "Token sicher im Windows-Anmeldeinformationsspeicher merken",
            checked=True,
        )

        self.github_visibility_combo = QComboBox()
        for label, value in [("Privat", "private"), ("Öffentlich", "public"), ("Intern", "internal")]:
            self.github_visibility_combo.addItem(label, value)
        _gh_row("Sichtbarkeit:", self.github_visibility_combo)

        self.github_work_branch_input = QLineEdit("develop")
        self.github_work_branch_input.setToolTip("Auf diesen Branch wird der initiale Commit gepusht (der Default-Branch bleibt geschützt).")
        _gh_row("Arbeits-Branch:", self.github_work_branch_input)

        self.github_pr_cb = _add_wrapping_checkbox(
            gh_form,
            "Pull Request Arbeits-Branch → Default-Branch automatisch anlegen",
            checked=True,
        )

        self.github_ssh_cb = _add_wrapping_checkbox(
            gh_form,
            "SSH- statt HTTPS-URL für Git-Remote verwenden",
            checked=False,
        )

        self.github_url_input.editingFinished.connect(self._load_github_token)
        self.github_token_input.textChanged.connect(self._bind_github_token)
        remote_layout.addWidget(self.github_container)

        # Initial Container-Sichtbarkeit
        self.gitlab_container.setVisible(False)
        self.github_container.setVisible(False)
        self.remote_none_rb.toggled.connect(self._on_remote_provider_changed)
        self.remote_gitlab_rb.toggled.connect(self._on_remote_provider_changed)
        self.remote_github_rb.toggled.connect(self._on_remote_provider_changed)

        # Aliase für Rückwärtskompatibilität
        self.gitlab_box = self.remote_box
        self.gitlab_enable_cb = self.remote_gitlab_rb

        tab2_layout.addWidget(self.remote_box)

        # Git-Hooks Box
        self.git_hooks_box = QGroupBox("Git-Hooks Integration (.git/hooks/)")
        hooks_box_layout = QVBoxLayout(self.git_hooks_box)

        hooks_top_row = QHBoxLayout()
        self.git_hooks_enable_cb = QCheckBox("Git-Hooks in das Projekt einrichten")
        self.git_hooks_enable_cb.setChecked(True)
        self.git_hooks_enable_cb.setStyleSheet("font-weight: 600; color: #7aa2f7;")
        hooks_top_row.addWidget(self.git_hooks_enable_cb)
        hooks_top_row.addStretch()

        select_all_hooks_btn = QPushButton("Alle an")
        select_all_hooks_btn.setObjectName("toolButton")
        select_all_hooks_btn.clicked.connect(lambda: [cb.setChecked(True) for cb in self.hook_checkboxes.values()])
        deselect_all_hooks_btn = QPushButton("Keine")
        deselect_all_hooks_btn.setObjectName("toolButton")
        deselect_all_hooks_btn.clicked.connect(lambda: [cb.setChecked(False) for cb in self.hook_checkboxes.values()])
        hooks_top_row.addWidget(select_all_hooks_btn)
        hooks_top_row.addWidget(deselect_all_hooks_btn)
        hooks_box_layout.addLayout(hooks_top_row)

        self.git_hooks_container = QWidget()
        self.git_hooks_list_layout = QVBoxLayout(self.git_hooks_container)
        self.git_hooks_list_layout.setContentsMargins(12, 6, 6, 6)
        self.git_hooks_list_layout.setSpacing(8)
        hooks_box_layout.addWidget(self.git_hooks_container)

        self.git_tags_enable_cb = _add_wrapping_checkbox(
            hooks_box_layout,
            "Git-Tags bei Versionserhöhung automatisch erstellen (vX.Y.Z & push.followTags)",
            checked=True,
            tooltip="Erstellt bei SemVer-Bumps automatisch einen annotierten Tag und aktiviert 'push.followTags' für automatisches Mitpushen.",
        )

        self.git_smart_tests_cb = _add_wrapping_checkbox(
            hooks_box_layout,
            "Smarte Testausführung im Pre-Push-Hook (hooks.smarttests)",
            checked=True,
            tooltip=(
                "Führt im Pre-Push-Hook alle Tests aus, wenn Codedateien geändert wurden. "
                "Überspringt das Test-Gate, wenn nur Konfigurations- oder Dokumentationsdateien geändert wurden."
            ),
        )

        # Erweiterte Push-Pipeline- & Automatisierungs-Optionen
        self.git_advanced_hooks_group = QGroupBox("▼ Erweiterte Push-Pipeline- & Automatisierungs-Optionen")
        adv_hooks_layout = QVBoxLayout(self.git_advanced_hooks_group)

        self.git_renew_tag_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "Tag bei Push immer auf HEAD erneuern & mitpushen (hooks.renewtagonpush)",
            tooltip="Prüft vor dem Push, ob neuere Commits seit dem letzten Versions-Tag vorliegen oder HEAD ungetaggt ist. Setzt den Versions-Tag per 'git tag -f' auf HEAD und pusht ihn mit.",
        )

        self.git_custom_test_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "Benutzerdefinierten Testbefehl im Pre-Push verwenden (hooks.testcmd)",
            tooltip="Überschreibt die Standard-Testsuite-Erkennung mit einem individuellen Befehl.",
        )
        self.git_test_cmd_input = QLineEdit()
        self.git_test_cmd_input.setPlaceholderText("z. B. uv run pytest -q oder cargo test")
        self.git_test_cmd_input.setEnabled(False)
        self.git_custom_test_cb.toggled.connect(self.git_test_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.git_test_cmd_input)

        self.git_build_exe_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "Exe-Build vor jedem Push ausführen (hooks.buildexe)",
            tooltip="Baut vor dem Push eine ausführbare Exe-Datei. Schlägt der Build fehl, wird der Push sofort abgebrochen (Fail-Fast).",
        )
        self.git_build_cmd_input = QLineEdit()
        self.git_build_cmd_input.setPlaceholderText("Build-Befehl (leer lassen für automatische Erkennung, z.B. PyInstaller, Cargo, .NET)")
        self.git_build_cmd_input.setEnabled(False)

        self.git_artifact_pattern_input = QLineEdit()
        self.git_artifact_pattern_input.setPlaceholderText("Artefakt-Muster (Standard: dist/*.exe)")
        self.git_artifact_pattern_input.setEnabled(False)

        self.git_build_exe_cb.toggled.connect(self.git_build_cmd_input.setEnabled)
        self.git_build_exe_cb.toggled.connect(self.git_artifact_pattern_input.setEnabled)
        adv_hooks_layout.addWidget(self.git_build_cmd_input)
        adv_hooks_layout.addWidget(self.git_artifact_pattern_input)

        self.git_deploy_artifact_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "Gebautes Artefakt in externes Repository übertragen (hooks.deployartifact)",
            tooltip="Kopiert das erstellte Artefakt in ein externes Repository, committet es mit Versions-Tag und pusht auf den Ziel-Branch.",
        )
        self.git_external_repo_input = QLineEdit()
        self.git_external_repo_input.setPlaceholderText("Externes Git-Repository (z. B. git@github.com:org/releases.git oder lokaler Pfad)")
        self.git_external_repo_input.setEnabled(False)

        ext_repo_row = QHBoxLayout()
        self.git_external_branch_input = QLineEdit()
        self.git_external_branch_input.setPlaceholderText("Ziel-Branch (Standard: main)")
        self.git_external_branch_input.setEnabled(False)

        self.git_external_dir_input = QLineEdit()
        self.git_external_dir_input.setPlaceholderText("Unterordner im externen Repo (Standard: releases)")
        self.git_external_dir_input.setEnabled(False)

        ext_repo_row.addWidget(self.git_external_branch_input)
        ext_repo_row.addWidget(self.git_external_dir_input)

        self.git_deploy_artifact_cb.toggled.connect(self.git_external_repo_input.setEnabled)
        self.git_deploy_artifact_cb.toggled.connect(self.git_external_branch_input.setEnabled)
        self.git_deploy_artifact_cb.toggled.connect(self.git_external_dir_input.setEnabled)
        adv_hooks_layout.addWidget(self.git_external_repo_input)
        adv_hooks_layout.addLayout(ext_repo_row)

        # Markdown-Linter (Standard: aktiv)
        self.git_markdown_lint_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "Markdown-Linter vor Push ausführen (hooks.markdownlint)",
            checked=True,
            tooltip="Validiert vor dem Push alle geänderten oder vorhandenen Markdown-Dateien (*.md) auf Syntax, UTF-8 und defekte Links.",
        )
        self.git_markdown_lint_cmd_input = QLineEdit()
        self.git_markdown_lint_cmd_input.setPlaceholderText("Markdown-Linter-Befehl (leer lassen für Auto-Erkennung / Built-in)")
        self.git_markdown_lint_cmd_input.setEnabled(True)
        self.git_markdown_lint_cb.toggled.connect(self.git_markdown_lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.git_markdown_lint_cmd_input)

        # JSON-Linter (Standard: aktiv)
        self.git_json_lint_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "JSON-Linter vor Push ausführen (hooks.jsonlint)",
            checked=True,
            tooltip="Validiert vor dem Push alle geänderten oder vorhandenen JSON-Dateien (*.json) auf syntaktische Gültigkeit.",
        )
        self.git_json_lint_cmd_input = QLineEdit()
        self.git_json_lint_cmd_input.setPlaceholderText("JSON-Linter-Befehl (leer lassen für Python json.tool / jq)")
        self.git_json_lint_cmd_input.setEnabled(True)
        self.git_json_lint_cb.toggled.connect(self.git_json_lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.git_json_lint_cmd_input)

        # YAML-Linter (Standard: inaktiv)
        self.git_yaml_lint_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "YAML-Linter vor Push ausführen (hooks.yamllint)",
            checked=False,
            tooltip="Validiert vor dem Push alle geänderten oder vorhandenen YAML-Dateien (*.yaml, *.yml) auf syntaktische Korrektheit.",
        )
        self.git_yaml_lint_cmd_input = QLineEdit()
        self.git_yaml_lint_cmd_input.setPlaceholderText("YAML-Linter-Befehl (leer lassen für PyYAML / yamllint)")
        self.git_yaml_lint_cmd_input.setEnabled(False)
        self.git_yaml_lint_cb.toggled.connect(self.git_yaml_lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.git_yaml_lint_cmd_input)

        # Code-Linter Gate (Standard: inaktiv)
        self.git_lint_gate_cb = _add_wrapping_checkbox(
            adv_hooks_layout,
            "Code-Linter Gate vor Push erzwingen (hooks.lintgate)",
            checked=False,
            tooltip="Führt vor dem Push einen Code-Linter (z. B. ruff check, eslint, clippy) aus und bricht bei Fehlern ab.",
        )
        self.git_lint_cmd_input = QLineEdit()
        self.git_lint_cmd_input.setPlaceholderText("z. B. uv run ruff check oder npm run lint (leer lassen für Auto-Erkennung)")
        self.git_lint_cmd_input.setEnabled(False)
        self.git_lint_gate_cb.toggled.connect(self.git_lint_cmd_input.setEnabled)
        adv_hooks_layout.addWidget(self.git_lint_cmd_input)

        hooks_box_layout.addWidget(self.git_advanced_hooks_group)

        self.git_hooks_enable_cb.toggled.connect(self.git_hooks_container.setEnabled)
        self.git_hooks_enable_cb.toggled.connect(self.git_tags_enable_cb.setEnabled)
        self.git_hooks_enable_cb.toggled.connect(self.git_smart_tests_cb.setEnabled)
        self.git_hooks_enable_cb.toggled.connect(self.git_advanced_hooks_group.setEnabled)
        self.git_hooks_enable_cb.toggled.connect(lambda _: self._update_summary())
        self.git_tags_enable_cb.toggled.connect(lambda _: self._update_summary())
        self.git_smart_tests_cb.toggled.connect(lambda _: self._update_summary())
        self.git_renew_tag_cb.toggled.connect(lambda _: self._update_summary())
        self.git_build_exe_cb.toggled.connect(lambda _: self._update_summary())
        self.git_deploy_artifact_cb.toggled.connect(lambda _: self._update_summary())
        self.git_markdown_lint_cb.toggled.connect(lambda _: self._update_summary())
        self.git_json_lint_cb.toggled.connect(lambda _: self._update_summary())
        self.git_yaml_lint_cb.toggled.connect(lambda _: self._update_summary())
        self.git_lint_gate_cb.toggled.connect(lambda _: self._update_summary())
        tab2_layout.addWidget(self.git_hooks_box)

        # Agenten Box
        self.agent_box = QGroupBox("Agenten-Regeln & Skills (.agents/ & AGENTS.md)")
        agent_box_layout = QVBoxLayout(self.agent_box)

        self.agent_configs_enable_cb = QCheckBox("Agenten-Konfiguration für Coding-Assistenten generieren")
        self.agent_configs_enable_cb.setChecked(True)
        self.agent_configs_enable_cb.setStyleSheet("font-weight: 600; color: #7aa2f7;")
        agent_box_layout.addWidget(self.agent_configs_enable_cb)

        self.agent_container = QWidget()
        self.agent_container_layout = QVBoxLayout(self.agent_container)
        self.agent_container_layout.setContentsMargins(12, 4, 4, 4)

        lbl_rules = QLabel("Vorgeschlagene Regeln (.agents/rules/):")
        lbl_rules.setStyleSheet("font-weight: 600; color: #bb9af7;")
        self.agent_container_layout.addWidget(lbl_rules)
        self.agent_rules_layout = QVBoxLayout()
        self.agent_rules_layout.setSpacing(8)
        self.agent_container_layout.addLayout(self.agent_rules_layout)

        lbl_skills = QLabel("Vorgeschlagene Skills (.agents/skills/):")
        lbl_skills.setStyleSheet("font-weight: 600; color: #bb9af7; margin-top: 6px;")
        self.agent_container_layout.addWidget(lbl_skills)
        self.agent_skills_layout = QVBoxLayout()
        self.agent_skills_layout.setSpacing(8)
        self.agent_container_layout.addLayout(self.agent_skills_layout)

        agent_box_layout.addWidget(self.agent_container)
        self.agent_configs_enable_cb.toggled.connect(self.agent_container.setEnabled)
        self.agent_configs_enable_cb.toggled.connect(lambda _: self._update_summary())
        tab2_layout.addWidget(self.agent_box)
        tab2_layout.addStretch()

        self.tabs.addTab(tab2_scroll, "🌐 Git-Remote, Git-Hooks & Agenten")

        # ── TAB 3: ⚙️ Metadaten & Skripte ──
        tab3_scroll = QScrollArea()
        tab3_scroll.setWidgetResizable(True)
        tab3_scroll.setFrameShape(QScrollArea.NoFrame)
        tab3_container = QWidget()
        tab3_scroll.setWidget(tab3_container)
        tab3_layout = QVBoxLayout(tab3_container)
        tab3_layout.setContentsMargins(14, 14, 14, 14)
        tab3_layout.setSpacing(14)

        self.advanced_box = QGroupBox("Projekt-Metadaten")
        adv_layout = QVBoxLayout(self.advanced_box)

        author_row = QHBoxLayout()
        vbox_author = QVBoxLayout()
        vbox_author.addWidget(QLabel("Autor:"))
        self.author_input = QLineEdit()
        self.author_input.setPlaceholderText("z. B. Max Mustermann")
        self.author_input.textChanged.connect(lambda t: self.settings.setValue("author_name", t.strip()))
        self.author_input.textChanged.connect(lambda _: self._update_summary())
        vbox_author.addWidget(self.author_input)

        vbox_email = QVBoxLayout()
        vbox_email.addWidget(QLabel("E-Mail:"))
        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("z. B. max@example.com")
        self.email_input.textChanged.connect(lambda t: self.settings.setValue("author_email", t.strip()))
        self.email_input.textChanged.connect(lambda _: self._update_summary())
        vbox_email.addWidget(self.email_input)

        vbox_license = QVBoxLayout()
        vbox_license.addWidget(QLabel("Lizenz:"))
        self.license_combo = QComboBox()
        self.license_combo.addItems(["MIT", "Apache-2.0", "GPL-3.0", "BSD-3-Clause", "Proprietary", "Keine"])
        self.license_combo.currentTextChanged.connect(lambda t: self.settings.setValue("license", t))
        vbox_license.addWidget(self.license_combo)

        author_row.addLayout(vbox_author)
        author_row.addLayout(vbox_email)
        author_row.addLayout(vbox_license)
        adv_layout.addLayout(author_row)

        self.readme_badges_cb = _add_wrapping_checkbox(
            adv_layout,
            "README-Badges (Shields.io) einfügen",
            description=(
                "Fügt oben in der README.md Pills im Flat-Stil für Projektversion "
                "und Lizenz (sofern vorhanden) ein."
            ),
            checked=True,
            tooltip=(
                "Das Versions-Badge wird bei SemVer-Bumps durch den post-commit Hook "
                "und scripts/release.ps1 automatisch aktualisiert."
            ),
        )
        self.readme_badges_cb.toggled.connect(
            lambda checked: self.settings.setValue("enable_readme_badges", checked)
        )
        self.readme_badges_cb.toggled.connect(lambda _: self._update_summary())
        tab3_layout.addWidget(self.advanced_box)

        scripts_box = QGroupBox("Projekt-Skripte & Befehle (pyproject.toml / package.json)")
        scripts_layout = QVBoxLayout(scripts_box)

        # ── Schnellvorschläge ──
        sugg_header = QHBoxLayout()
        lbl_sugg = QLabel("💡 Schnellvorschläge:")
        lbl_sugg.setStyleSheet("font-weight: 600; color: #7aa2f7;")
        sugg_header.addWidget(lbl_sugg)

        apply_sugg_btn = QPushButton("✨ Standard-Vorschläge laden")
        apply_sugg_btn.setObjectName("toolButton")
        apply_sugg_btn.setToolTip("Übernimmt empfohlene Standard-Skripte für die aktuelle Vorlage (main, test, build, format, lint)")
        apply_sugg_btn.clicked.connect(self._apply_recommended_scripts)
        sugg_header.addWidget(apply_sugg_btn)

        clear_scripts_btn = QPushButton("🗑️ Alle leeren")
        clear_scripts_btn.setObjectName("toolButton")
        clear_scripts_btn.clicked.connect(self._clear_all_scripts)
        sugg_header.addWidget(clear_scripts_btn)
        sugg_header.addStretch()
        scripts_layout.addLayout(sugg_header)

        # Quick-add pill buttons row
        self.preset_pills_container = QWidget()
        self.preset_pills_layout = QHBoxLayout(self.preset_pills_container)
        self.preset_pills_layout.setContentsMargins(0, 2, 0, 4)
        self.preset_pills_layout.setSpacing(6)
        scripts_layout.addWidget(self.preset_pills_container)

        script_input_row = QHBoxLayout()
        self.script_name_input = QLineEdit()
        self.script_name_input.setPlaceholderText("Skript-Name (z.B. format)")
        self.script_cmd_input = QLineEdit()
        self.script_cmd_input.setPlaceholderText("Befehl (z.B. ruff format .)")
        add_script_btn = QPushButton("➕ Hinzufügen")
        add_script_btn.setObjectName("toolButton")
        add_script_btn.clicked.connect(self._add_custom_script)
        remove_script_btn = QPushButton("➖ Entfernen")
        remove_script_btn.setObjectName("toolButton")
        remove_script_btn.clicked.connect(self._remove_custom_script)

        script_input_row.addWidget(self.script_name_input, 1)
        script_input_row.addWidget(self.script_cmd_input, 2)
        script_input_row.addWidget(add_script_btn)
        script_input_row.addWidget(remove_script_btn)
        scripts_layout.addLayout(script_input_row)

        self.scripts_table = QTableWidget(0, 2)
        self.scripts_table.setHorizontalHeaderLabels(["Name", "Befehl"])
        self.scripts_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.scripts_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.scripts_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.scripts_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.scripts_table.setMinimumHeight(140)
        scripts_layout.addWidget(self.scripts_table)
        tab3_layout.addWidget(scripts_box)
        tab3_layout.addStretch()

        self.tabs.addTab(tab3_scroll, "⚙️ Metadaten & Skripte")

        self.splitter.addWidget(self.tabs)

        # =====================================================================
        # RECHTE SPALTE: Inspektor, Aktionen & Ausführungsprotokoll
        # =====================================================================
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.setSpacing(12)

        # ── Live-Übersichtskarte ──
        self.summary_card = QWidget()
        self.summary_card.setObjectName("summaryCard")
        summary_layout = QVBoxLayout(self.summary_card)
        summary_layout.setContentsMargins(14, 12, 14, 12)
        summary_layout.setSpacing(6)

        summary_title = QLabel("📊 Konfigurations-Übersicht")
        summary_title.setStyleSheet("font-weight: 700; color: #7aa2f7; font-size: 13px;")
        summary_layout.addWidget(summary_title)

        self.summary_name_label = QLabel("<b>Projekt:</b> <i>Noch kein Name</i>")
        self.summary_name_label.setWordWrap(True)
        self.summary_template_label = QLabel("<b>Vorlage:</b> –")
        self.summary_template_label.setWordWrap(True)
        self.summary_path_label = QLabel("<b>Ziel:</b> –")
        self.summary_path_label.setWordWrap(True)
        self.summary_path_label.setObjectName("mutedLabel")
        self.summary_features_label = QLabel("<b>Module:</b> Git-Hooks aktiv • Agent-Configs aktiv")
        self.summary_features_label.setWordWrap(True)
        self.summary_features_label.setStyleSheet("color: #73daca; font-size: 12px;")

        self.summary_profile_label = QLabel()
        self.summary_profile_label.setWordWrap(True)

        summary_layout.addWidget(self.summary_profile_label)
        summary_layout.addWidget(self.summary_name_label)
        summary_layout.addWidget(self.summary_template_label)
        summary_layout.addWidget(self.summary_path_label)
        summary_layout.addWidget(self.summary_features_label)
        right_layout.addWidget(self.summary_card)

        # ── Aktionsleiste ──
        action_box = QGroupBox("Aktionen")
        action_layout = QVBoxLayout(action_box)
        action_layout.setSpacing(8)

        btn_row = QHBoxLayout()
        self.run_btn = QPushButton("▶  Projekt initialisieren")
        self.run_btn.setObjectName("primaryButton")
        self.run_btn.clicked.connect(self._start_generation)

        self.cancel_btn = QPushButton("✖  Abbrechen")
        self.cancel_btn.setObjectName("cancelButton")
        self.cancel_btn.clicked.connect(self._cancel_generation)
        self.cancel_btn.setVisible(False)

        btn_row.addWidget(self.run_btn, 2)
        btn_row.addWidget(self.cancel_btn, 1)
        action_layout.addLayout(btn_row)

        secondary_btn_row = QHBoxLayout()
        secondary_btn_row.setSpacing(8)

        self.preview_btn = QPushButton("👁  Live-Vorschau")
        self.preview_btn.setObjectName("toolButton")
        self.preview_btn.clicked.connect(self._show_preview)

        self.new_project_btn = QPushButton("📄  Neues Projekt")
        self.new_project_btn.setObjectName("toolButton")
        self.new_project_btn.setToolTip(
            "Alle projektspezifischen Eingabefelder zurücksetzen und ein neues Projekt beginnen (Strg+N)"
        )
        self.new_project_btn.clicked.connect(self.reset_for_new_project)

        secondary_btn_row.addWidget(self.preview_btn, 1)
        secondary_btn_row.addWidget(self.new_project_btn, 1)
        action_layout.addLayout(secondary_btn_row)

        # Auto-Open / Post-Creation Transfer Selector
        auto_open_row = QHBoxLayout()
        auto_open_row.setSpacing(8)
        lbl_auto_open = QLabel("Nach Erstellung:")
        lbl_auto_open.setObjectName("formLabel")
        lbl_auto_open.setStyleSheet("margin-top: 0px;")
        self.auto_open_combo = QComboBox()
        self.auto_open_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.auto_open_combo.setMinimumContentsLength(18)
        self.auto_open_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.auto_open_combo.setToolTip(
            "Legt fest, ob und wohin das neue Projekt direkt nach erfolgreicher Erstellung "
            "automatisch übertragen bzw. geöffnet wird."
        )
        for idx, target in enumerate(POST_CREATE_TARGETS):
            self.auto_open_combo.addItem(target.label, target.id)
            self.auto_open_combo.setItemData(idx, target.tooltip, Qt.ToolTipRole)
        self.auto_open_combo.currentIndexChanged.connect(self._on_auto_open_changed)
        auto_open_row.addWidget(lbl_auto_open)
        auto_open_row.addWidget(self.auto_open_combo, 1)
        action_layout.addLayout(auto_open_row)

        # Launcher Row (3 compact rows)
        self.launcher_widget = QWidget()
        self.launcher_widget.setObjectName("launcherBar")
        launcher_layout = QVBoxLayout(self.launcher_widget)
        launcher_layout.setContentsMargins(0, 4, 0, 0)
        launcher_layout.setSpacing(6)

        launcher_row1 = QHBoxLayout()
        launcher_row1.setSpacing(6)

        self.open_btn = QPushButton("📂 Explorer")
        self.open_btn.setObjectName("successButton")
        self.open_btn.setToolTip("Projektordner im Datei-Explorer öffnen")
        self.open_btn.clicked.connect(self._open_in_explorer)
        launcher_row1.addWidget(self.open_btn)

        self.antigravity_btn = QPushButton("🚀 Antigravity IDE")
        self.antigravity_btn.setToolTip("Projekt in einem neuen Fenster der Antigravity IDE öffnen")
        self.antigravity_btn.clicked.connect(self._open_in_antigravity)
        launcher_row1.addWidget(self.antigravity_btn)

        self.android_studio_btn = QPushButton("📱 Android Studio")
        self.android_studio_btn.setToolTip("Projekt in Android Studio öffnen")
        self.android_studio_btn.clicked.connect(self._open_in_android_studio)
        launcher_row1.addWidget(self.android_studio_btn)

        launcher_row2 = QHBoxLayout()
        launcher_row2.setSpacing(6)

        self.claude_desktop_btn = QPushButton("🤖 Claude Desktop")
        self.claude_desktop_btn.setToolTip("Neue lokale Claude-Desktop-Code-Session im Projektordner starten")
        self.claude_desktop_btn.clicked.connect(self._open_in_claude_desktop)
        launcher_row2.addWidget(self.claude_desktop_btn)

        self.claude_web_btn = QPushButton("🌐 Claude.ai Projekt")
        self.claude_web_btn.setToolTip(
            "claude.ai/projects im Browser öffnen und Projektkontext in die Zwischenablage kopieren"
        )
        self.claude_web_btn.clicked.connect(self._open_in_claude_web)
        launcher_row2.addWidget(self.claude_web_btn)

        self.godot_btn = QPushButton("🎮 Godot Editor")
        self.godot_btn.setToolTip("Projekt im Godot Engine Editor öffnen")
        self.godot_btn.clicked.connect(self._open_in_godot)
        launcher_row2.addWidget(self.godot_btn)

        launcher_row3 = QHBoxLayout()
        launcher_row3.setSpacing(6)

        self.vscode_btn = QPushButton("💻 VS Code")
        self.vscode_btn.setToolTip("Projekt in einem neuen VS-Code-Fenster öffnen")
        self.vscode_btn.clicked.connect(self._open_in_vscode)
        launcher_row3.addWidget(self.vscode_btn)

        self.cursor_btn = QPushButton("⚡ Cursor")
        self.cursor_btn.setToolTip("Projekt in einem neuen Cursor-Fenster öffnen")
        self.cursor_btn.clicked.connect(self._open_in_cursor)
        launcher_row3.addWidget(self.cursor_btn)

        self.term_btn = QPushButton("🖥 Terminal")
        self.term_btn.setToolTip("Terminal im neuen Projektordner öffnen")
        self.term_btn.clicked.connect(self._open_in_terminal)
        launcher_row3.addWidget(self.term_btn)

        launcher_layout.addLayout(launcher_row1)
        launcher_layout.addLayout(launcher_row2)
        launcher_layout.addLayout(launcher_row3)
        self.launcher_widget.setVisible(False)
        action_layout.addWidget(self.launcher_widget)

        right_layout.addWidget(action_box)

        # ── Ausführungsprotokoll (Log) ──
        log_header = QHBoxLayout()
        lbl_log = QLabel("Ausführungsprotokoll:")
        lbl_log.setObjectName("formLabel")
        clear_log_btn = QPushButton("🧹 Leeren")
        clear_log_btn.setObjectName("toolButton")
        clear_log_btn.clicked.connect(lambda: self.log_view.clear())
        log_header.addWidget(lbl_log)
        log_header.addStretch()
        log_header.addWidget(clear_log_btn)
        right_layout.addLayout(log_header)

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        right_layout.addWidget(self.log_view, 1)

        self.splitter.addWidget(right_panel)

        # Splitter-Größenverteilung: 58% links, 42% rechts
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([580, 440])

        root_layout.addWidget(self.splitter, 1)

        # Statusleiste
        self.statusBar().showMessage("Bereit")
        self._update_summary()

    # ── Live-Übersicht (Inspector) ──────────────────────────────────────────

    def _update_summary(self):
        """Updates the live summary card in the right pane with current configuration."""
        if not hasattr(self, "summary_name_label"):
            return

        name = self.name_input.text().strip()
        if name:
            self.summary_name_label.setText(
                f"<b>Projekt:</b> <span style='color: #7aa2f7; font-weight: bold;'>{name}</span>"
            )
        else:
            self.summary_name_label.setText(
                "<b>Projekt:</b> <i><span style='color: #565f89;'>Noch kein Name</span></i>"
            )

        template_id = self.template_combo.currentData() or ""
        template_meta = self.template_manager.templates.get(template_id, {})
        tpl_name = template_meta.get("name", template_id or "–")
        lang = template_meta.get("language", "Universal")
        self.summary_template_label.setText(
            f"<b>Vorlage:</b> <span style='color: #c0caf5;'>{tpl_name}</span> "
            f"<span style='color: #73daca;'>({lang})</span>"
        )

        base_path = self.path_input.text().strip()
        if base_path:
            target_path = Path(base_path) / (name if name else "")
            self.summary_path_label.setText(
                f"<b>Ziel:</b> <span style='color: #9aa5ce;'>{target_path}</span>"
            )
        else:
            self.summary_path_label.setText("<b>Ziel:</b> –")

        author = self.author_input.text().strip()
        email = self.email_input.text().strip()
        identity = " ".join(part for part in (author, f"<{email}>" if email else "") if part)
        self.summary_profile_label.setText(
            f"<b>Profil:</b> {PROFILES[self._active_profile()]}<br>"
            f"<b>Git-Identität:</b> {html.escape(identity or 'globale Git-Einstellung')}"
        )

        features = []
        if hasattr(self, "git_hooks_enable_cb") and self.git_hooks_enable_cb.isChecked():
            hooks_count = sum(1 for cb in self.hook_checkboxes.values() if cb.isChecked())
            tags_txt = " + Tags" if hasattr(self, "git_tags_enable_cb") and self.git_tags_enable_cb.isChecked() else ""
            renew_txt = " + Tag-Push" if hasattr(self, "git_renew_tag_cb") and self.git_renew_tag_cb.isChecked() else ""
            smart_txt = " + Smart-Tests" if hasattr(self, "git_smart_tests_cb") and self.git_smart_tests_cb.isChecked() else ""
            build_txt = " + Build" if hasattr(self, "git_build_exe_cb") and self.git_build_exe_cb.isChecked() else ""
            deploy_txt = " + Deploy" if hasattr(self, "git_deploy_artifact_cb") and self.git_deploy_artifact_cb.isChecked() else ""
            lint_parts = []
            if hasattr(self, "git_markdown_lint_cb") and self.git_markdown_lint_cb.isChecked():
                lint_parts.append("MD")
            if hasattr(self, "git_json_lint_cb") and self.git_json_lint_cb.isChecked():
                lint_parts.append("JSON")
            if hasattr(self, "git_yaml_lint_cb") and self.git_yaml_lint_cb.isChecked():
                lint_parts.append("YAML")
            if hasattr(self, "git_lint_gate_cb") and self.git_lint_gate_cb.isChecked():
                lint_parts.append("Code")
            lint_txt = f" + Lint({','.join(lint_parts)})" if lint_parts else ""
            features.append(f"🛡️ {hooks_count} Hooks{tags_txt}{renew_txt}{smart_txt}{lint_txt}{build_txt}{deploy_txt}")
        else:
            features.append("🛡️ Hooks inaktiv")

        if hasattr(self, "agent_configs_enable_cb") and self.agent_configs_enable_cb.isChecked():
            rules_count = sum(1 for cb in self.agent_rule_checkboxes.values() if cb.isChecked())
            skills_count = sum(1 for cb in self.agent_skill_checkboxes.values() if cb.isChecked())
            features.append(f"🤖 {rules_count} Regeln / {skills_count} Skills")
        else:
            features.append("🤖 Agents inaktiv")

        if hasattr(self, "remote_gitlab_rb") and self.remote_gitlab_rb.isChecked():
            features.append("🦊 GitLab")
        elif hasattr(self, "remote_github_rb") and self.remote_github_rb.isChecked():
            features.append("🐙 GitHub")

        if hasattr(self, "icon_path_input"):
            icon_raw = self.icon_path_input.text().strip()
            if icon_raw:
                is_valid, _ = validate_icon_path(icon_raw)
                if is_valid:
                    features.append(f"🖼️ Icon: {Path(icon_raw).name}")

        if (
            "release_script" in self.option_checkboxes
            and self.option_checkboxes["release_script"].isChecked()
        ):
            features.append("📦 Release-Skript")

        if hasattr(self, "readme_badges_cb") and self.readme_badges_cb.isChecked():
            features.append("🏷️ README-Badges")

        if hasattr(self, "auto_open_combo"):
            auto_id = self.auto_open_combo.currentData() or "none"
            if auto_id != "none" and auto_id in POST_CREATE_TARGETS_BY_ID:
                features.append(f"↪ {POST_CREATE_TARGETS_BY_ID[auto_id].short_label}")

        self.summary_features_label.setText(" • ".join(features))

    # ── Eingabevalidierung ──────────────────────────────────────────────────

    def _validate_name(self, text: str) -> bool:
        """Validates the project name against naming constraints."""
        self._update_summary()
        text = text.strip()
        if not text:
            self.name_error_label.setVisible(False)
            return False
        if not _VALID_NAME.match(text):
            self.name_error_label.setText(
                "⚠ Nur Buchstaben, Ziffern, Bindestrich und Unterstrich erlaubt. "
                "Muss mit einem Buchstaben beginnen."
            )
            self.name_error_label.setVisible(True)
            return False
        self.name_error_label.setVisible(False)
        return True

    # ── CLI Tool Status ─────────────────────────────────────────────────────

    def _refresh_tool_status(self, refresh_path: bool = False):
        if refresh_path:
            refresh_process_path()

        for i in reversed(range(1, self.tools_layout.count() - 1)):
            widget = self.tools_layout.takeAt(i).widget()
            if widget:
                widget.deleteLater()
        self.tool_badges.clear()

        for tool in CHECKED_TOOLS:
            available = bool(shutil.which(tool))
            self.tool_statuses[tool] = available
            info = get_tool_info(tool)

            if available:
                badge: QWidget = QLabel(f" ✔ {tool} ")
                badge.setToolTip(f"{info.display_name} ist installiert und im PATH verfügbar.")
                badge.setStyleSheet("""
                    background-color: #27ae60;
                    color: #ffffff;
                    font-weight: bold;
                    border-radius: 4px;
                    padding: 4px 8px;
                    font-size: 11px;
                """)
            else:
                btn = QPushButton(f" ✖ {tool} ")
                btn.setCursor(Qt.PointingHandCursor)
                btn.setToolTip(
                    f"{info.display_name} ist nicht installiert.\n"
                    f"Klicken, um {info.display_name} direkt zu installieren."
                )
                btn.setStyleSheet("""
                    QPushButton {
                        background-color: #c0392b;
                        color: #ffffff;
                        font-weight: bold;
                        border: 1px solid #962d22;
                        border-radius: 4px;
                        padding: 4px 8px;
                        font-size: 11px;
                    }
                    QPushButton:hover {
                        background-color: #e74c3c;
                        border: 1px solid #f5b7b1;
                    }
                    QPushButton:pressed {
                        background-color: #a93226;
                    }
                """)
                btn.clicked.connect(lambda _=False, t=tool: self._open_tool_install_dialog(t))
                badge = btn

            self.tool_badges[tool] = badge
            self.tools_layout.insertWidget(self.tools_layout.count() - 1, badge)

        if not self.tool_statuses.get("git", False):
            self.run_btn.setEnabled(False)
            self.run_btn.setToolTip("Git ist nicht im PATH verfügbar.")
            self.statusBar().showMessage("Warnung: Git wurde nicht gefunden.", 4000)
        else:
            self.run_btn.setEnabled(True)
            self.run_btn.setToolTip("")

    def _open_tool_install_dialog(self, tool_id: str):
        """Opens the installation dialog for a missing CLI tool and refreshes status afterwards."""
        dialog = ToolInstallDialog(tool_id, parent=self)
        dialog.tool_installed.connect(lambda _t: self._refresh_tool_status(refresh_path=True))
        dialog.exec()
        self._refresh_tool_status(refresh_path=True)
        if self.tool_statuses.get(tool_id, False):
            info = get_tool_info(tool_id)
            self.statusBar().showMessage(f"✔ {info.display_name} ist jetzt verfügbar.", 4000)
            self.log_view.append(f"✔ Werkzeug erkannt und aktiviert: {info.display_name} ({tool_id})")

    # ── Git Hooks Setup ─────────────────────────────────────────────────────

    def _populate_git_hooks(self):
        """Discovers and displays available git hooks with tooltips."""
        while self.git_hooks_list_layout.count():
            item = self.git_hooks_list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self.hook_checkboxes.clear()

        available_hooks = self.template_manager.get_available_hooks()
        for hook in available_hooks:
            hook_id = hook["id"]
            cb = _add_wrapping_checkbox(
                self.git_hooks_list_layout,
                f"{hook['name']} ({hook_id})",
                checked=hook.get("default", True),
                tooltip=hook["description"],
            )
            cb.toggled.connect(lambda _: self._update_summary())
            self.hook_checkboxes[hook_id] = cb
        self._update_summary()

    # ── Agenten-Regeln & Skills ─────────────────────────────────────────────

    def _refresh_agent_configs(self):
        """Populates rule and skill checkboxes and sets recommended defaults."""
        while self.agent_rules_layout.count():
            item = self.agent_rules_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        while self.agent_skills_layout.count():
            item = self.agent_skills_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

        self.agent_rule_checkboxes.clear()
        self.agent_skill_checkboxes.clear()

        template_id = self.template_combo.currentData() or ""
        template_meta = self.template_manager.templates.get(template_id, {})
        language = template_meta.get("language", "")

        manifest = self.template_manager.get_agent_manifest()
        recommendations = self.template_manager.get_recommended_agent_configs(template_id, language)
        recommended_rules = set(recommendations.get("rules", []))
        recommended_skills = set(recommendations.get("skills", []))

        # Rules checkboxes
        for rule in manifest.get("rules", []):
            r_id = rule.get("id")
            desc = rule.get("description", "")
            cb = _add_wrapping_checkbox(
                self.agent_rules_layout,
                rule.get("name", r_id),
                description=desc,
                checked=r_id in recommended_rules,
                tooltip=desc,
                bold_title=True,
            )
            cb.toggled.connect(lambda _: self._update_summary())
            self.agent_rule_checkboxes[r_id] = cb

        # Skills checkboxes
        for skill in manifest.get("skills", []):
            s_id = skill.get("id")
            desc = skill.get("description", "")
            cb = _add_wrapping_checkbox(
                self.agent_skills_layout,
                skill.get("name", s_id),
                description=desc,
                checked=s_id in recommended_skills,
                tooltip=desc,
                bold_title=True,
            )
            cb.toggled.connect(lambda _: self._update_summary())
            self.agent_skill_checkboxes[s_id] = cb
        self._update_summary()

    # ── Benutzerdefinierte Skripte ──────────────────────────────────────────

    def _get_recommended_scripts(self, template_id: str | None = None) -> dict[str, str]:
        """Returns standard recommended scripts based on selected template and language."""
        if not template_id and hasattr(self, "template_combo"):
            template_id = self.template_combo.currentData() or ""
        template_meta = self.template_manager.templates.get(template_id or "", {})
        lang = template_meta.get("language", "").lower()

        t_id = (template_id or "").lower()
        if "fullstack" in t_id:
            return {
                "main": "docker compose up",
                "test": "pytest:backend",
                "build": "docker compose build",
            }
        elif "frontend" in t_id:
            return {
                "main": "npm run dev",
                "test": "vitest run",
                "build": "npm run build",
                "format": "prettier --write .",
                "lint": "eslint .",
            }
        elif "vscode" in t_id:
            return {
                "compile": "node esbuild.mjs",
                "watch": "node esbuild.mjs --watch",
                "test": "vitest run",
                "package": "npx @vscode/vsce package",
                "lint": "eslint src",
            }
        elif "ghostscript" in t_id or "wasm" in t_id:
            return {
                "dev": "vite",
                "test": "vitest run",
                "build": "tsc --noEmit && vite build",
                "typecheck": "tsc --noEmit",
                "lint": "eslint .",
                "format": "prettier --write .",
            }
        elif "node" in t_id or "node" in lang or "typescript" in lang:
            return {
                "main": "node dist/index.js",
                "test": "vitest run",
                "build": "tsc",
                "format": "prettier --write .",
                "lint": "eslint .",
            }
        elif "rust" in t_id or "rust" in lang:
            return {
                "main": "cargo run",
                "test": "cargo test",
                "build": "cargo build --release",
                "format": "cargo fmt",
                "lint": "cargo clippy",
            }
        elif "godot" in t_id:
            return {
                "editor": "godot --editor --path .",
                "main": "godot --path .",
                "test": "godot --headless --path . --script res://tests/run_tests.gd",
                "build": 'godot --headless --export-release "Windows Desktop" builds/game.exe',
            }
        elif "go" in t_id or "go" in lang:
            return {
                "main": "go run .",
                "test": "go test ./...",
                "build": "go build -o bin/app .",
                "format": "go fmt ./...",
                "lint": "golangci-lint run",
            }
        elif "unity" in t_id:
            return {
                "editor": "Unity -projectPath .",
                "test": "Unity -batchmode -runTests -projectPath . -testPlatform PlayMode -testResults tests/results.xml",
                "build": "Unity -batchmode -quit -projectPath . -buildWindows64Player Build/Game.exe",
            }
        elif "dotnet" in t_id or "c#" in lang or "csharp" in lang:
            return {
                "main": "dotnet run",
                "test": "dotnet test",
                "build": "dotnet build -c Release",
                "format": "dotnet format",
            }
        elif "juce" in t_id or "cpp" in t_id or "c++" in lang or "cpp" in lang:
            return {
                "configure": "cmake -B build",
                "build": "cmake --build build --config Release",
                "test": "ctest --test-dir build -C Release --output-on-failure",
                "format": "clang-format -i source/*.h source/*.cpp",
            }
        elif "android" in t_id or "kotlin" in lang:
            return {
                "build": "./gradlew assembleDebug",
                "test": "./gradlew testDebugUnitTest",
                "lint": "./gradlew lintDebug",
                "install": "./gradlew installDebug",
            }
        elif "fastapi" in t_id:
            return {
                "main": "src.main:run",
                "test": "pytest:main",
                "format": "src.tools:format_code",
                "lint": "src.tools:lint_code",
            }
        elif "tui" in t_id:
            return {
                "main": "src.main:main",
                "dev": "textual run --dev src/app.py",
                "test": "pytest:main",
                "format": "src.tools:format_code",
                "lint": "src.tools:lint_code",
            }
        elif "game" in t_id:
            return {
                "main": "src.main:main",
                "test": "pytest:main",
                "build": "src.build:main",
                "format": "src.tools:format_code",
                "lint": "src.tools:lint_code",
            }
        elif "empty" in t_id or lang in ("", "keine", "none", "universal"):
            return {}
        else:
            # Python CLI & GUI
            return {
                "main": "src.main:main",
                "test": "pytest:main",
                "build": "src.build:main",
                "format": "src.tools:format_code",
                "lint": "src.tools:lint_code",
            }

    def _refresh_script_preset_buttons(self):
        """Builds quick-add pill buttons for the currently active template recommendations."""
        if not hasattr(self, "preset_pills_layout"):
            return

        while self.preset_pills_layout.count():
            item = self.preset_pills_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        recommended = self._get_recommended_scripts()
        descriptions = {
            "editor": "Editor öffnen",
            "configure": "CMake konfigurieren",
            "dev": "Entwicklungsserver starten",
            "main": "App ausführen",
            "test": "Testsuite ausführen",
            "typecheck": "TypeScript-Typprüfung",
            "build": "Build / Artefakt erstellen",
            "install": "Auf Gerät/Emulator installieren",
            "format": "Code formatieren",
            "lint": "Code prüfen",
        }

        for name, cmd in recommended.items():
            desc = descriptions.get(name, cmd)
            btn = QPushButton(f"➕ {name}")
            btn.setObjectName("pillButton")
            btn.setToolTip(f"{name} ({desc}): {cmd}")
            btn.clicked.connect(lambda _, n=name, c=cmd: self._add_or_update_script(n, c))
            self.preset_pills_layout.addWidget(btn)

        self.preset_pills_layout.addStretch()

    def _add_or_update_script(self, name: str, cmd: str):
        """Adds a script or updates it if it already exists in the table."""
        for row in range(self.scripts_table.rowCount()):
            item = self.scripts_table.item(row, 0)
            if item and item.text() == name:
                self.scripts_table.setItem(row, 1, QTableWidgetItem(cmd))
                self.scripts_table.selectRow(row)
                self._save_scripts_settings()
                self.statusBar().showMessage(f"Skript '{name}' aktualisiert.", 2500)
                return

        row = self.scripts_table.rowCount()
        self.scripts_table.insertRow(row)
        self.scripts_table.setItem(row, 0, QTableWidgetItem(name))
        self.scripts_table.setItem(row, 1, QTableWidgetItem(cmd))
        self.scripts_table.selectRow(row)
        self._save_scripts_settings()
        self.statusBar().showMessage(f"Skript '{name}' hinzugefügt.", 2500)

    def _apply_recommended_scripts(self, template_id: str | None = None):
        """Overwrites the script table with recommended scripts for current template."""
        self.scripts_table.setRowCount(0)
        recommended = self._get_recommended_scripts(template_id)
        for name, cmd in recommended.items():
            self._add_or_update_script(name, cmd)
        self.statusBar().showMessage("Standard-Skriptvorschläge übernommen.", 2500)

    def _clear_all_scripts(self):
        """Clears all scripts from table and settings."""
        self.scripts_table.setRowCount(0)
        self._save_scripts_settings()
        self.statusBar().showMessage("Alle Skripte gelöscht.", 2500)

    def _add_custom_script(self):
        name = self.script_name_input.text().strip()
        cmd = self.script_cmd_input.text().strip()
        if not name or not cmd:
            return

        self._add_or_update_script(name, cmd)
        self.script_name_input.clear()
        self.script_cmd_input.clear()

    def _remove_custom_script(self):
        row = self.scripts_table.currentRow()
        if row >= 0:
            self.scripts_table.removeRow(row)
            self._save_scripts_settings()

    def _get_custom_scripts_dict(self) -> dict[str, str]:
        scripts = {}
        for row in range(self.scripts_table.rowCount()):
            name_item = self.scripts_table.item(row, 0)
            cmd_item = self.scripts_table.item(row, 1)
            if name_item and cmd_item:
                scripts[name_item.text()] = cmd_item.text()
        return scripts

    def _save_scripts_settings(self, template_id: str | None = None):
        if not template_id:
            template_id = getattr(self, "_current_template_id", "") or (
                self.template_combo.currentData() if hasattr(self, "template_combo") else ""
            )
        scripts = self._get_custom_scripts_dict()
        if template_id:
            self.settings.setValue(f"custom_scripts_{template_id}", json.dumps(scripts))
        self.settings.setValue("custom_scripts", json.dumps(scripts))

    def _load_scripts_settings(self, template_id: str | None = None):
        if not template_id and hasattr(self, "template_combo"):
            template_id = self.template_combo.currentData() or ""

        raw = self.settings.value(f"custom_scripts_{template_id}", None) if template_id else None
        if not raw:
            self._apply_recommended_scripts(template_id)
            return

        try:
            scripts = json.loads(raw) if isinstance(raw, str) else {}
            if not scripts:
                self._apply_recommended_scripts(template_id)
                return
            self.scripts_table.setRowCount(0)
            for name, cmd in scripts.items():
                row = self.scripts_table.rowCount()
                self.scripts_table.insertRow(row)
                self.scripts_table.setItem(row, 0, QTableWidgetItem(str(name)))
                self.scripts_table.setItem(row, 1, QTableWidgetItem(str(cmd)))
        except Exception:
            self._apply_recommended_scripts(template_id)

    # ── Template Management ─────────────────────────────────────────────────

    def _populate_templates(self):
        current_selection = self.template_combo.currentData()
        self.template_combo.blockSignals(True)
        self.template_combo.clear()
        for t_id, meta in self.template_manager.templates.items():
            lang = meta.get("language") or "Keine"
            label = f"{meta.get('name', t_id)} ({lang})"
            self.template_combo.addItem(label, t_id)

        # Default to 'empty-project' on startup; preserve current_selection when reloading templates
        target_to_select = current_selection or "empty-project"
        idx = self.template_combo.findData(target_to_select)
        if idx < 0:
            idx = 0
        if self.template_combo.count() > 0:
            self.template_combo.setCurrentIndex(idx)
        self.template_combo.blockSignals(False)
        self._on_template_changed()

    def _reload_templates(self):
        """Reloads all templates from disk and updates the selection."""
        self.template_manager.reload_templates()
        self._populate_templates()
        self._on_template_changed()
        self._populate_git_hooks()
        self._refresh_agent_configs()
        count = len(self.template_manager.templates)
        self.statusBar().showMessage(f"{count} Vorlagen erfolgreich aktualisiert.", 3000)
        self.log_view.append(f"Vorlagen und Assets neu geladen ({count} Vorlagen gefunden).")

    def _open_templates_dir(self):
        """Opens the templates folder in the system file manager."""
        folder = self.default_templates_dir
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
        self._open_directory(folder)

    def _open_hooks_dir(self):
        """Opens the hooks folder in the system file manager."""
        folder = self.template_manager.hooks_dir
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
        self._open_directory(folder)

    def _open_agents_dir(self):
        """Opens the agent configs folder in the system file manager."""
        folder = self.template_manager.agent_configs_dir
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
        self._open_directory(folder)

    def _add_custom_templates_dir(self):
        """Allows user to select a custom folder containing templates."""
        folder = QFileDialog.getExistingDirectory(self, "Zusätzlichen Vorlagen-Ordner auswählen")
        if folder:
            path_obj = Path(folder)
            self.template_manager.add_custom_dir(path_obj)

            custom_dirs_raw = self.settings.value("custom_templates_dirs", [])
            custom_list = list(custom_dirs_raw) if isinstance(custom_dirs_raw, list) else []
            if str(path_obj) not in custom_list:
                custom_list.append(str(path_obj))
                self.settings.setValue("custom_templates_dirs", custom_list)

            self._populate_templates()
            self._on_template_changed()
            QMessageBox.information(
                self,
                "Vorlagen-Ordner hinzugefügt",
                f"Der Ordner wurde registriert:\n{folder}\n\nVorlagen wurden neu geladen."
            )

    def _reset_custom_templates_dirs(self):
        """Resets custom templates directories to default."""
        self.settings.remove("custom_templates_dirs")
        self.template_manager = self._create_template_manager()
        self.generator = self.template_manager
        self._populate_templates()
        self._on_template_changed()
        QMessageBox.information(
            self,
            "Zurückgesetzt",
            "Alle zusätzlichen Vorlagen-Ordner wurden entfernt. Nur Standard-Vorlagen aktiv."
        )

    def _on_template_changed(self):
        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self.option_checkboxes.clear()
        self.option_selects = {}
        self.option_texts = {}

        template_id = self.template_combo.currentData()
        if not template_id:
            self.template_desc_label.setText("")
            return

        # Save previous template's scripts if template switched
        prev_tpl = getattr(self, "_current_template_id", "")
        if prev_tpl and prev_tpl != template_id:
            self._save_scripts_settings(prev_tpl)
        self._current_template_id = template_id

        # Save selected template
        self.settings.setValue("last_template", template_id)

        template_meta = self.template_manager.templates.get(template_id, {})
        self.template_desc_label.setText(template_meta.get("description", ""))

        options = template_meta.get("options", [])
        if not options:
            empty_opt_lbl = QLabel("<i>Keine sprach- oder vorlagenspezifischen Zusatzoptionen für diese Vorlage.</i>")
            empty_opt_lbl.setObjectName("mutedLabel")
            empty_opt_lbl.setWordWrap(True)
            self.options_layout.addWidget(empty_opt_lbl)

        for opt in options:
            opt_type = opt.get("type", "bool")
            opt_id = opt.get("id")

            if opt_type == "select":
                header = QLabel(f"<b>{opt.get('label', opt_id)}</b>")
                if opt.get("description"):
                    header.setToolTip(opt["description"])
                self.options_layout.addWidget(header)

                combo = QComboBox()
                default_val = opt.get("default", "")
                default_idx = 0
                for i, choice in enumerate(opt.get("choices", [])):
                    combo.addItem(choice["label"], choice["value"])
                    combo.setItemData(i, choice.get("description", ""), 3)
                    if choice["value"] == default_val:
                        default_idx = i
                combo.setCurrentIndex(default_idx)

                desc_label = QLabel()
                desc_label.setObjectName("mutedLabel")
                desc_label.setWordWrap(True)

                def _update(idx, lbl=desc_label, c=combo, choices=opt.get("choices", [])):
                    if idx < len(choices):
                        choice = choices[idx]
                        desc = choice.get("description", "")
                        val = choice.get("value", "")
                        if val == "pyqt6":
                            lbl.setText(
                                f"<span style='color: #f7768e; font-weight: 600;'>⚠️ Lizenz-Hinweis (GPLv3):</span> "
                                f"<span style='color: #ff9e64;'>{desc}</span>"
                            )
                        else:
                            lbl.setText(desc)
                        c.setToolTip(desc)
                    else:
                        lbl.setText("")

                combo.currentIndexChanged.connect(_update)
                _update(default_idx)

                self.options_layout.addWidget(combo)
                self.options_layout.addWidget(desc_label)
                self.option_selects[opt_id] = combo

            elif opt_type == "text":
                header = QLabel(f"<b>{opt.get('label', opt_id)}</b>")
                if opt.get("description"):
                    header.setToolTip(opt["description"])
                self.options_layout.addWidget(header)

                line_edit = QLineEdit()
                line_edit.setText(str(opt.get("default", "")))
                if opt.get("placeholder"):
                    line_edit.setPlaceholderText(str(opt["placeholder"]))
                if opt.get("description"):
                    line_edit.setToolTip(opt["description"])
                self.options_layout.addWidget(line_edit)

                if opt.get("description"):
                    desc_label = QLabel(opt["description"])
                    desc_label.setObjectName("mutedLabel")
                    desc_label.setWordWrap(True)
                    self.options_layout.addWidget(desc_label)

                self.option_texts[opt_id] = line_edit

            else:  # bool (Checkbox)
                cb = _add_wrapping_checkbox(
                    self.options_layout,
                    opt.get("label", opt_id),
                    checked=opt.get("default", False),
                    tooltip=opt.get("description", ""),
                )
                cb.toggled.connect(lambda _: self._update_summary())
                self.option_checkboxes[opt_id] = cb

        # Update recommended agent configs for the new template
        self._refresh_agent_configs()
        self._refresh_script_preset_buttons()
        self._load_scripts_settings(template_id)

    # ── Einstellungen Persistenz ────────────────────────────────────────────

    def _load_saved_settings(self):
        """Restores previous window geometry, state, and paths from QSettings."""
        geom = self.settings.value("geometry")
        if isinstance(geom, QByteArray):
            self.restoreGeometry(geom)

        state = self.settings.value("windowState")
        if isinstance(state, QByteArray):
            self.restoreState(state)

        # Fullscreen state
        if self.settings.value("fullscreen", False, type=bool):
            self.showFullScreen()
            self.fullscreen_action.setChecked(True)

        self._load_profile_settings()
        self.readme_badges_cb.setChecked(
            self.settings.value("enable_readme_badges", True, type=bool)
        )

        # Restore scripts
        self._load_scripts_settings()

        # Restore auto-open target
        saved_auto_open = str(self.settings.value("auto_open_target", "none") or "none")
        idx_auto = self.auto_open_combo.findData(saved_auto_open)
        if idx_auto < 0:
            idx_auto = 0
        self.auto_open_combo.blockSignals(True)
        self.auto_open_combo.setCurrentIndex(idx_auto)
        self.auto_open_combo.blockSignals(False)

    def _load_profile_settings(self):
        """Fills all fields that belong to the active profile."""
        # Restore last base path
        last_path = self.settings.value("last_path", "")
        if last_path and Path(last_path).is_dir():
            self.path_input.setText(last_path)
        else:
            default_path = str(Path.home() / "Documents")
            self.path_input.setText(default_path)

        # Restore author, email, license
        self.author_input.setText(self.settings.value("author_name", ""))
        self.email_input.setText(self.settings.value("author_email", ""))
        saved_license = self.settings.value("license", "MIT")
        idx = self.license_combo.findText(saved_license)
        if idx >= 0:
            self.license_combo.setCurrentIndex(idx)

        # Restore Remote settings (GitLab / GitHub)
        self.gitlab_url_input.setText(self.settings.value("gitlab_url", ""))
        self.gitlab_namespace_input.setText(self.settings.value("gitlab_namespace", ""))
        idx = self.gitlab_visibility_combo.findData(self.settings.value("gitlab_visibility", "private"))
        if idx >= 0:
            self.gitlab_visibility_combo.setCurrentIndex(idx)
        self.default_branch_input.setText(self.settings.value("default_branch", "main"))
        self.gitlab_work_branch_input.setText(self.settings.value("gitlab_work_branch", "develop"))
        self.gitlab_mr_cb.setChecked(self.settings.value("gitlab_create_mr", True, type=bool))
        self.gitlab_ssh_cb.setChecked(self.settings.value("gitlab_use_ssh", False, type=bool))

        gh_url = (self.settings.value("github_url", "https://github.com") or "").strip() or "https://github.com"
        self.github_url_input.setText(gh_url)
        self.github_owner_input.setText(self.settings.value("github_owner", ""))
        idx_gh = self.github_visibility_combo.findData(self.settings.value("github_visibility", "private"))
        if idx_gh >= 0:
            self.github_visibility_combo.setCurrentIndex(idx_gh)
        self.github_work_branch_input.setText(self.settings.value("github_work_branch", "develop"))
        self.github_pr_cb.setChecked(self.settings.value("github_create_pr", True, type=bool))
        self.github_ssh_cb.setChecked(self.settings.value("github_use_ssh", False, type=bool))

        self.gitlab_save_token_cb.setChecked(self.settings.value("gitlab_save_token", True, type=bool))
        self.github_save_token_cb.setChecked(self.settings.value("github_save_token", True, type=bool))

        # Provider last: selecting it loads the token for the URL that is already in the field
        gl_enabled = self.settings.value("gitlab_enabled", False, type=bool)
        gh_enabled = self.settings.value("github_enabled", False, type=bool)
        if gl_enabled:
            self.remote_gitlab_rb.setChecked(True)
        elif gh_enabled:
            self.remote_github_rb.setChecked(True)
        else:
            self.remote_none_rb.setChecked(True)
        self._load_gitlab_token()
        self._load_github_token()
        self._on_remote_provider_changed()

    def _save_profile_settings(self):
        """Stores all fields that belong to the active profile, including its tokens."""
        self.settings.setValue("last_path", self.path_input.text().strip())
        self.settings.setValue("author_name", self.author_input.text().strip())
        self.settings.setValue("author_email", self.email_input.text().strip())
        self.settings.setValue("license", self.license_combo.currentText())
        self._save_gitlab_settings()
        self._save_github_settings()

    # ── Profile ─────────────────────────────────────────────────────────────

    def _active_profile(self) -> str:
        profile = str(self.settings.value("active_profile", "") or "")
        return profile if profile in PROFILES else DEFAULT_PROFILE

    def _token_scope(self) -> dict[str, str]:
        """Returns the keyring scope of the active profile.

        The first profile keeps the unscoped entries, so tokens saved earlier and the CLI keep working.
        """
        active = self._active_profile()
        primary = str(self.settings.value("primary_profile", "") or "") or active
        return {} if active == primary else {"scope": active}

    def _assign_first_profile(self, profile: str):
        """Declares which profile the settings and tokens stored so far belong to."""
        self.settings.setValue("active_profile", profile)
        self.settings.setValue("primary_profile", profile)
        self.settings.sync()
        self.profile_combo.setCurrentIndex(self.profile_combo.findData(profile))
        self._update_summary()

    def ask_initial_profile(self):
        """Asks existing users once which profile their current settings belong to."""
        if self.settings.contains("active_profile"):
            return
        if not self.settings.contains("geometry"):
            self._assign_first_profile(DEFAULT_PROFILE)
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Neu: Profile")
        box.setText("Zu welchem Profil gehören deine bisherigen Einstellungen?")
        box.setInformativeText(
            "Autor, E-Mail, Zielordner, Git-Server und Tokens werden jetzt pro Profil gespeichert. "
            "Das andere Profil beginnt leer."
        )
        buttons = {box.addButton(label, QMessageBox.AcceptRole): key for key, label in PROFILES.items()}
        box.exec()
        profile = buttons.get(box.clickedButton())
        if profile:
            self._assign_first_profile(profile)

    def _on_profile_activated(self, _index: int = 0):
        self._switch_profile(self.profile_combo.currentData())

    def _switch_profile(self, new_profile: str):
        """Stores the fields of the current profile and loads those of the other one."""
        old_profile = self._active_profile()
        if new_profile not in PROFILES or new_profile == old_profile:
            return
        if not self.settings.value("primary_profile", ""):
            self.settings.setValue("primary_profile", old_profile)
        self._save_profile_settings()

        # The flat keys always hold the active profile, the others are parked under profiles/<id>/
        for key in PROFILE_KEYS:
            if self.settings.contains(key):
                self.settings.setValue(f"profiles/{old_profile}/{key}", self.settings.value(key))
            parked = f"profiles/{new_profile}/{key}"
            if self.settings.contains(parked):
                self.settings.setValue(key, self.settings.value(parked))
            else:
                self.settings.remove(key)
        self.settings.setValue("active_profile", new_profile)
        self.settings.sync()

        # Tokens must never carry over into the other profile
        self.gitlab_token_input.clear()
        self.github_token_input.clear()
        self._gitlab_token_origin = ""
        self._github_token_origin = ""
        self._load_profile_settings()

        self.profile_combo.setCurrentIndex(self.profile_combo.findData(new_profile))
        self._update_summary()
        self.statusBar().showMessage(f"Profil „{PROFILES[new_profile]}“ geladen.", 4000)

    def _save_path_setting(self, text: str):
        cleaned = text.strip()
        if cleaned:
            self.settings.setValue("last_path", cleaned)

    def closeEvent(self, event):
        """Saves window geometry and active settings when closing."""
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
        self.settings.setValue("fullscreen", self.isFullScreen())
        self._save_profile_settings()
        self.settings.setValue("enable_readme_badges", self.readme_badges_cb.isChecked())
        self._save_scripts_settings()
        current_tpl = self.template_combo.currentData()
        if current_tpl:
            self.settings.setValue("last_template", current_tpl)
        if hasattr(self, "auto_open_combo"):
            self.settings.setValue("auto_open_target", self.auto_open_combo.currentData() or "none")
        super().closeEvent(event)

    # ── Pfadauswahl ─────────────────────────────────────────────────────────

    def _select_path(self):
        current_val = self.path_input.text().strip()
        start_dir = current_val if Path(current_val).is_dir() else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Basis-Zielordner auswählen", start_dir)
        if folder:
            self.path_input.setText(folder)

    # ── App-Icon Auswahl ────────────────────────────────────────────────────

    def _select_app_icon(self):
        """Opens a file dialog to select an optional application icon."""
        saved_dir = str(self.settings.value("last_icon_dir", "") or "").strip()
        current_icon = self.icon_path_input.text().strip()
        if current_icon and Path(current_icon).parent.is_dir():
            start_dir = str(Path(current_icon).parent)
        elif saved_dir and Path(saved_dir).is_dir():
            start_dir = saved_dir
        elif self.path_input.text().strip() and Path(self.path_input.text().strip()).is_dir():
            start_dir = self.path_input.text().strip()
        else:
            start_dir = str(Path.home())

        selected, _ = QFileDialog.getOpenFileName(
            self,
            "App-Icon auswählen",
            start_dir,
            ICON_FILE_DIALOG_FILTER,
        )
        if selected:
            self.settings.setValue("last_icon_dir", str(Path(selected).parent))
            self.icon_path_input.setText(selected)

    def _open_pyico_dialog(self) -> None:
        """Opens the integrated pyIco icon editor and populates the icon field with the created file."""
        current_icon = self.icon_path_input.text().strip()
        initial_path = Path(current_icon) if current_icon and Path(current_icon).is_file() else None
        suggested_name = self.name_input.text().strip() or "icon"

        dialog = PyIcoDialog(
            parent=self,
            suggested_name=suggested_name,
            initial_image_path=initial_path,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.exported_icon_path is not None:
            saved_path = str(dialog.exported_icon_path)
            unchanged = self.icon_path_input.text().strip() == saved_path
            self.icon_path_input.setText(saved_path)
            if unchanged:
                self._on_icon_path_changed(saved_path)
            self.statusBar().showMessage(
                f"Icon mit pyIco erstellt und übernommen: {saved_path}",
                5000,
            )

    def _clear_app_icon(self):
        """Clears the selected optional application icon."""
        self.icon_path_input.clear()

    def _on_icon_path_changed(self, text: str):
        """Validates the selected icon path and updates the preview thumbnail."""
        cleaned = text.strip()
        self.icon_clear_btn.setEnabled(bool(cleaned))

        if not cleaned:
            self.icon_preview_label.setPixmap(QPixmap())
            self.icon_preview_label.setText("🖼️")
            self.icon_error_label.setVisible(False)
            self._update_summary()
            return

        is_valid, error_msg = validate_icon_path(cleaned)
        if not is_valid:
            self.icon_preview_label.setPixmap(QPixmap())
            self.icon_preview_label.setText("⚠")
            self.icon_error_label.setText(f"⚠ {error_msg}")
            self.icon_error_label.setVisible(True)
            self._update_summary()
            return

        image = load_best_qimage(Path(cleaned), target_size=64)
        if not image.isNull():
            pixmap = QPixmap.fromImage(image).scaled(
                26,
                26,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
            self.icon_preview_label.setText("")
            self.icon_preview_label.setPixmap(pixmap)
        else:
            self.icon_preview_label.setPixmap(QPixmap())
            self.icon_preview_label.setText("🖼️")
        self.icon_error_label.setVisible(False)
        self._update_summary()

    # ── Generierung & Abbruch ───────────────────────────────────────────────

    def _collect_context(self) -> dict:
        """Collects the configuration and template options into a context dictionary."""
        self._drop_foreign_gitlab_token()
        self._drop_foreign_github_token()
        name = self.name_input.text().strip()
        template_id = self.template_combo.currentData() or ""
        template_meta = self.template_manager.templates.get(template_id, {})
        license_val = self.license_combo.currentText()
        if license_val == "Keine":
            license_val = ""

        context = {
            "project_name": name,
            "project_slug": name.lower().replace("-", "_").replace(" ", "_"),
            "description": self.desc_input.text().strip(),
            "language": template_meta.get("language", ""),
            "author": self.author_input.text().strip(),
            "author_email": self.email_input.text().strip(),
            "license": license_val,
            "enable_readme_badges": (
                self.readme_badges_cb.isChecked()
                if hasattr(self, "readme_badges_cb")
                else True
            ),
            "app_icon_path": self.icon_path_input.text().strip() if hasattr(self, "icon_path_input") else "",
            "custom_scripts": self._get_custom_scripts_dict(),
            "enable_git_hooks": self.git_hooks_enable_cb.isChecked(),
            "enable_git_tags": self.git_tags_enable_cb.isChecked() if hasattr(self, "git_tags_enable_cb") else False,
            "enable_smart_tests": self.git_smart_tests_cb.isChecked() if hasattr(self, "git_smart_tests_cb") else True,
            "enable_renew_tag_on_push": self.git_renew_tag_cb.isChecked() if hasattr(self, "git_renew_tag_cb") else False,
            "test_cmd": self.git_test_cmd_input.text().strip() if (hasattr(self, "git_custom_test_cb") and self.git_custom_test_cb.isChecked()) else None,
            "enable_build_exe": self.git_build_exe_cb.isChecked() if hasattr(self, "git_build_exe_cb") else False,
            "build_cmd": self.git_build_cmd_input.text().strip() if (hasattr(self, "git_build_exe_cb") and self.git_build_exe_cb.isChecked()) else None,
            "artifact_pattern": self.git_artifact_pattern_input.text().strip() if (hasattr(self, "git_artifact_pattern_input") and (self.git_build_exe_cb.isChecked() or self.git_deploy_artifact_cb.isChecked())) else None,
            "enable_deploy_artifact": self.git_deploy_artifact_cb.isChecked() if hasattr(self, "git_deploy_artifact_cb") else False,
            "external_repo": self.git_external_repo_input.text().strip() if (hasattr(self, "git_deploy_artifact_cb") and self.git_deploy_artifact_cb.isChecked()) else None,
            "external_repo_branch": self.git_external_branch_input.text().strip() if (hasattr(self, "git_deploy_artifact_cb") and self.git_deploy_artifact_cb.isChecked()) else None,
            "external_repo_dir": self.git_external_dir_input.text().strip() if (hasattr(self, "git_deploy_artifact_cb") and self.git_deploy_artifact_cb.isChecked()) else None,
            "enable_markdown_lint": self.git_markdown_lint_cb.isChecked() if hasattr(self, "git_markdown_lint_cb") else True,
            "markdown_lint_cmd": self.git_markdown_lint_cmd_input.text().strip() if (hasattr(self, "git_markdown_lint_cb") and self.git_markdown_lint_cb.isChecked() and self.git_markdown_lint_cmd_input.text().strip()) else None,
            "enable_json_lint": self.git_json_lint_cb.isChecked() if hasattr(self, "git_json_lint_cb") else True,
            "json_lint_cmd": self.git_json_lint_cmd_input.text().strip() if (hasattr(self, "git_json_lint_cb") and self.git_json_lint_cb.isChecked() and self.git_json_lint_cmd_input.text().strip()) else None,
            "enable_yaml_lint": self.git_yaml_lint_cb.isChecked() if hasattr(self, "git_yaml_lint_cb") else False,
            "yaml_lint_cmd": self.git_yaml_lint_cmd_input.text().strip() if (hasattr(self, "git_yaml_lint_cb") and self.git_yaml_lint_cb.isChecked() and self.git_yaml_lint_cmd_input.text().strip()) else None,
            "enable_lint_gate": self.git_lint_gate_cb.isChecked() if hasattr(self, "git_lint_gate_cb") else False,
            "lint_cmd": self.git_lint_cmd_input.text().strip() if (hasattr(self, "git_lint_gate_cb") and self.git_lint_gate_cb.isChecked() and self.git_lint_cmd_input.text().strip()) else None,
            "selected_git_hooks": [
                h_id for h_id, cb in self.hook_checkboxes.items() if cb.isChecked()
            ],
            "enable_agent_configs": self.agent_configs_enable_cb.isChecked(),
            "selected_agent_rules": [
                r_id for r_id, cb in self.agent_rule_checkboxes.items() if cb.isChecked()
            ],
            "selected_agent_skills": [
                s_id for s_id, cb in self.agent_skill_checkboxes.items() if cb.isChecked()
            ],
            "default_branch": self.default_branch_input.text().strip() or "main",
            "gitlab": {
                "enabled": self.remote_gitlab_rb.isChecked(),
                "url": self.gitlab_url_input.text().strip(),
                "token": self.gitlab_token_input.text().strip(),
                "namespace": self.gitlab_namespace_input.text().strip(),
                "visibility": self.gitlab_visibility_combo.currentData(),
                "work_branch": self.gitlab_work_branch_input.text().strip(),
                "create_mr": self.gitlab_mr_cb.isChecked(),
                "use_ssh": self.gitlab_ssh_cb.isChecked(),
            },
            "github": {
                "enabled": self.remote_github_rb.isChecked(),
                "url": self.github_url_input.text().strip() or "https://github.com",
                "token": self.github_token_input.text().strip(),
                "owner": self.github_owner_input.text().strip(),
                "visibility": self.github_visibility_combo.currentData(),
                "work_branch": self.github_work_branch_input.text().strip(),
                "create_pr": self.github_pr_cb.isChecked(),
                "use_ssh": self.github_ssh_cb.isChecked(),
            },
        }

        for opt_id, cb in self.option_checkboxes.items():
            context[opt_id] = cb.isChecked()
        for opt_id, combo in self.option_selects.items():
            context[opt_id] = combo.currentData()
        for opt_id, line_edit in self.option_texts.items():
            context[opt_id] = line_edit.text().strip() or line_edit.placeholderText().strip()

        return context

    def _check_pyqt6_warning(self, context: dict) -> bool:
        """
        Warns the user before creating or previewing a project with PyQt6 due to GPLv3 Copyleft restrictions.
        Offers switching to PySide6 (LGPLv3) or continuing.
        Returns True to proceed, False to cancel.
        """
        if context.get("framework") == "pyqt6":
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Lizenz-Warnung: PyQt6 (GPLv3)")
            box.setText("<h3>⚠️ Wichtiger Lizenz-Hinweis zu PyQt6</h3>")
            box.setInformativeText(
                "Sie haben <b>PyQt6</b> als GUI-Framework ausgewählt.<br><br>"
                "<b>Rechtliche Konsequenz (GPLv3 Copyleft):</b><br>"
                "• Wenn Sie PyQt6 verwenden, <i>muss</i> Ihr gesamter Projekt-Quellcode ebenfalls als Open Source unter der GPLv3 bereitgestellt werden.<br>"
                "• Für proprietäre oder kommerzielle Closed-Source-Software ist eine kostenpflichtige Lizenz von Riverbank Computing erforderlich.<br><br>"
                "<b>Empfohlene Alternative:</b> <b>PySide6 (Qt for Python)</b>.<br>"
                "PySide6 ist das offizielle Binding von <i>The Qt Company</i> unter der flexiblen <b>LGPLv3</b> und darf ohne Lizenzkosten auch für proprietäre Software genutzt werden.<br><br>"
                "Möchten Sie stattdessen zum offiziellen PySide6 wechseln?"
            )
            switch_btn = box.addButton("Zu PySide6 wechseln (Empfohlen)", QMessageBox.ActionRole)
            continue_btn = box.addButton("Trotzdem mit PyQt6 fortfahren", QMessageBox.ActionRole)
            cancel_btn = box.addButton("Abbrechen", QMessageBox.RejectRole)
            box.setDefaultButton(switch_btn)

            box.exec()
            clicked = box.clickedButton()
            if clicked == cancel_btn:
                self.statusBar().showMessage("Vorgang abgebrochen.", 3000)
                return False
            elif clicked == switch_btn:
                if "framework" in self.option_selects:
                    combo = self.option_selects["framework"]
                    idx = combo.findData("pyside6")
                    if idx >= 0:
                        combo.setCurrentIndex(idx)
                context["framework"] = "pyside6"
                self.statusBar().showMessage("Zu PySide6 gewechselt.", 3000)
                return True
            else:
                return True
        return True

    def _show_preview(self):
        """Generates an in-memory virtual preview and opens the preview dialog."""
        template_id = self.template_combo.currentData()
        if not template_id:
            QMessageBox.warning(self, "Vorlage fehlt", "Bitte wähle zuerst eine Vorlage aus.")
            return

        context = self._collect_context()
        if not context["project_name"]:
            context["project_name"] = "preview_project"
            context["project_slug"] = "preview_project"

        icon_raw = context.get("app_icon_path", "")
        if icon_raw:
            icon_valid, icon_err = validate_icon_path(icon_raw)
            if not icon_valid:
                QMessageBox.warning(self, "Ungültiges App-Icon", icon_err)
                return

        if not self._check_pyqt6_warning(context):
            return

        try:
            files_map = self.generator.preview(template_id, context)
            dialog = PreviewDialog(files_map, self)
            dialog.exec()
        except Exception as e:
            QMessageBox.critical(
                self, "Fehler bei der Vorschau", f"Konnte Vorschau nicht berechnen:\n{e}"
            )

    def _start_generation(self):
        name = self.name_input.text().strip()
        base_path_str = self.path_input.text().strip()
        template_id = self.template_combo.currentData()

        if not name or not base_path_str or not template_id:
            self.log_view.append("Fehler: Bitte Name, Pfad und Vorlage angeben.")
            self.statusBar().showMessage("Fehler: Unvollständige Eingaben.", 3000)
            return

        if not _VALID_NAME.match(name):
            self.log_view.append(
                "Fehler: Ungültiger Projektname. "
                "Nur Buchstaben, Ziffern, - und _ erlaubt, muss mit Buchstabe beginnen."
            )
            self.statusBar().showMessage("Fehler: Ungültiger Projektname.", 3000)
            return

        target_dir = Path(base_path_str) / name
        if target_dir.exists() and any(target_dir.iterdir()):
            self.log_view.append(f"Fehler: '{target_dir}' existiert bereits und ist nicht leer.")
            QMessageBox.warning(
                self,
                "Zielordner nicht leer",
                f"Das Verzeichnis '{target_dir}' existiert bereits und ist nicht leer.\n"
                "Bitte wähle einen anderen Namen oder leere das Verzeichnis."
            )
            return

        context = self._collect_context()

        icon_raw = context.get("app_icon_path", "")
        if icon_raw:
            icon_valid, icon_err = validate_icon_path(icon_raw)
            if not icon_valid:
                self.log_view.append(f"Fehler: Ungültiges App-Icon – {icon_err}")
                QMessageBox.warning(self, "Ungültiges App-Icon", icon_err)
                return

        gitlab_cfg = context["gitlab"]
        if gitlab_cfg["enabled"]:
            if not gitlab_cfg["url"] or not gitlab_cfg["token"]:
                QMessageBox.warning(
                    self, "GitLab-Angaben fehlen",
                    "Für die GitLab-Anbindung werden URL und Access Token benötigt\n"
                    "(Tab „GitLab, Git-Hooks & Agenten“)."
                )
                return
            self._save_gitlab_settings()

        github_cfg = context["github"]
        if github_cfg["enabled"]:
            if not github_cfg["token"]:
                QMessageBox.warning(
                    self, "GitHub-Angaben fehlen",
                    "Für die GitHub-Anbindung wird ein Access Token benötigt\n"
                    "(Tab „Git-Remote, Git-Hooks & Agenten“)."
                )
                return
            self._save_github_settings()

        # Check for PyQt6 license warning
        if not self._check_pyqt6_warning(context):
            return

        # Update UI states for running generation
        self.run_btn.setEnabled(False)
        self.preview_btn.setEnabled(False)
        self.new_project_btn.setEnabled(False)
        self.new_project_action.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("✖  Abbrechen")
        self.launcher_widget.setVisible(False)
        self._last_project_context = {
            "project_name": name,
            "description": context.get("description", ""),
            "template_id": template_id,
            "language": context.get("language", ""),
        }
        self.log_view.clear()
        self.log_view.append(f"Starte Initialisierung von '{name}'...")
        self.statusBar().showMessage(f"Erstelle Projekt '{name}'...", 0)

        self.worker = GenerateWorker(self.generator, target_dir, template_id, context)
        self.worker.log_signal.connect(self.log_view.append)
        self.worker.finished_signal.connect(self._on_generation_finished)
        self.worker.start()

    def _cancel_generation(self):
        """Cancels running background generation."""
        if self.worker and self.worker.isRunning():
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setText("Breche ab...")
            self.log_view.append("⏳ Abbruch angefordert...")
            self.worker.cancel()

    def _on_generation_finished(
        self, ok: bool, target_dir_str: str, was_cancelled: bool, problems: list | None = None
    ):
        """Handles completion of generation worker."""
        self.run_btn.setEnabled(self.tool_statuses.get("git", False))
        self.preview_btn.setEnabled(True)
        self.new_project_btn.setEnabled(True)
        self.new_project_action.setEnabled(True)
        self.cancel_btn.setVisible(False)

        if was_cancelled:
            self.statusBar().showMessage("Vorgang abgebrochen.", 4000)
            self.launcher_widget.setVisible(False)
            QMessageBox.information(
                self,
                "Vorgang abgebrochen",
                "Die Initialisierung wurde wie gewünscht abgebrochen."
            )
        elif ok and problems:
            self._last_target_dir = target_dir_str
            count = len(problems)
            self.log_view.append(
                f"\n⚠ Projekt angelegt, aber {count} Schritt(e) sind fehlgeschlagen: {target_dir_str}"
            )
            for problem in problems:
                self.log_view.append(f"   ✖ {problem}")
            self.log_view.append("   Details zu jedem Fehler stehen weiter oben im Log.")
            self.launcher_widget.setVisible(True)
            self.statusBar().showMessage(f"Projekt mit {count} Fehler(n) angelegt in {target_dir_str}", 0)
            QMessageBox.warning(
                self,
                "Projekt mit Fehlern angelegt",
                f"Das Projekt wurde angelegt, aber {count} Schritt(e) sind fehlgeschlagen:\n\n"
                + "\n".join(f"• {p}" for p in problems)
                + f"\n\n{target_dir_str}",
            )
        elif ok:
            self._last_target_dir = target_dir_str
            self.log_view.append(f"\n✔ Projekt erfolgreich erstellt: {target_dir_str}")
            self.launcher_widget.setVisible(True)
            self.statusBar().showMessage(f"Projekt erfolgreich erstellt in {target_dir_str}", 6000)
            auto_target = (
                self.auto_open_combo.currentData() if hasattr(self, "auto_open_combo") else "none"
            ) or "none"
            if auto_target != "none":
                self._execute_launch(auto_target, auto=True)
            else:
                QMessageBox.information(
                    self,
                    "Projekt erstellt",
                    f"✔ Projekt erfolgreich initialisiert!\n\n{target_dir_str}",
                )
        else:
            self.log_view.append("\n✖ Initialisierung fehlgeschlagen. Siehe Log oben.")
            self.statusBar().showMessage("Fehler bei der Initialisierung.", 5000)
            self.launcher_widget.setVisible(False)

    def reset_for_new_project(self) -> None:
        """Resets all non-persisted project inputs to startup defaults and focuses project name."""
        if self.worker is not None and self.worker.isRunning():
            return

        # Tab 1: Project metadata (keep persisted path_input untouched)
        self.name_input.clear()
        self.desc_input.clear()
        self._clear_app_icon()

        # Tab 1: Template & options (always rebuild even if already on empty-project)
        default_idx = self.template_combo.findData("empty-project")
        if default_idx < 0:
            default_idx = 0
        if self.template_combo.count() > 0:
            self.template_combo.blockSignals(True)
            self.template_combo.setCurrentIndex(default_idx)
            self.template_combo.blockSignals(False)
        self._on_template_changed()

        # Tab 2: Git-hooks & push pipeline options (non-persisted; restore _init_ui defaults)
        self.git_hooks_enable_cb.setChecked(True)
        self._populate_git_hooks()
        self.git_tags_enable_cb.setChecked(True)
        self.git_smart_tests_cb.setChecked(True)
        self.git_renew_tag_cb.setChecked(False)

        self.git_custom_test_cb.setChecked(False)
        self.git_test_cmd_input.clear()
        self.git_test_cmd_input.setEnabled(False)

        self.git_build_exe_cb.setChecked(False)
        self.git_build_cmd_input.clear()
        self.git_build_cmd_input.setEnabled(False)
        self.git_artifact_pattern_input.clear()
        self.git_artifact_pattern_input.setEnabled(False)

        self.git_deploy_artifact_cb.setChecked(False)
        self.git_external_repo_input.clear()
        self.git_external_repo_input.setEnabled(False)
        self.git_external_branch_input.clear()
        self.git_external_branch_input.setEnabled(False)
        self.git_external_dir_input.clear()
        self.git_external_dir_input.setEnabled(False)

        self.git_markdown_lint_cb.setChecked(True)
        self.git_markdown_lint_cmd_input.clear()
        self.git_markdown_lint_cmd_input.setEnabled(True)

        self.git_json_lint_cb.setChecked(True)
        self.git_json_lint_cmd_input.clear()
        self.git_json_lint_cmd_input.setEnabled(True)

        self.git_yaml_lint_cb.setChecked(False)
        self.git_yaml_lint_cmd_input.clear()
        self.git_yaml_lint_cmd_input.setEnabled(False)

        self.git_lint_gate_cb.setChecked(False)
        self.git_lint_cmd_input.clear()
        self.git_lint_cmd_input.setEnabled(False)

        # Tab 2: Agent configs (rules/skills were already reset by _on_template_changed)
        self.agent_configs_enable_cb.setChecked(True)

        # Tab 3: Draft script inputs (keep persisted author, email, and license untouched)
        self.script_name_input.clear()
        self.script_cmd_input.clear()

        # Right panel & session state (keep persisted auto_open_combo untouched)
        self._last_target_dir = ""
        self._last_project_context = {}
        self.launcher_widget.setVisible(False)
        self.log_view.clear()
        self._update_summary()

        # Reset scroll positions, switch to first tab, and focus project name input
        for tab_idx in range(self.tabs.count()):
            tab_widget = self.tabs.widget(tab_idx)
            if isinstance(tab_widget, QScrollArea):
                tab_widget.verticalScrollBar().setValue(0)
        self.tabs.setCurrentIndex(0)
        self.name_input.setFocus(Qt.OtherFocusReason)
        self.statusBar().showMessage("Bereit für ein neues Projekt.", 3000)

    # ── GitLab ──────────────────────────────────────────────────────────────

    def _on_remote_provider_changed(self):
        is_gl = self.remote_gitlab_rb.isChecked()
        is_gh = self.remote_github_rb.isChecked()
        self.gitlab_container.setVisible(is_gl)
        self.github_container.setVisible(is_gh)
        if is_gl:
            self._load_gitlab_token()
        elif is_gh:
            self._load_github_token()
        self._update_summary()

    def _bind_gitlab_token(self, _text: str = ""):
        """Remembers which server the token in the field was entered or loaded for."""
        self._gitlab_token_origin = _server_origin(self.gitlab_url_input.text())

    def _drop_foreign_gitlab_token(self):
        """Clears the token if the URL now points to another server than the one it belongs to."""
        origin = _server_origin(self.gitlab_url_input.text())
        if not origin or origin == self._gitlab_token_origin:
            return
        if self._gitlab_token_origin and self.gitlab_token_input.text().strip():
            self.gitlab_token_input.clear()
            self.statusBar().showMessage(
                "Server geändert: Das bisherige GitLab-Token wurde aus dem Feld entfernt.", 6000
            )
        self._gitlab_token_origin = origin

    def _load_gitlab_token(self):
        self._drop_foreign_gitlab_token()
        url = self.gitlab_url_input.text().strip()
        if url and not self.gitlab_token_input.text().strip():
            self.gitlab_token_input.setText(load_gitlab_token(url, **self._token_scope()))

    def _save_gitlab_settings(self):
        self._drop_foreign_gitlab_token()
        self.settings.setValue("gitlab_enabled", self.remote_gitlab_rb.isChecked())
        self.settings.setValue("gitlab_url", self.gitlab_url_input.text().strip())
        self.settings.setValue("gitlab_namespace", self.gitlab_namespace_input.text().strip())
        self.settings.setValue("gitlab_visibility", self.gitlab_visibility_combo.currentData())
        self.settings.setValue("default_branch", self.default_branch_input.text().strip() or "main")
        self.settings.setValue("gitlab_work_branch", self.gitlab_work_branch_input.text().strip())
        self.settings.setValue("gitlab_create_mr", self.gitlab_mr_cb.isChecked())
        self.settings.setValue("gitlab_use_ssh", self.gitlab_ssh_cb.isChecked())
        self.settings.setValue("gitlab_save_token", self.gitlab_save_token_cb.isChecked())
        url = self.gitlab_url_input.text().strip()
        token = self.gitlab_token_input.text().strip()
        if url and token and self.gitlab_save_token_cb.isChecked():
            if not save_gitlab_token(url, token, **self._token_scope()):
                self.statusBar().showMessage("Hinweis: Token konnte nicht im Anmeldeinformationsspeicher abgelegt werden.", 5000)
        elif url and not self.gitlab_save_token_cb.isChecked():
            delete_gitlab_token(url, **self._token_scope())

    def _test_gitlab_connection(self):
        self._load_gitlab_token()
        url = self.gitlab_url_input.text().strip()
        token = self.gitlab_token_input.text().strip()
        if not url or not token:
            QMessageBox.warning(self, "GitLab", "Bitte GitLab-URL und Access Token eintragen.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            client = GitLabClient(url, token, timeout=10)
            user = client.current_user()
            msg = f"✔ Angemeldet als {user.get('name')} (@{user.get('username')})."
            namespace = self.gitlab_namespace_input.text().strip()
            if namespace:
                client.get_namespace_id(namespace)
                msg += f"\n✔ Gruppe '{namespace}' gefunden."
        except GitLabError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "GitLab-Verbindung fehlgeschlagen", str(e))
            return
        QApplication.restoreOverrideCursor()
        self._save_gitlab_settings()
        QMessageBox.information(self, "GitLab-Verbindung", msg)

    # ── GitHub ──────────────────────────────────────────────────────────────

    def _bind_github_token(self, _text: str = ""):
        """Remembers which server the token in the field was entered or loaded for."""
        self._github_token_origin = _server_origin(self.github_url_input.text() or "https://github.com")

    def _drop_foreign_github_token(self):
        """Clears the token if the URL now points to another server than the one it belongs to."""
        origin = _server_origin(self.github_url_input.text().strip() or "https://github.com")
        if origin == self._github_token_origin:
            return
        if self._github_token_origin and self.github_token_input.text().strip():
            self.github_token_input.clear()
            self.statusBar().showMessage(
                "Server geändert: Das bisherige GitHub-Token wurde aus dem Feld entfernt.", 6000
            )
        self._github_token_origin = origin

    def _load_github_token(self):
        self._drop_foreign_github_token()
        raw_url = self.github_url_input.text().strip() or "https://github.com"
        if not self.github_token_input.text().strip():
            token = load_github_token(raw_url, **self._token_scope())
            if token:
                self.github_token_input.setText(token)

    def _save_github_settings(self):
        self._drop_foreign_github_token()
        url = self.github_url_input.text().strip() or "https://github.com"

        self.settings.setValue("github_enabled", self.remote_github_rb.isChecked())
        self.settings.setValue("github_url", url)
        self.settings.setValue("github_owner", self.github_owner_input.text().strip())
        self.settings.setValue("github_visibility", self.github_visibility_combo.currentData())
        self.settings.setValue("github_work_branch", self.github_work_branch_input.text().strip())
        self.settings.setValue("github_create_pr", self.github_pr_cb.isChecked())
        self.settings.setValue("github_use_ssh", self.github_ssh_cb.isChecked())
        self.settings.setValue("github_save_token", self.github_save_token_cb.isChecked())
        self.settings.sync()
        token = self.github_token_input.text().strip()
        if url and token and self.github_save_token_cb.isChecked():
            if not save_github_token(url, token, **self._token_scope()):
                self.statusBar().showMessage("Hinweis: GitHub-Token konnte nicht im Anmeldeinformationsspeicher abgelegt werden.", 5000)
        elif url and not self.github_save_token_cb.isChecked():
            delete_github_token(url, **self._token_scope())

    def _test_github_connection(self):
        self._load_github_token()
        url = self.github_url_input.text().strip() or "https://github.com"

        token = self.github_token_input.text().strip()
        if not token:
            QMessageBox.warning(self, "GitHub", "Bitte ein GitHub Personal Access Token eintragen.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        contents_missing = False
        try:
            client = GitHubClient(url, token, timeout=10)
            user = client.current_user() or {}
            user_login = user.get("login", "")
            user_name = user.get("name") or user_login
            msg = f"✔ Erfolgreich angemeldet als {user_name} (@{user_login})."
            owner = self.github_owner_input.text().strip()
            probe_owner = ""
            if owner:
                if owner.lower() == user_login.lower() or (user.get("name") and owner.lower() == user.get("name", "").lower()):
                    msg += f"\n✔ Verwende persönlichen Account '@{user_login}'."
                elif not re.match(r'^[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$', owner):
                    msg += f"\nℹ️ '{owner}' ist ein Anzeigename (kein GitHub-Organisations-Handle).\nRepositories werden unter deinem persönlichen Account '@{user_login}' angelegt."
                else:
                    try:
                        org_info = client._request("GET", f"/orgs/{client._enc(owner)}")
                        probe_owner = org_info.get("login", owner)
                        msg += f"\n✔ Organisation '{probe_owner}' gefunden und zugänglich."
                    except GitHubError as org_err:
                        msg += f"\n⚠️ Organisation '{owner}' konnte nicht verifiziert werden: {org_err}"
            else:
                msg += f"\n✔ Repositories werden unter deinem persönlichen Account '@{user_login}' angelegt."

            if token.startswith("github_pat_"):
                contents_ok = client.probe_contents_read_access(probe_owner)
                if contents_ok is False:
                    contents_missing = True
                    msg += (
                        "\n⚠️ Fine-Grained PAT: Keine Leseberechtigung für Repository-Contents erkannt.\n"
                        "Für automatische Pull Requests wird unter Repository permissions "
                        "'Contents: Read-only' (oder 'Read and write') sowie 'Pull requests: Read and write' benötigt."
                    )
                elif contents_ok is True:
                    msg += "\n✔ Fine-Grained PAT: 'Contents'-Lesezugriff vorhanden."
                else:
                    msg += (
                        "\nℹ️ Fine-Grained PAT erkannt – bitte sicherstellen, dass 'Administration: Read and write', "
                        "'Contents: Read-only' (oder 'Read and write') und 'Pull requests: Read and write' aktiv sind."
                    )
        except GitHubError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "GitHub-Verbindung fehlgeschlagen", str(e))
            return
        QApplication.restoreOverrideCursor()
        self._save_github_settings()
        if contents_missing:
            QMessageBox.warning(self, "GitHub-Verbindung", msg)
        else:
            QMessageBox.information(self, "GitHub-Verbindung", msg)

    # ── Dateimanager & Launcher ─────────────────────────────────────────────

    def _on_auto_open_changed(self):
        """Persists the selected post-creation transfer target and refreshes the summary."""
        if hasattr(self, "auto_open_combo"):
            self.settings.setValue("auto_open_target", self.auto_open_combo.currentData() or "none")
        self._update_summary()

    def _copy_to_qt_clipboard(self, text: str) -> bool:
        """Copies text into the Qt application clipboard."""
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return False
        clipboard.setText(text)
        return True

    def _execute_launch(self, target_id: str, *, auto: bool = False) -> LaunchResult | None:
        """Launches or transfers the last generated project to the specified target."""
        if not self._last_target_dir:
            return None

        ctx = self._last_project_context
        result = launch_project(
            target_id,
            Path(self._last_target_dir),
            project_name=ctx.get("project_name", ""),
            description=ctx.get("description", ""),
            template_id=ctx.get("template_id", ""),
            language=ctx.get("language", ""),
            clipboard_callback=self._copy_to_qt_clipboard,
        )
        if result.ok:
            if auto:
                self.log_view.append(f"↪ {result.message}")
            self.statusBar().showMessage(result.message, 5000)
        else:
            self.log_view.append(f"⚠ {result.message}")
            self.statusBar().showMessage(result.message, 6000)
            if not auto:
                QMessageBox.warning(self, "Öffnen fehlgeschlagen", result.message)
        return result

    def _open_in_explorer(self):
        self._execute_launch("explorer", auto=False)

    def _open_in_antigravity(self):
        self._execute_launch("antigravity", auto=False)

    def _open_in_claude_desktop(self):
        self._execute_launch("claude-desktop", auto=False)

    def _open_in_claude_web(self):
        self._execute_launch("claude-web", auto=False)

    def _open_in_vscode(self):
        self._execute_launch("vscode", auto=False)

    def _open_in_cursor(self):
        self._execute_launch("cursor", auto=False)

    def _open_in_android_studio(self):
        self._execute_launch("android-studio", auto=False)

    def _open_in_godot(self):
        self._execute_launch("godot", auto=False)

    def _open_in_terminal(self):
        self._execute_launch("terminal", auto=False)

    def _open_directory(self, path: Path):
        """Opens a folder in the native platform file manager."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ── Dialoge für Retrofit & Template-Erstellung ──────────────────────────

    def _show_retrofit_dialog(self):
        dialog = RetrofitDialog(self.template_manager, self)
        dialog.exec()

    def _show_create_template_dialog(self):
        dialog = CreateTemplateDialog(self.template_manager, self)
        dialog.exec()
        self._reload_templates()

    def _open_ai_advisor(self):
        """Opens the AI advisor dialog to help the user choose language, template, and project name."""
        available_templates = []
        for t_id, meta in self.template_manager.templates.items():
            available_templates.append({
                "id": t_id,
                "name": meta.get("name", t_id),
                "language": meta.get("language", "Universal"),
                "description": meta.get("description", ""),
                "recommended_tools": meta.get("recommended_tools", []),
            })

        dialog = AiAdvisorDialog(available_templates, parent=self)
        if dialog.exec() and dialog.selected_advice:
            advice = dialog.selected_advice
            if advice.project_name:
                self.name_input.setText(advice.project_name)
            if advice.description:
                self.desc_input.setText(advice.description)

            if advice.recommended_template_id:
                idx = self.template_combo.findData(advice.recommended_template_id)
                if idx >= 0:
                    self.template_combo.setCurrentIndex(idx)

            self.tabs.setCurrentIndex(0)
            self.statusBar().showMessage(
                f"✨ KI-Empfehlung übernommen: {advice.project_name or 'Projekt'} ({advice.recommended_template_id})",
                5000,
            )
            self.log_view.append(
                f"✨ KI-Entscheidungshilfe übernommen: {advice.project_name} "
                f"[{advice.recommended_template_id}] ({advice.recommended_language})"
            )

    # ── Über-Dialog ─────────────────────────────────────────────────────────

    def _show_about_dialog(self):
        QMessageBox.about(
            self,
            "Über Project Scaffolder",
            "<h3>Project Scaffolder</h3>"
            "<p>Ein modernes Werkzeug zur Initialisierung von Programmierprojekten mit Jinja2-Vorlagen.</p>"
            "<p><b>Funktionen:</b></p>"
            "<ul>"
            "<li>Unterstützt Python (CLI, FastAPI, GUI, Game, TUI), Rust (CLI, GUI, Game), Node/TypeScript, Web, Ghostscript WASM, Go, C# (.NET/Unity), Godot 4 (GDScript/C#), C++ (JUCE VST) und Android (Kotlin & Jetpack Compose)</li>"
            "<li>Optimierte Pipeline: uv init → uv venv → git init mit Git-Hooks (SemVer, Conventional Commits)</li>"
            "<li>Modulare Generierung von Coding-Agent-Regeln und Skills (.agents/ & AGENTS.md)</li>"
            "<li>Interaktive Live-Vorschau: Virtuelle Dateistruktur und Syntax-Inhalte vor der Erstellung prüfen</li>"
            "<li>IDE- & Quickstart-Launcher: Direktes Öffnen in Antigravity IDE, Android Studio, Godot Editor, Claude Desktop, Claude.ai, VS Code, Cursor oder im Terminal</li>"
            "<li>Retrofit-Modus: Git-Hooks & Agent-Regeln nachträglich in bestehende Repos einbinden</li>"
            "<li>Vorlagen-Ersteller: Eigene Vorlagen direkt aus bestehenden Projekten ableiten</li>"
            "<li>Headless CLI-Modus (--list, --preview, --gui)</li>"
            "<li>Vollbildmodus (F11) und Fenstermodus mit Dark-Theme</li>"
            "</ul>"
            "<p>© 2026 Daniel Rösch</p>"
        )


if __name__ == "__main__":
    sys.exit(launch_gui(sys.argv))