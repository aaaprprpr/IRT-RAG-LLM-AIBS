import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pytest
from scipy.special import expit

from app.irt import Calibrator, N_VIRTUAL


@pytest.fixture
def irt_dir():
    with TemporaryDirectory(prefix="irt-") as path:
        yield Path(path)


def problem(key, submitted=0, passed=0, **extra):
    return {
        "id": key,
        "statement": f"计算 {key} 的答案。",
        "skills": ["枚举"],
        "submits": submitted,
        "passes": passed,
        "source": "school",
        **extra,
    }


def answer(student, item, correct):
    return {"student": student, "item_id": item, "correct": correct}


def test_sparse_em_recovers_parameters(irt_dir):
    """在有已知真值的稀疏 2PL 模拟数据上核对方向、尺度和区分度。"""
    rng = np.random.default_rng(625)
    theta = rng.normal(size=(1200, 1))
    a = rng.uniform(0.5, 2, 40)
    b = rng.uniform(-2, 2, 40)
    y = rng.binomial(1, expit(a * (theta - b)))
    observed = rng.random(y.shape) > 0.2
    items = [problem(str(j)) for j in range(40)]
    responses = [answer(i, str(j), y[i, j]) for i, j in zip(*observed.nonzero())]
    fit = Calibrator(items, responses, irt_dir)
    assert fit.stats["converged"]
    assert fit.stats["students"] == 1200
    assert fit.stats["responses"] == observed.sum()
    assert all(fit.params[str(j)]["n"] == observed[:, j].sum() for j in range(40))
    for var, truth, tolerance in (("a", a, 0.18), ("b", b, 0.12)):
        estimated = np.array([fit.params[x["id"]][var] for x in items])
        assert np.corrcoef(estimated, truth)[0, 1] > 0.9
        assert np.mean(abs(estimated - truth)) < tolerance
    json.dumps([fit.stats, fit.matrix(), fit.params], allow_nan=False)


def test_multiple_sources_never_impute_missing_responses(irt_dir):
    items = [
        problem("a", 12000, 10300),
        problem("b"),
        problem("c", 800, 320),
        problem("d"),
        problem("e", source="generated", irt={"a": 1.0, "b": 0.31, "origin": "solver", "n": 3}),
    ]
    responses = [answer("甲", "a", "0"), answer("乙", "a", 0), answer("乙", "b", 1)]
    fit = Calibrator(items, responses, irt_dir)
    assert fit.params["a"]["origin"] == "observed"
    assert fit.params["a"]["n"] == 2
    assert fit.params["a"]["b"] > 0 > fit.params["b"]["b"]
    assert fit.params["c"]["origin"] == "virtual"
    assert fit.params["c"]["n"] == N_VIRTUAL
    assert fit.params["d"]["origin"] == "predicted"
    assert fit.params["d"]["n"] == 0
    assert fit.params["e"] == items[-1]["irt"]
    assert fit.stats["students"] == 2
    assert fit.matrix()["source"] == "observed"
    assert fit.matrix()["items"] == ["a", "b"]
    assert fit.matrix()["rows"][0]["answers"] == [0, None]
    row = fit.matrix(limit=1, offset=1, item_offset=1, columns=1)["rows"][0]
    assert row["student"] == "乙"
    assert row["answers"] == [1]
    assert fit.matrix(source="virtual")["items"] == ["c"]
    assert fit.matrix(offset=2)["rows"] == []
    assert fit.matrix(item_offset=10)["rows"][0]["answers"] == []


def test_virtual_respondents_reproducible_and_not_real(irt_dir):
    items = [problem("easy", 10000, 10000), problem("medium", 10000, 5000), problem("hard", 10000, 0)]
    fit = Calibrator(items, [], irt_dir)
    second = Calibrator(list(reversed(items)), [], irt_dir)
    assert fit.params == second.params
    assert fit.stats["students"] == fit.stats["responses"] == 0
    assert fit.matrix(source="observed")["rows"] == []
    assert fit.matrix()["source"] == "virtual"
    d = [fit.params[x["id"]]["b"] for x in items]
    assert d[0] < d[1] < d[2]
    assert all(math.isfinite(v) for v in d)
    m = np.array([r["answers"] for r in fit.matrix(limit=N_VIRTUAL)["rows"]])
    assert list(m.sum(axis=0)) == [N_VIRTUAL, N_VIRTUAL // 2, 0]


@pytest.mark.parametrize(
    "bad",
    [
        [answer(" ", "a", 1)],
        [answer("a", "unknown", 1)],
        [answer(0, "a", -1)],
        [answer(0, "a", 1), answer(0, "a", 0)],
    ],
)
def test_invalid_responses(irt_dir, bad):
    with pytest.raises(ValueError):
        Calibrator([problem("a")], bad, irt_dir)


def test_prediction_holdout_and_diff_prior(irt_dir):
    def make(i, dense):
        statement = f"给定 {i}，" + ("对每个区间恰好修改一次状态，" * (4 if dense else 0)) + "求和。"
        return problem(str(i), 500, 120 if dense else 380, statement=statement)

    items = [make(i, i % 2 == 1) for i in range(100)]
    easy, hard = [dict(make(i, i % 2 == 1), submits=0, passes=0) for i in (100, 101)]
    fit = Calibrator(items + [easy, hard], [], irt_dir)
    validation = fit.stats["validation"]
    assert validation["target"] == "virtual"
    assert 0 < validation["n"] < len(items)
    assert 0 <= validation["mae_b"] <= validation["rmse_b"]
    assert fit.params["100"]["b"] < fit.params["101"]["b"]
    easy["irt"] = {"a": 1.2, "b": -0.3}
    fixed = fit.predict(easy, easy, {"state": 3})
    assert fixed["b"] == -0.3
    assert fixed["prior_delta"] == fixed["text_delta"] == 0.0
    text = fit.predict(easy, hard, {})
    assert text["text_delta"] > 0
    for dimension in ["state", "constraint", "boundary", "scale"]:
        assert fit.predict(easy, hard, {dimension: 1})["b"] > text["b"]
    with pytest.raises(ValueError):
        fit.predict(easy, hard, {"boundary": 4})
    easy["irt"]["b"] = 6.93
    extreme = fit.predict(easy, hard, dict(scale=3, constraint=3, state=3, boundary=3))
    assert extreme["b"] > 9


def test_fixed_solver_estimate_independent_of_prediction():
    results = [Calibrator.evaluate({"b": 0.1}, count, 4) for count in range(5)]
    assert all(r["origin"] == "solver" for r in results)
    assert results[2]["b"] == 0
    assert results[2]["b"] == Calibrator.evaluate({"b": 3}, 2, 4)["b"]
    assert all(r["b_interval"][0] < r["b"] < r["b_interval"][1] for r in results)
    assert all(x["b"] > y["b"] for x, y in zip(results, results[1:]))
    with pytest.raises(ValueError):
        Calibrator.evaluate({"b": 0}, 0, 0)
    json.dumps(results, allow_nan=False)
