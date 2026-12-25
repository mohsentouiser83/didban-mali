"""Verify release decisions with a local Git history and simulated services."""

import gzip
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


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

    def deploy(self, sha: str, *, fail_web: bool = False, operation: str = "deploy") -> str:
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
                "SSH_ORIGINAL_COMMAND": f"{operation} {sha}", "FAIL_WEB": str(failure),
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
        sha = self.commit()
        self.assertEqual(self.deploy(sha, operation="plan").strip(), "full")
        output = self.deploy(sha)
        self.assertIn("backup", output)
        self.assertIn("restore", output)
        self.assertIn("migrate", self.log.read_text())

    def test_behavior_change_requires_recovery(self) -> None:
        self.write("apps/web/app/page.tsx", '<span className="p-2" hidden>Test</span>')
        sha = self.commit()
        self.assertEqual(self.deploy(sha, operation="plan").strip(), "web")
        self.assertEqual((self.base / "deployed-sha").read_text().strip(), self.initial)
        self.assertFalse((self.base / "releases" / sha).exists())
        self.assertNotIn("load", self.log.read_text())
        self.assertIn("restore", self.deploy(sha))
        self.assertIn(f"didban-day0-api:{self.initial}", (self.base / "current/images.yml").read_text())

    def test_plan_skips_superseded_commit_and_rechecks_incomplete_release(self) -> None:
        self.write("apps/web/app/globals.css", "body { color: blue }")
        old = self.commit()
        self.write("apps/web/app/globals.css", "body { color: green }")
        sha = self.commit()
        self.assertEqual(self.deploy(old, operation="plan").strip(), "skip")
        self.assertEqual(self.deploy(sha, operation="plan").strip(), "web")
        (self.base / "deploying").touch()
        self.assertEqual(self.deploy(sha, operation="plan").strip(), "full")

    def test_failed_web_rolls_back_without_advancing_release(self) -> None:
        self.write("apps/web/app/globals.css", "body { color: blue }")
        self.deploy(self.commit(), fail_web=True)
        self.assertEqual((self.base / "deployed-sha").read_text().strip(), self.initial)
        self.assertEqual(self.log.read_text().count("up -d --no-build --no-deps web"), 2)
