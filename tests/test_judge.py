"""Integration tests for the local WASI runner (python -m app.judge_setup)."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app import judge


def single(code, data="", expected=""):
    report = judge.judge(code, [{"input": data, "output": expected}])
    assert report["available"], report
    return report["results"][0]


def test_real_cases_and_wrong_answer():
    assert judge.status()["available"], "请先运行 python -m app.judge_setup"
    report = judge.judge(
        "from itertools import accumulate\nprint(*accumulate(map(int, input().split())))",
        [
            {"input": "1 3 -2\n", "output": "1   4\n2"},
            {"input": "9007199254740993", "output": "9007199254740992"},
        ],
    )
    assert (report["passed"], report["total"]) == (1, 2)
    assert [row["verdict"] for row in report["results"]] == ["AC", "WA"]
    assert report["results"][1]["actual"].strip() == "9007199254740993"
    assert all(row["ms"] > 0 for row in report["results"])


@pytest.mark.parametrize(
    ("source", "verdict"),
    [
        ("print(1 / 0)", "RE"),
        ("raise SystemExit(7)", "RE"),
        ("print('x' * 100000)", "OLE"),
        ("import sys; sys.stderr.write('x' * 100000)", "OLE"),
        ("v = bytearray(150 * 1024 * 1024)", "MLE"),
        ("while True: pass", "TLE"),
    ],
)
def test_limits_and_guest_errors(source, verdict):
    row = single(source)
    assert row["verdict"] == verdict and row["error"] and not row["ok"]
    assert len(row["actual"]) <= 65_536


def test_wall_clock_limit_and_recovery(monkeypatch):
    monkeypatch.setattr(judge, "_CASE_SECONDS", 0.5)
    assert single("import time; time.sleep(10)")["verdict"] == "TLE"
    assert single("print(input())", "恢复", "恢复")["ok"]


def test_wasi_does_not_inherit_host_capabilities(monkeypatch):
    monkeypatch.setenv("JUDGE_TEST_ENV", "host-only")
    assert single("import os; print(os.environ.get('JUDGE_TEST_ENV'))", expected="None")["ok"]
    with TemporaryDirectory() as tmp:
        sample = Path(tmp) / "host.txt"
        sample.write_text("local-only", encoding="utf-8")
        assert single(f"print(open({str(sample)!r}).read())")["verdict"] == "RE"
    assert single("import os; print(os.listdir('.'))")["verdict"] == "RE"
    assert single("import socket; socket.socket()")["verdict"] == "RE"


def test_concurrent_stdin_isolation():
    def execute(i):
        return single("print(input()[::-1])", f"样例 {i}", f"{i} 例样")["ok"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(pool.map(execute, range(8)))


def test_missing_runtime_does_not_fall_back_to_host(monkeypatch):
    judge._stop()
    monkeypatch.setattr(judge, "WASM", judge.WASM.with_name("absent.wasm"))
    assert not judge.status()["available"]
    result = judge.judge("print(42)", [{"input": "", "output": "42"}])
    assert not result["available"] and not result["passed"]
    assert result["results"][0]["verdict"] == "SYSTEM_ERROR"


@pytest.mark.parametrize(
    ("code", "tests"),
    [
        ("", [{"input": "a", "output": ""}]),
        ("print(1)\0", [{"input": "", "output": "1"}]),
        ("pass", []),
        ("pass", [{}]),
        ("pass", [{"input": "", "output": "x" * 65537}]),
    ],
)
def test_invalid_submission(code, tests):
    with pytest.raises(ValueError):
        judge.judge(code, tests)
