"""Exercise the single-machine OJ through HTTP, using one disposable school database."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event

from fastapi.testclient import TestClient
import pytest

from app import judge, main, model, oj
from app.library import SCHOOL


pytestmark = pytest.mark.skipif(
    not (SCHOOL / "cleaned_problems").is_dir(), reason="需要项目内的 data/skill_map"
)
ROOT = "/api/oj/items/"
ECHO = "s=input()\nprint(s[::-1])"
PRIVATE = [
    {"input": value, "output": value[::-1]}
    for value in ("private_orchid", "private_peony", "private_lotus")
]
PROGRAM = {
    "title": "字符串反转",
    "statement": "把输入的一行字符串逆序输出。\n### 输入 #1\n~~~\nabc\n~~~\n### 输出 #1\n~~~\ncba\n~~~",
}


def ok(response):
    assert response.status_code == 200, response.text[:500]
    return response.json()


@pytest.fixture(scope="module")
def client():
    with TemporaryDirectory(prefix="bank-oj-tests-") as folder, pytest.MonkeyPatch.context() as mp:
        mp.setenv("BANK_DATA", folder)
        mp.setattr(model, "complete", lambda *a, **kw: pytest.fail("测试禁止请求真实模型"))
        mp.setattr(model, "status", lambda: {"available": False})
        with TestClient(main.app) as http:
            assert main.library.db.resolve() == (Path(folder) / "bank.sqlite3").resolve()
            assert main.environment["available"], "请先运行 python -m app.judge_setup"
            # Each test owns different questions and student IDs. Their order is immaterial.
            exercises = [
                {**PROGRAM, "id": "OJ-PRIVATE"},
                {**PROGRAM, "id": "OJ-RACE"},
                {
                    "id": "OJ-CALC",
                    "kind": "calculation",
                    "title": "计算题",
                    "statement": "求 9999 的平方。",
                },
            ]
            ok(http.post("/api/items", json={"text": json.dumps(exercises)}))
            yield http


def observation(client, student, key):
    matrix = ok(client.get("/api/matrix?source=observed&columns=40&limit=100"))["matrix"]
    for row in matrix["rows"]:
        if row["student"] == student:
            return dict(zip(matrix["items"], row["answers"], strict=True)).get(key)
    return None


def history(client, url, student):
    return ok(client.get(url + "/submissions", params={"student": student}))


def attempt(version, student, code, suffix="1"):
    return dict(
        version=version, student=student, code=code, request_id=f"submission-{student}-{suffix}"
    )


def test_builtin_public_runs_concurrent_retries_and_first_mark(client):
    key, student = "P1048", "herbs"
    url = ROOT + key
    filtered = ok(client.get("/api/items?gradable=true&source=school&limit=100"))
    assert key in {row["id"] for row in filtered["rows"]}
    assert all(row["gradable"] for row in filtered["rows"])
    task = ok(client.get(url))
    assert task["gradable"] and "code" not in task and "tests" not in task
    version = task["version"]
    sample = task["samples"][0]
    assert sample["output"].strip() == "3"
    run = dict(version=version, sample=0, input=sample["input"], code="print(3)")
    result = ok(client.post(url + "/run", json=run))
    assert result["verdict"] == "AC" and result["expected"] == sample["output"]
    assert client.post(url + "/run", json={**run, "input": "1 1"}).status_code == 422
    custom = dict(version=version, input="hello", code=ECHO)
    result = ok(client.post(url + "/run", json=custom))
    assert result["verdict"] == "OK" and result["actual"].strip() == "olleh"
    assert "expected" not in result
    assert ok(client.get(url + "/grading"))["attempts"] == 0
    assert observation(client, student, key) is None

    # A program that merely reproduces the sample must fail against unseen cases.
    payload = attempt(version, student, run["code"])
    gate = Barrier(2)

    def submit():
        gate.wait(timeout=10)
        return ok(client.post(url + "/submit", json=payload))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, retry = [f.result() for f in (pool.submit(submit), pool.submit(submit))]
    assert first == retry and first["verdict"] == "WA" and first["counted"]
    assert first["passed"] < first["total"] and "request_id" not in first
    assert history(client, url, student) == [first]
    assert observation(client, student, key) == 0
    assert client.post(url + "/submit", json={**payload, "code": "print(1)"}).status_code == 409

    solution = """t,m=map(int,input().split())
best=[0]*(t+1)
for _ in range(m):
    cost,value=map(int,input().split())
    for i in range(t,cost-1,-1):
        best[i]=max(best[i],best[i-cost]+value)
print(best[t])"""
    second = ok(client.post(url + "/submit", json=attempt(version, student, solution, "2")))
    assert second["verdict"] == "AC" and second["passed"] == second["total"]
    assert not second["counted"] and observation(client, student, key) == 0
    assert history(client, url, student) == [second, first]
    assert history(client, url, "other") == []
    summary = ok(client.get(url + "/grading"))
    assert (summary["attempts"], summary["students"], summary["solved"]) == (2, 1, 1)
    assert all("code" not in row for row in summary["recent"])


def test_broken_markdown_fence_never_treats_the_next_heading_as_output(client):
    # School P2395 has an unterminated first output block, followed by valid pairs.
    samples = ok(client.get(ROOT + "P2395"))["samples"]
    assert samples and all("## 输入输出样例" not in case["output"] for case in samples)


def test_review_then_publish_private_tests_and_lock_after_submission(client, monkeypatch):
    key, student = "OJ-PRIVATE", "reverse"
    url = ROOT + key
    task = ok(client.get(url))
    assert not task["gradable"] and task["samples"] == [{"input": "abc", "output": "cba"}]
    assert not ok(client.get(f"/api/items?gradable=true&q={key}"))["total"]
    draft = attempt(task["version"], student, ECHO)
    assert client.post(url + "/submit", json=draft).status_code == 422
    assert history(client, url, student) == []
    assert observation(client, student, key) is None
    monkeypatch.setattr(oj, "generate_cases", lambda item: PRIVATE)
    suggested = ok(client.post(url + "/generate", json={"version": task["version"]}))
    assert suggested["tests"] == PRIVATE
    assert not ok(client.get(url))["gradable"]

    payload = {**suggested, "version": task["version"]}
    duplicate = [*PRIVATE, {"input": " abc\n", "output": "cba"}]
    assert client.post(url + "/grading", json={**payload, "tests": duplicate}).status_code == 422
    published = ok(client.post(url + "/grading", json=payload))
    assert published["version"] != task["version"]
    assert client.post(url + "/grading", json=payload).status_code == 409
    assert client.post(url + "/submit", json=draft).status_code == 409
    assert ok(client.get(f"/api/items?gradable=true&q={key}"))["total"] == 1
    fresh = ok(client.get(url))
    assert fresh["gradable"] and fresh["samples"] == task["samples"]
    forged = {**draft, "version": fresh["version"], "tests": []}
    assert client.post(url + "/submit", json=forged).status_code == 422

    # A runtime error containing private input must not be copied into a result or history.
    crash = attempt(fresh["version"], student, "raise RuntimeError(input())")
    result = ok(client.post(url + "/submit", json=crash))
    assert result["verdict"] == "RE"
    # Passing only the private suite cannot erase a failure on a public example.
    ignores_example = "s=input()\nprint('wrong' if s=='abc' else s[::-1])"
    retry = attempt(fresh["version"], student, ignores_example, "2")
    wrong = ok(client.post(url + "/submit", json=retry))
    assert wrong["verdict"] == "WA" and wrong["passed"] == len(PRIVATE) < wrong["total"]
    for data in (
        published,
        fresh,
        result,
        history(client, url, student),
        ok(client.get(url + "/grading")),
    ):
        text = json.dumps(data)
        assert all(value not in text for case in PRIVATE for value in case.values())
    assert (
        client.post(url + "/grading", json={**payload, "version": fresh["version"]}).status_code
        == 422
    )
    assert client.delete("/api/items/" + key, headers={"X-Bank-Request": "1"}).status_code == 422


def test_calculation_answer_and_explicit_teacher_correction(client):
    key, student = "OJ-CALC", "arithmetic"
    url = ROOT + key
    before = ok(client.get(url))
    assert not before["gradable"] and not before["samples"]
    answer = str(9999**2)
    payload = dict(version=before["version"], tests=[dict(input="", output=answer)])
    for invalid in ("a\0b", "测" * 22000):
        bad = {**payload, "tests": [dict(input="", output=invalid)]}
        assert client.post(url + "/grading", json=bad).status_code == 422
    ok(client.post(url + "/grading", json=payload))
    task = ok(client.get(url))
    assert task["gradable"] and not task["samples"] and answer not in json.dumps(task)
    run = dict(version=task["version"], input="", code="pass")
    assert client.post(url + "/run", json=run).status_code == 422
    first = ok(client.post(url + "/submit", json=attempt(task["version"], student, answer)))
    assert first["verdict"] == "AC" and first["counted"] and observation(client, student, key) == 1
    wrong = attempt(task["version"], student, "123", "2")
    second = ok(client.post(url + "/submit", json=wrong))
    assert (
        second["verdict"] == "WA"
        and not second["counted"]
        and observation(client, student, key) == 1
    )
    csv = {"text": f"student,item_id,correct\n{student},{key},0"}
    assert client.post("/api/responses", json=csv).status_code == 422
    ok(client.post("/api/responses", json={**csv, "replace": True}))
    assert observation(client, student, key) == 0
    assert not any(row["counted"] for row in history(client, url, student))


def test_judge_failure_does_not_count_and_imported_marks_are_protected(client, monkeypatch):
    key, student = "P1009", "imported"
    url = ROOT + key
    version = ok(client.get(url))["version"]
    payload = attempt(version, student, "print(-1)")
    with monkeypatch.context() as mp:
        mp.setattr(judge, "judge", lambda *_: {"available": False, "results": [], "passed": 0})
        assert client.post(url + "/submit", json=payload).status_code == 503
    assert not history(client, url, student)
    assert observation(client, student, key) is None
    ok(client.post("/api/responses", json={"text": f"student,item_id,correct\n{student},{key},1"}))
    retry = ok(client.post(url + "/submit", json=payload))
    assert retry["verdict"] == "WA" and not retry["counted"]
    assert observation(client, student, key) == 1


def test_republication_while_judging_invalidates_inflight_submission(client, monkeypatch):
    key, student = "OJ-RACE", "concurrent"
    url = ROOT + key
    version = ok(client.get(url))["version"]
    suite = ok(client.post(url + "/grading", json=dict(version=version, tests=PRIVATE)))
    entered, release = Event(), Event()
    real = judge.judge

    def paused(*args, **kwargs):
        entered.set()
        assert release.wait(15)
        return real(*args, **kwargs)

    monkeypatch.setattr(judge, "judge", paused)
    pending = attempt(suite["version"], student, ECHO)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, url + "/submit", json=pending)
        try:
            assert entered.wait(10)
            changed = PRIVATE + [dict(input="extra", output="artxe")]
            ok(client.post(url + "/grading", json=dict(version=suite["version"], tests=changed)))
        finally:
            release.set()
        assert future.result().status_code == 409
    assert not history(client, url, student)
    assert observation(client, student, key) is None
