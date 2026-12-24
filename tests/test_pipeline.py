"""Reproducible pipeline checks. Only model responses are fixtures. No teacher data is written."""

from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time

from fastapi.testclient import TestClient
import pytest

from app import main, model
from app.synthesis import candidate, recommend, verify_change

PROGRAM = {
    "title": "奇数之和",
    "statement": "读取两个整数，只求其中奇数的和。若没有奇数，输出 0。",
    "input_format": "两个整数，用空格分隔",
    "output_format": "一个整数",
    "constraints": "介于 0 和 10 之间",
    "change": "增加奇偶约束",
    "solution": "按奇偶过滤后求和",
    "pitfall": "没有奇数时输出零",
    "code": "print(sum(i for i in map(int,input().split()) if i%2))",
    "tests": [
        {"input": "1 3", "output": "4"},
        {"input": "2 4", "output": "0"},
        {"input": "2 3", "output": "3"},
    ],
}
CONFIG = {
    "target": 1.0,
    "item_id": "P1425",
    "samples": 1,
    "rounds": 2,
    "compare": True,
    "tolerance": 0.01,
}


def test_structured_inputs():
    q = {"statement": "原题", "skills": ["模拟"]}
    p = candidate(PROGRAM, q, "program")
    assert "## 数据范围" in p["statement"] and len(p["tests"]) == 3
    calc = {**PROGRAM, "answer": "4", "input": "1 3"}
    x = candidate(calc, q, "calculation")
    assert x["tests"][0]["input"] in x["statement"]
    for bad in [dict(input=""), dict(code="print(4)"), dict(answer="三")]:
        with pytest.raises(ValueError):
            candidate({**calc, **bad}, q, "calculation")
    assert recommend(0.35) != recommend(0.35, recommend(0.35))
    assert recommend(1, None, ["scale"]) == dict(scale=3, boundary=0, state=0, constraint=0)


def fake(prompt, schema, *, solver=False, audit, **kw):
    audit.append({"request": prompt})
    if solver:
        assert "按奇偶过滤后求和" not in prompt and "tests" not in prompt
        return {"code": PROGRAM["code"]}
    if "ok" in schema["properties"]:
        return {"reason": "条件变化", "ok": True}
    return PROGRAM.copy()


def wait(c, path):
    until = time.monotonic() + 45
    while time.monotonic() < until:
        r = c.get(path).json()
        if r["status"] not in {"queued", "running", "cancelling"}:
            return r
        time.sleep(0.08)
    pytest.fail("任务未在规定时间内完成")


def test_full_workflow(monkeypatch):
    gate, entered = threading.Event(), threading.Event()

    def paused(*a, **kw):
        entered.set()
        assert gate.wait(15)
        return fake(*a, **kw)

    monkeypatch.setattr(model, "complete", paused)
    monkeypatch.setattr(model, "status", lambda: dict(available=True, model="test", solver="test"))
    with TemporaryDirectory() as folder:
        monkeypatch.setenv("BANK_DATA", folder)
        with TestClient(main.app) as c:
            assert main.library.db.parent == Path(folder)

            def post(path, data):
                res = c.post(path, json=data)
                assert res.status_code == 200, res.text[:200]
                return res.json()

            rid = post("/api/runs", CONFIG)["id"]
            assert entered.wait(10)
            try:
                assert post("/api/runs", CONFIG)["id"] == rid
                queued = post("/api/runs", {**CONFIG, "compare": False})
                post("/api/runs/" + queued["id"] + "/cancel", {})
            finally:
                gate.set()
            path = "/api/runs/" + rid
            run = wait(c, path)
            assert run["status"] == "done" and run["valid"] == 6
            assert wait(c, "/api/runs/" + queued["id"])["status"] == "cancelled"
            assert len(run["metrics"]) == 3
            assert all(
                m["success"] == 1 and m["code_rate"] == 1 and m["rating"] is None
                for m in run["metrics"]
            )
            export = c.get(path + "/export").json()
            for a, b in zip(export["results"][::2], export["results"][1::2]):
                assert a["diff"] != b["diff"]
                assert a["mode"] == b["mode"] and a["round"] == 1 and b["round"] == 2
                prompt = a["audit"][0]["request"]
                assert ("\n参考材料（借鉴方法，勿复制题面）" in prompt) == (a["mode"] != "none")
                assert (
                    set(a["evidence"])
                    == {
                        "none": set(),
                        "naive": {"parent"},
                        "multi": {"parent", "solution", "pitfall", "constraints"},
                    }[a["mode"]]
                )
                for route, docs in a["evidence"].items():
                    assert docs and route + " " + docs[0]["id"] + " " + docs[0]["text"][:80] in prompt
            assert "audit" not in run["results"][0]
            question = c.get("/api/blind?reviewer=test").json()
            assert set(question) == {"token", "remaining", "title", "kind", "statement"}
            assert question["remaining"] == 6
            payload = {
                "token": question["token"],
                "reviewer": "test",
                "score": 4,
                "note": "仅限隔离测试",
            }
            post("/api/blind", payload)
            assert c.post("/api/blind", json=payload).status_code == 422
            assert sum(m["ratings"] for m in c.get(path).json()["metrics"]) == 1
            item = post(path + "/save/0", {})["ids"][0]
            assert c.post(path + "/save/0", json={}).status_code == 422
            assert c.get("/api/items/" + item).json()["item"]["run_id"] == rid
            post(
                "/api/responses",
                {"text": "student,item_id,correct\nS1," + item + ",1\nS2," + item + ",0"},
            )
            assert c.get(path).json()["metrics"][0]["observed_mae"] is not None
            assert c.post("/api/runs", json={**CONFIG, "target": -8}).status_code == 422
            assert c.post("/api/runs", json={**CONFIG, "rounds": 50}).status_code == 422
