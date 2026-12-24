"""Windows entry point. The desktop owns its loopback listener, not the shared model gateway."""
from __future__ import annotations

import ctypes
import logging
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading

TITLE = "算法题库"
HOST = "127.0.0.1"
PORT = 18765
ROOT = Path(os.getenv("LOCALAPPDATA") or os.getenv("TEMP") or ".") / "QuestionBank"
LOADING = """<!doctype html><meta charset="UTF-8"><style>
body{margin:0;background:#f6f8fb;font:15px "Microsoft YaHei UI";color:#566784;
display:grid;place-content:center;height:100vh;text-align:center}
progress{width:200px;height:5px;accent-color:#345bd6;margin:20px auto}
</style>正在打开题库…<progress></progress>"""


def _gateway():
    port = int(os.getenv("DSH_OPENAI_GATEWAY_PORT") or 8326)
    try:
        with socket.create_connection((HOST, port), .5):
            return
    except OSError:
        pass
    home = Path(os.getenv("DSH_HOME") or Path.home() / ".dsh")
    cli = home.parent / "DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd"
    if not cli.is_file():
        launcher = shutil.which("dsh.cmd", path=os.environ.get("PATH"))
        if not launcher:
            return
        cli = Path(launcher)
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI_")}
    env.update(DSH_OPENAI_GATEWAY_HOST=HOST, DSH_OPENAI_GATEWAY_PORT=str(port))
    subprocess.Popen([str(cli), "web", "--host", HOST, "--port", "8123", "--no-open"],
                     creationflags=subprocess.CREATE_NO_WINDOW, cwd=cli.parent, env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _alert(text):
    ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10)


def run():
    import webview
    import uvicorn
    from app.judge_service import desktop_profile

    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ[var] = "2"
    os.environ.setdefault("BANK_DATA", str(ROOT / "data"))
    os.environ.setdefault("BANK_JUDGE_DIR", str(desktop_profile()))
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind((HOST, PORT))
        except OSError:
            user32 = ctypes.windll.user32
            user32.FindWindowW.restype = ctypes.c_void_p
            other = user32.FindWindowW(None, TITLE)
            if other:
                user32.ShowWindow(ctypes.c_void_p(other), 9)
                user32.SetForegroundWindow(ctypes.c_void_p(other))
                return
            _alert(f"本机端口 {PORT} 正在使用，请关闭占用该端口的程序后再试。")
            return
        server = uvicorn.Server(uvicorn.Config(
            "app.main:app", host=HOST, port=PORT, log_config=None, log_level="warning",
            access_log=False, loop="asyncio", http="h11", ws="none", lifespan="on",
        ))

        def serve():
            try:
                server.run(sockets=[listener])
            except BaseException:
                logging.exception("Backend stopped")

        thread = threading.Thread(target=serve, daemon=True, name="question-bank")
        thread.start()
        threading.Thread(target=_gateway, daemon=True).start()
        webview.settings["ALLOW_DOWNLOADS"] = True
        window = webview.create_window(TITLE, html=LOADING, width=1380, height=900,
                                       min_size=(980, 650), background_color="#F6F8FB",
                                       text_select=True)
        closing = threading.Event()
        window.events.closed += closing.set

        def ready():
            while thread.is_alive() and not server.started:
                if closing.wait(.1):
                    return
            if not closing.is_set():
                if server.started:
                    window.load_url(f"http://{HOST}:{PORT}/")
                else:
                    _alert(f"无法启动题库，详细信息见 {ROOT / 'desktop.log'}。")
                    window.destroy()
        try:
            webview.start(ready, gui="edgechromium", private_mode=False, storage_path=str(ROOT / "webview"))
        finally:
            closing.set()
            server.should_exit = True
            thread.join(12)


if __name__ == "__main__":
    if Path(sys.executable).stem == "BankWasi":
        from app.judge_worker import serve
        serve()
    else:
        import multiprocessing
        multiprocessing.freeze_support()
        ROOT.mkdir(exist_ok=True, parents=True)
        logging.basicConfig(filename=ROOT / "desktop.log", encoding="utf-8", level=logging.WARNING)
        try:
            run()
        except Exception:
            logging.exception("Desktop failed")
            _alert(f"无法打开题库。请检查 WebView2 运行时，详细信息见 {ROOT / 'desktop.log'}。")
