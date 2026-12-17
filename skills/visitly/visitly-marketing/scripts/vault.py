"""Never accept a key on the command line or print one."""

import ctypes as c
import os
import re
import sys
from ledger import HOME

SERVICE = b"com.visitlydesk.visitly-marketing"


def mac(slot, value):
    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    item, data, n = c.c_void_p(), c.c_void_p(), c.c_uint32()
    args = (None, len(SERVICE), SERVICE, len(slot), slot.encode())
    rc = sec.SecKeychainFindGenericPassword(
        *args, c.byref(n), c.byref(data), c.byref(item)
    )
    try:
        if rc == -25300:
            if value is None:
                return ""
            rc = sec.SecKeychainAddGenericPassword(
                *args, len(value), value.encode(), None
            )
        elif rc == 0:
            if value is None:
                return c.string_at(data, n.value).decode()
            rc = sec.SecKeychainItemModifyAttributesAndData(
                item, None, len(value), value.encode()
            )
        if rc:
            raise ValueError(f"钥匙串访问失败 ({rc})")
    finally:
        if data:
            sec.SecKeychainItemFreeContent(None, data)
        if item:
            cf.CFRelease(item)


def windows(slot, value):
    class Blob(c.Structure):
        _fields_ = [("size", c.c_uint32), ("ptr", c.c_void_p)]

    path = HOME / (slot + ".dpapi")
    if value is None and not path.exists():
        return ""
    raw = path.read_bytes() if value is None else value.encode()
    buf = c.create_string_buffer(raw)
    src, dest = Blob(len(raw), c.addressof(buf)), Blob()
    api = c.windll.crypt32
    fn = api.CryptUnprotectData if value is None else api.CryptProtectData
    if not fn(c.byref(src), None, None, None, None, 1, c.byref(dest)):
        raise ValueError("Windows 当前用户密钥保护失败")
    try:
        result = c.string_at(dest.ptr, dest.size)
        if value is None:
            return result.decode()
        HOME.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(result)
        tmp.replace(path)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dest.ptr))


def vault(slot, value=None):
    if sys.platform == "darwin":
        return mac(slot, value)
    if sys.platform == "win32":
        return windows(slot, value)
    if value is not None:
        raise ValueError("此系统请使用环境变量")
    return ""


def get(slot):
    env = "RESEND_READ_API_KEY" if slot == "read" else "RESEND_API_KEY"
    return os.getenv(env) or vault(slot)


def configure(slot):
    import tkinter as tk
    from tkinter import simpledialog

    root = tk.Tk()
    root.withdraw()
    try:
        label = "查询专用（可选）" if slot == "read" else "发信"
        value = simpledialog.askstring(
            "VisitlyDesk",
            "输入 Resend " + label + " API Key，仅在本机保存",
            show="*",
            parent=root,
        )
    finally:
        root.destroy()
    if value is None:
        return {"saved": False}
    value = value.strip()
    if not re.fullmatch(r"re_[a-zA-Z0-9_-]{16,}", value):
        raise ValueError("密钥格式不正确，未保存")
    vault(slot, value)
    return {"saved": True, "slot": slot, "verified_online": False}
