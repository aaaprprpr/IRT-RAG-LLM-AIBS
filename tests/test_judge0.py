"""Exercise the CE HTTP contract without a real worker, school data or external requests."""

import base64
from io import BytesIO
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from app import judge0
from app.judge0 import Judge0, Judge0Error


LANGUAGES = [
    {"name": "Python (2.7.17)", "id": 20},
    {"name": "Python (3.9.1)", "id": 11},
    {"name": "Python (3.12.0)", "id": 12},
    {"name": "C (GCC 13.1.0)", "id": 31},
    {"name": "C (GCC 9.2.0)", "id": 36},
    {"name": "C++ (GCC 10.0)", "id": 46},
    {"name": "Java (OpenJDK 17.0.1)", "id": 51},
    {"name": "JavaScript (Node.js 20)", "id": 99},
]
CASES = [{"input": "hidden-input", "output": "hidden-answer"}]
CLIENT = Judge0("http://127.0.0.1:2358/private/", "private-key")


def encoded(value):
    return base64.encodebytes(value.encode()).decode("ascii")


def result(token="case-1", status=3, **fields):
    return {
        "token": token,
        "language_id": 12,
        "status_id": status,
        "stdout": None,
        "time": "0.015",
        "exit_code": 0,
        **fields,
    }


@pytest.fixture
def server(monkeypatch):
    state = SimpleNamespace(calls=[], responses=[])

    def respond(self, request, **options):
        assert request.headers["X-Auth-Token"] == "private-key"
        assert request.url.startswith("http://127.0.0.1:2358/private/")
        assert "private-key" not in request.url and not options["proxies"]
        assert options["stream"] and all(t > 0 for t in options["timeout"])
        state.calls.append(request)
        status, data = state.responses.pop(0)
        response = requests.Response()
        response.status_code = status
        response.raw = BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
        response.url = request.url
        if status == 307:
            response.headers["Location"] = "https://outside.invalid/"
        return response

    # Keep requests' normal URL preparation, hooks and response streaming.
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", respond)
    monkeypatch.setattr(judge0, "time", SimpleNamespace(monotonic=lambda: 0, sleep=lambda _: None))
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid")
    monkeypatch.setenv("NO_PROXY", "")
    return state


def enqueue(server, *rows):
    server.responses.extend(
        [
            (200, LANGUAGES),
            (201, [{"token": row["token"]} for row in rows]),
            (200, {"submissions": list(rows)}),
        ]
    )


def test_active_languages_only(server):
    server.responses = [(200, LANGUAGES), (200, LANGUAGES[:1]), (200, LANGUAGES[:1])]
    assert CLIENT.languages() == [
        {"id": "python", "name": "Python", "version": "3.12.0"},
        {"id": "java", "name": "Java", "version": "OpenJDK 17.0.1"},
        {"id": "c", "name": "C", "version": "GCC 13.1.0"},
        {"id": "cpp", "name": "C++", "version": "GCC 10.0"},
    ]
    assert CLIENT.languages() == []
    with pytest.raises(Judge0Error):
        CLIENT.judge("source", CASES, "python")
    assert all(request.url.endswith("/languages") for request in server.calls)


@pytest.mark.parametrize(
    "language, language_id", [("c", 31), ("cpp", 46), ("java", 51), ("python", 12)]
)
def test_run_has_limits_and_no_reference_answer(server, language, language_id):
    enqueue(server, result(language_id=language_id, stdout=encoded("结果\n" * 30)))
    report = CLIENT.judge("source中文", CASES, language, compare=False)
    assert report["engine"] == "judge0" and report["language"] == language
    assert report["results"][0] == {
        "actual": "结果\n" * 30,
        "expected": "",
        "input": "hidden-input",
        "ok": True,
        "verdict": "AC",
        "error": "",
        "ms": 15,
    }
    post, poll = server.calls[1:]
    assert post.method == "POST" and post.url.endswith("/submissions/batch?base64_encoded=true")
    (job,) = json.loads(post.body)["submissions"]
    assert "expected_output" not in job and job["language_id"] == language_id
    assert base64.b64decode(job["source_code"]).decode() == "source中文"
    assert base64.b64decode(job["stdin"]) == b"hidden-input"
    assert job["enable_network"] is False and job["max_file_size"] == 64
    assert 0 < job["cpu_time_limit"] < job["wall_time_limit"] <= 20
    assert 0 < job["memory_limit"] <= 512000
    assert poll.method == "GET" and poll.headers["tokens"] == "case-1"
    assert "case-1" not in poll.url
    params = parse_qs(urlsplit(poll.url).query)
    assert params["base64_encoded"] == ["true"]
    assert "status_id" in params["fields"][0] and "expected_output" not in params["fields"][0]


def test_batch_order_partial_poll_and_authoritative_verdict(server):
    cases = [{"input": str(i), "output": "1  2"} for i in range(32)]
    server.responses.append((200, LANGUAGES))
    for offset in range(0, 32, 8):
        tokens = [f"case-{i}" for i in range(offset, offset + 8)]
        rows = [result(t, 4, stdout=encoded("1 2")) for t in tokens]
        rows[0] = result(tokens[0], 1)
        rows[-1] = result(tokens[-1], 2)
        server.responses.extend(
            [
                (201, [{"token": t} for t in tokens]),
                (200, {"submissions": rows[::-1]}),
                (200, {"submissions": [result(tokens[-1]), result(tokens[0])]}),
            ]
        )
    report = CLIENT.judge("source", cases, "python")
    assert report["available"] and report["total"] == 32 and report["passed"] == 8
    assert report["tokens"] == [f"case-{i}" for i in range(32)]
    assert report["language_version"] == "3.12.0"
    assert [r["input"] for r in report["results"]] == [str(i) for i in range(32)]
    assert [r["verdict"] for r in report["results"]] == (["AC"] + ["WA"] * 6 + ["AC"]) * 4
    assert len(server.calls) == 13
    for post in server.calls[1::3]:
        jobs = json.loads(post.body)["submissions"]
        assert all(base64.b64decode(j["expected_output"]) == b"1  2" for j in jobs)


@pytest.mark.parametrize(
    "status,verdict",
    [(5, "TLE"), (6, "CE"), (7, "RE"), (8, "OLE"), (9, "RE"), (10, "RE"), (11, "RE"), (12, "RE")],
)
def test_verdicts_and_diagnostics(server, status, verdict):
    diagnostics = "main.c:1: error: expected ';'" if status == 6 else ""
    enqueue(
        server,
        result(
            status=status,
            language_id=31,
            compile_output=encoded(diagnostics),
            time=None if status == 6 else "0.1",
            stderr=encoded("private-stderr"),
        ),
    )
    report = CLIENT.judge("source", CASES, "c")
    assert report["compile_output"] == diagnostics and not report["passed"]
    row = report["results"][0]
    assert row["verdict"] == verdict and row["error"]
    assert "private-stderr" not in str(report)


@pytest.mark.parametrize(
    "updates",
    [
        {"status_id": 13},
        {"status_id": 14},
        {"status_id": 42},
        {"status_id": True},
        {
            "status_id": 6,
            "compile_output": encoded("compile.sh: line 1: /bin/gcc: No such file or directory"),
        },
        {"status_id": 6, "compile_output": None},
        {"status_id": 11, "exit_code": 127},
        {"status_id": 11, "stderr": encoded("run.sh: line 1: java: command not found")},
        {"language_id": 100},
        {"time": "NaN"},
        {"time": -1},
        {"stdout": "!"},
        {"token": "other"},
    ],
)
def test_incomplete_or_broken_results_do_not_produce_a_grade(server, updates):
    enqueue(server, result())
    server.responses[-1][1]["submissions"][0].update(updates)
    with pytest.raises(Judge0Error):
        CLIENT.judge("source", CASES, "python")


@pytest.mark.parametrize("status", [307, 401, 422, 429, 500, 503])
def test_remote_errors_do_not_leak_or_retry(server, status):
    server.responses = [
        (200, LANGUAGES),
        (status, {"error": "private-key hidden-input hidden-answer"}),
    ]
    with pytest.raises(Judge0Error) as error:
        CLIENT.judge("source", CASES, "python")
    assert str(status) in str(error.value)
    assert "private-key" not in str(error.value) and "hidden" not in str(error.value)
    assert len(server.calls) == 2


@pytest.mark.parametrize(
    "second", [{"language_id": ["invalid"]}, {"token": "case-1"}, {"token": "a,b"}]
)
def test_partial_creation_and_duplicates_are_rejected(server, second):
    server.responses = [(200, LANGUAGES), (201, [{"token": "case-1"}, second])]
    with pytest.raises(Judge0Error):
        CLIENT.judge("source", CASES * 2, "python")
    assert len(server.calls) == 2


def test_no_score_after_poll_timeout(server, monkeypatch):
    enqueue(server, result(status=2))
    monkeypatch.setattr(judge0.time, "monotonic", lambda: 1000 if len(server.calls) == 3 else 0)
    with pytest.raises(Judge0Error, match="超时"):
        CLIENT.judge("source", CASES, "python")


def test_response_and_connection_limits(server, monkeypatch):
    monkeypatch.setattr(CLIENT, "max_response", 32)
    server.responses = [(200, b"x" * 33), (200, b"{")]
    with pytest.raises(Judge0Error, match="过大"):
        CLIENT.languages()
    with pytest.raises(Judge0Error):
        CLIENT.languages()

    def unavailable(*args, **kwargs):
        raise requests.ConnectionError("private-key")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", unavailable)
    with pytest.raises(Judge0Error) as error:
        CLIENT.languages()
    assert "private-key" not in str(error.value)


def test_bad_local_inputs_do_not_reach_worker(server):
    for code, cases, lang in [
        ("", CASES, "python"),
        ("s", CASES * 33, "c"),
        ("s", CASES, "bash"),
        ("s", [{}], "cpp"),
    ]:
        with pytest.raises(ValueError):
            CLIENT.judge(code, cases, lang)
    for url in ["file:///foo", "http://user:pass@host", "http://host/?key=secret"]:
        with pytest.raises(Judge0Error):
            Judge0(url)
    assert not server.calls
