"""Windows or Linux. Reject expired, future and missing authentication inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
import sys,time,subprocess,json
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from distribution import cell
if not __debug__:
    raise RuntimeError("assertions required")
key=Ed25519PrivateKey.generate()
trust=key.public_key().public_bytes_raw().hex()
now=int(time.time())
def manifest(date):
    sha='1'*64
    return dict(sequence=1,issued=date,sha=sha,signature=key.sign(cell.message(1,date,sha)).hex())
cell.verify(trust,manifest(now),fresh=True)
for date in [now-86401,now+3600]:
    try:
        cell.verify(trust,manifest(date),fresh=True)
    except ValueError as error:
        assert 'clock' in str(error)
    else:
        raise AssertionError("accepted out-of-window manifest")
try:
    cell.verify(Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex(),manifest(now),fresh=True)
except InvalidSignature:
    pass
else:
    raise AssertionError("accepted foreign issuer")
with TemporaryDirectory() as tmp:
    d=Path(tmp)
    (d/'manifest').write_text(json.dumps(manifest(now)))
    (d/'bundle').write_bytes(b'')
    probe=subprocess.run([sys.executable,'-I','-B',cell.__file__,'setup','node','bundle','manifest','missing.pub'],
                         cwd=d,capture_output=True)
    assert probe.returncode and b'missing.pub' in probe.stderr+probe.stdout
    assert not (d/'node/cell.json').exists()
print('PASS valid, expired, future, foreign issuer and missing trust key')
