"""Connect to an explicitly configured judge. No public service or automatic fallback."""
import atexit
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time

from . import judge


def desktop_profile():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "QuestionBank" / "judge"


class Tunnel:
    """One private SSH forward per app. Only the restricted key lives on this PC."""
    def __init__(self, folder):
        self.folder = folder
        self.proc = None
        self.port = None
        self.lock = threading.Lock()
        atexit.register(self.close)

    def close(self):
        with self.lock:
            self._stop()

    def _stop(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait()
            self.proc = None

    def connect(self):
        with self.lock:
            cfg = json.loads((self.folder / "profile.json").read_text("utf-8-sig"))
            host = str(ipaddress.IPv4Address(cfg["host"]))
            token = cfg["token"]
            if not isinstance(token, str) or not token.isalnum() or len(token) != 64:
                raise ValueError("判题配置有误")
            if self.proc is None or self.proc.poll() is not None:
                self._stop()
                with socket.socket() as listener:
                    listener.bind(("127.0.0.1", 0))
                    self.port = listener.getsockname()[1]
                ssh = "ssh"
                if os.name == "nt":
                    ssh = str(Path(os.environ["SystemRoot"]) / "System32/OpenSSH/ssh.exe")
                args = [
                    ssh, "-N", "-T", "-F", os.devnull, "-i", str(self.folder / "tunnel"),
                    "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                    "-o", "ExitOnForwardFailure=yes", "-o", "StrictHostKeyChecking=yes",
                    "-o", 'UserKnownHostsFile="' + (self.folder / 'known_hosts').as_posix() + '"',
                    "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2",
                    "-L", f"127.0.0.1:{self.port}:127.0.0.1:15050", "yanti-link@" + host,
                ]
                self.proc = subprocess.Popen(
                    args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                deadline = time.monotonic() + 9
                while self.proc.poll() is None and time.monotonic() < deadline:
                    try:
                        with socket.create_connection(("127.0.0.1", self.port), timeout=.15):
                            break
                    except OSError:
                        time.sleep(.08)
                else:
                    self._stop()
                    raise OSError("SSH connection failed")
            return f"http://127.0.0.1:{self.port}", token


class PracticeEngine:
    def __init__(self):
        directory = os.environ.get("BANK_JUDGE_DIR")
        self.tunnel = None
        if os.environ.get("JUDGE0_URL"):
            self.name = "judge0"
        elif os.environ.get("GO_JUDGE_URL"):
            self.name = "go-judge"
        elif directory and Path(directory).is_dir():
            self.name = "go-judge"
            self.tunnel = Tunnel(Path(directory))
        else:
            self.name = "wasi"

    def close(self):
        if self.tunnel:
            self.tunnel.close()

    def _client(self):
        try:
            if self.name == "judge0":
                from .judge0 import Judge0
                return Judge0(os.environ["JUDGE0_URL"], os.environ.get("JUDGE0_TOKEN", ""))
            from .gojudge import GoJudge
            url, token = self.tunnel.connect() if self.tunnel else (
                os.environ["GO_JUDGE_URL"], os.environ.get("GO_JUDGE_TOKEN", "")
            )
            return GoJudge(url, token)
        except (ValueError, KeyError, OSError, TypeError) as exc:
            raise RuntimeError("无法建立评测连接") from exc

    def languages(self):
        if self.name == "wasi":
            if not judge.status()["available"]:
                raise RuntimeError("本地运行环境异常")
            return [{"id": "python", "name": "Python", "version": "3.12.0"}]
        return self._client().languages()

    def evaluate(self, code, tests, language, *, compare=True):
        if self.name == "wasi":
            if language != "python":
                raise ValueError("该语言需连接多语言评测服务。")
            report = judge.judge(code, tests)
            report.update(language=language, language_version="3.12.0", engine="wasi")
        else:
            report = self._client().judge(code, tests, language, compare=compare)
        if not report["available"] or len(report["results"]) != len(tests):
            raise RuntimeError("评测未完成")
        return report
