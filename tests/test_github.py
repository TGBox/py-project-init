import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from py_project_init.core.generator import TemplateManager
from py_project_init.core.github import GitHubClient, GitHubError, load_token, save_token, delete_token


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _make_fake_client(
    server_root: Path,
    existing: dict | None = None,
    server_default: str = "main",
    rename_errors: list | None = None,
    set_default_errors: list | None = None,
):
    """Builds a fake GitHub client whose 'repositories' are local bare repos."""
    calls: dict[str, list] = {"create_repo": [], "pull_requests": [], "renames": [], "set_default": []}

    class FakeClient:
        def __init__(self, base_url="", token=""):
            self.base_url, self.token = base_url, token

        def current_user(self):
            return {"login": "octocat"}

        def get_repo(self, owner, name):
            return existing

        def create_repo(self, name, owner=None, default_branch="main", visibility="private", description=""):
            calls["create_repo"].append((name, owner, default_branch, visibility))
            # Like the real API: the name comes from the account settings, the wish is not transmitted
            bare = server_root / f"{name}.git"
            subprocess.run(["git", "init", "--bare", "-b", server_default, str(bare)], check=True, capture_output=True)
            # Simulate GitHub's auto_init commit with initial README
            seed = server_root / "seed"
            subprocess.run(["git", "clone", str(bare), str(seed)], check=True, capture_output=True)
            (seed / "README.md").write_text("# placeholder\n", encoding="utf-8")
            _git(seed, "add", ".")
            _git(seed, "-c", "user.name=GitHub", "-c", "user.email=gh@example.com", "commit", "-m", "Initial commit")
            _git(seed, "push", "origin", f"HEAD:{server_default}")
            return {
                "id": 101,
                "clone_url": str(bare),
                "ssh_url": str(bare),
                "html_url": f"https://github.com/{owner or 'octocat'}/{name}",
                "default_branch": server_default,
                "empty_repo": False,
                "size": 42,
            }

        def rename_branch(self, owner, repo, old_name, new_name):
            if rename_errors:
                raise rename_errors.pop(0)
            calls["renames"].append((owner, repo, old_name, new_name))
            bare = server_root / f"{repo}.git"
            _git(bare, "branch", "-m", old_name, new_name)
            return {"name": new_name}

        def set_default_branch(self, owner, repo, default_branch):
            if set_default_errors:
                raise set_default_errors.pop(0)
            calls["set_default"].append((owner, repo, default_branch))
            bare = server_root / f"{repo}.git"
            _git(bare, "rev-parse", "--verify", f"refs/heads/{default_branch}")
            _git(bare, "symbolic-ref", "HEAD", f"refs/heads/{default_branch}")
            return {"default_branch": default_branch}

        def create_pull_request(self, owner, repo, source, target, title, body=""):
            calls["pull_requests"].append((owner, repo, source, target))
            return {"html_url": f"https://github.com/{owner}/{repo}/pull/1", "number": 1}

    return FakeClient, calls


class TestGitHubIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server = self.root / "server"
        self.server.mkdir()
        templates = Path(__file__).resolve().parent.parent / "templates"
        self.manager = TemplateManager(templates)
        # Minimal template to keep test fast and offline
        tpl = self.root / "tpls" / "mini"
        tpl.mkdir(parents=True)
        (tpl / "template.yaml").write_text("name: Mini\nlanguage: Universal\n", encoding="utf-8")
        (tpl / "README.md.j2").write_text("# {{ project_name }}\n", encoding="utf-8")
        self.manager.add_custom_dir(self.root / "tpls")

    def tearDown(self):
        self.tmp.cleanup()

    def _context(self, **github):
        cfg = {
            "enabled": True,
            "url": "https://github.com",
            "token": "ghp_secret",
            "owner": "my-org",
            "work_branch": "develop",
            "create_pr": True,
            **github,
        }
        return {
            "project_name": "hub-net",
            "project_slug": "hub_net",
            "description": "Test description",
            "default_branch": "main",
            "github": cfg,
        }

    def _generate(self, fake, context):
        self.manager.github_client_factory = fake
        target = self.root / "work" / "hub-net"
        # Ensure commits work in environments without global git identity
        env_cfg = self.root / "gitconfig"
        env_cfg.write_text("[user]\n\tname = Test\n\temail = t@example.com\n", encoding="utf-8")
        old = os.environ.get("GIT_CONFIG_GLOBAL")
        os.environ["GIT_CONFIG_GLOBAL"] = str(env_cfg)
        try:
            problems = self.manager.generate(target, "mini", context, log_callback=lambda _m: None)
        finally:
            if old is None:
                os.environ.pop("GIT_CONFIG_GLOBAL", None)
            else:
                os.environ["GIT_CONFIG_GLOBAL"] = old
        return target, problems

    def test_new_project_is_based_on_server_default_branch(self):
        fake, calls = _make_fake_client(self.server)
        target, problems = self._generate(fake, self._context())

        self.assertEqual(problems, [])
        self.assertEqual(calls["create_repo"], [("hub-net", "my-org", "main", "private")])
        self.assertEqual(_git(target, "branch", "--show-current"), "develop")
        # The project commit sits on top of the server's README commit -> PR is cleanly mergeable
        self.assertEqual(_git(target, "rev-parse", "develop~1"), _git(target, "rev-parse", "origin/main"))
        self.assertEqual(_git(target, "rev-parse", "develop"), _git(target, "rev-parse", "origin/develop"))
        self.assertEqual(_git(target, "rev-parse", "--abbrev-ref", "main@{upstream}"), "origin/main")
        readme_txt = (target / "README.md").read_text(encoding="utf-8")
        self.assertTrue(readme_txt.startswith("# hub-net\n"))
        self.assertIn("https://img.shields.io/badge/version-0.1.0-blue?style=flat", readme_txt)
        self.assertEqual(calls["pull_requests"], [("my-org", "hub-net", "develop", "main")])
        _git(target, "cm")
        self.assertEqual(_git(target, "branch", "--show-current"), "main")

    def test_configured_default_branch_is_applied_on_github(self):
        fake, calls = _make_fake_client(self.server)
        context = self._context()
        context["default_branch"] = "master"
        target, problems = self._generate(fake, context)

        self.assertEqual(problems, [])
        self.assertEqual(calls["renames"], [("my-org", "hub-net", "main", "master")])
        bare = self.server / "hub-net.git"
        self.assertEqual(_git(bare, "symbolic-ref", "--short", "HEAD"), "master")
        heads = _git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
        self.assertEqual(sorted(heads), ["develop", "master"])
        local = _git(target, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
        self.assertEqual(sorted(local), ["develop", "master"])
        self.assertEqual(_git(target, "rev-parse", "--abbrev-ref", "master@{upstream}"), "origin/master")
        self.assertEqual(calls["pull_requests"], [("my-org", "hub-net", "develop", "master")])

    def test_rename_is_retried_while_github_still_creates_the_branch(self):
        self.manager._sleep = lambda _s: None
        fake, calls = _make_fake_client(self.server, rename_errors=[GitHubError("Branch not found", 404)])
        context = self._context()
        context["default_branch"] = "master"
        _target, problems = self._generate(fake, context)
        self.assertEqual(problems, [])
        self.assertEqual(len(calls["renames"]), 1)

    def test_rename_403_falls_back_to_git_push_and_set_default_branch(self):
        fake, calls = _make_fake_client(
            self.server,
            rename_errors=[GitHubError("HTTP 403: Resource not accessible by personal access token", 403)],
        )
        context = self._context()
        context["default_branch"] = "master"
        target, problems = self._generate(fake, context)

        self.assertEqual(problems, [])
        self.assertEqual(calls["renames"], [])
        self.assertEqual(calls["set_default"], [("my-org", "hub-net", "master")])
        bare = self.server / "hub-net.git"
        self.assertEqual(_git(bare, "symbolic-ref", "--short", "HEAD"), "master")
        heads = _git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
        self.assertEqual(sorted(heads), ["develop", "master"])
        local = _git(target, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
        self.assertEqual(sorted(local), ["develop", "master"])
        remotes = _git(target, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin").split()
        self.assertNotIn("origin/main", remotes)
        self.assertEqual(_git(target, "rev-parse", "--abbrev-ref", "master@{upstream}"), "origin/master")
        self.assertEqual(_git(target, "rev-parse", "develop~1"), _git(target, "rev-parse", "origin/master"))
        self.assertEqual(calls["pull_requests"], [("my-org", "hub-net", "develop", "master")])

    def test_failed_rename_is_reported_and_keeps_the_server_branch(self):
        fake, calls = _make_fake_client(
            self.server,
            rename_errors=[GitHubError("Forbidden", 403)],
            set_default_errors=[GitHubError("Forbidden", 403)],
        )
        context = self._context()
        context["default_branch"] = "master"
        target, problems = self._generate(fake, context)
        self.assertEqual(len(problems), 1)
        self.assertIn("'master'", problems[0])
        self.assertIn("Contents: Read and write", problems[0])
        bare = self.server / "hub-net.git"
        heads = _git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
        self.assertEqual(sorted(heads), ["develop", "main"])
        self.assertEqual(calls["pull_requests"], [("my-org", "hub-net", "develop", "main")])
        self.assertEqual(_git(target, "branch", "--show-current"), "develop")

    def test_existing_repo_with_commits_is_left_untouched(self):
        existing = {"id": 1, "empty_repo": False, "size": 150, "default_branch": "main", "clone_url": "x"}
        fake, calls = _make_fake_client(self.server, existing=existing)
        target, problems = self._generate(fake, self._context())

        self.assertEqual(len(problems), 1)
        self.assertIn("existiert bereits und enthält Commits", problems[0])
        self.assertEqual(calls["create_repo"], [])
        self.assertEqual(_git(target, "remote"), "")
        self.assertEqual(_git(target, "branch", "--show-current"), "main")

    def test_existing_empty_repo_pushes_default_and_work_branch(self):
        bare = self.server / "empty.git"
        subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
        existing = {
            "id": 2,
            "empty_repo": True,
            "size": 0,
            "default_branch": None,
            "clone_url": str(bare),
            "html_url": "https://github.com/my-org/empty",
        }
        fake, calls = _make_fake_client(self.server, existing=existing)
        target, problems = self._generate(fake, self._context())

        self.assertEqual(problems, [])
        self.assertEqual(calls["create_repo"], [])
        heads = _git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads")
        self.assertEqual(sorted(heads.split()), ["develop", "main"])
        self.assertEqual(_git(target, "branch", "--show-current"), "develop")
        # Same commit on both branches -> no PR needed
        self.assertEqual(calls["pull_requests"], [])

    def test_github_api_error_keeps_local_project(self):
        class Failing:
            def __init__(self, *_):
                pass

            def current_user(self):
                raise GitHubError("HTTP 401: Bad credentials", 401)

        target, problems = self._generate(Failing, self._context(owner=""))
        self.assertEqual(len(problems), 1)
        self.assertIn("401", problems[0])
        self.assertTrue(_git(target, "log", "--oneline"))

    def test_without_github_uses_configured_default_branch(self):
        ctx = self._context()
        ctx["github"] = {"enabled": False}
        target, problems = self._generate(None, ctx)
        self.assertEqual(problems, [])
        self.assertEqual(_git(target, "branch", "--show-current"), "main")

    def test_url_resolution_with_profile_and_trailing_slash(self):
        # A URL pointing to a profile or org on github.com still resolves to the official API
        c1 = GitHubClient("https://github.com/TGBox", "tok")
        self.assertEqual(c1.web_url, "https://github.com")
        self.assertEqual(c1.api_url, "https://api.github.com")

        c2 = GitHubClient("https://www.github.com/TGBox/", "tok")
        self.assertEqual(c2.web_url, "https://github.com")
        self.assertEqual(c2.api_url, "https://api.github.com")

    def test_display_name_as_owner_resolves_to_personal_account(self):
        fake, calls = _make_fake_client(self.server)
        ctx = self._context(owner="Daniel Rösch")
        target, problems = self._generate(fake, ctx)
        self.assertEqual(problems, [])
        # owner was a display name -> created under current user (owner=None)
        self.assertEqual(calls["create_repo"], [("hub-net", None, "main", "private")])

    def test_pull_request_retries_on_transient_422_not_all_refs_readable(self):
        base_fake, calls = _make_fake_client(self.server)
        sleeps: list[float] = []
        self.manager._sleep = sleeps.append

        class FlakyPrClient(base_fake):
            def create_pull_request(self, owner, repo, source, target, title, body=""):
                calls["pull_requests"].append((owner, repo, source, target))
                if len(calls["pull_requests"]) < 3:
                    raise GitHubError("HTTP 422: Validation Failed (not all refs are readable)", 422)
                return {"html_url": f"https://github.com/{owner}/{repo}/pull/1", "number": 1}

        _target, problems = self._generate(FlakyPrClient, self._context())
        self.assertEqual(problems, [])
        self.assertEqual(len(calls["pull_requests"]), 3)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_pull_request_422_persistent_hint_and_no_retry_on_403(self):
        base_fake, calls = _make_fake_client(self.server)

        # 1. Persistent 422 retries 4 times total and appends token permission hint
        sleeps_422: list[float] = []
        self.manager._sleep = sleeps_422.append

        class Persistent422Client(base_fake):
            def create_pull_request(self, owner, repo, source, target, title, body=""):
                calls["pull_requests"].append((owner, repo, source, target))
                raise GitHubError("HTTP 422: Validation Failed (not all refs are readable)", 422)

        _target, problems_422 = self._generate(Persistent422Client, self._context())
        self.assertEqual(len(calls["pull_requests"]), 4)
        self.assertEqual(sleeps_422, [1.0, 2.0, 3.0])
        self.assertEqual(len(problems_422), 1)
        self.assertIn("Fine-Grained PAT", problems_422[0])

        # 2. Non-transient 403 does not retry
        with tempfile.TemporaryDirectory() as extra_dir:
            extra_srv = Path(extra_dir) / "server"
            extra_srv.mkdir()
            base_403, calls_403 = _make_fake_client(extra_srv)
            sleeps_403: list[float] = []
            self.manager._sleep = sleeps_403.append

            class ForbiddenClient(base_403):
                def create_pull_request(self, owner, repo, source, target, title, body=""):
                    calls_403["pull_requests"].append((owner, repo, source, target))
                    raise GitHubError("HTTP 403: Resource not accessible by integration", 403)

            self.manager.github_client_factory = ForbiddenClient
            target_dir = Path(extra_dir) / "hub-net-403"
            env_cfg = self.root / "gitconfig"
            old = os.environ.get("GIT_CONFIG_GLOBAL")
            os.environ["GIT_CONFIG_GLOBAL"] = str(env_cfg)
            try:
                problems_403 = self.manager.generate(target_dir, "mini", self._context(), log_callback=lambda _m: None)
            finally:
                if old is None:
                    os.environ.pop("GIT_CONFIG_GLOBAL", None)
                else:
                    os.environ["GIT_CONFIG_GLOBAL"] = old

        self.assertEqual(len(calls_403["pull_requests"]), 1)
        self.assertEqual(sleeps_403, [])
        self.assertEqual(len(problems_403), 1)
        self.assertIn("403", problems_403[0])

    def test_pull_request_422_aborts_immediately_when_contents_permission_missing(self):
        base_fake, calls = _make_fake_client(self.server)
        sleeps: list[float] = []
        self.manager._sleep = sleeps.append

        class MissingContentsClient(base_fake):
            def create_pull_request(self, owner, repo, source, target, title, body=""):
                calls["pull_requests"].append((owner, repo, source, target))
                raise GitHubError("HTTP 422: Validation Failed (not all refs are readable)", 422)

            def has_contents_read_access(self, owner, repo):
                return False

        _target, problems = self._generate(MissingContentsClient, self._context())
        self.assertEqual(len(calls["pull_requests"]), 1)
        self.assertEqual(sleeps, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("Contents", problems[0])
        self.assertIn("Fine-Grained PAT", problems[0])



class TestGitHubClient(unittest.TestCase):
    def test_url_resolution(self):
        client_pub = GitHubClient("https://github.com", "tok")
        self.assertEqual(client_pub.web_url, "https://github.com")
        self.assertEqual(client_pub.api_url, "https://api.github.com")

        client_ent = GitHubClient("https://github.mycompany.de", "tok")
        self.assertEqual(client_ent.web_url, "https://github.mycompany.de")
        self.assertEqual(client_ent.api_url, "https://github.mycompany.de/api/v3")

        client_ent_v3 = GitHubClient("https://github.mycompany.de/api/v3", "tok")
        self.assertEqual(client_ent_v3.web_url, "https://github.mycompany.de")
        self.assertEqual(client_ent_v3.api_url, "https://github.mycompany.de/api/v3")

    def test_http_roundtrip_and_headers(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        requests_received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                requests_received.append((self.command, self.path, dict(self.headers), None))
                if self.path == "/user":
                    self._send(200, {"login": "octocat", "id": 1})
                elif self.path == "/repos/octocat/notfound":
                    self._send(404, {"message": "Not Found"})
                else:
                    self._send(404, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests_received.append((self.command, self.path, dict(self.headers), body))
                if body.get("name") == "already-taken":
                    self._send(422, {"message": "Validation Failed", "errors": [{"message": "name already exists"}]})
                else:
                    self._send(201, {"id": 10, "default_branch": "main", "clone_url": "x"})

            def do_PATCH(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests_received.append((self.command, self.path, dict(self.headers), body))
                self._send(200, {"default_branch": body.get("default_branch")})

            def _send(self, code, payload):
                raw = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = GitHubClient(f"http://127.0.0.1:{server.server_port}", "secret_token")
            # Override api_url directly for the test server
            client.api_url = f"http://127.0.0.1:{server.server_port}"

            user = client.current_user()
            self.assertEqual(user["login"], "octocat")
            cmd, path, headers, _ = requests_received[0]
            self.assertEqual(cmd, "GET")
            self.assertEqual(headers["Authorization"], "Bearer secret_token")
            self.assertEqual(headers["User-Agent"], "py-project-init")
            self.assertEqual(headers["Accept"], "application/vnd.github+json")

            repo = client.create_repo("new-app", owner=None, visibility="private")
            self.assertEqual(repo["id"], 10)

            client.rename_branch("octocat", "new-app", "main", "release/1")
            method, path, _headers, body = requests_received[-1]
            self.assertEqual((method, path), ("POST", "/repos/octocat/new-app/branches/main/rename"))
            self.assertEqual(body, {"new_name": "release/1"})

            client.set_default_branch("octocat", "new-app", "master")
            method, path, _headers, body = requests_received[-1]
            self.assertEqual((method, path), ("PATCH", "/repos/octocat/new-app"))
            self.assertEqual(body, {"default_branch": "master"})

            not_found = client.get_repo("octocat", "notfound")
            self.assertIsNone(not_found)

            with self.assertRaises(GitHubError) as ctx:
                client.create_repo("already-taken", owner=None)
            self.assertEqual(ctx.exception.status, 422)
            self.assertIn("name already exists", str(ctx.exception))
        finally:
            server.shutdown()
            server.server_close()

    def test_contents_read_access_and_probe(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        user_repos_payload: list[dict] = []
        org_repos_payload: list[dict] = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/repos/octocat/ok-repo/branches?per_page=1":
                    self._send(200, [{"name": "main"}])
                elif self.path == "/repos/octocat/no-contents/branches?per_page=1":
                    self._send(403, {"message": "Resource not accessible by personal access token"})
                elif self.path == "/repos/octocat/missing/branches?per_page=1":
                    self._send(404, {"message": "Not Found"})
                elif self.path == "/repos/my-org/org-priv/branches?per_page=1":
                    self._send(200, [{"name": "main"}])
                elif self.path == "/user/repos?visibility=private&affiliation=owner&sort=updated&per_page=1":
                    self._send(200, user_repos_payload)
                elif self.path == "/orgs/my-org/repos?type=private&sort=updated&per_page=1":
                    self._send(200, org_repos_payload)
                else:
                    self._send(404, {})

            def _send(self, code, payload):
                raw = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = GitHubClient(f"http://127.0.0.1:{server.server_port}", "github_pat_test")
            client.api_url = f"http://127.0.0.1:{server.server_port}"

            self.assertIs(client.has_contents_read_access("octocat", "ok-repo"), True)
            self.assertIs(client.has_contents_read_access("octocat", "no-contents"), False)
            self.assertIsNone(client.has_contents_read_access("octocat", "missing"))

            user_repos_payload[:] = [{"name": "no-contents", "private": True, "owner": {"login": "octocat"}}]
            self.assertIs(client.probe_contents_read_access(), False)

            user_repos_payload[:] = [{"name": "ok-repo", "private": True, "owner": {"login": "octocat"}}]
            self.assertIs(client.probe_contents_read_access(), True)

            user_repos_payload[:] = []
            self.assertIsNone(client.probe_contents_read_access())

            user_repos_payload[:] = [{"name": "ok-repo", "private": False, "owner": {"login": "octocat"}}]
            self.assertIsNone(client.probe_contents_read_access())

            org_repos_payload[:] = [{"name": "org-priv", "private": True, "owner": {"login": "my-org"}}]
            self.assertIs(client.probe_contents_read_access("my-org"), True)
        finally:
            server.shutdown()
            server.server_close()

    def test_token_loading_fallbacks(self):
        old_gh = os.environ.get("GITHUB_TOKEN")
        old_ght = os.environ.get("GH_TOKEN")
        try:
            os.environ["GITHUB_TOKEN"] = "gh_from_env_var"
            token = load_token("https://github.com")
            self.assertEqual(token, "gh_from_env_var")

            del os.environ["GITHUB_TOKEN"]
            os.environ["GH_TOKEN"] = "gh_from_gh_token"
            token = load_token("https://github.com")
            self.assertEqual(token, "gh_from_gh_token")

            # The github.com token must not be offered to any other server
            self.assertEqual(load_token("https://unique-unconfigured-url.test"), "")
        finally:
            if old_gh is not None:
                os.environ["GITHUB_TOKEN"] = old_gh
            else:
                os.environ.pop("GITHUB_TOKEN", None)
            if old_ght is not None:
                os.environ["GH_TOKEN"] = old_ght
            else:
                os.environ.pop("GH_TOKEN", None)


if __name__ == "__main__":
    unittest.main()
