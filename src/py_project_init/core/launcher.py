"""Cross-platform launcher helpers for opening newly created projects in IDEs, Claude, Explorer, and terminals."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from py_project_init.core.subprocess_utils import hidden_subprocess_kwargs

CLAUDE_WEB_PROJECTS_URL = "https://claude.ai/projects"
_BRIEF_MAX_CHARS = 4000
_BRIEF_IGNORED_ENTRIES = {".git", ".venv", "__pycache__", "node_modules"}


@dataclass(frozen=True)
class LaunchTarget:
    """Metadata describing a post-creation open/transfer target."""

    id: str
    label: str
    short_label: str
    tooltip: str


@dataclass(frozen=True)
class LaunchResult:
    """Outcome of a project launch or transfer action."""

    ok: bool
    message: str
    detail: str = ""


POST_CREATE_TARGETS: tuple[LaunchTarget, ...] = (
    LaunchTarget(
        id="none",
        label="Kein automatisches Öffnen",
        short_label="Keine",
        tooltip="Nach der Projekterstellung nur das Protokoll und die Aktionsleiste anzeigen.",
    ),
    LaunchTarget(
        id="explorer",
        label="📂 Im Explorer öffnen",
        short_label="Explorer",
        tooltip="Öffnet den neuen Projektordner im Dateimanager.",
    ),
    LaunchTarget(
        id="antigravity",
        label="🚀 Antigravity IDE (neues Fenster)",
        short_label="Antigravity IDE",
        tooltip="Öffnet den neuen Projektordner in einem neuen Fenster der Antigravity IDE.",
    ),
    LaunchTarget(
        id="claude-desktop",
        label="🤖 Claude Desktop (lokaler Ordner)",
        short_label="Claude Desktop",
        tooltip="Startet eine neue Claude-Desktop-Code-Session im neuen Projektordner.",
    ),
    LaunchTarget(
        id="claude-web",
        label="🌐 Claude.ai Projekt (Browser + Kontext)",
        short_label="Claude.ai Projekt",
        tooltip="Öffnet claude.ai/projects im Browser und kopiert den Projektkontext in die Zwischenablage.",
    ),
    LaunchTarget(
        id="vscode",
        label="💻 VS Code (neues Fenster)",
        short_label="VS Code",
        tooltip="Öffnet den neuen Projektordner in einem neuen VS-Code-Fenster.",
    ),
    LaunchTarget(
        id="cursor",
        label="⚡ Cursor (neues Fenster)",
        short_label="Cursor",
        tooltip="Öffnet den neuen Projektordner in einem neuen Cursor-Fenster.",
    ),
    LaunchTarget(
        id="android-studio",
        label="📱 Android Studio",
        short_label="Android Studio",
        tooltip="Öffnet den neuen Projektordner in Android Studio.",
    ),
    LaunchTarget(
        id="godot",
        label="🎮 Godot Editor",
        short_label="Godot Editor",
        tooltip="Öffnet den neuen Projektordner im Godot Engine Editor.",
    ),
    LaunchTarget(
        id="terminal",
        label="🖥 Terminal",
        short_label="Terminal",
        tooltip="Öffnet ein Terminal im neuen Projektordner.",
    ),
)

POST_CREATE_TARGETS_BY_ID: dict[str, LaunchTarget] = {
    target.id: target for target in POST_CREATE_TARGETS
}

CLI_OPEN_CHOICES: tuple[str, ...] = (
    "explorer",
    "antigravity",
    "claude-desktop",
    "claude-web",
    "vscode",
    "cursor",
    "android-studio",
    "godot",
    "terminal",
)


def _popen_gui_or_cli(executable: str, args: list[str]) -> None:
    """Launches a GUI or CLI wrapper executable without flashing a console window."""
    if sys.platform == "win32":
        if executable.lower().endswith((".cmd", ".bat")):
            cmd_line = subprocess.list2cmdline([executable, *args])
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            kwargs: dict[str, int] = {"creationflags": creationflags} if creationflags else {}
            subprocess.Popen(f'cmd.exe /d /s /c "{cmd_line}"', **kwargs)
            return
        subprocess.Popen([executable, *args], shell=False)
        return

    subprocess.Popen([executable, *args])


def _open_uri(uri: str) -> None:
    """Opens a custom URI or file path using the native OS handler."""
    if sys.platform == "win32":
        os.startfile(uri)  # type: ignore[attr-defined]
        return
    if sys.platform == "darwin":
        subprocess.Popen(["open", uri])
        return
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", uri])
        return
    webbrowser.open(uri)


def _resolve_windows_wrapper_exe(found_path: str, exe_name: str) -> str:
    """Returns the sibling GUI executable when PATH resolves to a bin/*.cmd wrapper on Windows."""
    path_obj = Path(found_path)
    if sys.platform == "win32" and path_obj.suffix.lower() in {".cmd", ".bat"}:
        sibling_exe = path_obj.parent.parent / exe_name
        if sibling_exe.is_file():
            return str(sibling_exe)
    return found_path


def find_antigravity_ide_executable() -> str | None:
    """Finds the Antigravity IDE executable or CLI launcher across platforms."""
    candidates = ["antigravity-ide"]
    if sys.platform != "win32":
        candidates.append("antigravity")

    for name in candidates:
        found = shutil.which(name)
        if found:
            return _resolve_windows_wrapper_exe(found, "Antigravity IDE.exe")

    if sys.platform == "win32":
        roots = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Antigravity IDE",
            Path(os.environ.get("ProgramFiles", "")) / "Antigravity IDE",
        ]
        for root in roots:
            if not str(root):
                continue
            for rel in (Path("Antigravity IDE.exe"), Path("bin") / "antigravity-ide.cmd"):
                candidate = root / rel
                if candidate.is_file():
                    return str(candidate)
    elif sys.platform == "darwin":
        mac_candidates = [
            Path("/Applications/Antigravity IDE.app/Contents/Resources/app/bin/antigravity-ide"),
            Path.home() / "Applications/Antigravity IDE.app/Contents/Resources/app/bin/antigravity-ide",
        ]
        for candidate in mac_candidates:
            if candidate.is_file():
                return str(candidate)

    return None


def find_android_studio_executable() -> str | None:
    """Finds the Android Studio executable or CLI launcher across platforms."""
    if sys.platform == "win32":
        candidates = ["studio64.exe", "studio.exe", "studio.cmd", "studio.bat", "android-studio"]
    else:
        candidates = ["studio", "android-studio", "studio.sh"]

    for name in candidates:
        found = shutil.which(name)
        if found:
            return _resolve_windows_wrapper_exe(found, "studio64.exe")

    if sys.platform == "win32":
        win_candidates = [
            Path(os.environ.get("ProgramFiles", "")) / "Android" / "Android Studio" / "bin" / "studio64.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Android" / "Android Studio" / "bin" / "studio64.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Android Studio" / "bin" / "studio64.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "JetBrains" / "Toolbox" / "scripts" / "studio.cmd",
        ]
        for candidate in win_candidates:
            if str(candidate) and candidate.is_file():
                return _resolve_windows_wrapper_exe(str(candidate), "studio64.exe")
    elif sys.platform == "darwin":
        mac_candidates = [
            Path("/Applications/Android Studio.app/Contents/MacOS/studio"),
            Path.home() / "Applications/Android Studio.app/Contents/MacOS/studio",
        ]
        for candidate in mac_candidates:
            if candidate.is_file():
                return str(candidate)
    else:
        linux_candidates = [
            Path("/opt/android-studio/bin/studio.sh"),
            Path("/opt/android-studio/bin/studio"),
            Path("/usr/local/android-studio/bin/studio.sh"),
            Path.home() / ".local" / "share" / "JetBrains" / "Toolbox" / "scripts" / "studio",
        ]
        for candidate in linux_candidates:
            if candidate.is_file():
                return str(candidate)

    return None


def find_godot_executable() -> str | None:
    """Finds the Godot Engine 4 executable across platforms, preferring GUI binaries on Windows."""
    if sys.platform == "win32":
        candidates = ["godot4.exe", "godot.exe", "godot4", "godot"]
    else:
        candidates = ["godot4", "godot"]

    for name in candidates:
        found = shutil.which(name)
        if found:
            return _resolve_windows_wrapper_exe(found, "godot.exe")

    if sys.platform == "win32":
        fallback_dirs = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Godot",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links",
            Path(os.environ.get("ProgramFiles", "")) / "Godot",
            Path.home() / "scoop" / "shims",
        ]
        for folder in fallback_dirs:
            if not str(folder) or not folder.is_dir():
                continue
            for exact_name in ("godot4.exe", "godot.exe"):
                candidate = folder / exact_name
                if candidate.is_file():
                    return str(candidate)
            matches = sorted(p for p in folder.glob("Godot*.exe") if p.is_file())
            if matches:
                gui_matches = [p for p in matches if "console" not in p.stem.lower()]
                return str(gui_matches[0] if gui_matches else matches[0])
    elif sys.platform == "darwin":
        mac_candidates = [
            Path("/Applications/Godot.app/Contents/MacOS/Godot"),
            Path("/Applications/Godot_mono.app/Contents/MacOS/Godot"),
            Path.home() / "Applications/Godot.app/Contents/MacOS/Godot",
            Path.home() / "Applications/Godot_mono.app/Contents/MacOS/Godot",
        ]
        for candidate in mac_candidates:
            if candidate.is_file():
                return str(candidate)
    else:
        linux_candidates = [
            Path("/usr/bin/godot4"),
            Path("/usr/bin/godot"),
            Path("/usr/local/bin/godot4"),
            Path("/usr/local/bin/godot"),
            Path.home() / ".local" / "bin" / "godot4",
            Path.home() / ".local" / "bin" / "godot",
        ]
        for candidate in linux_candidates:
            if candidate.is_file():
                return str(candidate)

    return None


def is_claude_desktop_available() -> bool:
    """Checks whether Claude Desktop (or its claude:// protocol handler) is installed."""
    if sys.platform == "win32":
        try:
            import winreg

            for root, subkey in (
                (winreg.HKEY_CLASSES_ROOT, "claude"),
                (winreg.HKEY_CURRENT_USER, r"Software\Classes\claude"),
            ):
                try:
                    with winreg.OpenKey(root, subkey):
                        return True
                except OSError:
                    continue
        except ImportError:
            pass

        if shutil.which("claude-desktop") or shutil.which("claude-desktop.exe"):
            return True

        local_appdata = os.environ.get("LOCALAPPDATA", "")
        if local_appdata:
            win_candidates = [
                Path(local_appdata) / "AnthropicClaude" / "claude.exe",
                Path(local_appdata) / "Programs" / "claude" / "Claude.exe",
            ]
            if any(p.is_file() for p in win_candidates):
                return True
        return False

    if sys.platform == "darwin":
        return any(
            p.exists()
            for p in (
                Path("/Applications/Claude.app"),
                Path.home() / "Applications" / "Claude.app",
            )
        )

    return bool(shutil.which("claude-desktop"))


def build_claude_desktop_uri(target_dir: Path) -> str:
    """Builds the claude://code/new deep link pointing to the target folder."""
    resolved = str(target_dir.resolve())
    encoded_folder = urllib.parse.quote(resolved, safe="")
    return f"claude://code/new?folder={encoded_folder}"


def build_claude_project_brief(
    target_dir: Path,
    *,
    project_name: str = "",
    description: str = "",
    template_id: str = "",
    language: str = "",
) -> str:
    """Builds a compact Markdown project brief suitable for pasting into Claude.ai Projects."""
    resolved = target_dir.resolve()
    title = project_name.strip() or resolved.name

    lines: list[str] = [f"# Projekt: {title}", ""]
    if description.strip():
        lines.append(f"- **Beschreibung:** {description.strip()}")
    if template_id.strip():
        lines.append(f"- **Vorlage:** `{template_id.strip()}`")
    if language.strip():
        lines.append(f"- **Sprache:** {language.strip()}")
    lines.append(f"- **Lokaler Pfad:** `{resolved}`")

    entries: list[str] = []
    if resolved.is_dir():
        for child in sorted(resolved.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if child.name in _BRIEF_IGNORED_ENTRIES:
                continue
            suffix = "/" if child.is_dir() else ""
            entries.append(f"- `{child.name}{suffix}`")
            if len(entries) >= 25:
                break

    if entries:
        lines.extend(["", "## Projektstruktur (Top-Level)", *entries])

    brief = "\n".join(lines)

    for doc_name in ("AGENTS.md", "README.md"):
        doc_path = resolved / doc_name
        if not doc_path.is_file():
            continue
        try:
            doc_text = doc_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not doc_text:
            continue

        section_header = f"\n\n## Auszug aus {doc_name}\n\n"
        remaining = _BRIEF_MAX_CHARS - len(brief) - len(section_header)
        if remaining <= 80:
            break
        excerpt = doc_text[:remaining]
        if len(doc_text) > remaining:
            excerpt = excerpt.rstrip() + "\n..."
        brief += section_header + excerpt

    if len(brief) > _BRIEF_MAX_CHARS:
        brief = brief[: _BRIEF_MAX_CHARS - 3].rstrip() + "..."
    return brief


def copy_text_to_clipboard(text: str) -> bool:
    """Best-effort clipboard copy via OS command-line tools without raising."""
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["clip"],
                input=text.encode("utf-16-le"),
                check=True,
                **hidden_subprocess_kwargs(),
            )
            return True
        if sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
            return True
        for cmd in (
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        ):
            if shutil.which(cmd[0]):
                subprocess.run(cmd, input=text.encode("utf-8"), check=True)
                return True
    except Exception:
        return False
    return False


def _validate_target_dir(target_dir: Path) -> LaunchResult | None:
    if not target_dir.is_dir():
        return LaunchResult(False, f"Zielordner nicht gefunden: {target_dir}")
    return None


def open_in_explorer(target_dir: Path) -> LaunchResult:
    """Opens the project directory in the native file explorer."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    try:
        _open_uri(str(target_dir.resolve()))
        return LaunchResult(True, "Im Explorer geöffnet.", str(target_dir.resolve()))
    except Exception as exc:
        return LaunchResult(False, f"Konnte Explorer nicht öffnen: {exc}")


def open_in_antigravity(target_dir: Path) -> LaunchResult:
    """Opens the project directory in a new Antigravity IDE window."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    executable = find_antigravity_ide_executable()
    if not executable:
        return LaunchResult(
            False,
            "Antigravity IDE wurde nicht gefunden. Bitte installieren Sie die Antigravity IDE "
            "oder fügen Sie 'antigravity-ide' zum PATH hinzu.",
        )
    try:
        resolved = str(target_dir.resolve())
        _popen_gui_or_cli(executable, ["--new-window", resolved])
        return LaunchResult(True, "In neuem Antigravity-IDE-Fenster geöffnet.", resolved)
    except Exception as exc:
        return LaunchResult(False, f"Konnte Antigravity IDE nicht starten: {exc}")


def open_in_claude_desktop(target_dir: Path) -> LaunchResult:
    """Starts a new Claude Desktop local Code session in the project directory."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    if not is_claude_desktop_available():
        return LaunchResult(
            False,
            "Claude Desktop wurde auf diesem System nicht gefunden. "
            "Installieren Sie Claude Desktop (https://claude.ai/download) "
            "oder nutzen Sie alternativ 'Claude.ai Projekt'.",
        )
    try:
        uri = build_claude_desktop_uri(target_dir)
        _open_uri(uri)
        return LaunchResult(True, "In Claude Desktop (lokaler Ordner) geöffnet.", uri)
    except Exception as exc:
        return LaunchResult(False, f"Konnte Claude Desktop nicht starten: {exc}")


def open_claude_web_project(
    target_dir: Path,
    *,
    project_name: str = "",
    description: str = "",
    template_id: str = "",
    language: str = "",
    clipboard_callback: Callable[[str], bool] | None = None,
) -> LaunchResult:
    """Copies the project brief to the clipboard and opens claude.ai/projects in the browser."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    brief = build_claude_project_brief(
        target_dir,
        project_name=project_name,
        description=description,
        template_id=template_id,
        language=language,
    )
    copied = clipboard_callback(brief) if clipboard_callback is not None else copy_text_to_clipboard(brief)
    try:
        opened = webbrowser.open(CLAUDE_WEB_PROJECTS_URL)
    except Exception as exc:
        return LaunchResult(False, f"Konnte Browser für Claude.ai nicht öffnen: {exc}")

    if not opened:
        return LaunchResult(
            False,
            f"Browser konnte nicht automatisch gestartet werden. Bitte öffnen Sie {CLAUDE_WEB_PROJECTS_URL} manuell.",
        )

    if copied:
        return LaunchResult(
            True,
            "Claude.ai Projekte im Browser geöffnet (Projektkontext in Zwischenablage kopiert).",
            CLAUDE_WEB_PROJECTS_URL,
        )
    return LaunchResult(
        True,
        "Claude.ai Projekte im Browser geöffnet (Zwischenablage konnte nicht beschrieben werden).",
        CLAUDE_WEB_PROJECTS_URL,
    )


def open_in_vscode(target_dir: Path) -> LaunchResult:
    """Opens the project directory in a new VS Code window."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    code_bin = shutil.which("code")
    if not code_bin:
        return LaunchResult(
            False,
            "Der Befehl 'code' wurde nicht in Ihrem System-PATH gefunden.\n"
            "Stellen Sie sicher, dass VS Code installiert und im PATH registriert ist.",
        )
    try:
        resolved = str(target_dir.resolve())
        _popen_gui_or_cli(code_bin, ["--new-window", resolved])
        return LaunchResult(True, "In neuem VS-Code-Fenster geöffnet.", resolved)
    except Exception as exc:
        return LaunchResult(False, f"Konnte VS Code nicht starten: {exc}")


def open_in_cursor(target_dir: Path) -> LaunchResult:
    """Opens the project directory in a new Cursor window."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    cursor_bin = shutil.which("cursor")
    if not cursor_bin:
        return LaunchResult(
            False,
            "Der Befehl 'cursor' wurde nicht in Ihrem System-PATH gefunden.\n"
            "Stellen Sie sicher, dass Cursor installiert und im PATH registriert ist.",
        )
    try:
        resolved = str(target_dir.resolve())
        _popen_gui_or_cli(cursor_bin, ["--new-window", resolved])
        return LaunchResult(True, "In neuem Cursor-Fenster geöffnet.", resolved)
    except Exception as exc:
        return LaunchResult(False, f"Konnte Cursor nicht starten: {exc}")


def open_in_android_studio(target_dir: Path) -> LaunchResult:
    """Opens the project directory in Android Studio."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    executable = find_android_studio_executable()
    if not executable:
        return LaunchResult(
            False,
            "Android Studio wurde nicht gefunden. Bitte installieren Sie Android Studio "
            "oder fügen Sie den Launcher ('studio64.exe' / 'studio') zum PATH hinzu.",
        )
    try:
        resolved = str(target_dir.resolve())
        _popen_gui_or_cli(executable, [resolved])
        return LaunchResult(True, "In Android Studio geöffnet.", resolved)
    except Exception as exc:
        return LaunchResult(False, f"Konnte Android Studio nicht starten: {exc}")


def open_in_godot(target_dir: Path) -> LaunchResult:
    """Opens the project directory in the Godot Engine editor."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    executable = find_godot_executable()
    if not executable:
        return LaunchResult(
            False,
            "Godot Engine wurde nicht gefunden. Bitte installieren Sie Godot 4 "
            "oder fügen Sie 'godot' / 'godot4' zum PATH hinzu.",
        )
    try:
        resolved = str(target_dir.resolve())
        _popen_gui_or_cli(executable, ["--editor", "--path", resolved])
        return LaunchResult(True, "Im Godot Editor geöffnet.", resolved)
    except Exception as exc:
        return LaunchResult(False, f"Konnte Godot Editor nicht starten: {exc}")


def open_in_terminal(target_dir: Path) -> LaunchResult:
    """Opens a terminal session in the project directory."""
    invalid = _validate_target_dir(target_dir)
    if invalid:
        return invalid
    resolved = str(target_dir.resolve())
    try:
        if sys.platform == "win32":
            if shutil.which("wt"):
                subprocess.Popen(["wt", "-d", resolved])
            elif shutil.which("powershell"):
                subprocess.Popen(
                    ["powershell", "-NoExit", "-Command", f"Set-Location -LiteralPath '{resolved}'"]
                )
            else:
                subprocess.Popen(["cmd.exe", "/k", f'cd /d "{resolved}"'])
            return LaunchResult(True, "Terminal geöffnet.", resolved)

        if sys.platform == "darwin":
            subprocess.Popen(["open", "-a", "Terminal", resolved])
            return LaunchResult(True, "Terminal geöffnet.", resolved)

        for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "xterm"):
            if shutil.which(term):
                subprocess.Popen([term, "--working-directory", resolved])
                return LaunchResult(True, "Terminal geöffnet.", resolved)

        return LaunchResult(False, "Kein unterstützter Terminal-Emulator gefunden.")
    except Exception as exc:
        return LaunchResult(False, f"Konnte Terminal nicht öffnen: {exc}")


def launch_project(
    target: str,
    target_dir: Path,
    *,
    project_name: str = "",
    description: str = "",
    template_id: str = "",
    language: str = "",
    clipboard_callback: Callable[[str], bool] | None = None,
) -> LaunchResult:
    """Dispatches a post-creation launch/transfer action by target identifier."""
    normalized = (target or "none").strip().lower()
    if normalized == "none":
        return LaunchResult(True, "Kein automatisches Öffnen konfiguriert.")
    if normalized == "explorer":
        return open_in_explorer(target_dir)
    if normalized == "antigravity":
        return open_in_antigravity(target_dir)
    if normalized == "claude-desktop":
        return open_in_claude_desktop(target_dir)
    if normalized == "claude-web":
        return open_claude_web_project(
            target_dir,
            project_name=project_name,
            description=description,
            template_id=template_id,
            language=language,
            clipboard_callback=clipboard_callback,
        )
    if normalized == "vscode":
        return open_in_vscode(target_dir)
    if normalized == "cursor":
        return open_in_cursor(target_dir)
    if normalized == "android-studio":
        return open_in_android_studio(target_dir)
    if normalized == "godot":
        return open_in_godot(target_dir)
    if normalized == "terminal":
        return open_in_terminal(target_dir)
    return LaunchResult(False, f"Unbekanntes Ziel: '{target}'.")
