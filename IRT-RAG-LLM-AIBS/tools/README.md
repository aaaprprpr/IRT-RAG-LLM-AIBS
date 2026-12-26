# 离线制作隐藏用例

桌面端直接读取 `app/oj_extra_cases.json`。下面的工具仅供出题人复核、更新这份数据。运行应用无需安装 CYaRon、Zig 或 testlib。

## 输入和来源

输入约束和公开样例取自 `../学校资料/skill_map/cleaned_problems` 下的同名 Markdown。下表两份 ZIP 保留在本地 `../技术点资料/12-代码自动测试/仓库`。脚本检查原始压缩包的 SHA-256，直接读取包内文件，无需解压到源码目录。

| 本地文件 | 锁定版本 | 用途 |
| --- | --- | --- |
| R22-luogu-dev_cyaron.zip | [CYaRon 0.7.0 · f32ebad](https://github.com/luogu-dev/cyaron/tree/f32ebadc72a9d70f52650e811a67b10919c84401) | 使用 `Vector.random_repeatable_vector` 和 `String.random`，固定种子 20261224 |
| R21-MikeMirzayanov_testlib.zip | [testlib 0.9.52 · 4f3df1d](https://github.com/MikeMirzayanov/testlib/tree/4f3df1d02ff0d5c8c29195b3c7dbec6db45118df) | 直接编译原版 `checkers/wcmp.cpp` 和 `testlib.h`，按空白分词比较两个输出 |

每题新增 3 例，覆盖 P1048 的采药时间限制与重复物品、P1115 的全负数组和正负混合序列、P1177 的大量重复值与数值上下界、P1601 的不等长加数与连续进位。

## Windows CMD

在代码根目录 `IRT-RAG-LLM-AIBS` 下执行。首次准备环境使用 Python 3.12，实测版本 3.12.7。首次安装依赖需要访问软件源，后续生成和校验可以离线进行。

```bat
python -m venv .runtime\oj-tools\venv
.runtime\oj-tools\venv\Scripts\python.exe -m pip install -r tools\requirements-oj.txt
```

默认只核对现有资产。每次运行都在 `.runtime/oj-tools` 的临时目录编译 wcmp，首次编译需要构建 C++ 标准库。编译缓存和虚拟环境留在该目录，临时源码、输入输出和可执行文件用完即清理。

```bat
.runtime\oj-tools\venv\Scripts\python.exe -m tools.oj_data
```

更新数据并检查合并后的题库时执行下列命令。

```bat
.runtime\oj-tools\venv\Scripts\python.exe -m tools.oj_data --write
.runtime\oj-tools\venv\Scripts\python.exe -m pytest -q tests\test_oj_tools.py tests\test_oj_cases.py
```

脚本先检查输入去重和每题最多 12 个隐藏用例的上限。答案由 `app/oj_cases.py` 的算法或 Python 内置排序、大整数计算产生，对照解来自 `tests/test_oj_cases.py`。每个新增输入调用两次 wcmp，独立解应返回 0，将首个数值加一后应返回 1。所有检查通过后，`--write` 才会替换 JSON。脚本不会执行学生代码或题库内的程序。
