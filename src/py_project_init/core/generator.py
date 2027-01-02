import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from datetime import datetime
from pathlib import Path
import yaml
from jinja2 import Environment, FileSystemLoader
from py_project_init.core.github import GitHubClient, GitHubError
from py_project_init.core.gitlab import GitLabClient, GitLabError
from py_project_init.core.icon_utils import (
    compute_icon_context,
    get_planned_icon_entries,
    write_project_icon_files,
)
from py_project_init.core.naming import split_entry_points
from py_project_init.core.readme_badges import (
    README_BADGES_OPTION_ID,
    inject_readme_badges,
    is_readme_badges_enabled,
)
from py_project_init.core.release_script import (
    RELEASE_SCRIPT_OPTION_ID,
    RELEASE_SCRIPT_REL_PATH,
    is_release_script_enabled,
    render_release_script,
    supports_release_script,
    write_release_script,
)
from py_project_init.core.subprocess_utils import hidden_subprocess_kwargs


CANCEL_MESSAGE = "Initialisierung durch Benutzer abgebrochen."


def _string_literal(value) -> str:
    """Escapes text for use between double quotes in TOML, JSON, YAML, Python, Rust and Godot files."""
    return json.dumps(str(value or ""), ensure_ascii=False)[1:-1]


_MARKUP_ENTITIES = {ord(char): f"&#{ord(char)};" for char in "&<>{}`\\"}


def _markup_text(value) -> str:
    """Escapes text for HTML, JSX, Vue and Svelte markup, also inside JavaScript template strings."""
    return str(value or "").translate(_MARKUP_ENTITIES)


def _identifier(value) -> str:
    """Reduces text to lowercase letters, digits and single hyphens, e.g. for a publisher id."""
    ascii_text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """Ends a process including the children started through the shell."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            **hidden_subprocess_kwargs(),
        )
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.kill()


def _remove_readonly(func, path, _exc) -> None:
    """Retries a deletion after clearing the read-only flag that Git sets on its objects."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _remove_tree(path: Path, attempts: int = 10) -> None:
    """Deletes a folder; retries because Windows releases files of ended processes with a delay."""
    for attempt in range(attempts):
        try:
            shutil.rmtree(path, onexc=_remove_readonly)
            return
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.2)


def _derive_juce_code(raw: str, fallback: str, prefix_char: str) -> str:
    """Derives a valid 4-character JUCE plugin/manufacturer code."""
    cleaned = re.sub(r"[^a-zA-Z0-9]", "", raw or "")
    if not cleaned:
        cleaned = fallback
    if cleaned[0].isdigit():
        cleaned = f"{prefix_char}{cleaned}"
    padded = (cleaned + "xxxx")[:4]
    return padded[0].upper() + padded[1:4].lower()


def _summarize_output(text: str, max_len: int = 240) -> str:
    """Condenses tool output to the most telling error lines for the final summary."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return "keine Ausgabe"
    key = [ln for ln in lines if ln.lower().startswith(("error", "fehler", "caused by", "fatal"))]
    picked = key[:2] if key else lines[:1]
    summary = " | ".join(picked)
    return summary if len(summary) <= max_len else summary[: max_len - 1] + "…"


# Files that usually hold credentials and must never end up in a reusable template
_SECRET_FILE_PATTERN = re.compile(
    r"^(\.env(\..+)?|.+\.env|local\.properties|id_(rsa|dsa|ecdsa|ed25519)|.+\.(jks|keystore|pfx|p12|key|ppk))$",
    re.IGNORECASE,
)
_ENV_EXAMPLE_PATTERN = re.compile(r"\.env\.(example|sample|template|dist)$", re.IGNORECASE)


def _is_secret_file(filename: str) -> bool:
    """Returns True for files such as .env or private keys; .env.example and similar are allowed."""
    if _ENV_EXAMPLE_PATTERN.search(filename):
        return False
    return bool(_SECRET_FILE_PATTERN.match(filename))


def _parameterize_text(text: str, source_name: str) -> str:
    """Replaces the project name/slug by placeholders and escapes existing Jinja delimiters.

    Escaping keeps e.g. GitHub Actions expressions or Vue bindings unchanged after rendering.
    """
    slug = source_name.lower().replace("-", "_")
    names = "|".join(re.escape(n) for n in dict.fromkeys((source_name, slug)))
    # Whole names only, so that a project called "app" does not change "apply"
    name_re = rf"(?<![A-Za-z0-9])(?:{names})(?![A-Za-z0-9])"
    # A single "{" directly before the name would otherwise merge with the inserted placeholder
    token_re = re.compile(rf"\{{\{{|\{{%|\{{\#|\{{(?=(?:{names})(?![A-Za-z0-9]))|{name_re}")

    def _replace(match: re.Match) -> str:
        token = match.group(0)
        if token.startswith("{"):
            return "{{ '" + token + "' }}"
        return "{{ project_name }}" if token == source_name else "{{ project_slug }}"

    return token_re.sub(_replace, text)


def _same_content(a: Path, b: Path) -> bool:
    """Compares two files while ignoring CRLF/LF differences."""
    return a.read_bytes().replace(b"\r\n", b"\n") == b.read_bytes().replace(b"\r\n", b"\n")


# Aliases written to .git/config of every new project. "git cm" switches to main, or to master if there is no main.
GIT_ALIASES = {
    "cm": "!if git show-ref --verify --quiet refs/heads/main; then git checkout main; else git checkout master; fi",
}


class TemplateManager:
    # Replaceable in tests (fake client without network access)
    gitlab_client_factory = GitLabClient
    github_client_factory = GitHubClient
    _sleep = staticmethod(time.sleep)

    @staticmethod
    def _run_hidden(cmd, is_cancelled=None, **kwargs) -> subprocess.CompletedProcess:
        """Runs a subprocess command with Windows console window suppression.

        With is_cancelled, the command is stopped as soon as the user cancels (InterruptedError).
        """
        merged = {**hidden_subprocess_kwargs(), **kwargs}
        if is_cancelled is None:
            return subprocess.run(cmd, **merged)

        if merged.pop("capture_output", False):
            merged.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        # Own process group, so that the children of the shell can be stopped as well
        if sys.platform != "win32":
            merged["start_new_session"] = True
        proc = subprocess.Popen(cmd, **merged)
        while True:
            try:
                stdout, stderr = proc.communicate(timeout=0.2)
                return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                if not is_cancelled():
                    continue
            _kill_process_tree(proc)
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            raise InterruptedError(CANCEL_MESSAGE)

    def __init__(
        self,
        templates_dir: Path,
        custom_dirs: list[Path] | None = None,
        hooks_dir: Path | None = None,
        agent_configs_dir: Path | None = None,
        user_templates_dir: Path | None = None,
    ):
        self.default_templates_dir: Path = templates_dir
        # Where newly created templates are stored
        self.user_templates_dir: Path = user_templates_dir or templates_dir
        self.templates_dirs: list[Path] = [templates_dir]
        if custom_dirs:
            for d in custom_dirs:
                if d not in self.templates_dirs:
                    self.templates_dirs.append(d)

        base_dir = templates_dir.parent
        self.hooks_dir: Path = hooks_dir or (base_dir / "hooks")
        # Fallback to tmp/ if hooks/ does not exist yet
        if not self.hooks_dir.exists() and (base_dir / "tmp").exists():
            self.hooks_dir = base_dir / "tmp"

        self.assets_dir: Path = base_dir / "assets"
        self.agent_configs_dir: Path = agent_configs_dir or (base_dir / "assets" / "agent_configs")

        self.templates: dict[str, dict] = {}
        self.reload_templates()

    def add_custom_dir(self, custom_dir: Path):
        """Adds another directory containing templates."""
        if custom_dir not in self.templates_dirs:
            self.templates_dirs.append(custom_dir)
            self.reload_templates()

    def reload_templates(self):
        """Reloads all templates from all configured directories."""
        self.templates.clear()
        loaded: dict[str, dict] = {}
        for base_dir in self.templates_dirs:
            if not base_dir.exists():
                continue
            for folder in sorted(base_dir.iterdir(), key=lambda p: p.name):
                yaml_file = folder / "template.yaml"
                if folder.is_dir() and yaml_file.exists():
                    try:
                        with open(yaml_file, "r", encoding="utf-8") as f:
                            config = yaml.safe_load(f) or {}
                            config["id"] = folder.name
                            config["path"] = folder
                            loaded[folder.name] = config
                    except Exception as e:
                        print(f"Fehler beim Laden von {yaml_file}: {e}")

        # Ensure empty-project is always listed first as the default template
        if "empty-project" in loaded:
            self.templates["empty-project"] = loaded.pop("empty-project")
        self.templates.update(loaded)

    def get_available_hooks(self) -> list[dict]:
        """Discovers available git hooks from hooks directory."""
        hooks = []
        if not self.hooks_dir.exists():
            return hooks

        meta_file = self.hooks_dir / "hooks.yaml"
        metadata: dict[str, dict] = {}
        if meta_file.exists():
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    metadata = yaml.safe_load(f) or {}
            except Exception as e:
                print(f"Fehler beim Laden von {meta_file}: {e}")

        # Scan files in hooks_dir
        for file in self.hooks_dir.iterdir():
            if file.is_file() and not file.name.endswith((".yaml", ".yml", ".md", ".txt")):
                hook_id = file.name
                meta = metadata.get(hook_id, {})
                hooks.append({
                    "id": hook_id,
                    "name": meta.get("name", hook_id),
                    "description": meta.get("description", f"Git Hook Skript '{hook_id}'"),
                    "default": meta.get("default", True),
                    "path": file,
                })
        return hooks

    def get_agent_manifest(self) -> dict:
        """Loads available agent rules and skills manifest."""
        manifest_file = self.agent_configs_dir / "manifest.yaml"
        if not manifest_file.exists():
            return {"rules": [], "skills": []}

        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {"rules": [], "skills": []}
        except Exception as e:
            print(f"Fehler beim Laden von {manifest_file}: {e}")
            return {"rules": [], "skills": []}

    def get_recommended_agent_configs(self, template_id: str, language: str) -> dict[str, list[str]]:
        """Calculates recommended rules and skills for the given template."""
        manifest = self.get_agent_manifest()
        recommended_rules: list[str] = []
        recommended_skills: list[str] = []

        for rule in manifest.get("rules", []):
            rule_id = rule.get("id")
            rule_langs = rule.get("languages", ["all"])
            rule_templates = rule.get("templates", [])

            matches_lang = "all" in rule_langs or language in rule_langs
            matches_tpl = not rule_templates or template_id in rule_templates

            if matches_lang and matches_tpl and rule.get("default", True):
                recommended_rules.append(rule_id)

        for skill in manifest.get("skills", []):
            skill_id = skill.get("id")
            skill_langs = skill.get("languages", ["all"])
            skill_templates = skill.get("templates", [])

            matches_lang = "all" in skill_langs or language in skill_langs
            matches_tpl = not skill_templates or template_id in skill_templates

            if matches_lang and matches_tpl and skill.get("default", True):
                recommended_skills.append(skill_id)

        return {"rules": recommended_rules, "skills": recommended_skills}

    def _create_jinja_env(self, template_path: Path) -> Environment:
        """Creates a Jinja2 Environment with whitespace trimming to prevent unwanted blank lines."""
        env = Environment(
            loader=FileSystemLoader(template_path),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        env.filters["strlit"] = _string_literal
        env.filters["markup"] = _markup_text
        env.filters["identifier"] = _identifier
        return env

    def generate(
        self, target_dir: Path, template_id: str, context: dict, log_callback=print, is_cancelled=None
    ) -> list[str]:
        """Creates the project and returns a list of failed steps (empty list = everything worked).

        If the user cancels, everything this run created locally is removed again.
        """
        existed = target_dir.exists()
        was_empty = existed and not any(target_dir.iterdir())
        try:
            return self._generate(target_dir, template_id, context, log_callback, is_cancelled)
        except InterruptedError:
            if existed and not was_empty:
                log_callback(f"Der Ordner enthielt bereits Dateien und bleibt unverändert liegen: {target_dir}")
            else:
                self._discard_target(target_dir, keep_root=existed, log_callback=log_callback)
            raise

    @staticmethod
    def _discard_target(target_dir: Path, keep_root: bool, log_callback) -> None:
        """Removes a half-finished project folder. Only for folders that were new or empty before."""
        try:
            if not target_dir.exists():
                return
            if keep_root:
                for entry in target_dir.iterdir():
                    if entry.is_dir() and not entry.is_symlink():
                        _remove_tree(entry)
                    else:
                        entry.unlink()
            else:
                _remove_tree(target_dir)
            log_callback("Der angefangene Projektordner wurde wieder entfernt.")
        except OSError as exc:
            log_callback(
                f"⚠ Der angefangene Projektordner konnte nicht vollständig entfernt werden: {target_dir} ({exc})"
            )

    def _generate(
        self, target_dir: Path, template_id: str, context: dict, log_callback, is_cancelled
    ) -> list[str]:
        def check_cancel():
            if is_cancelled and is_cancelled():
                raise InterruptedError(CANCEL_MESSAGE)

        template_meta = self.templates.get(template_id)
        if not template_meta:
            raise ValueError(f"Template '{template_id}' nicht gefunden.")

        context = self._enrich_context(context, template_meta)
        template_path: Path = template_meta["path"]
        env = self._create_jinja_env(template_path)
        target_dir.mkdir(parents=True, exist_ok=True)
        problems: list[str] = []

        for name, command in context.get("skipped_scripts", {}).items():
            msg = (
                f"Skript '{name}' ausgelassen: '{command}' ist in pyproject.toml nicht erlaubt. "
                "Dort geht nur die Form modul:funktion, zum Beispiel src.tools:format_code."
            )
            log_callback(f"⚠ {msg}")
            problems.append(msg)

        # 1. Optionale Pre-Init Hooks (z.B. uv init, uv venv)
        pre_init_hooks = template_meta.get("hooks", {}).get("pre_init", [])
        for cmd in pre_init_hooks:
            check_cancel()
            log_callback(f"Führe Pre-Init Schritt aus: {' '.join(cmd)}")
            res = self._run_hidden(cmd, cwd=target_dir, capture_output=True, text=True, shell=True,
                                   is_cancelled=is_cancelled)
            if res.returncode != 0:
                output = res.stderr.strip() or res.stdout.strip()
                log_callback(f"✖ Fehler bei Pre-Init (Exit-Code {res.returncode}): {output}")
                problems.append(f"Pre-Init '{' '.join(cmd)}': {_summarize_output(output)}")
            elif res.stdout.strip():
                log_callback(res.stdout.strip())

        # 2. Git Repository initialisieren
        check_cancel()
        if not self._init_git_repo(target_dir, log_callback, initial_branch=context.get("default_branch")):
            problems.append("Git-Repository konnte nicht initialisiert werden (git init).")
        elif not self._set_git_identity(
            target_dir, context.get("author"), context.get("author_email"), log_callback
        ):
            problems.append("Git-Identität konnte nicht gesetzt werden (git config).")
        elif not self._set_git_aliases(target_dir, log_callback):
            problems.append("Git-Alias konnte nicht gesetzt werden (git config).")

        # 3. Git Hooks einrichten (falls ausgewählt)
        if context.get("enable_git_hooks", False):
            check_cancel()
            selected_hooks = context.get("selected_git_hooks", [])
            enable_autotag = context.get("enable_git_tags", False)
            enable_smart_tests = context.get("enable_smart_tests", True)
            enable_renew_tag_on_push = context.get("enable_renew_tag_on_push", False)
            test_cmd = context.get("test_cmd")
            enable_build_exe = context.get("enable_build_exe", False)
            build_cmd = context.get("build_cmd")
            artifact_pattern = context.get("artifact_pattern")
            enable_deploy_artifact = context.get("enable_deploy_artifact", False)
            external_repo = context.get("external_repo")
            external_repo_branch = context.get("external_repo_branch")
            external_repo_dir = context.get("external_repo_dir")
            enable_markdown_lint = context.get("enable_markdown_lint", True)
            markdown_lint_cmd = context.get("markdown_lint_cmd")
            enable_json_lint = context.get("enable_json_lint", True)
            json_lint_cmd = context.get("json_lint_cmd")
            enable_yaml_lint = context.get("enable_yaml_lint", False)
            yaml_lint_cmd = context.get("yaml_lint_cmd")
            enable_lint_gate = context.get("enable_lint_gate", False)
            lint_cmd = context.get("lint_cmd")

            self._install_git_hooks(
                target_dir,
                selected_hooks,
                log_callback,
                enable_autotag=enable_autotag,
                enable_smart_tests=enable_smart_tests,
                enable_renew_tag_on_push=enable_renew_tag_on_push,
                test_cmd=test_cmd,
                enable_build_exe=enable_build_exe,
                build_cmd=build_cmd,
                artifact_pattern=artifact_pattern,
                enable_deploy_artifact=enable_deploy_artifact,
                external_repo=external_repo,
                external_repo_branch=external_repo_branch,
                external_repo_dir=external_repo_dir,
                enable_markdown_lint=enable_markdown_lint,
                markdown_lint_cmd=markdown_lint_cmd,
                enable_json_lint=enable_json_lint,
                json_lint_cmd=json_lint_cmd,
                enable_yaml_lint=enable_yaml_lint,
                yaml_lint_cmd=yaml_lint_cmd,
                enable_lint_gate=enable_lint_gate,
                lint_cmd=lint_cmd,
                app_icon=context.get("app_icon_ico") or None,
            )

        # 4. Agenten-Konfiguration (.agents/ & AGENTS.md)
        protect_main_branch = bool(
            context.get("enable_git_hooks", False)
            and "pre-push" in context.get("selected_git_hooks", [])
        )
        if context.get("enable_agent_configs", False):
            check_cancel()
            selected_rules = context.get("selected_agent_rules", [])
            selected_skills = context.get("selected_agent_skills", [])
            self._install_agent_configs(
                target_dir,
                selected_rules,
                selected_skills,
                log_callback,
                project_name=context.get("project_name"),
                protect_main_branch=protect_main_branch,
            )

        # 5. Dateien & Ordnerstrukturen rendern
        file_conditions: list[dict] = template_meta.get("file_conditions", [])
        for root, dirs, files in template_path.walk():
            check_cancel()
            rel_path = root.relative_to(template_path)
            if rel_path != Path(".") and not self._should_include(rel_path, "", file_conditions, context):
                dirs.clear()
                continue

            if "template.yaml" in files:
                files.remove("template.yaml")

            dest_dir = target_dir / Path(env.from_string(str(rel_path)).render(context))
            dest_dir.mkdir(parents=True, exist_ok=True)

            for file in files:
                check_cancel()
                if not self._should_include(rel_path, file, file_conditions, context):
                    continue

                src_file = root / file
                dest_filename = file[:-3] if file.endswith(".j2") else file
                dest_filename = env.from_string(dest_filename).render(context)
                dest_file = dest_dir / dest_filename

                if file.endswith(".j2"):
                    template = env.get_template(str(rel_path / file).replace("\\", "/"))
                    rendered_content = template.render(context)

                    if rel_path == Path(".") and dest_filename == "README.md":
                        rendered_content = inject_readme_badges(rendered_content, context)

                    # Smart .gitignore merge
                    if dest_filename == ".gitignore" and dest_file.exists():
                        merged = self._merge_gitignore(dest_file.read_text(encoding="utf-8"), rendered_content)
                        dest_file.write_text(merged, encoding="utf-8")
                        log_callback("Aktualisiert (zusammengeführt): .gitignore")
                    else:
                        dest_file.write_text(rendered_content, encoding="utf-8")
                        log_callback(f"Angelegt: {dest_file.relative_to(target_dir)}")
                else:
                    if dest_filename == ".gitignore" and dest_file.exists():
                        merged = self._merge_gitignore(dest_file.read_text(encoding="utf-8"), src_file.read_text(encoding="utf-8"))
                        dest_file.write_text(merged, encoding="utf-8")
                        log_callback("Aktualisiert (zusammengeführt): .gitignore")
                    elif rel_path == Path(".") and dest_filename == "README.md":
                        try:
                            readme_text = src_file.read_text(encoding="utf-8")
                        except UnicodeDecodeError:
                            dest_file.write_bytes(src_file.read_bytes())
                        else:
                            dest_file.write_text(
                                inject_readme_badges(readme_text, context),
                                encoding="utf-8",
                            )
                        log_callback(f"Angelegt: {dest_file.relative_to(target_dir)}")
                    else:
                        dest_file.write_bytes(src_file.read_bytes())
                        log_callback(f"Angelegt: {dest_file.relative_to(target_dir)}")

        # Clean up unwanted uv skeleton files if overridden by template
        uv_dummy_hello = target_dir / "hello.py"
        if uv_dummy_hello.exists() and (target_dir / "src").exists():
            try:
                uv_dummy_hello.unlink()
                log_callback("Bereinigt: Temporäres hello.py von uv init entfernt.")
            except OSError:
                pass

        # Clean up any dummy subdirectories generated by uv init in src/ (e.g. src/py_aether_forge)
        slug_name = context.get("project_slug")
        if slug_name:
            dummy_slug_dir = target_dir / "src" / slug_name
            if (target_dir / "src" / "main.py").exists() and dummy_slug_dir.is_dir() and not (template_path / "src" / "{{ project_slug }}").exists():
                try:
                    shutil.rmtree(dummy_slug_dir)
                    log_callback(f"Bereinigt: Temporäres uv-Modulverzeichnis 'src/{slug_name}' entfernt.")
                except OSError:
                    pass

        # 5b. Optional: App-Icon kopieren/konvertieren
        if context.get("has_app_icon") and context.get("app_icon_path"):
            check_cancel()
            try:
                write_project_icon_files(
                    Path(context["app_icon_path"]),
                    target_dir,
                    template_id,
                    str(context.get("project_name") or target_dir.name),
                    log_callback=log_callback,
                )
            except Exception as exc:
                log_callback(f"✖ Fehler beim Einbinden des App-Icons: {exc}")
                problems.append(f"App-Icon: {exc}")

        # 5c. Optional: Release-Skript (scripts/release.ps1) erstellen
        if is_release_script_enabled(template_id, context):
            check_cancel()
            try:
                write_release_script(
                    target_dir,
                    template_id,
                    context,
                    assets_dir=self.assets_dir,
                    log_callback=log_callback,
                )
            except Exception as exc:
                log_callback(f"✖ Fehler beim Erstellen des Release-Skripts: {exc}")
                problems.append(f"Release-Skript: {exc}")

        # 6. Optionale Post-Create Hooks (z.B. uv sync, npm install, cargo check)
        hooks = template_meta.get("hooks", {}).get("post_create", [])
        for cmd in hooks:
            check_cancel()
            log_callback(f"Führe Hook aus: {' '.join(cmd)}")
            res = self._run_hidden(cmd, cwd=target_dir, capture_output=True, text=True, shell=True,
                                   is_cancelled=is_cancelled)
            if res.returncode != 0:
                output = res.stderr.strip() or res.stdout.strip()
                log_callback(f"✖ Fehler bei Hook (Exit-Code {res.returncode}): {output}")
                problems.append(f"Hook '{' '.join(cmd)}': {_summarize_output(output)}")
            elif res.stdout.strip():
                log_callback(res.stdout.strip())

        # 7. Optional: GitLab/GitHub-Projekt anlegen/verbinden (vor dem Commit, damit dieser auf dem
        #    serverseitigen Default-Branch aufsetzt)
        gitlab_cfg = context.get("gitlab") or {}
        gitlab_state = None
        if gitlab_cfg.get("enabled"):
            check_cancel()
            gitlab_state = self._prepare_gitlab_remote(target_dir, context, log_callback, problems)

        github_cfg = context.get("github") or {}
        github_state = None
        if github_cfg.get("enabled"):
            check_cancel()
            github_state = self._prepare_github_remote(target_dir, context, log_callback, problems)

        if (gitlab_state or github_state) and is_cancelled and is_cancelled():
            log_callback("⚠ Das Projekt auf dem Server wurde bereits angelegt und bleibt dort bestehen.")

        # 8. Initialer Commit mit --no-verify
        check_cancel()
        commit_problems = self._commit_initial(target_dir, log_callback, is_cancelled=is_cancelled)
        problems.extend(commit_problems)

        # 9. Optional: zu GitLab/GitHub pushen und Merge/Pull Request anlegen
        if gitlab_state and not commit_problems:
            check_cancel()
            problems.extend(self._push_to_gitlab(target_dir, gitlab_state, log_callback))
        elif github_state and not commit_problems:
            check_cancel()
            problems.extend(self._push_to_github(target_dir, github_state, log_callback))

        if protect_main_branch:
            self._log_protected_branch_hint(target_dir, log_callback)

        return problems

    # ── GitLab ──────────────────────────────────────────────────────────────

    @staticmethod
    def _git(target_dir: Path, *args: str) -> subprocess.CompletedProcess:
        # GIT_TERMINAL_PROMPT=0: never hang on an invisible terminal prompt (GUI credential helpers still work)
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        return TemplateManager._run_hidden(["git", *args], cwd=target_dir, capture_output=True, text=True, env=env)

    def _prepare_gitlab_remote(self, target_dir: Path, context: dict, log_callback, problems: list[str]) -> dict | None:
        """Creates (or reuses an empty) GitLab project, adds 'origin' and bases the local branches on it.

        Returns the state needed for pushing, or None if the GitLab step failed.
        """
        cfg = context["gitlab"]
        name = context["project_name"]
        default_branch = context.get("default_branch") or "main"
        work_branch = (cfg.get("work_branch") or "").strip() or default_branch
        namespace = (cfg.get("namespace") or "").strip().strip("/")

        try:
            client = self.gitlab_client_factory(cfg["url"], cfg["token"])
            if not namespace:
                namespace = client.current_user()["username"]
            full_path = f"{namespace}/{name}"
            project = client.get_project(full_path)
            if project and not project.get("empty_repo"):
                msg = (f"GitLab-Projekt '{full_path}' existiert bereits und enthält Commits – "
                       "es wird nicht verändert. Bitte anderen Namen wählen oder manuell verbinden.")
                log_callback(f"✖ {msg}")
                problems.append(f"GitLab: {msg}")
                return None
            if project:
                log_callback(f"GitLab: Verwende vorhandenes leeres Projekt {project.get('web_url', full_path)}")
            else:
                log_callback(f"GitLab: Lege Projekt '{full_path}' an...")
                ns_id = client.get_namespace_id(namespace) if cfg.get("namespace") else None
                project = client.create_project(
                    name, ns_id, default_branch,
                    visibility=cfg.get("visibility") or "private",
                    description=context.get("description", ""),
                )
                log_callback(f"Erfolg: GitLab-Projekt angelegt: {project.get('web_url', full_path)}")
        except GitLabError as e:
            log_callback(f"✖ GitLab-Fehler: {e}")
            problems.append(f"GitLab: {e}")
            return None

        remote_url = project.get("ssh_url_to_repo") if cfg.get("use_ssh") else project.get("http_url_to_repo")
        res = self._git(target_dir, "remote", "add", "origin", remote_url)
        if res.returncode != 0:
            res = self._git(target_dir, "remote", "set-url", "origin", remote_url)
        log_callback(f"Git-Remote 'origin' gesetzt: {remote_url}")

        remote_default = project.get("default_branch")
        based_on_remote = False
        if remote_default and not project.get("empty_repo"):
            if remote_default != default_branch:
                log_callback(
                    f"Hinweis: Der Server verwendet '{remote_default}' als Default-Branch statt '{default_branch}'."
                )
            default_branch = remote_default
            res = self._git(target_dir, "fetch", "origin", default_branch)
            if res.returncode != 0:
                output = res.stderr.strip() or res.stdout.strip()
                log_callback(f"✖ git fetch fehlgeschlagen: {output}")
                problems.append(f"GitLab 'git fetch': {_summarize_output(output)}")
                return None
            # Local branches start at the server's initial README commit; the project commit goes on top.
            base = f"refs/remotes/origin/{default_branch}"
            self._git(target_dir, "update-ref", f"refs/heads/{default_branch}", base)
            if work_branch != default_branch:
                self._git(target_dir, "update-ref", f"refs/heads/{work_branch}", base)
            self._git(target_dir, "symbolic-ref", "HEAD", f"refs/heads/{work_branch}")
            self._git(target_dir, "branch", f"--set-upstream-to=origin/{default_branch}", default_branch)
            based_on_remote = True
            log_callback(f"Lokale Branches basieren auf origin/{default_branch}; Arbeits-Branch: {work_branch}")

        return {
            "client": client,
            "project": project,
            "default_branch": default_branch,
            "work_branch": work_branch,
            "based_on_remote": based_on_remote,
            "create_mr": bool(cfg.get("create_mr", True)),
            "project_name": name,
        }

    def _push_to_gitlab(self, target_dir: Path, state: dict, log_callback) -> list[str]:
        """Pushes the initial commit and opens a merge request work_branch -> default_branch."""
        problems: list[str] = []
        default_branch, work_branch = state["default_branch"], state["work_branch"]

        if state["based_on_remote"]:
            branches = [work_branch]
        else:
            # Empty existing project: the first push has to create the default branch
            # (only allowed for Maintainers/Owners).
            current = self._git(target_dir, "symbolic-ref", "--short", "HEAD").stdout.strip() or default_branch
            if current != default_branch:
                self._git(target_dir, "branch", "-m", current, default_branch)
            branches = [default_branch]
            if work_branch != default_branch:
                self._git(target_dir, "branch", work_branch)
                self._git(target_dir, "symbolic-ref", "HEAD", f"refs/heads/{work_branch}")
                branches.append(work_branch)

        for branch in branches:
            log_callback(f"Pushe '{branch}' nach GitLab...")
            # --no-verify: the local pre-push hook would block the default branch and run tests
            res = self._git(target_dir, "push", "--no-verify", "-u", "origin", branch)
            if res.returncode != 0:
                output = res.stderr.strip() or res.stdout.strip()
                log_callback(f"✖ Push von '{branch}' fehlgeschlagen: {output}")
                hint = ""
                if "default branch" in output.lower() or "protected branch" in output.lower():
                    hint = " – Ein Owner/Maintainer muss den Default-Branch anlegen bzw. freigeben."
                problems.append(f"GitLab-Push '{branch}': {_summarize_output(output)}{hint}")
                return problems
            log_callback(f"Erfolg: git push -u origin {branch}")

        # A MR only makes sense if the work branch carries the project commit on top of the server's default branch
        if state["create_mr"] and state["based_on_remote"] and work_branch != default_branch:
            try:
                mr = state["client"].create_merge_request(
                    state["project"]["id"], work_branch, default_branch,
                    f"Initiales Projekt-Setup: {state['project_name']}",
                )
                log_callback(f"Merge Request angelegt: {mr.get('web_url', '')}")
            except GitLabError as e:
                log_callback(f"✖ Merge Request konnte nicht angelegt werden: {e}")
                problems.append(f"GitLab Merge Request: {e}")
        return problems

    # ── GitHub ──────────────────────────────────────────────────────────────

    def _prepare_github_remote(self, target_dir: Path, context: dict, log_callback, problems: list[str]) -> dict | None:
        """Creates (or reuses an empty) GitHub repository, adds 'origin' and bases the local branches on it.

        Returns the state needed for pushing, or None if the GitHub step failed.
        """
        cfg = context["github"]
        name = context["project_name"]
        default_branch = context.get("default_branch") or "main"
        work_branch = (cfg.get("work_branch") or "").strip() or default_branch
        raw_owner = (cfg.get("owner") or cfg.get("namespace") or "").strip().strip("/")

        try:
            client = self.github_client_factory(cfg.get("url", ""), cfg.get("token", ""))
            curr_user = {}
            try:
                curr_user = client.current_user() or {}
            except GitHubError:
                raise
            except Exception:
                pass
            curr_login = curr_user.get("login", "")
            curr_name = curr_user.get("name", "")

            # Intelligente Owner-Erkennung (persönlicher Account vs. Organisation)
            create_owner = None
            if raw_owner:
                is_self = (curr_login and raw_owner.lower() == curr_login.lower()) or \
                          (curr_name and raw_owner.lower() == curr_name.lower()) or \
                          (not re.match(r'^[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$', raw_owner))
                if is_self:
                    if curr_login and raw_owner.lower() != curr_login.lower():
                        log_callback(f"Hinweis: '{raw_owner}' ist ein Anzeigename. Verwende GitHub-Account '@{curr_login}'.")
                    owner = curr_login or raw_owner
                    create_owner = None
                else:
                    owner = raw_owner
                    create_owner = raw_owner
            else:
                owner = curr_login or "user"
                create_owner = None

            if not owner:
                owner = curr_login or "user"

            full_path = f"{owner}/{name}"
            repo = client.get_repo(owner, name)
            if repo and not repo.get("empty_repo") and repo.get("size", 0) > 0:
                msg = (f"GitHub-Repository '{full_path}' existiert bereits und enthält Commits – "
                       "es wird nicht verändert. Bitte anderen Namen wählen oder manuell verbinden.")
                log_callback(f"✖ {msg}")
                problems.append(f"GitHub: {msg}")
                return None
            created_new_repo = False
            if repo:
                log_callback(f"GitHub: Verwende vorhandenes leeres Repository {repo.get('html_url', full_path)}")
            else:
                log_callback(f"GitHub: Lege Repository '{full_path}' an...")
                repo = client.create_repo(
                    name,
                    owner=create_owner,
                    default_branch=default_branch,
                    visibility=cfg.get("visibility") or "private",
                    description=context.get("description", ""),
                )
                created_new_repo = True
                log_callback(f"Erfolg: GitHub-Repository angelegt: {repo.get('html_url', full_path)}")
        except GitHubError as e:
            log_callback(f"✖ GitHub-Fehler: {e}")
            problems.append(f"GitHub: {e}")
            return None

        remote_url = repo.get("ssh_url") if cfg.get("use_ssh") else (repo.get("clone_url") or repo.get("html_url"))
        res = self._git(target_dir, "remote", "add", "origin", remote_url)
        if res.returncode != 0:
            res = self._git(target_dir, "remote", "set-url", "origin", remote_url)
        log_callback(f"Git-Remote 'origin' gesetzt: {remote_url}")

        if created_new_repo:
            self._apply_github_default_branch(
                target_dir, client, owner, name, repo, default_branch, log_callback, problems
            )

        remote_default = repo.get("default_branch")
        based_on_remote = False
        if remote_default and not repo.get("empty_repo"):
            if remote_default != default_branch:
                log_callback(
                    f"Hinweis: Der Server verwendet '{remote_default}' als Default-Branch statt '{default_branch}'."
                )
            default_branch = remote_default
            res = self._git(target_dir, "fetch", "origin", default_branch)
            # A renamed branch can take a moment longer until it is readable
            for delay in (1.0, 2.0, 4.0):
                if res.returncode == 0:
                    break
                log_callback(f"GitHub synchronisiert Default-Branch '{default_branch}' noch – erneuter Fetch in {int(delay)}s...")
                self._sleep(delay)
                res = self._git(target_dir, "fetch", "origin", default_branch)
            if res.returncode != 0:
                output = res.stderr.strip() or res.stdout.strip()
                log_callback(f"✖ git fetch fehlgeschlagen: {output}")
                problems.append(f"GitHub 'git fetch': {_summarize_output(output)}")
                return None
            # Local branches start at the server's initial README commit; the project commit goes on top.
            base = f"refs/remotes/origin/{default_branch}"
            self._git(target_dir, "update-ref", f"refs/heads/{default_branch}", base)
            if work_branch != default_branch:
                self._git(target_dir, "update-ref", f"refs/heads/{work_branch}", base)
            self._git(target_dir, "symbolic-ref", "HEAD", f"refs/heads/{work_branch}")
            self._git(target_dir, "branch", f"--set-upstream-to=origin/{default_branch}", default_branch)
            based_on_remote = True
            log_callback(f"Lokale Branches basieren auf origin/{default_branch}; Arbeits-Branch: {work_branch}")

        return {
            "client": client,
            "project": repo,
            "owner": owner,
            "default_branch": default_branch,
            "work_branch": work_branch,
            "based_on_remote": based_on_remote,
            "create_pr": bool(cfg.get("create_pr", True)),
            "project_name": name,
        }

    def _apply_github_default_branch(
        self,
        target_dir: Path,
        client: GitHubClient,
        owner: str,
        name: str,
        repo: dict,
        wanted: str,
        log_callback,
        problems: list[str],
    ) -> None:
        """Renames the initial branch of a repository created just now to the configured default branch."""
        current = repo.get("default_branch")
        if not current or current == wanted:
            return
        retry_delays = (1.0, 2.0)
        for attempt in range(len(retry_delays) + 1):
            try:
                client.rename_branch(owner, name, current, wanted)
                repo["default_branch"] = wanted
                log_callback(f"GitHub: Default-Branch von '{current}' in '{wanted}' umbenannt.")
                return
            except GitHubError as e:
                # Right after creation the initial commit may not be visible yet
                if attempt < len(retry_delays) and e.status in (404, 409, 422, 500, 502, 503):
                    self._sleep(retry_delays[attempt])
                    continue
                if e.status == 403 and self._rename_github_default_branch_via_git(
                    target_dir, client, owner, name, current, wanted, log_callback
                ):
                    repo["default_branch"] = wanted
                    log_callback(
                        f"GitHub: Default-Branch per Git-Fallback von '{current}' auf '{wanted}' umgestellt."
                    )
                    return
                msg = (
                    f"Default-Branch konnte nicht in '{wanted}' umbenannt werden, er heißt weiter '{current}': {e}"
                )
                if e.status == 403:
                    msg += (
                        " – Hinweis: Zum Umbenennen per API benötigt ein Fine-Grained PAT "
                        "'Administration: Read and write' sowie 'Contents: Read and write'."
                    )
                log_callback(f"✖ {msg}")
                problems.append(f"GitHub: {msg}")
                return

    def _rename_github_default_branch_via_git(
        self,
        target_dir: Path,
        client: GitHubClient,
        owner: str,
        name: str,
        current: str,
        wanted: str,
        log_callback,
    ) -> bool:
        """Fallback when rename_branch returns 403: push commit via git, switch default_branch via PATCH, delete old."""
        set_default = getattr(client, "set_default_branch", None)
        if not callable(set_default):
            return False

        res = self._git(target_dir, "fetch", "origin", current)
        for delay in (1.0, 2.0, 4.0):
            if res.returncode == 0:
                break
            self._sleep(delay)
            res = self._git(target_dir, "fetch", "origin", current)
        if res.returncode != 0:
            return False

        res = self._git(
            target_dir,
            "push",
            "--no-verify",
            "origin",
            f"refs/remotes/origin/{current}:refs/heads/{wanted}",
        )
        if res.returncode != 0:
            return False

        retry_delays = (1.0, 2.0)
        switched = False
        for attempt in range(len(retry_delays) + 1):
            try:
                set_default(owner, name, wanted)
                switched = True
                break
            except GitHubError as e:
                if attempt < len(retry_delays) and e.status in (404, 409, 422, 500, 502, 503):
                    self._sleep(retry_delays[attempt])
                    continue
                break

        if not switched:
            self._git(target_dir, "push", "--no-verify", "origin", "--delete", wanted)
            return False

        del_res = self._git(target_dir, "push", "--no-verify", "origin", "--delete", current)
        if del_res.returncode != 0:
            output = del_res.stderr.strip() or del_res.stdout.strip()
            log_callback(
                f"Hinweis: Alter Branch '{current}' konnte auf GitHub nicht gelöscht werden: "
                f"{_summarize_output(output)}"
            )

        self._git(target_dir, "update-ref", "-d", f"refs/remotes/origin/{current}")
        return True

    @staticmethod
    def _is_transient_github_pr_error(exc: GitHubError) -> bool:
        """Returns True when a GitHub PR creation error is likely caused by freshly pushed ref propagation lag."""
        if exc.status in (404, 500, 502, 503):
            return True
        if exc.status == 422:
            msg = str(exc).lower()
            return any(
                marker in msg
                for marker in (
                    "not all refs are readable",
                    "no commits between",
                    "cannot be resolved",
                    "head",
                )
            )
        return False

    def _push_to_github(self, target_dir: Path, state: dict, log_callback) -> list[str]:
        """Pushes the initial commit and opens a pull request work_branch -> default_branch."""
        problems: list[str] = []
        default_branch, work_branch = state["default_branch"], state["work_branch"]

        if state["based_on_remote"]:
            branches = [work_branch]
        else:
            # Empty existing repository: the first push has to create the default branch
            current = self._git(target_dir, "symbolic-ref", "--short", "HEAD").stdout.strip() or default_branch
            if current != default_branch:
                self._git(target_dir, "branch", "-m", current, default_branch)
            branches = [default_branch]
            if work_branch != default_branch:
                self._git(target_dir, "branch", work_branch)
                self._git(target_dir, "symbolic-ref", "HEAD", f"refs/heads/{work_branch}")
                branches.append(work_branch)

        for branch in branches:
            log_callback(f"Pushe '{branch}' nach GitHub...")
            res = self._git(target_dir, "push", "--no-verify", "-u", "origin", branch)
            if res.returncode != 0:
                output = res.stderr.strip() or res.stdout.strip()
                log_callback(f"✖ Push von '{branch}' fehlgeschlagen: {output}")
                problems.append(f"GitHub-Push '{branch}': {_summarize_output(output)}")
                return problems
            log_callback(f"Erfolg: git push -u origin {branch}")

        # A PR only makes sense if the work branch carries the project commit on top of the server's default branch
        if state["create_pr"] and state["based_on_remote"] and work_branch != default_branch:
            retry_delays = (1.0, 2.0, 3.0)
            for attempt in range(len(retry_delays) + 1):
                try:
                    pr = state["client"].create_pull_request(
                        state["owner"],
                        state["project_name"],
                        work_branch,
                        default_branch,
                        f"Initiales Projekt-Setup: {state['project_name']}",
                    )
                    log_callback(f"Pull Request angelegt: {pr.get('html_url', '')}")
                    break
                except GitHubError as e:
                    if "not all refs are readable" in str(e).lower():
                        contents_checker = getattr(state["client"], "has_contents_read_access", None)
                        if callable(contents_checker) and contents_checker(state["owner"], state["project_name"]) is False:
                            msg = (
                                f"{e} – Dem GitHub-Token fehlt die Berechtigung 'Contents: Read-only' "
                                "(oder 'Read and write') für dieses Repository. "
                                "Bitte im Fine-Grained PAT unter 'Repository permissions → Contents' aktivieren."
                            )
                            log_callback(f"✖ Pull Request konnte nicht angelegt werden: {msg}")
                            problems.append(f"GitHub Pull Request: {msg}")
                            break
                    if attempt < len(retry_delays) and self._is_transient_github_pr_error(e):
                        delay = retry_delays[attempt]
                        log_callback(
                            f"GitHub synchronisiert die neuen Refs noch – erneuter Versuch für Pull Request in {int(delay)}s..."
                        )
                        self._sleep(delay)
                        continue
                    hint = ""
                    if "not all refs are readable" in str(e).lower():
                        hint = (
                            " – Hinweis: Falls das Problem bestehen bleibt, prüfe die GitHub-Token-Berechtigungen "
                            "(Fine-Grained PAT benötigt 'Contents: Read-only' oder 'Read and write' sowie 'Pull requests: Read and write')."
                        )
                    log_callback(f"✖ Pull Request konnte nicht angelegt werden: {e}{hint}")
                    problems.append(f"GitHub Pull Request: {e}{hint}")
                    break
        return problems

    @staticmethod
    def uses_custom_scripts(template_meta: dict) -> bool:
        """Returns True if any file of the template writes the custom scripts."""
        path = template_meta.get("path")
        if not path:
            return False
        return any(
            b"custom_scripts" in file.read_bytes() for file in Path(path).rglob("*.j2") if file.is_file()
        )

    @staticmethod
    def uses_entry_points(template_meta: dict) -> bool:
        """Returns True if the template writes the custom scripts to [project.scripts]."""
        path = template_meta.get("path")
        pyproject = Path(path) / "pyproject.toml.j2" if path else None
        return bool(
            pyproject and pyproject.is_file() and "custom_scripts" in pyproject.read_text(encoding="utf-8")
        )

    def _enrich_context(self, context: dict, template_meta: dict) -> dict:
        """Returns a copy of context enriched with select/text option defaults and Android package fields."""
        ctx = dict(context)
        options = template_meta.get("options", [])
        option_ids = set()

        for opt in options:
            opt_id = opt.get("id")
            if not opt_id:
                continue
            option_ids.add(opt_id)
            opt_type = opt.get("type", "bool")
            if opt_type in ("select", "text") and (opt_id not in ctx or ctx.get(opt_id) in (None, "")):
                if "default" in opt:
                    ctx[opt_id] = opt.get("default")

        if "package_prefix" in ctx or "package_prefix" in option_ids:
            raw_prefix = str(ctx.get("package_prefix") or "com.example").strip().strip(".")
            prefix_segments: list[str] = []
            for raw_seg in raw_prefix.split("."):
                cleaned = re.sub(r"[^a-z0-9_]", "", raw_seg.lower())
                if not cleaned:
                    continue
                if cleaned[0].isdigit():
                    cleaned = f"_{cleaned}"
                prefix_segments.append(cleaned)
            if not prefix_segments:
                prefix_segments = ["com", "example"]

            raw_slug = str(ctx.get("project_slug") or ctx.get("project_name") or "app")
            app_segment = re.sub(r"[^a-z0-9]", "", raw_slug.lower()) or "app"
            if app_segment[0].isdigit():
                app_segment = f"app{app_segment}"

            ctx["package_prefix"] = ".".join(prefix_segments)
            ctx["application_id"] = f"{ctx['package_prefix']}.{app_segment}"
            ctx["package_name"] = ctx["application_id"]
            ctx["package_path"] = ctx["application_id"].replace(".", "/")

            raw_name = str(ctx.get("project_name") or "AndroidApp")
            words = [w for w in re.split(r"[^a-zA-Z0-9]+", raw_name) if w]
            pascal = "".join(w[0].upper() + w[1:] for w in words)
            if not pascal or pascal[0].isdigit():
                pascal = f"AndroidApp{pascal}"
            ctx["app_class_name"] = pascal

            if ctx.get("min_sdk") in (None, ""):
                ctx["min_sdk"] = "26"
            else:
                ctx["min_sdk"] = str(ctx["min_sdk"])
            if ctx.get("target_sdk") in (None, ""):
                ctx["target_sdk"] = "36"
            else:
                ctx["target_sdk"] = str(ctx["target_sdk"])

        # Shell commands in [project.scripts] make the whole pyproject.toml unusable
        if ctx.get("custom_scripts") and self.uses_entry_points(template_meta):
            ctx["custom_scripts"], ctx["skipped_scripts"] = split_entry_points(ctx["custom_scripts"])

        icon_ctx = compute_icon_context(
            ctx.get("app_icon_path"),
            template_meta.get("id", ""),
            str(ctx.get("project_name") or ""),
        )
        ctx.update(icon_ctx)

        template_id = template_meta.get("id", "")
        if supports_release_script(template_id):
            if RELEASE_SCRIPT_OPTION_ID not in ctx or ctx.get(RELEASE_SCRIPT_OPTION_ID) is None:
                ctx[RELEASE_SCRIPT_OPTION_ID] = True
        else:
            ctx[RELEASE_SCRIPT_OPTION_ID] = False

        ctx[README_BADGES_OPTION_ID] = is_readme_badges_enabled(ctx)

        if not ctx.get("current_year"):
            ctx["current_year"] = str(datetime.now().year)

        author_val = str(ctx.get("author") or "").strip()
        project_name_val = str(ctx.get("project_name") or "App").strip() or "App"
        license_val = str(ctx.get("license") or "").strip()
        author_email_val = str(ctx.get("author_email") or "").strip()

        if not ctx.get("copyright_notice"):
            holder = author_val or project_name_val
            if license_val:
                ctx["copyright_notice"] = f"© {ctx['current_year']} {holder} ({license_val})"
            else:
                ctx["copyright_notice"] = f"© {ctx['current_year']} {holder}"

        if not ctx.get("metadata_comments"):
            comment_parts = [p for p in (license_val, author_email_val) if p]
            ctx["metadata_comments"] = " – ".join(comment_parts)

        if not ctx.get("juce_manufacturer_code"):
            ctx["juce_manufacturer_code"] = _derive_juce_code(author_val, "Manu", "M")
        if not ctx.get("juce_plugin_code"):
            slug_or_name = str(ctx.get("project_slug") or project_name_val)
            ctx["juce_plugin_code"] = _derive_juce_code(slug_or_name, "Plg1", "P")

        return ctx

    def _should_include(self, rel_path: Path, filename: str, conditions: list[dict], context: dict) -> bool:
        """Returns False if a when-condition is not met."""
        if filename:
            full_rel = str(rel_path / filename).replace("\\", "/")
        else:
            full_rel = str(rel_path).replace("\\", "/").rstrip("/") + "/"
        for entry in conditions:
            pattern = entry.get("pattern", "")
            ctx_key = entry.get("when", "")
            target_val = entry.get("value")
            target_vals = entry.get("values")
            not_val = entry.get("not_value")
            if full_rel.startswith(pattern) or full_rel.rstrip("/") == pattern.rstrip("/"):
                if target_vals is not None:
                    if context.get(ctx_key) not in target_vals:
                        return False
                elif target_val is not None:
                    if context.get(ctx_key) != target_val:
                        return False
                elif not_val is not None:
                    if context.get(ctx_key) == not_val:
                        return False
                elif not context.get(ctx_key, False):
                    return False
        return True

    def _merge_gitignore(self, existing_text: str, incoming_text: str) -> str:
        """Merges two gitignore contents while avoiding duplicate lines."""
        existing_lines = existing_text.splitlines()
        incoming_lines = incoming_text.splitlines()
        existing_set = {line.strip() for line in existing_lines if line.strip()}

        merged = list(existing_lines)
        for line in incoming_lines:
            stripped = line.strip()
            if stripped and stripped not in existing_set:
                merged.append(line)
                existing_set.add(stripped)
        return "\n".join(merged) + "\n"

    def _init_git_repo(self, target_dir: Path, log_callback, initial_branch: str | None = None) -> bool:
        """Initializes git repository if not already present. Returns False if git init failed."""
        if not (target_dir / ".git").exists():
            log_callback("Initialisiere Git Repository...")
            cmd = ["git", "init"] + (["-b", initial_branch] if initial_branch else [])
            res = self._run_hidden(cmd, cwd=target_dir, capture_output=True, text=True)
            if res.returncode != 0:
                log_callback(f"✖ Git-Fehler: {res.stderr.strip() or res.stdout.strip()}")
                return False
            log_callback(f"Erfolg: {' '.join(cmd)}")
        return True

    def _set_git_identity(self, target_dir: Path, name: str | None, email: str | None, log_callback) -> bool:
        """Sets the commit identity for this repository only. Empty values keep the global setting."""
        for key, value in (("user.name", name), ("user.email", email)):
            value = (value or "").strip()
            if not value:
                continue
            res = self._run_hidden(
                ["git", "config", "--local", key, value], cwd=target_dir, capture_output=True, text=True
            )
            if res.returncode != 0:
                log_callback(f"✖ Git-Fehler: {res.stderr.strip() or res.stdout.strip()}")
                return False
            log_callback(f"Git-Identität gesetzt: {key} = {value}")
        return True

    def _set_git_aliases(self, target_dir: Path, log_callback) -> bool:
        """Adds the default aliases to this repository only. An alias the repository already has is kept."""
        for name, command in GIT_ALIASES.items():
            key = f"alias.{name}"
            existing = self._run_hidden(
                ["git", "config", "--local", "--get", key], cwd=target_dir, capture_output=True, text=True
            )
            if existing.returncode == 0:
                continue
            res = self._run_hidden(
                ["git", "config", "--local", key, command], cwd=target_dir, capture_output=True, text=True
            )
            if res.returncode != 0:
                log_callback(f"✖ Git-Fehler: {res.stderr.strip() or res.stdout.strip()}")
                return False
            log_callback(f"Git-Alias gesetzt: git {name}")
        return True

    def _install_git_hooks(
        self,
        target_dir: Path,
        selected_hooks: list[str],
        log_callback,
        enable_autotag: bool = False,
        enable_smart_tests: bool = True,
        enable_renew_tag_on_push: bool = False,
        test_cmd: str | None = None,
        enable_build_exe: bool = False,
        build_cmd: str | None = None,
        artifact_pattern: str | None = None,
        enable_deploy_artifact: bool = False,
        external_repo: str | None = None,
        external_repo_branch: str | None = None,
        external_repo_dir: str | None = None,
        enable_markdown_lint: bool = True,
        markdown_lint_cmd: str | None = None,
        enable_json_lint: bool = True,
        json_lint_cmd: str | None = None,
        enable_yaml_lint: bool = False,
        yaml_lint_cmd: str | None = None,
        enable_lint_gate: bool = False,
        lint_cmd: str | None = None,
        app_icon: str | None = None,
    ):
        """Copies selected git hooks to .git/hooks/, sets executable permissions, and configures tags/smart tests/build/deploy/linters if enabled."""
        git_hooks_dir = target_dir / ".git" / "hooks"
        git_hooks_dir.mkdir(parents=True, exist_ok=True)

        for hook_id in selected_hooks:
            src = self.hooks_dir / hook_id
            if src.is_file():
                dst = git_hooks_dir / hook_id
                shutil.copy2(src, dst)
                try:
                    # Grant execute permissions (POSIX / Git Bash)
                    dst.chmod(dst.stat().st_mode | 0o755)
                except OSError:
                    pass
                log_callback(f"Git-Hook installiert: {hook_id}")

        has_pre_push = "pre-push" in selected_hooks
        has_pre_commit = "pre-commit" in selected_hooks
        if has_pre_push:
            if not has_pre_commit:
                src_pre_commit = self.hooks_dir / "pre-commit"
                if src_pre_commit.is_file():
                    dst_pre_commit = git_hooks_dir / "pre-commit"
                    shutil.copy2(src_pre_commit, dst_pre_commit)
                    try:
                        # Grant execute permissions (POSIX / Git Bash)
                        dst_pre_commit.chmod(dst_pre_commit.stat().st_mode | 0o755)
                    except OSError:
                        pass
                    log_callback("Git-Hook installiert: pre-commit (Main/Master-Commit-Schutz passend zu pre-push)")
                scans_flag = "false"
            else:
                scans_flag = "true"
            try:
                self._run_hidden(
                    ["git", "config", "hooks.protectmaincommit", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True,
                )
                self._run_hidden(
                    ["git", "config", "hooks.precommitscans", scans_flag],
                    cwd=target_dir,
                    check=False,
                    capture_output=True,
                )
                log_callback("Git-Konfiguration: Commit-Schutz/Warnung auf main/master (hooks.protectmaincommit) passend zu pre-push aktiviert.")
            except Exception as e:
                log_callback(f"Warnung: Main/Master-Commit-Schutz konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.protectmaincommit", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True,
                )
                self._run_hidden(
                    ["git", "config", "hooks.precommitscans", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True,
                )
            except Exception:
                pass

        if enable_autotag:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.autotag", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                self._run_hidden(
                    ["git", "config", "push.followTags", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Automatisches Tagging (hooks.autotag & push.followTags) aktiviert.")
            except Exception as e:
                log_callback(f"Warnung: Git-Tagging konnte nicht konfiguriert werden: {e}")

        if enable_smart_tests:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.smarttests", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Smarte Testausführung (hooks.smarttests) aktiviert.")
            except Exception as e:
                log_callback(f"Warnung: Smarte Testausführung konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.smarttests", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
            except Exception:
                pass

        if enable_renew_tag_on_push:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.renewtagonpush", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                self._run_hidden(
                    ["git", "config", "push.followTags", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Tag-Erneuerung beim Push (hooks.renewtagonpush & push.followTags) aktiviert.")
            except Exception as e:
                log_callback(f"Warnung: Tag-Erneuerung konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.renewtagonpush", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
            except Exception:
                pass

        if test_cmd and test_cmd.strip():
            try:
                self._run_hidden(
                    ["git", "config", "hooks.testcmd", test_cmd.strip()],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback(f"Git-Konfiguration: Benutzerdefinierter Testbefehl (hooks.testcmd='{test_cmd.strip()}') gesetzt.")
            except Exception as e:
                log_callback(f"Warnung: hooks.testcmd konnte nicht gesetzt werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "--unset", "hooks.testcmd"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
            except Exception:
                pass

        if enable_build_exe:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.buildexe", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Exe-Build vor Push (hooks.buildexe) aktiviert.")
                if build_cmd and build_cmd.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.buildcmd", build_cmd.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
                    log_callback(f"Git-Konfiguration: Build-Befehl (hooks.buildcmd='{build_cmd.strip()}') gesetzt.")
                else:
                    self._run_hidden(
                        ["git", "config", "--unset", "hooks.buildcmd"],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
            except Exception as e:
                log_callback(f"Warnung: hooks.buildexe konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.buildexe", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
            except Exception:
                pass

        if artifact_pattern and artifact_pattern.strip():
            try:
                self._run_hidden(
                    ["git", "config", "hooks.artifactpattern", artifact_pattern.strip()],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback(f"Git-Konfiguration: Artefakt-Muster (hooks.artifactpattern='{artifact_pattern.strip()}') gesetzt.")
            except Exception as e:
                log_callback(f"Warnung: hooks.artifactpattern konnte nicht gesetzt werden: {e}")

        if enable_deploy_artifact:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.deployartifact", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Artefakt-Deploy ins externe Repo (hooks.deployartifact) aktiviert.")
                if external_repo and external_repo.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.externalrepo", external_repo.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
                    log_callback(f"Git-Konfiguration: Externes Repo (hooks.externalrepo='{external_repo.strip()}') gesetzt.")
                if external_repo_branch and external_repo_branch.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.externalrepobranch", external_repo_branch.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
                if external_repo_dir and external_repo_dir.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.externalrepodir", external_repo_dir.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
            except Exception as e:
                log_callback(f"Warnung: hooks.deployartifact konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.deployartifact", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
            except Exception:
                pass

        if enable_markdown_lint:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.markdownlint", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Markdown-Linter (hooks.markdownlint) aktiviert.")
                if markdown_lint_cmd and markdown_lint_cmd.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.markdownlintcmd", markdown_lint_cmd.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
                    log_callback(f"Git-Konfiguration: Markdown-Linter-Befehl (hooks.markdownlintcmd='{markdown_lint_cmd.strip()}') gesetzt.")
                else:
                    self._run_hidden(
                        ["git", "config", "--unset", "hooks.markdownlintcmd"],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
            except Exception as e:
                log_callback(f"Warnung: hooks.markdownlint konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.markdownlint", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Markdown-Linter (hooks.markdownlint) deaktiviert.")
            except Exception:
                pass

        if enable_json_lint:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.jsonlint", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: JSON-Linter (hooks.jsonlint) aktiviert.")
                if json_lint_cmd and json_lint_cmd.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.jsonlintcmd", json_lint_cmd.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
                    log_callback(f"Git-Konfiguration: JSON-Linter-Befehl (hooks.jsonlintcmd='{json_lint_cmd.strip()}') gesetzt.")
                else:
                    self._run_hidden(
                        ["git", "config", "--unset", "hooks.jsonlintcmd"],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
            except Exception as e:
                log_callback(f"Warnung: hooks.jsonlint konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.jsonlint", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: JSON-Linter (hooks.jsonlint) deaktiviert.")
            except Exception:
                pass

        if enable_yaml_lint:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.yamllint", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: YAML-Linter (hooks.yamllint) aktiviert.")
                if yaml_lint_cmd and yaml_lint_cmd.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.yamllintcmd", yaml_lint_cmd.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
                    log_callback(f"Git-Konfiguration: YAML-Linter-Befehl (hooks.yamllintcmd='{yaml_lint_cmd.strip()}') gesetzt.")
                else:
                    self._run_hidden(
                        ["git", "config", "--unset", "hooks.yamllintcmd"],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
            except Exception as e:
                log_callback(f"Warnung: hooks.yamllint konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.yamllint", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
            except Exception:
                pass

        if enable_lint_gate:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.lintgate", "true"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
                log_callback("Git-Konfiguration: Code-Linter-Gate (hooks.lintgate) aktiviert.")
                if lint_cmd and lint_cmd.strip():
                    self._run_hidden(
                        ["git", "config", "hooks.lintcmd", lint_cmd.strip()],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
                    log_callback(f"Git-Konfiguration: Code-Linter-Befehl (hooks.lintcmd='{lint_cmd.strip()}') gesetzt.")
                else:
                    self._run_hidden(
                        ["git", "config", "--unset", "hooks.lintcmd"],
                        cwd=target_dir,
                        check=False,
                        capture_output=True
                    )
            except Exception as e:
                log_callback(f"Warnung: hooks.lintgate konnte nicht konfiguriert werden: {e}")
        else:
            try:
                self._run_hidden(
                    ["git", "config", "hooks.lintgate", "false"],
                    cwd=target_dir,
                    check=False,
                    capture_output=True
                )
            except Exception:
                pass

        if app_icon and app_icon.strip():
            try:
                self._run_hidden(
                    ["git", "config", "hooks.appicon", app_icon.strip()],
                    cwd=target_dir,
                    check=False,
                    capture_output=True,
                )
                log_callback(
                    f"Git-Konfiguration: App-Icon für Build-Hook (hooks.appicon='{app_icon.strip()}') gesetzt."
                )
            except Exception as e:
                log_callback(f"Warnung: hooks.appicon konnte nicht gesetzt werden: {e}")


    def _log_protected_branch_hint(self, target_dir: Path, log_callback):
        """Logs a warning when pre-push protection is active and the current branch is main or master."""
        try:
            res = self._git(target_dir, "symbolic-ref", "--short", "HEAD")
            branch = (res.stdout or "").strip() if res.returncode == 0 else ""
        except Exception:
            branch = ""
        if branch in {"main", "master"}:
            log_callback(
                f"⚠ Hinweis: Pre-Push-Schutz für 'main'/'master' ist aktiv und der aktuelle Branch ist '{branch}'. "
                f"Bitte vor 'git add'/'git commit' einen Feature-Branch anlegen (z. B. 'git switch -c feature/<name>'), "
                f"da direkte Pushes blockiert sind und Commits auf '{branch}' vom Pre-Commit-Hook abgefangen werden."
            )

    def _install_agent_configs(
        self,
        target_dir: Path,
        selected_rules: list[str],
        selected_skills: list[str],
        log_callback,
        project_name: str | None = None,
        protect_main_branch: bool = False,
    ):
        """Copies chosen rules and skills into .agents/ and generates AGENTS.md."""
        agents_dir = target_dir / ".agents"
        rules_dir = agents_dir / "rules"
        skills_dir = agents_dir / "skills"
        rules_dir.mkdir(parents=True, exist_ok=True)
        skills_dir.mkdir(parents=True, exist_ok=True)

        manifest = self.get_agent_manifest()
        active_rules_info: list[dict] = []
        active_skills_info: list[dict] = []

        # Copy rules
        for rule in manifest.get("rules", []):
            if rule.get("id") in selected_rules:
                rel_file = rule.get("file")
                src_file = self.agent_configs_dir / rel_file
                if src_file.is_file():
                    dst_file = rules_dir / src_file.name
                    shutil.copy2(src_file, dst_file)
                    active_rules_info.append(rule)
                    log_callback(f"Agent-Regel hinzugefügt: {rule.get('name')}")

        # Copy skills
        for skill in manifest.get("skills", []):
            if skill.get("id") in selected_skills:
                rel_folder = skill.get("folder")
                src_folder = self.agent_configs_dir / rel_folder
                if src_folder.is_dir():
                    dst_folder = skills_dir / src_folder.name
                    if dst_folder.exists():
                        shutil.rmtree(dst_folder)
                    shutil.copytree(src_folder, dst_folder)
                    active_skills_info.append(skill)
                    log_callback(f"Agent-Skill hinzugefügt: {skill.get('name')}")

        # Generate AGENTS.md in project root
        agents_md_content = self._generate_agents_md_content(
            active_rules_info,
            active_skills_info,
            project_name=project_name or target_dir.name,
            protect_main_branch=protect_main_branch,
        )
        (target_dir / "AGENTS.md").write_text(agents_md_content, encoding="utf-8")
        log_callback("AGENTS.md im Projektstamm generiert.")

    def _generate_agents_md_content(
        self,
        active_rules_info: list[dict],
        active_skills_info: list[dict],
        project_name: str | None = None,
        protect_main_branch: bool = False,
    ) -> str:
        """Generates the content for AGENTS.md conforming to Markdownlint conventions."""
        intro = (
            f"Dieses Projekt ('{project_name}') enthält projektspezifische Richtlinien und Skills für Coding-Agenten im Verzeichnis `.agents/`."
            if project_name
            else "Dieses Projekt enthält projektspezifische Richtlinien und Skills für Coding-Agenten im Verzeichnis `.agents/`."
        )
        lines = [
            "# Agent Workspace Configuration",
            "",
            intro,
            "",
            "## Aktive Regeln (`.agents/rules/`)",
            "",
        ]
        if active_rules_info:
            for r in active_rules_info:
                lines.append(f"- **{r.get('name')}**: {r.get('description')}")
        else:
            lines.append("- Keine spezifischen Regeln ausgewählt.")

        lines.extend([
            "",
            "## Aktive Skills (`.agents/skills/`)",
            "",
        ])
        if active_skills_info:
            for s in active_skills_info:
                lines.append(f"- **{s.get('name')}**: {s.get('description')}")
        else:
            lines.append("- Keine spezifischen Skills ausgewählt.")

        lines.extend([
            "",
            "## Richtlinien für KI-Agenten",
            "",
            "1. Lies vor größeren Änderungen die anwendbaren Regeln in `.agents/rules/`.",
            "2. Verwende die Skills in `.agents/skills/` für automatisierte Workflows wie Reviews und Tests.",
            "3. Behalte die Projektstruktur sauber und folge den etablierten Konventionen.",
        ])
        if protect_main_branch:
            lines.append(
                "4. **Branch-Schutz aktiv**: Ein Pre-Push-Hook blockiert direkte Pushes auf `main`/`master`. "
                "Lege vor `git add`/`git commit` stets einen Feature-Branch an (z. B. `git switch -c feature/<name>`) "
                "und weise den Nutzer auf mögliche Push-Probleme hin, falls direkt auf `main`/`master` gearbeitet wird."
            )
        return "\n".join(lines).rstrip() + "\n"

    def preview(self, template_id: str, context: dict) -> dict[str, dict]:
        """Generates an in-memory simulation of the resulting project structure and files."""
        template_meta = self.templates.get(template_id)
        if not template_meta:
            raise ValueError(f"Template '{template_id}' nicht gefunden.")

        context = self._enrich_context(context, template_meta)
        template_path: Path = template_meta["path"]
        env = self._create_jinja_env(template_path)
        file_conditions: list[dict] = template_meta.get("file_conditions", [])
        files_map: dict[str, dict] = {}

        # 1. Pre-init generated items
        pre_init_hooks = template_meta.get("hooks", {}).get("pre_init", [])
        has_uv_init = any("uv" in cmd and "init" in cmd for cmd in pre_init_hooks)
        has_uv_venv = any("uv" in cmd and "venv" in cmd for cmd in pre_init_hooks)

        if has_uv_venv:
            files_map[".venv"] = {"is_dir": True, "content": None, "source": "uv venv"}
        if has_uv_init:
            files_map[".python-version"] = {"is_dir": False, "content": "3.12\n", "source": "uv init"}
            files_map[".gitignore"] = {
                "is_dir": False,
                "content": ".venv/\n__pycache__/\n*.pyc\n.ruff_cache/\n.pytest_cache/\ndist/\nbuild/\n",
                "source": "uv init"
            }

        # 2. Git repository & hooks
        files_map[".git"] = {"is_dir": True, "content": None, "source": "git init"}
        selected_git_hooks = context.get("selected_git_hooks", [])
        protect_main_branch = bool(
            context.get("enable_git_hooks", False)
            and "pre-push" in selected_git_hooks
        )
        if context.get("enable_git_hooks", False):
            files_map[".git/hooks"] = {"is_dir": True, "content": None, "source": "git hooks"}
            for hook_id in selected_git_hooks:
                hook_file = self.hooks_dir / hook_id
                hook_content = hook_file.read_text(encoding="utf-8") if hook_file.is_file() else "# Hook script"
                files_map[f".git/hooks/{hook_id}"] = {
                    "is_dir": False,
                    "content": hook_content,
                    "source": f"Hook '{hook_id}'"
                }
            if protect_main_branch and "pre-commit" not in selected_git_hooks:
                hook_file = self.hooks_dir / "pre-commit"
                hook_content = hook_file.read_text(encoding="utf-8") if hook_file.is_file() else "# Hook script"
                files_map[".git/hooks/pre-commit"] = {
                    "is_dir": False,
                    "content": hook_content,
                    "source": "Hook 'pre-commit' (Main/Master-Schutz für pre-push)"
                }

        # 3. Agent configs
        if context.get("enable_agent_configs", False):
            files_map[".agents"] = {"is_dir": True, "content": None, "source": "Agenten-Setup"}
            files_map[".agents/rules"] = {"is_dir": True, "content": None, "source": "Agenten-Regeln"}
            files_map[".agents/skills"] = {"is_dir": True, "content": None, "source": "Agenten-Skills"}

            manifest = self.get_agent_manifest()
            selected_rules = context.get("selected_agent_rules", [])
            active_rules_info: list[dict] = []
            for rule in manifest.get("rules", []):
                if rule.get("id") in selected_rules:
                    src_file = self.agent_configs_dir / rule.get("file", "")
                    content = src_file.read_text(encoding="utf-8") if src_file.is_file() else ""
                    files_map[f".agents/rules/{src_file.name}"] = {
                        "is_dir": False,
                        "content": content,
                        "source": f"Regel: {rule.get('name')}"
                    }
                    active_rules_info.append(rule)

            selected_skills = context.get("selected_agent_skills", [])
            active_skills_info: list[dict] = []
            for skill in manifest.get("skills", []):
                if skill.get("id") in selected_skills:
                    s_folder = skill.get("folder", "")
                    src_skill_file = self.agent_configs_dir / s_folder / "SKILL.md"
                    content = src_skill_file.read_text(encoding="utf-8") if src_skill_file.is_file() else ""
                    files_map[f".agents/skills/{Path(s_folder).name}/SKILL.md"] = {
                        "is_dir": False,
                        "content": content,
                        "source": f"Skill: {skill.get('name')}"
                    }
                    active_skills_info.append(skill)

            # AGENTS.md
            agents_md_content = self._generate_agents_md_content(
                active_rules_info,
                active_skills_info,
                project_name=context.get("project_name"),
                protect_main_branch=protect_main_branch,
            )
            files_map["AGENTS.md"] = {
                "is_dir": False,
                "content": agents_md_content,
                "source": "AGENTS.md"
            }

        # 4. Template files
        for root, dirs, files in template_path.walk():
            rel_path = root.relative_to(template_path)
            if rel_path != Path(".") and not self._should_include(rel_path, "", file_conditions, context):
                dirs.clear()
                continue

            if "template.yaml" in files:
                files.remove("template.yaml")

            rendered_dir_str = env.from_string(str(rel_path)).render(context).replace("\\", "/")
            if rendered_dir_str and rendered_dir_str != ".":
                files_map[rendered_dir_str] = {"is_dir": True, "content": None, "source": "Template"}

            for file in files:
                if not self._should_include(rel_path, file, file_conditions, context):
                    continue

                dest_filename = file[:-3] if file.endswith(".j2") else file
                dest_filename = env.from_string(dest_filename).render(context)
                full_rel_path = (Path(rendered_dir_str) / dest_filename).as_posix() if rendered_dir_str and rendered_dir_str != "." else dest_filename

                if file.endswith(".j2"):
                    try:
                        template = env.get_template(str(rel_path / file).replace("\\", "/"))
                        rendered_content = template.render(context)
                    except Exception as e:
                        rendered_content = f"# Fehler beim Rendern: {e}"

                    if dest_filename == ".gitignore" and ".gitignore" in files_map:
                        rendered_content = self._merge_gitignore(files_map[".gitignore"]["content"] or "", rendered_content)

                    if full_rel_path == "README.md":
                        rendered_content = inject_readme_badges(rendered_content, context)

                    files_map[full_rel_path] = {
                        "is_dir": False,
                        "content": rendered_content,
                        "source": f"Template ({file})"
                    }
                else:
                    src_file = root / file
                    is_binary = False
                    try:
                        content = src_file.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        is_binary = True
                        content = f"[Binärdatei: {src_file.stat().st_size} Bytes]"

                    if dest_filename == ".gitignore" and ".gitignore" in files_map:
                        content = self._merge_gitignore(files_map[".gitignore"]["content"] or "", content)

                    if full_rel_path == "README.md" and not is_binary:
                        content = inject_readme_badges(content, context)

                    files_map[full_rel_path] = {
                        "is_dir": False,
                        "content": content,
                        "source": f"Template ({file})"
                    }

        # 5. Optional app icon files
        if context.get("has_app_icon") and context.get("app_icon_path"):
            planned_icons = get_planned_icon_entries(
                Path(context["app_icon_path"]),
                template_id,
                str(context.get("project_name") or "app"),
            )
            for rel_icon_path, desc in planned_icons.items():
                parts = rel_icon_path.split("/")
                for idx in range(1, len(parts)):
                    parent_dir = "/".join(parts[:idx])
                    if parent_dir not in files_map:
                        files_map[parent_dir] = {
                            "is_dir": True,
                            "content": None,
                            "source": "App-Icon",
                        }
                files_map[rel_icon_path] = {
                    "is_dir": False,
                    "content": f"[{desc}]\nQuelle: {context['app_icon_path']}",
                    "source": "App-Icon",
                }

        # 6. Optional release script (scripts/release.ps1)
        if is_release_script_enabled(template_id, context):
            if "scripts" not in files_map:
                files_map["scripts"] = {
                    "is_dir": True,
                    "content": None,
                    "source": "Release-Skript",
                }
            files_map[RELEASE_SCRIPT_REL_PATH] = {
                "is_dir": False,
                "content": render_release_script(
                    template_id, context, assets_dir=self.assets_dir
                ),
                "source": "Release-Skript",
            }

        return files_map

    def find_retrofit_conflicts(
        self,
        target_dir: Path,
        selected_hooks: list[str] | None = None,
        selected_rules: list[str] | None = None,
        selected_skills: list[str] | None = None,
        project_name: str | None = None,
    ) -> list[Path]:
        """Lists existing files (relative to target_dir) that a retrofit would replace with other content."""
        conflicts: list[Path] = []

        def check(src: Path, dst: Path):
            if src.is_file() and dst.is_file() and not _same_content(src, dst):
                conflicts.append(dst.relative_to(target_dir))

        hooks = list(selected_hooks or [])
        if "pre-push" in hooks and "pre-commit" not in hooks:
            hooks.append("pre-commit")  # is installed along with pre-push
        for hook_id in hooks:
            check(self.hooks_dir / hook_id, target_dir / ".git" / "hooks" / hook_id)

        if selected_rules or selected_skills:
            manifest = self.get_agent_manifest()
            rules = [r for r in manifest.get("rules", []) if r.get("id") in (selected_rules or [])]
            skills = [s for s in manifest.get("skills", []) if s.get("id") in (selected_skills or [])]
            for rule in rules:
                src = self.agent_configs_dir / rule.get("file", "")
                check(src, target_dir / ".agents" / "rules" / src.name)
            for skill in skills:
                src_folder = self.agent_configs_dir / skill.get("folder", "")
                dst_folder = target_dir / ".agents" / "skills" / src_folder.name
                if not src_folder.is_dir() or not dst_folder.is_dir():
                    continue
                # The whole folder is replaced, so own additional files count as well
                for dst in sorted(p for p in dst_folder.rglob("*") if p.is_file()):
                    src = src_folder / dst.relative_to(dst_folder)
                    if not src.is_file() or not _same_content(src, dst):
                        conflicts.append(dst.relative_to(target_dir))

            agents_md = target_dir / "AGENTS.md"
            if agents_md.is_file():
                new_content = self._generate_agents_md_content(
                    [r for r in rules if (self.agent_configs_dir / r.get("file", "")).is_file()],
                    [s for s in skills if (self.agent_configs_dir / s.get("folder", "")).is_dir()],
                    project_name=project_name or target_dir.name,
                )
                old_bytes = agents_md.read_bytes().replace(b"\r\n", b"\n")
                if old_bytes != new_content.encode("utf-8"):
                    conflicts.append(Path("AGENTS.md"))
        return conflicts

    @staticmethod
    def _backup_files(target_dir: Path, files: list[Path], log_callback) -> Path | None:
        """Copies files (relative to target_dir) to a new backup folder before they are replaced."""
        if not files:
            return None
        git_dir = target_dir / ".git"
        # Inside .git the backup cannot be committed by accident
        root = git_dir / "scaffolder-backup" if git_dir.is_dir() else target_dir / ".scaffolder-backup"
        root.mkdir(parents=True, exist_ok=True)
        backup_dir = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=root))
        for rel in files:
            # "git-hooks" instead of ".git/hooks" keeps the backup easy to browse
            dest_rel = Path("git-hooks") / rel.name if rel.parts[0] == ".git" else rel
            dest = backup_dir / dest_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target_dir / rel, dest)
            log_callback(f"Gesichert: {rel.as_posix()}")
        log_callback(f"Sicherungsordner: {backup_dir}")
        return backup_dir

    def retrofit_hooks(
        self,
        target_dir: Path,
        selected_hooks: list[str],
        log_callback=print,
        enable_autotag: bool = False,
        enable_smart_tests: bool = True,
        enable_renew_tag_on_push: bool = False,
        test_cmd: str | None = None,
        enable_build_exe: bool = False,
        build_cmd: str | None = None,
        artifact_pattern: str | None = None,
        enable_deploy_artifact: bool = False,
        external_repo: str | None = None,
        external_repo_branch: str | None = None,
        external_repo_dir: str | None = None,
        enable_markdown_lint: bool = True,
        markdown_lint_cmd: str | None = None,
        enable_json_lint: bool = True,
        json_lint_cmd: str | None = None,
        enable_yaml_lint: bool = False,
        yaml_lint_cmd: str | None = None,
        enable_lint_gate: bool = False,
        lint_cmd: str | None = None,
        app_icon: str | None = None,
    ):
        """Retrofits git hooks into an existing project folder. Replaced hooks are backed up first."""
        self._init_git_repo(target_dir, log_callback)
        self._backup_files(
            target_dir, self.find_retrofit_conflicts(target_dir, selected_hooks=selected_hooks), log_callback
        )
        self._install_git_hooks(
            target_dir,
            selected_hooks,
            log_callback,
            enable_autotag=enable_autotag,
            enable_smart_tests=enable_smart_tests,
            enable_renew_tag_on_push=enable_renew_tag_on_push,
            test_cmd=test_cmd,
            enable_build_exe=enable_build_exe,
            build_cmd=build_cmd,
            artifact_pattern=artifact_pattern,
            enable_deploy_artifact=enable_deploy_artifact,
            external_repo=external_repo,
            external_repo_branch=external_repo_branch,
            external_repo_dir=external_repo_dir,
            enable_markdown_lint=enable_markdown_lint,
            markdown_lint_cmd=markdown_lint_cmd,
            enable_json_lint=enable_json_lint,
            json_lint_cmd=json_lint_cmd,
            enable_yaml_lint=enable_yaml_lint,
            yaml_lint_cmd=yaml_lint_cmd,
            enable_lint_gate=enable_lint_gate,
            lint_cmd=lint_cmd,
            app_icon=app_icon,
        )
        if "pre-push" in selected_hooks:
            self._log_protected_branch_hint(target_dir, log_callback)

    def retrofit_agent_configs(
        self,
        target_dir: Path,
        selected_rules: list[str],
        selected_skills: list[str],
        log_callback=print,
        project_name: str | None = None
    ):
        """Retrofits agent rules, skills, and AGENTS.md. Replaced files are backed up first."""
        conflicts = self.find_retrofit_conflicts(
            target_dir,
            selected_rules=selected_rules,
            selected_skills=selected_skills,
            project_name=project_name,
        )
        self._backup_files(target_dir, conflicts, log_callback)
        self._install_agent_configs(
            target_dir,
            selected_rules,
            selected_skills,
            log_callback,
            project_name=project_name or target_dir.name
        )

    @staticmethod
    def template_id_from_name(template_name: str) -> str:
        """Returns the folder name (template id) used for a template name."""
        return re.sub(r"[^a-zA-Z0-9_-]", "-", template_name.lower().strip())

    def create_template_from_project(
        self,
        source_dir: Path,
        output_dir: Path,
        template_name: str,
        language: str,
        description: str,
        log_callback=print
    ) -> Path:
        """Derives a new template from an existing project folder and stores it in output_dir/<template id>."""
        if not source_dir.is_dir():
            raise ValueError(f"Quellverzeichnis '{source_dir}' existiert nicht.")

        slug = self.template_id_from_name(template_name)
        target_tpl_dir = output_dir / slug
        if target_tpl_dir.resolve().is_relative_to(source_dir.resolve()):
            raise ValueError("Der Vorlagen-Ordner darf nicht innerhalb des Quellprojekts liegen.")
        target_tpl_dir.mkdir(parents=True, exist_ok=True)

        ignored_names = {
            ".git", ".venv", "venv", "__pycache__", "node_modules",
            "target", "dist", "build", ".idea", ".vscode",
            ".agents", "AGENTS.md"
        }

        source_name = source_dir.resolve().name
        skipped_secrets: list[str] = []
        log_callback(f"Kopiere Projektdateien von '{source_dir}' nach '{target_tpl_dir}'...")

        for root, dirs, files in source_dir.walk():
            dirs[:] = [d for d in dirs if d not in ignored_names]
            rel_root = root.relative_to(source_dir)
            dest_root = target_tpl_dir / _parameterize_text(rel_root.as_posix(), source_name)
            dest_root.mkdir(parents=True, exist_ok=True)

            for file in files:
                # ".git" is a file in worktrees and submodules
                if file in {".DS_Store", "Thumbs.db", ".git", "AGENTS.md"}:
                    continue
                if _is_secret_file(file):
                    skipped_secrets.append((rel_root / file).as_posix())
                    continue
                src_file = root / file
                dest_file = dest_root / _parameterize_text(file, source_name)

                try:
                    text = src_file.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    text = None
                param_text = _parameterize_text(text, source_name) if text is not None else None
                has_name = text is not None and (
                    "{{ project_name }}" in param_text or "{{ project_slug }}" in param_text
                )
                if has_name or (text is not None and file.endswith(".j2")):
                    # Only .j2 files are rendered later. Rendering drops one trailing newline.
                    if param_text.endswith("\n"):
                        param_text += "\n"
                    dest_file.with_name(f"{dest_file.name}.j2").write_text(param_text, encoding="utf-8")
                else:
                    shutil.copy2(src_file, dest_file)

        if skipped_secrets:
            log_callback("Nicht übernommen (mögliche Zugangsdaten): " + ", ".join(sorted(skipped_secrets)))

        tpl_config = {
            "name": template_name,
            "language": language or "Universal",
            "description": description or f"Vorlage basierend auf {source_name}",
            "options": [
                {"id": "github_actions", "label": "CI-Workflow einbinden", "default": True}
            ],
            "hooks": {}
        }
        lang_lower = language.lower()
        if lang_lower == "python":
            tpl_config["hooks"] = {
                "pre_init": [["uv", "init"], ["uv", "venv"]],
                "post_create": [["uv", "sync"]]
            }
        elif lang_lower in {"rust", "cargo"}:
            tpl_config["hooks"] = {
                "post_create": [["cargo", "check"]]
            }
        elif lang_lower in {"typescript", "javascript", "node"}:
            tpl_config["hooks"] = {
                "post_create": [["npm", "install"]]
            }

        with open(target_tpl_dir / "template.yaml", "w", encoding="utf-8") as f:
            yaml.safe_dump(tpl_config, f, allow_unicode=True, sort_keys=False)

        log_callback(f"Vorlage '{template_name}' erfolgreich in '{target_tpl_dir}' erstellt.")
        self.reload_templates()
        return target_tpl_dir

    def _commit_initial(self, target_dir: Path, log_callback, is_cancelled=None) -> list[str]:
        """Stages all files and creates initial commit using --no-verify. Returns failed steps."""
        problems: list[str] = []
        log_callback("Erstelle initialen Git Commit...")
        commands = [
            ["git", "add", "."],
            ["git", "commit", "-m", "initial commit", "--no-verify"]
        ]
        for cmd in commands:
            if is_cancelled and is_cancelled():
                raise InterruptedError(CANCEL_MESSAGE)
            res = self._run_hidden(cmd, cwd=target_dir, capture_output=True, text=True,
                                   is_cancelled=is_cancelled)
            if res.returncode != 0:
                output = res.stderr.strip() or res.stdout.strip()
                log_callback(f"✖ Git-Fehler: {output}")
                problems.append(f"'{' '.join(cmd[:2])}': {_summarize_output(output)}")
            else:
                log_callback(f"Erfolg: {' '.join(cmd)}")
        return problems


# Backward compatibility alias
ProjectGenerator = TemplateManager