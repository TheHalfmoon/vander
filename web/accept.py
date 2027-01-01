"""Run against a new loopback test DB only. Requires Playwright and local Edge."""
import os
from playwright.sync_api import sync_playwright, expect

def main():
    owner = os.environ["VANDER_OWNER"]
    port = int(os.environ.get("VANDER_TEST_PORT", "8787"))
    origin = f"http://127.0.0.1:{port}"
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel=os.getenv("VANDER_BROWSER", "msedge"), headless=True)
        page = browser.new_page(viewport={"width":1280,"height":850})
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda dialog: dialog.accept())
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        find = page.locator

        def fit():
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

        def click(css):
            find(css).click()
            expect(find("#status")).to_have_text("تم" if os.getenv("VANDER_TEST_AR") else "Done", timeout=7000)

        page.goto(origin)
        expect(find("#home")).to_be_visible()
        fit()
        find("nav a[href='#docs']").click()
        page.set_viewport_size({"width":360, "height":800})
        find("#language").click()
        expect(find("html")).to_have_attribute("dir","rtl")
        fit()
        find("nav a[href='#console']").click()
        fit()
        if not os.getenv("VANDER_TEST_AR"):
            find("#language").click()
        find("#owner").fill("synthetic-invalid")
        find("#issue button").click()
        expect(find("#status")).to_have_class("error")
        # Commit requests at the server, then lose the acknowledgements.
        attempts = {}
        lost = {}
        def drop_first(route):
            request = route.request
            if request.method != "POST":
                return route.continue_()
            path = request.url.split("/")[-1]
            seen = attempts.setdefault(path, [])
            seen.append(request.headers["idempotency-key"])
            if len(seen) == 1:
                response = route.fetch()
                assert response.ok
                lost[path] = response.json()["id"]
                return route.abort()
            route.continue_()

        page.route(origin + "/v1/keys", drop_first)
        page.route(origin + "/v1/sandboxes", drop_first)
        find("#owner").fill(owner)
        with page.expect_response(lambda r: r.request.method == "DELETE" and "/v1/keys/" in r.url) as revoked:
            find("#issue button").click()
        assert revoked.value.status == 204 and revoked.value.url.endswith("/" + lost["keys"])
        expect(find("#status")).to_have_class("error")
        assert len(attempts["keys"]) == 2 and len(set(attempts["keys"])) == 1
        find("#owner").fill(owner)
        click("#issue button")
        assert not find("#owner").input_value()
        assert not page.evaluate("localStorage.length + sessionStorage.length")
        expect(find("#workspace")).to_be_visible()
        expect(find("#mode")).to_have_text("linux-dev" if os.getenv("VANDER_MEASURED") else "simulation")
        expect(find("#active")).to_contain_text("demo-task")
        expect(find("#permissions")).to_contain_text("fork")
        expect(find("#policy")).to_be_visible()
        with page.expect_response(origin + "/v1/alerts") as alerts:
            click("#refresh")
        items = alerts.value.json()["items"]
        expect(find("#alerts li")).to_have_count(len(items))
        if not items:
            expect(find("#alertnote")).not_to_be_empty()
        else:
            expect(find("#alerts li").first).to_contain_text(items[-1]["action"].split("-")[-1] + "%")
            expect(find("#alertnote")).to_be_empty()
        with page.expect_response(origin + "/v1/system") as system:
            click("#refresh")
        for name in ("workers", "slots", "seconds", "retention"):
            expect(find("#" + name)).to_contain_text(str(system.value.json()[name]))
        fit()
        expect(find("#estimate")).to_contain_text("$0.050000")
        click("#create button")
        assert len(attempts["sandboxes"]) == 2 and len(set(attempts["sandboxes"])) == 1
        expect(find("#list button")).to_have_count(1)
        expect(find("#receipt")).to_be_disabled()
        expect(find("#box")).to_contain_text("READY")
        fit()
        click("#save button:first-of-type")
        expect(find("#tree")).to_contain_text("hello.py · 11 B")
        find("#new").click()
        expect(find("#contents")).to_have_value("")
        click("#tree button")
        expect(find("#contents")).to_have_value("print('ok')")
        find("#contents").fill("new")
        click("#load")
        expect(find("#contents")).to_have_value("print('ok')")
        click("#run button")
        expect(find("#output")).to_contain_text("hello")
        if os.getenv("VANDER_MEASURED"):
            expect(find("#mode")).to_have_text("linux-dev")
            expect(find("#samples")).to_be_visible()
        else:
            expect(find("#cpu")).to_have_text("0.5 s")
        find("#examples button").get_by_text("python hello.py").click()
        expect(find("#command")).to_have_value("python hello.py")
        click("#run button")
        expect(find("#output")).to_contain_text("exit 0")
        expect(find("#output")).to_contain_text("ok")
        expect(find("#cost")).to_have_text(find("#spent").inner_text())
        fit()
        click("#pause")
        expect(find("#box")).to_contain_text("PAUSED")
        click("#resume")
        original = find("#box").inner_text()
        click("#fork")
        assert find("#box").inner_text() != original
        expect(find("#list button")).to_have_count(2)
        expect(find("#tree")).to_contain_text("hello.py")
        click("#tree button")
        expect(find("#contents")).to_have_value("print('ok')")
        click("#stop")
        click("#list button:has-text('READY')")
        expect(find("#box")).to_have_text(original)
        click("#stop")
        expect(find("#box")).to_contain_text("TERMINATED")
        click("#receipt")
        expect(find("#invoice")).to_contain_text("net_u")
        expect(find("#net")).to_contain_text(find("#spent").inner_text())
        expect(find("#periods tr")).to_have_count(2)
        with page.expect_download() as download:
            find("#download").click()
        assert download.value.suggested_filename == "vander-receipt.json"
        fit()
        find("#language").click()
        expect(find("#controls")).to_be_enabled()
        fit()
        find("#language").click()
        expect(find("#controls")).to_be_enabled()
        find("#access > summary").click()
        find("#owner").fill(owner)
        click("#revoke button")
        expect(find("#workspace")).to_be_hidden()
        find("#preset").select_option("observer")
        find("#owner").fill(owner)
        click("#issue button")
        expect(find("#permissions")).to_have_text("read")
        expect(find("#newbox")).to_be_hidden()
        page.set_viewport_size({"width":1280,"height":850})
        fit()
        page.set_viewport_size({"width":320,"height":780})
        click("#list button:first-child")
        expect(find("#fork")).to_be_hidden()
        expect(find("#stop")).to_be_hidden()
        fit()
        find("#access > summary").click()
        find("#owner").fill(owner)
        click("#revoke button")
        expect(find("#workspace")).to_be_hidden()
        assert not errors, errors
        browser.close()
    print("PASS console · RTL, permissions, limits, alerts, auth, files, command, pause/resume, terminate, receipt and revoke")

if __name__=="__main__":
    main()
