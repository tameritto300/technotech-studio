"""سائق كروم بسيط عبر CDP (websocket-client) — نافيجيت، كليك، سكرين شوت."""
import base64
import json
import subprocess
import time
import urllib.request

from websocket import create_connection


class Chrome:
    def __init__(self, port=9333, width=390, height=844, profile="/tmp/cdpprof_fresh"):
        self.proc = subprocess.Popen(
            ["google-chrome", "--headless=new", "--disable-gpu", "--no-sandbox",
             "--hide-scrollbars", f"--window-size={width},{height}",
             f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
             "--autoplay-policy=no-user-gesture-required", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws = None
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list"))
                pages = [t for t in tabs if t.get("type") == "page"]
                if pages:
                    ws = pages[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            time.sleep(0.25)
        if not ws:
            raise RuntimeError("مقدرتش أفتح تاب كروم")
        self.ws = create_connection(ws, timeout=40)
        self.n = 0
        self.cmd("Page.enable")
        self.cmd("Runtime.enable")
        self.cmd("Emulation.setDeviceMetricsOverride", width=width, height=height,
                 deviceScaleFactor=1, mobile=True)
        self.cmd("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)

    def cmd(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                return msg

    def goto(self, url, wait=2.5):
        self.cmd("Page.navigate", url=url)
        time.sleep(wait)

    def js(self, expr):
        r = self.cmd("Runtime.evaluate", expression=expr, awaitPromise=True,
                     returnByValue=True, userGesture=True)
        res = r.get("result", {})
        if res.get("exceptionDetails"):
            return {"error": res["exceptionDetails"].get("text"),
                    "detail": (res["exceptionDetails"].get("exception") or {}).get("description")}
        return res.get("result", {}).get("value")

    def click(self, selector):
        return self.js(
            "(() => { const e = document.querySelector(%s); if(!e) return 'missing';"
            " e.scrollIntoView({block:'center'}); e.click(); return 'clicked'; })()"
            % json.dumps(selector))

    def shot(self, path, height=None):
        params = {"format": "png", "captureBeyondViewport": bool(height)}
        if height:
            params["clip"] = {"x": 0, "y": 0, "width": 390, "height": height, "scale": 1}
        r = self.cmd("Page.captureScreenshot", **params)
        open(path, "wb").write(base64.b64decode(r["result"]["data"]))
        return path

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass
        self.proc.terminate()
