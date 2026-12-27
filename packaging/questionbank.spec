# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs

root = Path(SPECPATH).parent
school = root.parent / "学校资料" / "skill_map"
data = [
    (str(root / "web/dist"), "web/dist"),
    (str(root / "app/oj_extra_cases.json"), "app"),
    (str(root / ".runtime/judge/python-3.12.0.wasm"), ".runtime/judge"),
    (str(school / "cleaned_problems/*.md"), "学校资料/skill_map/cleaned_problems"),
]
for name in ["clustered_luogu_problem_info.csv","luogu_ques_skill.csv","problem_map.json","skill_map.json"]:
    data.append((str(school / name), "学校资料/skill_map"))
a = Analysis(
    [str(root / "desktop.py")], pathex=[str(root)], datas=data,
    binaries=collect_dynamic_libs("wasmtime"),
    hiddenimports=["app.main","uvicorn.logging","uvicorn.loops.asyncio","uvicorn.protocols.http.h11_impl",
                   "uvicorn.lifespan.on","webview.platforms.winforms","webview.platforms.edgechromium",
                   "sklearn.utils._cython_blas","sklearn.utils._typedefs"],
    excludes=["tkinter","matplotlib","pandas","pytest","IPython","notebook"],
)
pyz = PYZ(a.pure)
options = dict(exclude_binaries=True, upx=False, icon="NONE")
gui = EXE(pyz, a.scripts, [], name="QuestionBank", console=False, **options)
worker = EXE(pyz, a.scripts, [], name="BankWasi", console=True, **options)
coll = COLLECT(gui, worker, a.binaries, a.datas, upx=False, name="QuestionBank")
