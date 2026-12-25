"""Verify release decisions with a local Git history and simulated services."""

import gzip
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from verify import API, TESTS, plan


class VerificationTests(unittest.TestCase):
    def test_web_only_skips_backend(self) -> None:
        self.assertEqual(plan({Path("apps/web/app/globals.css")}), (True, False, []))

    def test_mixed_change_includes_related_workflows(self) -> None:
        web, python, tests = plan({
            API / "treasury/documents.py",
            API / "http/treasury_document_routes.py",
            Path("apps/web/app/page.tsx"),
        })
        self.assertTrue(web and python)
        self.assertIn(TESTS / "test_treasury_documents_api.py", tests)
        self.assertIn(TESTS / "test_architecture.py", tests)
        self.assertNotIn(TESTS / "test_payroll_accruals_api.py", tests)

    def test_shared_changes_and_missing_baseline_run_full_suite(self) -> None:
        for changes in (None, {API / "persistence/migrator.py"}, {TESTS / "conftest.py"}):
            self.assertEqual(plan(changes), (True, True, [TESTS]))

    def test_test_helpers_include_their_consumers(self) -> None:
        _, _, tests = plan({TESTS / "test_treasury_transfers_api.py"})
        self.assertIn(TESTS / "test_treasury_documents_api.py", tests)

    def test_direct_imports_include_other_domains(self) -> None:
        _, _, tests = plan({API / "treasury/liquidity.py"})
        self.assertIn(TESTS / "test_purchase_budgets_api.py", tests)


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.base = self.root / "server"
        self.base.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls"
        self.log.touch()
        self.script = self.root / "deploy.sh"
        script = Path(__file__).with_name("server-deploy.sh").read_text()
        self.script.write_text(
            script.replace("base=/opt/didban-day0", f"base={self.base}")
            .replace("repository=https://github.com/mohsentouiser83/didban-mali.git",
                     f"repository={self.repo}")
        )
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Deployment test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", "/dev/null")
        self.write("apps/web/app/globals.css", "body { color: red }")
        self.write("apps/web/app/page.tsx", '<span className="p-1">Test</span>')
        self.write("apps/api/didban/service.py", "VERSION = 1")
        for name in ("backup", "restore"):
            self.write(f"scripts/{name}.py", f'print("{name}")')
        self.write("docker-compose.yml", "services: {}")
        self.initial = self.commit()
        self.deploy(self.initial)
        self.log.write_text("")

    def git(self, *args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def write(self, name: str, data: str) -> None:
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)

    def commit(self) -> str:
        self.git("add", ".")
        self.git("commit", "-qm", "Test release")
        return self.git("rev-parse", "HEAD")

    def deploy(self, sha: str, *, fail_web: bool = False) -> str:
        # All service calls are local stubs. The real deployment script still
        # performs its Git fetch, archive, diff and release pointer updates.
        commands = {
            "docker": """
echo "$*" >> "$CALLS"
case "$*" in
  load) cat >/dev/null ;;
  *"ps -q worker") echo worker ;;
  "inspect "*) echo 'true 0' ;;
esac""",
            "curl": """
if [[ "$*" == *13000* && -f "$FAIL_WEB" ]]; then
  rm "$FAIL_WEB"
  exit 1
fi""",
            "flock": "exit 0",
            "python3.11": 'exec "$PYTHON" "$@"',
        }
        for name, body in commands.items():
            path = self.bin / name
            path.write_text("#!/bin/bash\n" + body + "\n")
            path.chmod(0o700)
        failure = self.root / "fail-web"
        if fail_web:
            failure.touch()
        result = subprocess.run(
            ["bash", self.script], input=gzip.compress(b"test"), capture_output=True,
            env={
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "CALLS": str(self.log), "PYTHON": sys.executable,
                "SSH_ORIGINAL_COMMAND": f"deploy {sha}", "FAIL_WEB": str(failure),
            },
            check=False,
        )
        self.assertEqual(result.returncode, int(fail_web), result.stderr.decode())
        return result.stdout.decode()

    def test_visual_releases_keep_api_and_skip_recovery(self) -> None:
        self.write("apps/web/app/globals.css", "body { color: blue }")
        self.deploy(self.commit())
        self.write("apps/web/app/page.tsx", '<span className="p-2">Test</span>')
        sha = self.commit()
        output = self.deploy(sha)
        self.assertIn("Visual changes only", output)
        self.assertNotIn("backup", output)
        self.assertNotIn("restore", output)
        calls = self.log.read_text()
        self.assertEqual(calls.count("up -d --no-build --no-deps web"), 2)
        self.assertNotIn("stop web", calls)
        self.assertNotIn("migrate", calls)
        self.assertIn(f"didban-day0-api:{self.initial}", (self.base / "current/images.yml").read_text())

    def test_skipped_backend_push_requires_recovery(self) -> None:
        self.write("apps/api/didban/service.py", "VERSION = 2")
        self.commit()
        self.write("apps/web/app/globals.css", "body { color: blue }")
        output = self.deploy(self.commit())
        self.assertIn("backup", output)
        self.assertIn("restore", output)
        self.assertIn("migrate", self.log.read_text())

    def test_behavior_change_requires_recovery(self) -> None:
        self.write("apps/web/app/page.tsx", '<span className="p-2" hidden>Test</span>')
        self.assertIn("restore", self.deploy(self.commit()))

    def test_failed_web_rolls_back_without_advancing_release(self) -> None:
        self.write("apps/web/app/globals.css", "body { color: blue }")
        self.deploy(self.commit(), fail_web=True)
        self.assertEqual((self.base / "deployed-sha").read_text().strip(), self.initial)
        self.assertEqual(self.log.read_text().count("up -d --no-build --no-deps web"), 2)
