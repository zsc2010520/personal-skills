"""Permission and footer checks for VisitlyDesk opt-in email."""

import html
import json
import re
import time
from datetime import datetime
from urllib.parse import urlsplit
from ledger import HOME, address


def email(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value
    ):
        raise ValueError("需要单个邮箱")
    return value


def fields(*values):
    if any(
        not isinstance(v, str) or not v.strip() or not v.isprintable() for v in values
    ):
        raise ValueError("企业名称、地址、授权来源等必须是非空单行文本")


def manage(db, args):
    who = address(email(args.email))
    if args.mode == "block":
        db.execute("INSERT OR REPLACE INTO blocked VALUES(?,?)", (who, args.reason))
        return {"blocked": True}
    if args.mode == "consent":
        fields(args.source)
        dt = datetime.fromisoformat(args.at.replace("Z", "+00:00"))
        if dt.tzinfo is None or dt.timestamp() > time.time():
            raise ValueError("授权时间须带时区且不晚于现在")
        check(db, who)
        db.execute(
            "INSERT INTO consent VALUES(?,?,?) ON CONFLICT(recipient) DO UPDATE SET source=excluded.source, at=excluded.at",
            (who, args.source, args.at),
        )
        return {"recorded": "VisitlyDesk marketing email"}
    return check(db, who, required=True)


def check(db, who, required=False):
    if db.execute("SELECT 1 FROM blocked WHERE recipient=?", (who,)).fetchone():
        raise ValueError("该地址已禁发")
    if required:
        record = db.execute(
            "SELECT source,at FROM consent WHERE recipient=?", (who,)
        ).fetchone()
        if not record:
            raise ValueError("缺少 VisitlyDesk 邮件营销授权")
        return dict(record)


def profile(args):
    fields(args.company, args.address)
    email(args.reply)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    (HOME / "sender.json").write_text(
        json.dumps(dict(company=args.company, address=args.address, reply=args.reply)),
        encoding="utf8",
    )
    return {"saved": True}


def compose(data, link):
    path = HOME / "sender.json"
    if not path.exists():
        raise ValueError("先配置 profile，提供真实公司名称、地址和有人处理的回复邮箱")
    cfg = json.loads(path.read_text(encoding="utf8"))
    reply = email(cfg["reply"])
    fields(cfg["company"], cfg["address"])
    reason = "您收到本邮件是因为您已同意接收 VisitlyDesk 产品推广邮件。"
    company = cfg["company"] + " · " + cfg["address"]
    target = "mailto:" + reply + "?subject=Unsubscribe"
    header = "<" + target + ">"
    data["headers"] = {}
    if link is not None:
        parts = urlsplit(link)
        if (
            not re.fullmatch(r"https://[A-Za-z0-9./_~?&=%+-]+", link)
            or not parts.hostname
            or parts.hostname in ("example.org", "example.com", "localhost")
            or not parts.path.strip("/")
        ):
            raise ValueError("需要有效的专属 HTTPS 退订链接")
        target = link
        header = "<" + target + ">, " + header
        data["headers"]["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    data["headers"]["List-Unsubscribe"] = header
    data["reply_to"] = reply
    data["text"] += f"\n\n{reason}\n{company}\n退订：{target}\n也可回复“退订”。"
    data["html"] += (
        "<hr><p>"
        + html.escape(reason)
        + "<br>"
        + html.escape(company)
        + '</p><p><a href="'
        + html.escape(target, quote=True)
        + '">退订</a>，也可回复“退订”。</p>'
    )
    return data
