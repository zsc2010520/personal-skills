"""VisitlyDesk single-user mail client. Python 3.9+, standard library."""

import argparse
import sqlite3
import time
import ledger
import network
import ssl
import marketing
import templates
import vault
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

BASE = network.BASE
MAILBOX = "hello@marketing.visitlydesk.com"
FROM = f"{marketing.BRAND} <{MAILBOX}>"
SIM = "delivered@resend.dev"


def draft(path, internal=False):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if internal:
        saved = ledger.HOME / "test-address"
        data["to"] = os.getenv("VISITLY_TEST_TO") or (
            saved.read_text(encoding="utf8") if saved.exists() else SIM
        )
    if not isinstance(data, dict) or not {"to", "subject", "text"} <= set(data) <= {
        "to",
        "subject",
        "text",
        "language",
        "template",
        "campaign",
        "image",
    }:
        raise ValueError(
            "必填 to、subject、text，可选 language、template、campaign、image"
        )
    for k, v in data.items():
        if not isinstance(v, str) or not v.strip() or "\0" in v:
            raise ValueError(k + " 必须是非空字符串")
    marketing.email(data["to"])
    if any(ord(c) < 32 for c in data["subject"]):
        raise ValueError("标题包含控制字符")
    lang, template, campaign = templates.options(data)
    message = {
        "from": FROM,
        "reply_to": MAILBOX,
        "to": [data["to"]],
        "subject": data["subject"],
        "text": data["text"],
        "html": templates.render(data, lang, template),
    }
    if campaign:
        message["tags"] = [{"name": "campaign_id", "value": campaign}]
    return message


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False).encode()


def request(db, key, email_id=None, payload=None, idem=None):
    env = "RESEND_READ_API_KEY" if email_id else "RESEND_API_KEY"

    if not re.fullmatch(r"re_[a-zA-Z0-9_-]+", key):
        raise ValueError("未配置有效的 " + env)
    headers = {"Authorization": "Bearer " + key, "User-Agent": "visitly-marketing/3.0"}
    if payload:
        headers.update({"Content-Type": "application/json", "Idempotency-Key": idem})
    url = BASE + ("/" + email_id if email_id else "")
    req = urllib.request.Request(url, data=payload, headers=headers)
    now = time.time()
    if ledger.remaining(db, "api", now):
        raise ValueError("API 冷却中，请稍后再查")
    ledger.gate(db, "api", now + 1)
    try:
        with network.opener().open(req, timeout=20) as res:
            result = json.load(res)
            if not isinstance(result, dict) or not result.get("id"):
                raise ValueError("响应缺少邮件 ID，先查日志，勿重新创建任务")
            return {
                k: result[k] for k in ("id", "created_at", "last_event") if k in result
            }
    except urllib.error.HTTPError as exc:
        try:
            name = json.load(exc).get("name", "unknown")
        except (ValueError, AttributeError):
            name = "unknown"
        if exc.code == 429:
            ledger.backoff(db, exc.headers, name)
        if idem and "HTTP " + str(exc.code) in ledger.REJECTED:
            db.execute(
                "UPDATE jobs SET state=? WHERE job=?",
                ("HTTP " + str(exc.code), idem.split("/")[-1]),
            )
        raise ValueError(
            f"HTTP {exc.code} {name} retry-after={exc.headers.get('Retry-After','-')}"
        ) from None


def main():
    p = argparse.ArgumentParser()
    modes = p.add_subparsers(dest="mode", required=True)
    modes.add_parser("setup").add_argument(
        "--slot", choices=["send", "read"], default="send"
    )
    modes.add_parser("network")
    modes.add_parser("usage")
    modes.add_parser("history").add_argument("--email")
    modes.add_parser("doctor")
    modes.add_parser("test-address").add_argument("email")
    for name in ("consent", "block", "check"):
        cmd = modes.add_parser(name)
        cmd.add_argument("email")
        if name == "consent":
            cmd.add_argument("--source", required=True)
            cmd.add_argument("--at", required=True)
            cmd.add_argument("--confirmed-opt-in", required=True, action="store_true")
        if name == "block":
            cmd.add_argument(
                "--reason",
                choices=["unsubscribe", "complaint", "bounce", "other"],
                default="unsubscribe",
            )
    intro = modes.add_parser("intro")
    intro.add_argument("--html", required=True)
    intro.add_argument("--draft", required=True)
    preview = modes.add_parser("preview")
    preview.add_argument("file")
    preview.add_argument("--html")
    preview.add_argument("--marketing", action="store_true")
    preview.add_argument("--unsubscribe-url")
    for mode in ("test", "marketing"):
        send = modes.add_parser(mode)
        send.add_argument("file")
        send.add_argument("--digest", required=True)
        send.add_argument("--job", required=True, type=uuid.UUID)
        if mode == "marketing":
            send.add_argument("--unsubscribe-url")
            send.add_argument("--approved", action="store_true", required=True)
            send.add_argument("--opt-outs-checked", action="store_true", required=True)
    modes.add_parser("status").add_argument("id", type=uuid.UUID)
    args = p.parse_args()
    if args.mode == "network":
        with ledger.session() as db:
            now = time.time()
            if ledger.remaining(db, "api", now):
                raise ValueError("API 冷却中，请稍后再查")
            ledger.gate(db, "api", now + 1)
            return network.probe()
    if args.mode in ("consent", "block", "check"):
        with ledger.session() as db:
            return marketing.manage(db, args)
    if args.mode == "setup":
        return vault.configure(args.slot)
    if args.mode == "doctor":
        return dict(
            send=bool(vault.get("send")),
            dedicated_read=bool(vault.get("read")),
            brand=marketing.BRAND,
            from_address=FROM,
            reply_to=MAILBOX,
            test_address=bool(
                os.getenv("VISITLY_TEST_TO") or (ledger.HOME / "test-address").exists()
            ),
            send_env_override=bool(os.getenv("RESEND_API_KEY")),
            verified_online=False,
        )
    if args.mode in ("usage", "history", "status", "test-address"):
        with ledger.session() as db:
            if args.mode == "usage":
                return ledger.usage(db, time.time())
            if args.mode == "history":
                return [
                    dict(x)
                    for x in db.execute(
                        "SELECT job,kind,datetime(ts,'unixepoch') AS utc,email_id,state,subject,campaign FROM jobs LEFT JOIN letters USING(job) WHERE (? IS NULL OR recipient=?) ORDER BY ts DESC LIMIT 20",
                        (
                            args.email,
                            (
                                ledger.address(marketing.email(args.email))
                                if args.email
                                else None
                            ),
                        ),
                    )
                ]
            if args.mode == "test-address":
                if not re.fullmatch(
                    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", args.email
                ):
                    raise ValueError("需要一个测试邮箱")
                (ledger.HOME / "test-address").write_text(args.email, encoding="utf8")
                return {"saved": True}
            result = request(
                db, vault.get("read") or vault.get("send"), email_id=str(args.id)
            )
            if result["id"] != str(args.id):
                raise ValueError("返回 ID 不匹配，未更新")
            state = result.get("last_event", "accepted")
            db.execute(
                "INSERT OR IGNORE INTO delivery SELECT job,?,? FROM jobs WHERE email_id=?",
                (state, time.time(), str(args.id)),
            )
            db.execute(
                "UPDATE jobs SET state=? WHERE email_id=?", (state, str(args.id))
            )
            if state in ("complained", "bounced", "suppressed"):
                db.execute(
                    "INSERT OR REPLACE INTO blocked SELECT recipient,? FROM jobs WHERE email_id=?",
                    (state, str(args.id)),
                )
            return result
    if args.mode == "intro":
        source = Path(__file__).resolve().parent.parent / "references" / "example.json"
        message = draft(source, internal=True)
        with open(args.draft, "x", encoding="utf8") as out:
            json.dump(
                dict(
                    to=message["to"][0],
                    subject=message["subject"],
                    text=message["text"],
                ),
                out,
                ensure_ascii=False,
                indent=2,
            )
        args.mode, args.file, args.marketing, args.unsubscribe_url = (
            "preview",
            args.draft,
            False,
            None,
        )
    data = draft(args.file)
    original = data["text"]
    campaign = data.get("tags", [{}])[0].get("value")
    if args.mode == "marketing" or getattr(args, "marketing", False):
        data = marketing.compose(data, args.unsubscribe_url)
    elif getattr(args, "unsubscribe_url", None):
        raise ValueError("退订 URL 仅用于营销模式")
    raw = encode(data)
    digest = hashlib.sha256(raw).hexdigest()
    if args.mode == "preview":
        if args.html:
            with open(args.html, "x", encoding="utf-8") as f:
                f.write(
                    '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width, initial-scale=1">'
                    "<title>Visitly Desk · 邮件预览</title>"
                    "<style>body{background:#f3f7f7;color:#16253a;font:16px/1.65 system-ui;margin:0}"
                    "main{max-width:640px;margin:5vh auto;padding:clamp(20px,5vw,50px);background:white;border-top:4px solid #168674;overflow-wrap:anywhere}"
                    "small,a{color:#096e60}h1{font-size:23px;line-height:1.4}header{font-size:14px;color:#485767;border-bottom:1px solid #dce5e5;padding-bottom:18px;margin-bottom:22px}</style>"
                    "<main><small>Visitly Desk　／　邮件预览 · 未发送</small><h1>"
                    + html.escape(data["subject"])
                    + "</h1><header>发件人　"
                    + html.escape(data["from"])
                    + "<br>回复至　"
                    + html.escape(data["reply_to"])
                    + "<br>收件人　"
                    + html.escape(data["to"][0])
                    + "</header>"
                    + data["html"]
                    + "</main></html>"
                )
        return {
            "mode": "offline",
            "digest": digest,
            "suggested_job": str(uuid.uuid4()),
            "message": data,
        }
    if digest != args.digest:
        raise ValueError("预览与当前内容不一致，请重新预览")
    test_file = ledger.HOME / "test-address"
    allowed = os.getenv("VISITLY_TEST_TO") or (
        test_file.read_text(encoding="utf8") if test_file.exists() else ""
    )
    if args.mode == "test" and data["to"][0] not in (SIM, allowed):
        raise ValueError("不在测试地址范围内")
    if args.mode == "marketing" and data["to"][0].lower().endswith("@resend.dev"):
        raise ValueError("模拟地址请用 test")
    key = vault.get("send")
    if not re.fullmatch(r"re_[a-zA-Z0-9_-]+", key):
        raise ValueError("请先运行 setup")
    with ledger.session() as db:
        job = str(args.job)
        if (
            campaign
            and not db.execute(
                "SELECT 1 FROM campaigns WHERE code=?", (campaign,)
            ).fetchone()
        ):
            raise ValueError("请先登记该活动编号")
        cached = ledger.reserve(db, job, digest, data["to"][0], args.mode, time.time())
        if cached:
            return cached
        result = None
        try:
            db.execute(
                "INSERT OR REPLACE INTO letters VALUES(?,?,?,?)",
                (job, data["subject"], campaign, original),
            )
            result = request(
                db, key, payload=raw, idem="visitly-" + args.mode + "/" + job
            )
        except (urllib.error.URLError, ssl.SSLCertVerificationError) as exc:
            if isinstance(getattr(exc, "reason", exc), ssl.SSLCertVerificationError):
                db.execute("UPDATE jobs SET state='TLS rejected' WHERE job=?", (job,))
            raise
        finally:
            if result is not None:
                db.execute(
                    "UPDATE jobs SET email_id=?,state='accepted' WHERE job=?",
                    (result["id"], job),
                )
            db.execute(
                "INSERT INTO attempts SELECT job,ts,state FROM jobs WHERE job=?", (job,)
            )
        return result


if __name__ == "__main__":
    try:
        if os.name == "nt":
            sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (ValueError, OSError, OverflowError, sqlite3.Error, ImportError) as error:
        sys.exit(str(error) + "。若发送结果未知，先查日志，勿换 job 重发。")
