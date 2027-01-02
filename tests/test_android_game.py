"""Tests for the android-game template with and without libGDX."""

import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from py_project_init.core.generator import TemplateManager

MANAGER = TemplateManager(Path(__file__).resolve().parent.parent / "templates")
PACKAGE_DIR = "app/src/main/java/de/firma/spiele/muenzjagd"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def _render(**options) -> dict[str, str]:
    context = {
        "project_name": "Muenzjagd",
        "project_slug": "muenzjagd",
        "description": "Ein Spiel",
        "package_prefix": "de.firma.spiele",
        "enable_tests": True,
        "github_actions": True,
        **options,
    }
    return {path: entry["content"] for path, entry in MANAGER.preview("android-game", context).items()}


def _catalog(files: dict[str, str]) -> dict:
    return tomllib.loads(files["gradle/libs.versions.toml"])


@pytest.mark.parametrize("framework", ["libgdx", "none"])
def test_only_the_chosen_renderer_is_generated(framework):
    files = _render(framework=framework)
    with_gdx = framework == "libgdx"

    assert f"{PACKAGE_DIR}/game/GameState.kt" in files
    assert (f"{PACKAGE_DIR}/gdx/GdxGame.kt" in files) is with_gdx
    assert (f"{PACKAGE_DIR}/canvas/GameView.kt" in files) is not with_gdx
    assert ("gdx" in _catalog(files)["versions"]) is with_gdx
    if not with_gdx:
        sources = [text for path, text in files.items() if path.endswith((".kt", ".kts", ".toml", ".pro", ".xml"))]
        assert not any("gdx" in text.lower() for text in sources)


@pytest.mark.parametrize("framework", ["libgdx", "none"])
@pytest.mark.parametrize("enable_tests", [True, False])
def test_gradle_uses_exactly_the_declared_libraries(framework, enable_tests):
    files = _render(framework=framework, enable_tests=enable_tests)
    catalog = _catalog(files)
    declared = {name.replace("-", ".") for name in catalog["libraries"]}
    used = set(re.findall(r"libs\.(?!plugins)([a-z0-9.]+)", files["app/build.gradle.kts"]))

    assert used == declared
    assert {lib["version"]["ref"] for lib in catalog["libraries"].values()} | {"agp"} == set(catalog["versions"])


@pytest.mark.parametrize("framework", ["libgdx", "none"])
def test_kotlin_packages_match_folders_and_imports_exist(framework):
    files = _render(framework=framework)
    kotlin = {path: text for path, text in files.items() if path.endswith(".kt")}
    classes = set()
    for path, text in kotlin.items():
        folder = path.split("/java/")[1].rsplit("/", 1)[0].replace("/", ".")
        assert text.startswith(f"package {folder}\n"), path
        classes.add(f"{folder}.{Path(path).stem}")
    for path, text in kotlin.items():
        for name in re.findall(r"^import (de\.firma\S+)", text, re.M):
            assert name in classes, f"{path}: {name}"


@pytest.mark.parametrize(
    ("orientation", "activity", "width"),
    [("landscape", "sensorLandscape", "1280f"), ("portrait", "sensorPortrait", "720f")],
)
def test_orientation_sets_activity_and_world_size(orientation, activity, width):
    files = _render(orientation=orientation)
    manifest = ET.fromstring(files["app/src/main/AndroidManifest.xml"])

    assert manifest.find("application").get(f"{ANDROID_NS}appCategory") == "game"
    assert manifest.find("application/activity").get(f"{ANDROID_NS}screenOrientation") == activity
    assert f"WORLD_WIDTH = {width}" in files[f"{PACKAGE_DIR}/game/GameState.kt"]


def test_optional_files_can_be_left_out():
    files = _render(enable_tests=False, github_actions=False, release_script=False)

    assert not any(path.startswith((".github/", "app/src/test/", "scripts/")) for path in files)
    assert "junit" not in files["gradle/libs.versions.toml"]


def test_ci_and_wrapper_use_the_same_gradle_version():
    files = _render()
    version = re.search(r"gradle-([\d.]+)-bin", files["gradle/wrapper/gradle-wrapper.properties"]).group(1)

    assert f'gradle-version: "{version}"' in files[".github/workflows/android-ci.yml"]
    assert f"--gradle-version {version}" in files["README.md"]
    assert "branches: [ main, master, develop ]" in files[".github/workflows/android-ci.yml"]


def test_special_characters_keep_resources_valid():
    files = _render(description="Tom's \"Spiel\" <1> & \\mehr")
    strings = ET.fromstring(files["app/src/main/res/values/strings.xml"])
    texts = {node.get("name"): node.text for node in strings}

    assert texts["app_description"] == "Tom\\'s \\\"Spiel\\\" <1> & \\\\mehr"


def test_release_script_and_agent_rule_are_offered():
    files = _render()
    recommended = MANAGER.get_recommended_agent_configs("android-game", "Kotlin")

    assert "$BuildKind = 'android_gradle'" in files["scripts/release.ps1"]
    assert "android_game_standards" in recommended["rules"]
    assert "android_kotlin_standards" not in recommended["rules"]


def test_icon_is_written_as_launcher_icon():
    icon = Path(__file__).resolve().parent.parent / "assets" / "ProjectScaffolder.ico"
    entries = MANAGER.preview("android-game", {"project_name": "Icon", "app_icon_path": str(icon)})

    assert "app/src/main/res/mipmap-xxxhdpi/ic_launcher.png" in entries
    assert 'android:icon="@mipmap/ic_launcher"' in entries["app/src/main/AndroidManifest.xml"]["content"]
