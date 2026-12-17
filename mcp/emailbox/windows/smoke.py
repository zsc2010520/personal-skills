"""Exercise the installed Windows runtime on an ephemeral runner only."""
import json
import os
import subprocess
import sys
import tkinter
import tomllib
from pathlib import Path
from unittest.mock import patch

import emailbox
import emailbox_settings as settings

assert os.environ["GITHUB_ACTIONS"] == "true" and os.environ["CODEX_HOME"]
assert Path(emailbox.__file__).is_relative_to(Path(sys.executable).parent)
assert settings.CONFIG.parent == Path(os.environ["CODEX_HOME"])
assert not settings.CONFIG.exists()
with patch.object(tkinter.Tk, "mainloop", lambda self: self.destroy()):
    settings.main()
assert emailbox.vault().persist == 2
assert emailbox.vault().get_password(emailbox.SERVICE, "default") is None
with patch.object(emailbox, "inbox"), patch.object(emailbox, "smtp"):
    settings.bind("test@example.org", "FAKE", True, True)
assert emailbox.account() == ["test@example.org", "FAKE", True, True]
config = tomllib.loads(settings.CONFIG.read_text(encoding="utf-8"))["mcp_servers"]["emailbox"]
requests = [
    {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
     "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
    {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"}]
data = "".join(json.dumps(dict(r, jsonrpc="2.0")) + "\n" for r in requests)
p = subprocess.run([config["command"], *config["args"]], input=data, capture_output=True,
                   text=True, encoding="utf-8", timeout=45)
assert p.returncode == 0, p.stderr
tools = json.loads(p.stdout.splitlines()[-1])["result"]["tools"]
assert {t["name"] for t in tools} == {
    "read_email", "list_emails", "prepare_send", "prepare_delete", "confirm_action"}
print("GUI, credential roundtrip, config, MCP handshake and EOF passed")
