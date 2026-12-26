"""Only the model is stubbed for cross-checks. Both programs run in WASI."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from app import judge, model
from app.oj_generate import generate_cases


REFERENCE = "x,y = map(int,input().split())\nprint(x+y)  # FIRST_SOLUTION"
OTHER = "import sys\nprint(sum(map(int,sys.stdin.read().split())))"
HIDDEN = ["0 0", "1 -2", "-7 8", "15 15", "-4 -9", "1000 999"]
PUBLIC = {"input": "201 123", "output": "324"}
QUESTION = {
    "kind": "program",
    "statement": (
        "输入两个整数，输出它们的和。\n## 输入输出样例 #1\n"
        "### 输入 #1\n```\n201 123\n```\n### 输出 #1\n```\n324\n```"
    ),
    "constraints": "绝对值不超过 1000。",
    "solution": "PRIVATE_EXPLANATION",
    "tests": [PUBLIC],
}


@pytest.fixture
def replies(monkeypatch):
    config = {"inputs": HIDDEN, "reference": REFERENCE, "second": OTHER, "calls": []}

    def answer(prompt, schema, *, solver=False, **kw):
        config["calls"].append((prompt, schema, solver))
        if solver:
            payload = {"code": config["second"]}
        else:
            payload = {"inputs": config["inputs"]}
            if "code" in schema["properties"]:
                payload["code"] = config["reference"]
        Draft202012Validator(schema).validate(payload)
        return payload

    monkeypatch.setattr(model, "complete", answer)
    return config


@pytest.mark.parametrize("preexisting", [False, True])
def test_generate_and_blind_verification(replies, preexisting):
    item = deepcopy(QUESTION)
    if preexisting:
        item["code"] = REFERENCE
    before = deepcopy(item)
    rows = generate_cases(item)
    assert item == before
    assert rows == [{"input": data, "output": str(sum(map(int, data.split())))} for data in HIDDEN]
    (prompt, schema, generate_solver), (blind, _, check_solver) = replies["calls"]
    assert not generate_solver and check_solver
    assert ("code" in schema["properties"]) == (not preexisting)
    assert "201 123" in prompt and "324" not in prompt
    assert QUESTION["constraints"] in blind
    for marker in ("201 123", "324", "1000 999", "1999", "FIRST_SOLUTION", "PRIVATE_EXPLANATION"):
        assert marker not in blind


def test_hidden_disagreement_on_last_input_rejects_batch(replies):
    replies["second"] = "a,b=map(int,input().split())\nprint(a+b+(a==1000))"
    with pytest.raises(ValueError, match="新测试 6.*不一致"):
        generate_cases(QUESTION)


def test_bad_public_sample_rejects_before_second_call(replies):
    with pytest.raises(ValueError, match="公开样例 1"):
        generate_cases(dict(QUESTION, code="input();print(0)"))
    assert len(replies["calls"]) == 1


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ([], "足够"),
        (HIDDEN[1:], "足够"),
        (HIDDEN + ["  15\t15 "], "重复"),
        (HIDDEN + ["201    123\n"], "重复"),
        (HIDDEN + [" "], "输入为空"),
        (HIDDEN + ["a\x00b"], "无效字符"),
    ],
)
def test_invalid_cases_do_not_run(replies, monkeypatch, inputs, message):
    replies["inputs"] = inputs
    monkeypatch.setattr(judge, "judge", lambda *_: pytest.fail("无效输入不应进入判题"))
    with pytest.raises(ValueError, match=message):
        generate_cases(QUESTION)
    assert len(replies["calls"]) == 1


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("print(324)", "标准输入"),
        ("input();print('')", "输出为空"),
        ("input();print(chr(0))", "无效字符"),
        ("input();print(5//0)", "RE"),
    ],
)
def test_bad_solution(replies, source, message):
    replies["reference"] = source
    with pytest.raises(ValueError, match=message):
        generate_cases(QUESTION)
    assert len(replies["calls"]) == 1


def test_judge_unavailable(replies, monkeypatch):
    monkeypatch.setattr(judge, "judge", lambda *_: {"available": False, "results": []})
    with pytest.raises(RuntimeError, match="代码测试暂不可用"):
        generate_cases(QUESTION)
    assert len(replies["calls"]) == 1


def test_unsupported_item_never_calls_model(replies):
    for changes in (
        {"kind": "calculation"},
        {"incomplete": True},
        {"statement": ""},
        {"tests": [{"input": "1", "output": ""}]},
    ):
        with pytest.raises(ValueError):
            generate_cases({**QUESTION, **changes})
    assert not replies["calls"]
