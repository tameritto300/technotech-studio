"""توليد refresh_token ليوتيوب (مرة واحدة).

    python3 tools/get_youtube_token.py --client-id XXX --client-secret YYY

بيفتح لينك موافقة على حساب القناة، وبعد الموافقة بيرجع لك refresh_token.
"""
from __future__ import annotations

import argparse
import http.server
import socketserver
import threading
import urllib.parse

import requests

SCOPE = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
REDIRECT = "http://localhost:8080/"


class Catcher(http.server.BaseHTTPRequestHandler):
    code: str | None = None

    def do_GET(self):  # noqa: N802
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        Catcher.code = (qs.get("code") or [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("<h2 dir='rtl'>تم ✓ اقفل الصفحة وارجع للطرفية</h2>".encode())

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-id", required=True)
    ap.add_argument("--client-secret", required=True)
    args = ap.parse_args()

    auth_url = ("https://accounts.google.com/o/oauth2/v2/auth?"
                + urllib.parse.urlencode({
                    "client_id": args.client_id, "redirect_uri": REDIRECT, "response_type": "code",
                    "scope": SCOPE, "access_type": "offline", "prompt": "consent"}))
    print("\n1) افتح اللينك ده على حساب القناة:\n\n" + auth_url + "\n")
    print("2) مستني الموافقة على http://localhost:8080 ...")

    srv = socketserver.TCPServer(("localhost", 8080), Catcher)
    t = threading.Thread(target=srv.handle_request, daemon=True)
    t.start()
    t.join(timeout=300)
    srv.server_close()

    if not Catcher.code:
        raise SystemExit("مفيش كود وصل — جرّب تاني.")

    r = requests.post("https://oauth2.googleapis.com/token", data={
        "code": Catcher.code, "client_id": args.client_id, "client_secret": args.client_secret,
        "redirect_uri": REDIRECT, "grant_type": "authorization_code"}, timeout=30)
    r.raise_for_status()
    data = r.json()
    print("\nrefresh_token:\n" + data.get("refresh_token", "(مفيش — جرّب تاني بـ prompt=consent)"))
    print("\nحطه في الإعدادات جوه التطبيق.")


if __name__ == "__main__":
    main()
