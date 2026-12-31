import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from py_project_init.core.generator import TemplateManager


def get_git_bash() -> str:
    """Finds Git's bash executable on Windows, or default bash on Unix."""
    if os.name == "nt":
        candidates = [
            Path(r"C:\Program Files\Git\bin\bash.exe"),
            Path(r"C:\Program Files\Git\usr\bin\bash.exe"),
            Path(r"C:\Program Files (x86)\Git\bin\bash.exe"),
        ]
        for c in candidates:
            if c.exists():
                return str(c)
    return "bash"


class TestGitHooks(unittest.TestCase):
    def setUp(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.hooks_dir = self.base_dir / "hooks"
        self.manager = TemplateManager(self.base_dir / "templates", hooks_dir=self.hooks_dir)
        self.bash = get_git_bash()

    def test_all_expected_hooks_discovered(self):
        """Ensures all client-side workflow hooks are present and discovered."""
        expected_hooks = [
            "pre-commit",
            "commit-msg",
            "prepare-commit-msg",
            "post-commit",
            "post-checkout",
            "post-merge",
            "pre-rebase",
            "pre-push",
        ]
        available_hooks = self.manager.get_available_hooks()
        hook_ids = {h["id"] for h in available_hooks}

        for hook in expected_hooks:
            self.assertIn(hook, hook_ids, f"Hook '{hook}' missing from available hooks")

    def test_commit_msg_hook_validation(self):
        """Tests that commit-msg enforces Conventional Commits."""
        hook_path = self.hooks_dir / "commit-msg"
        self.assertTrue(hook_path.exists())

        with tempfile.NamedTemporaryFile("w+", delete=False, encoding="utf-8") as f:
            f.write("bad commit message\n")
            f.flush()
            bad_msg_path = f.name

        with tempfile.NamedTemporaryFile("w+", delete=False, encoding="utf-8") as f:
            f.write("feat(core): implement git hooks integration\n")
            f.flush()
            good_msg_path = f.name

        try:
            # Bad message should fail (exit code 1)
            res_bad = subprocess.run(
                [self.bash, str(hook_path), bad_msg_path],
                capture_output=True,
                text=True
            )
            self.assertNotEqual(res_bad.returncode, 0, "commit-msg should reject non-conventional message")

            # Good message should succeed (exit code 0)
            res_good = subprocess.run(
                [self.bash, str(hook_path), good_msg_path],
                capture_output=True,
                text=True
            )
            self.assertEqual(res_good.returncode, 0, f"commit-msg failed on valid message: {res_good.stderr}")

            # Verify breaking change message variants succeed
            for valid_breaking in [
                "feat!: breaking api change here\n",
                "breaking: drop legacy database support\n",
                "breaking(auth): change token header\n",
                "BREAKING CHANGE: drop v1 endpoints\n",
            ]:
                with tempfile.NamedTemporaryFile("w+", delete=False, encoding="utf-8") as bf:
                    bf.write(valid_breaking)
                    bf.flush()
                    bf_path = bf.name
                try:
                    res = subprocess.run([self.bash, str(hook_path), bf_path], capture_output=True, text=True)
                    self.assertEqual(res.returncode, 0, f"Failed on valid breaking message '{valid_breaking.strip()}': {res.stderr}")
                finally:
                    if os.path.exists(bf_path):
                        os.remove(bf_path)
        finally:
            if os.path.exists(bad_msg_path):
                os.remove(bad_msg_path)
            if os.path.exists(good_msg_path):
                os.remove(good_msg_path)

    def test_prepare_commit_msg_branch_prefix(self):
        """Tests that prepare-commit-msg extracts issue keys from branch names."""
        hook_path = self.hooks_dir / "prepare-commit-msg"
        self.assertTrue(hook_path.exists())

        with tempfile.NamedTemporaryFile("w+", delete=False, encoding="utf-8") as f:
            f.write("initial text\n")
            f.flush()
            msg_path = f.name

        try:
            env = os.environ.copy()
            env["GIT_BRANCH_OVERRIDE"] = "feature/PROJ-456-add-auth"
            res = subprocess.run(
                [self.bash, str(hook_path), msg_path, "message"],
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res.returncode, 0, f"prepare-commit-msg failed: {res.stderr}")
            with open(msg_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("PROJ-456", content)
        finally:
            if os.path.exists(msg_path):
                os.remove(msg_path)

    def test_pre_rebase_protection(self):
        """Tests that pre-rebase blocks rebasing main or master."""
        hook_path = self.hooks_dir / "pre-rebase"
        self.assertTrue(hook_path.exists())

        # Rebasing main should be blocked
        res_main = subprocess.run(
            [self.bash, str(hook_path), "upstream", "main"],
            capture_output=True,
            text=True
        )
        self.assertNotEqual(res_main.returncode, 0)

        # Rebasing feature branch should be allowed
        res_feat = subprocess.run(
            [self.bash, str(hook_path), "upstream", "feature/my-work"],
            capture_output=True,
            text=True
        )
        self.assertEqual(res_feat.returncode, 0, f"pre-rebase failed: {res_feat.stderr}")

    def test_pre_push_protection(self):
        """Tests that pre-push blocks direct pushes to main or master."""
        hook_path = self.hooks_dir / "pre-push"
        self.assertTrue(hook_path.exists())

        env = os.environ.copy()
        env["GIT_PRE_PUSH_SKIP_TESTS"] = "1"

        # Simulating stdin for git pre-push: <local ref> <local sha> <remote ref> <remote sha>
        input_main = "refs/heads/main 123456 refs/heads/main 000000\n"
        res_main = subprocess.run(
            [self.bash, str(hook_path), "origin", "git@github.com:repo.git"],
            input=input_main,
            env=env,
            capture_output=True,
            text=True
        )
        self.assertNotEqual(res_main.returncode, 0)

        input_feat = "refs/heads/feature/abc 123456 refs/heads/feature/abc 000000\n"
        res_feat = subprocess.run(
            [self.bash, str(hook_path), "origin", "git@github.com:repo.git"],
            input=input_feat,
            env=env,
            capture_output=True,
            text=True
        )
        self.assertEqual(res_feat.returncode, 0, f"pre-push failed: {res_feat.stderr}")

    def test_pre_push_node_test_gate(self):
        """Tests that pre-push executes the Node/TypeScript test suite before pushing."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            pkg = proj / "package.json"
            pkg.write_text('{\n  "scripts": {\n    "test": "node -e \\"console.log(\'running-vitest-test\')\\""\n  }\n}\n', encoding="utf-8")

            env = os.environ.copy()
            env.pop("GIT_PRE_PUSH_SKIP_TESTS", None)

            input_feat = "refs/heads/feature/abc 123456 refs/heads/feature/abc 000000\n"
            res = subprocess.run(
                [self.bash, str(hook_path), "origin", "git@github.com:repo.git"],
                cwd=proj,
                input=input_feat,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res.returncode, 0, f"pre-push test gate failed: {res.stderr}")
            self.assertIn("npm test vor dem Push aus", res.stdout)
            self.assertNotIn("pytest", res.stdout)

    def test_commit_lifecycle_no_premature_bump(self):
        """Verifies that an invalid commit message does not prematurely bump the version in pyproject.toml."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            # init git repo
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            # install hooks
            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            # create pyproject.toml
            pyproject = proj / "pyproject.toml"
            pyproject.write_text('[project]\nname = "test"\nversion = "1.0.0"\n', encoding="utf-8")
            (proj / "app.py").write_text("print('hello')", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            # 1. Attempt commit with invalid commit message
            res_bad = subprocess.run(
                ["git", "commit", "-m", "invalid message"],
                cwd=proj,
                capture_output=True,
                text=True
            )
            # Commit should fail
            self.assertNotEqual(res_bad.returncode, 0)

            # Check that pyproject.toml version was NOT bumped!
            content = pyproject.read_text(encoding="utf-8")
            self.assertIn('version = "1.0.0"', content)

            # 2. Commit with valid conventional message in non-interactive mode
            env = os.environ.copy()
            env["GIT_HOOKS_NON_INTERACTIVE"] = "1"
            res_good = subprocess.run(
                ["git", "commit", "-m", "feat(core): initial working feature"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res_good.returncode, 0, f"Valid commit failed: {res_good.stderr}")
            # Changelog should have been generated
            self.assertTrue((proj / "CHANGELOG.md").exists())

    def test_post_commit_interactive_bump(self):
        """Verifies that post-commit correctly bumps version and amends commit when chosen interactively."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            pyproject = proj / "pyproject.toml"
            pyproject.write_text('[project]\nname = "test"\nversion = "1.0.0"\n', encoding="utf-8")
            (proj / "app.py").write_text("print('hello')", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            # Commit with interactive simulation: input='2\n' (Minor bump)
            env = os.environ.copy()
            env["GIT_HOOKS_FORCE_INTERACTIVE"] = "1"
            env.pop("GIT_HOOKS_NON_INTERACTIVE", None)
            env.pop("CI", None)

            # Enable autotag in repository
            subprocess.run(["git", "config", "hooks.autotag", "true"], cwd=proj, check=True)

            res = subprocess.run(
                ["git", "commit", "-m", "feat(calc): add calculator"],
                cwd=proj,
                input="2\n",
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res.returncode, 0, f"Commit failed: {res.stderr}")

            # Verify pyproject.toml was bumped to 1.1.0 in working tree
            content = pyproject.read_text(encoding="utf-8")
            self.assertIn('version = "1.1.0"', content)

            # Verify commit HEAD contains the bumped version
            head_pyproject = subprocess.check_output(
                ["git", "show", "HEAD:pyproject.toml"],
                cwd=proj,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertIn('version = "1.1.0"', head_pyproject)

            # Verify CHANGELOG.md was generated with SemVer v1.1.0
            changelog = (proj / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("## SemVer v1.1.0", changelog)
            self.assertIn("feat(calc): add calculator", changelog)

            # Verify git tag v1.1.0 was created on HEAD
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v1.1.0", tags)
            tag_commit = subprocess.check_output(["git", "rev-parse", "v1.1.0^{commit}"], cwd=proj, text=True).strip()
            head_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            self.assertEqual(tag_commit, head_commit)

            # Verify push.followTags was set
            follow_tags = subprocess.check_output(["git", "config", "--get", "push.followTags"], cwd=proj, text=True).strip()
            self.assertEqual(follow_tags, "true")

            # Verify interactive SemVer outputs
            combined_output = res.stdout + res.stderr
            self.assertIn("Aktuelle SemVer: v1.0.0", combined_output)
            self.assertIn("SemVer danach: v1.1.0", combined_output)

    def test_post_commit_interactive_skip(self):
        """Verifies that selecting skip ('s') interactively preserves version and outputs unchanged SemVer."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            pyproject = proj / "pyproject.toml"
            pyproject.write_text('[project]\nname = "test"\nversion = "1.0.0"\n', encoding="utf-8")
            (proj / "app.py").write_text("print('hello')", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            env = os.environ.copy()
            env["GIT_HOOKS_FORCE_INTERACTIVE"] = "1"
            env.pop("GIT_HOOKS_NON_INTERACTIVE", None)
            env.pop("CI", None)

            res = subprocess.run(
                ["git", "commit", "-m", "chore: minor cleanups"],
                cwd=proj,
                input="s\n",
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res.returncode, 0, f"Commit failed: {res.stderr}")

            # Verify current SemVer output before query and unchanged SemVer output afterwards
            combined_output = res.stdout + res.stderr
            self.assertIn("Aktuelle SemVer: v1.0.0", combined_output)
            self.assertIn("SemVer danach: v1.0.0 (unverändert)", combined_output)

            # Version remains unchanged
            content = pyproject.read_text(encoding="utf-8")
            self.assertIn('version = "1.0.0"', content)

    def test_post_commit_auto_bump_typescript(self):
        """Verifies that non-interactive commit in a Node/TS project bumps package.json according to Conventional Commits."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.autotag", "true"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            pkg = proj / "package.json"
            pkg.write_text('{\n  "name": "ts-test",\n  "version": "0.1.0"\n}\n', encoding="utf-8")
            (proj / "index.ts").write_text("console.log('v1');\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            env = os.environ.copy()
            env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

            # 1. feat -> minor bump (0.1.0 -> 0.2.0)
            res1 = subprocess.run(
                ["git", "commit", "-m", "feat: add user authentication"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res1.returncode, 0, f"feat commit failed: {res1.stderr}")
            self.assertIn('"version": "0.2.0"', pkg.read_text(encoding="utf-8"))
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v0.2.0", tags)

            # 2. fix -> patch bump (0.2.0 -> 0.2.1)
            (proj / "index.ts").write_text("console.log('v2');\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            res2 = subprocess.run(
                ["git", "commit", "-m", "fix: resolve token expiry bug"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res2.returncode, 0, f"fix commit failed: {res2.stderr}")
            self.assertIn('"version": "0.2.1"', pkg.read_text(encoding="utf-8"))
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v0.2.1", tags)

            # 3. feat! -> major bump (0.2.1 -> 1.0.0)
            (proj / "index.ts").write_text("console.log('v3');\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            res3 = subprocess.run(
                ["git", "commit", "-m", "feat!: breaking change to auth API"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res3.returncode, 0, f"feat! commit failed: {res3.stderr}")
            self.assertIn('"version": "1.0.0"', pkg.read_text(encoding="utf-8"))
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v1.0.0", tags)

            # Verify changelog has all sections
            changelog = (proj / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("## SemVer v1.0.0", changelog)
            self.assertIn("## SemVer v0.2.1", changelog)
            self.assertIn("## SemVer v0.2.0", changelog)

    def test_post_commit_auto_bump_rust(self):
        """Verifies that non-interactive commit in a Rust project bumps Cargo.toml according to Conventional Commits."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.autotag", "true"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            cargo = proj / "Cargo.toml"
            cargo.write_text('[package]\nname = "rust-test"\nversion = "0.1.0"\nedition = "2021"\n', encoding="utf-8")
            (proj / "main.rs").write_text("fn main() {}\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            env = os.environ.copy()
            env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

            # 1. feat -> minor bump (0.1.0 -> 0.2.0)
            res1 = subprocess.run(
                ["git", "commit", "-m", "feat(parser): add AST builder"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res1.returncode, 0, f"feat commit failed: {res1.stderr}")
            self.assertIn('version = "0.2.0"', cargo.read_text(encoding="utf-8"))
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v0.2.0", tags)

            # 2. fix(parser)!: breaking change -> major bump (0.2.0 -> 1.0.0)
            (proj / "main.rs").write_text("fn main() { println!(\"v2\"); }\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            res2 = subprocess.run(
                ["git", "commit", "-m", "fix(parser)!: replace error types with custom enum"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res2.returncode, 0, f"fix! commit failed: {res2.stderr}")
            self.assertIn('version = "1.0.0"', cargo.read_text(encoding="utf-8"))
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v1.0.0", tags)

            # Verify changelog has all sections
            changelog = (proj / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("## SemVer v1.0.0", changelog)
            self.assertIn("## SemVer v0.2.0", changelog)

    def test_post_commit_non_bumping_commit_types(self):
        """Verifies that non-bumping commits (docs, chore, style) do not bump version."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            pkg = proj / "package.json"
            pkg.write_text('{\n  "name": "ts-test",\n  "version": "1.0.0"\n}\n', encoding="utf-8")
            (proj / "README.md").write_text("# Hello\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            env = os.environ.copy()
            env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

            res = subprocess.run(
                ["git", "commit", "-m", "docs: update getting started guide"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(res.returncode, 0, f"docs commit failed: {res.stderr}")
            # Version should NOT have changed
            self.assertIn('"version": "1.0.0"', pkg.read_text(encoding="utf-8"))

    def test_pre_commit_unity_meta_validation(self):
        """Verifies that pre-commit blocks staged assets in Assets/ missing .meta files, and allows when present."""
        hook_path = self.hooks_dir / "pre-commit"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            # Create Unity marker and an asset without .meta
            (proj / "ProjectSettings").mkdir()
            (proj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.0.38f1\n", encoding="utf-8")
            (proj / "Assets" / "Scripts").mkdir(parents=True)
            script_file = proj / "Assets" / "Scripts" / "Player.cs"
            script_file.write_text("public class Player {}\n", encoding="utf-8")

            # Stage only the .cs file
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            # Pre-commit should fail because Player.cs.meta is missing
            res_bad = subprocess.run(
                [self.bash, str(hook_path)],
                cwd=proj,
                capture_output=True,
                text=True,
                check=False
            )
            self.assertNotEqual(res_bad.returncode, 0)
            self.assertIn("Player.cs", res_bad.stderr)
            self.assertIn(".meta", res_bad.stderr)

            # Now add Player.cs.meta and stage it
            (proj / "Assets" / "Scripts" / "Player.cs.meta").write_text("fileFormatVersion: 2\nguid: 1234567890abcdef1234567890abcdef\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            # Pre-commit should succeed now
            res_good = subprocess.run(
                [self.bash, str(hook_path)],
                cwd=proj,
                capture_output=True,
                text=True,
                check=False
            )
            self.assertEqual(res_good.returncode, 0, f"pre-commit failed on valid unity assets: {res_good.stderr}")

    def test_post_commit_auto_bump_unity(self):
        """Verifies that non-interactive commit in a Unity project bumps ProjectSettings.asset bundleVersion."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.autotag", "true"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            (proj / "ProjectSettings").mkdir()
            settings = proj / "ProjectSettings" / "ProjectSettings.asset"
            settings.write_text("PlayerSettings:\n  productName: UnityTest\n  bundleVersion: 0.1.0\n", encoding="utf-8")
            (proj / "README.md").write_text("# Game\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            env = os.environ.copy()
            env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

            # 1. feat -> minor bump (0.1.0 -> 0.2.0)
            res1 = subprocess.run(
                ["git", "commit", "-m", "feat(player): add player jump"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                check=False
            )
            self.assertEqual(res1.returncode, 0, f"feat commit failed: {res1.stderr}")
            self.assertIn("bundleVersion: 0.2.0", settings.read_text(encoding="utf-8"))
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v0.2.0", tags)

            # 2. fix -> patch bump (0.2.0 -> 0.2.1)
            (proj / "README.md").write_text("# Game v2\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            res2 = subprocess.run(
                ["git", "commit", "-m", "fix(physics): fix gravity scale"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                check=False
            )
            self.assertEqual(res2.returncode, 0, f"fix commit failed: {res2.stderr}")
            self.assertIn("bundleVersion: 0.2.1", settings.read_text(encoding="utf-8"))
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v0.2.1", tags)

    def test_pre_push_smart_tests_behavior(self):
        """Verifies that pre-push skips test suite when only config/docs change, and runs all tests when code changes."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.smarttests", "true"], cwd=proj, check=True)

            # Initial commit with pyproject.toml, dummy test, and code
            (proj / "pyproject.toml").write_text('[project]\nname = "smart-proj"\nversion = "0.1.0"\n', encoding="utf-8")
            (proj / "README.md").write_text("# Smart Proj\n", encoding="utf-8")
            (proj / "src").mkdir()
            (proj / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")
            (proj / "tests").mkdir()
            (proj / "tests" / "test_sample.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: initial commit"], cwd=proj, check=True)

            main_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            # Create a feature branch
            subprocess.run(["git", "checkout", "-b", "feature/docs-only"], cwd=proj, check=True)

            # 1. Modify ONLY config/markdown files (non-code)
            (proj / "README.md").write_text("# Smart Proj Documentation\n", encoding="utf-8")
            (proj / "config.yaml").write_text("debug: false\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "docs: update documentation and yaml config"], cwd=proj, check=True)

            docs_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            # Simulate push with stdin: pushing feature branch with base on main
            push_input_docs = f"refs/heads/feature/docs-only {docs_sha} refs/heads/feature/docs-only {main_sha}\n"
            res_docs = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input_docs,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res_docs.returncode, 0, f"pre-push failed: {res_docs.stderr}")
            self.assertIn("hooks.smarttests", res_docs.stdout)
            self.assertIn("Keine Codedateien", res_docs.stdout)
            self.assertIn("Test-Gate", res_docs.stdout)
            self.assertNotIn("Führe pytest vor dem Push aus", res_docs.stdout)

            # 2. Modify a code file (e.g. .py)
            (proj / "src" / "main.py").write_text("print('hello world!')\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "fix: improve main output"], cwd=proj, check=True)

            code_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            push_input_code = f"refs/heads/feature/docs-only {code_sha} refs/heads/feature/docs-only {docs_sha}\n"
            res_code = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input_code,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res_code.returncode, 0, f"pre-push failed: {res_code.stderr}")
            self.assertIn("Codedateien wurden", res_code.stdout)
            self.assertNotIn("Test-Gate", res_code.stdout)

            # 3. When hooks.smarttests is disabled (false), non-code changes do NOT skip test gate
            subprocess.run(["git", "config", "hooks.smarttests", "false"], cwd=proj, check=True)
            (proj / "README.md").write_text("# Smart Proj v3\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "docs: update again"], cwd=proj, check=True)

            latest_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            push_input_disabled = f"refs/heads/feature/docs-only {latest_sha} refs/heads/feature/docs-only {code_sha}\n"
            res_disabled = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input_disabled,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res_disabled.returncode, 0, f"pre-push failed: {res_disabled.stderr}")
            self.assertNotIn("hooks.smarttests", res_disabled.stdout)
            self.assertNotIn("Test-Gate", res_disabled.stdout)

            # 4. Direct push to main is blocked
            push_input_main = f"refs/heads/main {latest_sha} refs/heads/main {main_sha}\n"
            res_main = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input_main,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertNotEqual(res_main.returncode, 0)
            self.assertIn("refs/heads/main", res_main.stderr)


    def test_pre_push_renew_tag_on_push(self):
        """Verifies that pre-push renews/forces the SemVer tag on HEAD if newer commits exist."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.renewtagonpush", "true"], cwd=proj, check=True)

            (proj / "pyproject.toml").write_text('[project]\nname = "tag-app"\nversion = "1.2.3"\n', encoding="utf-8")
            (proj / "README.md").write_text("# Hello\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: initial commit"], cwd=proj, check=True)

            initial_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            # Set initial tag on first commit
            subprocess.run(["git", "tag", "v1.2.3", initial_sha], cwd=proj, check=True)

            # Create feature branch and add a commit
            subprocess.run(["git", "checkout", "-b", "feature/my-feat"], cwd=proj, check=True)
            (proj / "README.md").write_text("# Hello Updated\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: update readme"], cwd=proj, check=True)

            feature_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            self.assertNotEqual(initial_sha, feature_sha)

            # Simulate push of feature branch
            push_input = f"refs/heads/feature/my-feat {feature_sha} refs/heads/feature/my-feat 0000000000000000000000000000000000000000\n"
            res = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res.returncode, 0, f"pre-push failed: {res.stderr}")
            self.assertIn("Tag-Erneuerung aktiv", res.stdout)
            self.assertIn("v1.2.3", res.stdout)

            # Check that tag v1.2.3 now points to feature_sha
            tag_sha = subprocess.check_output(["git", "rev-list", "-n", "1", "v1.2.3"], cwd=proj, text=True).strip()
            self.assertEqual(tag_sha, feature_sha)

    def test_pre_push_custom_test_cmd(self):
        """Verifies hooks.testcmd executes custom command and blocks push on failure."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            (proj / "README.md").write_text("# Hello\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/tests"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/tests {sha} refs/heads/feature/tests 0000000000000000000000000000000000000000\n"

            # 1. Custom test command succeeds
            subprocess.run(["git", "config", "hooks.testcmd", "echo 'CUSTOM TESTS PASSED'"], cwd=proj, check=True)
            res_ok = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res_ok.returncode, 0)
            self.assertIn("CUSTOM TESTS PASSED", res_ok.stdout)

            # 2. Custom test command fails -> blocks push
            subprocess.run(["git", "config", "hooks.testcmd", "echo 'TESTS BROKEN' && exit 1"], cwd=proj, check=True)
            res_fail = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertNotEqual(res_fail.returncode, 0)
            self.assertIn("TESTS BROKEN", res_fail.stdout)
            self.assertIn("Push abgebrochen", res_fail.stderr)

    def test_pre_push_build_exe(self):
        """Verifies hooks.buildexe triggers build and aborts push on failure."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.buildexe", "true"], cwd=proj, check=True)

            (proj / "README.md").write_text("# Hello\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/build"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/build {sha} refs/heads/feature/build 0000000000000000000000000000000000000000\n"

            # Successful build
            subprocess.run(["git", "config", "hooks.buildcmd", "mkdir -p dist && touch dist/test_app.exe"], cwd=proj, check=True)
            res_ok = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res_ok.returncode, 0, f"build failed: {res_ok.stderr}")
            self.assertIn("Exe-Build erfolgreich abgeschlossen", res_ok.stdout)
            self.assertTrue((proj / "dist" / "test_app.exe").exists())

            # Failing build -> blocks push
            subprocess.run(["git", "config", "hooks.buildcmd", "echo 'Compiler error' >&2 && exit 1"], cwd=proj, check=True)
            res_fail = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertNotEqual(res_fail.returncode, 0)
            self.assertIn("Exe-Build vor dem Push fehlgeschlagen", res_fail.stderr)

    def test_pre_push_deploy_artifact(self):
        """Verifies hooks.deployartifact synchronizes built artifact to an external git repository."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            ext_repo = base / "external_repo"
            ext_repo.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=ext_repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=ext_repo, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=ext_repo, check=True)
            subprocess.run(["git", "config", "receive.denyCurrentBranch", "updateInstead"], cwd=ext_repo, check=True)
            (ext_repo / "README.md").write_text("# External Release Repo\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=ext_repo, check=True)
            subprocess.run(["git", "commit", "-m", "init external repo"], cwd=ext_repo, check=True)

            # Main project
            proj = base / "main_proj"
            proj.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            (proj / "pyproject.toml").write_text('[project]\nname = "main-app"\nversion = "2.0.0"\n', encoding="utf-8")
            (proj / "dist").mkdir()
            (proj / "dist" / "main-app.exe").write_text("BINARY CONTENT", encoding="utf-8")

            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: release 2.0.0"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/deploy"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/deploy {sha} refs/heads/feature/deploy 0000000000000000000000000000000000000000\n"

            # Configure artifact deployment pointing to ext_repo
            subprocess.run(["git", "config", "hooks.deployartifact", "true"], cwd=proj, check=True)
            # Use forward slashes for git URL / local path
            ext_path_str = str(ext_repo).replace("\\", "/")
            subprocess.run(["git", "config", "hooks.externalrepo", ext_path_str], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.externalrepobranch", "main"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.externalrepodir", "releases"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.artifactpattern", "dist/*.exe"], cwd=proj, check=True)

            res = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            self.assertEqual(res.returncode, 0, f"deploy artifact failed: {res.stderr}\nstdout: {res.stdout}")
            self.assertIn("Artefakt erfolgreich im externen Repository aktualisiert", res.stdout)

            # Check that ext_repo received the artifact on main branch
            subprocess.run(["git", "checkout", "main"], cwd=ext_repo, check=True, capture_output=True)
            deployed_file = ext_repo / "releases" / "main-app.exe"
            self.assertTrue(deployed_file.exists(), "Deployed artifact not found in external repository!")
            self.assertEqual(deployed_file.read_text(encoding="utf-8"), "BINARY CONTENT")

    def test_post_commit_changelog_bare_url_markdownlint_wrapping(self):
        """Verifies that bare URLs in commit messages are wrapped in <> in CHANGELOG.md and preserved across commits."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "commit-msg", hooks_dir / "commit-msg")
            shutil.copy2(self.hooks_dir / "post-commit", hooks_dir / "post-commit")

            pyproject = proj / "pyproject.toml"
            pyproject.write_text('[project]\nname = "url-test"\nversion = "1.0.0"\n', encoding="utf-8")
            (proj / "app.py").write_text("print('v1')\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)

            env = os.environ.copy()
            env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

            # 1. Commit with bare URLs, already-wrapped URLs, and markdown links
            res1 = subprocess.run(
                [
                    "git",
                    "commit",
                    "-m",
                    "feat: integrate https://api.example.com/v1, see <https://docs.example.com> and [Guide](https://guide.example.com).",
                ],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res1.returncode, 0, f"First commit failed: {res1.stderr}")

            changelog1 = (proj / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("<https://api.example.com/v1>,", changelog1)
            self.assertIn("<https://docs.example.com>", changelog1)
            self.assertNotIn("<<https://docs.example.com>>", changelog1)
            self.assertIn("[Guide](https://guide.example.com).", changelog1)

            # 2. Second commit -> verify the first commit's URL stays wrapped in <> upon regeneration
            (proj / "app.py").write_text("print('v2')\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            res2 = subprocess.run(
                ["git", "commit", "-m", "fix: resolve issue from https://github.com/org/repo/issues/42"],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res2.returncode, 0, f"Second commit failed: {res2.stderr}")

            changelog2 = (proj / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("<https://api.example.com/v1>,", changelog2)
            self.assertIn("<https://github.com/org/repo/issues/42>", changelog2)


    def test_pre_push_markdown_linter(self):
        """Verifies pre-push hook validates markdown files and blocks push on syntax errors."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            # Valid markdown
            (proj / "README.md").write_text("# Project Title\n\nValid description.\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: initial commit"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/docs"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/docs {sha} refs/heads/feature/docs 0000000000000000000000000000000000000000\n"

            # 1. Valid markdown passes
            res_ok = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_ok.returncode, 0, f"Valid markdown failed: {res_ok.stderr}")
            self.assertIn("Markdown-Linting aktiv", res_ok.stdout)

            # 2. Malformed markdown with unclosed code fence and bad header fails and lists exact files
            (proj / "DOCS.md").write_text("# Docs\n\n```python\nprint('unclosed')\n", encoding="utf-8")
            (proj / "NOTES.md").write_text("#BadHeader\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "docs: broken fence and header"], cwd=proj, check=True)
            bad_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            push_bad = f"refs/heads/feature/docs {bad_sha} refs/heads/feature/docs {sha}\n"

            res_bad = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_bad,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertNotEqual(res_bad.returncode, 0, "Push with broken markdown should fail")
            self.assertIn("Ungeschlossener Code-Block", res_bad.stderr + res_bad.stdout)
            self.assertIn("FEHLER in DOCS.md:", res_bad.stderr)
            self.assertIn("FEHLER in NOTES.md:", res_bad.stderr)
            self.assertIn("FEHLER: 2 fehlerhafte Markdown-Datei(en) gefunden:", res_bad.stderr)
            self.assertIn("  - DOCS.md", res_bad.stderr)
            self.assertIn("  - NOTES.md", res_bad.stderr)

            # 3. Disabling markdown linter allows push
            subprocess.run(["git", "config", "hooks.markdownlint", "false"], cwd=proj, check=True)
            res_disabled = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_bad,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_disabled.returncode, 0, f"Push should succeed when hooks.markdownlint is false: {res_disabled.stderr}")

    def test_pre_push_json_linter(self):
        """Verifies pre-push hook validates JSON files and blocks push on syntax errors."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            # Valid JSON
            (proj / "config.json").write_text('{"name": "test", "version": 1}\n', encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: add json config"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/json-test"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/json-test {sha} refs/heads/feature/json-test 0000000000000000000000000000000000000000\n"

            # 1. Valid JSON passes
            res_ok = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_ok.returncode, 0, f"Valid JSON push failed: {res_ok.stderr}")
            self.assertIn("JSON-Linting aktiv", res_ok.stdout)

            # 2. Corrupted JSON fails
            (proj / "data.json").write_text('{"bad_json": [1, 2, }', encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: broken json"], cwd=proj, check=True)
            bad_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            push_bad = f"refs/heads/feature/json-test {bad_sha} refs/heads/feature/json-test {sha}\n"

            res_bad = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_bad,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertNotEqual(res_bad.returncode, 0, "Corrupted JSON push should fail")
            self.assertIn("FEHLER in data.json", res_bad.stderr + res_bad.stdout)
            self.assertIn("FEHLER: 1 fehlerhafte JSON-Datei(en) gefunden:", res_bad.stderr)
            self.assertIn("  - data.json", res_bad.stderr)

            # 3. Disabling json linter allows push
            subprocess.run(["git", "config", "hooks.jsonlint", "false"], cwd=proj, check=True)
            res_disabled = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_bad,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_disabled.returncode, 0, f"Push should succeed when hooks.jsonlint is false: {res_disabled.stderr}")

    def test_pre_push_optional_yamllint_and_lintgate(self):
        """Verifies optional YAML-linter and Code-Linter Gate in pre-push hook."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.yamllint", "true"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.lintgate", "true"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.lintcmd", "echo 'LINT PASSED'"], cwd=proj, check=True)

            (proj / "valid.yaml").write_text("key: value\nlist:\n  - a\n  - b\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: add yaml"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/yaml"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/yaml {sha} refs/heads/feature/yaml 0000000000000000000000000000000000000000\n"

            res_ok = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                check=False,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_ok.returncode, 0, f"Valid YAML and lint gate should pass: {res_ok.stderr}")
            self.assertIn("YAML-Linting aktiv", res_ok.stdout)
            self.assertIn("Code-Linter-Gate aktiv", res_ok.stdout)

    def test_pre_commit_blocks_android_keystore_and_local_properties(self):
        """Verifies pre-commit blocks staged .jks/.keystore and local.properties files."""
        hook_path = self.hooks_dir / "pre-commit"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            (proj / "release.jks").write_text("dummy-keystore", encoding="utf-8")
            subprocess.run(["git", "add", "release.jks"], cwd=proj, check=True)
            res_jks = subprocess.run([self.bash, str(hook_path)], cwd=proj, capture_output=True, text=True)
            self.assertNotEqual(res_jks.returncode, 0, "pre-commit should block .jks files")
            subprocess.run(["git", "rm", "--cached", "release.jks"], cwd=proj, check=True, capture_output=True)

            (proj / "local.properties").write_text("sdk.dir=C:/Android/Sdk\n", encoding="utf-8")
            subprocess.run(["git", "add", "local.properties"], cwd=proj, check=True)
            res_lp = subprocess.run([self.bash, str(hook_path)], cwd=proj, capture_output=True, text=True)
            self.assertNotEqual(res_lp.returncode, 0, "pre-commit should block local.properties")

    def test_post_commit_and_pre_push_android_gradle_versioning(self):
        """Verifies post-commit bumps versionName and versionCode in app/build.gradle.kts and pre-push reads it."""
        post_commit_hook = self.hooks_dir / "post-commit"
        pre_push_hook = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.autotag", "true"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.renewtagonpush", "true"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.smarttests", "true"], cwd=proj, check=True)

            (proj / "app").mkdir(parents=True)
            (proj / "app" / "build.gradle.kts").write_text(
                'android {\n    defaultConfig {\n        versionCode = 1\n        versionName = "0.1.0"\n    }\n}\n',
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: initial android setup"], cwd=proj, check=True)

            env = {**os.environ, "GIT_HOOKS_NON_INTERACTIVE": "1"}
            res_pc = subprocess.run(
                [self.bash, str(post_commit_hook)],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_pc.returncode, 0, f"post-commit failed: {res_pc.stderr}")
            gradle_txt = (proj / "app" / "build.gradle.kts").read_text(encoding="utf-8")
            self.assertIn('versionName = "0.2.0"', gradle_txt)
            self.assertIn("versionCode = 2", gradle_txt)
            self.assertIn("## SemVer v0.2.0", (proj / "CHANGELOG.md").read_text(encoding="utf-8"))

            subprocess.run(["git", "checkout", "-b", "feature/android-ver"], cwd=proj, check=True)
            (proj / "README.md").write_text("# Docs\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "docs: add readme"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            push_input = f"refs/heads/feature/android-ver {sha} refs/heads/feature/android-ver 0000000000000000000000000000000000000000\n"

            res_pp = subprocess.run(
                [self.bash, str(pre_push_hook), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_pp.returncode, 0, f"pre-push failed: {res_pp.stderr}")
            self.assertIn("v0.2.0", res_pp.stdout)
            tags = subprocess.check_output(["git", "tag"], cwd=proj, text=True)
            self.assertIn("v0.2.0", tags)

    def test_post_commit_and_pre_push_godot_versioning_and_smart_tests(self):
        """Verifies post-commit bumps config/version in project.godot and pre-push reads it and recognizes .gd changes."""
        post_commit_hook = self.hooks_dir / "post-commit"
        pre_push_hook = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.autotag", "true"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.renewtagonpush", "true"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.smarttests", "true"], cwd=proj, check=True)

            (proj / "project.godot").write_text(
                'config_version=5\n\n[application]\n\nconfig/name="GodotTest"\nconfig/version="0.1.0"\n',
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: initial godot setup"], cwd=proj, check=True)

            env = {**os.environ, "GIT_HOOKS_FORCE_INTERACTIVE": "1"}
            env.pop("GIT_HOOKS_NON_INTERACTIVE", None)
            env.pop("CI", None)
            res_pc = subprocess.run(
                [self.bash, str(post_commit_hook)],
                cwd=proj,
                input="2\n",
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_pc.returncode, 0, f"post-commit failed: {res_pc.stderr}")
            godot_txt = (proj / "project.godot").read_text(encoding="utf-8")
            self.assertIn('config/version="0.2.0"', godot_txt)
            self.assertIn("## SemVer v0.2.0", (proj / "CHANGELOG.md").read_text(encoding="utf-8"))
            tags_after_commit = subprocess.check_output(["git", "tag"], cwd=proj, text=True)
            self.assertIn("v0.2.0", tags_after_commit)

            # Switch to feature branch and push a .gd change to verify smart-test detection and tag renewal
            subprocess.run(["git", "checkout", "-b", "feature/godot-ver"], cwd=proj, check=True)
            (proj / "main.gd").write_text("extends Node\n", encoding="utf-8")
            subprocess.run(["git", "add", "main.gd"], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: add main script"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            push_input = f"refs/heads/feature/godot-ver {sha} refs/heads/feature/godot-ver 0000000000000000000000000000000000000000\n"

            res_pp = subprocess.run(
                [self.bash, str(pre_push_hook), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_pp.returncode, 0, f"pre-push failed: {res_pp.stderr}")
            self.assertIn("Codedateien wurden verändert", res_pp.stdout)
            self.assertIn("v0.2.0", res_pp.stdout)
            tag_sha = subprocess.check_output(["git", "rev-list", "-n", "1", "v0.2.0"], cwd=proj, text=True).strip()
            self.assertEqual(tag_sha, sha)

    def test_pre_commit_main_branch_guard_non_interactive_blocks_and_keeps_staged(self):
        """Verifies pre-commit blocks commits on main/master when pre-push protection is present and preserves staged files."""
        import shutil
        for branch_name in ("main", "master"):
            with self.subTest(branch=branch_name), tempfile.TemporaryDirectory() as temp_dir:
                proj = Path(temp_dir)
                subprocess.run(["git", "init", "-b", branch_name], cwd=proj, check=True, capture_output=True)
                subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
                subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

                hooks_dir = proj / ".git" / "hooks"
                shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
                shutil.copy2(self.hooks_dir / "pre-push", hooks_dir / "pre-push")

                (proj / "note.txt").write_text("hello\n", encoding="utf-8")
                subprocess.run(["git", "add", "note.txt"], cwd=proj, check=True)

                env = os.environ.copy()
                env["GIT_HOOKS_NON_INTERACTIVE"] = "1"
                env.pop("GIT_ALLOW_MAIN_COMMIT", None)

                res_blocked = subprocess.run(
                    ["git", "commit", "-m", "feat: direct commit on protected branch"],
                    cwd=proj,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                self.assertNotEqual(res_blocked.returncode, 0)
                self.assertIn("Pre-Push-Hook", res_blocked.stderr)
                self.assertIn(branch_name, res_blocked.stderr)
                self.assertIn("git switch -c", res_blocked.stderr)

                # Staged files remain intact so switching branches keeps them staged
                staged = subprocess.check_output(
                    ["git", "diff", "--cached", "--name-only"],
                    cwd=proj,
                    text=True,
                ).strip()
                self.assertEqual(staged, "note.txt")

                # Switching to a feature branch allows committing the staged file cleanly
                subprocess.run(["git", "switch", "-c", "feature/test-branch"], cwd=proj, check=True, capture_output=True)
                res_feat = subprocess.run(
                    ["git", "commit", "-m", "feat: commit on feature branch"],
                    cwd=proj,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                self.assertEqual(res_feat.returncode, 0, f"Feature branch commit failed: {res_feat.stderr}")

    def test_pre_commit_main_branch_guard_interactive_confirm_and_abort(self):
        """Verifies interactive warning/confirmation on main and override/disable options."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.protectmaincommit", "true"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "pre-push", hooks_dir / "pre-push")

            (proj / "app.txt").write_text("v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.txt"], cwd=proj, check=True)

            env_int = os.environ.copy()
            env_int["GIT_HOOKS_FORCE_INTERACTIVE"] = "1"
            env_int.pop("GIT_HOOKS_NON_INTERACTIVE", None)
            env_int.pop("CI", None)
            env_int.pop("GIT_ALLOW_MAIN_COMMIT", None)

            # 1. Default (Enter) aborts safely
            res_default = subprocess.run(
                [self.bash, str(hooks_dir / "pre-commit")],
                cwd=proj,
                input="\n",
                env=env_int,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertNotEqual(res_default.returncode, 0)
            self.assertIn("WARNUNG", res_default.stderr)
            self.assertIn("abgebrochen", res_default.stderr)
            staged = subprocess.check_output(["git", "diff", "--cached", "--name-only"], cwd=proj, text=True).strip()
            self.assertEqual(staged, "app.txt")

            # 2. Explicit 'n' aborts
            res_no = subprocess.run(
                [self.bash, str(hooks_dir / "pre-commit")],
                cwd=proj,
                input="n\n",
                env=env_int,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertNotEqual(res_no.returncode, 0)
            self.assertIn("WARNUNG", res_no.stderr)

            # 3. Explicit 'j' confirms and allows commit
            res_yes = subprocess.run(
                [self.bash, str(hooks_dir / "pre-commit")],
                cwd=proj,
                input="j\n",
                env=env_int,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_yes.returncode, 0, f"Interactive confirm failed: {res_yes.stderr}")
            self.assertIn("WARNUNG", res_yes.stderr)
            self.assertIn("ausdrücklich bestätigt", res_yes.stderr)

            # 4. Non-interactive override via GIT_ALLOW_MAIN_COMMIT=1 succeeds
            env_override = os.environ.copy()
            env_override["GIT_HOOKS_NON_INTERACTIVE"] = "1"
            env_override["GIT_ALLOW_MAIN_COMMIT"] = "1"
            res_override = subprocess.run(
                [self.bash, str(hooks_dir / "pre-commit")],
                cwd=proj,
                env=env_override,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_override.returncode, 0, f"Override failed: {res_override.stderr}")
            self.assertIn("GIT_ALLOW_MAIN_COMMIT=1", res_override.stderr)

            # 5. Explicitly disabling hooks.protectmaincommit disables guard even with pre-push installed
            subprocess.run(["git", "config", "hooks.protectmaincommit", "false"], cwd=proj, check=True)
            env_nonint = os.environ.copy()
            env_nonint["GIT_HOOKS_NON_INTERACTIVE"] = "1"
            env_nonint.pop("GIT_ALLOW_MAIN_COMMIT", None)
            res_disabled = subprocess.run(
                [self.bash, str(hooks_dir / "pre-commit")],
                cwd=proj,
                env=env_nonint,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_disabled.returncode, 0, f"Disabled guard failed: {res_disabled.stderr}")

    def test_pre_commit_guard_only_mode_skips_scans(self):
        """Verifies guard-only mode (hooks.precommitscans=false) still protects main but skips scans on feature branches."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.protectmaincommit", "true"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.precommitscans", "false"], cwd=proj, check=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "pre-commit", hooks_dir / "pre-commit")
            shutil.copy2(self.hooks_dir / "pre-push", hooks_dir / "pre-push")

            (proj / ".env").write_text("SECRET=123\n", encoding="utf-8")
            subprocess.run(["git", "add", ".env"], cwd=proj, check=True)

            env = os.environ.copy()
            env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

            # On main: still blocked by main/master guard
            res_main = subprocess.run(
                [self.bash, str(hooks_dir / "pre-commit")],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertNotEqual(res_main.returncode, 0)
            self.assertIn("main", res_main.stderr)

            # On feature branch: succeeds because scans are disabled
            subprocess.run(["git", "switch", "-c", "feature/guard-only"], cwd=proj, check=True, capture_output=True)
            res_feat = subprocess.run(
                [self.bash, str(hooks_dir / "pre-commit")],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res_feat.returncode, 0, f"Guard-only mode should skip .env scan on feature branch: {res_feat.stderr}")

    def test_post_checkout_warns_about_pre_push_on_main(self):
        """Verifies post-checkout emits a strong warning when checking out main with active pre-push protection."""
        import shutil
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            (proj / "README.md").write_text("# Test\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: initial"], cwd=proj, check=True, capture_output=True)

            hooks_dir = proj / ".git" / "hooks"
            shutil.copy2(self.hooks_dir / "post-checkout", hooks_dir / "post-checkout")
            shutil.copy2(self.hooks_dir / "pre-push", hooks_dir / "pre-push")

            subprocess.run(["git", "checkout", "-b", "feature/tmp"], cwd=proj, check=True, capture_output=True)
            res = subprocess.run(
                ["git", "checkout", "main"],
                cwd=proj,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(res.returncode, 0, f"Checkout main failed: {res.stderr}")
            combined = res.stdout + res.stderr
            self.assertIn("WARNUNG", combined)
            self.assertIn("Pre-Push-Hook", combined)
            self.assertIn("git add", combined)
            self.assertIn("git commit", combined)

    def _build_broken_python_env(self, stub_dir: Path, fake_uv_python: str | None = None) -> dict[str, str]:
        """Builds an env whose PATH exposes broken Windows Store-like python3/python stubs and Git utilities only."""
        stub_dir.mkdir(parents=True, exist_ok=True)
        store_msg = (
            "Python was not found; run without arguments to install from the Microsoft Store, "
            "or disable this shortcut from Settings > Apps > Advanced app settings > App execution aliases."
        )
        for name in ("python3", "python"):
            script = stub_dir / name
            with open(script, "w", encoding="utf-8", newline="\n") as f:
                f.write(f'#!/usr/bin/env bash\necho "{store_msg}" >&2\nexit 49\n')
            script.chmod(0o755)

        if fake_uv_python is not None:
            uv_script = stub_dir / "uv"
            escaped_py = fake_uv_python.replace("\\", "\\\\").replace('"', '\\"')
            with open(uv_script, "w", encoding="utf-8", newline="\n") as f:
                f.write(
                    '#!/usr/bin/env bash\n'
                    'if [ "$1" = "python" ] && [ "$2" = "find" ]; then\n'
                    f'    printf "%s\\r\\n" "{escaped_py}"\n'
                    '    exit 0\n'
                    'fi\n'
                    'exit 1\n'
                )
            uv_script.chmod(0o755)

        if os.name == "nt":
            git_root = Path(self.bash).parent.parent
            path_parts = [
                str(stub_dir),
                str(git_root / "cmd"),
                str(git_root / "mingw64" / "bin"),
                str(git_root / "usr" / "bin"),
            ]
        else:
            path_parts = [str(stub_dir), "/usr/bin", "/bin"]

        env = os.environ.copy()
        env["PATH"] = os.pathsep.join(path_parts)
        return env

    def test_pre_push_markdown_and_json_with_broken_python_stubs_no_uv(self):
        """Verifies pre-push uses awk for Markdown and cleanly skips JSON when Python stubs fail and uv is absent."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            proj = base / "godot_app"
            proj.mkdir()
            env = self._build_broken_python_env(base / "stub_bin")

            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)

            (proj / "README.md").write_text("# Tubular\n\nValid markdown file.\n", encoding="utf-8")
            (proj / "config.json").write_text('{"ok": true}\n', encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: initial commit"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/webview-adfree"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/webview-adfree {sha} refs/heads/feature/webview-adfree 0000000000000000000000000000000000000000\n"

            res_ok = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            combined_ok = res_ok.stdout + res_ok.stderr
            self.assertEqual(res_ok.returncode, 0, f"pre-push failed with valid files: {res_ok.stderr}\n{res_ok.stdout}")
            self.assertNotIn("Python was not found", combined_ok)
            self.assertIn("Markdown-Linting erfolgreich abgeschlossen", res_ok.stdout)
            self.assertIn("JSON-Linting wird übersprungen", res_ok.stdout)

            # Malformed Markdown should be caught by the awk fallback
            (proj / "DOCS.md").write_text("#Header\n\n[broken]()\n\n```gdscript\npass\n", encoding="utf-8")
            subprocess.run(["git", "add", "DOCS.md"], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "docs: add broken markdown"], cwd=proj, check=True)
            bad_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            push_bad = f"refs/heads/feature/webview-adfree {bad_sha} refs/heads/feature/webview-adfree {sha}\n"

            res_bad = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_bad,
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            combined_bad = res_bad.stdout + res_bad.stderr
            self.assertNotEqual(res_bad.returncode, 0, "awk fallback should reject malformed markdown")
            self.assertNotIn("Python was not found", combined_bad)
            self.assertIn("Überschrift ohne Leerzeichen", combined_bad)
            self.assertIn("Leeres Link-Ziel", combined_bad)
            self.assertIn("Ungeschlossener Code-Block", combined_bad)
            self.assertIn("FEHLER: 1 fehlerhafte Markdown-Datei(en) gefunden:", res_bad.stderr)
            self.assertIn("  - DOCS.md", res_bad.stderr)

    def test_pre_push_resolves_python_via_uv_when_stubs_fail(self):
        """Verifies pre-push falls back to uv python find (including CRLF stripping) when python3/python stubs fail."""
        import sys

        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            proj = base / "godot_uv_app"
            proj.mkdir()
            env = self._build_broken_python_env(base / "stub_bin", fake_uv_python=sys.executable)

            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            subprocess.run(["git", "config", "hooks.renewtagonpush", "true"], cwd=proj, check=True)

            (proj / "project.godot").write_text(
                'config_version=5\n\n[application]\n\nconfig/name="Tubular"\nconfig/version="0.1.0"\n',
                encoding="utf-8",
            )
            (proj / "README.md").write_text("# Tubular\n\nAll good.\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init godot project"], cwd=proj, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feature/uv-fallback"], cwd=proj, check=True)
            push_input = f"refs/heads/feature/uv-fallback {sha} refs/heads/feature/uv-fallback 0000000000000000000000000000000000000000\n"

            res_ok = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_input,
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            combined_ok = res_ok.stdout + res_ok.stderr
            self.assertEqual(res_ok.returncode, 0, f"pre-push failed with uv fallback: {res_ok.stderr}\n{res_ok.stdout}")
            self.assertNotIn("Python was not found", combined_ok)
            tags = subprocess.check_output(["git", "tag", "-l"], cwd=proj, text=True).splitlines()
            self.assertIn("v0.1.0", tags)

            # Invalid JSON must be caught by the uv-resolved Python interpreter
            (proj / "broken.json").write_text('{"invalid": [1, 2, }', encoding="utf-8")
            subprocess.run(["git", "add", "broken.json"], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: add broken json"], cwd=proj, check=True)
            bad_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj, text=True).strip()
            push_bad = f"refs/heads/feature/uv-fallback {bad_sha} refs/heads/feature/uv-fallback {sha}\n"

            res_bad = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=push_bad,
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            combined_bad = res_bad.stdout + res_bad.stderr
            self.assertNotEqual(res_bad.returncode, 0, "uv-resolved Python should reject broken JSON")
            self.assertNotIn("Python was not found", combined_bad)
            self.assertIn("FEHLER in broken.json", combined_bad)

    def test_post_commit_with_broken_python_stubs_and_uv_fallback(self):
        """Verifies post-commit skips cleanly when no Python works and bumps/generates changelog via uv fallback."""
        import sys

        post_commit_hook = self.hooks_dir / "post-commit"
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            proj = base / "godot_pc_app"
            proj.mkdir()

            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            (proj / "project.godot").write_text(
                'config_version=5\n\n[application]\n\nconfig/name="Tubular"\nconfig/version="0.1.0"\n',
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: initial godot setup"], cwd=proj, check=True)

            # 1. Broken python stubs and no uv -> graceful warning and exit 0
            env_no_uv = self._build_broken_python_env(base / "stub_no_uv")
            env_no_uv["GIT_HOOKS_NON_INTERACTIVE"] = "1"
            res_skip = subprocess.run(
                [self.bash, str(post_commit_hook)],
                cwd=proj,
                env=env_no_uv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(res_skip.returncode, 0, f"post-commit failed without Python: {res_skip.stderr}")
            self.assertNotIn("Python was not found", res_skip.stdout + res_skip.stderr)
            self.assertIn("Keine funktionierende Python-Installation gefunden", res_skip.stderr)
            self.assertIn('config/version="0.1.0"', (proj / "project.godot").read_text(encoding="utf-8"))

            # 2. Broken python stubs with fake uv -> bumps project.godot and creates CHANGELOG.md
            env_with_uv = self._build_broken_python_env(base / "stub_with_uv", fake_uv_python=sys.executable)
            env_with_uv["GIT_HOOKS_NON_INTERACTIVE"] = "1"
            res_uv = subprocess.run(
                [self.bash, str(post_commit_hook)],
                cwd=proj,
                env=env_with_uv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(res_uv.returncode, 0, f"post-commit failed with uv fallback: {res_uv.stderr}")
            self.assertNotIn("Python was not found", res_uv.stdout + res_uv.stderr)
            self.assertIn('config/version="0.2.0"', (proj / "project.godot").read_text(encoding="utf-8"))
            self.assertIn("## SemVer v0.2.0", (proj / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_pre_push_build_exe_detects_build_py_and_app_icon(self):
        """Verifies hooks.buildexe auto-detects src/build.py and falls back to pyinstaller with --icon."""
        hook_path = self.hooks_dir / "pre-push"
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            fake_bin = base / "bin"
            fake_bin.mkdir()
            log_file = base / "invoked.log"

            # Fake uv wrapper records exact invoked arguments
            uv_script = fake_bin / "uv"
            uv_script.write_text(
                f'#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "{log_file.as_posix()}"\nexit 0\n',
                encoding="utf-8",
            )
            uv_script.chmod(0o755)

            env = os.environ.copy()
            env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"
            env["GIT_PRE_PUSH_SKIP_TESTS"] = "1"
            env["GIT_PRE_PUSH_SKIP_LINTERS"] = "1"

            # Case 1: pyproject.toml + src/build.py -> runs uv run python src/build.py
            proj1 = base / "proj_build_py"
            proj1.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=proj1, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj1, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj1, check=True)
            subprocess.run(["git", "config", "hooks.buildexe", "true"], cwd=proj1, check=True)
            (proj1 / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
            (proj1 / "src").mkdir()
            (proj1 / "src" / "build.py").write_text("def main(): pass\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj1, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=proj1, check=True)
            sha1 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj1, text=True).strip()
            res1 = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=f"refs/heads/feature/build {sha1} refs/heads/feature/build 0000000000000000000000000000000000000000\n",
                cwd=proj1,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res1.returncode, 0, res1.stderr)
            self.assertIn("run python src/build.py", log_file.read_text(encoding="utf-8"))

            # Case 2: fallback pyproject.toml + src/main.py + assets/app.ico -> passes --icon
            log_file.unlink()
            proj2 = base / "proj_fallback_ico"
            proj2.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=proj2, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj2, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj2, check=True)
            subprocess.run(["git", "config", "hooks.buildexe", "true"], cwd=proj2, check=True)
            subprocess.run(["git", "config", "hooks.appicon", "assets/custom.ico"], cwd=proj2, check=True)
            (proj2 / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
            (proj2 / "src").mkdir()
            (proj2 / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
            (proj2 / "assets").mkdir()
            (proj2 / "assets" / "custom.ico").write_bytes(b"ico")
            subprocess.run(["git", "add", "."], cwd=proj2, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=proj2, check=True)
            sha2 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=proj2, text=True).strip()
            res2 = subprocess.run(
                [self.bash, str(hook_path), "origin", "https://example.com/repo.git"],
                input=f"refs/heads/feature/build {sha2} refs/heads/feature/build 0000000000000000000000000000000000000000\n",
                cwd=proj2,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res2.returncode, 0, res2.stderr)
            invoked = log_file.read_text(encoding="utf-8")
            self.assertIn("pyinstaller src/main.py --onefile --icon assets/custom.ico", invoked)

    def test_post_commit_updates_readme_version_badge(self):
        """Verifies post-commit bumps the Shields.io version badge in README.md and leaves license/plain READMEs untouched."""
        hook_path = self.hooks_dir / "post-commit"
        env = os.environ.copy()
        env["GIT_HOOKS_NON_INTERACTIVE"] = "1"

        with tempfile.TemporaryDirectory() as tmp:
            # Case 1: README with version + license badges
            proj = Path(tmp) / "proj_with_badges"
            proj.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=proj, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj, check=True)
            (proj / "pyproject.toml").write_text(
                '[project]\nname = "badge-app"\nversion = "0.1.0"\n',
                encoding="utf-8",
            )
            (proj / "README.md").write_text(
                "# badge-app\n\n"
                "![Version](https://img.shields.io/badge/version-0.1.0-blue?style=flat)\n"
                "![Lizenz](https://img.shields.io/badge/license-MIT-green?style=flat)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=proj, check=True, capture_output=True)

            (proj / "app.py").write_text("print('feature')\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=proj, check=True)
            subprocess.run(["git", "commit", "-m", "feat: add app"], cwd=proj, check=True, capture_output=True)

            res = subprocess.run(
                [self.bash, str(hook_path)],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=f"{res.stdout}\n{res.stderr}")
            self.assertIn('version = "0.2.0"', (proj / "pyproject.toml").read_text(encoding="utf-8"))
            readme_after = (proj / "README.md").read_text(encoding="utf-8")
            self.assertIn("https://img.shields.io/badge/version-0.2.0-blue?style=flat", readme_after)
            self.assertIn("https://img.shields.io/badge/license-MIT-green?style=flat", readme_after)
            status = subprocess.check_output(["git", "status", "--porcelain"], cwd=proj, text=True).strip()
            self.assertEqual(status, "")

            # Case 2: README without Shields.io version badge remains untouched
            proj_plain = Path(tmp) / "proj_plain"
            proj_plain.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=proj_plain, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=proj_plain, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=proj_plain, check=True)
            (proj_plain / "pyproject.toml").write_text(
                '[project]\nname = "plain-app"\nversion = "0.1.0"\n',
                encoding="utf-8",
            )
            original_plain = "# plain-app\n\nNo badges here.\n"
            (proj_plain / "README.md").write_text(original_plain, encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=proj_plain, check=True)
            subprocess.run(["git", "commit", "-m", "chore: init"], cwd=proj_plain, check=True, capture_output=True)

            (proj_plain / "app.py").write_text("print('feature')\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=proj_plain, check=True)
            subprocess.run(["git", "commit", "-m", "feat: add app"], cwd=proj_plain, check=True, capture_output=True)

            res_plain = subprocess.run(
                [self.bash, str(hook_path)],
                cwd=proj_plain,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_plain.returncode, 0, msg=f"{res_plain.stdout}\n{res_plain.stderr}")
            self.assertIn('version = "0.2.0"', (proj_plain / "pyproject.toml").read_text(encoding="utf-8"))
            self.assertEqual((proj_plain / "README.md").read_text(encoding="utf-8"), original_plain)


if __name__ == "__main__":
    unittest.main()


