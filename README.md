# 融合IRT引导与RAG的LLM算法题库合成方法设计与实现

Design and Implementation of an IRT-Guided and RAG-Enhanced LLM-Based Algorithmic Item Bank Synthesis Method

## 【环境】

| 组件 | 运行环境 |
| --- | --- |
| 后端 | Windows 64 位，Python 3.12，FastAPI、Uvicorn，数据保存在 SQLite 中 |
| 前端 | Node.js 24、npm，使用 React、TypeScript、Vite 和 Ant Design |
| 桌面端 | pywebview 和 Microsoft Edge WebView2 运行时 |
| 题库数据 | 源码运行时读取 `..\学校资料\skill_map\`。`学校资料` 与 `IRT-RAG-LLM-AIBS` 两个目录同级 |
| 模型 | 题目生成和独立解题均通过 DeepSeek Harness 调用 DeepSeek V4.1 Flash。使用前需登录并启用网关，默认端口为 `8326` |
| 判题 | 本地使用 WASI 运行 Python 3.12。通过 SSH 连接服务器上的 go-judge 后，作答区支持 Python、Java、C 和 C++ |

## 【运行方式】

以下命令均在 `IRT-RAG-LLM-AIBS` 根目录的 Windows CMD 中执行。

**浏览器版**

如果默认 Python 环境已装好依赖，双击 `启动.cmd` 即可。使用 `.venv` 虚拟环境时，在 CMD 中执行以下两行。

```bat
call .venv\Scripts\activate.bat
启动.cmd
```

脚本会按需安装前端依赖并构建页面。服务启动后，在浏览器地址栏输入 `127.0.0.1:8765`。在 CMD 中按 `Ctrl+C` 停止服务。

**首次配置源码环境**

确认 `..\学校资料\skill_map\` 中包含 `cleaned_problems` 题面目录、`problem_map.json`、`skill_map.json`、`luogu_ques_skill.csv` 和 `clustered_luogu_problem_info.csv`。首次安装需要联网。

```bat
python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install "fastapi>=0.115,<1" "uvicorn>=0.30,<1" "pydantic>=2.8,<3" requests jsonschema
python -m pip install numpy scipy scikit-learn
python -m app.judge_setup
```

最后一条命令安装并自检题目增强所需的本地 Python 沙箱。使用多语言判题时，还需安装 Windows OpenSSH 客户端，并将配对文件放在 `%LOCALAPPDATA%\QuestionBank\judge`。

**桌面版**

已有打包版本时，直接运行 `QuestionBank.exe`。从源码启动桌面窗口时，在上述虚拟环境中执行以下命令。

```bat
python -m pip install pywebview
npm --prefix web ci
npm --prefix web run build
python desktop.py
```

桌面窗口会自行启动后端。首次构建后，前端未改动时只需运行 `python desktop.py`。浏览器版和桌面版默认分别使用 `.runtime\bank.sqlite3` 和 `%LOCALAPPDATA%\QuestionBank\data\bank.sqlite3`，新增题目与作答记录分开保存。

## 【当前完成的功能】

1. **题库管理**　只读加载学校提供的 7,148 份题面，其中 4,842 份匹配到提交统计。支持按题号、关键词、知识点、聚类和难度筛选，可单题录入、编辑自录题目，或批量导入 CSV、JSON 题库。导入时必填 `title` 和 `statement`。
2. **作答与判题**　编程题支持在线编辑、运行样例、自定义输入和查看提交记录。计算题按标准答案判分。当前有 34 道题内置 284 组隐藏测试，可勾选“仅看可判题”后选择 `P1048 采药` 试用。教师可为其他题目配置标准答案或审核并发布隐藏测试。
3. **IRT 标定**　根据导入的学生作答（`student`、`item_id`、`correct`）和每人每题首次正式提交构建作答矩阵，用 2PL-IRT 估计学生能力 θ、题目区分度 a 和难度 b。已有导入成绩优先，未作答不计错。只有提交汇总时使用虚拟被试模拟，缺少作答数据时根据题面和知识点预测参数。
4. **知识检索**　按题面和知识点聚类，展示相似题与关联知识点。朴素 RAG 用 TF-IDF 余弦相似度检索母题，多路 RAG 结合 BM25、文本相似度与知识点关联，分别检索母题、解法、易错点和数值约束。
5. **题目增强**　选定母题、输出题型和目标难度 b 后，可自动推荐或手动设置数据规模、附加约束、状态空间和边界条件四类 Diff 算子。系统生成计算题或编程题，预测难度，运行参考程序并让固定模型独立解题。未达标时调整算子，最多迭代 5 轮。通过验证的题目可保存到题库。
6. **对比实验**　对同一道母题分别运行无 RAG、朴素 RAG 和多路 RAG，比较难度变化、目标偏差、固定模型解题成功率和代码通过率。支持教师盲评、逐轮查看增强记录和导出 JSON。新题入库并取得真实作答后，可计算预测难度与实测标定值之间的平均绝对误差。
