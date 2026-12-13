"""Runs model-written code in a Docker container that holds no secrets."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

IMAGE = os.environ.get("SANDBOX_IMAGE", "python:3.12")
NAME = "p2-sandbox"
MAX_OUTPUT = 20_000


class Sandbox:
    def __init__(self, local: bool = False):
        # local=True runs code directly on this machine with access to its files.
        # It exists for tests only; the workflow never sets it.
        self.local = local
        self.workdir = Path(tempfile.mkdtemp(prefix="p2work-")).resolve()

    def start(self) -> None:
        if self.local:
            return
        subprocess.run(["docker", "rm", "-f", NAME], capture_output=True)
        # No -e flags: the container must never see the API key or Telegram session.
        subprocess.run(
            ["docker", "run", "-d", "--name", NAME, "--memory", "4g",
             "-v", f"{self.workdir}:/work", "-w", "/work", IMAGE, "sleep", "infinity"],
            check=True, capture_output=True,
        )

    def run(self, language: str, code: str, timeout: int = 120) -> str:
        if language not in ("python", "bash"):
            return "error: language must be 'python' or 'bash'"
        if self.local:
            argv = [sys.executable, "-"] if language == "python" else ["bash", "-s"]
        else:
            inner = ["python3", "-"] if language == "python" else ["bash", "-s"]
            argv = ["docker", "exec", "-i", NAME, "timeout", "-k", "5", str(timeout), *inner]
        try:
            done = subprocess.run(
                argv, input=code.encode(), cwd=self.workdir,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout + 20,
            )
        except subprocess.TimeoutExpired:
            return f"error: timed out after {timeout}s"
        out = done.stdout.decode(errors="replace")
        if len(out) > MAX_OUTPUT:
            half = MAX_OUTPUT // 2
            out = out[:half] + "\n...[output truncated]...\n" + out[-half:]
        return f"exit code {done.returncode}\n{out}"

    def resolve(self, relative: str) -> Path:
        """Path of a file inside the workspace; refuses anything that escapes it."""
        path = (self.workdir / relative.removeprefix("/work/")).resolve()
        if not path.is_relative_to(self.workdir) or not path.is_file():
            raise ValueError(f"no such file in /work: {relative}")
        return path
