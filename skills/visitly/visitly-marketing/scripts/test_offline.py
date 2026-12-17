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

    def test_limits(self):
        self.allow()
        with ledger.session() as db:
            t = 1735689600

            def put(i, delta):
                return ledger.reserve(
                    db, str(i), "sha", self.to.upper(), "marketing", t + delta
                )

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
