"""Resend HTTPS transport. No redirect or certificate bypass."""

import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://api.resend.com/emails"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def opener():
    ctx = ssl.create_default_context()
    system = Path("/etc/ssl/cert.pem")
    if sys.platform == "darwin" and system.is_file():
        ctx.load_verify_locations(cafile=str(system))
    return urllib.request.build_opener(
        NoRedirect(), urllib.request.HTTPSHandler(context=ctx)
    )


def probe():
    req = urllib.request.Request(
        BASE, method="HEAD", headers={"User-Agent": "visitly-marketing/3.0"}
    )
    try:
        with opener().open(req, timeout=8) as response:
            code = response.status
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
    return dict(
        tls_verified=True, http_status=code, credentials_tested=False, mail_sent=False
    )
