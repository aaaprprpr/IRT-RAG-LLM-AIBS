"""导入学校题面与知识点，构建题目内容聚类及分路词项索引。"""

from collections import Counter, defaultdict
import csv
from decimal import Decimal
from hashlib import sha256
import json
from math import sqrt
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.preprocessing import MultiLabelBinarizer, normalize

from .knowledge import LESSONS, TOPICS, WORKED, infer_skills


def _csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def _count(raw):
    """CSV 中的 k/M 是经上游四舍五入后的数量，不代表独立学生人数。"""
    value = raw.strip().lower()
    scale = {"k": 1_000, "m": 1_000_000}.get(value[-1:], 1)
    return int(Decimal((value[:-1] if scale > 1 else value) or "0") * scale)


def _metadata(root):
    """题号与知识点编号均通过 JSON 映射，不假定 CSV 行序或题号连续。"""

    def mapping(name, key):
        file = root / name
        if not file.exists():
            return {}
        return json.loads(file.read_text("utf-8-sig"))[key]

    names = mapping("problem_map.json", "id2prob")
    skills = mapping("skill_map.json", "id2skill")
    labels = defaultdict(list)
    pairs = root / "luogu_ques_skill.csv"
    if pairs.exists() and names and skills:
        for row in _csv(pairs):
            labels[names[row["problem_id"]]].append(skills[row["skill_id"]])
    metadata = {}
    info_path = root / "clustered_luogu_problem_info.csv"
    for row in _csv(info_path) if info_path.exists() else ():
        pid = row["problem_id"]
        tags = labels.get(pid) or list(filter(None, row["clustered_tags"].split(",")))
        metadata[pid] = {
            "skills": list(dict.fromkeys(tags)),
            "tags": list(filter(None, row["clean_tags"].split(","))),
            "difficulty": row["difficulty"] or "暂无评定",
            "submits": _count(row["submit_count"]),
            "passes": _count(row["pass_count"]),
            "time_limit": row["time_limit"],
            "mem_limit": row["mem_limit"],
        }
    return metadata


def _description(text):
    return text.partition("## 题目描述")[2].partition("\n## 输入格式")[0].strip()


def _placeholder(text):
    return "## 题目描述" in text and _description(text) in {"", "无", "略", "见原题。"}


_BOUND = re.compile(
    r"\\(?:le(?:q(?:slant)?)?|ge(?:q(?:slant)?)?|lt|gt|in|sim)(?![A-Za-z])|[<>≤≥∈]|"
    r"不超过|不少于|小于|大于|至少|至多|范围|上限|取值|\d.{0,8}(?:到|至|~).{0,8}\d|"
    r"限制为|不大于|精度|误差|取模|求模|保证.{0,35}\d"
)
_EXAMPLES = re.compile(r"^## 输入输出样例.*?(?=^## |\Z)", re.M | re.S)


def extract_constraints(statement: str) -> str:
    """抽取带数值的题面原句。剔除代码、样例和插图，不把样例输入当作上界。"""
    text = _EXAMPLES.sub("", statement)
    text = re.sub(r"（?https?://\S+|\x60{3}.*?\x60{3}", "", text, flags=re.S)
    selected = []
    for line in re.split(r"\n|(?<=。)", text):
        line = line.strip(" *\t").removeprefix("- ")
        if (
            line
            and not line.startswith(("#", ">", "!["))
            and re.search(r"\d", line)
            and _BOUND.search(line)
        ):
            selected.append(line)
    return "\n".join(dict.fromkeys(selected))


def school_items(root: Path) -> list[dict]:
    """完整保留 Markdown。缺少统计的题目用 has_metadata=False 标明。"""
    root = Path(root)
    metadata = _metadata(root)
    items = []
    files = {p.stem: p for p in (root / "cleaned_problems").glob("*.md")}
    # 映射表给出的顺序优先，其余题按文件名排，消除文件系统枚举顺序带来的差异。
    ids = [pid for pid in metadata if pid in files] + sorted(files.keys() - metadata.keys())
    for pid in ids:
        statement = files[pid].read_text("utf-8-sig")
        title = statement.partition("\n")[0].removeprefix(f"# {pid} ").removesuffix(f" ({pid})").strip()
        info = metadata.get(pid)
        if info is None:
            hints = infer_skills(title + "\n" + _description(statement))
            info = dict(
                skills=hints,
                tags=[],
                submits=0,
                passes=0,
                difficulty="暂无评定",
                time_limit="",
                mem_limit="",
            )
        items.append(
            {
                "id": pid,
                "title": title or pid,
                "statement": statement,
                "source": "school",
                "solution": "",
                "pitfall": "",
                "constraints": extract_constraints(statement),
                "has_metadata": pid in metadata,
                "incomplete": _placeholder(statement),
                "skill_source": (
                    "school" if pid in metadata else "keywords" if info["skills"] else "none"
                ),
                **info,
            }
        )
    return items


def school_unmatched(root: Path) -> list[dict]:
    """仅有统计、没有题面文件的记录，供单独核查，不编造题干。"""
    root = Path(root)
    found = {p.stem for p in (root / "cleaned_problems").glob("*.md")}
    return [{"id": pid, **row} for pid, row in _metadata(root).items() if pid not in found]


def school_coverage(root: Path, items=None) -> dict:
    """传入已导入的 items 可避免再次读取题面。"""
    root = Path(root)
    rows = school_items(root) if items is None else [v for v in items if v["source"] == "school"]
    metadata = _metadata(root)
    matched = sum(row["id"] in metadata for row in rows)
    return {
        "statements": len(rows),
        "metadata": len(metadata),
        "matched": matched,
        "statement_only": len(rows) - matched,
        "metadata_only": len(metadata) - matched,
        "skill_count": len({skill for row in metadata.values() for skill in row["skills"]}),
        "links": sum(len(row["skills"]) for row in metadata.values()),
        "placeholders": sum(row.get("incomplete", False) for row in rows),
    }


def _tree(items):
    by_topic = defaultdict(set)
    for row in items:
        for name in row["skills"]:
            by_topic[name].add(row["id"])
    sections = [(title, list(notes)) for title, notes in LESSONS.items()]
    extra = sorted(set(by_topic).difference(*(names for _, names in sections)))
    if extra:
        sections.append(("补充知识点", extra))
    result = []
    for chapter, names in sections:
        children = [{"name": key, "count": len(by_topic[key])} for key in names if by_topic[key]]
        if children:
            count = len(set.union(*(by_topic[sub["name"]] for sub in children)))
            result.append({"name": chapter, "count": count, "children": children})
    return result


def _question_text(row):
    title = re.sub(r"\[[^]]*\]|【[^】]*】", "", row.get("title", ""))
    body = row.get("statement", "").partition("## 输入输出样例")[0]
    body = re.sub(r"^# [^\n]*|!\[.*?\]\(.*?\)|https?://\S+|## (题目描述|输入格式|输出格式)", "", body)
    return title + "\n" + title + "\n" + body.strip()[:1800]


# 汉字滑动二元组适合无空格的中文题面，英文、数字作为完整词项。
_TOKEN = re.compile(r"(?=([一-鿿]{2}|(?<![a-z])[a-z]{2,}|(?<!\d)\d{2,}))")
_STOP = {
    "一个",
    "输入",
    "输出",
    "整数",
    "一行",
    "第一",
    "表示",
    "第二",
    "给定",
    "其中",
    "每个",
    "如果",
    "可以",
    "保证",
    "包含",
    "le",
    "leq",
    "ge",
    "geq",
    "times",
    "cdot",
}


def _terms(text):
    tokens = [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]
    # 为短题、纯算式、单字标题保留可查询的词项。
    return tokens or re.findall(r"[一-鿿a-z0-9]+", text.lower()) or ["_"]


def _bag():
    return CountVectorizer(lowercase=False, tokenizer=_terms, token_pattern=None, dtype=np.float32)


def _weights(counts):
    df = counts.getnnz(axis=0)
    idf = np.log((counts.shape[0] + 1) / (df + 0.5)).astype(np.float32)
    return idf


def _cosine_rows(counts, idf):
    rows = counts.tocsr(copy=True)
    rows.data = (1 + np.log(rows.data)) * idf[rows.indices]
    return normalize(rows, copy=False)


def _cluster_features(counts, rows):
    # 极稀有词仅用于精确检索，降维时优先保留有区分度的常见术语。
    df = counts.getnnz(axis=0)
    selected = np.argsort(-df, kind="stable")[:4096]
    words = counts[:, selected]
    features = _cosine_rows(words, _weights(words))
    tags = MultiLabelBinarizer(sparse_output=True).fit_transform(
        [r["skills"] + r["tags"] for r in rows]
    )
    if tags.shape[1]:
        features = sparse.hstack([features, 0.65 * normalize(tags)], format="csr", dtype=np.float32)
        features = normalize(features, copy=False)
    return features


def _cluster(counts, rows):
    """在题面词项和多标签空间做球面 k-means，中心为归一化簇均值。"""
    n = len(rows)
    if n < 2:
        return np.zeros(n, np.int32)
    features = _cluster_features(counts, rows)
    k = min(64, max(2, int(np.sqrt(n))))
    rng = np.random.default_rng(2026)
    centers = features[rng.choice(n, size=k, replace=False)]
    labels = np.full(n, -1, np.int32)
    for _ in range(16):
        new = (features @ centers.T).toarray().argmax(axis=1).astype(np.int32)
        if np.array_equal(new, labels):
            break
        labels = new
        membership = sparse.csr_matrix((np.ones(n, np.float32), (labels, np.arange(n))), shape=(k, n))
        centers = normalize(membership @ features, copy=False)
    return labels


_CONCEPTS = re.compile(
    r"矩阵|棋盘|矩形|坐标|格子|数列|圆形|多边形|三角形|卡牌|游戏|成绩|学生|时间|数量|"
    r"测试用例|最小值|最大值|整数|小数|精度|函数|方程|奶牛|苹果|面积|交换|长度|奇数|偶数|"
    r"判断|位数|距离|高度|代价|路径|树上|最短|城市|概率|路线|单词|字母|取模|求和|递推"
)


def _cluster_names(labels, rows):
    # 簇号区分主知识点相同的子簇。没有代表性知识标签时，用在簇内显著富集的关键词命名。
    counts = defaultdict(Counter)
    concepts = defaultdict(Counter)
    total = Counter()
    sizes = Counter(labels)
    for label, row in zip(labels, rows):
        topics = dict.fromkeys(row["tags"] + row["skills"])
        counts[label].update(topics.keys())
        total.update(topics.keys())
        words = dict.fromkeys(_CONCEPTS.findall(row["statement"][:600]))
        concepts[label].update(words.keys())
    global_words = sum(concepts.values(), Counter())
    names = {}
    for label, freq in counts.items():
        strong = [name for name in freq if freq[name] >= sizes[label] * 0.25]
        best = sorted(strong, key=lambda name: -(freq[name] / (total[name] ** 0.33)))[:2]
        if best:
            caption = " · ".join(best)
        else:
            prominent = [
                w
                for w, count in concepts[label].items()
                if count > max(sizes[label] * 0.12, 1.5 * sizes[label] * global_words[w] / len(rows))
            ]
            terms = sorted(prominent, key=lambda w: -concepts[label][w] / global_words[w] ** 0.5)[:2]
            caption = " · ".join(terms) or "综合问题"
        names[label] = f"{int(label) + 1:02d} {caption}"
    return {row["id"]: names[label] for label, row in zip(labels, rows)}


def _school_index(texts, rows, cache_dir):
    """只缓存学校基底。缓存不使用 pickle，写入以原子替换完成。"""
    cache = None
    if cache_dir:
        cache = Path(cache_dir) / "bank-v1.npz"
        signature = sha256()
        for text, row in zip(texts, rows):
            fields = (text, row["id"], row["tags"], row["skills"])
            signature.update(json.dumps(fields, ensure_ascii=False).encode())
        digest = signature.hexdigest()
        if cache.exists():
            try:
                with np.load(cache, allow_pickle=False) as data:
                    if str(data["digest"]) == digest:
                        vocab = str(data["vocab"]).splitlines()
                        counts = sparse.csr_matrix(
                            (data["data"], data["indices"], data["indptr"]),
                            shape=(len(rows), len(vocab)),
                        )
                        return counts, vocab, data["labels"]
            except (OSError, ValueError, KeyError, EOFError, BadZipFile):
                pass
    vectorizer = _bag()
    counts = vectorizer.fit_transform(texts).tocsr()
    vocab = vectorizer.get_feature_names_out().tolist()
    labels = _cluster(counts, rows)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=cache.parent, delete=False) as temp:
            np.savez(
                temp,
                digest=digest,
                vocab="\n".join(vocab),
                data=counts.data,
                indices=counts.indices,
                indptr=counts.indptr,
                labels=labels,
            )
        Path(temp.name).replace(cache)
    return counts, vocab, labels


def _counts_with_extra(base, vocab, extra):
    """把教师上传文本的新词追加到学校索引，避免未登录词全部消失。"""
    mapping = {term: i for i, term in enumerate(vocab)}
    if extra:
        more = _bag()
        counts = more.fit_transform(extra)
        cols = np.array(
            [mapping.setdefault(t, len(mapping)) for t in more.get_feature_names_out()], dtype=np.int32
        )
        extra_rows = sparse.csr_matrix(
            (counts.data, cols[counts.indices], counts.indptr), shape=(len(extra), len(mapping))
        )
        base.resize((base.shape[0], len(mapping)))
        base = sparse.vstack([base, extra_rows], format="csr")
    return base, mapping


class _Route:
    def __init__(self, docs, counts=None, mapping=None):
        self.docs = docs
        if not docs:
            return
        self.bag = _bag()
        if counts is None:
            counts = self.bag.fit_transform([d["query_text"] for d in docs])
        else:
            self.bag.vocabulary = mapping
            self.bag.transform([""])  # 初始化只读词表
        self.idf = _weights(counts)
        self.vectors = _cosine_rows(counts, self.idf).T.tocsr()
        # Okapi BM25 的倒排权重。查询时只需累加命中词项的列。
        lengths = counts.sum(axis=1).A1
        norm = 1.5 * (0.25 + 0.75 * lengths / max(lengths.mean(), 1))
        weights = counts.copy()
        weights.data = (
            self.idf[counts.indices]
            * (2.5 * counts.data)
            / (counts.data + np.repeat(norm, np.diff(counts.indptr)))
        )
        self.bm25 = weights.T.tocsr()

    def score(self, query: str, plain=False):
        """朴素检索只用 TF-IDF 余弦，相似度融合另加 BM25 倒数排名。"""
        if not self.docs:
            return np.empty(0, dtype=np.float32)
        q = self.bag.transform([query])
        similarity = (_cosine_rows(q, self.idf) @ self.vectors).toarray()[0]
        if plain:
            return similarity
        q.data.fill(1)
        bm = (q @ self.bm25).toarray()[0]
        # 按倒数排名融合两个尺度，零分文档不参与。相同得分获得相同名次。
        combined = 0.50 * similarity
        lexical_support = np.minimum(1.0, similarity * 10)
        for scores in (similarity, bm):
            rank = np.searchsorted(np.sort(-scores), -scores)
            combined += 0.25 * lexical_support * 16 / (16 + rank)
        return combined


def _route_doc(row, text, title, query_text):
    return {
        "id": row["id"],
        "text": text,
        "title": title,
        "query_text": query_text,
        "skills": set(row["skills"]),
        "tags": set(row["tags"]),
    }


def _lessons():
    for entries in LESSONS.values():
        for name, (solution, pitfall) in entries.items():
            yield {
                "id": "note:" + name,
                "title": f"课程笔记 · {name}",
                "skills": [name],
                "tags": [],
                "solution": solution,
                "pitfall": pitfall,
            }
    for name, (solution, pitfall) in TOPICS.items():
        yield {
            "id": "note:" + name,
            "title": f"课程笔记 · {name}",
            "skills": [],
            "tags": [name],
            "solution": solution,
            "pitfall": pitfall,
        }


def _snapshot(item):
    # 仅保留参与索引的字段，避免调用方更新 IRT 参数、作答记录或技能数组时影响检索。
    row = {
        key: item.get(key) or ""
        for key in (
            "id",
            "title",
            "statement",
            "solution",
            "pitfall",
            "constraints",
            "source",
            "skill_source",
        )
    }
    row["skills"] = list(item.get("skills") or [])
    row["tags"] = list(item.get("tags") or [])
    row["incomplete"] = bool(item.get("incomplete", False))
    return row


def _rank(scores, count):
    for idx in np.argsort(-scores, kind="stable")[: max(0, count)]:
        if scores[idx] > 0:
            yield int(idx), round(min(1.0, float(scores[idx])), 5)


class Bank:
    """题库只读快照。新增题面或修改教师材料时重新构建实例。"""

    def __init__(self, items: list[dict], cache_dir: Path | None = None):
        school, other = [], []
        for item in items:
            (school if item.get("source") == "school" else other).append(_snapshot(item))
        rows = school + other
        if len({r["id"] for r in rows}) != len(rows):
            raise ValueError("题库包含重复题号")
        self._rows = rows
        self.tree = _tree(rows)
        # 关联强度只统计人工标签，避免关键词推断与模型生成的题目反过来放大自身关联。
        self._labeled = defaultdict(set)
        for row in rows:
            if row["source"] != "generated" and row["skill_source"] not in {"keywords", "none"}:
                for topic in row["skills"]:
                    self._labeled[topic].add(row["id"])
        self.clusters = {}
        parent_docs = []
        other_docs = {key: [] for key in ("solution", "pitfall", "constraints")}
        for row in rows:
            query = _question_text(row)
            desc = _description(row["statement"]) or row["statement"]
            parent_docs.append(_route_doc(row, desc.strip()[:600], row["title"], query))
            if row["incomplete"]:
                continue
            for key in other_docs:
                text = row[key]
                title = row["title"]
                if key == "constraints" and not text and row["source"] != "school":
                    text = extract_constraints(row["statement"])
                if (
                    not text
                    and key != "constraints"
                    and row["source"] == "school"
                    and row["id"] in WORKED
                ):
                    text = WORKED[row["id"]][0 if key == "solution" else 1]
                    title = "解题笔记 · " + title
                if text.strip():
                    fields = [row["title"], *row["skills"], *row["tags"], text[:1500]]
                    other_docs[key].append(_route_doc(row, text, title, " ".join(fields)))
        for note in _lessons():
            for key in ("solution", "pitfall"):
                text = note[key]
                other_docs[key].append(
                    _route_doc(note, text, note["title"], note["title"] + " " + text)
                )
        self._routes = {key: _Route(docs) for key, docs in other_docs.items()}
        self.counts = {"parent": len(parent_docs), **{k: len(v) for k, v in other_docs.items()}}
        if not rows:
            self._routes["parent"] = _Route([])
            return
        split = len(school) or len(rows)
        texts = [d["query_text"] for d in parent_docs]
        base, vocab, labels = _school_index(texts[:split], rows[:split], cache_dir if school else None)
        counts, mapping = _counts_with_extra(base, vocab, texts[split:])
        self._routes["parent"] = _Route(parent_docs, counts, mapping)
        self.clusters = _cluster_names(labels, rows[:split])
        if rows[split:]:
            # 新题批量投影到最接近的学校簇，教师导入不会改变学校簇号。
            features = _cluster_features(counts, rows)
            membership = sparse.csr_matrix((np.ones(split, np.float32), (labels, np.arange(split))))
            centers = normalize(membership @ features[:split], copy=False)
            proximity = (features[split:] @ centers.T).toarray()
            names = {label: self.clusters[row["id"]] for label, row in zip(labels, rows)}
            for row, scores in zip(rows[split:], proximity):
                self.clusters[row["id"]] = names[scores.argmax()] if scores.max() > 0 else "补充主题"

    def _parent_scores(self, item, naive=False):
        query = _question_text(item)
        scores = self._routes["parent"].score(query, plain=naive)
        skills = set(item.get("skills") or [])
        tags = set(item.get("tags") or [])
        for i, doc in enumerate(self._routes["parent"].docs):
            if doc["id"] == item.get("id") or self._rows[i]["incomplete"]:
                scores[i] = 0.0
            elif not naive:
                shared = len(skills & doc["skills"]) / max(1, len(skills | doc["skills"]))
                detail = len(tags & doc["tags"]) / max(1, len(tags | doc["tags"]))
                scores[i] = 0.72 * scores[i] + 0.17 * shared + 0.11 * detail
        return scores

    def similar(self, item: dict, k: int = 6) -> list[dict]:
        result = []
        for idx, score in _rank(self._parent_scores(item), k):
            row = self._rows[idx]
            result.append(
                {"id": row["id"], "title": row["title"], "score": score, "skills": list(row["skills"])}
            )
        return result

    def related_skills(self, item: dict, k: int = 5) -> list[dict]:
        """以题号集合的余弦衡量技能关系，每个候选仅返回关联最强的已知知识点。"""
        own = set(item.get("skills") or [])
        related = {}
        for seed in sorted(own):
            source = self._labeled.get(seed)
            if not source:
                continue
            for topic, target in self._labeled.items():
                if topic in own:
                    continue
                count = len(source & target)
                if count:
                    score = count / sqrt(len(source) * len(target))
                    if topic not in related or score > related[topic]["score"]:
                        related[topic] = dict(name=topic, via=seed, count=count, score=score)
        ranked = sorted(related.values(), key=lambda d: (-d["score"], -d["count"], d["name"]))
        return [dict(record, score=round(record["score"], 5)) for record in ranked[: max(0, k)]]

    def retrieve(self, item: dict, mode: str = "multi", k: int = 3):
        if mode == "none":
            return {}
        if mode not in ("multi", "naive"):
            raise ValueError("检索模式应为 none、naive 或 multi")
        parents = self._parent_scores(item, naive=mode == "naive")
        ranking = {"parent": parents}
        if mode == "multi":
            anchors = {row["id"]: parents[i] for i, row in enumerate(self._rows)}
            tags = set(item.get("tags") or [])
            skills = set(item.get("skills") or []) or set(infer_skills(_question_text(item)))
            if not skills:
                # 无标签新题仅在本次检索使用近邻知识点，不写回原始资料。
                for idx, score in _rank(parents, 2):
                    if score >= 0.27:
                        skills.update(self._rows[idx]["skills"])
            base = " ".join(sorted(tags | skills)) + "\n" + _question_text(item)
            for key in ("solution", "pitfall", "constraints"):
                route = self._routes[key]
                query = base + "\n" + (item.get(key) or "")[:1000]
                scores = route.score(query)
                for idx, doc in enumerate(route.docs):
                    if doc["id"] == item.get("id"):
                        scores[idx] = 1.0
                        continue
                    s = bool(skills & doc["skills"])
                    t = bool(tags & doc["tags"])
                    related = anchors.get(doc["id"], 0)
                    if key == "constraints":
                        scores[idx] = 0.32 * scores[idx] + 0.48 * related + 0.12 * s + 0.08 * t
                    elif doc["id"].startswith("note:"):
                        # 有明确主题时避免仅因「更新」「元素」等泛词引入无关课程。
                        supported = s or t or doc["id"][5:] in query
                        scores[idx] = 0.38 * scores[idx] + 0.47 * s + 0.60 * t if supported else 0
                    else:
                        scores[idx] = 0.30 * scores[idx] + 0.40 * related + 0.18 * s + 0.12 * t
                        if not (s or t) and scores[idx] < 0.18:
                            scores[idx] = 0
                if key != "constraints" and not scores.any():
                    # 无可识别主题时仅给出通用求解建议，不用未命中的专门算法凑满 k 条。
                    for idx, doc in enumerate(route.docs):
                        if doc["id"] == "note:基础算法":
                            scores[idx] = 0.05
                ranking[key] = scores
        results = {}
        for key, scores in ranking.items():
            hits = []
            for idx, score in _rank(scores, k):
                doc = self._routes[key].docs[idx]
                hits.append(
                    {"id": doc["id"], "title": doc["title"], "text": doc["text"][:900], "score": score}
                )
            results[key] = hits
        return results
