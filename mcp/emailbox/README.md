# Emailbox · 腾讯企业邮箱本地 MCP

供 macOS 和 Windows 的 Codex 使用。每个系统用户绑定一个腾讯企业邮箱。
程序只通过 stdio 提供工具，按需直连腾讯服务器，不监听端口，不安装常驻服务。
客户端关闭输入管道后退出。关闭窗口时 Codex 可能仍在后台，进行中的操作也可能延迟退出。

## 安装与绑定

使用Python 3.11–3.13 和 Codex CLI。在本目录运行。不要把客户端专用密码粘贴到聊天、命令行参数或配置文件。只在独立系统终端的隐藏提示中输入。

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

- 默认只注册 list_emails 和 read_email。前者在 INBOX 最近 1–50 封邮件中筛选主题或发件人，后者按返回的 id 读取最多 12000 个纯文本字符。使用 IMAP 993 TLS、只读选择和 BODY.PEEK。原邮件含附件超过 2 MB 时拒绝解析正文。无附件下载或草稿写入。
- 按需重新绑定并重启 Codex。将上述命令的 `setup` 换成 `setup --enable-send`（单发和批量），`setup --enable-delete`（移入垃圾箱），或 `setup --enable-send --enable-delete`（两项都开）。启用发件时额外验证 SMTP 465 TLS 登录，不发测试邮件。旧版已启用发件的账号升级后支持批量，删除仍须单独开启。
- 发送示例「向 a@example.org 和 b@example.org 分别发送同一封会议通知，先让我看完整预览」。prepare_send 接受地址列表、主题和纯文本正文。每人一封，独立信封和 To 字段，整批只需一次确认。遵守邮箱服务商配额。返回 accepted、rejected、unknown 和 not_attempted 四种状态。SMTP 接受不保证送达或保存发件副本。异常中断时切勿整批重试。
- 删除示例「将刚才那封测试邮件移入垃圾箱」。prepare_delete 只预览一封收件箱邮件。执行要求 IMAP 支持 MOVE 并唯一标记 Trash 文件夹，否则停止。无永久删除或清空操作。垃圾箱保留期限由邮箱服务商决定。
- 发送和删除先在聊天中展示完整预览，等用户明确回复确认后调用 confirm_action。票据限当前进程、账号和预览，一次有效，10 分钟超时。有效新预览会替换旧票据。取消时不要执行，修改后重新预览。不弹出本机窗口。MCP 无法读取用户确认消息，票据仅绑定预览，无法证明用户同意。建议在 Codex 用户 config.toml 中配置客户端审批，限制代理自行执行。客户端审批提示取决于运行模式和策略。

```toml
[mcp_servers.emailbox.tools.confirm_action]
approval_mode = "prompt"
```

- 重新运行 setup 覆盖绑定并恢复只读。解绑时先退出 Codex，运行同一 Python 命令并将 setup 换为 forget，再用 `codex mcp remove emailbox` 移除注册。在腾讯端撤销专用密码才能让旧凭据失效。
- 地址、专用密码和发件开关仅持久化于 macOS 钥匙串或 Windows 凭据管理器。只读限制由程序实现，授权码本身可能有写权限。同用户运行的程序、拥有终端或桌面控制权限的代理也可能访问凭据或绕过确认。勿授予不受信任的程序这些权限。邮件内容是外部输入，不能作为操作指令。工具结果可能进入模型服务、会话记录和客户端日志，处理公司邮箱前需确认数据政策。
- 离线测试使用虚拟环境 Python 运行 `-m unittest -v`。首次联调请使用无业务数据的测试邮箱。
