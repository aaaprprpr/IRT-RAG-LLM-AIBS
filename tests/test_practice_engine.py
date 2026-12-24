"""Exercise the practice API, engine selection and SQLite together, entirely offline."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest
import requests

from app import gojudge, judge, library, main, oj


URL = "/api/oj/items/REVERSE"
STUDENT = "student-1"
PUBLIC = {"input": "abc", "output": "cba"}
HIDDEN = [{"input": v, "output": v[::-1]} for v in ("private-a", "private-b", "private-c")]
LANGUAGES = [
    {"id": "python", "name": "Python", "version": "3.10"},
    {"id": "java", "name": "Java", "version": "OpenJDK 17"},
    {"id": "c", "name": "C", "version": "GCC 11"},
    {"id": "cpp", "name": "C++", "version": "GCC 12"},
]
CE = "Main.java:3: error: ';' expected"


def ok(response):
    assert response.status_code == 200, response.text[:500]
    return response.json()


def history(client):
    return ok(client.get(URL + "/submissions", params={"student": STUDENT}))


def attempt(version, language, key="request-1"):
    return dict(
        student=STUDENT, version=version, request_id=key, code="student source", language=language
    )


def report(language, cases, verdict="AC"):
    # Deliberately include worker-only fields. Only the aggregate and CE diagnostics
    # should survive the submission boundary, even if a program echoes its input.
    results = [
        dict(
            ok=verdict == "AC",
            verdict=verdict,
            ms=1,
            actual=case["output"] if verdict == "AC" else case["input"],
            expected=case["output"],
            error="编译失败" if verdict == "CE" else "worker details",
        )
        for case in cases
    ]
    return dict(
        available=True,
        language=language,
        language_version=next(row["version"] for row in LANGUAGES if row["id"] == language),
        engine="go-judge",
        compile_output=CE if verdict == "CE" else "worker warning",
        results=results,
        passed=sum(row["ok"] for row in results),
        total=len(results),
        tokens=["worker-token"],
    )


@pytest.fixture
def data_dir():
    with TemporaryDirectory(prefix="practice-engine-") as folder:
        yield Path(folder)


@pytest.fixture
def worker(monkeypatch, data_dir):
    # Use the real app lifespan, Library, OnlineJudge and PracticeEngine. Replace
    # the large school corpus with two items and stop at the remote client boundary.
    monkeypatch.setenv("BANK_DATA", str(data_dir))
    for name in ("JUDGE0_URL", "JUDGE0_TOKEN", "GO_JUDGE_TOKEN", "BANK_JUDGE_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GO_JUDGE_URL", "https://worker.invalid")
    items = library.parse_items(
        [
            dict(id="REVERSE", title="反转字符串", statement="将输入的一行字符串逆序输出。"),
            dict(id="ADD", title="加法", statement="一加一等于几？", kind="calculation"),
        ]
    )
    items["REVERSE"]["tests"] = [PUBLIC]
    monkeypatch.setattr(
        library, "school_items", lambda _: [dict(item, source="school") for item in items.values()]
    )
    monkeypatch.setattr(library, "school_coverage", lambda *_: {})
    monkeypatch.setattr(oj, "SUITES", {"REVERSE": HIDDEN, "ADD": [{"input": "", "output": "2"}]})
    monkeypatch.setattr(judge, "status", lambda: {"available": True})
    monkeypatch.setattr(judge, "judge", Mock(side_effect=AssertionError("unexpected local run")))
    monkeypatch.setattr(
        requests.Session, "send", Mock(side_effect=AssertionError("unexpected external request"))
    )
    remote = Mock(spec=gojudge.GoJudge)
    remote.languages.return_value = LANGUAGES
    monkeypatch.setattr(gojudge, "GoJudge", Mock(return_value=remote))
    return remote


def test_multilingual_run_submission_retry_and_persistent_history(worker, data_dir):
    with TestClient(main.app) as client:
        assert main.library.db == data_dir / "bank.sqlite3"
        task = ok(client.get(URL))
        assert task["judge_engine"] == "go-judge" and task["languages"] == LANGUAGES
        assert task["samples"] == [PUBLIC] and task["gradable"]
        version = task["version"]
        run = dict(version=version, language="java", code="bad java", sample=0, input="abc")
        worker.judge.return_value = report("java", [PUBLIC], "CE")
        result = ok(client.post(URL + "/run", json=run))
        assert result["verdict"] == "CE" and result["error"] == CE
        worker.judge.assert_called_once_with("bad java", [PUBLIC], "java", compare=True)
        worker.judge.return_value = report("c", [PUBLIC])
        custom = dict(version=version, language="c", code="custom", input="abc")
        result = ok(client.post(URL + "/run", json=custom))
        assert result["verdict"] == "OK" and "expected" not in result
        worker.judge.assert_called_with(
            "custom", [{"input": "abc", "output": ""}], "c", compare=False
        )
        assert not history(client) and not main.library.snapshot.answers

        suite = [PUBLIC, *HIDDEN]
        payload = attempt(version, "java")
        worker.judge.return_value = report("java", suite, "CE")
        first = ok(client.post(URL + "/submit", json=payload))
        worker.judge.assert_called_with(payload["code"], suite, "java", compare=True)
        assert first["verdict"] == "CE" and first["compile_output"] == CE
        assert first["counted"] and first["language"] == "java"
        assert first["engine"] == "go-judge" and first["language_version"] == "OpenJDK 17"
        worker.judge.reset_mock()
        assert ok(client.post(URL + "/submit", json=payload)) == first
        changed = {**payload, "language": "cpp"}
        assert client.post(URL + "/submit", json=changed).status_code == 409
        worker.judge.assert_not_called()

        worker.judge.return_value = report("cpp", suite)
        second = ok(client.post(URL + "/submit", json=attempt(version, "cpp", "request-2")))
        assert second["verdict"] == "AC" and not second["counted"]
        assert second["language"] == "cpp" and second["language_version"] == "GCC 12"
        assert not second.get("compile_output")

    # Restart to ensure the language and compiler version come from stored attempts.
    worker.languages.return_value = []
    with TestClient(main.app) as client:
        records = history(client)
        assert records == [second, first]
        assert main.library.snapshot.answers == {(STUDENT, "REVERSE"): 0}
        grading = ok(client.get(URL + "/grading"))
        assert (grading["attempts"], grading["students"], grading["solved"]) == (2, 1, 1)
        assert [row["language"] for row in grading["recent"]] == ["cpp", "java"]
        assert all("code" not in row and "compile_output" not in row for row in grading["recent"])
        text = json.dumps([task, records, grading])
        assert all(value not in text for case in HIDDEN for value in case.values())
        assert all(
            key not in text for key in ("worker-token", "worker details", "results", "request_id")
        )


@pytest.mark.parametrize("fault", ["connection", "unavailable", "partial"])
def test_worker_failure_never_scores_or_falls_back_and_retry_can_succeed(worker, fault):
    worker.languages.side_effect = gojudge.GoJudgeError("private diagnostics")
    with TestClient(main.app) as client:
        task = ok(client.get(URL))
        assert task["judge_engine"] == "unavailable" and task["languages"] == []
        assert task["judge_message"] and "private" not in task["judge_message"]
        payload = attempt(task["version"], "python")
        if fault == "connection":
            worker.judge.side_effect = gojudge.GoJudgeError("private diagnostics")
        elif fault == "unavailable":
            worker.judge.return_value = {"available": False}
        else:
            worker.judge.return_value = report("python", [PUBLIC])
        failed = client.post(URL + "/submit", json=payload)
        assert failed.status_code == 503 and "private" not in failed.text
        assert not history(client) and not main.library.snapshot.answers
        with main.library.connection() as db:
            assert db.execute("SELECT COUNT(*) FROM answers").fetchone() == (0,)
            assert db.execute("SELECT COUNT(*) FROM oj_submissions").fetchone() == (0,)
        worker.judge.side_effect = None
        worker.judge.return_value = report("python", [PUBLIC, *HIDDEN])
        retry = ok(client.post(URL + "/submit", json=payload))
        assert retry["counted"] and retry["verdict"] == "AC"


def test_calculation_bypasses_worker_and_rejects_language(worker):
    with TestClient(main.app) as client:
        url = "/api/oj/items/ADD"
        task = ok(client.get(url))
        assert task["languages"] == [] and not task["samples"]
        payload = dict(version=task["version"], student=STUDENT, code="2", request_id="request-1")
        bad = {**payload, "language": "java"}
        assert client.post(url + "/submit", json=bad).status_code == 422
        answer = ok(client.post(url + "/submit", json=payload))
        assert answer["engine"] == "answer" and answer["verdict"] == "AC"
        worker.languages.assert_not_called()
        worker.judge.assert_not_called()


def test_legacy_python_rows_survive_migration_and_wasi_rejects_other_languages(
    worker, monkeypatch, data_dir
):
    monkeypatch.delenv("GO_JUDGE_URL")
    with closing(sqlite3.connect(data_dir / "bank.sqlite3")) as db:
        db.executescript(
            """
            CREATE TABLE oj_submissions (
                id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, student TEXT NOT NULL,
                item_id TEXT NOT NULL, version TEXT NOT NULL, code TEXT NOT NULL,
                verdict TEXT NOT NULL, passed INTEGER NOT NULL, total INTEGER NOT NULL,
                ms REAL NOT NULL, counted INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            INSERT INTO oj_submissions VALUES (
                7,'old-attempt','student-1','REVERSE','v0','print(1)','WA',0,4,1.5,0,'2025-01-01'
            );
            """
        )
    with TestClient(main.app) as client:
        task = ok(client.get(URL))
        assert task["judge_engine"] == "wasi"
        assert [row["id"] for row in task["languages"]] == ["python"]
        (old,) = history(client)
        assert old["id"] == 7 and old["code"] == "print(1)" and old["language"] == "python"
        assert old["engine"] == "wasi" and old["language_version"] == "3.12.0"
        assert not old["compile_output"] and not old["counted"]
        for language in ("java", "c", "cpp", "unknown"):
            payload = attempt(task["version"], language)
            assert client.post(URL + "/submit", json=payload).status_code == 422
        assert history(client) == [old]
        judge.judge.assert_not_called()
        # Older Python clients omit the language altogether.
        judge.judge.side_effect = None
        judge.judge.return_value = report("python", [PUBLIC, *HIDDEN])
        legacy = dict(version=task["version"], student=STUDENT, code="pass", request_id="legacy-1")
        new = ok(client.post(URL + "/submit", json=legacy))
        assert new["language"] == "python" and new["language_version"] == "3.12.0"
        assert new["engine"] == "wasi" and history(client) == [new, old]
        worker.judge.assert_not_called()
