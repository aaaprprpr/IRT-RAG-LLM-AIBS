"""全量学校数据的 HTTP 集成测试。所有用户写入只发生在临时 SQLite 库。"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from fastapi.testclient import TestClient
import pytest

from app import main
from app.library import SCHOOL


pytestmark = pytest.mark.skipif(
    not (SCHOOL / "cleaned_problems").is_dir(), reason="需要项目内的 data/skill_map"
)
DELETE_HEADERS = {"X-Bank-Request": "1"}


@pytest.fixture
def data_dir(monkeypatch):
    with TemporaryDirectory(prefix="bank-api-tests-") as folder:
        monkeypatch.setenv("BANK_DATA", folder)
        yield Path(folder)


@contextmanager
def session(data_dir):
    # 环境变量在 lifespan 读取。在发送任何请求之前再检查一次实际数据库路径。
    with TestClient(main.app) as client:
        assert main.library.db.resolve() == (data_dir / "bank.sqlite3").resolve()
        yield client


def get(client, path, **params):
    response = client.get("/api/" + path, params=params)
    assert response.status_code == 200, response.text[:500]
    return response.json()


def submit_twice(client, path, payload):
    """同一应用内两个同时到达的请求，不能各自写入一份或覆盖已有数据。"""
    barrier = Barrier(2)

    def send():
        barrier.wait(timeout=10)
        return client.post("/api/" + path, json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = [future.result() for future in (pool.submit(send), pool.submit(send))]
    success, duplicate = sorted(replies, key=lambda r: r.status_code)
    assert (success.status_code, duplicate.status_code) == (200, 422)
    return success.json()


def test_school_search_retrieval_and_read_only(data_dir):
    with session(data_dir) as client:
        meta = get(client, "meta")
        total = len(list((SCHOOL / "cleaned_problems").glob("*.md")))
        assert meta["counts"]["school"] == meta["coverage"]["statements"] == total
        assert meta["stats"]["responses"] == 0
        assert get(client, "items", source="school")["total"] == total
        detail = get(client, "items/P1048", mode="multi")
        item = detail["item"]
        assert item["source"] == "school" and "采药" in item["title"]
        assert item["irt"]["origin"] == "virtual"
        assert item["cluster"] in meta["clusters"]
        assert detail["similar"][0]["id"] == "P1616"
        assert all(x["count"] > 0 and x["via"] in item["skills"] for x in detail["related"])
        docs = detail["evidence"]
        assert set(docs) == {"parent", "solution", "pitfall", "constraints"}
        assert all(hits and hits[0]["text"] for hits in docs.values())
        assert "1000" in docs["constraints"][0]["text"]
        plain = get(client, "items/P1048", mode="naive")["evidence"]
        assert set(plain) == {"parent"} and plain["parent"][0]["id"] == "P1616"
        assert get(client, "items/P1048", mode="none")["evidence"] == {}
        assert client.get("/api/items/P1048?mode=bogus").status_code == 422

        filters = dict(
            source="school",
            skill="动态规划 DP",
            difficulty=item["difficulty"],
            cluster=item["cluster"],
            q="采药",
        )
        found = get(client, "items", **filters)
        assert "P1048" in {row["id"] for row in found["rows"]}
        assert all(
            row["difficulty"] == item["difficulty"]
            and row["cluster"] == item["cluster"]
            and filters["skill"] in row["skills"]
            for row in found["rows"]
        )
        assert get(client, "items", q="p1048", source="teacher")["total"] == 0
        page = get(client, "items", order="-b", limit=5)
        values = [r["irt"]["b"] for r in page["rows"]]
        assert values == sorted(values, reverse=True)
        assert get(client, "items", order="-b", offset=2, limit=3)["rows"] == page["rows"][2:]
        assert client.delete("/api/items/P1048", headers=DELETE_HEADERS).status_code == 422
        assert get(client, "items/P1048", mode="none")["item"] == item


def test_transactional_import_concurrent_duplicate_and_restart(data_dir):
    csv = (
        "id,title,statement,skills,solution,pitfall,constraints\n"
        "WORK-1,背包小测,选取药草的最大价值,动态规划 DP,倒序遍历容量,不可重复选择,容量不超过 99\n"
    )
    with session(data_dir) as client:
        for bad in (
            "P1048,替换学校题,测试,排序,,,",
            "WORK-2,没有题面,,,,,",
            "WORK-1,重复题号,测试,,,,",
        ):
            reply = client.post("/api/items", json={"text": csv + bad})
            assert reply.status_code == 422
            assert get(client, "items", source="teacher")["total"] == 0
            assert client.get("/api/items/WORK-1").status_code == 404

        result = submit_twice(client, "items", {"text": csv})
        assert result["ids"] == ["WORK-1"] and result["imported"] == 1
        assert get(client, "items", source="teacher")["total"] == 1
        added = get(client, "items/WORK-1")
        assert added["item"]["irt"]["origin"] == "predicted"
        for key in ("solution", "pitfall", "constraints"):
            assert added["evidence"][key][0]["text"] == added["item"][key]

        # JSON 批量导入成功后删除其中一项，重启再检查整个事务的最终状态。
        batch = [
            {"id": key, "title": "逆序输出", "statement": "倒序输出所有输入整数。"}
            for key in ("WORK-2", "WORK-3")
        ]
        result = client.post("/api/items", json={"text": json.dumps(batch)})
        assert result.status_code == 200 and result.json()["imported"] == 2
        edits = {"text": json.dumps({**batch[0], "title": "逆序练习"})}
        assert client.put("/api/items/WORK-2?revision=0", json=edits).status_code == 200
        assert client.put("/api/items/WORK-2?revision=0", json=edits).status_code == 422
        assert client.put("/api/items/P1048?revision=0", json=edits).status_code == 422
        assert client.delete("/api/items/WORK-3", headers=DELETE_HEADERS).status_code == 200
    with session(data_dir) as client:
        assert {row["id"] for row in get(client, "items", source="teacher")["rows"]} == {
            "WORK-1",
            "WORK-2",
        }
        assert client.get("/api/items/WORK-3").status_code == 404
        assert get(client, "items/WORK-1")["item"]["solution"] == "倒序遍历容量"
        assert get(client, "items/WORK-2")["item"]["title"] == "逆序练习"


def observed(client):
    report = get(client, "matrix")
    view = report["matrix"]
    assert view["source"] == "observed"
    assert (report["stats"]["observed"], report["stats"]["responses"]) == (2, 3)
    assert (view["item_total"], view["total"]) == (2, 2)
    assert all(p["origin"] == "observed" for p in view["params"])
    return {r["student"]: dict(zip(view["items"], r["answers"], strict=True)) for r in view["rows"]}


def test_real_response_matrix_missing_values_replacement_and_restart(data_dir):
    header = "student,item_id,correct\n"
    with session(data_dir) as client:
        assert get(client, "matrix")["matrix"]["source"] == "virtual"
        assert get(client, "matrix", source="observed")["matrix"]["rows"] == []
        for invalid in ("s1,UNKNOWN,1", "s2,P1048,3", "s1,P1048,0"):
            text = header + "s1,P1048,1\n" + invalid
            assert client.post("/api/responses", json={"text": text}).status_code == 422
            assert get(client, "matrix")["stats"]["responses"] == 0

        csv = header + "s1,P1048,1\ns1,P1616,0\ns2,P1048,0"
        result = submit_twice(client, "responses", {"text": csv})
        assert result["imported"] == 3
        expected = {"s1": {"P1048": 1, "P1616": 0}, "s2": {"P1048": 0, "P1616": None}}
        assert observed(client) == expected
        assert get(client, "items/P1048", mode="none")["item"]["irt"]["n"] == 2
        clipped = get(client, "matrix", limit=1, offset=1, columns=1, item_offset=1)["matrix"]
        assert clipped["items"] == ["P1616"] and clipped["rows"][0]["answers"] == [None]
        simulated = get(client, "matrix", source="virtual", columns=20)["matrix"]
        assert not {"P1048", "P1616"}.intersection(simulated["items"])
        assert all(p["origin"] == "virtual" for p in simulated["params"])

        correction = {"text": header + "s2,P1048,1"}
        assert client.post("/api/responses", json=correction).status_code == 422
        assert observed(client) == expected
        fix = client.post("/api/responses", json={**correction, "replace": True})
        assert fix.status_code == 200 and fix.json()["imported"] == 1
        expected["s2"]["P1048"] = 1
        assert observed(client) == expected
    with session(data_dir) as client:
        assert observed(client) == expected
        assert get(client, "items/P1616", mode="none")["item"]["irt"]["origin"] == "observed"


def test_real_judge_api(data_dir):
    with session(data_dir) as client:
        assert get(client, "meta")["judge"]["available"], "请先运行 python -m app.judge_setup"
        payload = {
            "code": "a,b=map(int,input().split())\nprint(a//b)",
            "tests": [
                {"input": "17 5", "output": "3"},
                {"input": "-5 2", "output": "-2"},
                {"input": "3 0", "output": "0"},
            ],
        }
        response = client.post("/api/judge", json=payload)
        assert response.status_code == 200
        report = response.json()
        assert report["available"] and (report["passed"], report["total"]) == (1, 3)
        assert [case["verdict"] for case in report["results"]] == ["AC", "WA", "RE"]
        assert report["results"][1]["actual"].strip() == "-3"
        payload["tests"] = [{"input": "3 2"}]
        assert client.post("/api/judge", json=payload).status_code == 422
