"""Discovery, command resolution, PATH refresh, and execution for missing CLI tools."""

from dataclasses import dataclass
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from typing import Callable

from py_project_init.core.subprocess_utils import hidden_subprocess_kwargs


@dataclass(frozen=True)
class InstallMethod:
    """Represents a concrete package manager or script installation option for a tool."""

    id: str
    label: str
    command: list[str]
    required_binary: str


@dataclass(frozen=True)
class ToolInfo:
    """Metadata and fallback paths for a CLI tool checked by the application."""

    tool_id: str
    display_name: str
    description: str
    download_url: str
    windows_fallback_dirs: tuple[str, ...] = ()


TOOL_CATALOG: dict[str, ToolInfo] = {
    "git": ToolInfo(
        tool_id="git",
        display_name="Git",
        description="Versionsverwaltung (erforderlich für alle Projektvorlagen).",
        download_url="https://git-scm.com/downloads",
        windows_fallback_dirs=(
            r"C:\Program Files\Git\cmd",
            r"C:\Program Files\Git\bin",
        ),
    ),
    "uv": ToolInfo(
        tool_id="uv",
        display_name="uv (Python Paketmanager)",
        description="Schneller Python-Paket- und Umgebungsmanager (benötigt für Python-Vorlagen).",
        download_url="https://docs.astral.sh/uv/getting-started/installation/",
        windows_fallback_dirs=(
            r"~\.local\bin",
            r"~\.cargo\bin",
        ),
    ),
    "cargo": ToolInfo(
        tool_id="cargo",
        display_name="Rust & Cargo (rustup)",
        description="Rust-Toolchain & Build-System (benötigt für Rust CLI, GUI und Game).",
        download_url="https://rustup.rs/",
        windows_fallback_dirs=(r"~\.cargo\bin",),
    ),
    "npm": ToolInfo(
        tool_id="npm",
        display_name="Node.js & npm",
        description="JavaScript/TypeScript-Laufzeit und Paketmanager (benötigt für Node, Web, VS Code- & Browser-Erweiterungen).",
        download_url="https://nodejs.org/",
        windows_fallback_dirs=(r"C:\Program Files\nodejs",),
    ),
    "go": ToolInfo(
        tool_id="go",
        display_name="Go (Golang)",
        description="Go-Compiler und Modul-Werkzeuge (benötigt für Go-Anwendungen).",
        download_url="https://go.dev/dl/",
        windows_fallback_dirs=(r"C:\Program Files\Go\bin",),
    ),
    "dotnet": ToolInfo(
        tool_id="dotnet",
        display_name=".NET SDK",
        description=".NET-SDK & CLI (benötigt für C#-/.NET-Anwendungen).",
        download_url="https://dotnet.microsoft.com/download",
        windows_fallback_dirs=(r"C:\Program Files\dotnet",),
    ),
    "cmake": ToolInfo(
        tool_id="cmake",
        display_name="CMake",
        description="Plattformübergreifendes Build-System (benötigt für C/C++- und CMake-Projekte).",
        download_url="https://cmake.org/download/",
        windows_fallback_dirs=(r"C:\Program Files\CMake\bin",),
    ),
    "java": ToolInfo(
        tool_id="java",
        display_name="Java / JDK (Temurin 17)",
        description="Java Development Kit 17 (benötigt für Android- und Gradle-Builds).",
        download_url="https://adoptium.net/",
        windows_fallback_dirs=(
            r"%JAVA_HOME%\bin",
            r"C:\Program Files\Eclipse Adoptium\jdk-17\bin",
            r"C:\Program Files\Android\Android Studio\jbr\bin",
        ),
    ),
    "adb": ToolInfo(
        tool_id="adb",
        display_name="Android Platform Tools (adb)",
        description="Android Debug Bridge zur Geräte- und Emulator-Verbindung (benötigt für Android-Apps).",
        download_url="https://developer.android.com/tools/releases/platform-tools",
        windows_fallback_dirs=(
            r"%LOCALAPPDATA%\Android\Sdk\platform-tools",
            r"%ANDROID_HOME%\platform-tools",
            r"%ANDROID_SDK_ROOT%\platform-tools",
        ),
    ),
    "godot": ToolInfo(
        tool_id="godot",
        display_name="Godot Engine (4.x)",
        description="Open-Source 2D/3D Game-Engine (benötigt für Godot-Spieleprojekte).",
        download_url="https://godotengine.org/download/",
        windows_fallback_dirs=(
            r"%LOCALAPPDATA%\Programs\Godot",
            r"%LOCALAPPDATA%\Microsoft\WinGet\Links",
            r"C:\Program Files\Godot",
            r"~\scoop\shims",
        ),
    ),
}

_WINDOWS_WINGET_PACKAGES: dict[str, str] = {
    "git": "Git.Git",
    "uv": "astral-sh.uv",
    "cargo": "Rustlang.Rustup",
    "npm": "OpenJS.NodeJS.LTS",
    "go": "GoLang.Go",
    "dotnet": "Microsoft.DotNet.SDK.9",
    "cmake": "Kitware.CMake",
    "java": "EclipseAdoptium.Temurin.17.JDK",
    "adb": "Google.PlatformTools",
    "godot": "GodotEngine.GodotEngine",
}

_WINDOWS_SCOOP_PACKAGES: dict[str, str] = {
    "git": "git",
    "uv": "uv",
    "cargo": "rustup",
    "npm": "nodejs-lts",
    "go": "go",
    "dotnet": "dotnet-sdk",
    "cmake": "cmake",
    "java": "temurin17-jdk",
    "adb": "adb",
    "godot": "godot",
}

_WINDOWS_CHOCO_PACKAGES: dict[str, str] = {
    "git": "git",
    "uv": "uv",
    "cargo": "rustup.install",
    "npm": "nodejs-lts",
    "go": "golang",
    "dotnet": "dotnet-sdk",
    "cmake": "cmake",
    "java": "temurin17",
    "adb": "adb",
    "godot": "godot",
}

_MACOS_BREW_PACKAGES: dict[str, str] = {
    "git": "git",
    "uv": "uv",
    "cargo": "rustup",
    "npm": "node",
    "go": "go",
    "dotnet": "dotnet-sdk",
    "cmake": "cmake",
    "java": "openjdk@17",
    "adb": "android-platform-tools",
    "godot": "godot",
}

_LINUX_APT_PACKAGES: dict[str, str] = {
    "git": "git",
    "npm": "nodejs npm",
    "go": "golang-go",
    "dotnet": "dotnet-sdk-9.0",
    "cmake": "cmake",
    "java": "openjdk-17-jdk",
    "adb": "adb",
}

_LINUX_DNF_PACKAGES: dict[str, str] = {
    "git": "git",
    "npm": "nodejs npm",
    "go": "golang",
    "dotnet": "dotnet-sdk-9.0",
    "cmake": "cmake",
    "java": "java-17-openjdk-devel",
    "adb": "android-tools",
    "godot": "godot",
}


def get_tool_info(tool_id: str) -> ToolInfo:
    """Returns catalog metadata for a known tool or a generic German fallback."""
    if tool_id in TOOL_CATALOG:
        return TOOL_CATALOG[tool_id]
    return ToolInfo(
        tool_id=tool_id,
        display_name=tool_id,
        description=f"CLI-Werkzeug '{tool_id}' für zugehörige Projektvorlagen.",
        download_url=f"https://www.google.com/search?q={tool_id}+install",
    )


def get_available_install_methods(
    tool_id: str,
    platform: str | None = None,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> list[InstallMethod]:
    """Builds and filters supported installation methods available on the current system."""
    plat = (platform or sys.platform).lower()
    candidates: list[InstallMethod] = []

    if plat.startswith("win"):
        if tool_id in _WINDOWS_WINGET_PACKAGES:
            pkg_id = _WINDOWS_WINGET_PACKAGES[tool_id]
            candidates.append(
                InstallMethod(
                    id="winget",
                    label=f"winget (Empfohlen) – {pkg_id}",
                    command=[
                        "winget",
                        "install",
                        "--id",
                        pkg_id,
                        "--exact",
                        "--accept-package-agreements",
                        "--accept-source-agreements",
                    ],
                    required_binary="winget",
                )
            )
        if tool_id in _WINDOWS_SCOOP_PACKAGES:
            pkg = _WINDOWS_SCOOP_PACKAGES[tool_id]
            candidates.append(
                InstallMethod(
                    id="scoop",
                    label=f"Scoop – {pkg}",
                    command=["scoop", "install", pkg],
                    required_binary="scoop",
                )
            )
        if tool_id in _WINDOWS_CHOCO_PACKAGES:
            pkg = _WINDOWS_CHOCO_PACKAGES[tool_id]
            choco_cmd = (
                ["choco", "install", "cmake", "--installargs", "ADD_CMAKE_TO_PATH=System", "-y"]
                if tool_id == "cmake"
                else ["choco", "install", pkg, "-y"]
            )
            candidates.append(
                InstallMethod(
                    id="choco",
                    label=f"Chocolatey – {pkg}",
                    command=choco_cmd,
                    required_binary="choco",
                )
            )
        if tool_id == "uv":
            candidates.append(
                InstallMethod(
                    id="powershell",
                    label="Offizielles PowerShell-Skript (astral.sh)",
                    command=[
                        "powershell",
                        "-ExecutionPolicy",
                        "ByPass",
                        "-Command",
                        "irm https://astral.sh/uv/install.ps1 | iex",
                    ],
                    required_binary="powershell",
                )
            )
    elif plat == "darwin":
        if tool_id in _MACOS_BREW_PACKAGES:
            pkg = _MACOS_BREW_PACKAGES[tool_id]
            candidates.append(
                InstallMethod(
                    id="brew",
                    label=f"Homebrew – {pkg}",
                    command=["brew", "install", pkg],
                    required_binary="brew",
                )
            )
    else:
        if tool_id == "uv":
            candidates.append(
                InstallMethod(
                    id="sh",
                    label="Offizielles Shell-Skript (astral.sh)",
                    command=["sh", "-c", "curl -LsSf https://astral.sh/uv/install.sh | sh"],
                    required_binary="sh",
                )
            )
        elif tool_id == "cargo":
            candidates.append(
                InstallMethod(
                    id="sh",
                    label="Offizielles rustup-Skript (rustup.rs)",
                    command=["sh", "-c", "curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y"],
                    required_binary="sh",
                )
            )

        use_sudo = bool(which_fn("sudo"))
        prefix = ["sudo"] if use_sudo else []

        if tool_id in _LINUX_APT_PACKAGES:
            pkgs = _LINUX_APT_PACKAGES[tool_id].split()
            candidates.append(
                InstallMethod(
                    id="apt",
                    label=f"APT (apt-get) – {' '.join(pkgs)}",
                    command=[*prefix, "apt-get", "install", "-y", *pkgs],
                    required_binary="apt-get",
                )
            )
        if tool_id in _LINUX_DNF_PACKAGES:
            pkgs = _LINUX_DNF_PACKAGES[tool_id].split()
            candidates.append(
                InstallMethod(
                    id="dnf",
                    label=f"DNF – {' '.join(pkgs)}",
                    command=[*prefix, "dnf", "install", "-y", *pkgs],
                    required_binary="dnf",
                )
            )

    return [method for method in candidates if bool(which_fn(method.required_binary))]


def format_command(command: list[str]) -> str:
    """Formats an argv command list for read-only display in the UI."""
    if sys.platform == "win32":
        return subprocess.list2cmdline(command)
    return shlex.join(command)


def _append_missing_path_entries(entries: list[str]) -> None:
    """Appends non-empty, existing, and not-yet-present directories to os.environ['PATH']."""
    current_raw = os.environ.get("PATH", "")
    current_parts = [p for p in current_raw.split(os.pathsep) if p]

    if sys.platform == "win32":
        seen = {os.path.normcase(os.path.normpath(p)) for p in current_parts}
    else:
        seen = {os.path.normpath(p) for p in current_parts}

    added: list[str] = []
    for raw_entry in entries:
        expanded = os.path.expandvars(os.path.expanduser(raw_entry.strip()))
        if not expanded:
            continue
        norm = os.path.normpath(expanded)
        key = os.path.normcase(norm) if sys.platform == "win32" else norm
        if key not in seen and Path(norm).is_dir():
            seen.add(key)
            added.append(norm)

    if added:
        os.environ["PATH"] = os.pathsep.join([*current_parts, *added])


def refresh_process_path() -> None:
    """Refreshes os.environ['PATH'] from registry/standard locations so new tools are detected."""
    candidates: list[str] = []

    if sys.platform == "win32":
        try:
            import winreg

            reg_locations = (
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                (winreg.HKEY_CURRENT_USER, r"Environment"),
            )
            for root, subkey in reg_locations:
                try:
                    with winreg.OpenKey(root, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, "Path")
                        if isinstance(val, str):
                            candidates.extend(p for p in val.split(";") if p.strip())
                except OSError:
                    continue
        except ImportError:
            pass

        for info in TOOL_CATALOG.values():
            candidates.extend(info.windows_fallback_dirs)
    else:
        candidates.extend([
            "~/.cargo/bin",
            "~/.local/bin",
            "/usr/local/go/bin",
            "/usr/local/bin",
            "/opt/homebrew/bin",
            "~/Library/Android/sdk/platform-tools",
            "~/Android/Sdk/platform-tools",
        ])

    _append_missing_path_entries(candidates)


def run_tool_install(
    command: list[str],
    log_callback: Callable[[str], None],
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[bool, int]:
    """Executes an installation command, streaming output lines and supporting cancellation."""
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **hidden_subprocess_kwargs(),
    )

    try:
        if proc.stdout is not None:
            for raw_line in proc.stdout:
                if is_cancelled and is_cancelled():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise InterruptedError("Installation durch Benutzer abgebrochen.")

                # Strip carriage-return spinner fragments and ignore blank spinner ticks
                cleaned = raw_line.replace("\r", "\n").splitlines()
                for part in cleaned:
                    stripped = part.strip()
                    if stripped and stripped not in {"-", "\\", "|", "/"}:
                        log_callback(part.rstrip())

        while proc.poll() is None:
            if is_cancelled and is_cancelled():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise InterruptedError("Installation durch Benutzer abgebrochen.")
            try:
                proc.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                continue

        rc = proc.returncode if proc.returncode is not None else -1
        return (rc == 0, rc)
    finally:
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
