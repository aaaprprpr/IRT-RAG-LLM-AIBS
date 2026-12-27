"""One process owns the question bank's search snapshot and inference queue."""

from contextlib import asynccontextmanager
from typing import Literal
import os
import re
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import model, judge, oj
from .jobs import Jobs
from .library import Library, ROOT, RUNTIME, parse_items, rows
from .synthesis import NAMES, recommend


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Import(Payload):
    text: str = Field(min_length=1, max_length=12_000_000)


class Answers(Import):
    replace: bool = False


class Trial(Payload):
    code: str = Field(min_length=1, max_length=65536)
    tests: list[dict] = Field(min_length=1, max_length=32)


class Rating(Payload):
    reviewer: str = Field(min_length=1, max_length=64)
    token: str = Field(min_length=1, max_length=64)
    score: int = Field(ge=1, le=5)
    note: str = Field(default="", max_length=1000)


class Config(Payload):
    item_id: str = Field(min_length=1, max_length=64)
    target: float = Field(gt=-10, le=12, allow_inf_nan=False)
    tolerance: float = Field(default=0.35, ge=0.01, le=2)
    rounds: int = Field(default=3, ge=1, le=5)
    samples: int = Field(default=2, ge=1, le=8)
    diff: dict[str, int] | None = None
    compare: bool = False
    mode: Literal["none", "naive", "multi"] = "multi"
    kind: Literal["program", "calculation"] = "program"

    @model_validator(mode="after")
    def check_diff(self):
        if self.diff is not None:
            if (
                set(self.diff) != set(NAMES)
                or not any(self.diff.values())
                or any(x not in range(4) for x in self.diff.values())
            ):
                raise ValueError("每项强度应为 0 至 3，至少选择一个算子")
        return self


@asynccontextmanager
async def lifespan(app):
    global library, jobs, environment
    library = Library(data=Path(os.getenv("BANK_DATA", RUNTIME)))
    app.state.oj = oj.OnlineJudge(library)
    jobs = Jobs(library)
    environment = judge.status()
    try:
        yield
    finally:
        jobs.close()
        app.state.oj.engine.close()


app = FastAPI(title="算法题库增强系统", lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(oj.router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def local_only(req: Request, call_next):
    origin = req.headers.get("origin", "")
    if origin and not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost)(?::\d+)?", origin):
        return JSONResponse({"detail": "仅接受本机页面的请求"}, 403)
    if (
        req.method in {"POST", "DELETE"}
        and req.headers.get("x-bank-request") != "1"
        and req.headers.get("content-type", "").split(";")[0] != "application/json"
    ):
        return JSONResponse({"detail": "请使用 JSON 请求"}, 415)
    if int(req.headers.get("content-length", 0)) > 32 * 1024**2:
        return JSONResponse({"detail": "请求超过 32 MiB"}, 413)
    response = await call_next(req)
    if req.url.path in ("/", "/index.html") or req.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.exception_handler(KeyError)
async def missing(req, exc):
    return JSONResponse({"detail": "没有找到这条记录，请刷新"}, 404)


@app.exception_handler(ValueError)
async def bad(req, exc):
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    error = exc.errors()[0]
    return JSONResponse(
        {"detail": "请检查输入字段 " + ".".join(map(str, error["loc"][1:])) + " " + error["msg"]},
        422,
    )


def web_entry():
    # A rebuild can replace the bundle while a teacher keeps the page open.
    try:
        html = (ROOT / "web/dist/index.html").read_text("utf-8")
    except OSError:
        return None
    script = re.search(r'<script\b[^>]*\bsrc="(/assets/[^"]+\.js)"', html)
    return script[1] if script else None


@app.get("/api/meta")
def meta():
    s = library.snapshot
    return dict(
        coverage=library.coverage,
        counts=s.counts,
        tree=s.bank.tree,
        clusters=s.clusters,
        difficulties=s.difficulties,
        knowledge=s.bank.counts,
        stats=s.irt.stats,
        web_entry=web_entry(),
        model=model.status(),
        judge=environment,
    )


@app.get("/api/items")
def items(
    q: str = "",
    skill: str = "",
    cluster: str = "",
    source: str = "",
    difficulty: str = "",
    order: str = "",
    gradable: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(15, ge=1, le=100),
):
    ready = app.state.oj.eligible()
    result = library.snapshot.search(
        q, skill, cluster, source, difficulty, order, offset, limit, ready if gradable else None
    )
    for row in result["rows"]:
        row["gradable"] = row["id"] in ready
    return result


@app.get("/api/items/{key}")
def item(key: str, mode: Literal["none", "naive", "multi"] = "multi"):
    s = library.snapshot
    q = s.item(key)
    q["gradable"] = key in app.state.oj.eligible()
    return dict(
        item=q,
        similar=s.bank.similar(q),
        related=s.bank.related_skills(q),
        evidence=s.bank.retrieve(q, mode),
    )


@app.post("/api/items")
def add(payload: Import):
    return library.update(new=parse_items(rows(payload.text)))


@app.delete("/api/items/{key}")
def remove(key: str):
    return library.update(remove=key)


@app.put("/api/items/{key}")
def edit(key: str, payload: Import, revision: int = Query(ge=0)):
    objects = rows(payload.text)
    if len(objects) != 1:
        raise ValueError("一次只能编辑一道题")
    return library.update(new=parse_items([{**objects[0], "id": key}]), edit_revision=revision)


@app.post("/api/responses")
def upload(payload: Answers):
    return library.update(observations=rows(payload.text), replace=payload.replace)


@app.get("/api/matrix")
def matrix(
    source: str = "auto",
    offset: int = 0,
    item_offset: int = 0,
    columns: int = Query(8, ge=1, le=40),
    limit: int = Query(10, ge=1, le=100),
):
    cal = library.snapshot.irt
    view = cal.matrix(limit, offset, source=source, item_offset=item_offset, columns=columns)
    view["params"] = [cal.params[k] for k in view["items"]]
    return {"stats": cal.stats, "matrix": view}


@app.post("/api/judge")
def run_code(payload: Trial):
    return judge.judge(payload.code, payload.tests)


@app.get("/api/recommend")
def advise(gap: float = Query(0.65, gt=0, le=24)):
    return recommend(gap)


@app.get("/api/runs")
def listing():
    return jobs.listing()


@app.post("/api/runs")
def start(cfg: Config):
    if not environment["available"]:
        raise ValueError("未配置 WASI 运行环境，请执行 python -m app.judge_setup")
    return jobs.start(cfg.model_dump())


@app.get("/api/runs/{rid}")
def detail(rid: str):
    return jobs.detail(rid)


@app.get("/api/runs/{rid}/export")
def export(rid: str):
    data = jobs.detail(rid, True)
    return JSONResponse(
        data, headers={"Content-Disposition": f'attachment; filename="run-{data["id"]}.json"'}
    )


@app.post("/api/runs/{rid}/cancel")
def cancel(rid: str):
    return jobs.cancel(rid)


@app.post("/api/runs/{rid}/save/{index}")
def save(rid: str, index: int):
    return jobs.save(rid, index)


@app.get("/api/blind")
def blind(reviewer: str = Query(min_length=1, max_length=64)):
    return jobs.blind(reviewer.strip())


@app.post("/api/blind")
def score(payload: Rating):
    return jobs.score(**payload.model_dump())


if (ROOT / "web/dist/index.html").is_file():
    app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True), name="web")
