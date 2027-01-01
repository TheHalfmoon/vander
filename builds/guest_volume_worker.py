"""Fixed guest-only file tree transformer. Never interpret a volume file as code."""
import os
import re
import sys


def require(ok):
    if not ok:
        raise ValueError("invalid guest volume")


def check(name):
    require(re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,39}(/[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,39}){0,3}", name))


def main():
    require(os.getpid() == 1 and os.getuid() == 65534 and os.getcwd() == "/data")
    records = [r.split() for r in open("/proc/self/mounts") if r.split()[1] == "/data"]
    require(len(records) == 1 and records[0][2] == "tmpfs" and
            {"noexec","nodev","nosuid"} <= set(records[0][3].split(",")))
    require(os.stat("..").st_dev != os.stat(".").st_dev and not os.listdir("."))
    sys.path.insert(0, "/app")
    import score
    stream = sys.stdin.buffer

    def line():
        data = stream.readline(256)
        require(data.endswith(b"\n"))
        return data[:-1].decode("ascii")

    nonce, action = line().split()
    require(re.fullmatch("[0-9a-f]{32}",nonce) and action in ("sync","report"))
    for phase in range(2):
        count = int(line())
        require(0 <= count <= 32)
        for _ in range(count):
            name, size = line().split()
            check(name)
            size = int(size)
            if size == -1:
                require(phase == 1)
                os.unlink(name)
            else:
                require(0 <= size <= 32768)
                payload = stream.read(size)
                require(len(payload) == size)
                os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
                with open(name, "wb" if phase else "xb") as out:
                    out.write(payload)
    if action == "report":
        total = 0
        with open("orders/input.csv","rb") as orders:
            require(orders.readline() == b"sku,quantity\n")
            for line in orders:
                require(re.fullmatch(rb"[A-Z]{1,8},[0-9]{1,6}\n", line))
                total += int(line.split(b",")[1])
        os.makedirs("reports", exist_ok=True)
        with open("reports/order.json", "wb") as report:
            report.write(('{"quantity":%d,"score":%d}\n' % (total,score.score(total))).encode())

    out = sys.stdout.buffer
    out.write((nonce+"\n").encode())
    for folder, dirs, files in os.walk("."):
        for name in files:
            path = os.path.relpath(os.path.join(folder, name))
            check(path)
            require(not os.path.islink(path) and os.path.isfile(path))
            with open(path,"rb") as f:
                data = f.read(32769)
            require(len(data) <= 32768)
            out.write(("%s %d\n" % (path,len(data))).encode()+data)
    out.write(b"END\n")
    out.flush()
    # Wait for the controller to terminate this disposable VM.
    stream.read(1)


if __name__ == "__main__":
    main()
