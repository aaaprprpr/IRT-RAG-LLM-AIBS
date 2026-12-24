"""Private stdin/stdout worker. Each case gets fresh WASI capabilities and memory."""

from __future__ import annotations

import errno
import hashlib
import json
from pathlib import Path
import sys
import time


MEMORY = 128 * 1024 * 1024
OUTPUT = 64 * 1024
FUEL = 8_000_000_000


def execute(wt, engine, linker, module, code: str, path: str) -> dict:
    start = time.perf_counter()
    out, err = bytearray(), bytearray()
    overflow = False

    def append(target, data):
        nonlocal overflow
        remaining = OUTPUT - len(out) - len(err)
        target.extend(data[:remaining])
        if len(data) > remaining:
            overflow = True
            return -errno.EFBIG
        return len(data)

    # No directory preopens, inherited host environment, sockets or terminal.
    # Only the current input is passed to the guest. Expected output stays in the parent.
    config = wt.WasiConfig()
    config.argv = ["python", "-I", "-S", "-B", "-c", code]
    config.stdin_file = path
    config.stdout_custom = lambda data: append(out, data)
    config.stderr_custom = lambda data: append(err, data)
    verdict, error = "", ""
    with wt.Store(engine) as store:
        store.set_wasi(config)
        store.set_limits(memory_size=MEMORY, instances=1, memories=1)
        store.set_fuel(FUEL)
        instance = linker.instantiate(store, module)
        try:
            instance.exports(store)["_start"](store)
        except wt.ExitTrap as exc:
            if exc.code:
                message = err.decode("utf-8", "replace").strip()[-1500:]
                if message.endswith("MemoryError"):
                    verdict, error = "MLE", "内存超出 128 MiB"
                else:
                    verdict, error = "RE", message or f"程序退出码 {exc.code}"
        except wt.Trap as exc:
            if exc.trap_code == wt.TrapCode.OUT_OF_FUEL:
                verdict, error = "TLE", "超过指令预算"
            elif exc.trap_code == wt.TrapCode.STACK_OVERFLOW:
                verdict, error = "RE", "调用栈溢出"
            else:
                verdict, error = "RE", "程序运行中断"
    if overflow:
        verdict, error = "OLE", "标准输出和错误信息合计超过 64 KiB"
    return {
        "verdict": verdict,
        "error": error,
        "actual": out.decode("utf-8", "replace"),
        "ms": round((time.perf_counter() - start) * 1000, 2),
    }


def serve() -> None:
    # Started with -I -S. Only these project-local trusted modules are added.
    if getattr(sys, "frozen", False):
        from app.judge_setup import SHA256, WASM
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from judge_setup import PACKAGES, SHA256, WASM
        sys.path.insert(0, str(PACKAGES))
    import wasmtime as wt

    binary = WASM.read_bytes()
    if hashlib.sha256(binary).hexdigest() != SHA256:
        raise RuntimeError("WASM SHA-256 mismatch")
    config = wt.Config()
    config.consume_fuel = True
    config.cranelift_opt_level = "none"
    engine = wt.Engine(config)
    module = wt.Module(engine, binary)
    del binary
    linker = wt.Linker(engine)
    linker.define_wasi()
    print(json.dumps({"ready": True}), flush=True)
    for line in sys.stdin.buffer:
        code, path = json.loads(line)
        result = execute(wt, engine, linker, module, code, path)
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    serve()
