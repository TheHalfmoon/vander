"""Offline overview acceptance. --vm uses a real, fresh firecracker-dev server on loopback."""
import argparse
import json
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright


@contextmanager
def local():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from control.__main__ import Server
    from control.service import Service
    with tempfile.TemporaryDirectory() as tmp:
        owner = secrets.token_urlsafe(32)
        with Server(Service(Path(tmp) / 'db', owner)) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                yield server.server_port, owner
            finally:
                server.shutdown()
                thread.join()


def check(port, owner, live, screenshots):
    origin = f"http://127.0.0.1:{port}"
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel=os.environ.get("VANDER_BROWSER", "msedge"), headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        page.set_default_timeout(10000)
        find = page.locator

        def fit():
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

        def click(css):
            find(css).click()
            expect(find("#status")).to_have_text("تم", timeout=15000)

        def verify_result():
            click("#run button")
            expect(find("#output")).to_contain_text("exit 0")
            data = json.loads(find("#output").text_content().splitlines()[0])
            if data != dict(sum=60, count=3, min=12, max=30, sequence=1):
                raise AssertionError("unexpected guest result or sequence")
            expect(find("#measurements tr").first).to_be_visible()

        page.goto(origin + "/overview")
        for width in (1280, 820, 360, 320):
            page.set_viewport_size(dict(width=width, height=840))
            for lang in ("en", "ar"):
                if find("html").get_attribute("lang") != lang:
                    find("#lang").click()
                expect(find("html")).to_have_attribute("dir", "rtl" if lang == "ar" else "ltr")
                for i in range(3):
                    find("#modes button").nth(i).click()
                    expect(find("#filename")).to_have_text("data.json" if i == 2 else "hello.py")
                    fit()
                if screenshots and width in (1280, 360):
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=screenshots / f"{lang}-{width}.png")
        find("nav .cta").click()
        expect(find("#console")).to_be_visible()
        expect(find("html")).to_have_attribute("dir", "rtl")
        for direction in ('ltr', 'rtl'):
            find('#language').click()
            page.reload()
            expect(find('html')).to_have_attribute('dir', direction)
            expect(find('#console')).to_be_visible()
        if not live:
            def vm_mode(route):
                response = route.fetch()
                route.fulfill(response=response, json=dict(response.json(), mode="firecracker-dev"))
            page.route(origin + "/v1/system", vm_mode)
        find("#catalog summary").click()
        for name,fields in [('org', ['org']), ('project', ['project']), ('task', ['task','agent'])]:
            for field in fields:
                find("#"+field+"Name").fill("test-"+field)
            find("#owner").fill(owner)
            click("#register button")
            expect(find("#savedResource")).to_contain_text("test-"+name)
        expect(find("#task")).to_have_value("test-task")
        find("#owner").fill(owner)
        click("#issue button")
        expect(find("#vmguide")).to_be_visible()
        expect(find("#ttl")).to_have_value("45")
        click("#create button")
        expect(find("#path")).to_have_value("data.json")
        expect(find("#command")).to_have_value("json-summary data.json")
        expect(find("#examples button:visible")).to_have_count(2)
        expect(find("#fork")).to_be_hidden()
        fit()
        find("#contents").fill("[1000001]")
        find("#save button:first-of-type").click()
        expect(find("#status")).to_have_class("error")
        find("#contents").fill("[12,18,30]")
        click("#save button:first-of-type")
        if live:
            verify_result()
        click("#pause")
        if live:
            click("#fork")
            verify_result()
            click("#stop")
            click("#list button:has-text('PAUSED')")
        click("#resume")
        expect(find("#command")).to_have_value("last-result")
        if live:
            verify_result()
        page.set_viewport_size(dict(width=1280, height=840))
        fit()
        click("#stop")
        click("#receipt")
        expect(find("#invoice")).to_contain_text("net_u")
        find("#access > summary").click()
        find("#owner").fill(owner)
        click("#revoke button")
        assert not errors, errors
        browser.close()
    print("PASS bilingual overview and", "live VM commands" if live else "VM UI fixture only")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", action="store_true")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.vm:
        check(int(os.environ["VANDER_TEST_PORT"]), os.environ["VANDER_OWNER"], True, None)
    else:
        with local() as params:
            check(*params, False, args.screenshots)
