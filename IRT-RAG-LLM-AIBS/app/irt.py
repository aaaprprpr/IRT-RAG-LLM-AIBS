"""2PL 标定、题面冷启动与增强题评价。

P(Y_ij=1 | θ_i) = sigmoid(a_j θ_i + d_j)，其中 b_j = -d_j / a_j。
逐人作答和根据提交数模拟的作答分开拟合。绝不把缺测或模拟数据填进真人矩阵。
"""

import hashlib
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.special import betaincinv, expit, logit, ndtri, softmax
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import Ridge


N_VIRTUAL = 128
# 算子增量是可检查的先验。没有同题多版本的逐人作答，不能宣称已学得因果效应。
DIFF_PRIOR = {"scale": 0.16, "constraint": 0.22, "state": 0.30, "boundary": 0.12}


def _fit_items(theta, n, successes, a, d, steps=12):
    """按题并行的带先验 Newton 更新，n 与 successes 为题目 × 能力节点。"""
    # 正态先验 a ~ N(1, .5²), d ~ N(0, 2.5²)，避免稀疏或全对/全错时发散。
    for _ in range(steps):
        p = expit(a[:, None] * theta + d[:, None])
        residual = successes - n * p
        w = n * p * (1.0 - p)
        ga = (residual * theta).sum(axis=1) - 4.0 * (a - 1.0)
        gd = residual.sum(axis=1) - 0.16 * d
        haa = (w * theta**2).sum(axis=1) + 4.0
        had = (w * theta).sum(axis=1)
        hdd = w.sum(axis=1) + 0.16
        da = (ga * hdd - gd * had) / (haa * hdd - had**2)
        new_a = np.clip(a + np.clip(da, -0.75, 0.75), 0.25, 4.0)
        # 若 a 已触及边界，则在新的 a 下更新截距。
        dd = np.clip((gd - had * (new_a - a)) / hdd, -1.5, 1.5)
        change = max(abs(new_a - a).max(), abs(dd).max())
        a, d = new_a, d + dd
        if change < 1e-5:
            break
    return a, d


def _fit_observed(answers):
    """稀疏边际 MAP-EM。能力先验 N(0,1)，用 Gauss-Hermite 对 θ 积分。"""
    n_students, n_items = answers.shape
    # CSR 显式存放 0，结构本身区分答错和未答。
    mask = answers.copy()
    mask.data.fill(1)
    counts = np.asarray(mask.sum(axis=0)).ravel()
    correct = np.asarray(answers.sum(axis=0)).ravel()
    a = np.ones(n_items)
    d = logit((correct + 0.5) / (counts + 1))
    nodes, weights = np.polynomial.hermite.hermgauss(41)
    theta = nodes * math.sqrt(2)
    log_prior = np.log(weights / math.sqrt(math.pi))
    ability = np.empty(n_students)
    batch_size = 8192

    def expectation(a, d, update):
        # 每名学生的 y*d 项与 θ 无关，归一化时抵消。
        normalizer = np.logaddexp(0, a[:, None] * theta + d[:, None])
        n = np.zeros_like(normalizer)
        s = np.zeros_like(normalizer)
        for start in range(0, n_students, batch_size):
            block = slice(start, start + batch_size)
            y, m = answers[block], mask[block]
            log_p = log_prior + (y @ a)[:, None] * theta - m @ normalizer
            posterior = softmax(log_p, axis=1)
            if update:
                n += m.T @ posterior
                s += y.T @ posterior
            else:
                ability[block] = (posterior * theta).sum(axis=1)
        return n, s

    for step in range(60):
        n, s = expectation(a, d, True)
        next_a, next_d = _fit_items(theta, n, s, a, d, steps=5)
        change = max(abs(next_a - a).max(), abs(next_d - d).max())
        a, d = next_a, next_d
        if change < 1e-4:
            break
    expectation(a, d, False)
    return a, d, ability, counts, step + 1, bool(change < 1e-4)


def _virtual(items):
    """将汇总率转换为固定能力网格上的二元情景，汇总率本身无法识别区分度。"""
    theta = ndtri((np.arange(N_VIRTUAL) + 0.5) / N_VIRTUAL)
    theta = np.random.default_rng(2026).permutation(theta)
    answers = np.zeros((len(items), N_VIRTUAL), dtype=np.int8)
    for i, item in enumerate(items):
        submitted, passed = int(item["submits"]), int(item["passes"])
        if not 0 <= passed <= submitted:
            raise ValueError(f"{item['id']} 的通过数与提交数不匹配")
        # 同一题使用稳定的随机种子，导入或移除其他题时不改变该题的虚拟作答。
        digest = hashlib.blake2s(item["id"].encode(), digest_size=8).digest()
        rng = np.random.default_rng(int.from_bytes(digest, "little"))
        # 在 a=1 假设下为 θ 加 logistic 误差，按平滑通过率选定答对人数。
        k = round(N_VIRTUAL * (passed + 0.5) / (submitted + 1))
        if k:
            selected = np.argpartition(theta + rng.logistic(size=N_VIRTUAL), -k)[-k:]
            answers[i, selected] = 1
    a, d = _fit_items(theta, 1.0, answers, np.ones(len(items)), np.zeros(len(items)))
    return a, d, theta, answers.T


def _params(a, b, origin, n):
    return {"a": round(float(a), 5), "b": round(float(b), 5), "origin": origin, "n": int(n)}


# 只使用可以在作答前获得的特征。训练和预测均不读取题目难度标签、通过数或提交数。
_POWERS = re.compile(r"10\s*\^\s*\{?\s*([0-9]{1,2})")
_NUMBERS = re.compile(r"(?<![0-9])[0-9]{1,18}(?![0-9])")
_TERMS = {
    "限制": re.compile(r"必须|要求|至少|至多|恰好|不能|不超过|不小于|不允许|满足"),
    "比较": re.compile(r"\\(?:leq?|geq?|neq?)\b|[<>≤≥≠]"),
    "分支": re.compile(r"如果|若|否则|当且仅当|同时|或者|保证"),
    "边界": re.compile(r"无解|不存在|重复|相同|负数|为空|最大值|最小值|边界|特殊"),
    "状态": re.compile(r"状态|转移|维度|区间|连续|子集|路径|方案|操作|修改|查询"),
    "数学": re.compile(r"\\(?:sum|prod|frac|mod|log|sqrt)|[+*/^=]|取模|整除"),
    "样例": re.compile(r"样例|示例|sample", re.I),
}


def _features(text, skills):
    # 忽略 Markdown 样例中的长数列及链接，避免以样例文件规模替代真实约束。
    text = re.sub(r"\x60\x60\x60.*?\x60\x60\x60|https?://\S+", " ", text, flags=re.S)
    power = min(18, max(map(int, _POWERS.findall(text)), default=0))
    numbers = _NUMBERS.findall(text)
    largest = max(map(int, numbers), default=0)
    x = {name: math.log1p(len(rx.findall(text))) for name, rx in _TERMS.items()}
    x.update(
        {
            "题面长度": math.log1p(len(text)),
            "数字数": math.log1p(len(numbers)),
            "数量级": max(power, math.log10(largest + 1)) / 6,
            "技能数": math.log1p(len(skills)),
        }
    )
    x.update({f"技能/{skill}": 1.0 for skill in skills})
    return x


_school_features = lru_cache(maxsize=8192)(_features)


def _item_features(item):
    extract = _school_features if item.get("source") == "school" else _features
    return extract(item.get("statement", ""), tuple(item.get("skills") or []))


class _TextModel:
    """双输出岭回归。按题面稳定划分留出集，验证后全量重拟合。"""

    def __init__(self, items, params):
        self.validation = {"target": "none", "n": 0, "mae_b": None, "rmse_b": None, "mae_a": None}
        self.model = None
        training = [x for x in items if x["id"] in params and x.get("statement", "").strip()]
        if len(training) < 5:
            return
        labels = [params[x["id"]] for x in training]
        features = [_item_features(x) for x in training]
        y = np.array([[p["a"], p["b"]] for p in labels])
        # 小样本实测题有较强先验收缩，减少其对回归参数的影响。
        weights = np.array([min(1.0, p["n"] / 25) for p in labels])
        test = np.array(
            [hashlib.blake2s(x["statement"].strip().encode()).digest()[0] < 51 for x in training]
        )
        self.model = Ridge(alpha=12, solver="lsqr", tol=1e-6)
        if test.sum() > 0 and (~test).sum() >= 5:
            encoder = DictVectorizer()
            train_x = encoder.fit_transform([x for x, hold in zip(features, test) if not hold])
            test_x = encoder.transform([x for x, hold in zip(features, test) if hold])
            self.model.fit(train_x, y[~test], sample_weight=weights[~test])
            error = self.model.predict(test_x) - y[test]
            groups = Counter(p["origin"] for p, included in zip(labels, test) if included)
            self.validation = {
                "target": next(iter(groups)) if len(groups) == 1 else "mixed",
                "n": len(error),
                "counts": dict(groups),
                "mae_b": round(float(np.abs(error[:, 1]).mean()), 5),
                "rmse_b": round(float(np.sqrt(np.mean(error[:, 1] ** 2))), 5),
                "mae_a": round(float(np.abs(error[:, 0]).mean()), 5),
            }
        self.vectorizer = DictVectorizer()
        X = self.vectorizer.fit_transform(features)
        self.model.fit(X, y, sample_weight=weights)

    def predict(self, items):
        if self.model is None:
            return np.tile([1.0, 0.0], (len(items), 1))
        X = self.vectorizer.transform([_item_features(x) for x in items])
        return np.clip(self.model.predict(X), [0.25, -5.0], [4.0, 5.0])


class Calibrator:
    """一个不可变题库版本对应一次标定。仅在进程内缓存学校特征，不落盘学生信息。"""

    def __init__(self, items: list[dict], responses: list[dict], cache_dir: Path):
        self.params = {}
        self._students, self._observed = {}, {}
        self._simulated = []
        self._matrix = None
        self._virtual_matrix = None
        ids = {item["id"] for item in items}
        if len(ids) != len(items):
            raise ValueError("题库包含重复题号")
        steps, converged = 0, None
        if responses:
            steps, converged = self._read_observed(responses, ids)

        aggregated = [x for x in items if x["id"] not in self.params and int(x.get("submits") or 0) > 0]
        if aggregated:
            a, d, self._virtual_theta, self._virtual_matrix = _virtual(aggregated)
            self._simulated = [x["id"] for x in aggregated]
            for key, slope, intercept in zip(self._simulated, a, d):
                self.params[key] = _params(slope, -intercept / slope, "virtual", N_VIRTUAL)

        self._model = _TextModel(items, self.params)
        cold = []
        for item in items:
            if item["id"] in self.params:
                continue
            previous = item.get("irt") or {}
            if item.get("source") == "generated" and previous.get("origin") in {"predicted", "solver"}:
                self.params[item["id"]] = _params(
                    previous["a"], previous["b"], previous["origin"], previous.get("n", 0)
                )
            else:
                cold.append(item)
        if cold:
            for item, (a, b) in zip(cold, self._model.predict(cold)):
                self.params[item["id"]] = _params(a, b, "predicted", 0)

        counts = Counter(p["origin"] for p in self.params.values())
        self.stats = {
            "items": len(items),
            "students": len(self._students),
            "responses": len(responses),
            "observed": counts["observed"],
            "virtual": counts["virtual"],
            "predicted": counts["predicted"],
            "solver": counts["solver"],
            "virtual_students": N_VIRTUAL if aggregated else 0,
            "iterations": steps,
            "converged": converged,
            "validation": self._model.validation,
            "method": "2PL · 正态能力先验 · 边际 MAP-EM",
            "note": (
                "上传作答单独标定，缺测不计错。学校提交汇总只能模拟作答，不能识别真实区分度。"
                "缺少作答时采用题面特征预测，数据不足时回退至 a=1、b=0。"
                "留出误差仅针对相应来源的标定参数。"
            ),
        }

    def _read_observed(self, responses, ids):
        rows, cols, values = [], [], []
        for r in responses:
            student = "" if r.get("student") is None else str(r["student"]).strip()
            key, y = r.get("item_id"), r.get("correct")
            if not student or key not in ids or y not in (0, 1, "0", "1"):
                raise ValueError("作答需包含非空学号、有效题号和 0 或 1")
            rows.append(self._students.setdefault(student, len(self._students)))
            cols.append(self._observed.setdefault(key, len(self._observed)))
            values.append(int(y))
        self._matrix = csr_matrix((values, (rows, cols)), dtype=np.float64)
        if self._matrix.nnz != len(responses):
            raise ValueError("同一学生对同一题仅保留一次作答")
        a, d, self._theta, n, steps, converged = _fit_observed(self._matrix)
        for i, key in enumerate(self._observed):
            self.params[key] = _params(a[i], -d[i] / a[i], "observed", n[i])
        return steps, converged

    def matrix(self, limit=10, offset=0, *, source="auto", item_offset=0, columns=8):
        """切片仅稠密化当前视口。未作答为 None，答错为 0。"""
        if source == "auto":
            source = "observed" if self._students else "virtual"
        if source not in {"observed", "virtual"} or min(limit, offset, item_offset, columns) < 0:
            raise ValueError("无效的作答矩阵范围或数据来源")
        real = source == "observed"
        names = (
            list(self._students)
            if real
            else [f"V{i + 1:03}" for i in range(self.stats["virtual_students"])]
        )
        ids = list(self._observed) if real else self._simulated
        keys = ids[item_offset : item_offset + columns]
        rows = []
        for i in range(offset, min(offset + limit, len(names))):
            if real:
                start, end = self._matrix.indptr[i : i + 2]
                answers = [None] * len(keys)
                for k in range(start, end):
                    j = self._matrix.indices[k] - item_offset
                    if 0 <= j < len(keys):
                        answers[j] = int(self._matrix.data[k])
                theta = self._theta[i]
            else:
                answers = self._virtual_matrix[i, item_offset : item_offset + columns].tolist()
                theta = self._virtual_theta[i]
            rows.append({"student": names[i], "theta": round(float(theta), 4), "answers": answers})
        return {
            "source": source,
            "items": keys,
            "rows": rows,
            "total": len(names),
            "offset": offset,
            "item_total": len(ids),
            "item_offset": item_offset,
        }

    def predict(self, parent: dict, candidate: dict, diff: dict):
        """以母题为锚，叠加回归变化和明示先验，避免把目标 b 泄露给预测器。"""
        (a0, b0), (a1, b1) = self._model.predict([parent, candidate])
        anchor = parent.get("irt") or self.params.get(parent.get("id")) or {"a": a0, "b": b0}
        levels = {k: int(diff.get(k, 0)) for k in DIFF_PRIOR}
        if any(v not in range(4) for v in levels.values()):
            raise ValueError("Diff 各维度强度应为 0 到 3")
        changed = parent["statement"].split() != candidate["statement"].split()
        prior = sum(DIFF_PRIOR[k] * v for k, v in levels.items()) if changed else 0.0
        text_delta = 0.6 * (b1 - b0) if changed else 0.0
        b = anchor["b"] + prior + text_delta
        a = np.clip(anchor["a"] + (0.6 * (a1 - a0) if changed else 0), 0.25, 4)
        return {
            **_params(a, b, "predicted", 0),
            "prior_delta": round(prior, 5),
            "text_delta": round(float(text_delta), 5),
        }

    @staticmethod
    def evaluate(predicted: dict, passed: int, total: int):
        """独立整题作答的难度代理。只有一个固定模型，无法同时估计斜率和难度。"""
        if total <= 0 or not 0 <= passed <= total:
            raise ValueError("需提供有效的独立解题成功次数与总次数")
        # 固定 θ=0、a=1；Jeffreys 平滑，0 次成功与全成功均得到有限 b。
        alpha, beta = passed + 0.5, total - passed + 0.5
        b = math.log(beta / alpha)
        interval = -logit(np.clip(betaincinv(alpha, beta, [0.975, 0.025]), 1e-15, 1 - 1e-15))
        return {
            **_params(1, b, "solver", total),
            "passed": passed,
            "rate": passed / total,
            "b_interval": [round(float(x), 5) for x in interval],
            "error": round(abs(float(predicted["b"]) - b), 5),
            "note": "固定解题模型的难度代理，θ=0、a=1，区间为 95% 后验可信区间。",
        }
