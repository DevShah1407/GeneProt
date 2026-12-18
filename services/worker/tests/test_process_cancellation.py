from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pytest

from geneprot.repository import RunRepository
from geneprot_worker.processes import ProcessController, ProcessIdentity
from geneprot_worker.processes import process_exists as live_process_exists
from geneprot_worker.stages import DependencyReport, StageDefinition, StageRegistry
from geneprot_worker.worker import Worker, WorkerSettings


def process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_for_recorded_pid(repository: RunRepository, run_id: str) -> int:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        attempt = repository.get_active_attempt(run_id)
        if attempt is not None and attempt.process_pid is not None:
            return attempt.process_pid
        time.sleep(0.02)
    raise AssertionError("worker did not record a subprocess PID")


@pytest.fixture
def repository(tmp_path: Path) -> RunRepository:
    return RunRepository(tmp_path / "worker.sqlite3", seed_archive=False)


def test_cancellation_terminates_underlying_process(
    repository: RunRepository, tmp_path: Path
) -> None:
    run = repository.create_live_run(
        sample_id="CANCEL-1",
        input_sha256="a" * 64,
        config_sha256="b" * 64,
        idempotency_key="cancel-real-process",
        stage_keys=("sleep_test",),
    )
    registry = StageRegistry(
        [
            StageDefinition(
                key="sleep_test",
                dependency_check=lambda: DependencyReport.available(),
                command_builder=lambda _context: [
                    sys.executable,
                    "-c",
                    "import time; time.sleep(60)",
                ],
            )
        ]
    )
    worker = Worker(
        repository,
        WorkerSettings(
            worker_id="worker-cancel",
            artifact_root=tmp_path / "artifacts",
            lease_seconds=2,
            poll_seconds=0.02,
            term_grace_seconds=0.2,
        ),
        registry=registry,
    )
    thread = threading.Thread(target=worker.run_once, daemon=True)

    thread.start()
    pid = wait_for_recorded_pid(repository, run.id)
    repository.request_cancel(run.id)
    thread.join(timeout=10)

    assert not thread.is_alive()
    assert not process_exists(pid)
    assert repository.get_run(run.id).status == "cancelled"
    assert repository.get_active_attempt(run.id) is None


def test_cancel_request_does_not_claim_terminal_status_before_process_exit(
    repository: RunRepository, tmp_path: Path
) -> None:
    run = repository.create_live_run(
        sample_id="CANCEL-2",
        input_sha256="c" * 64,
        config_sha256="d" * 64,
        idempotency_key="cancel-status-order",
        stage_keys=("sleep_test",),
    )
    registry = StageRegistry(
        [
            StageDefinition(
                key="sleep_test",
                dependency_check=lambda: DependencyReport.available(),
                command_builder=lambda _context: [
                    sys.executable,
                    "-c",
                    "import signal,time; "
                    "signal.signal(signal.SIGTERM, lambda *_: time.sleep(.15)); "
                    "time.sleep(60)",
                ],
            )
        ]
    )
    worker = Worker(
        repository,
        WorkerSettings(
            worker_id="worker-order",
            artifact_root=tmp_path / "artifacts",
            lease_seconds=2,
            poll_seconds=0.01,
            term_grace_seconds=0.3,
        ),
        registry=registry,
    )
    thread = threading.Thread(target=worker.run_once, daemon=True)
    thread.start()
    wait_for_recorded_pid(repository, run.id)

    repository.request_cancel(run.id)

    assert repository.get_run(run.id).status == "running"
    thread.join(timeout=10)
    assert repository.get_run(run.id).status == "cancelled"


def test_recovered_process_is_not_signalled_when_identity_does_not_match() -> None:
    controller = ProcessController(term_grace_seconds=0.1, poll_seconds=0.01)
    managed = controller.spawn([sys.executable, "-c", "import time; time.sleep(60)"])
    wrong_identity = ProcessIdentity(
        process_pid=managed.identity.process_pid,
        process_group_id=managed.identity.process_group_id,
        process_start_identity="definitely-not-the-recorded-start-time",
    )
    try:
        assert controller.terminate_group(wrong_identity) is False
        assert process_exists(managed.identity.process_pid)
    finally:
        controller.terminate_managed(managed)
    assert not process_exists(managed.identity.process_pid)


def test_gated_process_cannot_start_analysis_before_release(tmp_path: Path) -> None:
    marker = tmp_path / "scientific-work-started"
    controller = ProcessController(term_grace_seconds=0.1, poll_seconds=0.01)
    managed = controller.spawn(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ran')",
            str(marker),
        ],
        gated=True,
    )
    try:
        time.sleep(0.1)
        assert not marker.exists()
        managed.release()
        assert managed.popen.wait(timeout=5) == 0
        assert marker.read_text() == "ran"
    finally:
        if managed.popen.poll() is None:
            controller.terminate_managed(managed)


def test_gated_process_exits_without_analysis_when_parent_closes_gate(tmp_path: Path) -> None:
    marker = tmp_path / "should-not-exist"
    controller = ProcessController(term_grace_seconds=0.1, poll_seconds=0.01)
    managed = controller.spawn(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ran')",
            str(marker),
        ],
        gated=True,
    )
    assert managed.popen.stdin is not None
    managed.popen.stdin.close()
    assert managed.popen.wait(timeout=5) == 75
    assert not marker.exists()


def test_cancellation_kills_nested_scientific_child_in_same_process_group(
    tmp_path: Path,
) -> None:
    child_pid_file = tmp_path / "child.pid"
    controller = ProcessController(term_grace_seconds=0.2, poll_seconds=0.01)
    parent_script = (
        "import pathlib,subprocess,sys,time; "
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
        "pathlib.Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(60)"
    )
    managed = controller.spawn([sys.executable, "-c", parent_script, str(child_pid_file)])
    try:
        deadline = time.monotonic() + 5
        while not child_pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert child_pid_file.exists()
        child_pid = int(child_pid_file.read_text())
        controller.terminate_managed(managed)
        deadline = time.monotonic() + 5
        while live_process_exists(child_pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not live_process_exists(child_pid)
    finally:
        if managed.popen.poll() is None:
            controller.terminate_managed(managed)
