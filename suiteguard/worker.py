"""Child process: run one test suite against many variants of a source module.

Running every variant in one interpreter avoids paying pytest start-up per mutant.
Results are written as one JSON line per variant so the parent can enforce a timeout.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path


class Recorder:
    def __init__(self) -> None:
        self.counts = {"passed": 0, "failed": 0, "skipped": 0}

    def pytest_runtest_logreport(self, report) -> None:
        if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
            self.counts[report.outcome] += 1


def main(job_path: str) -> None:
    import pytest

    # Keep a private handle for results, then silence everything the tests print.
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.dup2(devnull, 2)
    sys.dont_write_bytecode = True

    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    work = Path(job["dir"])
    os.chdir(work)
    sys.path.insert(0, str(work))
    module, test_file = job["module"], job["test_file"]
    test_module = Path(test_file).stem
    for index in range(job["start"], len(job["variants"])):
        (work / f"{module}.py").write_text(job["variants"][index], encoding="utf-8")
        importlib.invalidate_caches()
        for name in (module, test_module):
            sys.modules.pop(name, None)
        recorder = Recorder()
        # Plain asserts and no tracebacks: only pass/fail matters here, not the messages.
        args = [test_file, "-q", "-c", "pytest.ini", "--rootdir=.", "-p", "no:cacheprovider",
                "--assert=plain", "--tb=no"]
        if index > 0:
            args.append("-x")  # one failure is enough to kill a mutant
        code = int(pytest.main(args, plugins=[recorder]))
        out.write(json.dumps({"index": index, "exit": code, **recorder.counts}) + "\n")
        out.flush()


if __name__ == "__main__":
    main(sys.argv[1])
