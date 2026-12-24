from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.bank import Bank, extract_constraints, school_coverage, school_items, school_unmatched
from app.knowledge import LESSONS


@pytest.fixture
def tmp_path():
    with TemporaryDirectory(prefix="bank-tests-") as name:
        yield Path(name)


def _make_row(key, title, statement, **kw):
    return {"id": key, "title": title, "statement": statement, "skills": [], "source": "teacher", **kw}


def test_school_mapping_not_line_number(tmp_path):
    root = tmp_path / "school"
    folder = root / "cleaned_problems"
    folder.mkdir(parents=True)
    body = "# X 采摘 (X)\n## 题目描述\n挑选草药\n## 输入格式\n1≤M≤100\n"
    (folder / "X.md").write_text(body, encoding="utf-8-sig")
    (folder / "Y.md").write_text("# Y 子串 (Y)\n## 题目描述\n求重复子串", encoding="utf-8")
    (root / "problem_map.json").write_text(json.dumps({"id2prob": {"7": "Z", "19": "X"}}))
    (root / "skill_map.json").write_text(
        json.dumps({"id2skill": {"4": "数学与数论", "6": "动态规划 DP"}})
    )
    (root / "luogu_ques_skill.csv").write_text("problem_id,skill_id\n7,4\n19,6\n")
    (root / "clustered_luogu_problem_info.csv").write_text(
        "problem_id,submit_count,pass_count,time_limit,mem_limit,difficulty,tags,clean_tags,clustered_tags\n"
        "X,1.15M,230.01k,1.00s,128MB,普及?,,背包 DP,动态规划 DP\n"
        "Z,450,6,1.00s,64MB,入门,,数学,数学与数论\n",
        encoding="utf-8",
    )
    items = school_items(root)
    x, y = items
    assert x["id"] == "X" and x["title"] == "采摘" and x["statement"] == body
    assert x["tags"] == ["背包 DP"] and x["skills"] == ["动态规划 DP"]
    assert (x["submits"], x["passes"]) == (1150000, 230010)
    assert not y["has_metadata"] and y["skill_source"] == "keywords"
    assert y["skills"] == ["字符串算法"]
    assert [row["id"] for row in school_unmatched(root)] == ["Z"]
    assert school_coverage(root, items) == dict(
        statements=2,
        metadata=2,
        matched=1,
        statement_only=1,
        metadata_only=1,
        skill_count=2,
        links=2,
        placeholders=0,
    )


def test_numeric_evidence_is_not_sample_data():
    body = (
        "# P 算法 2026\n## 题目描述\n数列可以有重复。输入最多不超过 100 项。\n"
        "## 输入格式\n$n$（$1 \\le n \\le 10^5$）。\n"
        "## 输入输出样例 #1\n### 输入 #1\n\x60\x60\x60\n1<2\n\x60\x60\x60\n"
        "## 说明/提示\n对于全部数据，$m≤500$。\n"
        "## 题目来源\n NOIP 1999\n"
    )
    facts = extract_constraints(body)
    assert "10^5" in facts and "100 项" in facts and "500" in facts
    assert all(word not in facts for word in ("2026", "1<2", "1999", "数列可以有重复"))


def test_retrieval_modes_supplements_and_concurrency(tmp_path):
    source = _make_row(
        "X",
        "药材背包",
        "背包最多 10 种药材，时间不超过 100。",
        source="school",
        skills=["动态规划 DP"],
        tags=["背包 DP"],
        constraints="时间不超过 100。",
    )
    malformed = dict(source, id="Y", incomplete=True)
    teacher = _make_row(
        "T",
        "药材背包练习",
        "背包最多 20 种药材，时间不超过 200。",
        skills=["动态规划 DP", "课堂专题"],
        solution="本题每种药材选一次",
        pitfall="不能重复选同一株草药",
        constraints="时间不超过 200。",
    )
    bank = Bank([teacher, source, malformed], tmp_path)
    assert set(bank.clusters) == {"X", "Y", "T"}
    assert {c["name"] for g in bank.tree for c in g["children"]} == {"动态规划 DP", "课堂专题"}
    assert bank.retrieve(source, "none") == {}
    assert set(bank.retrieve(source, "naive")) == {"parent"}
    with pytest.raises(ValueError):
        bank.retrieve(source, "unknown")
    assert [row["id"] for row in bank.similar(source)] == ["T"]
    evidence = bank.retrieve(teacher, "multi", 1)
    assert set(evidence) == {"parent", "solution", "pitfall", "constraints"}
    assert evidence["parent"][0]["id"] == "X"
    for route in ("solution", "pitfall", "constraints"):
        assert evidence[route][0]["text"] == teacher[route]
        assert evidence[route][0]["id"] == "T"
    expected = bank.retrieve(source)
    # 构建后的快照不受原始数组修改、调用方修改返回对象影响。
    teacher["skills"].clear()
    teacher["title"] = "已改名"
    bank.similar(source)[0]["skills"].clear()
    assert bank.similar(source)[0]["skills"] == ["动态规划 DP", "课堂专题"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: bank.retrieve(source), range(10)))
    assert all(result == expected for result in results)


def test_cache_change_and_new_teacher_vocabulary(tmp_path):
    source = _make_row("A", "字符", "输入字符串，计算长度", source="school")
    bank = Bank([source], tmp_path)
    self_query = {"title": "字符", "statement": "输入字符串，计算长度"}
    assert bank.similar(self_query, 1)[0]["id"] == "A"
    extra = [
        _make_row("T", "哈夫曼编码", "二叉树合并的编码代价"),
        _make_row("U", "哈夫曼编码", "计算合并的编码代价"),
    ]
    modified = dict(source, title="数论", statement="欧拉函数")
    bank = Bank(extra + [modified], tmp_path)
    assert "A" not in {row["id"] for row in bank.similar(self_query)}
    assert bank.similar({"statement": "欧拉函数"})[0]["id"] == "A"
    assert bank.similar(extra[0], 1)[0]["id"] == "U"
    cached = Bank([modified] + extra, tmp_path)
    assert bank.retrieve(extra[1]) == cached.retrieve(extra[1])
    assert bank.clusters == cached.clusters


def test_empty_and_teacher_only_bank(tmp_path):
    q = _make_row("only", "考查自拟题", "问哪位选手赢得冠军")
    assert Bank([], tmp_path).similar(q) == []
    bank = Bank([q], tmp_path)
    assert bank.retrieve(q)["constraints"] == []
    assert bank.retrieve(q)["solution"][0]["id"] == "note:基础算法"
    assert bank.similar(q) == []
    with pytest.raises(ValueError):
        Bank([q, q], tmp_path)


def test_topic_association_uses_only_observed_tags(tmp_path):
    def item(key, skills, **meta):
        return _make_row(key, "图搜索", "寻找一条可行路径", skills=skills, **meta)

    rows = [
        item("x", ["图论与树论"]),
        item("y", ["图论与树论", "搜索"]),
        item("z", ["图论与树论", "搜索"], skill_source="keywords"),
        item("g", ["图论与树论", "模拟"], source="generated"),
    ]
    bank = Bank(rows, tmp_path)
    assert bank.related_skills(rows[0]) == [
        {"name": "搜索", "via": "图论与树论", "count": 1, "score": 0.70711}
    ]
    assert bank.related_skills(rows[1]) == []


SCHOOL = Path(__file__).resolve().parents[1] / "学校资料" / "skill_map"


@pytest.mark.skipif(not (SCHOOL / "skill_map.json").exists(), reason="本地未提供学校数据")
def test_full_corpus_and_topic_coverage(tmp_path):
    data = school_items(SCHOOL)
    rows = {r["id"]: r for r in data}
    inventory = school_coverage(SCHOOL, data)
    assert len(rows) == len(list((SCHOOL / "cleaned_problems").glob("*.md")))
    assert inventory["matched"] + len(school_unmatched(SCHOOL)) == inventory["metadata"]
    assert all(0 <= row["passes"] <= row["submits"] for row in data)
    topics = json.loads((SCHOOL / "skill_map.json").read_text("utf-8-sig"))["skill2id"]
    assert set(topics) <= {topic for chapter in LESSONS.values() for topic in chapter}
    bank = Bank(data, tmp_path)
    assert set(bank.clusters) == set(rows)
    assert 1 < len(set(bank.clusters.values())) <= 64
    parent = rows["P1048"]
    assert bank.similar(parent, 1)[0]["id"] == "P1616"
    docs = bank.retrieve(parent)
    assert "倒序" in docs["pitfall"][0]["text"] or "正序" in docs["pitfall"][0]["text"]
    assert "1000" in docs["constraints"][0]["text"]
    assert all(hit["text"] and 0 < hit["score"] <= 1 for hits in docs.values() for hit in hits)
    assert all(bank.retrieve(rows[pid])[route] for pid in ["P1028", "P3371", "P1025"] for route in docs)
