"""Synthetic integers only. No path selection, interpreter or automatic retries.

DATA uploads one bounded signed little-endian file. LAST reads the latest
summary in the guest's RAM without incrementing its sequence. If a write
response is lost, inspect LAST before deciding whether to repeat a write.
"""
import re
import struct
import time

from runtime.guest import PORT, line


def _encode(data):
    if data is None:
        return b"LAST"
    if type(data) is not list or not 1 <= len(data) <= 256:
        raise ValueError("expected a nonempty list of at most 256 integers")
    values = tuple(data)
    if not 1 <= len(values) <= 256 or any(
            type(x) is not int or abs(x) > 1_000_000 for x in values):
        raise ValueError("invalid integer upload")
    return b"DATA" + struct.pack(f"<H{len(values)}i", len(values), *values)


def _result(frame):
    if not re.fullmatch(rb"RESULT -?[0-9]{1,9} [0-9]{1,3} -?[0-9]{1,7} -?[0-9]{1,7} [0-9]{1,10}", frame):
        raise ValueError("invalid summary frame")
    total, count, low, high, seq = map(int, frame.split()[1:])
    if not (1 <= count <= 256 and 1 <= seq < 2**32 and -1_000_000 <= low <= high <= 1_000_000
            and (count > 1 or low == high)
            and (count-1)*low+high <= total <= (count-1)*high+low):
        raise ValueError("invalid summary bounds")
    return dict(sum=total, count=count, min=low, max=high, sequence=seq)


def execute(guest, data):
    """Use a pinned Fixture peer. Never retry an ambiguous mutation."""
    payload = _encode(data)
    if guest.process.poll() is not None:
        raise ConnectionError("guest stopped")
    with guest.peer.connect("guest.sock") as channel:
        deadline = time.monotonic() + 1
        channel.settimeout(1)
        channel.sendall(f"CONNECT {PORT}\n".encode())
        ok = line(channel, deadline)
        if not re.fullmatch(rb"OK [1-9][0-9]{0,9}", ok) or int(ok[3:]) >= 2**32:
            raise ConnectionError("vsock rejected")
        channel.sendall(payload)
        result = _result(line(channel, deadline))
    if data is not None:
        count = (len(payload) - 6) // 4
        values = struct.unpack_from(f"<{count}i", payload, 6)
        if count != result["count"] or (result["sum"], result["min"], result["max"]) != (
                sum(values), min(values), max(values)):
            raise ValueError("guest calculation mismatch")
    return result
