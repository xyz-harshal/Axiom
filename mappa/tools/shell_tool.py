"""
tools/shell_tool.py — Subprocess / PTY execution tool.

Single-shot: takes a command string, returns stdout/stderr.
Never called directly by users — only by sub-agents.
"""

from __future__ import annotations

import asyncio
import shlex
import subprocess
import re
from dataclasses import dataclass


@dataclass
class ShellResult:
    command: str
    stdout: str
    stderr: str
    returncode: int
    timed_out: bool = False
    requires_sudo_password: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


SUDO_PASSWORD_PATTERNS = (
    re.compile(r"sudo:\s+a terminal is required to read the password", re.IGNORECASE),
    re.compile(r"sudo:\s+a password is required", re.IGNORECASE),
    re.compile(r"sudo:\s+no password was provided", re.IGNORECASE),
    re.compile(r"sudo:\s+\d+ incorrect password attempt", re.IGNORECASE),
    re.compile(r"sorry, try again\.", re.IGNORECASE),
)


def _looks_like_sudo_password_failure(stdout: str, stderr: str) -> bool:
    text = f"{stdout}\n{stderr}".strip()
    if not text:
        return False
    return any(pattern.search(text) for pattern in SUDO_PASSWORD_PATTERNS)


def _prepare_sudo_command(command: str, sudo_password: str | None) -> tuple[str, bytes | None]:
    stripped = command.strip()
    if not stripped.startswith("sudo "):
        return command, None

    tail = stripped[5:].strip()
    if sudo_password is None:
        # Fail fast when credentials are required, rather than hanging/prompting.
        return f"sudo -n {tail}", None

    # Read password from stdin, suppress prompt text.
    prepared = f"sudo -S -p '' {tail}"
    return prepared, (sudo_password + "\n").encode("utf-8")


async def run_command(
    command: str,
    timeout: float = 30.0,
    shell: bool = False,
    sudo_password: str | None = None,
) -> ShellResult:
    """
    Execute a shell command asynchronously.
    Returns ShellResult with stdout/stderr/returncode.
    """
    try:
        effective_command, stdin_payload = _prepare_sudo_command(command, sudo_password)

        if shell:
            proc = await asyncio.create_subprocess_shell(
                effective_command,
                stdin=asyncio.subprocess.PIPE if stdin_payload is not None else None,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        else:
            args = shlex.split(effective_command)
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.PIPE if stdin_payload is not None else None,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(input=stdin_payload), timeout=timeout)
            decoded_stdout = stdout.decode("utf-8", errors="replace").strip()
            decoded_stderr = stderr.decode("utf-8", errors="replace").strip()
            sudo_required = _looks_like_sudo_password_failure(decoded_stdout, decoded_stderr)
            return ShellResult(
                command=command,
                stdout=decoded_stdout,
                stderr=decoded_stderr,
                returncode=proc.returncode or 0,
                requires_sudo_password=sudo_required,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return ShellResult(
                command=command,
                stdout="",
                stderr=f"Command timed out after {timeout}s",
                returncode=-1,
                timed_out=True,
            )

    except FileNotFoundError as e:
        return ShellResult(
            command=command,
            stdout="",
            stderr=f"Command not found: {e}",
            returncode=127,
        )
    except Exception as e:
        return ShellResult(
            command=command,
            stdout="",
            stderr=str(e),
            returncode=-1,
        )


def run_command_sync(command: str, timeout: float = 15.0) -> ShellResult:
    """Synchronous wrapper for quick one-off calls."""
    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return ShellResult(
            command=command,
            stdout=result.stdout.strip(),
            stderr=result.stderr.strip(),
            returncode=result.returncode,
        )
    except subprocess.TimeoutExpired:
        return ShellResult(command=command, stdout="", stderr="Timeout", returncode=-1, timed_out=True)
    except Exception as e:
        return ShellResult(command=command, stdout="", stderr=str(e), returncode=-1)
