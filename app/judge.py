"""Python solution testing in WASI, with a second wall-clock guard in the parent."""

from __future__ import annotations

import atexit
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading

from .judge_setup import WASM, installed


_WORKER = Path(__file__).with_name("judge_worker.py")
_SETUP = "判题环境不可用，请运行 python -m app.judge_setup"
_LOCK = threading.Lock()
_worker: subprocess.Popen | None = None
_CASE_SECONDS = 3.0
_BATCH_MS = 15_000


def _stop() -> None:
    global _worker
    if _worker is not None:
        with _worker:
            _worker.kill()
        _worker = None


atexit.register(_stop)


def _exchange(process: subprocess.Popen, seconds: float, request=None) -> dict:
    # Fuel does not cover blocking system calls, e.g. time.sleep().
    expired = False

    def halt():
        nonlocal expired
        expired = True
        process.kill()
        process.wait()

    watchdog = threading.Timer(seconds, halt)
    watchdog.daemon = True
    watchdog.start()
    try:
        if request is not None:
            process.stdin.write((json.dumps(request) + "\n").encode("ascii"))
            process.stdin.flush()
        line = process.stdout.readline()
    finally:
        watchdog.cancel()
        watchdog.join()
    if expired:
        if request is None:
            raise OSError("Judge worker startup timed out")
        raise TimeoutError
    if not line:
        raise OSError("Judge worker stopped")
    return json.loads(line)


def _start() -> subprocess.Popen:
    global _worker
    if _worker is not None and _worker.poll() is None:
        return _worker
    _stop()
    if not installed() or not WASM.is_file():
        raise OSError(_SETUP)
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
    cmd = [sys.executable, "-I", "-S", "-u", str(_WORKER)]
    if getattr(sys, "frozen", False):
        cmd = [str(Path(sys.executable).with_name("BankWasi.exe"))]
    _worker = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if not _exchange(_worker, 30).get("ready"):
        raise OSError(_SETUP)
    return _worker


def status() -> dict:
    with _LOCK:
        try:
            _start()
        except (OSError, ValueError):
            _stop()
            return {"available": False, "error": _SETUP}
    return {
        "available": True,
        "runtime": "CPython 3.12.0 · WASI",
        "memory_mb": 128,
        "output_kb": 64,
        "timeout_sec": _CASE_SECONDS,
    }


def _failure(verdict: str, error: str, ms: float = 0) -> dict:
    return {"verdict": verdict, "error": error, "actual": "", "ms": ms}


def _run(code: str, data: str) -> dict:
    with _LOCK:
        try:
            worker = _start()
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "stdin"
                path.write_bytes(data.encode("utf-8"))
                return _exchange(worker, _CASE_SECONDS, [code, str(path)])
        except TimeoutError:
            _stop()
            return _failure("TLE", "超过单例运行时限", _CASE_SECONDS * 1000)
        except (OSError, ValueError):
            _stop()
            return _failure("SYSTEM_ERROR", _SETUP)


def judge(code: str, tests: list[dict]) -> dict:
    """Compare UTF-8 output by exact whitespace-separated tokens, preserving case order."""
    if not isinstance(code, str) or not code.strip() or "\0" in code or len(code.encode()) > 65_536:
        raise ValueError("请提供不超过 64 KiB 的非空 Python 源码，不能包含空字节")
    if not isinstance(tests, list) or not 1 <= len(tests) <= 32:
        raise ValueError("每次需提供 1 至 32 个测试用例")
    for case in tests:
        if not isinstance(case, dict) or not all(
            isinstance(case.get(k), str) for k in ("input", "output")
        ):
            raise ValueError("每个样例需提供字符串 input 和 output")
        if len(case["input"].encode()) > 1_048_576 or len(case["output"].encode()) > 65_536:
            raise ValueError("单个样例输入上限 1 MiB，输出上限 64 KiB")

    results = []
    elapsed = 0
    available = True
    for case in tests:
        if not available:
            result = _failure("SYSTEM_ERROR", _SETUP)
        elif elapsed >= _BATCH_MS:
            result = _failure("SKIP", "整批运行时间已达上限，未执行本例")
        else:
            result = _run(code, case["input"])
            elapsed += result["ms"]
            available = result["verdict"] != "SYSTEM_ERROR"
        if not result["verdict"]:
            if result["actual"].split() == case["output"].split():
                result["verdict"] = "AC"
            else:
                result.update(verdict="WA", error="输出与预期不符")
        results.append(
            {
                **result,
                "ok": result["verdict"] == "AC",
                "input": case["input"],
                "expected": case["output"],
            }
        )
    return {
        "passed": sum(r["ok"] for r in results),
        "total": len(results),
        "results": results,
        "available": available,
    }
