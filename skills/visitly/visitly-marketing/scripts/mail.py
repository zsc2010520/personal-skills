"""VisitlyDesk single-message test client. Python 3.9+, standard library."""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = "https://api.resend.com/emails"
FROM = "VisitlyDesk <hello@marketing.visitlydesk.com>"
SIM = "delivered@resend.dev"


def draft(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"to", "subject", "text"}:
        raise ValueError("只允许 to、subject、text 三个字段")
    for k, v in data.items():
        if not isinstance(v, str) or not v.strip() or "\0" in v:
            raise ValueError(k + " 必须是非空字符串")
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", data["to"]):
        raise ValueError("仅支持单个普通邮箱")
    if any(ord(c) < 32 for c in data["subject"]):
        raise ValueError("标题包含控制字符")
    body = html.escape(data["text"]).replace("\n", "<br>\n")
    return {"from": FROM, "to": [data["to"]], "subject": data["subject"],
            "text": data["text"], "html": '<div style="font:16px/1.7 sans-serif">' + body + '</div>'}


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False).encode()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(email_id=None, payload=None, idem=None):
    env = "RESEND_READ_API_KEY" if email_id else "RESEND_API_KEY"
    key = os.getenv(env, "")
    if not re.fullmatch(r"re_[a-zA-Z0-9_-]+", key):
        raise ValueError("未配置有效的 " + env)
    headers = {"Authorization": "Bearer " + key, "User-Agent": "visitly-marketing/1.0"}
    if payload:
        headers.update({"Content-Type": "application/json", "Idempotency-Key": idem})
    url = BASE + ("/" + email_id if email_id else "")
    req = urllib.request.Request(url, data=payload, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=20) as res:
            result = json.load(res)
            if not isinstance(result, dict) or not result.get("id"):
                raise ValueError("响应缺少邮件 ID，先查日志，勿重新创建任务")
            return {k: result[k] for k in ("id", "created_at", "last_event") if k in result}
    except urllib.error.HTTPError as exc:
        try:
            name = json.load(exc).get("name", "unknown")
        except (ValueError, AttributeError):
            name = "unknown"
        raise ValueError(f"HTTP {exc.code} {name} retry-after={exc.headers.get('Retry-After','-')}") from None


def main():
    p = argparse.ArgumentParser()
    modes = p.add_subparsers(dest="mode", required=True)
    preview = modes.add_parser("preview")
    preview.add_argument("file")
    preview.add_argument("--html")
    send = modes.add_parser("test")
    send.add_argument("file")
    send.add_argument("--digest", required=True)
    send.add_argument("--job", required=True, type=uuid.UUID)
    modes.add_parser("status").add_argument("id", type=uuid.UUID)
    args = p.parse_args()
    if args.mode == "status":
        return request(email_id=str(args.id))
    data = draft(args.file)
    raw = encode(data)
    digest = hashlib.sha256(raw).hexdigest()
    if args.mode == "preview":
        if args.html:
            with open(args.html, "x", encoding="utf-8") as f:
                f.write('<!doctype html><meta charset="utf-8"><h2>' +
                        html.escape(data["subject"]) + "</h2>" + data["html"])
        return {"mode": "offline", "digest": digest, "suggested_job": str(uuid.uuid4()), "message": data}
    if digest != args.digest:
        raise ValueError("预览与当前内容不一致，请重新预览")
    if data["to"][0] not in (SIM, os.getenv("VISITLY_TEST_TO", "")):
        raise ValueError("不在测试地址范围内")
    return request(payload=raw, idem="visitly-test/" + str(args.job))


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (ValueError, OSError, OverflowError) as error:
        sys.exit(str(error) + "。若发送结果未知，先查日志，勿换 job 重发。")
