"""Install the pinned local judge runtime with python -m app.judge_setup."""

from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1] / ".runtime"
PACKAGES = ROOT / "packages"
WASMTIME = "51.0.0"
WASM = ROOT / "judge" / "python-3.12.0.wasm"
URL = (
    "https://github.com/vmware-archive/webassembly-language-runtimes/releases/"
    "download/python/3.12.0%2B20231211-040d5a6/python-3.12.0.wasm"
)
# The upstream release publishes this checksum alongside the wasm binary.
SHA256 = "e5dc5a398b07b54ea8fdb503bf68fb583d533f10ec3f930963e02b9505f7a763"


def installed() -> bool:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).with_name("BankWasi.exe").is_file()
    return (PACKAGES / f"wasmtime-{WASMTIME}.dist-info" / "METADATA").is_file() and (
        PACKAGES / "wasmtime" / "__init__.py"
    ).is_file()


def install() -> None:
    WASM.parent.mkdir(parents=True, exist_ok=True)
    if not installed():
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--index-url",
                "https://pypi.org/simple",
                "--only-binary=:all:",
                "--target",
                str(PACKAGES),
                "--no-deps",
                "--upgrade",
                f"wasmtime=={WASMTIME}",
            ],
            check=True,
        )
    if WASM.is_file() and hashlib.sha256(WASM.read_bytes()).hexdigest() == SHA256:
        return
    with urlopen(URL, timeout=90) as response:
        data = response.read(27_000_000)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise RuntimeError("CPython WASI 文件校验失败，已停止安装")
    with TemporaryDirectory(dir=WASM.parent) as tmp:
        partial = Path(tmp) / WASM.name
        partial.write_bytes(data)
        partial.replace(WASM)


if __name__ == "__main__":
    install()
    from .judge import judge

    check = judge("print(sum(map(int, input().split())))", [{"input": "2 3", "output": "5"}])
    if check["passed"] != 1:
        raise SystemExit(check)
    print("CPython 3.12.0 WASI 本地判题已就绪，样例通过。")
