"""Optional browser acceptance. Only a fixed offline synthetic page is rendered."""
from playwright.sync_api import sync_playwright

from interactive.session import Session


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True, chromium_sandbox=True,
                                    args=["--disable-background-networking"])
        try:
            context = browser.new_context(offline=True, accept_downloads=False,
                                          service_workers="block", java_script_enabled=False,
                                          viewport={"width": 480, "height": 240})
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_default_timeout(3000)
            page.set_content("<label>Version <input maxlength=8></label>")
            gate = Session("lab", "owner")
            token = gate.invite("lab", "owner", "viewer", scopes=["input","capture","record"])
            args = ("lab","viewer",gate.exchange("lab","viewer",token))
            field = page.get_by_label("Version")
            gate.input(*args, lambda: field.fill("v1"))
            if field.input_value() != "v1":
                raise RuntimeError("input failure")
            gate.set_recording(*args, True)
            picture = gate.frame(*args, page.screenshot, screenshot=True)
            if not picture or gate.playback(*args) != (picture,):
                raise RuntimeError("frame mismatch")
            gate.revoke("lab", "owner", close=True)
            for operation in [lambda: gate.frame(*args,page.screenshot),
                              lambda: gate.input(*args,lambda:field.fill("v2")),
                              lambda: gate.playback(*args)]:
                try:
                    operation()
                except PermissionError:
                    continue
                raise RuntimeError("revocation failed")
            if field.input_value() != "v1":
                raise RuntimeError("post-revocation interaction")
            print("PASS offline browser input, PNG capture, playback and revocation")
        finally:
            browser.close()


if __name__ == "__main__":
    run()
