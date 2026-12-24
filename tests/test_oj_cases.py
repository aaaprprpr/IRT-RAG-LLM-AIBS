"""核对隐藏用例和学校原始样例。设置 OJ_WASI=1 可在真实判题器中重放本文件的解法。"""

import inspect
import os
from pathlib import Path
import re

import pytest

from app.oj_cases import SUITES


SCHOOL = Path(__file__).resolve().parents[1] / "学校资料" / "skill_map" / "cleaned_problems"
SAMPLE = re.compile(
    r"### 输入 #(\d+)\s*```\w*\n(.*?)\n```\s*### 输出 #\1\s*```\w*\n(.*?)\n```",
    re.DOTALL,
)


def _numbers(text):
    return list(map(int, text.split()))


# 每个解法独立读取字符串。开 OJ_WASI 时只把这里手写的解法传给沙箱，不执行题库内容。
def p1002(text):
    from functools import cache

    n, m, a, b = _numbers(text)
    forbidden = {(a, b)}
    for dx in (1, -1, 2, -2):
        for dy in (3 - abs(dx), abs(dx) - 3):
            forbidden.add((a + dx, b + dy))
    assert (0, 0) not in forbidden

    @cache
    def count(i, j):
        if min(i, j) < 0 or (i, j) in forbidden:
            return 0
        if i == j == 0:
            return 1
        return count(i, j - 1) + count(i - 1, j)

    return count(n, m)


def p1003(text):
    n, *rugs, query = text.strip().splitlines()
    assert len(rugs) == int(n)
    x, y = _numbers(query)
    for i in range(len(rugs), 0, -1):
        a, b, g, k = _numbers(rugs[i - 1])
        if a <= x <= a + g and b <= y <= b + k:
            return i
    return -1


def p1009(text):
    total, term = 0, 1
    for n in range(1, int(text) + 1):
        term *= n
        total += term
    return total


def p1012(text):
    # 比较无限重复小数对应的精确分数，避免使用拼接比较器。
    from fractions import Fraction

    n, *a = text.split()
    assert int(n) == len(a)
    return "".join(sorted(a, key=lambda x: Fraction(int(x), 10 ** len(x) - 1), reverse=True))


def p1014(text):
    from math import isqrt

    n = int(text)
    d = (isqrt(8 * n - 7) + 1) // 2
    end = d * (d + 1) // 2
    a, b = end - n + 1, n - end + d
    return f"{a}/{b}" if d % 2 else f"{b}/{a}"


def p1025(text):
    n, k = _numbers(text)
    ways = [[0] * (k + 1) for _ in range(n + 1)]
    ways[0][0] = 1
    for i in range(1, n + 1):
        for j in range(1, min(i, k) + 1):
            ways[i][j] = ways[i - 1][j - 1] + ways[i - j][j]
    return ways[n][k]


def p1028(text):
    counts = [0, 1]
    for i in range(2, int(text) + 1):
        counts.append(counts[-1] + (counts[i // 2] if i % 2 == 0 else 0))
    return counts[-1]


def p1030(text):
    order, post = text.split()
    assert sorted(order) == sorted(post) and len(set(order)) == len(order) <= 8
    roots = list(post)

    def tree(lo, hi):
        if lo == hi:
            return ""
        root = roots.pop()
        p = order.index(root, lo, hi)
        right = tree(p + 1, hi)
        return root + tree(lo, p) + right

    return tree(0, len(order))


def p1031(text):
    n, *piles = _numbers(text)
    assert sum(piles) % n == 0 and n == len(piles)
    average = sum(piles) // n
    moves = 0
    for i in range(n - 1):
        if piles[i] != average:
            piles[i + 1] += piles[i] - average
            moves += 1
    return moves


def p1036(text):
    from collections import Counter

    n, k, *values = _numbers(text)
    assert n == len(values) and k < n
    counts = [Counter() for _ in range(k + 1)]
    counts[0][0] = 1
    for v in values:
        for i in range(k, 0, -1):
            counts[i].update({s + v: freq for s, freq in counts[i - 1].items()})
    result = 0
    for s, freq in counts[k].items():
        if s >= 2 and all(s % d != 0 for d in range(2, int(s**0.5) + 1)):
            result += freq
    return result


def p1044(text):
    dp = [1]
    for i in range(int(text)):
        dp.append(sum(dp[j] * dp[i - j] for j in range(i + 1)))
    return dp[-1]


def p1047(text):
    (length, n), *cuts = [_numbers(line) for line in text.strip().splitlines()]
    assert len(cuts) == n
    previous = -1
    total = length + 1
    for a, b in sorted(cuts):
        total -= max(0, b + 1 - max(a, previous + 1))
        previous = max(previous, b)
    return total


def p1048(text):
    (limit, n), *herbs = [_numbers(line) for line in text.strip().splitlines()]
    assert len(herbs) == n and all(1 <= x <= 100 for herb in herbs for x in herb)
    by_cost = {0: 0}
    for w, v in herbs:
        for cost, value in list(by_cost.items()):
            if cost + w <= limit:
                by_cost[cost + w] = max(by_cost.get(cost + w, 0), value + v)
    return max(by_cost.values())


def p1049(text):
    volume, n, *items = _numbers(text)
    assert len(items) == n
    left = {volume}
    for item in items:
        left |= {v - item for v in left if v >= item}
    return min(left)


def p1055(text):
    s = text.strip()
    numbers = s.replace("-", "")
    code = "0123456789X"[sum(i * int(x) for i, x in enumerate(numbers[:-1], 1)) % 11]
    return "Right" if code == s[-1] else s[:-1] + code


def p1057(text):
    n, m = _numbers(text)
    counts = [1] + [0] * (n - 1)
    for _ in range(m):
        counts = [counts[i - 1] + counts[(i + 1) % n] for i in range(n)]
    return counts[0]


def p1059(text):
    n, *a = _numbers(text)
    assert n == len(a)
    seen = [False] * 1001
    for item in a:
        seen[item] = True
    return str(sum(seen)) + "\n" + " ".join(str(i) for i, used in enumerate(seen) if used)


def p1067(text):
    n, *coeff = _numbers(text)
    assert len(coeff) == n + 1 and coeff[0]
    result = ""
    for i, c in enumerate(coeff):
        if not c:
            continue
        power = n - i
        result += "-" if c < 0 else "+" if result else ""
        if power == 0 or abs(c) > 1:
            result += str(abs(c))
        if power:
            result += "x" if power == 1 else f"x^{power}"
    return result


def p1085(text):
    hours = [sum(_numbers(line)) for line in text.strip().splitlines()]
    assert len(hours) == 7
    return hours.index(max(hours)) + 1 if max(hours) > 8 else 0


def p1089(text):
    cash = saved = 0
    expenses = _numbers(text)
    assert len(expenses) == 12
    for month, cost in enumerate(expenses, 1):
        cash += 300 - cost
        if cash < 0:
            return -month
        saved += cash // 100
        cash %= 100
    return saved * 120 + cash


def p1090(text):
    from collections import deque

    n, *piles = _numbers(text)
    assert n == len(piles)
    raw, combined = deque(sorted(piles)), deque()

    def take():
        if raw and (not combined or raw[0] < combined[0]):
            return raw.popleft()
        return combined.popleft()

    cost = 0
    for _ in range(n - 1):
        merge = take() + take()
        combined.append(merge)
        cost += merge
    return cost


def p1115(text):
    n, *values = _numbers(text)
    assert n == len(values)
    current = best = values[0]
    for value in values[1:]:
        current = max(value, current + value)
        best = max(best, current)
    return best


def p1162(text):
    n, *values = _numbers(text)
    assert len(values) == n * n
    unseen = {divmod(i, n) for i, cell in enumerate(values) if not cell}

    def visit(stack):
        while stack:
            p = stack.pop()
            if p in unseen:
                unseen.remove(p)
                i, j = p
                stack.extend([(i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)])

    visit([(i, j) for i, j in unseen if min(i, j) == 0 or max(i, j) == n - 1])
    assert unseen
    for i, j in unseen:
        values[i * n + j] = 2
    visit([next(iter(unseen))])
    assert not unseen
    return " ".join(map(str, values))


def p1177(text):
    from heapq import heapify, heappop

    n, *values = _numbers(text)
    assert len(values) == n
    heapify(values)
    return " ".join(str(heappop(values)) for _ in range(n))


def p1200(text):
    def value(s):
        x = 1
        for c in s:
            x = x * (ord(c) - 64) % 47
        return x

    a, b = text.split()
    return "GO" if value(a) == value(b) else "STAY"


def p1303(text):
    a, b = _numbers(text)
    assert 0 <= a <= 10**2000 and 0 <= b <= 10**2000
    return a * b


def p1427(text):
    *values, stop = _numbers(text)
    assert stop == 0 and 0 not in values
    return " ".join(map(str, reversed(values)))


def p1428(text):
    n, *a = _numbers(text)
    assert len(a) == n
    frequencies = [0] * 11
    output = []
    for value in a:
        output.append(str(sum(frequencies[:value])))
        frequencies[value] += 1
    return " ".join(output)


def p1449(text):
    stack = []
    number = 0
    for s in text.strip():
        if s.isdigit():
            number = number * 10 + int(s)
        elif s == ".":
            stack.append(number)
            number = 0
        elif s == "@":
            assert len(stack) == 1
            return stack[0]
        else:
            b, a = stack.pop(), stack.pop()
            if s == "+":
                stack.append(a + b)
            elif s == "-":
                stack.append(a - b)
            elif s == "*":
                stack.append(a * b)
            elif s == "/":
                stack.append(int(a / b))


def p1554(text):
    start, end = _numbers(text)
    digits = [0] * 10
    for n in range(start, end + 1):
        while n:
            n, d = divmod(n, 10)
            digits[d] += 1
    return " ".join(map(str, digits))


def p1601(text):
    a, b = text.split()
    width = max(len(a), len(b))
    result, carry = "", 0
    for x, y in zip(a.zfill(width)[::-1], b.zfill(width)[::-1]):
        carry, digit = divmod(carry + int(x) + int(y), 10)
        result = str(digit) + result
    return str(carry) + result if carry else result


def p1739(text):
    level = 0
    for c in text.strip():
        level += (c == "(") - (c == ")")
        if level < 0:
            return "NO"
    return "YES" if not level else "NO"


def p1908(text):
    n, *values = _numbers(text)
    assert len(values) == n
    tree = [0] * (n + 1)
    rank = {v: i for i, v in enumerate(sorted(set(values)), 1)}
    count = 0
    for v in values[::-1]:
        i = rank[v] - 1
        while i:
            count += tree[i]
            i -= i & -i
        i = rank[v]
        while i <= n:
            tree[i] += 1
            i += i & -i
    return count


def p2678(text):
    length, n, m, *rocks = _numbers(text)
    assert n == len(rocks) and 0 <= m <= n
    rocks.append(length)
    lo, hi = 0, length + 1
    while lo + 1 < hi:
        distance = (lo + hi) // 2
        removed = previous = 0
        for rock in rocks:
            if rock - previous < distance:
                removed += 1
            else:
                previous = rock
        if removed > m:
            hi = distance
        else:
            lo = distance
    return lo


def test_coverage():
    assert len(SUITES) >= 30
    assert {"P1048", "P1601"} <= SUITES.keys()


@pytest.mark.parametrize("key", sorted(SUITES))
def test_school_suite(key):
    cases = SUITES[key]
    assert 6 <= len(cases) <= 12
    assert len({tuple(c["input"].split()) for c in cases}) == len(cases)
    assert len({tuple(c["output"].split()) for c in cases}) >= 2
    public = []
    if SCHOOL.is_dir():
        statement = (SCHOOL / f"{key}.md").read_text(encoding="utf-8")
        public = [{"input": i + "\n", "output": o + "\n"} for _, i, o in SAMPLE.findall(statement)]
        assert public and len(public) == statement.count("## 输入输出样例 #")
    for c in cases:
        assert c.keys() == {"input", "output"}
        assert 0 < len(c["input"].encode()) <= 1048576
        assert 0 < len(c["output"].encode()) <= 65536
        assert all(c["input"].split() != other["input"].split() for other in public)
    solve = globals()[key.lower()]
    for c in cases + public:
        assert str(solve(c["input"])).split() == c["output"].split()
    if os.environ.get("OJ_WASI") == "1":
        from app.judge import judge

        reference = "\n".join(
            [
                "import sys",
                inspect.getsource(_numbers),
                inspect.getsource(solve),
                f"print({solve.__name__}(sys.stdin.read()))",
            ]
        )
        report = judge(reference, cases + public)
        failures = [r for r in report["results"] if not r["ok"]]
        assert not failures, failures[0]["error"]
