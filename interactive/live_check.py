"""Local acceptance test with independent owner and viewer pages."""
import queue
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor

from playwright.sync_api import expect, sync_playwright
from .live import serve


def check(origin, secret):
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="msedge", chromium_sandbox=True,
                                         args=["--disable-background-networking"])
        try:
            owner, viewer = browser.new_page(), browser.new_page()
            for page in (owner, viewer):
                page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/")
                           else r.abort())
                page.set_default_timeout(6000)
                page.goto(origin)
            owner.click("summary")

            def authorize(action):
                owner.fill("#owner", secret)
                with owner.expect_response(origin + "/" + action):
                    owner.click("#" + action)
                expect(owner.locator("#owner")).to_have_value("")

            def join(action):
                authorize(action)
                ticket = owner.inner_text("#grant")
                viewer.fill("#ticket", ticket)
                viewer.click("#join")
                expect(viewer.locator("#frame")).to_be_visible()
                return ticket

            def edit(expected):
                viewer.fill("#version", "v2")
                viewer.click("#send")
                expect(viewer.locator("#status")).to_have_text(expected)

            ticket = join("invite")
            edit("Edit denied")
            for path, key, source in [("join", ticket, origin), ("frame", secret, origin),
                                      ("revoke", secret, "http://invalid.test")]:
                response = owner.request.post(origin + "/" + path, headers={
                    "Authorization": "Bearer " + key, "Origin": source})
                if response.status != 403:
                    raise RuntimeError("Expected denial")
            authorize("revoke")
            expect(viewer.locator("#frame")).to_be_hidden()
            join("control")
            with viewer.expect_response(origin + "/frame") as before:
                pass
            edit("Version updated")
            with viewer.expect_response(origin + "/frame") as after:
                pass
            if before.value.body() == after.value.body():
                raise RuntimeError("No visible change")
            authorize("revoke")
            expect(viewer.locator("#frame")).to_be_hidden()
            expect(viewer.locator("#send")).to_be_disabled()
            join("review")
            viewer.click("#record")
            expect(viewer.locator("#status")).to_have_text("Recording")
            viewer.click("#capture")
            expect(viewer.locator("#still")).to_be_visible()
            viewer.click("#pause")
            expect(viewer.locator("#status")).to_have_text("Recording paused")
            viewer.click("#playback")
            expect(viewer.locator("#status")).to_have_text("Recorded frame")
            authorize("audit")
            expect(owner.locator("#report")).to_contain_text("capture")
            authorize("revoke")
            expect(viewer.locator("#still")).to_be_hidden()
            authorize("audit")
            expect(owner.locator("#report")).to_contain_text("0 stored")
            print("PASS consented screenshot, recording, playback, owner report and purge")
            print("PASS Edge live frames, view only, replay denial, origin, input and revoke")
        finally:
            browser.close()


if __name__ == "__main__":
    ready = queue.Queue()
    stop = threading.Event()
    secret = secrets.token_urlsafe(32)
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(serve, secret, ready.put, stop)
        try:
            check(ready.get(timeout=15), secret)
        finally:
            stop.set()
            job.result(timeout=10)
