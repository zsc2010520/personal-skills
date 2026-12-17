"""Run with python -B scripts/test_offline.py. No live credentials or requests."""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import mail
import ledger
import learn
import crm
import ssl


class TestSolo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for module in (ledger, mail.vault):
            self.start(patch.object(module, "HOME", self.root))
        self.start(patch.dict(os.environ, {}, clear=True))
        self.start(patch.object(mail.vault, "get", return_value="re_mock"))
        self.http = self.start(patch("urllib.request.build_opener")).return_value.open
        self.http.side_effect = lambda *a, **k: io.BytesIO(
            b'{"id":"00000000-0000-4000-8000-000000000001"}'
        )
        self.to = "member@example.org"
        self.file = self.root / "draft.json"
        self.file.write_text(
            json.dumps(dict(to=self.to, subject="Hello", text="<script>")),
            encoding="utf8",
        )

    def start(self, m):
        self.addCleanup(m.stop)
        return m.start()

    def cli(self, *args):
        with patch.object(sys, "argv", ["mail", *map(str, args)]):
            return mail.main()

    def allow(self):
        self.cli(
            "consent",
            self.to,
            "--source",
            "Signup #42",
            "--at",
            "2020-03-01T12:00:00Z",
            "--confirmed-opt-in",
        )

    def test_consent_digest_and_cache(self):
        p = self.cli("preview", self.file, "--marketing")
        self.assertNotIn("<script>", p["message"]["html"])
        self.assertIn("mailto:", p["message"]["html"])
        args = [
            "marketing",
            self.file,
            "--approved",
            "--opt-outs-checked",
            "--job",
            p["suggested_job"],
            "--digest",
            p["digest"],
        ]
        with self.assertRaisesRegex(ValueError, "授权"):
            self.cli(*args)
        self.allow()
        with self.assertRaisesRegex(ValueError, "不一致"):
            self.cli(*args[:-1], "changed")
        self.cli(*args)
        self.assertTrue(self.cli(*args)["cached"])
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(self.cli("usage")["day_used"], 1)
        self.cli("block", self.to.upper())
        with self.assertRaisesRegex(ValueError, "禁发"):
            self.allow()

    def test_fixed_mailbox(self):
        fixed = "hello@marketing.visitlydesk.com"
        path = self.root / "sender.json"
        cfg = {
            "company": "Legacy Corp",
            "address": "42 Old Road",
            "reply": "old@example.org",
        }
        path.write_text(json.dumps(cfg), encoding="utf8")
        for flags in (
            [],
            ["--marketing"],
            ["--marketing", "--unsubscribe-url", "https://example.net/u/42"],
        ):
            msg = self.cli("preview", self.file, *flags)["message"]
            self.assertEqual(msg["from"], f"Visitly Desk <{fixed}>")
            self.assertEqual(msg["reply_to"], fixed)
            for value in cfg.values():
                self.assertNotIn(value, json.dumps(msg))
            if flags:
                self.assertIn("https://www.visitlydesk.com/", msg["text"])
                self.assertIn("Visitly Desk", msg["html"])
            if flags:
                self.assertIn("mailto:" + fixed, msg["headers"]["List-Unsubscribe"])
            if len(flags) == 1:
                self.assertIn("mailto:" + fixed, msg["html"])
            if len(flags) > 1:
                self.assertIn(flags[-1], msg["headers"]["List-Unsubscribe"])

    def test_intro_offline(self):
        for i, recipient in enumerate([mail.SIM, self.to]):
            if i:
                self.cli("test-address", self.to)
            html = self.root / f"preview{i}.html"
            draft = self.root / f"preview{i}.json"
            p = self.cli("intro", "--draft", draft, "--html", html)
            self.assertEqual(p["message"]["to"], [recipient])
            self.assertEqual(p["message"]["reply_to"], mail.MAILBOX)
            self.assertIn("海外客户", html.read_text(encoding="utf8"))
            self.assertEqual(p["digest"], self.cli("preview", draft)["digest"])
            with self.assertRaises(FileExistsError):
                self.cli("intro", "--draft", draft, "--html", html)
        self.http.assert_not_called()
        mail.vault.get.assert_not_called()
        self.assertEqual(self.cli("usage")["day_used"], 0)

    def test_product_cache(self):
        cache = self.root / "pages.json"
        with (
            patch.object(learn, "CACHE", cache),
            patch.object(
                learn, "fetch", return_value={"text": "first", "assets": []}
            ) as fetch,
        ):
            learn.refresh(now=1)
            self.assertEqual(fetch.call_count, 4)
            learn.refresh(now=learn.TTL)
            self.assertEqual(fetch.call_count, 4)
            fetch.return_value = {"text": "second", "assets": []}
            state, _ = learn.refresh(now=learn.TTL + 1)
            self.assertEqual(state["zh"]["status"], "changed")
            fetch.side_effect = OSError()
            state, records = learn.refresh(force=True, now=learn.TTL + 2)
            self.assertTrue(state["en"]["status"].startswith("unavailable"))
            self.assertEqual(records["en"]["text"], "second")
            self.assertEqual(records["en"]["at"], learn.TTL + 1)
            fetch.side_effect = None
            state, _ = learn.refresh(now=learn.TTL + 3)
            self.assertEqual(state["en"]["status"], "unchanged")

    def test_legacy_and_ambiguous_responses(self):
        self.allow()
        with ledger.session() as db:
            t = 1735689600
            for code in (400, 401, 403, 422, 429, 408):
                db.execute(
                    "INSERT INTO jobs VALUES(?,?,?,?,?,?,?)",
                    (
                        str(code),
                        "sha",
                        ledger.address(self.to),
                        "marketing",
                        t,
                        None,
                        "HTTP " + str(code),
                    ),
                )
            self.assertEqual(ledger.usage(db, t + 60)["day_used"], 1)
            with self.assertRaisesRegex(ValueError, "7 天"):
                ledger.reserve(db, "next", "sha", self.to, "marketing", t + 60)
        p = self.cli("preview", self.file, "--marketing")
        args = [
            "marketing",
            self.file,
            "--job",
            p["suggested_job"],
            "--digest",
            p["digest"],
            "--approved",
            "--opt-outs-checked",
        ]
        self.http.side_effect = urllib.error.HTTPError(
            "mock", 503, "error", {}, io.BytesIO(b"{}")
        )
        with self.assertRaisesRegex(ValueError, "503"):
            self.cli(*args)
        with patch("time.time", return_value=2100000000):
            with self.assertRaisesRegex(ValueError, "未知"):
                self.cli(
                    *args[:-1],
                    "--opt-outs-checked",
                    "--job",
                    "00000000-0000-4000-8000-000000000042",
                )
        self.assertEqual(self.http.call_count, 1)

    def test_image_and_network_probe(self):
        self.file.write_text(
            json.dumps(
                dict(
                    to=self.to,
                    subject="Hello",
                    text="Test",
                    template="product",
                    image="overview",
                )
            )
        )
        html = self.cli("preview", self.file)["message"]["html"]
        self.assertIn("assets/overview.jpg", html)
        self.assertIn("assets/ads.mp4", html)
        self.http.side_effect = urllib.error.HTTPError(
            "mock", 405, "head", {}, io.BytesIO(b"")
        )
        result = self.cli("network")
        self.assertFalse(result["credentials_tested"])
        req = self.http.call_args.args[0]
        self.assertEqual(req.get_method(), "HEAD")
        self.assertFalse(req.has_header("Authorization"))
        self.assertEqual(self.cli("usage")["day_used"], 0)

    def test_v2_database(self):
        import sqlite3

        db = sqlite3.connect(self.root / "jobs.db")
        db.executescript("""
        CREATE TABLE jobs(job TEXT PRIMARY KEY,digest TEXT,recipient TEXT,kind TEXT,ts REAL,email_id TEXT,state TEXT DEFAULT 'unknown');
        CREATE TABLE blocked(recipient TEXT PRIMARY KEY,reason TEXT);
        """)
        who = ledger.address(self.to)
        db.execute("INSERT INTO blocked VALUES(?,?)", (who, "unsubscribe"))
        db.execute(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?)",
            ("old", "sha", who, "marketing", 1735689600, "previous", "delivered"),
        )
        db.commit()
        db.close()
        self.assertEqual(
            self.cli("history", "--email", self.to)[0]["email_id"], "previous"
        )
        self.assertEqual(self.crm("today")["blocked"], 1)
        with self.assertRaisesRegex(ValueError, "禁发"):
            self.allow()

    def test_limits(self):
        self.allow()
        with ledger.session() as db:
            t = 1735689600

            def put(i, delta):
                ledger.reserve(
                    db, str(i), "sha", self.to.upper(), "marketing", t + delta
                )
                db.execute("UPDATE jobs SET state='accepted' WHERE job=?", (str(i),))

            put(1, 0)
            with self.assertRaisesRegex(ValueError, "冷却"):
                put(2, 29)
            with self.assertRaisesRegex(ValueError, "7 天"):
                put(2, 30)
            for i in [2, 3]:
                put(i, (i - 1) * 604800)
            with self.assertRaisesRegex(ValueError, "3 封"):
                put(4, 3 * 604800)
            db.execute("DELETE FROM jobs")
            db.executemany(
                "INSERT INTO jobs(job,ts) VALUES(?,?)", [(str(i), t) for i in range(80)]
            )
            with self.assertRaisesRegex(ValueError, "限额"):
                put(81, 60)
            self.assertEqual(ledger.usage(db, t + 86400)["day_used"], 0)
            db.executemany(
                "INSERT INTO jobs(job,ts) VALUES(?,?)",
                [(str(i), t) for i in range(80, 2800)],
            )
            with self.assertRaisesRegex(ValueError, "限额"):
                put(2801, 86400)
            self.assertEqual(ledger.usage(db, t + 31 * 86400)["month_used"], 0)

    def test_parallel(self):
        def reserve(i):
            with ledger.session() as db:
                try:
                    ledger.reserve(db, str(i), "sha", self.to, "test", 1735689600)
                except ValueError:
                    return False
                return True

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(reserve, [1, 2])), 1)

    def test_test_address_and_429(self):
        p = self.cli("preview", self.file)
        args = ["test", self.file, "--digest", p["digest"], "--job", p["suggested_job"]]
        with self.assertRaisesRegex(ValueError, "范围"):
            self.cli(*args)
        self.cli("test-address", self.to)
        self.http.side_effect = urllib.error.HTTPError(
            "mock",
            429,
            "limited",
            {"Retry-After": "90"},
            io.BytesIO(b'{"name":"rate_limit_exceeded"}'),
        )
        with self.assertRaisesRegex(ValueError, "429"):
            self.cli(*args)
        self.assertGreater(self.cli("usage")["wait_seconds"], 80)
        with self.assertRaises(ValueError):
            self.cli(*args)
        self.assertEqual(self.http.call_count, 1)

    def crm(self, *args):
        with patch.object(sys, "argv", ["crm", *map(str, args)]):
            return crm.main()

    def test_rejected_marketing_retry(self):
        self.allow()
        p = self.cli("preview", self.file, "--marketing")
        args = [
            "marketing",
            self.file,
            "--job",
            p["suggested_job"],
            "--digest",
            p["digest"],
            "--approved",
            "--opt-outs-checked",
        ]
        self.http.side_effect = urllib.error.HTTPError(
            "mock",
            429,
            "limited",
            {"Retry-After": "60"},
            io.BytesIO(b'{"name":"rate_limit_exceeded"}'),
        )
        with patch("time.time", return_value=2000000000):
            with self.assertRaisesRegex(ValueError, "429"):
                self.cli(*args)
            self.assertEqual(self.cli("usage")["day_used"], 0)
            with self.assertRaisesRegex(ValueError, "冷却"):
                self.cli(*args)
        with patch("time.time", return_value=2000000061):
            self.http.side_effect = lambda *a, **k: io.BytesIO(b'{"id":"ok"}')
            self.assertEqual(self.cli(*args)["id"], "ok")
            self.assertTrue(self.cli(*args)["cached"])
            self.assertEqual(self.cli("usage")["day_used"], 1)
            self.assertEqual(self.http.call_count, 2)

    def test_tls_failure(self):
        self.cli("test-address", self.to)
        p = self.cli("preview", self.file)
        self.http.side_effect = urllib.error.URLError(
            ssl.SSLCertVerificationError("mock")
        )
        with self.assertRaises(urllib.error.URLError):
            self.cli(
                "test", self.file, "--job", p["suggested_job"], "--digest", p["digest"]
            )
        self.assertEqual(self.cli("usage")["day_used"], 0)

    def test_import_and_reply(self):
        path = self.root / "list.csv"
        path.write_text(
            "company,email,consent\nCompany,member@example.org,true\nCompany,MEMBER@example.org,true\nBad,invalid,true\n",
            encoding="utf8",
        )
        self.assertEqual(self.crm("import", path)["new"], 1)
        self.assertFalse(self.crm("find", "Company"))
        self.assertEqual(self.crm("import", path, "--apply")["duplicates"], 1)
        self.assertEqual(self.crm("import", path, "--apply")["existing"], 1)
        with self.assertRaisesRegex(ValueError, "授权"):
            self.cli("check", self.to)
        self.allow()
        args = ["event", self.to, "demo", "--ref", "gmail:1"]
        self.crm(*args)
        self.assertTrue(self.crm(*args)["duplicate"])
        self.assertEqual(len(self.crm("today")["todo"]), 1)
        with ledger.session() as db:
            with self.assertRaisesRegex(ValueError, "暂停"):
                ledger.reserve(db, "new", "x", self.to, "marketing", 2000000000)
        self.crm("event", self.to, "unsubscribe", "--ref", "gmail:2")
        self.assertFalse(self.crm("today")["todo"])
        with self.assertRaisesRegex(ValueError, "禁发"):
            self.cli("check", self.to)
        with self.assertRaisesRegex(ValueError, "禁发"):
            self.crm("event", self.to, "resume", "--ref", "a")

    def test_templates_and_campaign(self):
        self.crm("campaign", "VD1", "Reception")
        self.allow()
        for lang in ("zh", "en"):
            for layout in ("personal", "product", "scenario", "followup"):
                self.file.write_text(
                    json.dumps(
                        dict(
                            to=self.to,
                            subject="Visitor",
                            text="<script>",
                            language=lang,
                            template=layout,
                            campaign="VD1",
                        )
                    ),
                    encoding="utf8",
                )
                p = self.cli("preview", self.file, "--marketing")
                m = p["message"]
                self.assertNotIn("<script>", m["html"])
                for part in ("text", "html"):
                    self.assertEqual("退订" in m[part], lang == "zh")
                    self.assertEqual("You opted in" in m[part], lang == "en")
        self.cli(
            "marketing",
            self.file,
            "--job",
            p["suggested_job"],
            "--digest",
            p["digest"],
            "--approved",
            "--opt-outs-checked",
        )
        self.crm("event", self.to, "price", "--ref", "m1", "--job", p["suggested_job"])
        report = self.crm("report", "--campaign", "VD1")
        self.assertEqual(report["accepted"], 1)
        self.assertEqual(report["feedback"], [dict(kind="price", contacts=1)])
        self.assertEqual(
            self.cli("history", "--email", self.to)[0]["subject"], "Visitor"
        )
        self.assertEqual(len(self.crm("timeline", self.to)), 2)

    def test_timeout(self):
        self.cli("test-address", self.to)
        p = self.cli("preview", self.file)
        args = ["test", self.file, "--digest", p["digest"], "--job", p["suggested_job"]]
        self.http.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.cli(*args)
        with self.assertRaisesRegex(ValueError, "已有任务"):
            self.cli(*args)
        self.assertEqual(self.cli("usage")["uncertain"], 1)
        self.crm(
            "resolve",
            p["suggested_job"],
            "--rejected",
            "--evidence",
            "mock provider log",
        )
        self.assertEqual(self.cli("usage")["day_used"], 0)
        self.assertEqual(self.http.call_count, 1)

    def test_setup_and_cancel(self):
        token = "re_" + "x" * 25
        with (
            patch("tkinter.Tk"),
            patch("tkinter.simpledialog.askstring", side_effect=[None, token]),
            patch.object(mail.vault, "vault") as save,
        ):
            self.assertFalse(self.cli("setup")["saved"])
            save.assert_not_called()
            result = self.cli("setup")
            save.assert_called_once_with("send", token)
            self.assertNotIn(token, str(result))
            self.http.assert_not_called()

    def test_status_block(self):
        self.cli("test-address", self.to)
        p = self.cli("preview", self.file)
        mid = self.cli(
            "test", self.file, "--digest", p["digest"], "--job", p["suggested_job"]
        )["id"]
        self.http.side_effect = lambda *a, **k: io.BytesIO(
            json.dumps({"id": mid, "last_event": "complained"}).encode()
        )
        with patch("time.time", return_value=2000000000):
            self.assertEqual(self.cli("status", mid)["last_event"], "complained")
        with self.assertRaisesRegex(ValueError, "禁发"):
            self.allow()


if __name__ == "__main__":
    unittest.main()
