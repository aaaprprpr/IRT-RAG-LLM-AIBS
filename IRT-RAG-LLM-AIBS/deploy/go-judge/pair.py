"""Enroll one Windows profile with a dedicated forward-only credential. Admin use only."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

# Never install a general-purpose login key or run student-supplied command strings.
REGISTER = r"""
set -eu
test "$(getent passwd yanti-link | cut -d: -f6)" = /var/lib/yanti-link
read -r kind public comment
test "$kind" = ssh-ed25519
keyfile=/var/lib/yanti-link/.ssh/authorized_keys
line="restrict,port-forwarding,permitopen=\"127.0.0.1:15050\",command=\"/bin/false\" $kind $public questionbank"
grep -qxF "$line" "$keyfile" || printf '%s\n' "$line" >> "$keyfile"
cat /etc/yanti-oj/auth.env
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=ipaddress.IPv4Address)
    parser.add_argument("-i", "--identity", type=Path, required=True)
    args = parser.parse_args()
    server = str(args.server)
    base = Path(os.environ["LOCALAPPDATA"]) / "QuestionBank"
    base.mkdir(parents=True, exist_ok=True)
    profile = base / "judge"
    if profile.exists():
        raise SystemExit("目录已存在，未改动任何连接设置。")
    known = subprocess.check_output(["ssh-keygen", "-F", server], text=True)
    lines = [s for s in known.splitlines() if s and not s.startswith("#")]
    if not lines:
        raise SystemExit("请先由管理员核对并信任 SSH 主机指纹。")
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        directory = Path(tmp)
        (directory / "known_hosts").write_text("\n".join(lines) + "\n", encoding="ascii")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "questionbank",
                        "-f", str(directory / "tunnel")], check=True)
        data = (directory / "tunnel.pub").read_bytes()
        result = subprocess.check_output([
            "ssh", "-T", "-i", str(args.identity), "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "root@" + server, REGISTER,
        ], input=data)
        match = re.fullmatch(rb"ES_AUTH_TOKEN=([0-9a-f]{64})", result.strip())
        if not match:
            raise SystemExit("服务器未返回有效的认证配置。")
        (directory / "profile.json").write_text(
            json.dumps({"host": server, "token": match[1].decode("ascii")}), encoding="ascii"
        )
        directory.rename(profile)
    print("判题服务已配置，重新打开算法题库即可使用。")


if __name__ == "__main__":
    main()
