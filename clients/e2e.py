"""Run only against a disposable lab service with seeded demo-task."""
import os
import uuid
from vander import APIError, Client


def main():
    admin = Client(os.environ["VANDER_OWNER"])
    key = admin.issue("demo", "demo-task")
    try:
        c = Client(key["token"])
        assert c.system()["task"] == "demo-task"
        idem = uuid.uuid4().hex
        with c.sandbox(task="demo-task", budget_u=50000, key=idem) as box:
            replay = c.create("demo-task", 50000, key=idem)
            assert replay["resource"] == box
            c.write(box, "hello.py", "print('ok')")
            assert c.read(box, "hello.py") == "print('ok')"
            assert c.tree(box)["files"] == [{"path": "hello.py", "bytes": 11}]
            assert c.samples(box)["items"] == []
            install = list(c.run(box, ["pip", "install", "--no-index", "--find-links=/wheels", "idna==3.10"]))
            assert install[-1]["exit_code"] == 0
            op = c.start(box, ["python", "hello.py"])
            events = list(c.events(op["id"]))
            assert list(c.events(op["id"], after=1)) == events[1:]
            try:
                c.cancel(op["id"])
            except APIError as e:
                assert e.status == 409 and e.code == "ALREADY_COMPLETE"
            else:
                raise AssertionError("Cancelled a completed command")
            assert events[-1]["exit_code"] == 0
            assert "".join(e["data"] for e in events if e["channel"] == "stdout").strip() == "ok"
            assert not c.usage(box)["final"]
            c.pause(box)
            assert c.inspect(box)["state"] == "PAUSED"
            c.resume(box)
            assert c.read(box, "hello.py") == "print('ok')"
        final = c.usage(box)
        assert final["final"] and not final["held_u"]
        receipt = c.receipt("demo-task")
        lines = [a["periods"] for a in receipt["attempts"] if a["sandbox"] == box]
        assert len(lines) == 1 and sum(x["gross_u"] for x in lines[0]) == final["spent_u"]
    finally:
        admin.revoke(key["id"])
    try:
        c.inspect(box)
    except APIError as e:
        assert e.status in (401, 403)
    else:
        raise AssertionError("Revocation ineffective")
    print("Python lab E2E passed")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    main()
