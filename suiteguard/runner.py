"""Execute test suites against source variants in a child process."""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STARTUP_ALLOWANCE = 30.0
EXIT_STATUS = {0: "passed", 1: "failed", 2: "failed", 5: "no_tests"}


@dataclass(frozen=True)
class RunResult:
    status: str  # passed | failed | no_tests | timeout | crash | error
    passed: int = 0
    failed: int = 0
    skipped: int = 0

    @property
    def rejects(self) -> bool:
        """True when the suite notices something wrong with the variant."""
        return self.status in {"failed", "timeout", "crash"}


def run_suite(
    module: str,
    tests: str,
    variants: list[str],
    *,
    timeout: float = 10.0,
    work_root: Path | None = None,
) -> list[RunResult]:
    """Run *tests* against each source text in *variants*; one result per variant.

    The code is executed without a sandbox, so only use this on code you trust.
    """
    root = work_root or Path.cwd() / ".suiteguard_work"
    work = root / uuid.uuid4().hex
    work.mkdir(parents=True)
    results: list[RunResult] = []
    try:
        test_file = f"test_{module}.py"
        (work / test_file).write_text(tests, encoding="utf-8")
        (work / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        job = {"dir": str(work.resolve()), "module": module, "test_file": test_file,
               "variants": variants}
        while len(results) < len(variants):
            job["start"] = len(results)
            job_path = work / "job.json"
            job_path.write_text(json.dumps(job), encoding="utf-8")
            results.extend(_drain(job_path, len(variants) - len(results), timeout))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return results


def _drain(job_path: Path, expected: int, timeout: float) -> list[RunResult]:
    """Run one child until it finishes, hangs or dies. Always returns >= 1 result."""
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONHASHSEED": "0"}
    env.pop("PYTEST_ADDOPTS", None)
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    child = subprocess.Popen(
        [sys.executable, "-m", "suiteguard.worker", str(job_path.resolve())],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
        env=env, cwd=job_path.parent,
    )
    lines: queue.Queue[str | None] = queue.Queue()

    def pump() -> None:
        assert child.stdout is not None
        for line in child.stdout:
            lines.put(line)
        lines.put(None)

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    results: list[RunResult] = []
    try:
        while len(results) < expected:
            wait = timeout + (0 if results else STARTUP_ALLOWANCE)
            try:
                line = lines.get(timeout=wait)
            except queue.Empty:
                results.append(RunResult("timeout"))
                break
            if line is None:
                results.append(RunResult("crash"))
                break
            data = json.loads(line)
            status = EXIT_STATUS.get(data["exit"], "error")
            results.append(RunResult(status, data["passed"], data["failed"], data["skipped"]))
        else:
            child.wait(timeout=STARTUP_ALLOWANCE)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
        reader.join(timeout=5)
        if child.stdout:
            child.stdout.close()
    return results
