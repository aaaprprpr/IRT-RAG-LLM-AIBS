"""Read-only school corpus plus a local, transactional teacher overlay."""

from collections import Counter
from contextlib import contextmanager
import csv
from dataclasses import dataclass
import io
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock
from uuid import uuid4

from .bank import Bank, school_items, school_coverage
from .irt import Calibrator

ROOT = Path(__file__).resolve().parents[1]
SCHOOL = ROOT / "学校资料" / "skill_map"
RUNTIME = ROOT / ".runtime"


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def rows(text):
    text = text.removeprefix("\ufeff").strip()
    if text.startswith(("[", "{")):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ValueError("JSON 格式错误，请上传对象或数组") from exc
        if isinstance(data, dict):
            data = [data]
    else:
        try:
            data = list(csv.DictReader(io.StringIO(text), strict=True))
        except csv.Error as exc:
            raise ValueError("CSV 格式错误") from exc
    if not data or not all(isinstance(x, dict) for x in data):
        raise ValueError("没有可读取的数据行")
    return data


def _field(row, key, limit=6000):
    s = row.get(key, "")
    if s is None:
        return ""
    if not isinstance(s, (int, str)) or len(str(s)) > limit or "\0" in str(s):
        raise ValueError(f"{key} 超长或格式错误")
    return str(s).strip()


def parse_items(data):
    if len(data) > 1000:
        raise ValueError("单次最多导入 1000 题")
    result = {}
    for i, x in enumerate(data, 1):
        title, statement = _field(x, "title", 180), _field(x, "statement", 30000)
        if not (title and statement):
            raise ValueError(f"第 {i} 条缺少 title 或 statement")
        key = _field(x, "id", 48) or "T" + uuid4().hex[:9].upper()
        if not re.fullmatch(r"[\w-]+", key) or key in result:
            raise ValueError(f"第 {i} 条题号重复或非法，只允许字母、数字、中文、横线和下划线")
        skills = x.get("skills") or []
        if isinstance(skills, str):
            skills = re.split("[,，、;；|]", skills)
        if (
            not isinstance(skills, list)
            or len(skills) > 30
            or any(not isinstance(k, str) or len(k) > 60 for k in skills)
        ):
            raise ValueError(f"第 {i} 条 skills 应为简短标签列表或逗号分隔文本")
        try:
            n, m = (int(_field(x, k) or 0) for k in ("submits", "passes"))
            if not 0 <= m <= n <= 10**10:
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"第 {i} 条提交数或通过数无效") from exc
        result[key] = dict(
            id=key,
            title=title,
            statement=statement,
            skills=list(dict.fromkeys(k.strip() for k in skills if k.strip())),
            difficulty=_field(x, "difficulty", 50) or "未分级",
            submits=n,
            passes=m,
            source="teacher",
            kind="calculation" if x.get("kind") == "calculation" else "program",
            **{k: _field(x, k) for k in ("solution", "pitfall", "constraints")},
        )
    return result


@dataclass(frozen=True)
class Snapshot:
    items: dict
    bank: Bank
    irt: Calibrator
    answers: dict
    counts: dict
    clusters: list
    difficulties: list

    def item(self, key):
        if key not in self.items:
            raise KeyError("找不到题目")
        return {
            **self.items[key],
            "irt": self.irt.params[key],
            "cluster": self.bank.clusters.get(key, ""),
        }

    def search(
        self,
        q="",
        skill="",
        cluster="",
        source="",
        difficulty="",
        order="",
        offset=0,
        limit=15,
        eligible=None,
    ):
        terms = q.strip().lower().split()
        matches = []
        for k, v in self.items.items():
            if eligible is not None and k not in eligible:
                continue
            if source and source != v["source"] or skill and skill not in v["skills"]:
                continue
            if (cluster and self.bank.clusters.get(k) != cluster) or (
                difficulty and v["difficulty"] != difficulty
            ):
                continue
            if terms:
                title = (k + " " + v["title"] + " " + " ".join(v["skills"])).lower()
                if not all(t in title or t in v["statement"].lower() for t in terms):
                    continue
            matches.append(k)
        if order in {"a", "b", "-a", "-b"}:
            matches.sort(key=lambda k: self.irt.params[k][order[-1]], reverse=order.startswith("-"))
        elif terms:
            matches.sort(
                key=lambda k: (
                    q.lower() != k.lower(),
                    not all(t in self.items[k]["title"].lower() for t in terms),
                )
            )
        view = []
        for k in matches[offset : offset + limit]:
            full = self.item(k)
            view.append(
                {
                    field: full.get(field)
                    for field in (
                        "id",
                        "title",
                        "skills",
                        "difficulty",
                        "source",
                        "irt",
                        "cluster",
                        "incomplete",
                        "kind",
                    )
                }
            )
        return {"rows": view, "total": len(matches)}


class Library:
    def __init__(self, root=SCHOOL, data=RUNTIME):
        data.mkdir(exist_ok=True, parents=True)
        self.data = data
        self.db = data / "bank.sqlite3"
        self.lock = Lock()
        self.school = {item["id"]: item for item in school_items(root)}
        self.coverage = school_coverage(root, self.school.values())
        if not self.school:
            raise ValueError("未找到学校题库 Markdown")
        with self.connection() as db:
            db.executescript(
                """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS extra (id TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS answers (student TEXT, item_id TEXT, correct INTEGER, PRIMARY KEY(student,item_id));
            CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reviews (token TEXT, reviewer TEXT, score INTEGER, note TEXT, PRIMARY KEY(token,reviewer));
            CREATE TABLE IF NOT EXISTS oj_suites (
                item_id TEXT PRIMARY KEY, revision TEXT NOT NULL, tests TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS oj_submissions (
                id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, student TEXT NOT NULL,
                item_id TEXT NOT NULL, version TEXT NOT NULL, code TEXT NOT NULL,
                verdict TEXT NOT NULL, passed INTEGER NOT NULL, total INTEGER NOT NULL,
                ms REAL NOT NULL, counted INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS submissions_by_item ON oj_submissions(item_id,student,id);
            CREATE UNIQUE INDEX IF NOT EXISTS one_counted_attempt
                ON oj_submissions(student,item_id) WHERE counted=1;
            """
            )
            existing = {row[1] for row in db.execute("PRAGMA table_info(oj_submissions)")}
            for column, default in (
                ("language", "python"), ("language_version", "3.12.0"),
                ("engine", "wasi"), ("compile_output", ""),
            ):
                if column not in existing:
                    db.execute(f"ALTER TABLE oj_submissions ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")
            extra = {
                key: json.loads(d)
                for key, d in db.execute("SELECT id,data FROM extra ORDER BY rowid DESC")
            }
            answers = {(s, k): y for s, k, y in db.execute("SELECT * FROM answers")}
        self.snapshot = self._build({**extra, **self.school}, answers)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.db, timeout=20)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _build(self, items, answers, bank=None):
        seq = list(items.values())
        if bank is None:
            bank = Bank(seq, self.data)
        responses = [{"student": s, "item_id": k, "correct": y} for (s, k), y in answers.items()]
        cal = Calibrator(seq, responses, self.data)
        return Snapshot(
            items,
            bank,
            cal,
            answers,
            dict(Counter(t["source"] for t in seq)),
            sorted(set(bank.clusters.values())),
            sorted({t["difficulty"] for t in seq}),
        )

    def update(self, new=None, remove=None, observations=None, replace=False, edit_revision=None):
        with self.lock:
            old = self.snapshot
            items, answers = old.items, old.answers.copy()
            bank = old.bank
            if new:
                overlap = new.keys() & items.keys()
                if edit_revision is not None:
                    if len(new) != 1 or len(overlap) != 1:
                        raise ValueError("找不到原来的题目，请刷新")
                    key = next(iter(new))
                    original = old.item(key)
                    if original["source"] != "teacher":
                        raise ValueError("只能修改自行录入的题目")
                    if any(k == key for s, k in answers):
                        raise ValueError("该题已有学生作答，请另存为新题，以免影响历史标定")
                    if original.get("revision", 0) != edit_revision:
                        raise ValueError("题目已被其他页面修改，请刷新后重试")
                    new[key]["revision"] = edit_revision + 1
                elif overlap:
                    raise ValueError("已有题号 " + sorted(overlap)[0] + "，未写入任何题目")
                items = (
                    {**items, **new}
                    if edit_revision is not None
                    else {**dict(reversed(list(new.items()))), **items}
                )
                bank = None
            if remove:
                v = old.item(remove)
                if v["source"] == "school":
                    raise ValueError("学校题库只读")
                if any(k == remove for s, k in answers):
                    raise ValueError("该题已有真实作答，不能删除")
                items = items.copy()
                del items[remove]
                bank = None
            incoming = {}
            if observations is not None:
                if not 1 <= len(observations) <= 200000:
                    raise ValueError("每批作答应有 1 到 200000 条")
                for i, row in enumerate(observations, 1):
                    s, k, y = (_field(row, x, 128) for x in ("student", "item_id", "correct"))
                    if not s or k not in items or y not in {"1", "0"}:
                        raise ValueError(f"第 {i} 条需要匿名学生编号、有效题号和 0 或 1")
                    if (s, k) in incoming or ((s, k) in answers and not replace):
                        raise ValueError(f"第 {i} 条重复作答，请核对数据")
                    incoming[s, k] = int(y)
                answers.update(incoming)
            fresh = self._build(items, answers, bank)
            with self.connection() as db:
                if edit_revision is not None:
                    db.execute("UPDATE extra SET data=? WHERE id=?", (dump(new[key]), key))
                elif new:
                    db.executemany(
                        "INSERT INTO extra VALUES(?,?)", ((k, dump(v)) for k, v in new.items())
                    )
                if remove:
                    db.execute("DELETE FROM extra WHERE id=?", (remove,))
                if remove or edit_revision is not None:
                    db.execute("DELETE FROM oj_suites WHERE item_id=?", (remove or key,))
                if incoming:
                    if replace:
                        db.executemany(
                            "UPDATE oj_submissions SET counted=0 WHERE student=? AND item_id=? AND counted=1",
                            incoming.keys(),
                        )
                    db.executemany(
                        "INSERT OR REPLACE INTO answers VALUES(?,?,?)",
                        ((s, k, y) for (s, k), y in incoming.items()),
                    )
            self.snapshot = fresh
            return {
                "ids": list(new or {}),
                "imported": len(incoming) or len(new or {}),
                "total": len(items),
            }

    def record_submission(self, submission):
        """Caller holds self.lock. Commit the attempt and its first observation together."""
        old = self.snapshot
        pair = submission["student"], submission["item_id"]
        counted = pair not in old.answers
        fresh = old
        if counted:
            y = int(submission["verdict"] == "AC")
            fresh = self._build(old.items, {**old.answers, pair: y}, old.bank)
        with self.connection() as db:
            if counted:
                db.execute("INSERT INTO answers VALUES(?,?,?)", (*pair, y))
            row = db.execute(
                """INSERT INTO oj_submissions
                   (request_id,student,item_id,version,code,verdict,passed,total,ms,counted,created_at,
                    language,language_version,engine,compile_output)
                   VALUES (:request_id,:student,:item_id,:version,:code,:verdict,:passed,
                           :total,:ms,:counted,:created_at,:language,:language_version,:engine,:compile_output)""",
                {**submission, "counted": counted},
            )
        self.snapshot = fresh
        return {**submission, "id": row.lastrowid, "counted": counted}
