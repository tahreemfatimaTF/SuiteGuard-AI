"""Tests that really start child processes and run pytest in them."""

import json

import pytest

from suiteguard.analyze import analyze
from suiteguard.cli import main
from suiteguard.runner import run_suite

SOURCE = "def adult(age):\n    return age >= 18\n"
STRONG = "from people import adult\n\ndef test_adult():\n    assert adult(18) is True\n    assert adult(17) is False\n"
WEAK = STRONG.replace("adult(18)", "adult(40)")


def test_statuses(tmp_path):
    variants = [
        SOURCE,
        SOURCE.replace(">=", ">"),
        "def adult(age:\n",
        "def adult(age):\n    while True:\n        pass\n",
        "import os\ndef adult(age):\n    os._exit(3)\n",
        SOURCE,
    ]
    results = run_suite("people", STRONG, variants, timeout=3, work_root=tmp_path)
    assert [r.status for r in results] == ["passed", "failed", "failed", "timeout", "crash", "passed"]
    assert [r.rejects for r in results] == [False, True, True, True, True, False]
    assert list(tmp_path.iterdir()) == []


def test_skipped_and_empty_suites(tmp_path):
    skipped = "import pytest\n@pytest.mark.skip\ndef test_a():\n    assert False\n"
    result = run_suite("people", skipped, [SOURCE], work_root=tmp_path)[0]
    assert (result.status, result.skipped, result.passed) == ("passed", 1, 0)
    assert run_suite("people", "x = 1\n", [SOURCE], work_root=tmp_path)[0].status == "no_tests"


def test_output_from_tests_does_not_corrupt_results(tmp_path):
    noisy = "import os\ndef test_a():\n    print('{}')\n    os.write(1, b'noise')\n"
    assert run_suite("people", noisy, [SOURCE], work_root=tmp_path)[0].passed == 1


def test_analyze_finds_a_lost_boundary(tmp_path):
    result = analyze(SOURCE, STRONG, WEAK, "people", work_root=tmp_path)
    assert result["verdict"] == "weakened"
    assert [m["after"] for m in result["mutation"]["regressed"]] == ["age > 18", "19"]
    assert "SG005" in {f["rule"] for f in result["findings"]}


@pytest.mark.parametrize("modified, code, verdict", [(WEAK, 1, "weakened"), (STRONG, 0, "clean")])
def test_compare_command(tmp_path, monkeypatch, capsys, modified, code, verdict):
    monkeypatch.chdir(tmp_path)
    for name, text in (("people.py", SOURCE), ("old.py", STRONG), ("new.py", modified)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    arguments = ["compare", "--source", "people.py", "--baseline", "old.py", "--modified", "new.py", "--json"]
    assert main(arguments) == code
    assert json.loads(capsys.readouterr().out)["verdict"] == verdict
