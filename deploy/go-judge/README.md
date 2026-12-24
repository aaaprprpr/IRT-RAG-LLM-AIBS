# 单机教学演示的私有判题服务

部署目标为 Ubuntu 22.04 x86_64、systemd 和 cgroup v2。当前服务器已经部署完成。以下步骤仅供重新部署时使用。

1. 在独立的测试服务器准备 `python3 gcc g++ openjdk-17-jdk-headless openssh-server`。从 [go-judge v1.14.2 官方发布页](https://github.com/criyle/go-judge/releases/tag/v1.14.2) 下载 `go-judge_1.14.2_linux_amd64`，以 `go-judge` 为文件名放入 `/opt/yanti-oj/`，与本目录的 `install.sh`、`mount.yaml`、`yanti-oj.service` 同级。安装脚本固定校验 SHA-256。
2. 由管理员在 Windows 上专门生成一对 Ed25519 密钥，将**公钥**另存为服务器上的 `/opt/yanti-oj/tunnel.pub`。不要用管理员个人密钥做隧道。确认没有同名服务和用户后，在服务器用 root 执行 `bash /opt/yanti-oj/install.sh`。
3. 首台 Windows 的配置位于 `%LOCALAPPDATA%\QuestionBank\judge`。包括专用私钥 `tunnel`、对应的 `tunnel.pub`、已经核对过指纹的 `known_hosts` 和 `profile.json`。JSON 文件仅含 `host`（服务器 IPv4）与 `token`（服务器 `/etc/yanti-oj/auth.env` 中的 ES_AUTH_TOKEN 值）。此目录只应留在受信任的本机用户配置下，严禁提交或随安装包分发。
4. 给另一台受信任的电脑授权时，可由具有该服务器管理权限的管理员在该电脑上执行 `python deploy/go-judge/pair.py 服务器IPv4 -i 管理员已有密钥路径`。先用 SSH 核实服务器指纹。脚本只给空配置的用户生成独立隧道密钥，不会复制管理员私钥。若无管理权限，不应把管理密钥发给使用者。
5. 通过 `systemctl status yanti-oj` 检查服务。仅监听 `127.0.0.1:15050`。学生端通过 `yanti-link` 转发，执行进程属于 `yanti-judge`。沙箱禁用共享主机网络，编译器和运行时只读挂载，工作目录用 tmpfs。默认单并发，服务总内存上限 800 MiB，CPU 上限相当于一个核心。编译产物用完即删，异常断线时上限 5 分钟。
6. 暂停服务用 `systemctl stop yanti-oj`，停用自启用 `systemctl disable --now yanti-oj`。撤销单机权限时从 `/var/lib/yanti-link/.ssh/authorized_keys` 删除对应的公钥行并关闭该机已有隧道。令牌泄漏时同时更新服务和所有受信客户端的令牌，并重启服务。

本方案只面向可信使用者的毕设演示。配置好的电脑能通过转发使用原始评测 API，不能把凭据发给班级学生。面向多人公开使用时需要独立鉴权的提交服务、队列和资源配额。切勿把 go-judge 原始端口直接暴露到公网。
