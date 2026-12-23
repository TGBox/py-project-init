import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py_project_init.core.tool_installer import (
    TOOL_CATALOG,
    _append_missing_path_entries,
    format_command,
    get_available_install_methods,
    get_tool_info,
    refresh_process_path,
    run_tool_install,
)
from py_project_init.ui.main_window import CHECKED_TOOLS


class TestToolInstaller(unittest.TestCase):
    def test_catalog_covers_all_checked_tools(self):
        """Ensures every tool in CHECKED_TOOLS has complete metadata in TOOL_CATALOG."""
        for tool in CHECKED_TOOLS:
            self.assertIn(tool, TOOL_CATALOG)
            info = get_tool_info(tool)
            self.assertEqual(info.tool_id, tool)
            self.assertTrue(info.display_name)
            self.assertTrue(info.description)
            self.assertTrue(info.download_url.startswith("https://"))

    def test_get_tool_info_unknown_fallback(self):
        """Ensures unknown tool IDs produce a valid German fallback ToolInfo."""
        info = get_tool_info("customtool")
        self.assertEqual(info.tool_id, "customtool")
        self.assertEqual(info.display_name, "customtool")
        self.assertIn("customtool", info.description)
        self.assertIn("customtool", info.download_url)

    def test_available_methods_windows(self):
        """Verifies winget, scoop, choco, and powershell methods are resolved and filtered on Windows."""
        available_bins = {"winget", "scoop", "choco", "powershell"}
        methods_uv = get_available_install_methods(
            "uv",
            platform="win32",
            which_fn=lambda name: f"C:\\bin\\{name}.exe" if name in available_bins else None,
        )
        method_ids = [m.id for m in methods_uv]
        self.assertEqual(method_ids, ["winget", "scoop", "choco", "powershell"])
        self.assertIn("astral-sh.uv", methods_uv[0].command)

        methods_go = get_available_install_methods(
            "go",
            platform="win32",
            which_fn=lambda name: "C:\\bin\\winget.exe" if name == "winget" else None,
        )
        self.assertEqual([m.id for m in methods_go], ["winget"])
        self.assertIn("GoLang.Go", methods_go[0].command)

        methods_cmake = get_available_install_methods(
            "cmake",
            platform="win32",
            which_fn=lambda name: "C:\\bin\\choco.exe" if name == "choco" else None,
        )
        self.assertEqual([m.id for m in methods_cmake], ["choco"])
        self.assertIn("ADD_CMAKE_TO_PATH=System", methods_cmake[0].command)

        methods_java = get_available_install_methods(
            "java",
            platform="win32",
            which_fn=lambda name: "C:\\bin\\winget.exe" if name == "winget" else None,
        )
        self.assertEqual([m.id for m in methods_java], ["winget"])
        self.assertIn("EclipseAdoptium.Temurin.17.JDK", methods_java[0].command)

        methods_adb = get_available_install_methods(
            "adb",
            platform="win32",
            which_fn=lambda name: "C:\\bin\\scoop.exe" if name == "scoop" else None,
        )
        self.assertEqual([m.id for m in methods_adb], ["scoop"])
        self.assertEqual(methods_adb[0].command, ["scoop", "install", "adb"])

        methods_godot_win = get_available_install_methods(
            "godot",
            platform="win32",
            which_fn=lambda name: f"C:\\bin\\{name}.exe" if name in {"winget", "scoop", "choco"} else None,
        )
        self.assertEqual([m.id for m in methods_godot_win], ["winget", "scoop", "choco"])
        self.assertIn("GodotEngine.GodotEngine", methods_godot_win[0].command)

    def test_available_methods_macos_and_linux_and_empty(self):
        """Verifies Homebrew on macOS, APT/DNF on Linux, and empty list when no manager exists."""
        mac_methods = get_available_install_methods(
            "go",
            platform="darwin",
            which_fn=lambda name: "/opt/homebrew/bin/brew" if name == "brew" else None,
        )
        self.assertEqual([m.id for m in mac_methods], ["brew"])
        self.assertEqual(mac_methods[0].command, ["brew", "install", "go"])

        mac_godot = get_available_install_methods(
            "godot",
            platform="darwin",
            which_fn=lambda name: "/opt/homebrew/bin/brew" if name == "brew" else None,
        )
        self.assertEqual([m.id for m in mac_godot], ["brew"])
        self.assertEqual(mac_godot[0].command, ["brew", "install", "godot"])

        linux_methods = get_available_install_methods(
            "cmake",
            platform="linux",
            which_fn=lambda name: f"/usr/bin/{name}" if name in {"apt-get", "sudo"} else None,
        )
        self.assertEqual([m.id for m in linux_methods], ["apt"])
        self.assertEqual(linux_methods[0].command, ["sudo", "apt-get", "install", "-y", "cmake"])

        linux_godot = get_available_install_methods(
            "godot",
            platform="linux",
            which_fn=lambda name: f"/usr/bin/{name}" if name in {"dnf", "apt-get", "sudo"} else None,
        )
        self.assertEqual([m.id for m in linux_godot], ["dnf"])
        self.assertEqual(linux_godot[0].command, ["sudo", "dnf", "install", "-y", "godot"])

        none_methods = get_available_install_methods(
            "go",
            platform="win32",
            which_fn=lambda _name: None,
        )
        self.assertEqual(none_methods, [])

    def test_format_command(self):
        """Verifies command formatting returns a readable non-empty string."""
        formatted = format_command(["winget", "install", "--id", "GoLang.Go"])
        self.assertIn("winget", formatted)
        self.assertIn("GoLang.Go", formatted)

    def test_run_tool_install_success_and_failure(self):
        """Tests streaming installation execution for success and non-zero exit codes."""
        logs: list[str] = []
        ok, rc = run_tool_install(
            [sys.executable, "-c", "print('installing...'); print('done')"],
            log_callback=logs.append,
        )
        self.assertTrue(ok)
        self.assertEqual(rc, 0)
        self.assertIn("installing...", logs)
        self.assertIn("done", logs)

        fail_logs: list[str] = []
        ok_fail, rc_fail = run_tool_install(
            [sys.executable, "-c", "import sys; print('boom'); sys.exit(2)"],
            log_callback=fail_logs.append,
        )
        self.assertFalse(ok_fail)
        self.assertEqual(rc_fail, 2)
        self.assertIn("boom", fail_logs)

    def test_run_tool_install_cancellation(self):
        """Tests that cancellation terminates the child process and raises InterruptedError."""
        logs: list[str] = []
        cancel_checks = 0

        def is_cancelled() -> bool:
            nonlocal cancel_checks
            cancel_checks += 1
            return cancel_checks >= 2

        with self.assertRaises(InterruptedError):
            run_tool_install(
                [
                    sys.executable,
                    "-c",
                    "import time, sys; print('step1', flush=True); time.sleep(0.05); print('step2', flush=True); time.sleep(5)",
                ],
                log_callback=logs.append,
                is_cancelled=is_cancelled,
            )

    def test_refresh_process_path_deduplicates(self):
        """Verifies _append_missing_path_entries and refresh_process_path do not add duplicate entries."""
        with tempfile.TemporaryDirectory() as td:
            dir_a = str(Path(td) / "bin_a")
            dir_b = str(Path(td) / "bin_b")
            Path(dir_a).mkdir()
            Path(dir_b).mkdir()

            with patch.dict(os.environ, {"PATH": dir_a}, clear=False):
                _append_missing_path_entries([dir_a, dir_b, str(Path(td) / "missing_dir")])
                parts = os.environ["PATH"].split(os.pathsep)
                self.assertEqual(parts.count(dir_a), 1)
                self.assertIn(dir_b, parts)
                self.assertNotIn(str(Path(td) / "missing_dir"), parts)

                # Calling refresh_process_path should run cleanly without duplicating PATH items
                refresh_process_path()
                parts_after = os.environ["PATH"].split(os.pathsep)
                self.assertEqual(parts_after.count(dir_a), 1)


if __name__ == "__main__":
    unittest.main()
