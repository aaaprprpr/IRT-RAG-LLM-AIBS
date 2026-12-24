"""Local practice, server-side grading and teacher-reviewed private tests."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3
from threading import BoundedSemaphore, Lock
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import judge
from .judge_service import PracticeEngine
from .library import dump
from .oj_cases import SUITES
from .oj_generate import generate_cases


router = APIRouter(prefix="/api/oj/items")

# Match only fenced pairs under an input/output heading with the same sample number.
_EXAMPLE = re.compile(
    r"^#{2,4}[ \t]*输入[ \t]*(?:样例[ \t]*)?(?:#\s*)?(\d*)[ \t]*\n\s*"
    r"(?:\x60{3}|~{3})[^\n]*\n(.*?)^(?:\x60{3}|~{3})[ \t]*\n\s*"
    r"^#{2,4}[ \t]*输出[ \t]*(?:样例[ \t]*)?(?:#\s*)?\1[ \t]*\n\s*"
    r"(?:\x60{3}|~{3})[^\n]*\n(.*?)^(?:\x60{3}|~{3})[ \t]*$",
    re.M | re.S,
)


def public_samples(item):
    if item.get("kind") == "calculation":
        return []
    pairs = list(item.get("tests") or [])
    text = item["statement"].replace("\r\n", "\n")
    # A missing closing fence must not turn the next section into expected output.
    for part in re.split(r"(?m)^##[ \t]+(?:输入输出样例|说明/提示).*?$", text):
        for _, stdin, stdout in _EXAMPLE.findall(part):
            case = {"input": stdin.removesuffix("\n"), "output": stdout.removesuffix("\n")}
            if case not in pairs and case["output"].strip():
                pairs.append(case)
    return pairs


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=64)


class Run(Version):
    language: Literal["python", "java", "c", "cpp"] = "python"
    code: str = Field(min_length=1, max_length=65536)
    input: str = Field(max_length=1_048_576)
    sample: int | None = Field(default=None, ge=0)


class Submit(Version):
    language: Literal["python", "java", "c", "cpp"] = "python"
    code: str = Field(min_length=1, max_length=65536)
    student: str = Field(min_length=1, max_length=32, pattern=r"^[^\s\x00-\x1f\x7f]+$")
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: str = Field(max_length=1_048_576)
    output: str = Field(min_length=1, max_length=65_536)


class Publish(Version):
    tests: list[Case] = Field(min_length=1, max_length=32)


def validate_suite(item, tests):
    if item.get("kind") == "calculation":
        output = tests[0]["output"] if tests else ""
        if (
            len(tests) != 1
            or tests[0]["input"]
            or not output.strip()
            or "\0" in output
            or len(output.encode()) > 65_536
        ):
            raise ValueError("计算题需填写一个标准答案")
        if item.get("tests") and output.split() != item["tests"][0]["output"].split():
            raise ValueError("标准答案与入库时的验算结果不一致，请复核。")
        return
    if len(tests) < 3:
        raise ValueError("请至少提供三组不同的隐藏测试")
    public = public_samples(item)
    if len(public) + len(tests) > 32:
        raise ValueError(f"含 {len(public)} 组公开样例，每题合计最多 32 组测试。")
    seen = {tuple(t["input"].split()) for t in public}
    for i, case in enumerate(tests, 1):
        stdin, stdout = case["input"], case["output"]
        if len(stdin.encode()) > 1_048_576 or len(stdout.encode()) > 65_536:
            raise ValueError(f"第 {i} 组数据超出大小限制")
        if "\0" in stdin + stdout or not stdout.strip():
            raise ValueError(f"第 {i} 组数据不完整或含有空字节")
        key = tuple(stdin.split())
        if key in seen:
            raise ValueError(f"第 {i} 组输入与其他测试或公开样例重复")
        seen.add(key)


def _public(row):
    result = dict(row)
    result.pop("request_id", None)
    result["counted"] = bool(result["counted"])
    return result


def _conflict():
    raise HTTPException(409, "题面或评测数据已更新，请保留草稿并刷新页面。")


class OnlineJudge:
    def __init__(self, library):
        self.lib = library
        self.engine = PracticeEngine()
        self.builtins = {
            k: v
            for k, v in SUITES.items()
            if k in library.school and not library.school[k].get("incomplete")
        }
        self.submitting = Lock()
        self.capacity = BoundedSemaphore(6)
        self.generating = Lock()

    def eligible(self):
        with self.lib.connection() as db:
            return set(self.builtins).union(k for k, in db.execute("SELECT item_id FROM oj_suites"))

    def load(self, key, version=None):
        item = self.lib.snapshot.item(key)
        if item.get("incomplete"):
            raise ValueError("题面不完整，暂时无法作答。")
        suite = self.builtins.get(key, [])
        revision = dump(suite) if suite else ""
        if not suite:
            with self.lib.connection() as db:
                custom = db.execute(
                    "SELECT revision, tests FROM oj_suites WHERE item_id=?", (key,)
                ).fetchone()
            if custom:
                revision, suite = custom[0], json.loads(custom[1])
        # Do not change draft identity on unrelated IRT updates. A teacher-published
        # suite uses an opaque revision, never a digest of a short private answer.
        material = [key, item["statement"], item.get("kind"), item.get("revision"), revision]
        current = sha256(dump(material).encode()).hexdigest()[:24]
        if version is not None and current != version:
            _conflict()
        return item, suite, current

    def describe(self, key):
        item, suite, version = self.load(key)
        kind = item.get("kind", "program")
        languages, engine, message = [], self.engine.name, ""
        if kind != "calculation":
            try:
                languages = self.engine.languages()
            except RuntimeError:
                engine = "unavailable"
                message = "暂时无法连接评测服务。草稿仍可编辑，恢复连接后请刷新。"
        reason = (
            "本题暂未设置标准答案。"
            if kind == "calculation"
            else "本题暂未配置隐藏测试，仅支持运行调试。"
        )
        return {
            **{k: item[k] for k in ("id", "title", "statement", "skills")},
            "difficulty": item["difficulty"].removesuffix("?"),
            "kind": kind,
            "languages": languages,
            "judge_engine": engine,
            "judge_message": message,
            "samples": public_samples(item),
            "version": version,
            "gradable": bool(suite),
            "reason": "" if suite else reason,
        }

    def teacher_view(self, key):
        item, suite, version = self.load(key)
        with self.lib.connection() as db:
            db.row_factory = sqlite3.Row
            summary = db.execute(
                """SELECT COUNT(*) AS attempts, COUNT(DISTINCT student) AS students,
                          COUNT(DISTINCT CASE WHEN verdict='AC' THEN student END) AS solved
                   FROM oj_submissions WHERE item_id=?""",
                (key,),
            ).fetchone()
            recent = db.execute(
                """SELECT id,student,verdict,passed,total,ms,counted,created_at,language,language_version,engine
                   FROM oj_submissions WHERE item_id=? ORDER BY id DESC LIMIT 30""",
                (key,),
            ).fetchall()
        return {
            **dict(summary),
            "recent": [_public(r) for r in recent],
            "version": version,
            "size": len(suite),
            "builtin": key in self.builtins,
            "samples": len(public_samples(item)),
        }

    def generate(self, key, version):
        if not self.generating.acquire(blocking=False):
            raise HTTPException(429, "正在生成另一组测试，请稍后再试。")
        try:
            item, existing, _ = self.load(key, version)
            if existing or item.get("kind") == "calculation":
                raise ValueError("只能为尚未配置评测的编程题生成测试。")
            try:
                tests = generate_cases({**item, "tests": public_samples(item)})
            except RuntimeError as exc:
                raise HTTPException(503, "测试生成或交叉验证未完成，请稍后重试。") from exc
            self.load(key, version)
            validate_suite(item, tests)
            return {"tests": tests}
        finally:
            self.generating.release()

    def publish(self, key, payload):
        item, _, _ = self.load(key, payload.version)
        if key in self.builtins:
            raise ValueError("内置评测不可替换。")
        tests = [case.model_dump() for case in payload.tests]
        validate_suite(item, tests)
        if item.get("code") and item.get("kind") != "calculation":
            checks = public_samples(item) + tests
            check = judge.judge(item["code"], checks)
            if check["passed"] != len(checks):
                raise ValueError("参考程序未通过全部测试，请复核输入和预期输出。")
        with self.lib.lock:
            self.load(key, payload.version)
            with self.lib.connection() as db:
                if db.execute(
                    "SELECT 1 FROM oj_submissions WHERE item_id=? LIMIT 1", (key,)
                ).fetchone():
                    raise ValueError("已有正式提交，不能更换评测数据。")
                db.execute(
                    "INSERT OR REPLACE INTO oj_suites VALUES(?,?,?)",
                    (key, uuid4().hex, dump(tests)),
                )
            return self.teacher_view(key)

    def _evaluate(self, payload, suite, compare=True):
        try:
            return self.engine.evaluate(payload.code, suite, payload.language, compare=compare)
        except RuntimeError as exc:
            raise HTTPException(503, "评测服务未完成本次运行，请稍后重试。本次未计分。") from exc

    def run(self, key, payload):
        item, _, _ = self.load(key, payload.version)
        if item.get("kind") == "calculation":
            raise ValueError("计算题请直接提交答案。")
        case = {"input": payload.input, "output": ""}
        compare = payload.sample is not None
        if compare:
            samples = public_samples(item)
            if payload.sample >= len(samples) or samples[payload.sample]["input"] != payload.input:
                raise ValueError("样例内容不匹配，请改用自定义输入。")
            case = samples[payload.sample]
        report = self._evaluate(payload, [case], compare)
        result = report["results"][0]
        data = {k: result[k] for k in ("actual", "verdict", "error", "ms")}
        if data["verdict"] == "CE":
            data["error"] = report.get("compile_output") or data["error"]
        if compare:
            data["expected"] = case["output"]
        elif data["verdict"] in ("AC", "WA"):
            data.update(verdict="OK", error="")
        return data

    def submit(self, key, payload):
        # Serialize formal requests, including retries from other tabs.
        with self.submitting:
            with self.lib.connection() as db:
                db.row_factory = sqlite3.Row
                row = db.execute(
                    "SELECT * FROM oj_submissions WHERE request_id=?",
                    (payload.request_id,),
                ).fetchone()
            if row:
                if row["item_id"] != key or any(
                    row[k] != v for k, v in payload.model_dump().items()
                ):
                    raise HTTPException(409, "提交编号已使用，请重新提交。")
                return _public(row)
            item, suite, _ = self.load(key, payload.version)
            if not suite:
                raise ValueError("本题暂不支持正式提交。")
            if (
                not payload.code.strip()
                or "\0" in payload.code
                or len(payload.code.encode()) > 65536
            ):
                raise ValueError("提交内容为空、超长或含有空字节。")
            if item.get("kind") == "calculation":
                if "language" in payload.model_fields_set:
                    raise ValueError("计算题不接受编程语言。")
                metadata = dict(engine="answer", language_version="", compile_output="")
                passed = int(payload.code.split() == suite[0]["output"].split())
                verdict = "AC" if passed else "WA"
                ms = 0
            else:
                suite = public_samples(item) + suite
                report = self._evaluate(payload, suite)
                metadata = dict(engine=report["engine"], language_version=report["language_version"],
                                compile_output=report.get("compile_output", ""))
                passed = report["passed"]
                failures = [r["verdict"] for r in report["results"] if not r["ok"]]
                verdict = failures[0] if failures else "AC"
                if verdict != "CE":
                    metadata["compile_output"] = ""
                if verdict == "SKIP":
                    verdict = "TLE"
                ms = round(sum(t["ms"] for t in report["results"]), 2)
            # A teacher may have edited or republished the problem during execution.
            with self.lib.lock:
                self.load(key, payload.version)
                return _public(
                    self.lib.record_submission(
                        {
                            **payload.model_dump(),
                            **metadata,
                            "item_id": key,
                            "verdict": verdict,
                            "passed": passed,
                            "total": len(suite),
                            "ms": ms,
                            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        }
                    )
                )

    def history(self, key, student):
        self.lib.snapshot.item(key)
        with self.lib.connection() as db:
            db.row_factory = sqlite3.Row
            return [
                _public(r)
                for r in db.execute(
                    "SELECT * FROM oj_submissions WHERE item_id=? AND student=? ORDER BY id DESC",
                    (key, student),
                )
            ]


@router.get("/{key}")
def describe(key: str, request: Request):
    return request.app.state.oj.describe(key)


@router.get("/{key}/grading")
def grading(key: str, request: Request):
    return request.app.state.oj.teacher_view(key)


@router.post("/{key}/generate")
def generate(key: str, payload: Version, request: Request):
    return request.app.state.oj.generate(key, payload.version)


@router.post("/{key}/grading")
def publish(key: str, payload: Publish, request: Request):
    return request.app.state.oj.publish(key, payload)


@router.get("/{key}/submissions")
def submissions(key: str, request: Request, student: str = Query(min_length=1, max_length=32)):
    return request.app.state.oj.history(key, student)


def _limited(oj, fn, key, payload):
    if not oj.capacity.acquire(blocking=False):
        raise HTTPException(429, "待评测的请求较多，请稍后再试。")
    try:
        return fn(key, payload)
    finally:
        oj.capacity.release()


@router.post("/{key}/run")
def run(key: str, payload: Run, request: Request):
    oj = request.app.state.oj
    return _limited(oj, oj.run, key, payload)


@router.post("/{key}/submit")
def submit(key: str, payload: Submit, request: Request):
    oj = request.app.state.oj
    return _limited(oj, oj.submit, key, payload)
