"""Helpers for rendering and writing the optional PowerShell release script."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

RELEASE_SCRIPT_OPTION_ID = "release_script"
RELEASE_SCRIPT_REL_PATH = "scripts/release.ps1"
RELEASE_TEMPLATE_FILENAME = "release.ps1.j2"

RELEASE_SUPPORTED_TEMPLATES: frozenset[str] = frozenset(
    {
        "python-cli",
        "python-gui",
        "python-game",
        "python-tui",
        "rust-cli",
        "rust-gui",
        "rust-game",
        "go-app",
        "dotnet-app",
        "cpp-juce-vst",
        "godot-game",
        "unity-game",
        "android-app",
        "android-game",
    }
)


def supports_release_script(template_id: str) -> bool:
    """Returns True if the template supports the optional EXE release script."""
    return template_id in RELEASE_SUPPORTED_TEMPLATES


def is_release_script_enabled(template_id: str, context: dict[str, Any]) -> bool:
    """Returns True if the release script should be generated for this template and context."""
    if not supports_release_script(template_id):
        return False
    value = context.get(RELEASE_SCRIPT_OPTION_ID, True)
    if value is None:
        return True
    return bool(value)


def get_release_script_config(template_id: str, context: dict[str, Any]) -> dict[str, Any]:
    """Builds the Jinja2 context for rendering assets/release_scripts/release.ps1.j2."""
    project_name = str(context.get("project_name") or "app").strip() or "app"
    project_slug = (
        str(context.get("project_slug") or project_name.lower().replace("-", "_").replace(" ", "_"))
        .strip()
        or "app"
    )
    default_branch = str(context.get("default_branch") or "main").strip() or "main"
    has_app_icon = bool(context.get("has_app_icon"))
    app_icon_ico = str(context.get("app_icon_ico") or "").strip()
    description = str(context.get("description") or "").strip()
    author = str(context.get("author") or "").strip()
    author_email = str(context.get("author_email") or "").strip()
    license_val = str(context.get("license") or "").strip()
    current_year = str(context.get("current_year") or datetime.now().year).strip()
    copyright_notice = str(context.get("copyright_notice") or "").strip()
    if not copyright_notice:
        holder = author or project_name
        if license_val:
            copyright_notice = f"© {current_year} {holder} ({license_val})"
        else:
            copyright_notice = f"© {current_year} {holder}"

    config: dict[str, Any] = {
        "template_id": template_id,
        "project_name": project_name,
        "project_slug": project_slug,
        "default_branch": default_branch,
        "has_app_icon": has_app_icon,
        "app_icon_ico": app_icon_ico,
        "description": description,
        "author": author,
        "author_email": author_email,
        "license": license_val,
        "current_year": current_year,
        "copyright_notice": copyright_notice,
        "build_kind": "pyinstaller",
        "version_source": "pyproject",
        "pyinstaller_mode": "console",
        "pyinstaller_include_assets": False,
        "dotnet_app_type": str(context.get("app_type") or "console"),
        "plugin_formats": str(context.get("plugin_formats") or "vst3_standalone"),
    }

    if template_id == "python-cli":
        config.update(
            build_kind="pyinstaller",
            version_source="pyproject",
            pyinstaller_mode="console",
            pyinstaller_include_assets=False,
        )
    elif template_id == "python-tui":
        config.update(
            build_kind="pyinstaller",
            version_source="pyproject",
            pyinstaller_mode="console",
            pyinstaller_include_assets=False,
        )
    elif template_id == "python-gui":
        config.update(
            build_kind="pyinstaller",
            version_source="pyproject",
            pyinstaller_mode="windowed",
            pyinstaller_include_assets=has_app_icon,
        )
    elif template_id == "python-game":
        config.update(
            build_kind="pyinstaller",
            version_source="pyproject",
            pyinstaller_mode="windowed",
            pyinstaller_include_assets=True,
        )
    elif template_id in {"rust-cli", "rust-gui", "rust-game"}:
        config.update(build_kind="cargo", version_source="cargo")
    elif template_id == "go-app":
        config.update(build_kind="go", version_source="go_winres")
    elif template_id == "dotnet-app":
        config.update(
            build_kind="dotnet",
            version_source="csproj",
            dotnet_app_type=str(context.get("app_type") or "console"),
        )
    elif template_id == "cpp-juce-vst":
        config.update(
            build_kind="cmake_juce",
            version_source="cmake",
            plugin_formats=str(context.get("plugin_formats") or "vst3_standalone"),
        )
    elif template_id == "godot-game":
        config.update(build_kind="godot", version_source="godot")
    elif template_id == "unity-game":
        config.update(build_kind="unity", version_source="unity")
    elif template_id in ("android-app", "android-game"):
        config.update(build_kind="android_gradle", version_source="android_gradle")

    return config


def get_release_template_path(assets_dir: Path | None = None) -> Path:
    """Resolves the path to assets/release_scripts/release.ps1.j2."""
    if assets_dir is not None:
        return assets_dir / "release_scripts" / RELEASE_TEMPLATE_FILENAME
    return (
        Path(__file__).resolve().parent.parent.parent.parent
        / "assets"
        / "release_scripts"
        / RELEASE_TEMPLATE_FILENAME
    )


def render_release_script(
    template_id: str,
    context: dict[str, Any],
    *,
    assets_dir: Path | None = None,
) -> str:
    """Renders the PowerShell release script for the given template and project context."""
    template_path = get_release_template_path(assets_dir)
    if not template_path.is_file():
        raise FileNotFoundError(f"Release-Skript-Vorlage nicht gefunden: {template_path}")

    env = Environment(
        loader=FileSystemLoader(template_path.parent),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    template = env.get_template(template_path.name)
    render_ctx = get_release_script_config(template_id, context)
    return template.render(render_ctx)


def write_release_script(
    target_dir: Path,
    template_id: str,
    context: dict[str, Any],
    *,
    assets_dir: Path | None = None,
    log_callback=print,
) -> Path | None:
    """Writes scripts/release.ps1 using UTF-8 with BOM for Windows PowerShell 5.1 compatibility."""
    if not is_release_script_enabled(template_id, context):
        return None

    content = render_release_script(template_id, context, assets_dir=assets_dir)
    dest_file = target_dir / RELEASE_SCRIPT_REL_PATH
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8 BOM ensures Windows PowerShell 5.1 reads German umlauts and Unicode symbols correctly.
    dest_file.write_text(content, encoding="utf-8-sig")
    log_callback(f"Angelegt: {RELEASE_SCRIPT_REL_PATH}")
    return dest_file
