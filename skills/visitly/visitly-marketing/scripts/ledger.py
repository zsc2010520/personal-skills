"""Per-user, persistent, fail-closed quota accounting."""

import hashlib
import math
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path

HOME = Path.home() / ".visitly-marketing"
DAY, MONTH, GAP = 80, 2800, 30
# Explicit rejections from v2 and v3. An ambiguous response stays reserved.
REJECTED = (
    "HTTP 400",
    "HTTP 401",
    "HTTP 403",
    "HTTP 404",
    "HTTP 405",
    "HTTP 413",
    "HTTP 415",
    "HTTP 422",
    "HTTP 429",
    "TLS rejected",
    "confirmed rejected",
)
COUNTED = "state NOT IN (" + ",".join("'" + x + "'" for x in REJECTED) + ")"


def address(value):
    return hashlib.sha256(value.strip().casefold().encode()).hexdigest()


def periods(now):
    d = datetime.fromtimestamp(now, timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return d.timestamp(), d.replace(day=1).timestamp()


@contextmanager
def session():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Use a separate SQLite writer lock so reservations can commit before HTTP.
    lock = sqlite3.connect(HOME / "serial.db", timeout=25)
    db = sqlite3.connect(HOME / "jobs.db", isolation_level=None)
    try:
        lock.execute("BEGIN IMMEDIATE")
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
          job TEXT PRIMARY KEY, digest TEXT, recipient TEXT, kind TEXT,
          ts REAL, email_id TEXT, state TEXT DEFAULT 'unknown');
        CREATE TABLE IF NOT EXISTS delivery (job TEXT,state TEXT,ts REAL,PRIMARY KEY(job,state));
        CREATE TABLE IF NOT EXISTS attempts (job TEXT, ts REAL, outcome TEXT);
        CREATE TABLE IF NOT EXISTS letters (job TEXT PRIMARY KEY, subject TEXT, campaign TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS feedback (ref TEXT PRIMARY KEY, recipient TEXT, kind TEXT, ts REAL, note TEXT, job TEXT);
        CREATE TABLE IF NOT EXISTS people (recipient TEXT PRIMARY KEY, company TEXT, email TEXT, source TEXT, stage TEXT DEFAULT 'research', due TEXT);
        CREATE TABLE IF NOT EXISTS campaigns (code TEXT PRIMARY KEY, title TEXT);
        CREATE TABLE IF NOT EXISTS gates (name TEXT PRIMARY KEY, until_ts REAL);
        CREATE TABLE IF NOT EXISTS consent (recipient TEXT PRIMARY KEY, source TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS blocked (recipient TEXT PRIMARY KEY, reason TEXT);
        """)
        yield db
    finally:
        db.close()
        lock.close()


def gate(db, name, until):
    db.execute(
        "INSERT INTO gates VALUES (?,?) ON CONFLICT(name) DO UPDATE SET until_ts=max(until_ts,excluded.until_ts)",
        (name, until),
    )


def remaining(db, name, now):
    row = db.execute("SELECT until_ts FROM gates WHERE name=?", (name,)).fetchone()
    return max(0, math.ceil(row[0] - now)) if row else 0


def usage(db, now):
    day, month = periods(now)
    today, total, last = db.execute(
        "SELECT count(CASE WHEN ts>=? THEN 1 END), count(CASE WHEN ts>=? THEN 1 END),max(ts) FROM jobs WHERE "
        + COUNTED,
        (day, month),
    ).fetchone()
    return dict(
        day_used=today,
        day_remaining=max(0, DAY - today),
        month_remaining=max(0, MONTH - total),
        day_limit=DAY,
        month_used=total,
        month_limit=MONTH,
        wait_seconds=max(
            remaining(db, "api", now),
            remaining(db, "send", now),
            math.ceil(last + GAP - now) if last is not None else 0,
        ),
        uncertain=db.execute(
            "SELECT count(*) FROM jobs WHERE state='unknown'"
        ).fetchone()[0],
    )


def reserve(db, job, digest, to, kind, now):
    row = db.execute("SELECT * FROM jobs WHERE job=?", (job,)).fetchone()
    if row:
        if row["digest"] != digest or row["kind"] != kind:
            raise ValueError("任务编号与原内容冲突")
        if row["email_id"]:
            return dict(id=row["email_id"], cached=True, state=row["state"])
        if row["state"] not in REJECTED:
            raise ValueError("已有任务，状态 " + row["state"] + "，请核对 Resend 日志")
    u = usage(db, now)
    if u["day_used"] >= DAY or u["month_used"] >= MONTH:
        raise ValueError("已达到本机日或月限额")
    if u["wait_seconds"]:
        raise ValueError("发送冷却，至少等待 %s 秒" % u["wait_seconds"])
    who = address(to)
    if db.execute("SELECT 1 FROM blocked WHERE recipient=?", (who,)).fetchone():
        raise ValueError("该地址已禁发")
    if db.execute(
        "SELECT 1 FROM jobs WHERE recipient=? AND state='unknown'", (who,)
    ).fetchone():
        raise ValueError("该地址有结果未知的任务，请先核实 Resend 日志")
    if kind == "marketing":
        if db.execute(
            "SELECT 1 FROM people WHERE recipient=? AND stage IN ('paused','replied','interested','price','demo','won','wrong')",
            (who,),
        ).fetchone():
            raise ValueError("客户已回复或暂停联系，请先人工核对跟进状态")
        if not db.execute("SELECT 1 FROM consent WHERE recipient=?", (who,)).fetchone():
            raise ValueError("缺少 VisitlyDesk 营销授权")
        last, n = db.execute(
            "SELECT max(ts),count(CASE WHEN ts>=? THEN 1 END) FROM jobs WHERE recipient=? AND kind='marketing' AND "
            + COUNTED,
            (periods(now)[1], who),
        ).fetchone()
        if n >= 3 or (last is not None and now - last < 7 * 86400):
            raise ValueError("同一联系人 7 天间隔或每月 3 封限制")
    db.execute(
        "INSERT INTO jobs(job,digest,recipient,kind,ts) VALUES(?,?,?,?,?) ON CONFLICT(job) DO UPDATE SET ts=excluded.ts,state='unknown'",
        (job, digest, who, kind, now),
    )


def backoff(db, headers, name):
    now = time.time()
    tomorrow = periods(now)[0] + 86400
    delay = headers.get("Retry-After", "")
    if delay.isdigit():
        gate(db, "api", now + max(1, int(delay)))
    if name == "daily_quota_exceeded":
        gate(db, "send", tomorrow)
    elif name == "monthly_quota_exceeded":
        first = datetime.fromtimestamp(now, timezone.utc).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        gate(db, "send", (first + timedelta(days=32)).replace(day=1).timestamp())
    else:
        delay = headers.get("Retry-After", "")
        gate(db, "api", now + (max(1, int(delay)) if delay.isdigit() else 60))
