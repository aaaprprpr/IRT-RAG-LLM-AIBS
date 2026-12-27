"""Protocol fixtures for the private go-judge worker. Never open a network socket."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import threading
import time

import pytest
import requests

from app.gojudge import GoJudge, GoJudgeError


CLIENT = GoJudge("http://127.0.0.1:5050", "private-key")
CASES = [{"input": "private-in", "output": "secret answer"}]
MIB = 1024**2


def result(status="Accepted", stdout="", stderr="", exit_code=0, **fields):
    return [
        {
            "status": status,
            "time": 2_500_000,
            "exitStatus": exit_code,
            "files": {"stdout": stdout, "stderr": stderr},
            **fields,
        }
    ]


@pytest.fixture
def server(monkeypatch):
    requests_seen, responses = [], []

    def send(self, request, **kwargs):
        assert request.headers.get("Authorization") == "Bearer private-key"
        assert request.url.startswith("http://127.0.0.1:5050/")
        assert not kwargs["proxies"] and kwargs["stream"] and all(t > 0 for t in kwargs["timeout"])
        assert "private-key" not in request.url
        command = None
        if request.method == "POST":
            assert request.url.endswith("/run")
            payload = json.loads(request.body)
            (command,) = payload["cmd"]
            assert "secret answer" not in str(payload)
            assert "private-key" not in str(payload)
            assert "copyOutDir" not in command and "src" not in str(command["copyIn"])
            assert command["procLimit"] <= 64
            assert command["clockLimit"] > command["cpuLimit"] >= 10**9
            assert [file["max"] for file in command["files"][1:]] == [65536, 65536]
        requests_seen.append((request.method, request.path_url, command))
        status, data = responses.pop(0)
        response = requests.Response()
        response.status_code = status
        response.raw = BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
        if status == 307:
            response.headers["Location"] = "https://outside.invalid/"
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid")
    monkeypatch.setenv("NO_PROXY", "")
    return requests_seen, responses


def test_linux_version_probe_without_compilations(server):
    calls, replies = server
    replies.extend([(200, {"os": "linux", "buildVersion": "v1.10"}), (200, {"os": "linux"})])
    assert {lang["id"] for lang in CLIENT.languages()} == {"python", "cpp", "c", "java"}
    with pytest.raises(GoJudgeError):
        CLIENT.languages()
    assert calls == [("GET", "/version", None)] * 2


def test_python_multi_case_and_custom_input(server):
    calls, replies = server
    replies.extend(
        [
            (200, result(stdout="  secret\r\nanswer\n")),
            (200, result(stdout="wrong")),
            (200, result(stdout="中文")),
        ]
    )
    report = CLIENT.judge("source", CASES * 2, "python")
    assert (report["engine"], report["passed"], report["total"]) == ("go-judge", 1, 2)
    assert report["language"] == "python" and report["tokens"] == []
    assert [row["verdict"] for row in report["results"]] == ["AC", "WA"]
    assert report["results"][0]["ms"] == 2.5
    custom = CLIENT.judge("source", [{"input": "用户输入"}], "python", compare=False)
    assert custom["results"][0]["actual"] == "中文" and custom["passed"] == 1
    assert len(calls) == 3
    cmd = calls[0][-1]
    assert cmd["copyIn"] == {"main.py": {"content": "source"}}
    assert cmd["args"] == ["/usr/bin/python3", "-I", "-B", "main.py"]
    assert cmd["memoryLimit"] == 256 * MIB
    assert cmd["files"][0] == {"content": "private-in"}
    assert calls[-1][-1]["files"][0] == {"content": "用户输入"}


@pytest.mark.parametrize(
    "language,name,compiler,binary",
    [
        ("c", "main.c", "/usr/bin/gcc", "main"),
        ("cpp", "main.cpp", "/usr/bin/g++", "main"),
        ("java", "Main.java", "/usr/bin/sh", "main.jar"),
    ],
)
def test_compile_once_use_cache_then_delete(server, language, name, compiler, binary):
    calls, replies = server
    replies.extend(
        [
            (200, result(stderr="warnings", fileIds={binary: "CACHE01"})),
            (200, result()),
            (200, result()),
            (200, b""),
        ]
    )
    report = CLIENT.judge("unique-source", CASES * 2, language)
    assert report["total"] == 2 and report["available"] and not report["passed"]
    assert not report["compile_output"]
    assert len(calls) == 4 and calls[-1] == ("DELETE", "/file/CACHE01", None)
    cmd = calls[0][-1]
    assert cmd["copyOutCached"] == [binary + "?"]
    assert cmd["memoryLimit"] == 512 * MIB and cmd["args"][0] == compiler
    assert cmd["copyIn"] == {name: {"content": "unique-source"}}
    assert cmd["files"][0] == {"content": ""} and "unique-source" not in str(cmd["args"])
    for _, _, job in calls[1:3]:
        assert job["copyIn"] == {binary: {"fileId": "CACHE01"}}
        assert job["memoryLimit"] == (384 if language == "java" else 256) * MIB
        if language == "java":
            assert (
                "-d classes Main.java" in cmd["args"][2]
                and "-C classes . > main.jar" in cmd["args"][2]
            )
            assert job["args"][0] == "/usr/bin/java" and job["args"][-3:] == ["-cp", binary, "Main"]
        else:
            assert job["args"] == ["./main"]


def test_compile_error_never_runs_cases(server):
    calls, replies = server
    diagnostic = "main.c:3:10: fatal error: unknown.h: No such file or directory"
    replies.append((200, result("Nonzero Exit Status", stderr=diagnostic, exit_code=1)))
    report = CLIENT.judge("source", CASES * 3, "c")
    assert report["compile_output"] == diagnostic and len(calls) == 1
    assert [row["verdict"] for row in report["results"]] == ["CE"] * 3


@pytest.mark.parametrize(
    "status, verdict",
    [
        ("Nonzero Exit Status", "RE"),
        ("Signalled", "RE"),
        ("Dangerous Syscall", "RE"),
        ("Time Limit Exceeded", "TLE"),
        ("Memory Limit Exceeded", "MLE"),
        ("Output Limit Exceeded", "OLE"),
    ],
)
def test_multi_case_runtime_verdicts_do_not_leak_stderr(server, status, verdict):
    _, replies = server
    errors = [{"type": "CollectSizeExceeded"}] if verdict == "OLE" else []
    replies.extend(
        [(200, result(status, stderr="private-stderr", exit_code=1, fileError=errors))] * 2
    )
    report = CLIENT.judge("source", CASES * 2, "python")
    assert not report["passed"] and report["results"][0]["verdict"] == verdict
    assert "private-stderr" not in str(report)


def test_single_run_shows_error_and_long_suite_stops_at_cpu_budget(server):
    calls, replies = server
    replies.append((200, result("Nonzero Exit Status", stderr="SyntaxError", exit_code=1)))
    report = CLIENT.judge("source", CASES, "python", compare=False)
    assert report["results"][0]["error"] == "SyntaxError"
    replies.extend([(200, result("Time Limit Exceeded", time=3_000_000_000))] * 5)
    report = CLIENT.judge("source", CASES * 32, "python")
    assert [row["verdict"] for row in report["results"]] == ["TLE"] * 5 + ["SKIP"] * 27
    assert report["total"] == 32 and not report["passed"] and len(calls) == 6


def test_sleeping_program_stops_at_wall_budget(server):
    calls, replies = server
    replies.extend([(200, result("Time Limit Exceeded", time=0, runTime=8_000_000_000))] * 4)
    report = CLIENT.judge("source", CASES * 32, "python")
    assert [row["verdict"] for row in report["results"]] == ["TLE"] * 4 + ["SKIP"] * 28
    assert len(calls) == 4


@pytest.mark.parametrize(
    "failure",
    [
        (503, b"secret answer"),
        (401, b"private-key"),
        (307, b"private-in"),
        (200, result("Internal Error")),
        (200, result("File Error")),
        (200, result("Unknown")),
        (200, result(exit_code=1)),
        (200, result(time=-1)),
        (200, result(stdout=123)),
        (200, result(fileError=[{"type": "CopyInOpenFile"}])),
        (200, b"{}"),
        (200, b"not json"),
        (200, result("Nonzero Exit Status", exit_code=127)),
        (200, b"." * (MIB + 1)),
    ],
    ids=lambda failure: str(failure[0]),
)
def test_failure_discards_partial_results_and_cleans_up(server, failure):
    calls, replies = server
    replies.extend(
        [(200, result(fileIds={"main": "CACHE02"})), (200, result()), failure, (200, b"")]
    )
    with pytest.raises(GoJudgeError) as error:
        CLIENT.judge("source", CASES * 2, "cpp")
    assert calls[-1] == ("DELETE", "/file/CACHE02", None)
    assert not replies and "private" not in str(error.value) and "secret" not in str(error.value)


@pytest.mark.parametrize(
    "compile_response",
    [
        result(),
        result(fileIds={"main.jar": "../path"}),
        result(
            "Nonzero Exit Status", stderr="/usr/bin/sh: 1: /usr/bin/javac: not found", exit_code=1
        ),
        result(
            "Nonzero Exit Status", stderr="Error occurred during initialization of VM", exit_code=1
        ),
    ],
)
def test_missing_toolchain_is_not_a_student_error(server, compile_response):
    calls, replies = server
    replies.append((200, compile_response))
    with pytest.raises(GoJudgeError):
        CLIENT.judge("source", CASES, "java")
    assert len(calls) == 1


def test_concurrent_submissions_do_not_interleave(server, monkeypatch):
    active = 0
    peak = 0
    mutex = threading.Lock()

    def process(client, command):
        nonlocal active, peak
        with mutex:
            active += 1
            peak = max(active, peak)
        time.sleep(0.005)
        with mutex:
            active -= 1
        return result(stdout=command["files"][0]["content"])[0]

    monkeypatch.setattr(CLIENT, "_run", process)

    def submit(i):
        return CLIENT.judge("source", [{"input": str(i), "output": str(i)}], "python")

    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(submit, range(8)))
    assert all(report["passed"] for report in reports) and peak == 1
