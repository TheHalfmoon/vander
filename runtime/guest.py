"""Fixed no-op readiness protocol. No guest command execution or file API."""
import re
import secrets
import socket
import time

PORT = 5210


def line(channel: socket.socket, deadline: float) -> bytes:
    buf = bytearray()
    while len(buf) < 96:
        channel.settimeout(max(0.001, deadline - time.monotonic()))
        byte = channel.recv(1)
        if not byte or time.monotonic() >= deadline:
            raise ConnectionError("guest handshake interrupted")
        if byte == b"\n":
            return bytes(buf)
        buf.extend(byte)
    raise ValueError("frame limit")


def answer(channel: socket.socket) -> None:
    frame = line(channel, time.monotonic() + 1)
    if not re.fullmatch(rb"PING [0-9a-f]{64}", frame):
        raise ValueError("unsupported message")
    channel.sendall(b"PONG " + frame[5:] + b"\n")


def check(channel: socket.socket) -> None:
    deadline = time.monotonic() + 1
    channel.settimeout(1)
    channel.sendall(f"CONNECT {PORT}\n".encode())
    ok = line(channel, deadline)
    if not re.fullmatch(rb"OK [1-9][0-9]{0,9}", ok) or int(ok[3:]) >= 2**32:
        raise ConnectionError("vsock rejected")
    nonce = secrets.token_hex(32).encode()
    channel.sendall(b"PING " + nonce + b"\n")
    if line(channel, deadline) != b"PONG " + nonce:
        raise ConnectionError("readiness mismatch")


def serve_guest() -> None:
    """Guest image entry point only, accepts connections from the host CID."""
    with socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM) as listener:
        listener.bind((socket.VMADDR_CID_ANY, PORT))
        listener.listen(4)
        while True:
            conn, peer = listener.accept()
            with conn:
                if peer[0] == 2:
                    try:
                        answer(conn)
                    except (OSError, ValueError):
                        continue
