"""Private Judge0 CE client. Only Judge0 decides programming problem verdicts."""

from __future__ import annotations

import base64
import math
import re
import time

from .judge_client import JudgeClient, validate


class Judge0Error(RuntimeError):
    """Infrastructure failure. Discard the entire attempt without recording a grade."""


# Each case runs separately. Compilation uses the service's own limits.
# Display name, CPU seconds, wall seconds, memory in KiB.
_LIMITS = {
    "python": ("Python", 3, 8, 262144),
    "java": ("Java", 4, 10, 512000),
    "c": ("C", 2, 6, 262144),
    "cpp": ("C++", 2, 6, 262144),
}
_LANGUAGE = re.compile(
    r"(Python(?: 3)?|Java|C\+\+|C) \(((?:CPython |OpenJDK |GCC |Clang )?(\d+(?:\.\d+)*))\)"
)
_BATCH_SIZE = 8
_TIMEOUT = 150
_FIELDS = "token,status_id,language_id,stdout,stderr,compile_output,time,exit_code"
_BAD_RESPONSE = "Judge0 返回了无效的评测数据。"
_UNAVAILABLE = "Judge0 执行环境异常，请检查编译器和沙箱。"
_VERDICTS = {
    3: ("AC", ""),
    4: ("WA", "输出与预期不符"),
    5: ("TLE", "超过单例运行时限"),
    6: ("CE", "编译失败"),
    7: ("RE", "运行出错（段错误）"),
    8: ("OLE", "超过文件大小限制"),
    9: ("RE", "运行出错（算术异常）"),
    10: ("RE", "运行出错（异常终止）"),
    11: ("RE", "程序以非零状态退出"),
    12: ("RE", "运行出错"),
}
# The Judge0 worker invokes compilers and interpreters through shell scripts.
# An absent binary can therefore surface as CE or NZEC instead of Internal Error.
_TOOL_ERROR = re.compile(
    r"^(?:[^\n]*\b(?:compile|run)\.sh:|(?:bash|sh):|(?:\S*/)?(?:gcc|g\+\+|clang\+*|javac|java|python3?)(?:[-.\d]*):)"
    r".*(?:not found|no such file|permission denied|cannot execute|error while loading shared libraries)"
    r"|^(?:Error occurred during initialization of VM|Could not create the Java Virtual Machine)",
    re.IGNORECASE | re.MULTILINE,
)


def _encode(value: str) -> str:
    return base64.b64encode(value.encode()).decode("ascii")


def _decode(value) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Judge0Error(_BAD_RESPONSE)
    try:
        # Ruby's Base64.encode64 inserts line breaks every 60 characters.
        raw = base64.b64decode(value.replace("\n", "").replace("\r", ""), validate=True)
    except ValueError:
        raise Judge0Error(_BAD_RESPONSE) from None
    return raw.decode("utf-8", errors="replace")


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Judge0Error("等待 Judge0 评测结果超时。")
    return remaining


def _result(row, case, compare):
    status = row["status_id"]
    if status not in _VERDICTS or row.get("exit_code") in (126, 127):
        raise Judge0Error(_UNAVAILABLE)
    if status == 4 and not compare:
        raise Judge0Error(_BAD_RESPONSE)
    compile_output = _decode(row.get("compile_output"))
    stderr = _decode(row.get("stderr"))
    if (
        (status == 6 and not compile_output.strip())
        or _TOOL_ERROR.search(compile_output[:8192])
        or (status >= 7 and _TOOL_ERROR.search(stderr[:8192]))
    ):
        raise Judge0Error(_UNAVAILABLE)
    elapsed = row.get("time")
    if elapsed is None and status == 6:
        elapsed = 0
    try:
        ms = float(elapsed) * 1000
    except (TypeError, ValueError, OverflowError):
        raise Judge0Error(_BAD_RESPONSE) from None
    if isinstance(elapsed, bool) or not math.isfinite(ms) or ms < 0:
        raise Judge0Error(_BAD_RESPONSE)
    verdict, error = _VERDICTS[status]
    return {
        "verdict": verdict,
        "error": error,
        "actual": _decode(row.get("stdout")),
        "ms": round(ms, 3),
        "ok": status == 3,
        "input": case["input"],
        "expected": case["output"] if compare else "",
    }, compile_output[:8192]


class Judge0(JudgeClient):
    service = "Judge0"
    error = Judge0Error
    auth_header = "X-Auth-Token"

    def _discover(self, client, deadline):
        rows = self._request(client, "GET", "/languages", min(6, _remaining(deadline)))
        if not isinstance(rows, list):
            raise Judge0Error(_BAD_RESPONSE)
        selected = {}
        names = {entry[0]: key for key, entry in _LIMITS.items()}
        names["Python 3"] = "python"
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                raise Judge0Error(_BAD_RESPONSE)
            match = _LANGUAGE.fullmatch(row["name"][:128])
            if not match:
                continue
            name, version, digits = match.groups()
            key = names[name]
            rank = tuple(map(int, digits.split(".")))
            if key == "python" and rank[0] != 3:
                continue
            if type(row.get("id")) is not int or row["id"] <= 0:
                raise Judge0Error(_BAD_RESPONSE)
            if key not in selected or rank > selected[key][0]:
                selected[key] = (rank, row["id"], version)
        return selected

    def languages(self) -> list[dict]:
        with self._client() as client:
            selected = self._discover(client, time.monotonic() + 6)
        return [
            {"id": key, "name": limits[0], "version": selected[key][2]}
            for key, limits in _LIMITS.items()
            if key in selected
        ]

    def _batch(self, client, deadline, jobs, seen):
        path = "/submissions/batch"
        created = self._request(
            client,
            "POST",
            path,
            min(12, _remaining(deadline)),
            params={"base64_encoded": "true"},
            json={"submissions": jobs},
        )
        # Judge0 may return HTTP 201 with a mixture of tokens and validation failures.
        if not isinstance(created, list) or len(created) != len(jobs):
            raise Judge0Error(_BAD_RESPONSE)
        tokens = []
        for item in created:
            token = item.get("token") if isinstance(item, dict) else None
            if (
                not isinstance(token, str)
                or not re.fullmatch(r"[\w-]{1,128}", token, re.ASCII)
                or token in seen
            ):
                raise Judge0Error("Judge0 未完整接受评测任务，请检查评测配置。")
            seen.add(token)
            tokens.append(token)

        done = {}
        delay = 0.15
        while len(done) < len(tokens):
            time.sleep(min(delay, _remaining(deadline)))
            delay = min(delay * 1.5, 0.8)
            pending = {token for token in tokens if token not in done}
            response = self._request(
                client,
                "GET",
                path,
                min(12, _remaining(deadline)),
                params={"base64_encoded": "true", "fields": _FIELDS},
                # CE's batch_show supports a tokens header. Keep them out of access logs.
                headers={"tokens": ",".join(sorted(pending))},
            )
            _remaining(deadline)
            rows = response.get("submissions") if isinstance(response, dict) else None
            if not isinstance(rows, list) or len(rows) != len(pending):
                raise Judge0Error(_BAD_RESPONSE)
            for row in rows:
                token = row.get("token") if isinstance(row, dict) else None
                if not isinstance(token, str) or token not in pending:
                    raise Judge0Error(_BAD_RESPONSE)
                pending.remove(token)
                status = row.get("status_id")
                if type(status) is not int or row.get("language_id") != jobs[0]["language_id"]:
                    raise Judge0Error(_BAD_RESPONSE)
                if status in (1, 2):
                    continue
                if status not in _VERDICTS:
                    raise Judge0Error(_UNAVAILABLE)
                done[token] = row
        return [done[token] for token in tokens]

    def judge(self, code: str, tests: list[dict], language: str, *, compare: bool = True) -> dict:
        """Return the private report. Never forward hidden case records or tokens to students."""
        validate(code, tests, language, compare)
        deadline = time.monotonic() + _TIMEOUT
        results, tokens, seen = [], [], set()
        compile_output = ""
        with self._client() as client:
            selected = self._discover(client, deadline)
            if language not in selected:
                raise Judge0Error("Judge0 未提供所选语言。")
            _, language_id, version = selected[language]
            _, cpu, wall, memory = _LIMITS[language]
            common = {
                "language_id": language_id,
                "source_code": _encode(code),
                "enable_network": False,
                "redirect_stderr_to_stdout": False,
                "cpu_time_limit": cpu,
                "wall_time_limit": wall,
                "memory_limit": memory,
                "max_file_size": 64,
                "number_of_runs": 1,
            }
            for start in range(0, len(tests), _BATCH_SIZE):
                cases = tests[start : start + _BATCH_SIZE]
                jobs = []
                for case in cases:
                    job = {**common, "stdin": _encode(case["input"])}
                    if compare:
                        job["expected_output"] = _encode(case["output"])
                    jobs.append(job)
                rows = self._batch(client, deadline, jobs, seen)
                for row, case in zip(rows, cases):
                    result, diagnostics = _result(row, case, compare)
                    compile_output = compile_output or diagnostics
                    tokens.append(row["token"])
                    results.append(result)
        return {
            "available": True,
            "engine": "judge0",
            "language": language,
            "language_version": version,
            "passed": sum(result["ok"] for result in results),
            "total": len(results),
            "results": results,
            "compile_output": compile_output,
            "tokens": tokens,
        }
