"""The alias "git cm" has to work in every newly generated project, whatever its default branch is called."""
import subprocess
from pathlib import Path

import pytest

from py_project_init.cli import run_cli
from py_project_init.core.generator import TemplateManager

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
EXPECTED_ALIAS = (
    "!if git show-ref --verify --quiet refs/heads/main; then git checkout main; else git checkout master; fi"
)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    return res.stdout.strip()


@pytest.fixture(autouse=True)
def global_git_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Isolated global config, so an alias of the developer cannot make these tests pass."""
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = t@example.com\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    return config


# python-cli runs "uv init" first, which can create the repository before the scaffolder does
@pytest.mark.parametrize("template_id", ["empty-project", "python-cli"])
@pytest.mark.parametrize("default_branch", ["main", "master"])
def test_git_cm_switches_to_the_default_branch(
    tmp_path: Path, global_git_config: Path, template_id: str, default_branch: str
) -> None:
    config_before = global_git_config.read_bytes()
    args = ["alias_app", "-t", template_id, "-p", str(tmp_path), "--default-branch", default_branch]
    assert run_cli(args) == 0
    target = tmp_path / "alias_app"

    assert _git(target, "config", "--local", "--get", "alias.cm") == EXPECTED_ALIAS
    _git(target, "switch", "-c", "feature/alias")
    _git(target, "cm")
    assert _git(target, "branch", "--show-current") == default_branch
    assert global_git_config.read_bytes() == config_before


def test_alias_is_set_without_hooks_and_keeps_an_existing_one(tmp_path: Path) -> None:
    manager = TemplateManager(TEMPLATES_DIR)
    context = {"project_name": "demo", "project_slug": "demo", "description": "", "enable_git_hooks": False}

    fresh = tmp_path / "fresh"
    manager.generate(fresh, "empty-project", dict(context), log_callback=lambda _m: None)
    assert _git(fresh, "config", "--local", "--get", "alias.cm") == EXPECTED_ALIAS

    existing = tmp_path / "existing"
    existing.mkdir()
    _git(existing, "init")
    _git(existing, "config", "--local", "alias.cm", "commit -m")
    manager.generate(existing, "empty-project", dict(context), log_callback=lambda _m: None)
    assert _git(existing, "config", "--local", "--get", "alias.cm") == "commit -m"
