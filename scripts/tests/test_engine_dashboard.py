"""`make dashboard`: the launcher picks the Studio's serve flags for any repo, and the page it serves works."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import ProxyHandler, Request, build_opener

SCRIPTS = Path(__file__).resolve().parents[1]
LAUNCHER = SCRIPTS / "engine_dashboard.py"
STUDIO = SCRIPTS / "engine_studio_live.py"
THREAD = "11111111-2222-3333-4444-555555555555"


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        self.home.mkdir()
        self.init_repo("product")

    def init_repo(self, name):
        self.repo = Path(self.temp.name) / name
        self.repo.mkdir()
        git = ["git", "-C", str(self.repo)]
        subprocess.run([*git, "init", "--quiet", "--initial-branch=feature/x"], check=True)
        subprocess.run([*git, "remote", "add", "origin", "https://user:secret@localhost/acme/app.git"], check=True)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if k not in {"CODEX_THREAD_ID", "CODEX_HOME"}}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), **extra)
        return env

    def v1(self, slug, name=None):
        """Write a v1 run manifest the way --init does on an engine without gwstack.py."""
        sys.path.insert(0, str(SCRIPTS))
        import engine_dashboard
        return engine_dashboard.init_run(self.repo, slug, name)

    def launch(self, *args, **env):
        return subprocess.run([sys.executable, "-B", str(LAUNCHER), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, env=self.env(**env), timeout=30)

    def test_plain_repo_without_run_or_codex_points_to_demo_and_init(self):
        result = self.launch("--print")
        self.assertEqual(result.returncode, 2)
        self.assertIn("studio.html?demo=1", result.stderr)
        self.assertIn("--init", result.stderr)

    def test_init_runs_gwstack_init_and_serves_the_v2_run(self):
        result = self.launch("--init", "pdf-import", "--print")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.repo / ".engine" / "config.yaml").is_file())
        self.assertTrue((self.repo / ".engine" / "departments.yaml").is_file())
        self.assertIn("--run product", result.stdout)

    def test_v1_init_writes_minimal_run_without_credentials_and_never_overwrites(self):
        manifest = self.v1("pdf-import", "PDF import")
        self.assertIn("--run pdf-import", self.launch("--print").stdout)
        text = manifest.read_text(encoding="utf-8")
        self.assertIn("slug: pdf-import", text)
        self.assertIn('feature_branch: "feature/x"', text)
        self.assertIn("https://localhost/acme/app.git", text)
        self.assertNotIn("secret", text)
        manifest.write_text(text + "# kept\n", encoding="utf-8")
        self.v1("pdf-import")
        self.assertTrue(manifest.read_text(encoding="utf-8").endswith("# kept\n"))

    def test_scope_follows_codex_session_and_run(self):
        self.v1("pdf-import")
        plain = self.launch("--print").stdout
        self.assertIn("--run pdf-import", plain)
        self.assertNotIn("--codex", plain)
        inside = self.launch("--print", CODEX_THREAD_ID=THREAD).stdout
        self.assertIn(f"--codex-root {THREAD}", inside)
        self.assertIn("--run pdf-import", inside)
        self.assertIn("studio-seats.example.json", inside)

    def test_codex_pc_without_run_and_repo_seats_win(self):
        (self.home / ".codex").mkdir()
        seats = self.repo / ".engine" / "studio-seats.json"
        seats.parent.mkdir()
        seats.write_text('{"version": 1, "seats": {}}', encoding="utf-8")
        out = self.launch("--print").stdout
        self.assertIn("--codex-pc", out)
        self.assertIn(str(seats.resolve()), out)

    def test_v2_config_is_the_run(self):
        config = self.repo / ".engine" / "config.yaml"
        config.parent.mkdir()
        config.write_text("version: 2\nbranch:\n  feature: feature/pdf-import\nlinear:\n"
                          "  project: https://tracker.invalid/project/pdf-import-2a9e/issues\nmode: lite\n",
                          encoding="utf-8")
        out = self.launch("--print")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--run pdf-import-2a9e", out.stdout)
        sys.path.insert(0, str(SCRIPTS))
        from engine_studio_snapshot import build_snapshot, read_run
        cfg, primary, stall = read_run(self.repo.resolve(), "pdf-import-2a9e")
        self.assertEqual(primary["feature_branch"], "feature/pdf-import")
        self.assertEqual(build_snapshot(self.repo, "pdf-import-2a9e")["feature"], "pdf-import-2a9e")

    def test_several_runs_need_a_choice(self):
        for slug in ("one", "two"):
            self.v1(slug)
        self.assertIn("several runs", self.launch("--print").stderr)
        self.assertIn("--run two", self.launch("--run", "two", "--print").stdout)

    def test_extra_flags_pass_through(self):
        self.v1("pdf-import")
        out = self.launch("--print", "--", "--proofs", "p.json").stdout
        self.assertTrue(out.strip().endswith("--proofs p.json"))

    def test_serves_the_studio_board_with_a_check_in_that_has_no_issue(self):
        # Git emits UTF-8 paths even when the Windows default encoding differs.
        # Avoid renaming a just-initialized Git directory while Windows still holds it open.
        self.init_repo("Caf\u00e9 project")
        self.v1("pdf-import", "PDF import")
        check_in = subprocess.run(
            [sys.executable, "-B", str(STUDIO), "check-in", "--repo", str(self.repo), "--run", "pdf-import",
             "--worker", "coordinator", "--role", "coordinator", "--department", "Coordination", "--status", "active"],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(check_in.returncode, 0, check_in.stderr)
        with subprocess.Popen([sys.executable, "-B", str(LAUNCHER), "--repo", str(self.repo), "--no-open",
                               "--port", "0"], stdout=subprocess.PIPE, text=True, env=self.env()) as server:
            try:
                url = server.stdout.readline().strip()
                self.assertTrue(url.startswith("http://127.0.0.1:"), url)
                port = int(url.rsplit(":", 1)[1])
                self.check_board(url, port)
            finally:
                server.terminate()
                server.wait(timeout=10)
        # A separate Studio process used to survive launcher termination on Windows.
        # The Windows venv launcher can exit before its interpreter releases the socket.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with socket.socket() as probe:
                probe.settimeout(1)
                if probe.connect_ex(("127.0.0.1", port)) != 0:
                    return
            time.sleep(0.1)
        self.fail("Studio kept listening after launcher termination")

    def check_board(self, url, port):
        opener = build_opener(ProxyHandler({}))
        def get(path):
            request = Request(url + path, headers={"Host": f"127.0.0.1:{port}"})
            for _ in range(20):
                try:
                    with opener.open(request, timeout=5) as response:
                        return response.read().decode("utf-8")
                except OSError:
                    time.sleep(0.2)
            self.fail(f"no answer from {path}")
        self.assertIn("Feature Studio HQ", get("/"))
        snapshot = json.loads(get("/api/snapshot"))
        self.assertEqual(snapshot["displayName"], "PDF import")
        self.assertEqual([(w["id"], w["department"]) for w in snapshot["workers"]], [("local-worker:coordinator", "Coordination")])


if __name__ == "__main__":
    unittest.main()
