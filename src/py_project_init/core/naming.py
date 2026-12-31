"""Rules for project and script names shared by the GUI and the CLI."""

import re

# Device names that Windows never accepts as a file or folder name, with or without extension
_RESERVED_WINDOWS_NAMES = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{i}" for i in range(1, 10)]
    + [f"lpt{i}" for i in range(1, 10)]
)
_FORBIDDEN_PATH_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_SCRIPT_NAME = re.compile(r"[A-Za-z0-9_-]+")
_ENTRY_POINT = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*:[A-Za-z_]\w*(\.[A-Za-z_]\w*)*")


def is_reserved_windows_name(name: str) -> bool:
    """Returns True for names such as 'con' or 'nul.txt' that Windows reserves for devices."""
    return name.split(".")[0].strip().lower() in _RESERVED_WINDOWS_NAMES


def folder_name_error(name: str) -> str:
    """Returns a German error message if the name cannot be a folder name, else an empty string."""
    if is_reserved_windows_name(name):
        return f"„{name}“ ist unter Windows reserviert. Bitte einen anderen Namen wählen."
    if name in (".", "..") or _FORBIDDEN_PATH_CHARS.search(name):
        return f"„{name}“ ist kein gültiger Ordnername."
    return ""


def is_entry_point(command: str) -> bool:
    """Returns True for 'module:function', the only form allowed in [project.scripts]."""
    return bool(_ENTRY_POINT.fullmatch(command.strip()))


def split_entry_points(scripts: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """Separates scripts valid in [project.scripts] from those that would break the build."""
    valid: dict[str, str] = {}
    invalid: dict[str, str] = {}
    for name, command in scripts.items():
        ok = _SCRIPT_NAME.fullmatch(name) and is_entry_point(command)
        (valid if ok else invalid)[name] = command.strip()
    return valid, invalid
