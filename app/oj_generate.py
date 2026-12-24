"""Create draft OJ cases for teacher review. Nothing is saved or published here."""

import json
import re

from . import judge, model
from .synthesis import _code, _object


_MATERIALS = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*)?(?:\*\*|【)?(?:"
    r"(?:输入输出|输入|输出)?(?:样例|示例)(?:输入|输出)?|参考(?:答案|代码|程序)|"
    r"题解|解题思路|答案解析|sample (?:input|output)|examples?|solution)(?=\b|\d)",
    re.IGNORECASE | re.MULTILINE,
)
_PROGRAM = (
    "写完整的 Python 3 程序，用 input() 或 sys.stdin 读取标准输入，只输出题目要求的结果。"
    "只能使用标准库，不得硬编码测试或答案。"
)


def _problem(item):
    if item.get("kind", "program") != "program":
        raise ValueError("只有编程题可以生成测试数据")
    # The school Markdown embeds samples after the statement. The independent
    # solution gets only the task and its constraints, never either test set.
    text = _MATERIALS.split(item.get("statement") or "", 1)[0].strip()
    if not text or item.get("incomplete"):
        raise ValueError("请先补充完整题面和输入输出要求")
    constraints = _MATERIALS.split(item.get("constraints") or "", 1)[0].strip()
    if constraints and constraints not in text:
        text += "\n数据范围\n" + constraints
    return text


def _valid_text(text):
    return (
        isinstance(text, str)
        and bool(text.strip())
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffd]", text)
    )


def _check_code(code, role):
    if not _valid_text(code) or not re.search(r"\binput\s*\(|\bstdin\b|\bopen\(0\)", code):
        raise ValueError(f"{role}未提供读取标准输入的有效程序，请重试")
    return code


def _run(code, tests, public_count, role):
    """The reference has no expected answers for new inputs until it runs."""
    report = judge.judge(code, tests)
    if not report["available"] or len(report["results"]) != len(tests):
        raise RuntimeError("代码测试暂不可用，请稍后重试")
    outputs = []
    for i, result in enumerate(report["results"]):
        label = f"公开样例 {i + 1}" if i < public_count else f"新测试 {i + 1 - public_count}"
        verdict = result["verdict"]
        if verdict not in {"AC", "WA"}:
            raise ValueError(f"{role}在{label}上未能正常运行（{verdict}），未采用这批数据")
        actual = result["actual"]
        if not _valid_text(actual):
            raise ValueError(f"{role}在{label}上输出为空或含无效字符，未采用这批数据")
        if (i < public_count or tests[i]["output"]) and verdict != "AC":
            if i < public_count:
                raise ValueError(f"{role}未通过{label}，请核对题面和样例")
            raise ValueError(f"两份程序在{label}上的结果不一致，未采用这批数据")
        outputs.append(actual.strip())
    return outputs[public_count:]


def generate_cases(item: dict) -> list[dict[str, str]]:
    """Generate 6–10 private candidates and require agreement on every case."""
    problem = _problem(item)
    public = item.get("tests") or []
    if any(not isinstance(t.get("input"), str) or not _valid_text(t.get("output")) for t in public):
        raise ValueError("公开样例缺少输入或有效输出，请先核对题面")
    reference = item.get("code")
    if reference:
        _check_code(reference, "参考程序")
    fields = {"inputs": {"type": "array", "items": {"type": "string"}, "maxItems": 10}}
    prompt = (
        "为下面的编程题设计 6 至 10 组互不重复、符合题面约束且有唯一确定输出的测试输入。"
        "覆盖下界、典型情况、边界和容易出错的分支。每组是可直接作为标准输入的完整字符串，"
        "正确处理行数、长度和多组数据。不要给出输出。若题目条件不全、为交互题、多解题、"
        "需浮点容差，或无法给出 6 组新输入，返回空 inputs。\n"
    )
    if not reference:
        fields["code"] = str
        prompt += "code 给出高效的通用参考解。" + _PROGRAM + "\n"
    inputs = [case["input"] for case in public]
    prompt += (
        "已有公开输入，禁止重复：" + json.dumps(inputs, ensure_ascii=False) + "\n题面\n" + problem
    )
    draft = model.complete(prompt, _object(**fields), max_tokens=3072)
    if not 6 <= len(draft["inputs"]) <= 10:
        raise ValueError("未生成足够的有效测试，请核对题面或手动提供测试数据")
    reference = reference or _check_code(_code(draft["code"]), "参考程序")
    seen = {tuple(text.split()) for text in inputs}
    cases = []
    for i, text in enumerate(draft["inputs"], 1):
        if not _valid_text(text):
            raise ValueError(f"新测试 {i} 的输入为空或含无效字符，请重新生成")
        key = tuple(text.split())
        if key in seen:
            raise ValueError(f"新测试 {i} 与已有输入重复，请重新生成")
        seen.add(key)
        cases.append({"input": text.replace("\r\n", "\n"), "output": ""})

    outputs = _run(reference, public + cases, len(public), "参考程序")
    for case, output in zip(cases, outputs):
        case["output"] = output

    # A separate stateless completion sees no generated input, reference code,
    # expected answer, previous reasoning or execution feedback.
    blind = model.complete(
        "根据题面独立求解，选择直观、易验证的算法。检查输入是否合法，不满足约束则报错。"
        + _PROGRAM
        + "\n题面\n"
        + problem,
        _object(code=str),
        solver=True,
        max_tokens=2048,
    )
    second = _check_code(_code(blind["code"]), "独立解题程序")
    _run(second, public + cases, len(public), "独立解题程序")
    return cases
