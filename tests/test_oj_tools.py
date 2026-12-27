"""补充用例必须实际参与评测，并满足学校题面的输入边界。"""

import json
from pathlib import Path

import pytest

from app.oj_cases import BASE_SUITES, SUITES


EXTRA = json.loads(
    (Path(__file__).resolve().parents[1] / "app" / "oj_extra_cases.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("key", ["P1048", "P1115", "P1177", "P1601"])
def test_extra_cases(key):
    cases = EXTRA[key]
    assert cases and SUITES[key] == BASE_SUITES[key] + cases
    for case in cases:
        lines = case["input"].splitlines()
        if key == "P1048":
            time, count = map(int, lines[0].split())
            assert 1 <= time <= 1000 and 1 <= count == len(lines) - 1 <= 100
            for line in lines[1:]:
                cost, reward = map(int, line.split())
                assert 1 <= cost <= 100 and 1 <= reward <= 100
        elif key == "P1601":
            assert len(lines) == 2
            assert all(s.isdigit() and 0 <= int(s) <= 10**500 for s in lines)
        else:
            size, data = lines
            values = list(map(int, data.split()))
            limit, low, high = (200000, -10000, 10000) if key == "P1115" else (100000, 1, 10**9)
            assert 1 <= int(size) == len(values) <= limit
            assert all(low <= x <= high for x in values)
