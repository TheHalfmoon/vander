"""Disposable WSL SQLite worker, local Edge, synthetic task only. Run from repository root."""
import subprocess
import sys
import tempfile
import threading
from pathlib import Path


def host(assets=None):
    import select
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from control.__main__ import Server
    from control.service import Service
    from control.store import uid
    from control.policy import Limits
    from clients.vander import Client
    with tempfile.TemporaryDirectory() as tmp:
        if assets:
            from control.microvm import MicroVM
            service = MicroVM(Path(tmp)/"cell", uid(), mode="firecracker-dev", assets=assets, limits=Limits(seconds=8))
        else:
            service = Service(Path(tmp)/"cell", uid(), mode="linux-dev", limits=Limits(seconds=8))
        with Server(service) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                owner = Client(service.owner, url)
                key = owner.issue("demo", "demo-task")
                client = Client(key["token"], url)
                with client.sandbox(task="demo-task", budget_u=10000) as box:
                    if assets:
                        client.write(box, "data.json", "[21]")
                    print(url, key["token"], flush=True)
                    select.select([sys.stdin], [], [], 90)
                    if assets:
                        import time
                        from control.jobs import active
                        until = time.monotonic()+10
                        while time.monotonic()<until:
                            with service.tx() as db:
                                if not active(db, box):
                                    break
                            time.sleep(.1)
                assert client.usage(box)["held_u"] == 0
            finally:
                server.shutdown()
                thread.join()
                if assets:
                    service.close()


def check(url, token, vm=False):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url+"/") else r.abort())
        # Drop the first stream after one complete frame and a partial record.
        page.add_init_script("""
        const realFetch=window.fetch
        let dropped=false
        window.fetch=async (...args)=>{
          const response=await realFetch(...args)
          if(dropped||document.getElementById('livePanel').hidden||
             !args[0].endsWith('/events?after=0')||!response.ok) return response
          dropped=true
          const reader=response.body.pipeThrough(new TextDecoderStream()).getReader()
          let text=''
          while(!text.includes('\\n')){
            const chunk=await reader.read()
            if(chunk.done) throw new Error()
            text+=chunk.value
          }
          await reader.cancel()
          return new Response(text.split('\\n')[0]+'\\n\\ndata: {')
        }
        """)
        page.goto(url+"/#console")
        find = page.locator
        find("#key").fill(token)
        find("#connect button").click()
        find("#list button").click()
        # An older Linux server has no capability signal. Fail closed.
        def older_system(route):
            info = route.fetch().json()
            info.pop("live_terminal")
            route.fulfill(json=info)
        page.route("**/v1/system", older_system, times=1)
        find("#refresh").click()
        expect(find("#liveHint")).to_contain_text("Unavailable")
        expect(find("#launch")).to_be_disabled()
        if vm:
            expect(find("#command")).to_have_value("json-summary data.json")
        else:
            find("#command").fill("pwd")
        find("#run button").click()
        expect(find("#result")).to_have_text("Succeeded")
        find("#launch").click()
        with page.expect_request("**/events?after=1"):
            find("#reconnect").click()
        transcript = find("#transcript")
        expect(transcript).to_contain_text("tty ready" if vm else "choose")
        find("#rows").fill("37")
        find("#cols").fill("103")
        find("#resize").click()
        expect(transcript).to_contain_text("size 37x103")
        for name in ("sum", "count", "quit"):
            find("#"+name).click()
        expect(transcript).to_contain_text("exit 0")
        text = transcript.text_content()
        assert text.count("tty ready") == 1 and "\n21\n" in text and "\n3\n" in text and ("bye" if vm else "closed") in text
        find("#language").click()
        expect(find("html")).to_have_attribute("dir", "rtl")
        find("#launch").click()
        expect(transcript).to_contain_text("tty ready")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        find("#cancelLive").click()
        expect(transcript).to_contain_text("cancelled")
        expect(find("#liveState")).to_have_text("أُلغيت العملية")
        find("#launch").click()
        expect(transcript).to_contain_text("timeout 124", timeout=13000)
        expect(find("#liveState")).to_have_text("انتهت المهلة")
        # Represent a server-side expiry with a synthetic 410 response.
        page.route("**/events?after=0", lambda route: route.fulfill(
            status=410, json={"code": "GONE"}), times=1)
        find("#launch").click()
        expect(find("#liveState")).to_contain_text("انتهت صلاحية المخرجات")
        expect(find("#sum")).to_be_disabled()
        assert not page.evaluate("localStorage.length + sessionStorage.length")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--host"] and sys.platform == "linux" and not sys.stdout.isatty():
        host(*sys.argv[2:])
    elif sys.platform == "win32":
        assets = sys.argv[2:] if len(sys.argv)==3 and sys.argv[1]=="--vm" else []
        if sys.argv[1:] and not assets:
            raise SystemExit("Use --vm ABSOLUTE_LINUX_ASSET_DIR")
        command = ["wsl", "-d", "Ubuntu", "--exec", "python3", "-B", "web/check_terminal.py", "--host", *assets]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            try:
                check(*proc.stdout.readline().split(), vm=bool(assets))
            finally:
                proc.stdin.close()
                assert proc.wait(timeout=25) == 0
        print("Edge", "Firecracker" if assets else "linux-dev", "passed. Capability, command, replay, resize, sum, count, quit, Arabic cancel, timeout, 410 and release.")
    else:
        raise SystemExit("Requires Windows with WSL and Edge.")
