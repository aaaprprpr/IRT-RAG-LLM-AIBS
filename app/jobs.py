"""Single inference queue. SQLite journals every completed round and its provenance."""

import json
import secrets
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from statistics import mean

from . import model
from .library import dump
from .synthesis import enhance, MODES

ACTIVE = {"queued", "running", "cancelling"}


class Cancelled(Exception):
    pass


def public(run, full=False):
    out = {k: v for k, v in run.items() if k not in {"parent", "results"}}
    out["parent"] = {
        k: run["parent"].get(k)
        for k in ("id", "title", "irt", "skills", "statement")
        if full or k != "statement"
    }
    out["valid"] = sum(r["valid"] for r in run["results"])
    out["count"] = len(run["results"])
    if full:
        out["results"] = [
            {k: v for k, v in r.items() if k not in {"audit", "token"}} for r in run["results"]
        ]
    return out


def summary(results, review, snapshot):
    def avg(data):
        return round(mean(data), 5) if data else None

    output = []
    for mode in MODES:
        records = [r for r in results if r["mode"] == mode]
        valid = [r for r in records if r["valid"]]
        if not records:
            continue
        scores = [s for r in valid for s in review.get(r["token"], [])]
        measured = []
        for r in valid:
            actual = snapshot.irt.params.get(r["item"]["id"])
            if actual and actual["origin"] == "observed":
                measured.append(abs(r["prediction"]["b"] - actual["b"]))
        solver = [r["solver"] for r in valid if r.get("solver")]
        checks = [r["check"] for r in records if r.get("check")]
        total = sum(c["total"] for c in checks)
        output.append(
            {
                "mode": mode,
                "rounds": len(records),
                "valid": len(valid),
                "delta": avg([r["delta"] for r in valid]),
                "target_mae": avg([r["target_error"] for r in valid if "target_error" in r]),
                "proxy_mae": avg([s["error"] for s in solver]),
                "observed_mae": avg(measured),
                "observed_n": len(measured),
                "success": avg([s["rate"] for s in solver]),
                "code_rate": round(sum(c["passed"] for c in checks) / total, 5) if total else None,
                "ratings": len(scores),
                "rating": avg(scores),
            }
        )
    return output


class Jobs:
    def __init__(self, library):
        self.lib = library
        self.guard = threading.RLock()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="generation")
        with self.lib.connection() as db:
            self.runs = {
                k: json.loads(d) for k, d in db.execute("SELECT id,data FROM runs ORDER BY rowid")
            }
        self.tokens = {}
        for run in self.runs.values():
            if run["status"] in ACTIVE:
                run.update(status="interrupted", stage="服务中断，已保留完成的轮次")
                self._write(run)
            if (
                run["status"] == "done"
                and run["config"]["compare"]
                and len({r["mode"] for r in run["results"] if r["valid"]}) < len(MODES)
            ):
                run.update(status="partial", stage="部分组未产生通过验证的题目")
            for r in run["results"]:
                if run["config"]["compare"] and r["valid"]:
                    self.tokens[r["token"]] = r["item"]

    def _write(self, run):
        with self.lib.connection() as db:
            db.execute(
                "INSERT INTO runs VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                (run["id"], dump(run)),
            )

    def start(self, cfg):
        snap = self.lib.snapshot
        parent = snap.item(cfg["item_id"])
        if parent.get("incomplete"):
            raise ValueError("原题缺少有效题面，请另选题目或补齐题面后重新录入")
        if cfg["target"] <= parent["irt"]["b"]:
            raise ValueError("目标难度必须高于当前母题难度")
        if not model.status()["available"]:
            raise ValueError("未连接 DeepSeek Harness，请检查登录状态和本机网关")
        with self.guard:
            active = [r for r in self.runs.values() if r["status"] in ACTIVE]
            for r in active:
                if r["config"] == cfg:
                    return public(r)
            if len(active) >= 6:
                raise ValueError("生成队列已满，请稍后重试")
            rid = secrets.token_hex(6)
            run = {
                "id": rid,
                "time": datetime.now().isoformat(timespec="seconds"),
                "status": "queued",
                "stage": "等待模型",
                "parent": parent,
                "config": cfg,
                "model": model.status(),
                "results": [],
            }
            self._write(run)
            self.runs[rid] = run
            self.worker.submit(self._run, run, snap)
            return public(run)

    def _run(self, run, snap):
        def phase(mode, step, stage):
            with self.guard:
                if run["status"] == "cancelling":
                    raise Cancelled
                run.update(status="running", mode=mode, step=step, stage=stage)

        try:
            for r in enhance(run["parent"], run["config"], snap.bank, snap.irt, phase):
                with self.guard:
                    if run["status"] == "cancelling":
                        raise Cancelled
                    if "item" in r:
                        r["item"]["id"] = "G" + secrets.token_hex(5).upper()
                    r["token"] = secrets.token_hex(12)
                    if run["config"]["compare"] and r["valid"]:
                        self.tokens[r["token"]] = r["item"]
                    run["results"].append(r)
                    self._write(run)
            ok = any(r["valid"] for r in run["results"])
            partial = run["config"]["compare"] and len(
                {r["mode"] for r in run["results"] if r["valid"]}
            ) < len(MODES)
            state = ("partial" if partial else "done") if ok else "failed"
            detail = (
                ("部分组未产生通过验证的题目" if partial else "已完成")
                if ok
                else "未产生通过验证的题目"
            )
        except Cancelled:
            state, detail = "cancelled", "已取消"
        except Exception:
            traceback.print_exc()
            state, detail = "failed", "任务异常，详见本地服务日志"
        with self.guard:
            if run["status"] == "cancelling":
                state, detail = "cancelled", "已取消"
            run.update(status=state, stage=detail)
            self._write(run)

    def cancel(self, rid):
        with self.guard:
            run = self.runs[rid]
            if run["status"] in ACTIVE:
                run.update(status="cancelling", stage="当前调用结束后取消")
                self._write(run)
            return public(run)

    def close(self):
        with self.guard:
            for r in self.runs.values():
                if r["status"] in ACTIVE:
                    r["status"] = "cancelling"
        self.worker.shutdown(wait=True)

    def listing(self):
        with self.guard:
            return [public(r) for r in reversed(self.runs.values())]

    def detail(self, rid, export=False):
        with self.guard, self.lib.connection() as db:
            run = self.runs[rid]
            ratings = {}
            comments = {}
            for token, score, note in db.execute("SELECT token,score,note FROM reviews"):
                ratings.setdefault(token, []).append(score)
                comments.setdefault(token, []).append({"score": score, "note": note})
            view = public(run, True)
            snap = self.lib.snapshot
            view["metrics"] = summary(run["results"], ratings, snap)
            for raw, row in zip(run["results"], view["results"]):
                row["saved"] = row.get("item", {}).get("id") in snap.items
                row["reviews"] = comments.get(raw["token"], [])
                if export:
                    row["audit"] = raw["audit"]
            if export:
                view["parent"] = run["parent"]
            return view

    def save(self, rid, index):
        with self.guard:
            run = self.runs[rid]
            if index < 0 or index >= len(run["results"]):
                raise ValueError("无此轮次")
            r = run["results"][index]
            if not r["valid"]:
                raise ValueError("题目未通过验证，不能入库")
            q = {
                **r["item"],
                "parent_id": run["parent"]["id"],
                "run_id": rid,
                "irt": r["prediction"],
                "diff": r["diff"],
                "mode": r["mode"],
            }
        return self.lib.update(new={q["id"]: q})

    def blind(self, reviewer):
        with self.guard, self.lib.connection() as db:
            done = {r[0] for r in db.execute("SELECT token FROM reviews WHERE reviewer=?", (reviewer,))}
            left = list(self.tokens.keys() - done)
            if not left:
                return {"remaining": 0}
            token = secrets.choice(left)
            item = self.tokens[token]
            return {
                "remaining": len(left),
                "token": token,
                "title": item["title"],
                "kind": item["kind"],
                "statement": item["statement"],
            }

    def score(self, reviewer, token, score, note):
        with self.guard, self.lib.connection() as db:
            if token not in self.tokens:
                raise ValueError("该盲评题目不存在")
            if (
                db.execute(
                    "INSERT OR IGNORE INTO reviews VALUES(?,?,?,?)", (token, reviewer, score, note)
                ).rowcount
                == 0
            ):
                raise ValueError("该评审编号已提交过这道题")
        return {"ok": True}
