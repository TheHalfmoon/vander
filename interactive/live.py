"""Single-user local Edge viewer for a fixed offline form."""
import os
import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .session import Session


FORM = """<!doctype html><style>
body{background:#eaf4ef;color:#133f34;font:20px system-ui;padding:28px}
b{font-size:14px;letter-spacing:2px}input{display:block;margin-top:10px;border:1px solid #287961;
font:32px monospace;padding:12px;width:90%;border-radius:8px}
</style><b>VANDER / OFFLINE WORKSPACE</b><p><label>Release version
<input value="v1" maxlength=20></label></p>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(2)

    def reply(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        if self.path == "/join" and status == 200:
            self.send_header("X-Session-Scopes", " ".join(sorted(self.server.gate.consent)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; "
                         "script-src 'self'; style-src 'unsafe-inline'; img-src blob:; connect-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get_all("Host") == [self.server.address]

    def do_GET(self):
        if not self.local():
            return self.reply(403)
        if self.path not in ("/", "/viewer.js"):
            return self.reply(404)
        html = self.path == "/"
        body = Path(__file__).with_name("viewer.html" if html else "viewer.js").read_bytes()
        if html and getattr(self.server, "desktop", False):
            body = body.replace(b"Local browser session", b"Private Linux desktop")
        if html and self.server.gate.archive:
            seconds = min(60, self.server.gate.archive.retention)
            button = (f'<button id="persist">Allow screenshots and encrypted recording '
                      f'for up to {seconds}s, including owner recovery</button>')
            body = body.replace(b"<!-- archive -->", button.encode())
        self.reply(200, body, "text/html; charset=utf-8" if html else "application/javascript")

    def do_POST(self):
        if not self.local() or self.headers.get_all("Origin") != ["http://" + self.server.address]:
            return self.reply(403)
        auth = self.headers.get("Authorization", "")
        if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{32,128}", auth):
            return self.reply(403)
        token = auth[7:]
        gate = self.server.gate
        args = ("lab", "viewer", token)
        try:
            if self.path in ("/invite", "/control", "/review", "/persist", "/revoke", "/audit"):
                if not secrets.compare_digest(self.server.owner, token):
                    raise PermissionError()
                if self.path == "/revoke":
                    gate.revoke("lab", "owner")
                    return self.reply(204)
                if self.path == "/audit":
                    report = gate.report("lab", "owner")
                    if hasattr(self.server, "metrics"):
                        report["desktop"] = dict(self.server.metrics)
                    return self.reply(200, json.dumps(report).encode(), "application/json")
                scopes = {"/control": ["input"], "/review": ["capture", "record"], "/invite": [],
                          "/persist": ["capture", "record", "persist"]}[self.path]
                grant = gate.invite("lab", "owner", "viewer", scopes=scopes)
                return self.reply(200, grant.encode())
            if self.path == "/join":
                return self.reply(200, gate.exchange(*args).encode())
            if self.path in ("/record", "/pause"):
                gate.set_recording(*args, self.path == "/record")
                return self.reply(204)
            if self.path == "/playback":
                frames = gate.playback(*args)
                if not frames:
                    return self.reply(204)
                return self.reply(200, frames[-1], "image/png")
            if self.path in ("/frame", "/capture"):
                png = gate.frame(*args, self.server.page.screenshot, screenshot=self.path == "/capture")
                return self.reply(200, png, "image/png")
            if self.path == "/input":
                version = self.headers.get("X-Version", "")
                if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,20}", version):
                    return self.reply(400)
                field = self.server.page.get_by_label("Release version")
                gate.input(*args, lambda: field.fill(version))
                return self.reply(204)
            self.reply(404)
        except PermissionError:
            self.reply(403)


def serve(owner, ready=print, stop=None, *, archive=None):
    from playwright.sync_api import sync_playwright
    if archive and archive.identity != ("lab", "owner", "browser"):
        raise PermissionError("wrong recording source")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", owner):
        raise ValueError("Set VANDER_SESSION_OWNER to a fresh URL-safe random secret")
    with sync_playwright() as engine, HTTPServer(("127.0.0.1", 0), Handler) as server:
        browser = engine.chromium.launch(channel="msedge", headless=True, chromium_sandbox=True,
                                         args=["--disable-background-networking"])
        server.gate = Session("lab", "owner", archive=archive)
        try:
            context = browser.new_context(offline=True, accept_downloads=False,
                                          java_script_enabled=False, service_workers="block",
                                          viewport={"width": 580, "height": 230})
            context.route("**/*", lambda route: route.abort())
            server.page = context.new_page()
            server.page.set_default_timeout(2000)
            server.page.set_content(FORM)
            server.owner = owner
            server.address = "127.0.0.1:" + str(server.server_port)
            server.timeout = .2
            with server.gate.watch_expiry():
                ready("http://" + server.address)
                while stop is None or not stop.is_set():
                    server.handle_request()
        finally:
            server.gate.revoke("lab", "owner", close=True)
            browser.close()


if __name__ == "__main__":
    try:
        serve(os.environ.pop("VANDER_SESSION_OWNER", ""))
    except KeyboardInterrupt:
        pass
