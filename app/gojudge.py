"""Run programs in a private Linux go-judge instance. No host execution."""

from __future__ import annotations

import re
import threading

from .judge_client import JudgeClient, validate


class GoJudgeError(RuntimeError):
    """An unavailable or inconsistent worker must not contribute a score."""


# /version describes the service, not the installed toolchains. These are the
# provisioned Linux image's versions. No user-controlled command or path fields.
_LANGUAGES = {
    "python": ("Python", "3.10.12"),
    "java": ("Java", "OpenJDK 17"),
    "c": ("C", "GCC 11.4.0"),
    "cpp": ("C++", "GCC 11.4.0"),
}
_JAVA_COMPILE = (
    "/usr/bin/javac -J-Xmx256m -J-XX:ActiveProcessorCount=1 -J-XX:+UseSerialGC "
    "-encoding UTF-8 -proc:none -d classes Main.java && "
    "/usr/bin/jar -J-Xmx96m -J-XX:ActiveProcessorCount=1 c -C classes . > main.jar"
)
_COMPILE = {
    "c": ("main.c", "main", ["/usr/bin/gcc", "-std=gnu17", "-O2", "main.c", "-o", "main", "-lm"]),
    "cpp": ("main.cpp", "main", ["/usr/bin/g++", "-std=gnu++17", "-O2", "main.cpp", "-o", "main"]),
    "java": ("Main.java", "main.jar", ["/usr/bin/sh", "-c", _JAVA_COMPILE]),
}
_RUN = {
    "python": (["/usr/bin/python3", "-I", "-B", "main.py"], 3, 256),
    "java": (
        [
            "/usr/bin/java",
            "-Xmx192m",
            "-XX:ActiveProcessorCount=1",
            "-XX:+UseSerialGC",
            "-Dfile.encoding=UTF-8",
            "-cp",
            "main.jar",
            "Main",
        ],
        4,
        384,
    ),
    "c": (["./main"], 2, 256),
    "cpp": (["./main"], 2, 256),
}
_VERDICTS = {
    "Accepted": ("AC", ""),
    "Nonzero Exit Status": ("RE", "程序以非零状态退出"),
    "Signalled": ("RE", "程序异常终止"),
    "Dangerous Syscall": ("RE", "程序执行了受限操作"),
    "Memory Limit Exceeded": ("MLE", "超过单例内存限制"),
    "Time Limit Exceeded": ("TLE", "超过单例运行时限"),
    "Output Limit Exceeded": ("OLE", "超过单例输出限制"),
}
_LOCK = threading.Lock()
_MIB = 1024 * 1024
_NS = 1_000_000_000
_BATCH_NS = 15 * _NS
_BATCH_WALL_NS = 30 * _NS
_OUTPUT = 65536
_INVALID = "go-judge 返回了无效的评测数据。"
_UNAVAILABLE = "go-judge 执行环境异常，请检查编译器和沙箱。"
_TOOL_ERROR = re.compile(
    r"^(?:/usr/bin/)?(?:sh|gcc|g\+\+|javac|java|jar):.*"
    r"(?:not found|no such file|permission denied|cannot execute|error while loading shared libraries)"
    r"|^(?:Error occurred during initialization of VM|Could not create the Java Virtual Machine)"
    r"|^java\.nio\.file\.FileSystemException: .*: (?:Operation not permitted|Permission denied)",
    re.IGNORECASE | re.MULTILINE,
)


def _command(args, cpu, memory, files, stdin=""):
    # Network isolation and read-only system mounts are enforced by go-judge
    # on Linux, not flags in the REST protocol.
    return {
        "args": args,
        "env": ["PATH=/usr/bin:/bin", "LANG=C.UTF-8", "HOME=/w", "TMPDIR=/tmp"],
        "files": [
            {"content": stdin},
            {"name": "stdout", "max": _OUTPUT},
            {"name": "stderr", "max": _OUTPUT},
        ],
        "copyIn": files,
        "cpuLimit": cpu * _NS,
        "clockLimit": (2 * cpu + 2) * _NS,
        "memoryLimit": memory * _MIB,
        "stackLimit": 64 * _MIB,
        "procLimit": 64,
    }


def _inspect(row):
    status = row.get("status")
    if not isinstance(status, str) or status not in _VERDICTS:
        raise GoJudgeError(_UNAVAILABLE)
    exit_code = row.get("exitStatus")
    durations = (row.get("time"), row.get("runTime", 0))
    if type(exit_code) is not int or any(
        type(ns) is not int or not 0 <= ns < 2**63 for ns in durations
    ):
        raise GoJudgeError(_INVALID)
    if status == "Accepted" and (exit_code or row.get("error")):
        raise GoJudgeError(_INVALID)
    if status == "Nonzero Exit Status" and exit_code in (0, 126, 127):
        raise GoJudgeError(_UNAVAILABLE)
    errors = row.get("fileError", [])
    if not isinstance(errors, list) or any(
        status != "Output Limit Exceeded"
        or not isinstance(error, dict)
        or error.get("type") != "CollectSizeExceeded"
        for error in errors
    ):
        raise GoJudgeError(_UNAVAILABLE)
    files = row.get("files", {})
    if not isinstance(files, dict) or (status == "Accepted" and "stdout" not in files):
        raise GoJudgeError(_INVALID)
    stdout, stderr = files.get("stdout", ""), files.get("stderr", "")
    if not isinstance(stdout, str) or not isinstance(stderr, str):
        raise GoJudgeError(_INVALID)
    if status == "Accepted" and (len(stdout) > _OUTPUT or len(stderr) > _OUTPUT):
        raise GoJudgeError(_INVALID)
    if status == "Nonzero Exit Status" and _TOOL_ERROR.search(stderr[:8192] + "\n" + stdout[:8192]):
        raise GoJudgeError(_UNAVAILABLE)
    return stdout[:_OUTPUT], stderr[:_OUTPUT]


def _case_result(case, compare, verdict, error, actual="", ns=0):
    expected = case["output"] if compare else ""
    if compare and verdict == "AC" and actual.split() != expected.split():
        verdict, error = "WA", "输出与预期不符"
    return {
        "verdict": verdict,
        "error": error,
        "actual": actual,
        "ms": round(ns / 1_000_000, 3),
        "ok": verdict == "AC",
        "input": case["input"],
        "expected": expected,
    }


class GoJudge(JudgeClient):
    service = "go-judge"
    error = GoJudgeError
    auth_header = "Authorization"
    auth_prefix = "Bearer "
    max_response = _MIB

    def languages(self) -> list[dict]:
        with self._client() as client:
            version = self._request(client, "GET", "/version", 5)
        if (
            not isinstance(version, dict)
            or version.get("os") != "linux"
            or not version.get("buildVersion")
        ):
            raise GoJudgeError(_UNAVAILABLE)
        return [
            {"id": key, "name": name, "version": version}
            for key, (name, version) in _LANGUAGES.items()
        ]

    def _run(self, client, command):
        rows = self._request(
            client, "POST", "/run", command["clockLimit"] / _NS + 8, json={"cmd": [command]}
        )
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise GoJudgeError(_INVALID)
        return rows[0]

    def judge(self, code: str, tests: list[dict], language: str, *, compare: bool = True) -> dict:
        """Compile once, run each case in a fresh sandbox, then release the cached artifact."""
        validate(code, tests, language, compare)
        results = []
        diagnostics = ""
        file_id = None
        with _LOCK, self._client() as client:
            try:
                if language in _COMPILE:
                    source, target, compiler = _COMPILE[language]
                    command = _command(compiler, 12, 512, {source: {"content": code}})
                    # Optional output lets compiler syntax errors reach the caller as CE.
                    command.update(copyOutCached=[target + "?"], copyOutMax=16 * _MIB)
                    compiled = self._run(client, command)
                    ids = compiled.get("fileIds", {})
                    if not isinstance(ids, dict):
                        raise GoJudgeError(_INVALID)
                    if target in ids:
                        value = ids[target]
                        if not isinstance(value, str) or not re.fullmatch(
                            r"[A-Za-z0-9_-]{1,128}", value
                        ):
                            raise GoJudgeError(_INVALID)
                        file_id = value
                    stdout, stderr = _inspect(compiled)
                    if compiled["status"] != "Accepted":
                        diagnostics = (stderr or stdout).strip()[:8192]
                        if compiled["status"] == "Nonzero Exit Status" and not diagnostics:
                            raise GoJudgeError(_UNAVAILABLE)
                        diagnostics = diagnostics or _VERDICTS[compiled["status"]][1]
                        results = [_case_result(case, compare, "CE", "编译失败") for case in tests]
                    elif not file_id:
                        raise GoJudgeError(_UNAVAILABLE)
                    files = {target: {"fileId": file_id}}
                else:
                    files = {"main.py": {"content": code}}

                if not results:
                    args, cpu, memory = _RUN[language]
                    used_ns = wall_ns = 0
                    for case in tests:
                        # Only charge the worker's measurements, excluding SSH and queue delays.
                        if used_ns >= _BATCH_NS or wall_ns >= _BATCH_WALL_NS:
                            results.append(
                                _case_result(
                                    case, compare, "SKIP", "整批运行时间已达上限，未执行本例"
                                )
                            )
                            continue
                        row = self._run(client, _command(args, cpu, memory, files, case["input"]))
                        stdout, stderr = _inspect(row)
                        used_ns += row["time"]
                        wall_ns += row.get("runTime", 0)
                        verdict, error = _VERDICTS[row["status"]]
                        if verdict == "RE" and (not compare or len(tests) == 1):
                            error = stderr.strip()[:4096] or error
                        results.append(
                            _case_result(case, compare, verdict, error, stdout, row["time"])
                        )
            finally:
                if file_id:
                    self._request(client, "DELETE", "/file/" + file_id, 5)
        return {
            "available": True,
            "engine": "go-judge",
            "language": language,
            "language_version": _LANGUAGES[language][1],
            "compile_output": diagnostics,
            "results": results,
            "tokens": [],
            "passed": sum(row["ok"] for row in results),
            "total": len(results),
        }
