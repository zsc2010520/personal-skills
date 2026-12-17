import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import emailbox as mail


class Tests(unittest.TestCase):
    @patch("emailbox.imaplib.IMAP4_SSL")
    @patch("emailbox.account", return_value=("test@example.com", "fake", False))
    def test_read(self, account, connect):
        c = connect.return_value.__enter__.return_value
        c.select.return_value = ("OK", [])
        c.response.return_value = ("UIDVALIDITY", [b"11"])
        c.uid.side_effect = [("OK", [b"8"]), ("OK", [(b"", b"Subject: Hello\r\n\r\n")]),
                             ("OK", [(b"", b"Subject: Hello\r\n\r\nWorld")])]
        self.assertEqual(mail.list_emails(keyword="hello")["emails"][0]["id"], "11:8")
        self.assertEqual(mail.read_email("11:8")["body"], "World")
        self.assertIn("error", mail.read_email("10:8"))
        self.assertIn("error", mail.read_email("11:1:*"))
        c.select.assert_called_with("INBOX", readonly=True)
        self.assertEqual(c.uid.call_count, 3)
        for call in c.uid.call_args_list[1:]:
            self.assertIn("BODY.PEEK", call.args[2])

    @patch("emailbox.smtp")
    @patch("emailbox.subprocess.run")
    @patch("emailbox.account", return_value=("test@example.com", "fake", False))
    def test_send_gate(self, account, dialog, smtp):
        args = ("one@example.org", "Hello", "Test")
        mail.send_email(*args)
        dialog.assert_not_called()
        account.return_value = ("test@example.com", "fake", True)
        mail.send_email("a@example.org,b@example.org", "Hi", "Test")
        mail.send_email(args[0], "Hi\nBcc: bad", "Test")
        dialog.assert_not_called()
        dialog.return_value.returncode = 1
        mail.send_email(*args)
        smtp.assert_not_called()
        self.assertNotIn(b"fake", dialog.call_args.kwargs["input"])
        dialog.return_value.returncode = 0
        mail.send_email(*args)
        smtp.return_value.__enter__.return_value.send_message.assert_called_once()

    def test_stdio_and_eof(self):
        requests = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
             "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
            {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"}]
        data = "".join(json.dumps(dict(r, jsonrpc="2.0")) + "\n" for r in requests)
        for enabled in [True, False]:
            code = f"import emailbox as m; m.account=lambda: ('a','b',{enabled}); m.serve()"
            p = subprocess.run([sys.executable, "-c", code], input=data, capture_output=True,
                               text=True, timeout=15, check=True)
            tools = json.loads(p.stdout.splitlines()[-1])["result"]["tools"]
            expected = {"read_email", "list_emails"}
            if enabled:
                expected.add("send_email")
            self.assertEqual({t["name"] for t in tools}, expected)


if __name__ == "__main__":
    unittest.main()
