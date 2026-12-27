"""自编的校内评测用例，只供服务端判题使用。题号对应学校 skill_map 中的题面。

每题只涉及标准输入和唯一的精确输出。公开样例不计入这里的隐藏用例。
在启动时用小规模确定性算法计算答案，不执行学生代码或题库中的参考程序。
"""

from bisect import bisect_right
from functools import cmp_to_key
from heapq import heapify, heappop, heappush
from itertools import accumulate, combinations
from math import comb, factorial, isqrt
import json
from pathlib import Path


def _lines(*rows):
    return "\n".join(
        " ".join(map(str, row)) if isinstance(row, (tuple, list)) else str(row) for row in rows
    )


def _case(data, answer):
    return {"input": f"{data}\n", "output": f"{answer}\n"}


def _array(values, answer):
    return _case(_lines(len(values), values), answer)


def _paths(n, m, horse_x, horse_y):
    ways = [[0] * (m + 1) for _ in range(n + 1)]
    for x in range(n + 1):
        for y in range(m + 1):
            distance = (x - horse_x) ** 2 + (y - horse_y) ** 2
            if distance in (0, 5):
                continue
            ways[x][y] = int(x == y == 0)
            if x:
                ways[x][y] += ways[x - 1][y]
            if y:
                ways[x][y] += ways[x][y - 1]
    return ways[n][m]


def _largest(values):
    def compare(a, b):
        return (a + b < b + a) - (a + b > b + a)

    return "".join(sorted(map(str, values), key=cmp_to_key(compare)))


def _cantor(n):
    level = 1
    while n > level:
        n -= level
        level += 1
    a, b = n, level + 1 - n
    return f"{b}/{a}" if level % 2 else f"{a}/{b}"


def _partitions(n, k):
    # 每份减 1 后对分拆图转置，等价于用不超过 k 的正数拼成 n-k。
    ways = [1] + [0] * (n - k)
    for part in range(1, k + 1):
        for total in range(part, len(ways)):
            ways[total] += ways[total - part]
    return ways[-1]


def _sequences(n):
    counts = [0]
    for i in range(1, n + 1):
        counts.append(1 + sum(counts[: i // 2 + 1]))
    return counts[n]


def _preorder(inorder, postorder):
    if not inorder:
        return ""
    root = postorder[-1]
    pivot = inorder.index(root)
    left = _preorder(inorder[:pivot], postorder[:pivot])
    right = _preorder(inorder[pivot + 1 :], postorder[pivot:-1])
    return root + left + right


def _moves(piles):
    # 每个前缀的盈亏恰好决定了对应边界是否必须移牌。
    average = sum(piles) // len(piles)
    return sum(s != i * average for i, s in enumerate(accumulate(piles), 1))


def _prime_sums(values, k):
    def prime(x):
        return x > 1 and all(x % d for d in range(2, isqrt(x) + 1))

    return sum(prime(sum(group)) for group in combinations(values, k))


def _herbs(capacity, herbs):
    best = [0] * (capacity + 1)
    for cost, reward in herbs:
        for t in range(capacity, cost - 1, -1):
            best[t] = max(best[t], best[t - cost] + reward)
    return best[-1]


def _free_space(volume, sizes):
    reachable = 1
    for size in sizes:
        reachable |= reachable << size
    return volume - ((reachable & ((1 << (volume + 1)) - 1)).bit_length() - 1)


def _merge_cost(piles):
    heap = list(piles)
    heapify(heap)
    cost = 0
    while len(heap) > 1:
        total = heappop(heap) + heappop(heap)
        cost += total
        heappush(heap, total)
    return cost


def _max_segment(values):
    smallest = 0
    best = values[0]
    for s in accumulate(values):
        best = max(best, s - smallest)
        smallest = min(smallest, s)
    return best


def _grid(*filled):
    # 直接设计填涂后的图形，用 0 替换圈内的 2 得到输入。
    answer = _lines(*map(list, filled))
    return _case(_lines(len(filled), answer.replace("2", "0")), answer)


def _digits(start, end):
    s = "".join(map(str, range(start, end + 1)))
    return " ".join(str(s.count(str(d))) for d in range(10))


def _inversions(values):
    seen = []
    result = 0
    for x in values:
        pos = bisect_right(seen, x)
        result += len(seen) - pos
        seen.insert(pos, x)
    return result


def _jump(length, rocks, remove):
    # 短序列直接枚举留下的石头。移除石头不会缩短最小距离。
    best = 0
    for kept in combinations(rocks, len(rocks) - remove):
        points = (0, *kept, length)
        best = max(best, min(b - a for a, b in zip(points, points[1:])))
    return best


BASE_SUITES: dict[str, list[dict[str, str]]] = {
    "P1002": [
        _case(_lines(p), _paths(*p))
        for p in [
            (1, 1, 5, 5),
            (2, 2, 2, 2),
            (3, 6, 1, 1),
            (7, 3, 4, 2),
            (4, 12, 6, 11),
            (12, 9, 8, 5),
            (20, 20, 12, 8),
            (19, 20, 20, 18),
        ]
    ],
    "P1003": [
        _case(_lines(len(rugs), *rugs, point), top)
        for rugs, point, top in [
            ([], (1, 1), -1),
            ([(0, 0, 1, 1)], (0, 0), 1),
            ([(1, 3, 4, 2)], (5, 5), 1),
            ([(2, 5, 1, 2), (4, 1, 7, 9)], (3, 4), -1),
            ([(1, 1, 2, 2), (3, 3, 2, 2)], (3, 3), 2),
            ([(0, 0, 20, 20), (5, 5, 4, 9), (9, 3, 1, 1)], (8, 7), 2),
            ([(99999, 99999, 100000, 100000), (0, 0, 1, 1)], (100000, 100000), 1),
            ([(1, 1, 5, 2)] * 10000, (3, 2), 10000),
        ]
    ],
    "P1009": [
        _case(n, sum(factorial(i) for i in range(1, n + 1))) for n in [1, 2, 5, 13, 20, 21, 37, 50]
    ],
    "P1012": [
        _array(a, _largest(a))
        for a in [
            [1],
            [30, 3],
            [9, 90, 99, 909],
            [121, 12, 120, 1212],
            [10, 2, 90, 8, 553],
            [1000000000, 100000000, 1],
            [56, 566, 565, 5656, 5],
            [6, 63, 68, 608] * 5,
        ]
    ],
    "P1014": [_case(n, _cantor(n)) for n in [1, 2, 3, 4, 5, 15, 16, 100, 9999999, 10000000]],
    "P1025": [
        _case(_lines((n, k)), _partitions(n, k))
        for n, k in [(7, 2), (7, 6), (9, 4), (12, 3), (19, 5), (97, 3), (199, 4), (200, 6)]
    ],
    "P1028": [_case(n, _sequences(n)) for n in [1, 2, 3, 5, 8, 31, 234, 999, 1000]],
    "P1030": [
        _case(_lines(mid, post), _preorder(mid, post))
        for mid, post in [
            ("Z", "Z"),
            ("AB", "BA"),
            ("AB", "AB"),
            ("ABCD", "ABDC"),
            ("ABCDEF", "FEDCBA"),
            ("DKBZXQ", "DKQXZB"),
            ("DBEAFCG", "DEBFGCA"),
            ("QWERTYUI", "QEWYUITR"),
        ]
    ],
    "P1031": [
        _array(a, _moves(a))
        for a in [
            [8],
            [9, 9, 9],
            [2, 4],
            [1, 2, 3],
            [3, 1, 3, 1],
            [10, 1, 1, 2, 1],
            [5, 1, 2, 4, 6, 6],
            [10000, 2] * 50,
        ]
    ],
    "P1036": [
        _case(_lines((len(a), k), a), _prime_sums(a, k))
        for k, a in [
            (1, [1, 2]),
            (1, [1, 4, 25, 49]),
            (2, [1, 2, 3, 4]),
            (2, [4, 6, 8]),
            (3, [2, 5, 9, 15, 16, 21]),
            (4, [3, 6, 7, 11, 19]),
            (2, [5000000, 3, 17, 24]),
            (3, list(range(1, 21))),
        ]
    ],
    "P1044": [_case(n, comb(2 * n, n) // (n + 1)) for n in [1, 2, 4, 5, 9, 13, 17, 18]],
    "P1047": [
        _case(
            _lines((length, len(cuts)), *cuts),
            length + 1 - len({x for a, b in cuts for x in range(a, b + 1)}),
        )
        for length, cuts in [
            (1, [(0, 1)]),
            (1, [(1, 1)]),
            (7, [(0, 0), (7, 7)]),
            (10, [(2, 6), (6, 8)]),
            (13, [(3, 4), (0, 7), (1, 2)]),
            (20, [(4, 9), (4, 9), (15, 18)]),
            (25, [(9, 18), (2, 10), (20, 25)]),
            (10000, [(i * 100, i * 100 + 66) for i in range(100)]),
        ]
    ],
    "P1048": [
        _case(_lines((t, len(a)), *a), _herbs(t, a))
        for t, a in [
            (1, [(1, 5)]),
            (1, [(2, 100)]),
            (10, [(3, 9)]),
            (8, [(5, 20), (4, 15), (4, 15)]),
            (10, [(1, 1), (9, 15), (10, 18)]),
            (100, [(30, 30), (25, 31), (20, 20), (19, 28)]),
            (23, [(7, 9), (11, 13), (5, 7), (9, 11), (12, 19), (30, 100)]),
            (1000, [(10, 100)] * 100),
            (1000, [(i, (37 * i) % 100 + 1) for i in range(1, 101)]),
        ]
    ],
    "P1049": [
        _case(_lines(v, len(sizes), *sizes), _free_space(v, sizes))
        for v, sizes in [
            (1, [1]),
            (1, [3, 5]),
            (10, [3]),
            (8, [5, 4, 4]),
            (21, [1, 7, 11]),
            (20, [18, 7, 12, 22]),
            (20000, [511] * 30),
            (20000, [i * i * 5 for i in range(1, 31)]),
        ]
    ],
    "P1055": [
        _case(s, answer)
        for s, answer in [
            ("0-000-00000-0", "Right"),
            ("1-111-11111-1", "Right"),
            ("1-234-56789-X", "Right"),
            ("3-456-00078-0", "3-456-00078-2"),
            ("8-100-00000-1", "8-100-00000-X"),
            ("2-718-28182-X", "2-718-28182-0"),
            ("0-001-00000-4", "Right"),
            ("4-321-00001-X", "4-321-00001-7"),
        ]
    ],
    "P1057": [
        _case(_lines((n, m)), sum(comb(m, i) for i in range(m + 1) if (m - 2 * i) % n == 0))
        for n, m in [(3, 1), (4, 2), (4, 4), (5, 5), (6, 9), (7, 21), (3, 30), (30, 30)]
    ],
    "P1059": [
        _array(a, _lines(len(set(a)), sorted(set(a))))
        for a in [
            [1],
            [1000] * 10,
            [1, 1000, 1, 7],
            [4, 3, 2, 1],
            [23, 44, 4, 23, 9, 9],
            [10, 100, 1000, 2, 11],
            [i * 11 % 53 + 1 for i in range(100)],
        ]
    ],
    "P1067": [
        _case(_lines(len(a) - 1, a), result)
        for a, result in [
            ([1], "1"),
            ([-100], "-100"),
            ([1, 0], "x"),
            ([-1, 1], "-x+1"),
            ([2, -1, -1], "2x^2-x-1"),
            ([-1, 0, 1, 0], "-x^3+x"),
            ([1, -100, 0, 18, -3], "x^4-100x^3+18x-3"),
            ([100] + [0] * 98 + [-1, 1], "100x^100-x+1"),
        ]
    ],
    "P1085": [
        _case(_lines(*days), day)
        for days, day in [
            ([(0, 0)] * 7, 0),
            ([(8, 0), (4, 4)] + [(5, 1)] * 5, 0),
            ([(9, 0)] * 7, 1),
            ([(1, 3)] * 6 + [(9, 9)], 7),
            ([(8, 1), (6, 4), (5, 5), (8, 2), (7, 2), (8, 0), (0, 9)], 2),
            ([(0, 9), (9, 0), (8, 1), (2, 9), (3, 9), (2, 9), (0, 1)], 5),
        ]
    ],
    "P1089": [
        _case(_lines(*months), result)
        for months, result in [
            ([300] * 12, 0),
            ([0] * 12, 4320),
            ([200] * 12, 1440),
            ([349] * 12, -1),
            ([101, 349, 349] + [300] * 9, 121),
            ([100, 301] + [0] * 10, -2),
            ([299] * 11 + [312], -12),
            ([299] * 12, 12),
            ([250, 250] * 6, 720),
        ]
    ],
    "P1090": [
        _array(a, _merge_cost(a))
        for a in [
            [20000],
            [5, 9],
            [7, 3, 9],
            [1, 2, 3, 4, 5],
            [2, 2, 2, 2, 2, 2],
            [9, 1, 99, 8, 101, 125],
            [20000, 1] * 100,
            [1] * 10000,
        ]
    ],
    "P1115": [
        _array(a, _max_segment(a))
        for a in [
            [-10000],
            [0, 0, 0],
            [-9, -2, -6],
            [9, -11, 4, 3],
            [-2, 4, -1, 3, -10],
            [5, -4, 5, -4, 5],
            [-7, 2, -8, 7, 2, 0],
            [10000] * 2048,
        ]
    ],
    "P1162": [
        _grid("111", "121", "111"),
        _grid("010", "121", "010"),
        _grid("0111", "0121", "0111", "0000"),
        _grid("00000", "01110", "01210", "01110", "00000"),
        _grid("11111", "12221", "12111", "12100", "11100"),
        _grid("0001000", "0012100", "0122210", "1222221", "0122210", "0012100", "0001000"),
        _grid("1" * 30, *(["1" + "2" * 28 + "1"] * 28), "1" * 30),
    ],
    "P1177": [
        _array(a, _lines(sorted(a)))
        for a in [
            [1],
            [2, 1],
            [3, 3, 3],
            [10, 2, 1000000000, 2, 11, 3],
            [5, 3, 5, 7, 1],
            list(range(1, 51)),
            list(range(150, 0, -1)),
            [(i * 1234567) % 999983 + 1 for i in range(2048)],
        ]
    ],
    "P1200": [
        _case(_lines(a, b), verdict)
        for a, b, verdict in [
            ("A", "A", "GO"),
            ("A", "B", "STAY"),
            ("ABC", "CAB", "GO"),
            ("ZZZZZZ", "D", "GO"),
            ("MOON", "CAT", "GO"),
            ("FISH", "WOLF", "STAY"),
            ("AB", "BAAAAC", "STAY"),
            ("ZZZZZY", "ZZZZZZ", "STAY"),
        ]
    ],
    "P1303": [
        _case(_lines(x, y), x * y)
        for x, y in [
            (0, 0),
            (1, 9999),
            (10**75, 0),
            (12, 21),
            (123456789, 987654321),
            (10**100 - 1, 10**101 - 1),
            (10**2000, 10**2000),
            (10**2000 - 1, 10**2000 - 1),
        ]
    ],
    "P1427": [
        _case(_lines(a + [0]), _lines(a[::-1]))
        for a in [
            [42],
            [1, 3],
            [1, 1, 2, 1],
            [10, 100, 1000],
            [99, 2147483647, 7, 7, 5],
            [3] * 8,
            list(range(1, 100)),
        ]
    ],
    "P1428": [
        _array(a, _lines([sum(y < x for y in a[:i]) for i, x in enumerate(a)]))
        for a in [
            [0],
            [10, 0],
            [1, 1, 1],
            [2, 3, 2, 3, 2],
            [10, 1, 3, 9, 10],
            list(range(11)),
            list(range(10, -1, -1)),
            [(i * 7) % 11 for i in range(100)],
        ]
    ],
    "P1449": [
        _case(s, value)
        for s, value in [
            ("42.@", 42),
            ("23.4.-@", 19),
            ("9.11.-@", -2),
            ("10.3./@", 3),
            ("2.9.-3./@", -2),
            ("7.3.5.-/@", -3),
            ("14.3.2.+*5./@", 14),
            ("10000.100000.*17.-@", 999999983),
        ]
    ],
    "P1554": [
        _case(_lines((a, b)), _digits(a, b))
        for a, b in [
            (1, 1),
            (10, 10),
            (1, 10),
            (9, 12),
            (98, 105),
            (1000, 1100),
            (9999, 12345),
            (1999999999, 2000000000),
        ]
    ],
    "P1601": [
        _case(_lines(x, y), x + y)
        for x, y in [
            (0, 0),
            (100, 0),
            (9, 1),
            (42, 358),
            (3, 10**30),
            (9876543210, 1234567890),
            (10**500 - 1, 1),
            (10**500, 10**500),
        ]
    ],
    "P1739": [
        _case(s, verdict)
        for s, verdict in [
            ("a@", "YES"),
            ("(a)@", "YES"),
            ("a+b)@", "NO"),
            ("(a+b@", "NO"),
            (")a+((b)@", "NO"),
            ("a)*(b@", "NO"),
            ("(x/(y-z))+(a*b)@", "YES"),
            ("(" * 19 + "a" + ")" * 19 + "@", "YES"),
        ]
    ],
    "P1908": [
        _array(a, _inversions(a))
        for a in [
            [7],
            [3, 3, 3, 3],
            [4, 3, 2, 1],
            [2, 1, 2, 1, 2],
            [1000000000, 1, 1, 1, 1000000000],
            list(range(1, 100)),
            [i % 23 + 1 for i in range(256)],
            list(range(2048, 0, -1)),
        ]
    ],
    "P2678": [
        _case(_lines((length, len(rocks), m), *rocks), _jump(length, rocks, m))
        for length, rocks, m in [
            (1, [], 0),
            (9, [1, 4, 6], 0),
            (10, [1, 9], 2),
            (11, [2, 5, 6, 10], 1),
            (13, [3, 6, 9, 12], 1),
            (30, [2, 7, 8, 16, 22, 26], 3),
            (100, list(range(10, 100, 10)), 4),
            (10**9, [1, 999999999], 1),
        ]
    ],
}

_extra = json.loads(Path(__file__).with_name("oj_extra_cases.json").read_text("utf-8"))
SUITES = {key: cases + _extra.get(key, []) for key, cases in BASE_SUITES.items()}
