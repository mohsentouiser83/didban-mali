"""Coordinate local development commands across checkouts on the same machine."""

import fcntl
import socket
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def local_lock(name: str) -> Iterator[bool]:
    directory = Path.home() / ".cache" / "didban-mali"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / f"{name}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if name != "checks":
                print(f"{name} is already starting or running. Use the existing service.")
                yield False
                return
            print("Waiting for another Didban Mali check to finish...", file=sys.stderr)
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield True


def check_port(service: str) -> None:
    if service == "api":
        from dev_env import setting

        port = int(setting("DIDBAN_API_PORT", "8000"))
    else:
        port = 3000
    with socket.socket() as connection:
        connection.settimeout(1)
        if connection.connect_ex(("127.0.0.1", port)) == 0:
            raise SystemExit(
                f"Port {port} is in use. Verify the existing service before starting {service}."
            )


def main() -> int:
    name, *command = sys.argv[1:]
    with local_lock(name) as acquired:
        if not acquired:
            return 0
        if name in {"api", "web"}:
            check_port(name)
        return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
