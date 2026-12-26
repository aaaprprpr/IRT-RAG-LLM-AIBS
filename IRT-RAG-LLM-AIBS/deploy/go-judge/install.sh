#!/bin/bash
# One-shot installation on Ubuntu 22.04. Run as root in /opt/yanti-oj.
set -euo pipefail
cd /opt/yanti-oj
echo '0f38f7a09a4c583585852f54ebdf08b6b852fdc659fed104363d1151ce1f95a8  go-judge' | sha256sum -c -
test -f /sys/fs/cgroup/cgroup.controllers
for cmd in javac java jar gcc g++ python3; do command -v "$cmd"; done
test -s tunnel.pub
ssh-keygen -lf tunnel.pub >/dev/null
install -d -m 700 /etc/yanti-oj
if ! test -s /etc/yanti-oj/auth.env; then
  (umask 077; printf 'ES_AUTH_TOKEN=%s\n' "$(openssl rand -hex 32)" > /etc/yanti-oj/auth.env)
fi
install -d -m 755 empty
chmod 755 go-judge
id yanti-judge &>/dev/null || useradd -r -U -M -d /nonexistent -s /usr/sbin/nologin yanti-judge
id yanti-link &>/dev/null || useradd -r -U -m -d /var/lib/yanti-link -s /usr/sbin/nologin yanti-link
test "$(getent passwd yanti-link | cut -d: -f6)" = /var/lib/yanti-link
install -d -o root -g root -m 755 /var/lib/yanti-link/.ssh
keyfile=/var/lib/yanti-link/.ssh/authorized_keys
key="restrict,port-forwarding,permitopen=\"127.0.0.1:15050\",command=\"/bin/false\" $(cat tunnel.pub)"
touch "$keyfile"
grep -qxF "$key" "$keyfile" || printf '%s\n' "$key" >> "$keyfile"
chmod 644 "$keyfile"
install -m 644 yanti-oj.service /etc/systemd/system/yanti-oj.service
systemctl daemon-reload
systemctl enable yanti-oj.service
systemctl restart yanti-oj.service
sleep 2
systemctl is-active yanti-oj.service
