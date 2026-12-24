"""Target-guided generation and independent whole-question evaluation."""

from itertools import product
import re
from . import model
from .irt import DIFF_PRIOR
from .judge import judge

NAMES = {"scale": "数据规模", "constraint": "附加约束", "state": "状态空间", "boundary": "边界条件"}
ACTIONS = {
    "scale": ["扩大数值或长度上界", "提高规模，使朴素枚举超时", "引入多组大规模查询并限制总量"],
    "constraint": [
        "增加一个可验证的限制",
        "引入额外维度或互斥限制",
        "逆向给定结果，求满足多项限制的最优值",
    ],
    "state": [
        "引入一个随操作变化的量，并要求输出这个量",
        "在原问题上新增多步操作，每步同时更新两个相互依赖的变量，求最终状态",
        "加入状态转移和资源预算",
    ],
    "boundary": [
        "明确零值、相等或端点处理",
        "增加退化或无解情形",
        "组合极值、重复值、不可达和溢出条件",
    ],
}
MODES = ("none", "naive", "multi")


def recommend(gap, previous=None, allowed=None):
    """Search the bounded operator grid. Prefer small edits with few simultaneous changes."""
    keys = tuple(allowed or NAMES)
    vectors = (dict(zip(keys, levels)) for levels in product(range(4), repeat=len(keys)) if any(levels))

    def cost(x):
        increment = sum(DIFF_PRIOR[k] * v for k, v in x.items())
        repeat = previous and all(v == previous.get(k) for k, v in x.items())
        return abs(increment - gap) + 0.015 * sum(v * v for v in x.values()) + (0.23 if repeat else 0)

    return {**dict.fromkeys(NAMES, 0), **min(vectors, key=cost)}


def _object(**fields):
    return {
        "type": "object",
        "properties": {k: {"type": "string"} if v is str else v for k, v in fields.items()},
        "required": list(fields),
        "additionalProperties": False,
    }


def _text(d, key):
    if not isinstance(d, dict) or not isinstance(d.get(key), str) or not d[key].strip():
        raise ValueError(f"模型返回缺少 {key}")
    return d[key].strip()


def _code(text):
    if "\n" not in text and re.search(r"\\n\s*(?:\w+\s*=|if |for |print\(|import |def |while )", text):
        text = text.replace(r"\n", "\n")
    text = re.sub(r"^\x60{3}(?:python|py)?\s*|\s*\x60{3}$", "", text, flags=re.I).strip()
    # Some JSON completions prefix every subsequent line with a single space.
    lines = text.splitlines()
    if (
        len(lines) > 1
        and not lines[0].endswith(":")
        and all(not x or x.startswith(" ") for x in lines[1:])
    ):
        lines[1:] = [x[1:] for x in lines[1:]]
    return "\n".join(lines)


def compose(parent, cfg, ops, evidence, previous):
    a, b = parent["irt"]["a"], parent["irt"]["b"]
    instruction = "；".join(f"{NAMES[k]} {v} 级，{ACTIONS[k][v-1]}" for k, v in ops.items() if v)
    context = "\n".join(
        f"{route} {m['id']} {m['text'][:180]}" for route, docs in evidence.items() for m in docs[:2]
    )
    prompt = f"""依据母题生成一道独立完整的新题，保留核心知识点，用中文。不要提到母题、难度、算子或参考材料。题意唯一，避免无关背景。只用精确整数输出。
母题 {parent['title']}，知识点 {'、'.join(parent['skills'])}，2PL a={a:.2f}, b={b:.2f}，目标 b={cfg['target']:.2f}。
{parent['statement'][:1900]}
必须落实的变化：{instruction}。先写 change 说明具体新增的求解步骤，再让题面明确要求执行该步骤。严禁仅改写原句、改变故事、缩小原规模或给原题换常数，必须实质性改变计算规则。
"""
    if context:
        prompt += "\n参考材料（借鉴方法，勿复制题面）\n" + context + "\n"
    if previous:
        prompt += f"请从以下上一轮结果改进，修正失败原因。若与母题冲突，以母题为准。\n{previous}\n"
    if cfg["kind"] == "program":
        prompt += """生成编程题。statement 只描述问题，不含样例和解法。input_format 写输入格式，output_format 写输出格式，constraints 写完整数值范围，保留或扩大母题的数据规模。tests 只用作公开样例，给出 3 个互不相同的小型输入输出对，包含边界，输出须手动验算。不要为了方便手算而缩小题目约束。code 给出能处理完整范围的 Python 3 标准输入输出参考程序，不用外部包，不要代码围栏。"""
        schema = _object(
            change=str,
            title=str,
            statement=str,
            input_format=str,
            output_format=str,
            constraints=str,
            tests={
                "type": "array",
                "items": _object(input=str, output=str),
                "minItems": 3,
                "maxItems": 3,
            },
            code=str,
            solution=str,
            pitfall=str,
        )
    else:
        prompt += """生成一道能用纸笔完成的计算题。只加一到两步确定性规则，不要设计任意选择或不确定次数的循环。statement 用符号描述精确规则，求一个整数。input_format 只写出变量顺序和含义，input 字段提供全部具体输入数值，以空格分隔的 1 到 10 个小整数，必须能触发额外规则。answer 为整数结果字符串。code 为读取这一行数值后实际计算并 print 结果的 Python 3 验算程序，使用 map(int,input().split()) 读取这一行，不得写死输入或结果。"""
        schema = _object(
            change=str,
            title=str,
            statement=str,
            input_format=str,
            input=str,
            answer=str,
            code=str,
            solution=str,
            pitfall=str,
        )
    return (
        prompt
        + " solution 为简短解法，pitfall 为典型易错点。返回 JSON 字段 "
        + ",".join(schema["required"]),
        schema,
    )


def candidate(raw, parent, kind):
    d = {k: _text(raw, k) for k in ("title", "statement", "solution", "pitfall", "code", "change")}
    if len(d["statement"]) < 15 or d["statement"].split() == parent["statement"].split():
        raise ValueError("题面过短或与母题重复")
    d.update(
        kind=kind,
        skills=parent["skills"],
        code=_code(d["code"]),
        source="generated",
        constraints="",
        difficulty="增强",
        submits=0,
        passes=0,
    )
    fmt = _text(raw, "input_format")
    if not re.search(r"\binput\s*\(|\bstdin\b", d["code"]):
        raise ValueError("参考程序没有从标准输入读取数据")
    if kind == "program":
        d["constraints"] = _text(raw, "constraints")
        d[
            "statement"
        ] += f"\n\n## 输入格式\n{fmt}\n\n## 输出格式\n{_text(raw,'output_format')}\n\n## 数据范围\n{d['constraints']}"
        tests = raw.get("tests")
        if not isinstance(tests, list) or not 3 <= len(tests) <= 8:
            raise ValueError("缺少至少三组测试")
        d["tests"] = [
            {
                "input": _text(t, "input").replace(r"\n", "\n"),
                "output": _text(t, "output").replace(r"\n", "\n"),
            }
            for t in tests
        ]
        if len({tuple(t["input"].split()) for t in d["tests"]}) != len(tests):
            raise ValueError("测试输入重复")
    else:
        values = _text(raw, "input")
        if not re.fullmatch(r"-?\d{1,4}(?: +-?\d{1,4}){0,9}", values):
            raise ValueError("计算题缺少明确的数值输入")
        d["statement"] += f"\n\n**已知数据**　{fmt}\n\n    {values}\n\n请计算上述数据对应的整数结果。"
        answer = _text(raw, "answer")
        if not re.fullmatch(r"-?\d+", answer):
            raise ValueError("计算题答案应为整数")
        if re.fullmatch(r"\s*print\(\s*[-'\"\d]+\s*\)\s*", d["code"]):
            raise ValueError("计算题验算程序未实际计算")
        d["tests"] = [{"input": values, "output": answer}]
    return d


def verify_change(parent, item, ops, audit):
    tasks = "，".join(ACTIONS[k][v - 1] for k, v in ops.items() if v)
    prompt = f"""核实两份题面的数学规则是否不同。要求变化：{tasks}。原题已有的运算、实现细节、换名、仅修改输入样例都不是新增规则。如果题意歧义、缺少必要条件、结果不唯一、只改述原题或减少要求，一律不通过。题型为{('编程题' if item.get('kind') == 'program' else '计算题')}。编程题无故缩小母题数据范围也不通过。计算题允许缩小示例数值，但必须有新步骤。
原题：{parent['statement'][:1400]}
新题：{item['statement'][:1400]}
先用一句话 reason 指出确切的新要求或缺失项，再用布尔字段 ok 判断新题是否具有所要求的变化。"""
    result = model.complete(
        prompt, _object(reason=str, ok={"type": "boolean"}), max_tokens=500, audit=audit
    )
    return {"ok": result.get("ok") is True, "reason": _text(result, "reason")}


def solve(item, audit):
    """Separate completion, fixed model hyperparameters, no reference materials, tests or answer."""
    task = "用 Python 3 独立解题，标准输入输出，禁止第三方库。只返回含 code 的 JSON，值为简短完整可运行代码，不带围栏。"
    if item["kind"] == "calculation":
        task += (
            "数值会作为一行空格分隔的标准输入提供，请用 input().split() 读取计算，只 print 一个整数。"
        )
    raw = model.complete(
        task + "\n" + item["statement"],
        _object(code=str),
        solver=True,
        max_tokens=2048,
        audit=audit,
    )
    text = _code(_text(raw, "code"))
    checked = judge(text, item["tests"])
    if not checked["available"]:
        raise RuntimeError("判题环境不可用")
    return {"ok": checked["passed"] == checked["total"], "code": text, "check": checked}


def enhance(parent, cfg, bank, calib, progress):
    """Yield every attempt. Each arm starts with the same operators and sampling parameters."""
    base = parent["irt"]["b"]
    manual = cfg.get("diff")
    ops = manual or recommend(cfg["target"] - base)
    active = [k for k, v in ops.items() if v] if manual else None
    for mode in MODES if cfg["compare"] else (cfg["mode"],):
        gap = cfg["target"] - base
        evidence = bank.retrieve(parent, mode, 3)
        changes, feedback = ops, ""
        for step in range(1, cfg["rounds"] + 1):

            def update(stage):
                progress(mode, step, stage)

            update("生成题目")
            result = {
                "mode": mode,
                "round": step,
                "diff": changes,
                "evidence": evidence,
                "audit": [],
                "valid": False,
                "reached": False,
                "attempts": [],
            }
            try:
                prompt, schema = compose(parent, cfg, changes, evidence, feedback)
                raw = model.complete(prompt, schema, max_tokens=3072, audit=result["audit"])
                item = candidate(raw, parent, cfg["kind"])
                result["item"] = item
                predicted = calib.predict(parent, item, changes)
                delta = predicted["b"] - base
                result.update(prediction=predicted, delta=round(delta, 5))
                update("测试参考程序")
                check = judge(item["code"], item["tests"])
                result["check"] = check
                if not check["available"]:
                    raise RuntimeError("判题环境不可用")
                bad = next((r for r in check["results"] if not r["ok"]), None)
                if bad and all(
                    x["verdict"] in {"AC", "WA"} and x["actual"].strip() for x in check["results"]
                ):
                    # A mismatch needs corroboration by a separate solution, not just our reference.
                    update("交叉核对样例")
                    proposed = [
                        {"input": x["input"], "output": x["actual"].strip()} for x in check["results"]
                    ]
                    second = solve({**item, "tests": proposed}, result["audit"])
                    result["crosscheck"] = second
                    if second["ok"] and re.search(r"\binput\s*\(|\bstdin\b", second["code"]):
                        result["original_check"] = check
                        item["tests"] = proposed
                        check = judge(item["code"], item["tests"])
                        result["check"] = check
                        bad = next((x for x in check["results"] if not x["ok"]), None)
                if bad:
                    raise ValueError(
                        f"参考程序 {bad['verdict']}，输入 {bad['input'][:90]} 预期 {bad['expected'][:90]} 实际 {bad['actual'][:90]} {bad['error'][:100]}"
                    )
                update("核对题面变化")
                verification = verify_change(parent, item, changes, result["audit"])
                result["verification"] = verification
                if not verification["ok"]:
                    raise ValueError("未落实算子：" + verification["reason"])
                for i in range(cfg["samples"]):
                    update(f"独立解题 {i+1}/{cfg['samples']}")
                    result["attempts"].append(solve(item, result["audit"]))
                passed = sum(x["ok"] for x in result["attempts"])
                metric = calib.evaluate(predicted, passed, cfg["samples"])
                result["solver"] = metric
                result["valid"] = True
                err = cfg["target"] - predicted["b"]
                result["target_error"] = round(abs(err), 5)
                # Single-model responses are a noisy proxy, never ground truth for student difficulty.
                result["reached"] = abs(err) <= cfg["tolerance"] and delta > 0
                reason = "预测达到目标" if result["reached"] else "预测偏低" if err > 0 else "预测偏高"
                result["message"] = f"{reason}，独立解题 {passed}/{cfg['samples']} 次通过"
                feedback = (
                    item["statement"][:700]
                    + f"\n{result['message']}，预测 b={predicted['b']:.2f}，请"
                    + ("增加" if err > 0 else "减小")
                    + "难度。"
                )
                gap = max(
                    0.1,
                    sum(changes[k] * DIFF_PRIOR[k] for k in changes)
                    + err
                    + 0.08 * (metric["rate"] - 0.5),
                )
            except (ValueError, RuntimeError) as exc:
                result["message"] = str(exc)
                feedback = (
                    "上一版失败，舍弃其设定。重新选择一组简单明确的规则和小样例，独立验算。失败原因："
                    + str(exc)[:320]
                )
            yield result
            if result["reached"]:
                break
            changes = recommend(gap, changes, active)
