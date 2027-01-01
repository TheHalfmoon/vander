"""Executed only by sdk_check inside an empty network and private filesystem."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys

ORIGIN = "https://fixture.invalid"
ID = "fixture-box"
KEY = "synthetic-only"


def prohibit_connections(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.bind", "socket.sendto"):
        raise PermissionError("External transport disabled")


def exchange(profile, call):
    print(json.dumps([profile, call]), flush=True)
    return json.loads(sys.stdin.readline())


def chunk():
    status, content = json.loads(sys.stdin.readline())
    assert status == 200
    return content.encode()


def packet(obj, flags=0):
    data = json.dumps(obj).encode()
    return bytes([flags])+len(data).to_bytes(4,"big")+data


def unpack(data):
    assert data[0] == 0 and int.from_bytes(data[1:5],"big") == len(data)-5
    return json.loads(data[5:])


def envd_wire(client, box):
    # HTTPX through the generated E2B client's isolated transport. Connect JSON
    # here is a wire fixture, not the high-level protobuf SDK.
    sys.path.append("/packages/e2b-2.68.1-py3-none-any.whl/e2b")
    from io_utils import iter_io_chunks
    http = client.get_httpx_client()
    headers = {"E2B-Sandbox-Id": box}
    uploaded = http.post("/files", params={"path":"data.json"},
                         content=iter_io_chunks(io.BytesIO(b"[-3, 4, 7]")),
                         headers={**headers,"Content-Type":"application/octet-stream"})
    assert uploaded.json()[0]["path"] == "data.json"
    assert http.get("/files", params={"path":"data.json"}, headers=headers).content == b"[-3, 4, 7]"
    for command, arg in (("json-summary","data.json"),("pty-demo","live")):
        frame = packet(dict(process=dict(cmd=command,args=[arg])))
        with http.stream("POST","/process.Process/Start",content=frame,
                         headers={**headers,"Content-Type":"application/connect+json",
                                  "Connect-Protocol-Version":"1"}) as response:
            records = response.iter_raw()
            pid = unpack(next(records))["event"]["start"]["pid"]
            def read():
                return base64.b64decode(unpack(next(records))["event"]["data"]["stdout"])
            if command == "json-summary":
                assert json.loads(read())["sum"] == 8
                assert unpack(next(records))["event"]["end"]["exitCode"] == 0
            else:
                assert read() == b"tty ready\n" and read() == b"21\n"
                sent = http.post("/process.Process/SendSignal",headers=headers,
                                 json=dict(process=dict(pid=pid),signal="SIGNAL_SIGKILL"))
                assert sent.status_code == 200
                assert unpack(next(records))["event"]["end"]["status"] == "cancelled"
            assert list(records) == [packet({},2)]


def e2b_capture(live=False, wire=False):
    import httpx
    # Load only E2B's generated client subpackage. Skip its top-level orchestration imports.
    from client import AuthenticatedClient
    from client.api.sandboxes import (post_v2_sandboxes, delete_sandboxes_sandbox_id,
                                      post_sandboxes_sandbox_id_pause)
    from client.models import NewSandboxV2, SandboxPauseRequest

    calls = []
    denied = False
    def intercept(request):
        assert request.url.host == "fixture.invalid"
        assert request.headers["X-API-Key"] == KEY
        if wire and request.url.path in ("/files","/process.Process/Start","/process.Process/SendSignal"):
            assert request.headers["E2B-Sandbox-Id"] == box
            body = None
            if request.url.path == "/process.Process/Start":
                body = unpack(request.content)
            elif request.content:
                body = request.content.decode() if request.url.path == "/files" else json.loads(request.content)
            status, data = exchange("e2b",[request.method,request.url.raw_path.decode(),body])
            if request.url.path == "/process.Process/Start":
                def records():
                    yield packet(dict(event=dict(start=dict(pid=data["pid"]))))
                    for _ in range(data["chunks"]):
                        yield packet(dict(event=dict(data=dict(stdout=base64.b64encode(chunk()).decode()))))
                    yield packet(dict(event=dict(end=json.loads(chunk()))))
                    yield packet({},2)
                return httpx.Response(status, content=records())
            if request.method == "GET":
                return httpx.Response(status,content=data.encode())
            return httpx.Response(status,json=data)
        calls.append([request.method, request.url.raw_path.decode(),
                      json.loads(request.content) if request.content else None])
        if live:
            status, data = exchange("e2b", calls[-1])
            return httpx.Response(status, json=data)
        if denied:
            return httpx.Response(401, json={"code":401, "message":"denied"})
        if request.url.path == "/v2/sandboxes":
            return httpx.Response(201, json=dict(templateID="python-v1", sandboxID=ID,
                                                 clientID="synthetic", envdVersion="0.0.0"))
        return httpx.Response(204)

    with AuthenticatedClient(base_url=ORIGIN, token=KEY, auth_header_name="X-API-Key", prefix="",
                             httpx_args=dict(transport=httpx.MockTransport(intercept), trust_env=False)) as client:
        def create():
            return post_v2_sandboxes.sync_detailed(client=client, body=NewSandboxV2(
                template_id="python-v1", timeout=600, allow_internet_access=False))
        sandbox = create().parsed
        if live:
            from client.api.sandboxes import (post_sandboxes_sandbox_id_resume,
                                               post_sandboxes_sandbox_id_fork)
            from client.models import ResumedSandbox, SandboxForkRequest
            box = sandbox.sandbox_id
            assert create().parsed.sandbox_id == box
            if wire:
                envd_wire(client,box)
            pause = post_sandboxes_sandbox_id_pause.sync_detailed(
                box, client=client, body=SandboxPauseRequest(memory=False))
            assert pause.status_code == 204
            resumed = post_sandboxes_sandbox_id_resume.sync_detailed(
                box, client=client, body=ResumedSandbox(memory=False, timeout=600))
            assert resumed.parsed.sandbox_id == box
            forks = post_sandboxes_sandbox_id_fork.sync_detailed(
                box, client=client, body=SandboxForkRequest(timeout=600, count=1))
            child = forks.parsed[0].sandbox.sandbox_id
            assert box != child
            for target in (child, box):
                assert delete_sandboxes_sandbox_id.sync_detailed(target, client=client).status_code == 204
            error = create()
            assert error.status_code == 401 and error.parsed.message == "AUTH"
            return
        assert sandbox.sandbox_id == ID
        assert delete_sandboxes_sandbox_id.sync_detailed(sandbox.sandbox_id, client=client).status_code == 204
        assert post_sandboxes_sandbox_id_pause.sync_detailed(
            "unsupported", client=client, body=SandboxPauseRequest()).status_code == 204
        denied = True
        error = create()
        assert error.status_code == 401 and error.parsed.message == "denied"
    return dict(lifecycle=calls[:2], unsupported=calls[2], denied=calls[3])


class LogReader(io.RawIOBase):
    def readable(self):
        return True

    def read(self, size=-1):
        data = chunk()
        assert size < 0 or len(data) <= size
        return data


def toolbox_wire(api, box):
    from daytona_api_client import (ToolboxApi, ExecuteRequest, CreateSessionRequest,
                                    SessionExecuteRequest)
    toolbox = ToolboxApi(api)
    payload = b"[-3, 4, 7]"
    toolbox.upload_file_deprecated(box,"data.json",file=("data.json",payload))
    assert toolbox.download_file_deprecated(box,"data.json") == payload
    result = toolbox.execute_command_deprecated(box, ExecuteRequest(command="json-summary data.json"))
    assert result.exit_code == 0 and json.loads(result.result)["sum"] == 8
    toolbox.create_session_deprecated(box,CreateSessionRequest(session_id="demo"))
    job = toolbox.execute_session_command_deprecated(
        box,"demo",SessionExecuteRequest(command="pty-demo live",run_async=True))
    assert job.cmd_id
    response = toolbox.get_session_command_logs_deprecated_without_preload_content(
        box,"demo",job.cmd_id,follow=True)
    assert response.read(10) == b"tty ready\n"
    assert response.read(3) == b"21\n"
    toolbox.delete_session_deprecated(box,"demo")
    assert response.read(1) == b""
    response.close()


def daytona_capture(live=False, wire=False):
    from daytona_api_client import Configuration, ApiClient, SandboxApi, CreateSandbox
    from daytona_api_client.exceptions import UnauthorizedException
    from urllib3 import HTTPResponse

    calls = []
    denied = False
    def intercept(method, url, *, headers, body=None, **kwargs):
        assert url.startswith(ORIGIN + "/")
        assert headers["Authorization"] == "Bearer " + KEY
        if wire and url.startswith(ORIGIN+"/toolbox/"):
            payload = json.loads(body) if body is not None else None
            if kwargs.get("fields"):
                assert kwargs["encode_multipart"] is True
                [(field,(filename,content,_))] = kwargs["fields"]
                assert field == "file" and filename == "data.json"
                payload = content.decode()
            status, data = exchange("daytona",[method,url[len(ORIGIN):],payload])
            if "/logs?" in url:
                return HTTPResponse(status=status,body=LogReader(),preload_content=False)
            if "/download?" in url:
                return HTTPResponse(status=status,headers={"Content-Type":"application/octet-stream"},
                                    body=data.encode())
            return HTTPResponse(status=status,headers={"Content-Type":"application/json"},
                                body=json.dumps(data).encode())
        calls.append([method, url[len(ORIGIN):], json.loads(body) if body is not None else None])
        if live:
            status, data = exchange("daytona", calls[-1])
            return HTTPResponse(status=status, headers={"Content-Type":"application/json"},
                                body=json.dumps(data).encode())
        result = dict(id="unsupported" if url.endswith("/stop") else ID, organizationId="demo", name=ID, user="fixture", env={}, labels={},
                      public=False, networkBlockAll=True, target="offline", cpu=1, gpu=0, memory=1,
                      disk=1, toolboxProxyUrl=ORIGIN)
        return HTTPResponse(status=401 if denied else 200, headers={"Content-Type":"application/json"},
                            body=json.dumps({"message":"denied"} if denied else result).encode())

    api = ApiClient(Configuration(host=ORIGIN, access_token=KEY))
    api.rest_client.pool_manager.request = intercept
    client = SandboxApi(api)
    def create():
        return client.create_sandbox(CreateSandbox(snapshot="python-v1", public=False, network_block_all=True))
    sandbox = create()
    if live:
        assert create().id == sandbox.id
        if wire:
            toolbox_wire(api,sandbox.id)
            assert client.stop_sandbox(sandbox.id).id == sandbox.id
            assert client.start_sandbox(sandbox.id).id == sandbox.id
        assert client.delete_sandbox(sandbox.id).id == sandbox.id
        try:
            create()
        except UnauthorizedException as exc:
            assert exc.status == 401
            return
        raise AssertionError("Expected typed authorization error")
    assert sandbox.id == ID
    assert client.delete_sandbox(sandbox.id).id == ID
    assert client.stop_sandbox("unsupported").id == "unsupported"
    denied = True
    try:
        create()
    except UnauthorizedException as exc:
        assert exc.status == 401
    else:
        raise AssertionError("Expected typed authorization error")
    return dict(lifecycle=calls[:2], unsupported=calls[2], denied=calls[3])


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.isolated or not sys.flags.no_site
            or str(os.stat("/proc/self/ns/net").st_ino) == sys.argv[1]):
        raise RuntimeError("Run with migration.sdk_check")
    for package in sorted(Path("/packages").glob("*.deb")):
        subprocess.run(["/usr/bin/dpkg-deb", "--extract", str(package), "/tmp/deps"], check=True)
    sys.path.extend(["/tmp/deps/usr/lib/python3/dist-packages",
                     "/packages/e2b-2.68.1-py3-none-any.whl/e2b/api",
                     "/packages/daytona_api_client-0.190.0-py3-none-any.whl"])
    sys.addaudithook(prohibit_connections)
    if sys.argv[2:] in (["--live"], ["--guest-wire"]):
        wire = sys.argv[2] == "--guest-wire"
        e2b_capture(True,wire)
        daytona_capture(True,wire)
        sys.exit(0)
    print(json.dumps({"e2b-python@2.68.1":e2b_capture(), "daytona-api@v0.190.0":daytona_capture()}))
