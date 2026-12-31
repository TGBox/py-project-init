"""Global pytest fixtures to prevent tests from mutating real user settings or credentials."""
import os
import sys
from pathlib import Path
from typing import Any

import pytest

# Qt's offscreen platform finds no fonts on Windows and then draws every character 12 px wide,
# which makes all layout tests meaningless. Must be set before QApplication is created.
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))


@pytest.fixture(autouse=True)
def isolate_persistent_storage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Redirects keyring calls to memory and non-INI MainWindow QSettings to a temp file."""
    # 1. Sandbox keyring module attributes so patch.dict("sys.modules", {"keyring": ...}) still works
    try:
        import keyring
        import keyring.errors

        memory_store: dict[tuple[str, str], str] = {}

        def _fake_get_password(service_name: str, username: str) -> str | None:
            return memory_store.get((service_name, username))

        def _fake_set_password(service_name: str, username: str, password: str) -> None:
            memory_store[(service_name, username)] = password

        def _fake_delete_password(service_name: str, username: str) -> None:
            key = (service_name, username)
            if key not in memory_store:
                raise keyring.errors.PasswordDeleteError("No such password in sandbox keyring")
            del memory_store[key]

        monkeypatch.setattr(keyring, "get_password", _fake_get_password)
        monkeypatch.setattr(keyring, "set_password", _fake_set_password)
        monkeypatch.setattr(keyring, "delete_password", _fake_delete_password)
    except ImportError:
        pass

    # 2. Redirect non-IniFormat QSettings calls in main_window to a temporary INI file
    try:
        from py_project_init.ui import main_window as main_window_mod

        real_qsettings = main_window_mod.QSettings
        sandbox_ini = str(tmp_path / "qsettings.ini")

        class _SandboxedQSettings:
            IniFormat = real_qsettings.IniFormat
            NativeFormat = real_qsettings.NativeFormat

            def __new__(cls, *args: Any, **kwargs: Any) -> Any:
                # Preserve explicit INI-file QSettings calls unchanged
                is_ini = (
                    (len(args) >= 2 and args[1] == real_qsettings.IniFormat)
                    or kwargs.get("format") == real_qsettings.IniFormat
                )
                if is_ini:
                    return real_qsettings(*args, **kwargs)
                return real_qsettings(sandbox_ini, real_qsettings.IniFormat)

        monkeypatch.setattr(main_window_mod, "QSettings", _SandboxedQSettings)
    except ImportError:
        pass
