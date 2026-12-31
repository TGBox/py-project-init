"""Locations of bundled and user-owned files for source and frozen (EXE) runs."""

import os
import sys
from pathlib import Path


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
