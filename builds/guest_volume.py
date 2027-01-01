"""One bounded, trusted Firecracker file transformation per SQLite publication."""
from contextlib import contextmanager
import io
import json
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tarfile
import time

from .policy import Volumes, digest
from .volume import _image, _json
from .guest_volume_worker import check, require

MAX_BYTES = 128 * 1024
PINS = {
    1: "09373a2a34871b69db67c2328fa0c4d72dfdc5323e2bf10d740285cb1077d082",
    2: "e2f272cc74c03b030c716ffe7ebb45caf669c39730a6d57818fb29afb4f3b08f",
}


def _validate(files, quota):
    require(type(files) is dict and len(files) <= 32)
    total = 0
    for name, data in files.items():
        check(name)
        require(type(data) is bytes and len(data) <= 32768)
        pieces = name.split("/")
        require(all("/".join(pieces[:i]) not in files for i in range(1,len(pieces))))
        total += len(data)
    require(total <= quota)
    return total


def _expected(files, edits, quota, action, version):
    require(action in ("sync","report","upgrade","rollback"))
    require(type(edits) is dict and len(edits)<=32)
    result = files.copy()
    for name, payload in edits.items():
        check(name)
        if payload is None:
            require(name in result)
            del result[name]
        else:
            require(type(payload) is bytes)
            result[name] = payload
    _validate(result,quota)
    if action=="report":
        rows = result.get("orders/input.csv",b"").splitlines(keepends=True)
        require(rows and rows[0]==b"sku,quantity\n")
        total = 0
        for row in rows[1:]:
            require(re.fullmatch(rb"[A-Z]{1,8},[0-9]{1,6}\n",row))
            total += int(row.split(b",")[1])
        result["reports/order.json"] = _json(dict(quantity=total,score=version*total))+b"\n"
    _validate(result,quota)
    # The guest protocol does not rename directories. Use two mounts for
    # file/directory conversions, including implicit report output.
    names = files.keys() | result.keys()
    for name in names:
        parts = name.split("/")
        require(all("/".join(parts[:i]) not in names for i in range(1,len(parts))))
    return result


def _encode(files):
    return _json({name:data.hex() if data is not None else None for name,data in files.items()})


def _newc(out, layer):
    """Append sorted, root-owned runtime files from a byte-verified USTAR layer."""
    # The original archive has its own trailer. The kernel accepts a second newc member.
    files = {"app/volume.py":Path(__file__).with_name("guest_volume_worker.py").read_bytes(),
             "data":None, "usr/lib/python3.14/lib-dynload":None}
    with tarfile.open(fileobj=io.BytesIO(layer),mode="r:") as tar:
        for item in tar:
            require(item.isfile() and item.name not in files and ".." not in item.name.split("/")
                    and not item.name.startswith("/"))
            files[item.name] = tar.extractfile(item).read()
    for name in list(files):
        for parent in Path(name).parents:
            if str(parent)!=".":
                files.setdefault(parent.as_posix(),None)
    for index, (name, data) in enumerate([*sorted(files.items()), ("TRAILER!!!",b"")]):
        mode = (stat.S_IFDIR|0o755) if data is None else (stat.S_IFREG|0o555)
        if name=="TRAILER!!!":
            mode = 0
        data = data or b""
        key = name.encode("ascii")+b"\0"
        fields = (100+index, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1, 0,
                  len(data), 0, 0, 0, 0, len(key), 0)
        out.write(b"070701"+"".join(f"{v:08x}" for v in fields).encode()+key)
        out.write(bytes(-out.tell()%4))
        out.write(data)
        out.write(bytes(-out.tell()%4))
    out.write(bytes(-out.tell()%512))


def _build(root, assets, version):
    from lab import smoke, initrd
    from supply.dev_modules import module_files, PINS as modules
    layer, receipt = _image(version)
    smoke.stage(assets/"firecracker",root/"firecracker",
                smoke.LOCK["members"]["firecracker-v1.19.0-x86_64"],True)
    smoke.stage(assets/"vmlinux",root/"kernel",smoke.ELF_PIN)
    init = root/"init"
    subprocess.run(["/usr/bin/gcc","-std=c11","-Os","-Wall","-Wextra","-Werror","-static",
                    "-no-pie","-s","-Wl,--build-id=none","-I",smoke.ROOT,"-o",init,
                    Path(__file__).with_name("guest_volume_init.c").resolve()],
                   check=True, timeout=10, env=dict(PATH="/usr/bin:/bin",LANG="C"))
    payloads = []
    for source in module_files(assets/"modules"):
        data = source.read_bytes()
        require(digest(data)=="sha256:"+modules[source.name])
        payloads.append(data)
    require(len(payloads)==3)
    image = root/"initrd"
    with image.open("xb") as out:
        out.write(initrd._archive(init.read_bytes(),payloads))
        _newc(out,layer)
    image.chmod(0o400)
    return dict(receipt, initrd=smoke.digest(image))


def _exchange(vm, files, edits, action, expected):
    from runtime.guest import line
    deadline = time.monotonic()+10
    while b"VOLUME_READY" not in vm.console.read_bytes():
        if vm.process.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError("volume guest unavailable")
        time.sleep(.01)
    with vm.peer.connect("guest.sock") as channel:
        channel.sendall(b"CONNECT 5210\n")
        require(re.fullmatch(rb"OK [1-9][0-9]{0,9}",line(channel,deadline)))
        channel.settimeout(5)
        payload = io.BytesIO()
        payload.write((vm.nonce+" "+("report" if action=="report" else "sync")+"\n").encode())
        for group in (files,edits):
            payload.write(f"{len(group)}\n".encode())
            for path,data in sorted(group.items(), key=lambda item:item[1] is not None):
                payload.write(f"{path} {-1 if data is None else len(data)}\n".encode())
                payload.write(data or b"")
        channel.sendall(payload.getvalue())
        with channel.makefile("rb") as reader:
            require(reader.readline(34)==(vm.nonce+"\n").encode())
            result = {}
            while True:
                header = reader.readline(256)
                if header==b"END\n":
                    break
                require(header.endswith(b"\n") and time.monotonic()<deadline)
                name,size = header.decode("ascii").split()
                require(name in expected and name not in result and size==str(len(expected[name])))
                data = reader.read(int(size))
                require(data==expected[name])
                result[name] = data
            require(result==expected)
            return result


@contextmanager
def _workspace(parent, scope, namespace):
    from lab.portable import _directory
    base = _directory(parent)
    group = scope.vmm.parent
    pattern = r"run-p[0-9]+-i[0-9]+\.scope"
    require(re.fullmatch(pattern,group.name))
    def clear(root):
        require(_directory(root).parent == base)
        for path in root.iterdir():
            require(path.name in {"firecracker","kernel","init","initrd","api.socket","guest.sock",
                                  "files.log","files.err","files.vmm"} and not path.is_dir())
            path.unlink()
        root.rmdir()
    prefix = "vm-"+namespace+"-"
    for stale in base.glob(prefix+"run-*.scope"):
        name = stale.name[len(prefix):]
        require(re.fullmatch(pattern,name))
        # Only ENOENT proves that the old delegated unit vanished.
        try:
            (group.parent/name).lstat()
        except FileNotFoundError:
            pass
        else:
            raise PermissionError("old volume unit still present")
        clear(stale)
    folder = base/(prefix+group.name)
    require(len(bytes(folder/"api.socket")) < 108)
    folder.mkdir(mode=0o700)
    try:
        yield folder
    finally:
        clear(folder)


class GuestVolumes(Volumes):
    """The operator supplies authenticated tenant IDs and private, dedicated paths."""
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript("""
            PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS workspace(singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                namespace TEXT NOT NULL);
            INSERT OR IGNORE INTO workspace VALUES(1,lower(hex(randomblob(8))));
            CREATE TABLE IF NOT EXISTS trees(id TEXT PRIMARY KEY, quota INTEGER, version INTEGER,
                used INTEGER, files BLOB, checksum TEXT);
            CREATE TABLE IF NOT EXISTS writes(id TEXT, operation TEXT, request TEXT, receipt BLOB,
                PRIMARY KEY(id,operation));
        """)
        self.namespace = self.db.execute("SELECT namespace FROM workspace WHERE singleton=1").fetchone()[0]
        require(re.fullmatch("[a-f0-9]{16}",self.namespace))

    def create(self, tenant, volume, quota):
        for name in (tenant,volume):
            require(type(name) is str and re.fullmatch("[a-z0-9-]{1,48}",name))
        require(type(quota) is int and 1<=quota<=MAX_BYTES)
        with self.db:
            self.db.execute("INSERT INTO volumes(id,tenant) VALUES(?,?)",(volume,tenant))
            self._publish(tenant,volume,quota,1,{})

    def _publish(self,tenant,volume,quota,version,files):
        used = _validate(files,quota)
        raw = _encode(files)
        seal = digest(_json([tenant,volume,quota,version,used])+raw)
        self.db.execute("INSERT OR REPLACE INTO trees VALUES(?,?,?,?,?,?)",
                        (volume,quota,version,used,raw,seal))
        return seal

    def _read(self,tenant,volume):
        row = self.db.execute("""SELECT quota,version,used,files,checksum FROM trees JOIN volumes USING(id)
                                 WHERE tenant=? AND id=?""",(tenant,volume)).fetchone()
        require(row)
        quota,version,used,raw,seal = row
        require(1<=quota<=MAX_BYTES and version in (1,2) and
                seal==digest(_json([tenant,volume,quota,version,used])+raw))
        files = {name:bytes.fromhex(data) for name,data in json.loads(raw).items()}
        require(_encode(files)==raw and _validate(files,quota)==used)
        return quota,version,files

    def read(self,tenant,volume):
        return self._read(tenant,volume)[2]

    def apply(self,scope,assets,scratch,tenant,volume,operation,edits,action="sync"):
        from lab import smoke
        require(re.fullmatch("[a-f0-9]{32}",operation))
        require(type(edits) is dict and len(edits)<=32)
        for name,payload in edits.items():
            check(name)
            require(payload is None or (type(payload) is bytes and len(payload)<=32768))
        require(action in ("sync","report","upgrade","rollback"))
        require(type(tenant) is str and type(volume) is str)
        writer = secrets.token_hex(16)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            quota,version,files = self._read(tenant,volume)
            request = digest(action.encode()+_encode(edits))
            prior = self.db.execute("SELECT request,receipt FROM writes WHERE id=? AND operation=?",
                                    (volume,operation)).fetchone()
            if prior:
                require(prior[0]==request)
                return json.loads(prior[1])
            row = self.db.execute("""UPDATE volumes SET writer=?,epoch=epoch+1
                WHERE id=? AND tenant=? AND writer IS NULL RETURNING epoch""",
                                  (writer,volume,tenant)).fetchone()
            require(row)
            if action in ("upgrade","rollback"):
                require(not edits and version==(1 if action=="upgrade" else 2))
                version = 3-version
            expected = _expected(files,edits,quota,action,version)
            with _workspace(scratch,scope,self.namespace) as root:
                receipt = _build(root,assets,version)
                require(receipt["initrd"]==PINS[version])
                with smoke.instance(scope,root,"files",secrets.token_hex(16),{}) as vm:
                    vm.boot(linked=True)
                    result = _exchange(vm,files,edits,action,expected)
                require(smoke.clean(scope)["pids_current"]==0)
            checksum = self._publish(tenant,volume,quota,version,result)
            receipt.update(checksum=checksum,epoch=row[0],used_bytes=_validate(result,quota),
                           quota=quota,action=action)
            require(self.db.execute("""UPDATE volumes SET writer=NULL
                WHERE id=? AND tenant=? AND writer=? AND epoch=?""",(volume,tenant,writer,row[0])).rowcount==1)
            self.db.execute("INSERT INTO writes VALUES(?,?,?,?)",(volume,operation,request,_json(receipt)))
            return receipt
