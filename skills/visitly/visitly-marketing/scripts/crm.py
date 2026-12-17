"""Single-user local CRM. No remote API, send or consent operations."""

import argparse
import csv
import json
import re
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

import ledger
from marketing import email, fields

KINDS = (
    "research",
    "replied",
    "interested",
    "price",
    "demo",
    "paused",
    "wrong",
    "auto",
    "won",
    "unsubscribe",
    "complaint",
    "bounce",
    "resume",
)
STOP = ("unsubscribe", "complaint", "bounce")


def rows(path, sheet):
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            yield from csv.reader(f)
    elif path.suffix.lower() == ".xlsx":
        try:
            import openpyxl
        except ImportError:
            raise ValueError(
                "XLSX 需要 openpyxl，可使用 Codex 自带的 Python 或 UTF-8 CSV"
            ) from None
        book = openpyxl.load_workbook(
            path, read_only=True, data_only=True, keep_links=False
        )
        try:
            tab = sheet or (
                "联系方式明细"
                if "联系方式明细" in book.sheetnames
                else book.sheetnames[0]
            )
            if tab not in book.sheetnames:
                raise ValueError("找不到指定工作表")
            yield from book[tab].values
        finally:
            book.close()
    else:
        raise ValueError("仅支持 xlsx 或 csv")


def load(db, path, sheet=None, apply=False):
    header = None
    found = {}
    conflicts = set()
    invalid = []
    duplicates = 0
    for i, row in enumerate(rows(path, sheet), 1):
        values = [str(v or "").strip() for v in row]
        if header is None:
            if i > 40:
                break
            header = [
                {
                    "企业名称": "company",
                    "邮箱": "email",
                    "公示邮箱": "email",
                    "公开联系方式": "email",
                    "来源链接": "source",
                    "接触方式": "channel",
                }.get(h, h.lower())
                for h in values
            ]
            if not {"company", "email"} <= set(header):
                header = None
            continue
        item = dict(zip(header, values))
        if item.get("channel", "邮件").lower() not in (
            "邮件",
            "邮箱",
            "email",
        ) or not any(values):
            continue
        company = item.get("company", "")
        try:
            fields(company)
            addr = email(item.get("email", ""))
        except ValueError:
            invalid.append(i)
            continue
        who = ledger.address(addr)
        if who in found:
            if company != found[who][0]:
                conflicts.add(who)
            else:
                duplicates += 1
            continue
        found[who] = (company, addr, item.get("source", ""))
    if header is None:
        raise ValueError("表头需有企业名称和邮箱，或 company,email")
    added = existing = 0
    for who, (company, addr, source) in found.items():
        old = db.execute(
            "SELECT company FROM people WHERE recipient=?", (who,)
        ).fetchone()
        if old and old[0] and old[0] != company:
            conflicts.add(who)
        if who in conflicts:
            continue
        if old:
            existing += 1
        else:
            added += 1
        if apply:
            db.execute(
                """INSERT INTO people(recipient,company,email,source) VALUES(?,?,?,?)
              ON CONFLICT(recipient) DO UPDATE SET company=excluded.company,source=excluded.source WHERE people.company=''""",
                (who, company, addr, source),
            )
    return dict(
        applied=apply,
        companies=len({v[0] for k, v in found.items() if k not in conflicts}),
        new=added,
        existing=existing,
        duplicates=duplicates,
        conflicting_addresses=len(conflicts),
        invalid_rows=invalid,
        consents_added=0,
    )


def record(db, a):
    who = ledger.address(email(a.email))
    fields(a.ref)
    if a.due:
        date.fromisoformat(a.due)
    old = db.execute(
        "SELECT recipient,kind FROM feedback WHERE ref=?", (a.ref,)
    ).fetchone()
    if old:
        if tuple(old) != (who, a.kind):
            raise ValueError("事件编号冲突")
        return {"duplicate": True}
    if (
        a.job
        and not db.execute(
            "SELECT 1 FROM jobs WHERE job=? AND recipient=? AND email_id IS NOT NULL",
            (a.job, who),
        ).fetchone()
    ):
        raise ValueError("事件与邮件地址或发送任务不匹配")
    if (
        a.kind == "resume"
        and db.execute("SELECT 1 FROM blocked WHERE recipient=?", (who,)).fetchone()
    ):
        raise ValueError("禁发地址不可恢复营销")
    db.execute(
        "INSERT OR IGNORE INTO people(recipient,company,email,source) VALUES(?,'',?,'')",
        (who, a.email),
    )
    db.execute(
        "INSERT INTO feedback VALUES(?,?,?,?,?,?)",
        (a.ref, who, a.kind, time.time(), a.note, a.job),
    )
    if a.kind in STOP:
        db.execute("INSERT OR REPLACE INTO blocked VALUES(?,?)", (who, a.kind))
        db.execute(
            "UPDATE people SET stage='paused',due=NULL WHERE recipient=?", (who,)
        )
    elif a.kind not in ("auto", "research"):
        db.execute(
            "UPDATE people SET stage=?,due=? WHERE recipient=?",
            ("active" if a.kind == "resume" else a.kind, a.due, who),
        )
    elif a.due:
        db.execute("UPDATE people SET due=? WHERE recipient=?", (a.due, who))
    return dict(
        recorded=a.kind,
        blocked=bool(
            db.execute("SELECT 1 FROM blocked WHERE recipient=?", (who,)).fetchone()
        ),
    )


def query(db, sql, params=()):
    return [dict(row) for row in db.execute(sql, params)]


def report(db, code, days):
    if days < 1:
        raise ValueError("天数须为正整数")
    start = time.time() - 86400 * days
    where = " FROM jobs j LEFT JOIN letters l USING(job) WHERE j.kind='marketing' AND j.ts>=? AND (? IS NULL OR l.campaign=?)"
    args = (start, code, code)
    return dict(
        window_days=days,
        campaign=code,
        jobs=query(
            db, "SELECT j.state,count(*) AS n" + where + " GROUP BY j.state", args
        ),
        observed_delivery=query(
            db,
            "SELECT d.state,count(*) AS n FROM delivery d JOIN jobs j USING(job) LEFT JOIN letters l USING(job) WHERE j.kind='marketing' AND j.ts>=? AND (? IS NULL OR l.campaign=?) GROUP BY d.state",
            args,
        ),
        accepted=db.execute("SELECT count(j.email_id)" + where, args).fetchone()[0],
        feedback=query(
            db,
            "SELECT f.kind,count(DISTINCT f.recipient) AS contacts FROM feedback f JOIN jobs j USING(job) LEFT JOIN letters l USING(job) WHERE j.kind='marketing' AND j.ts>=? AND (? IS NULL OR l.campaign=?) GROUP BY f.kind",
            args,
        ),
        unattributed_events=(
            db.execute(
                "SELECT count(*) FROM feedback WHERE ts>=? AND job IS NULL", (start,)
            ).fetchone()[0]
            if not code
            else None
        ),
    )


def run(db, a):
    if a.cmd == "import":
        return load(db, a.path, a.sheet, a.apply)
    if a.cmd == "event":
        return record(db, a)
    if a.cmd == "campaign":
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", a.code):
            raise ValueError("活动编号格式错误")
        fields(a.title)
        db.execute("INSERT INTO campaigns VALUES(?,?)", (a.code, a.title))
        return {"created": a.code}
    if a.cmd == "report":
        if (
            a.campaign
            and not db.execute(
                "SELECT 1 FROM campaigns WHERE code=?", (a.campaign,)
            ).fetchone()
        ):
            raise ValueError("找不到指定活动")
        return report(db, a.campaign, a.days)
    if a.cmd == "today":
        return dict(
            recent=report(db, None, 1),
            quota=ledger.usage(db, time.time()),
            stages=query(
                db,
                "SELECT stage,count(*) AS n FROM people LEFT JOIN blocked USING(recipient) WHERE reason IS NULL GROUP BY stage",
            ),
            blocked=db.execute("SELECT count(*) FROM blocked").fetchone()[0],
            todo=query(
                db,
                """SELECT company,email,stage,due FROM people LEFT JOIN blocked USING(recipient)
          WHERE reason IS NULL AND ((due IS NOT NULL AND due<=?) OR (due IS NULL AND stage IN ('interested','replied','price','demo')))
          ORDER BY coalesce(due,'9999'),company LIMIT 50""",
                (date.today().isoformat(),),
            ),
            unknown=query(
                db,
                "SELECT job,subject FROM jobs LEFT JOIN letters USING(job) WHERE state='unknown' ORDER BY ts LIMIT 20",
            ),
        )
    if a.cmd == "campaigns":
        return query(db, "SELECT code,title FROM campaigns ORDER BY code")
    if a.cmd == "find":
        return query(
            db,
            """SELECT company,email,people.source,stage,due,reason AS blocked,at AS consent_at FROM people
         LEFT JOIN blocked USING(recipient) LEFT JOIN consent USING(recipient)
         WHERE instr(lower(company),lower(?)) OR instr(lower(email),lower(?)) ORDER BY company LIMIT 100""",
            (a.term, a.term),
        )
    if a.cmd == "timeline":
        who = ledger.address(email(a.email))
        return query(
            db,
            """SELECT ts,kind,state AS detail,subject,body,job,campaign FROM jobs LEFT JOIN letters USING(job) WHERE recipient=?
        UNION ALL SELECT ts,kind,note,NULL,NULL,job,NULL FROM feedback WHERE recipient=? ORDER BY ts DESC LIMIT 100""",
            (who, who),
        )
    if a.cmd == "resolve":
        row = db.execute("SELECT state FROM jobs WHERE job=?", (a.job,)).fetchone()
        if not row or row[0] != "unknown":
            raise ValueError("只处理未知状态的任务")
        fields(a.evidence)
        if (
            a.id
            and db.execute(
                "SELECT 1 FROM jobs WHERE email_id=?", (str(a.id),)
            ).fetchone()
        ):
            raise ValueError("邮件 ID 已关联其他任务")
        state = "accepted" if a.id else "confirmed rejected"
        db.execute(
            "UPDATE jobs SET state=?,email_id=? WHERE job=?",
            (state, str(a.id) if a.id else None, a.job),
        )
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?)",
            (a.job, time.time(), state + " " + a.evidence),
        )
        return dict(state=state)


def main():
    import uuid

    p = argparse.ArgumentParser()
    subs = p.add_subparsers(dest="cmd", required=True)
    cmd = subs.add_parser("import")
    cmd.add_argument("path", type=Path)
    cmd.add_argument("--sheet")
    cmd.add_argument("--apply", action="store_true")
    subs.add_parser("today")
    subs.add_parser("campaigns")
    subs.add_parser("timeline").add_argument("email")
    subs.add_parser("find").add_argument("term")
    cmd = subs.add_parser("event")
    cmd.add_argument("email")
    cmd.add_argument("kind", choices=KINDS)
    cmd.add_argument("--ref", required=True)
    cmd.add_argument("--job")
    cmd.add_argument("--note", default="")
    cmd.add_argument("--due")
    cmd = subs.add_parser("campaign")
    cmd.add_argument("code")
    cmd.add_argument("title")
    cmd = subs.add_parser("report")
    cmd.add_argument("--days", type=int, default=7)
    cmd.add_argument("--campaign")
    cmd = subs.add_parser("resolve")
    cmd.add_argument("job")
    cmd.add_argument("--evidence", required=True)
    result = cmd.add_mutually_exclusive_group(required=True)
    result.add_argument("--id", type=uuid.UUID)
    result.add_argument("--rejected", action="store_true")
    args = p.parse_args()
    with ledger.session() as db:
        db.execute("BEGIN IMMEDIATE")
        result = run(db, args)
        db.commit()
        return result


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=sys.platform == "win32", indent=2))
    except (ValueError, OSError, sqlite3.Error) as e:
        sys.exit(str(e))
