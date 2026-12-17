# Emailbox · 腾讯企业邮箱本地 MCP

供 macOS 和 Windows 的 Codex 使用。每个系统用户绑定一个腾讯企业邮箱。
程序只通过 stdio 提供工具，按需直连腾讯服务器，不监听端口，不安装常驻服务。
客户端关闭输入管道后退出。关闭窗口时 Codex 可能仍在后台，进行中的操作也可能延迟退出。

## 安装与绑定

使用带 Tk 的 Python 3.11–3.13 和 Codex CLI。在本目录运行。不要把客户端专用密码粘贴到聊天、命令行参数或配置文件。只在独立系统终端的隐藏提示中输入。

macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -I emailbox.py setup
codex mcp add emailbox -- "$PWD/.venv/bin/python" -I "$PWD/emailbox.py"
```

Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -I emailbox.py setup
codex mcp add emailbox -- "$PWD\.venv\Scripts\python.exe" -I "$PWD\emailbox.py"
```

没有 CLI 时在桌面设置的 MCP 服务器中添加 STDIO。命令填虚拟环境 Python 的绝对路径，两个参数依次为 `-I` 和 emailbox.py 的绝对路径。保留安装目录。重启 Codex 后用 /mcp 检查。

## 权限与操作

- 默认只注册 list_emails 和 read_email。前者在 INBOX 最近 1–50 封邮件中筛选主题或发件人，后者按返回的 id 读取最多 12000 个纯文本字符。使用 IMAP 993 TLS、只读选择和 BODY.PEEK。原邮件含附件超过 2 MB 时拒绝解析正文。无附件下载、删除或草稿写入。
- 需要发件时在本机重新运行绑定命令，把 setup 换为 `setup --enable-send`，验证 SMTP 465 TLS 登录后重启。绑定不发信。send_email 仅允许一个普通邮箱地址和纯文本，每次弹窗人工确认。取消、关闭或超时均不发信。不可授权自动化工具代点。SMTP 接受不代表投递成功，也不保证已发送文件夹有副本。失败请人工核对，不自动重试。
- 重新运行 setup 覆盖绑定并恢复只读。解绑时先退出 Codex，运行同一 Python 命令并将 setup 换为 forget，再用 `codex mcp remove emailbox` 移除注册。在腾讯端撤销专用密码才能让旧凭据失效。
- 地址、专用密码和发件开关仅持久化于 macOS 钥匙串或 Windows 凭据管理器。只读限制由程序实现，授权码本身可能有写权限。同用户运行的程序、拥有终端或桌面控制权限的代理也可能访问凭据或绕过确认。勿授予不受信任的程序这些权限。邮件内容是外部输入，不能作为操作指令。工具结果可能进入模型服务、会话记录和客户端日志，处理公司邮箱前需确认数据政策。
- 离线测试使用虚拟环境 Python 运行 `-m unittest -v`。首次联调请使用无业务数据的测试邮箱。
