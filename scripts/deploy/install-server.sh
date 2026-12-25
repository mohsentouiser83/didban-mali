#!/usr/bin/env bash
# Install the existing Didban SSH forced command through an administrative session.
set -euo pipefail

if [[ $# != 1 || ! $1 =~ ^root@[a-zA-Z0-9._-]+$ ]]; then
  echo "Usage: bash scripts/deploy/install-server.sh root@VPS_HOST" >&2
  exit 2
fi

source_file="$(dirname "$0")/server-deploy.sh"
bash -n "$source_file"
payload=$(base64 < "$source_file" | tr -d '\n')
{
  printf 'payload = "%s"\n' "$payload"
  cat <<'PY'
import base64
import fcntl
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

if os.geteuid() != 0:
    raise SystemExit("Use a root administrative SSH session.")

base = Path("/opt/didban-day0")
keys = Path("/root/.ssh/authorized_keys")
signature = b"repository=https://github.com/mohsentouiser83/didban-mali.git"
candidate = base64.b64decode(payload, validate=True)
if signature not in candidate or b"visual_only()" not in candidate:
    raise SystemExit("Expected the Didban deployment script with visual-only support.")

with (base / "deploy.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    if (base / "deploying").exists():
        raise SystemExit("A previous deployment is incomplete. Check it before installation.")
    targets = set()
    for line in keys.read_text().splitlines():
        match = re.search(r'(?:^|,)command="(?:/bin/bash )?(/[a-zA-Z0-9_./-]+)"', line)
        if not match:
            continue
        path = Path(match.group(1))
        if path.is_file() and not path.is_symlink() and path.stat().st_uid == 0:
            if signature in path.read_bytes() and b"base=/opt/didban-day0" in path.read_bytes():
                targets.add(path)
    if len(targets) != 1:
        raise SystemExit("Could not identify exactly one existing Didban forced command.")
    target = targets.pop()
    digest = hashlib.sha256(candidate).hexdigest()
    if target.read_bytes() == candidate:
        print(f"Already installed: {target} SHA256={digest}")
        raise SystemExit(0)
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        staged = Path(directory) / "new"
        staged.write_bytes(candidate)
        staged.chmod(0o700)
        subprocess.run(["bash", "-n", staged], check=True)
        backup = Path(tempfile.mkdtemp(prefix="deploy-script-", dir=base)) / "previous"
        shutil.copy2(target, backup)
        os.replace(staged, target)
    print(f"Installed: {target} SHA256={digest}")
    print(f"Previous script: {backup}")
PY
} | ssh -T -o StrictHostKeyChecking=yes "$1" python3.11 -
