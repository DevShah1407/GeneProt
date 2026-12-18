"""Process-group lifecycle with recovered-process identity verification."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class ProcessLike(Protocol):
    process_pid: int
    process_group_id: int
    process_start_identity: str


@dataclass(frozen=True)
class ProcessIdentity:
    process_pid: int
    process_group_id: int
    process_start_identity: str


@dataclass
class ManagedProcess:
    popen: subprocess.Popen[bytes]
    identity: ProcessIdentity
    gated: bool = False

    def release(self) -> None:
        if self.gated:
            assert self.popen.stdin is not None
            self.popen.stdin.write(b"1")
            self.popen.stdin.close()
            self.gated = False


def process_start_identity(pid: int) -> str:
    """Read a stable OS-provided process start marker for PID-reuse protection."""

    proc_stat = Path(f"/proc/{pid}/stat")
    if proc_stat.is_file():
        fields = proc_stat.read_text(encoding="utf-8").split()
        if len(fields) > 21:
            return f"linux-start-ticks:{fields[21]}"
    result = subprocess.run(
        ["ps", "-o", "lstart=", "-p", str(pid)],
        check=False,
        capture_output=True,
        text=True,
    )
    marker = result.stdout.strip()
    if result.returncode != 0 or not marker:
        raise ProcessLookupError(pid)
    return f"ps-lstart:{marker}"


def process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    state = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        check=False,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return not state.startswith("Z")


class ProcessController:
    def __init__(self, *, term_grace_seconds: float = 5, poll_seconds: float = 0.05) -> None:
        self.term_grace_seconds = term_grace_seconds
        self.poll_seconds = poll_seconds

    def spawn(
        self,
        command: list[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        gated: bool = False,
        log_dir: Path | None = None,
    ) -> ManagedProcess:
        stdout_path = log_dir / "stage.stdout.log" if log_dir is not None else None
        stderr_path = log_dir / "stage.stderr.log" if log_dir is not None else None
        with (
            open(stdout_path, "wb") if stdout_path else open(os.devnull, "wb") as stdout_stream,
            open(stderr_path, "wb") if stderr_path else open(os.devnull, "wb") as stderr_stream,
        ):
            popen = subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name("gated_exec.py")), *command]
                if gated
                else command,
                cwd=cwd,
                stdin=subprocess.PIPE if gated else None,
                stdout=stdout_stream,
                stderr=stderr_stream,
                start_new_session=True,
                env=env,
            )
        identity = ProcessIdentity(
            process_pid=popen.pid,
            process_group_id=os.getpgid(popen.pid),
            process_start_identity=process_start_identity(popen.pid),
        )
        return ManagedProcess(popen=popen, identity=identity, gated=gated)

    def identity_matches(self, identity: ProcessLike) -> bool:
        if not process_exists(identity.process_pid):
            return False
        try:
            return (
                os.getpgid(identity.process_pid) == identity.process_group_id
                and process_start_identity(identity.process_pid) == identity.process_start_identity
            )
        except (ProcessLookupError, PermissionError):
            return False

    def terminate_group(self, identity: ProcessLike) -> bool:
        """Terminate a recovered process group only when its recorded identity matches."""

        if not self.identity_matches(identity):
            return False
        self._signal_group(identity.process_group_id, signal.SIGTERM)
        deadline = time.monotonic() + self.term_grace_seconds
        while process_exists(identity.process_pid) and time.monotonic() < deadline:
            time.sleep(self.poll_seconds)
        if process_exists(identity.process_pid):
            self._signal_group(identity.process_group_id, signal.SIGKILL)
            while process_exists(identity.process_pid) and time.monotonic() < deadline + 2:
                time.sleep(self.poll_seconds)
        return not process_exists(identity.process_pid)

    def terminate_managed(self, managed: ManagedProcess) -> int:
        """Terminate and reap a subprocess owned by this worker."""

        if managed.popen.poll() is None:
            self._signal_group(managed.identity.process_group_id, signal.SIGTERM)
            try:
                return managed.popen.wait(timeout=self.term_grace_seconds)
            except subprocess.TimeoutExpired:
                self._signal_group(managed.identity.process_group_id, signal.SIGKILL)
        return managed.popen.wait(timeout=2)

    @staticmethod
    def _signal_group(process_group_id: int, signal_number: signal.Signals) -> None:
        with suppress(ProcessLookupError):
            os.killpg(process_group_id, signal_number)
