"""用本地 CYaRon 生成补充用例，编译 testlib wcmp 校验。用法见 tools/README.md。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

# Support both direct script execution and python -m tools.oj_data.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import oj_cases as oj
from app.paths import ROOT


SOURCES = ROOT.parent / "技术点资料" / "12-代码自动测试" / "仓库"
WORK = ROOT / ".runtime" / "oj-tools"
ASSET = ROOT / "app" / "oj_extra_cases.json"
SEED = 20261224


def archive(name, sha256):
    source = SOURCES / name
    if hashlib.sha256(source.read_bytes()).hexdigest() != sha256:
        raise ValueError(f"{name} 与锁定的上游版本不符，详见 tools/README.md")
    return source


def generate():
    source = archive(
        "R22-luogu-dev_cyaron.zip",
        "1861367c5dc2bff2f96e379d3b95e0454e811fdbcaa6f3e609417120d5034e86",
    )
    # 直接从仓库快照导入，不在系统中安装 CYaRon。
    sys.path.insert(0, str(source / "cyaron-master"))
    try:
        from cyaron import String, Vector
    finally:
        sys.path.pop(0)

    random.seed(SEED)
    vectors = Vector.random_repeatable_vector

    def numbers(n, lo, hi):
        return [value for (value,) in vectors(n, [(lo, hi)])]

    def digits(n):
        return String.random(1, charset="123456789") + String.random(n - 1, charset="0123456789")

    # 最后一株才可采、相同草药也能各采一次、随机时间与价值的取舍。
    herbs = [
        (1, vectors(99, [(2, 100), (1, 100)]) + [[1, 100]]),
        (60, [[31, 91], [30, 85], [30, 85]] + vectors(9, [(32, 100), (1, 100)])),
        (197, vectors(41, [(1, 100), (1, 100)])),
    ]
    segments = [
        numbers(61, -10000, -1),
        [-10000, 10000, *numbers(30, -30, 30), 10000, -10000],
        numbers(256, -10000, 10000),
    ]
    arrays = [
        numbers(128, 1, 5),
        [10**9, 1, *numbers(64, 10**9 - 4, 10**9), 1],
        numbers(256, 1, 10**9),
    ]
    sums = [
        (digits(12), digits(499)),
        (digits(84) + "9" * 416, "1"),
        (digits(500), digits(500)),
    ]
    return {
        "P1048": [oj._case(oj._lines((t, len(a)), *a), oj._herbs(t, a)) for t, a in herbs],
        "P1115": [oj._array(a, oj._max_segment(a)) for a in segments],
        "P1177": [oj._array(a, oj._lines(sorted(a))) for a in arrays],
        "P1601": [oj._case(oj._lines(a, b), int(a) + int(b)) for a, b in sums],
    }


def compile_checker(work):
    source = archive(
        "R21-MikeMirzayanov_testlib.zip",
        "b7bf013ee4555bda94bb0f4616ab7ec33dab62feb2092f69d954cf0a22a1efbd",
    )
    with ZipFile(source) as z:
        for file in ("testlib.h", "checkers/wcmp.cpp"):
            (work / Path(file).name).write_bytes(z.read("testlib-master/" + file))
    # Zig 自带 C++ 工具链和标准库，避免要求桌面环境安装完整的 Windows SDK。
    checker = work / ("wcmp.exe" if os.name == "nt" else "wcmp")
    subprocess.run(
        [sys.executable, "-m", "ziglang", "c++", "-std=c++17", "wcmp.cpp", "-o", checker.name],
        env={**os.environ, "ZIG_GLOBAL_CACHE_DIR": str(WORK / "zig-cache")},
        cwd=work, check=True, timeout=240,
    )
    return checker


def verify(suites, checker):
    # 唯一的对照程序来自本项目测试，不执行学校题面、模型生成内容或提交。
    tests = runpy.run_path(str(ROOT / "tests" / "test_oj_cases.py"))
    work = checker.parent
    for key, cases in suites.items():
        base = oj.BASE_SUITES[key]
        statement = (tests["SCHOOL"] / f"{key}.md").read_text(encoding="utf-8")
        public = tests["SAMPLE"].findall(statement)
        if not public or len(public) != statement.count("## 输入输出样例 #"):
            raise ValueError(f"{key} 学校样例提取不完整")
        if len(base) + len(cases) > 12:
            raise ValueError(f"{key} 超出隐藏用例数量限制")
        seen = {tuple(c["input"].split()) for c in base}
        seen.update(tuple(i.split()) for _, i, _ in public)
        for index, case in enumerate(cases, 1):
            tokens = tuple(case["input"].split())
            if tokens in seen:
                raise ValueError(f"{key} 第 {index} 个新增输入重复")
            seen.add(tokens)
            reference = str(tests[key.lower()](case["input"])) + "\n"
            (work / "case.in").write_bytes(case["input"].encode())
            (work / "case.ans").write_bytes(case["output"].encode())
            # testlib 应接受独立解，拒绝一个数字发生变化的错误输出。
            wrong = reference.split()
            wrong[0] = str(int(wrong[0]) + 1)
            for output, expected in ((reference, 0), (" ".join(wrong) + "\n", 1)):
                (work / "case.out").write_bytes(output.encode())
                result = subprocess.run(
                    [checker, "case.in", "case.out", "case.ans"],
                    cwd=work, capture_output=True, timeout=5,
                )
                if result.returncode != expected:
                    raise ValueError(f"{key} 第 {index} 例 wcmp 校验失败 {result.stderr!r}")
        print(f"{key}  新增 {len(cases)}  隐藏共 {len(base) + len(cases)}  wcmp 正误对照通过")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="校验通过后更新 JSON，默认只核对")
    args = parser.parse_args()
    suites = generate()
    WORK.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=WORK, prefix="_临时可清理-") as tmp:
        verify(suites, compile_checker(Path(tmp)))
        if args.write:
            new = Path(tmp) / ASSET.name
            new.write_bytes((json.dumps(suites, indent=2) + "\n").encode())
            new.replace(ASSET)
        elif json.loads(ASSET.read_text(encoding="utf-8")) != suites:
            raise SystemExit("生成数据与现有 JSON 不符，检查后用 --write 更新")
    print(f"{'已更新' if args.write else '已核对'} {ASSET.name}，CYaRon seed={SEED}")


if __name__ == "__main__":
    main()
