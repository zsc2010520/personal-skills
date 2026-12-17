"""Current-user Windows setup. Secrets never enter TOML, logs or command lines."""
import json
import os
import queue
import sys
import tempfile
import threading
import tomllib
import webbrowser
from pathlib import Path

import emailbox

VERSION = "0.1.0"
START = "# BEGIN Emailbox for Windows"
END = "# END Emailbox for Windows"
EXE = Path(sys.executable).with_name("python.exe")
CONFIG = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"


def config_change(path, exe, remove=False):
    if path.is_symlink():
        raise ValueError("linked config")
    raw = path.read_bytes() if path.exists() else b""
    text = raw.decode("utf-8-sig")
    parsed = tomllib.loads(text)
    servers = parsed.get("mcp_servers", {})
    block = (f"{START}\n[mcp_servers.emailbox]\ncommand = "
             + json.dumps(str(exe), ensure_ascii=False)
             + '\nargs = ["-I", "-B", "-X", "utf8", "-m", "emailbox"]\n'
             + 'startup_timeout_sec = 30\n'
             + '[mcp_servers.emailbox.tools.confirm_action]\napproval_mode = "prompt"\n'
             + END + "\n")
    if "emailbox" in servers or START in text or END in text:
        if text.count(block) != 1 or text.count(START) != 1 or text.count(END) != 1:
            raise ValueError("existing emailbox config")
        if not remove:
            return None
        new = text.replace(block, "", 1)
    elif remove:
        return None
    else:
        new = text + ("" if not text or text.endswith("\n") else "\n") + block
    check = tomllib.loads(new)
    for doc in (parsed, check):
        if "mcp_servers" in doc:
            doc["mcp_servers"].pop("emailbox", None)
            if not doc["mcp_servers"]:
                del doc["mcp_servers"]
    if parsed != check:
        raise ValueError("unrelated settings changed")
    return raw, (raw[:3] if raw.startswith(b"\xef\xbb\xbf") else b"") + new.encode()


def save_config(path, change):
    if change is None:
        return
    before, after = change
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(after)
    try:
        if (path.read_bytes() if path.exists() else b"") != before:
            raise ValueError("concurrent edit")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def disconnect():
    save_config(CONFIG, config_change(CONFIG, EXE, remove=True))
    vault = emailbox.vault()
    if vault.get_password(emailbox.SERVICE, "default") is not None:
        vault.delete_password(emailbox.SERVICE, "default")


def bind(user, password, send, delete):
    emailbox.address(user)
    if not password:
        raise ValueError
    change = config_change(CONFIG, EXE)
    with emailbox.inbox(user, password):
        pass
    if send:
        with emailbox.smtp(user, password):
            pass
    vault = emailbox.vault()
    old = vault.get_password(emailbox.SERVICE, "default")
    vault.set_password(emailbox.SERVICE, "default", json.dumps([user, password, send, delete]))
    try:
        save_config(CONFIG, change)
    except Exception:
        if old is None:
            vault.delete_password(emailbox.SERVICE, "default")
        else:
            vault.set_password(emailbox.SERVICE, "default", old)
        raise


def main():
    import tkinter as tk
    from tkinter import ttk, messagebox
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.title("Emailbox  ·  " + VERSION)
    root.resizable(False, False)
    panel = ttk.Frame(root, padding=26)
    panel.grid()
    def label(text, **kwargs):
        ttk.Label(panel, text=text, **kwargs).grid(sticky="w", pady=5)
    label("连接腾讯企业邮箱", font=("Microsoft YaHei UI", 16, "bold"))
    label("凭据仅保存在当前电脑。绑定时验证登录，不发信。")
    label("企业邮箱地址")
    user = ttk.Entry(panel, width=49)
    user.grid(sticky="ew")
    label("客户端专用密码")
    password = ttk.Entry(panel, show="*", width=49)
    password.grid(sticky="ew")
    send, delete = tk.BooleanVar(), tk.BooleanVar()
    ttk.Checkbutton(panel, text="允许单发和批量发送", variable=send).grid(sticky="w", pady=(16, 4))
    ttk.Checkbutton(panel, text="允许移入垃圾箱", variable=delete).grid(sticky="w")
    label("默认只读。发送和删除须先在 Codex 对话中确认。")
    status = tk.StringVar(value="请填写邮箱地址和客户端专用密码。")
    ttk.Label(panel, textvariable=status, foreground="#13558c", wraplength=370).grid(sticky="w", pady=10)
    actions = ttk.Frame(panel)
    actions.grid(sticky="ew")
    done = queue.Queue()

    def worker(args):
        try:
            bind(*args)
        except ValueError:
            done.put("请检查邮箱格式及 Codex 配置冲突。已有同名配置不会被覆盖。")
        except (emailbox.imaplib.IMAP4.error, emailbox.smtplib.SMTPException, OSError):
            done.put("绑定失败。请检查专用密码、邮箱协议、网络及配置目录写入权限。")
        except Exception:
            done.put("保存失败，请检查 Windows 凭据管理器。")
        else:
            done.put("已验证并配置成功。请完全退出并重新打开 Codex。")

    def poll():
        if done.empty():
            root.after(150, poll)
            return
        for widget in controls:
            widget.configure(state="normal")
        status.set(done.get())
        root.protocol("WM_DELETE_WINDOW", root.destroy)

    def connect():
        args = user.get().strip(), password.get(), send.get(), delete.get()
        if not args[0] or not args[1]:
            status.set("请填写邮箱地址和客户端专用密码。")
            return
        password.delete(0, "end")
        for widget in controls:
            widget.configure(state="disabled")
        status.set("正在验证邮箱连接并配置 Codex…")
        root.protocol("WM_DELETE_WINDOW", lambda: None)
        threading.Thread(target=worker, args=(args,), daemon=True).start()
        poll()

    def forget():
        if messagebox.askyesno("解除绑定", "移除本机 Emailbox 配置和凭据？邮箱中的邮件不受影响。"):
            try:
                disconnect()
            except Exception:
                status.set("无法完整解绑。请检查配置及 Windows 凭据管理器。")
                return
            user.delete(0, "end")
            password.delete(0, "end")
            send.set(False)
            delete.set(False)
            status.set("已解除本机绑定。请重启 Codex。")

    save = ttk.Button(actions, text="验证并保存", command=connect)
    save.pack(side="left")
    clear = ttk.Button(actions, text="解除绑定", command=forget)
    clear.pack(side="left", padx=8)
    ttk.Button(actions, text="查看版本", command=lambda: webbrowser.open(
        "https://github.com/zsc2010520/personal-skills/tree/main/mcp/emailbox")).pack(side="right")
    controls = [save, clear, user, password] + [w for w in panel.winfo_children() if isinstance(w, ttk.Checkbutton)]
    try:
        if emailbox.vault().get_password(emailbox.SERVICE, "default") is not None:
            name, _, s, d = emailbox.account()
            user.insert(0, name)
            send.set(s)
            delete.set(d)
            status.set("已绑定。若需修改，请重新输入客户端专用密码。")
    except Exception:
        status.set("无法读取已有凭据，请检查 Windows 凭据管理器。")
    root.mainloop()


if __name__ == "__main__":
    if sys.argv[1:] == ["--uninstall"]:
        try:
            disconnect()
        except Exception:
            sys.exit(1)
    else:
        main()
