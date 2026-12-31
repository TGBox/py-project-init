"""Tests for dynamic binary/package file properties across templates, spec, release script, and hooks."""

import ast
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from py_project_init.core.generator import TemplateManager
from py_project_init.core.icon_utils import compute_unity_icon_guid, write_project_icon_files
from py_project_init.core.release_script import render_release_script


def _find_git_bash() -> str | None:
    if sys.platform == "win32":
        for candidate in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
        ):
            if Path(candidate).is_file():
                return candidate
    return shutil.which("bash")


class TestBinaryMetadata(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.templates_dir = cls.base_dir / "templates"
        cls.assets_dir = cls.base_dir / "assets"
        cls.hooks_dir = cls.base_dir / "hooks"
        cls.sample_ico = cls.assets_dir / "ProjectScaffolder.ico"
        cls.manager = TemplateManager(cls.templates_dir)
        cls.bash = _find_git_bash()

    def _ctx(self, project_name: str = "MetaDemo", **overrides) -> dict:
        ctx = {
            "project_name": project_name,
            "project_slug": project_name.lower().replace("-", "_").replace(" ", "_"),
            "description": "Beschreibung für Metadaten-Test",
            "author": "Jane Doe",
            "author_email": "jane@example.invalid",
            "license": "MIT",
            "enable_git_hooks": False,
            "enable_agent_configs": False,
            "default_branch": "main",
            "gitlab": {"enabled": False},
            "github": {"enabled": False},
        }
        ctx.update(overrides)
        return ctx

    def test_project_scaffolder_spec_builds_valid_version_info(self) -> None:
        """Executes _build_version_info from ProjectScaffolder.spec and validates VSVersionInfo."""
        if sys.platform != "win32":
            self.skipTest("Windows VSVersionInfo is win32-specific.")
        spec_path = self.base_dir / "ProjectScaffolder.spec"
        tree = ast.parse(spec_path.read_text(encoding="utf-8"), filename=str(spec_path))
        fn_node = next(
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_build_version_info"
        )
        mod = ast.Module(body=[fn_node], type_ignores=[])
        import tomllib

        ns = {
            "datetime": datetime.datetime,
            "Path": Path,
            "re": re,
            "sys": sys,
            "tomllib": tomllib,
        }
        exec(compile(mod, str(spec_path), "exec"), ns)
        orig_cwd = os.getcwd()
        try:
            os.chdir(self.base_dir)
            info = ns["_build_version_info"]()
        finally:
            os.chdir(orig_cwd)

        self.assertIsNotNone(info)
        self.assertGreater(len(info.toRaw()), 100)
        rendered = str(info)
        pyproject = tomllib.loads((self.base_dir / "pyproject.toml").read_text(encoding="utf-8"))
        version = pyproject["project"]["version"]
        author = pyproject["project"]["authors"][0]["name"]
        self.assertIn(f"ProductVersion', '{version}'", rendered)
        self.assertIn(f"CompanyName', '{author}'", rendered)
        self.assertIn("OriginalFilename', 'ProjectScaffolder.exe'", rendered)
        self.assertIn("ProductName', 'ProjectScaffolder'", rendered)

    def test_python_templates_build_py_renders_valid_vsversioninfo(self) -> None:
        """Verifies all 4 Python templates' src/build.py compile and generate parseable VSVersionInfo."""
        from PyInstaller.utils.win32.versioninfo import load_version_info_from_text_file

        for tid in ("python-cli", "python-gui", "python-game", "python-tui"):
            with self.subTest(template=tid), tempfile.TemporaryDirectory() as tmp:
                files = self.manager.preview(
                    tid,
                    self._ctx("PyMeta", description='Tool "Ümlaute" & Test', app_icon_path=str(self.sample_ico)),
                )
                self.assertIn("src/build.py", files)
                build_src = files["src/build.py"]["content"]
                code = compile(build_src, f"{tid}/src/build.py", "exec")
                ns: dict = {}
                exec(code, ns)

                pyproject = Path(tmp) / "pyproject.toml"
                pyproject.write_text(
                    '[project]\n'
                    'name = "PyMeta"\n'
                    'version = "2.4.7"\n'
                    'description = "Dynamic Desc"\n'
                    'authors = [{ name = "Alice", email = "alice@example.invalid" }]\n'
                    'license = { text = "Apache-2.0" }\n',
                    encoding="utf-8",
                )
                meta = ns["_load_project_metadata"](pyproject)
                self.assertEqual(meta["version"], "2.4.7")
                ver_text = ns["_render_version_info"](meta, "PyMeta.exe")
                ver_file = Path(tmp) / "ver.txt"
                ver_file.write_text(ver_text, encoding="utf-8")
                info = load_version_info_from_text_file(str(ver_file))
                self.assertGreater(len(info.toRaw()), 100)
                text = str(info)
                self.assertIn("2.4.7.0", text)
                self.assertIn("Alice", text)
                self.assertIn("Dynamic Desc", text)
                self.assertIn("Apache-2.0", text)
                self.assertIn("©", text)

        # python-tui omits src/build.py when release_script is disabled
        tui_off = self.manager.preview("python-tui", self._ctx("TuiOff", release_script=False))
        self.assertNotIn("src/build.py", tui_off)
        self.assertNotIn('"build": "src.build:main"', tui_off["pyproject.toml"]["content"])

    def test_rust_templates_always_emit_metadata_build_rs(self) -> None:
        """Verifies all 3 Rust templates include build.rs, winresource, and metadata with/without icon."""
        for tid in ("rust-cli", "rust-gui", "rust-game"):
            with self.subTest(template=tid, icon=False):
                files = self.manager.preview(tid, self._ctx("RustMeta"))
                self.assertIn("build.rs", files)
                cargo = files["Cargo.toml"]["content"]
                build_rs = files["build.rs"]["content"]
                self.assertIn('winresource = "0.1"', cargo)
                self.assertIn("authors =", cargo)
                self.assertIn('license = "MIT"', cargo)
                self.assertIn('"CompanyName", "Jane Doe"', build_rs)
                self.assertIn('"ProductName", "RustMeta"', build_rs)
                self.assertIn('"OriginalFilename", "RustMeta.exe"', build_rs)
                self.assertIn('"LegalCopyright"', build_rs)
                self.assertIn("(MIT)", build_rs)
                self.assertNotIn("set_icon(", build_rs)

            with self.subTest(template=tid, icon=True):
                files = self.manager.preview(
                    tid, self._ctx("RustMeta", app_icon_path=str(self.sample_ico))
                )
                self.assertIn('set_icon("assets/RustMeta.ico")', files["build.rs"]["content"])

    def test_go_app_winres_version_and_gitignore(self) -> None:
        """Verifies go-app winres.json validity, RT_GROUP_ICON, main.go version flag/field, and *.syso."""
        files_no_icon = self.manager.preview("go-app", self._ctx("GoMeta", app_type="cli"))
        self.assertIn("*.syso", files_no_icon[".gitignore"]["content"])
        self.assertIn('var version = "0.1.0"', files_no_icon["main.go"]["content"])
        self.assertIn('flag.Bool("version"', files_no_icon["main.go"]["content"])
        wr = json.loads(files_no_icon["winres/winres.json"]["content"])
        self.assertNotIn("RT_GROUP_ICON", wr)
        info = wr["RT_VERSION"]["#1"]["0000"]["info"]["0409"]
        self.assertEqual(info["CompanyName"], "Jane Doe")
        self.assertEqual(info["ProductName"], "GoMeta")
        self.assertEqual(info["OriginalFilename"], "GoMeta.exe")
        self.assertEqual(info["FileVersion"], "0.1.0.0")
        self.assertEqual(info["ProductVersion"], "0.1.0")
        self.assertIn("(MIT)", info["LegalCopyright"])

        files_icon = self.manager.preview(
            "go-app", self._ctx("GoMeta", app_type="service", app_icon_path=str(self.sample_ico))
        )
        wr_icon = json.loads(files_icon["winres/winres.json"]["content"])
        self.assertEqual(wr_icon["RT_GROUP_ICON"]["APP"]["0000"], "../assets/GoMeta.ico")
        self.assertIn('Version string `json:"version"`', files_icon["main.go"]["content"])

    def test_dotnet_app_csproj_metadata_xml(self) -> None:
        """Verifies dotnet-app .csproj parses as valid XML with full assembly/file metadata."""
        files = self.manager.preview(
            "dotnet-app",
            self._ctx("DotNetMeta", app_type="console", dotnet_version="net8.0", description="A & B <Tool>"),
        )
        csproj_text = files["src/DotNetMeta.csproj"]["content"]
        root = ET.fromstring(csproj_text)
        pg = root.find("PropertyGroup")
        self.assertIsNotNone(pg)
        self.assertEqual(pg.findtext("Version"), "0.1.0")
        self.assertEqual(pg.findtext("AssemblyVersion"), "0.1.0.0")
        self.assertEqual(pg.findtext("FileVersion"), "0.1.0.0")
        self.assertEqual(pg.findtext("Product"), "DotNetMeta")
        self.assertEqual(pg.findtext("Authors"), "Jane Doe")
        self.assertEqual(pg.findtext("Company"), "Jane Doe")
        self.assertEqual(pg.findtext("Description"), "A & B <Tool>")
        self.assertIn("Jane Doe (MIT)", pg.findtext("Copyright") or "")

    def test_cpp_juce_vst_metadata_and_codes(self) -> None:
        """Verifies cpp-juce-vst CMakeLists sets copyright, email, description, and derived 4-char codes."""
        files = self.manager.preview("cpp-juce-vst", self._ctx("SynthPro"))
        cmake = files["CMakeLists.txt"]["content"]
        self.assertIn('COMPANY_NAME "Jane Doe"', cmake)
        self.assertIn('COMPANY_COPYRIGHT "©', cmake)
        self.assertIn('COMPANY_EMAIL "jane@example.invalid"', cmake)
        self.assertIn('DESCRIPTION "Beschreibung für Metadaten-Test"', cmake)
        m_manu = re.search(r'PLUGIN_MANUFACTURER_CODE "([^"]+)"', cmake)
        m_plug = re.search(r'PLUGIN_CODE "([^"]+)"', cmake)
        self.assertIsNotNone(m_manu)
        self.assertIsNotNone(m_plug)
        self.assertEqual(len(m_manu.group(1)), 4)
        self.assertEqual(len(m_plug.group(1)), 4)
        self.assertNotEqual(m_manu.group(1), "Manu")
        self.assertNotEqual(m_plug.group(1), "Vst1")

    def test_godot_export_presets_example(self) -> None:
        """Verifies godot-game generates export_presets.cfg.example with Windows metadata."""
        files = self.manager.preview("godot-game", self._ctx("GodotMeta"))
        self.assertIn("export_presets.cfg.example", files)
        cfg = files["export_presets.cfg.example"]["content"]
        self.assertIn('application/modify_resources=true', cfg)
        self.assertIn('application/file_version="0.1.0.0"', cfg)
        self.assertIn('application/product_version="0.1.0"', cfg)
        self.assertIn('application/company_name="Jane Doe"', cfg)
        self.assertIn('application/product_name="GodotMeta"', cfg)
        self.assertIn('application/file_description="Beschreibung für Metadaten-Test"', cfg)
        self.assertIn('application/copyright="©', cfg)

    def test_unity_company_name_and_matching_icon_guid(self) -> None:
        """Verifies Unity uses author (not author_name) and shares deterministic icon GUID with .meta."""
        files = self.manager.preview(
            "unity-game",
            self._ctx("UnityMeta", app_icon_path=str(self.sample_ico)),
        )
        ps = files["ProjectSettings/ProjectSettings.asset"]["content"]
        self.assertIn('companyName: "Jane Doe"', ps)
        self.assertNotIn("DefaultCompany", ps)
        expected_guid = compute_unity_icon_guid("UnityMeta")
        self.assertIn(f"guid: {expected_guid}", ps)

        with tempfile.TemporaryDirectory() as tmp:
            write_project_icon_files(
                self.sample_ico, Path(tmp), "unity-game", "UnityMeta", log_callback=lambda _m: None
            )
            meta_text = (
                Path(tmp) / "Assets" / "Sprites" / "UnityMeta_icon.png.meta"
            ).read_text(encoding="utf-8")
            self.assertIn(f"guid: {expected_guid}", meta_text)

    def test_android_metadata_signing_and_release_script(self) -> None:
        """Verifies android-app manifest, strings, gradle signing/archivesName, .gitignore, and release.ps1."""
        files = self.manager.preview("android-app", self._ctx("DroidMeta"))
        self.assertIn("keystore.properties", files[".gitignore"]["content"])
        strings_xml = files["app/src/main/res/values/strings.xml"]["content"]
        self.assertIn('<string name="app_description">Beschreibung für Metadaten-Test</string>', strings_xml)
        manifest = files["app/src/main/AndroidManifest.xml"]["content"]
        self.assertIn('android:description="@string/app_description"', manifest)
        gradle = files["app/build.gradle.kts"]["content"]
        self.assertIn("import java.util.Properties", gradle)
        self.assertIn('signingConfigs {', gradle)
        self.assertIn('archivesName.set("DroidMeta-v${android.defaultConfig.versionName}")', gradle)
        self.assertLess(gradle.index("signingConfigs {"), gradle.index("buildTypes {"))
        self.assertIn("scripts/release.ps1", files)
        self.assertIn("$BuildKind = 'android_gradle'", files["scripts/release.ps1"]["content"])

    def test_powershell_metadata_helpers(self) -> None:
        """Tests New-PyInstallerVersionFile, Sync-GoWinResFile, Sync-GodotExportPresets, and Set-ProjectVersionFile."""
        if sys.platform != "win32" or not shutil.which("powershell.exe"):
            self.skipTest("Windows PowerShell is required.")

        from PyInstaller.utils.win32.versioninfo import load_version_info_from_text_file

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            # 1. PyInstaller helper
            py_ps = tmp_dir / "py-release.ps1"
            py_ps.write_text(
                render_release_script("python-cli", self._ctx("PsPy"), assets_dir=self.assets_dir),
                encoding="utf-8-sig",
            )
            py_repo = tmp_dir / "py_repo"
            py_repo.mkdir()
            (py_repo / "pyproject.toml").write_text(
                '[project]\nname = "PsPy"\nversion = "3.2.1"\n'
                'description = "PS desc"\n'
                'authors = [{ name = "Max Muster", email = "max@example.invalid" }]\n'
                'license = { text = "BSD-3-Clause" }\n',
                encoding="utf-8",
            )

            # 2. Go winres helper + Set-ProjectVersionFile
            go_ps = tmp_dir / "go-release.ps1"
            go_ps.write_text(
                render_release_script("go-app", self._ctx("PsGo"), assets_dir=self.assets_dir),
                encoding="utf-8-sig",
            )
            go_repo = tmp_dir / "go_repo"
            (go_repo / "winres").mkdir(parents=True)
            winres_file = go_repo / "winres" / "winres.json"
            winres_file.write_text(
                self.manager.preview("go-app", self._ctx("PsGo"))["winres/winres.json"]["content"],
                encoding="utf-8",
            )

            # 3. Godot helper
            godot_ps = tmp_dir / "godot-release.ps1"
            godot_ps.write_text(
                render_release_script("godot-game", self._ctx("PsGodot"), assets_dir=self.assets_dir),
                encoding="utf-8-sig",
            )
            presets_file = tmp_dir / "export_presets.cfg"
            presets_file.write_text(
                self.manager.preview("godot-game", self._ctx("PsGodot"))["export_presets.cfg.example"]["content"],
                encoding="utf-8",
            )

            # 4. dotnet csproj + android gradle Set-ProjectVersionFile
            csproj_file = tmp_dir / "PsNet.csproj"
            csproj_file.write_text(
                self.manager.preview("dotnet-app", self._ctx("PsNet", app_type="console", dotnet_version="net8.0"))["src/PsNet.csproj"]["content"],
                encoding="utf-8",
            )
            gradle_file = tmp_dir / "build.gradle.kts"
            gradle_file.write_text(
                self.manager.preview("android-app", self._ctx("PsDroid"))["app/build.gradle.kts"]["content"],
                encoding="utf-8",
            )

            def _ps_quote(p: Path) -> str:
                return str(p).replace("'", "''")

            script = (
                "$ErrorActionPreference = 'Stop'; "
                "$fnNames = @('Write-Utf8NoBom','ConvertTo-FourPartVersion','ConvertTo-PythonStringLiteral','New-PyInstallerVersionFile','Sync-GoWinResFile','Sync-GodotExportPresets','Set-ProjectVersionFile'); "
                f"$ast = [System.Management.Automation.Language.Parser]::ParseFile('{_ps_quote(godot_ps)}', [ref]$null, [ref]$null); "
                "$ProjectName = 'PsGodot'; $ProjectSlug = 'psgodot'; $ProjectDescription = 'Desc'; $ProjectAuthor = 'Jane Doe'; $ProjectAuthorEmail = 'jane@example.invalid'; $ProjectLicense = 'MIT'; $ProjectCopyright = '© 2026 Jane Doe (MIT)'; $HasAppIcon = $false; $AppIconIco = ''; "
                "foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $fnNames -contains $n.Name }, $true)) { Invoke-Expression $f.Extent.Text }; "
                f"$vf = New-PyInstallerVersionFile -RepoRoot '{_ps_quote(py_repo)}' -Version '3.2.1'; "
                "Write-Output \"VERFILE:$vf\"; "
                f"$null = Sync-GoWinResFile -RepoRoot '{_ps_quote(go_repo)}' -Version '1.5.0'; "
                f"$okGodot = Sync-GodotExportPresets -PresetsPath '{_ps_quote(presets_file)}' -Version '2.0.1'; "
                "Write-Output \"GODOT:$okGodot\"; "
                f"$null = Set-ProjectVersionFile -VersionInfo @{{ Source='csproj'; File='{_ps_quote(csproj_file)}' }} -NewVersion '4.5.6'; "
                f"$null = Set-ProjectVersionFile -VersionInfo @{{ Source='android_gradle'; File='{_ps_quote(gradle_file)}' }} -NewVersion '1.2.3'; "
            )
            res = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res.returncode, 0, msg=f"{res.stdout}\n{res.stderr}")
            self.assertIn("GODOT:True", res.stdout)

            m_vf = re.search(r"VERFILE:(.+)", res.stdout)
            self.assertIsNotNone(m_vf)
            vf_path = Path(m_vf.group(1).strip())
            try:
                info = load_version_info_from_text_file(str(vf_path))
                self.assertIn("3.2.1.0", str(info))
                self.assertIn("Max Muster", str(info))
                self.assertIn("BSD-3-Clause", str(info))
            finally:
                vf_path.unlink(missing_ok=True)

            wr_updated = json.loads(winres_file.read_text(encoding="utf-8"))
            self.assertEqual(wr_updated["RT_VERSION"]["#1"]["0000"]["fixed"]["file_version"], "1.5.0.0")
            self.assertEqual(wr_updated["RT_VERSION"]["#1"]["0000"]["info"]["0409"]["ProductVersion"], "1.5.0")

            presets_updated = presets_file.read_text(encoding="utf-8")
            self.assertIn('application/file_version="2.0.1.0"', presets_updated)
            self.assertIn('application/product_version="2.0.1"', presets_updated)
            self.assertIn('application/modify_resources=true', presets_updated)

            csproj_updated = csproj_file.read_text(encoding="utf-8")
            self.assertIn("<Version>4.5.6</Version>", csproj_updated)
            self.assertIn("<AssemblyVersion>4.5.6.0</AssemblyVersion>", csproj_updated)
            self.assertIn("<FileVersion>4.5.6.0</FileVersion>", csproj_updated)

            gradle_updated = gradle_file.read_text(encoding="utf-8")
            self.assertIn('versionName = "1.2.3"', gradle_updated)
            self.assertIn("versionCode = 2", gradle_updated)

    def test_post_commit_bumps_csproj_and_go_winres(self) -> None:
        """Verifies post-commit bumps .csproj (Version/AssemblyVersion/FileVersion) and winres.json."""
        if not self.bash:
            self.skipTest("Git Bash not found.")
        hook_path = self.hooks_dir / "post-commit"
        env = os.environ.copy()
        env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

        with tempfile.TemporaryDirectory() as tmp:
            # 1. .csproj bump
            net_dir = Path(tmp) / "net_proj"
            (net_dir / "src").mkdir(parents=True)
            subprocess.run(["git", "init", "-b", "main"], cwd=net_dir, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=net_dir, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=net_dir, check=True)
            csproj = net_dir / "src" / "Demo.csproj"
            csproj.write_text(
                self.manager.preview("dotnet-app", self._ctx("Demo", app_type="console", dotnet_version="net8.0"))["src/Demo.csproj"]["content"],
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=net_dir, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=net_dir, check=True, capture_output=True)
            (net_dir / "src" / "Program.cs").write_text("// feat\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=net_dir, check=True)
            subprocess.run(["git", "commit", "-m", "feat: add feature"], cwd=net_dir, check=True, capture_output=True)
            res_net = subprocess.run([self.bash, str(hook_path)], cwd=net_dir, env=env, capture_output=True, text=True)
            self.assertEqual(res_net.returncode, 0, res_net.stderr)
            net_text = csproj.read_text(encoding="utf-8")
            self.assertIn("<Version>0.2.0</Version>", net_text)
            self.assertIn("<AssemblyVersion>0.2.0.0</AssemblyVersion>", net_text)
            self.assertIn("<FileVersion>0.2.0.0</FileVersion>", net_text)

            # 2. go winres bump
            go_dir = Path(tmp) / "go_proj"
            (go_dir / "winres").mkdir(parents=True)
            subprocess.run(["git", "init", "-b", "main"], cwd=go_dir, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=go_dir, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=go_dir, check=True)
            winres = go_dir / "winres" / "winres.json"
            winres.write_text(
                self.manager.preview("go-app", self._ctx("DemoGo"))["winres/winres.json"]["content"],
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=go_dir, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=go_dir, check=True, capture_output=True)
            (go_dir / "main.go").write_text("package main\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=go_dir, check=True)
            subprocess.run(["git", "commit", "-m", "fix: bugfix"], cwd=go_dir, check=True, capture_output=True)
            res_go = subprocess.run([self.bash, str(hook_path)], cwd=go_dir, env=env, capture_output=True, text=True)
            self.assertEqual(res_go.returncode, 0, res_go.stderr)
            wr_data = json.loads(winres.read_text(encoding="utf-8"))
            self.assertEqual(wr_data["RT_VERSION"]["#1"]["0000"]["fixed"]["file_version"], "0.1.1.0")
            self.assertEqual(wr_data["RT_VERSION"]["#1"]["0000"]["info"]["0409"]["ProductVersion"], "0.1.1")


if __name__ == "__main__":
    unittest.main()
