import struct
import sys

while pair := sys.stdin.buffer.read(16):
    cpu, ram = struct.unpack("<QQ", pair)
    if cpu > 10**10 or ram > 10**14:
        sys.exit(1)
    sys.stdout.buffer.write(struct.pack("<Q", cpu * 25600000 + ram * 8000))
    sys.stdout.buffer.flush()
