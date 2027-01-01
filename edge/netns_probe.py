"""Fixed Linux test peer. No shell, arbitrary destinations or policy credentials."""
import json
import os
import socket


def run():
    with socket.socket(fileno=0) as channel:
        with socket.socket(type=socket.SOCK_DGRAM) as dns, socket.socket() as proxy:
            dns.bind(("127.0.0.1", 1053))
            proxy.bind(("127.0.0.1", 8080))
            proxy.listen(4)
            info = [os.stat("/proc/self/ns/net").st_ino, socket.if_nameindex()]
            socket.send_fds(channel, [json.dumps(info).encode()], [dns.fileno(), proxy.fileno()])
        while packet := channel.recv(2048):
            if packet.startswith(b"D"):
                with socket.socket(type=socket.SOCK_DGRAM) as client:
                    client.settimeout(2)
                    client.connect(("127.0.0.1", 1053))
                    client.send(packet[1:])
                    channel.send(b"D" + client.recv(512))
            elif packet.startswith((b"T", b"H")):
                with socket.create_connection(("127.0.0.1", 8080), timeout=2) as client:
                    client.sendall(packet[1:])
                    if packet.startswith(b"H"):
                        channel.send(b"connected")
                        if channel.recv(16) != b"finish":
                            raise ValueError("expected finish")
                    client.shutdown(socket.SHUT_WR)
                    channel.send(b"T" + client.recv(128, socket.MSG_WAITALL))
            elif packet == b"routes":
                # UDP connect looks up a route without transmitting a datagram.
                results = []
                for address in ("10.0.0.1", "169.254.169.254", "192.0.2.17", "2001:db8::1", "fd00::1"):
                    family = socket.AF_INET6 if ":" in address else socket.AF_INET
                    with socket.socket(family, socket.SOCK_DGRAM) as client:
                        results.append(client.connect_ex((address, 53)))
                channel.send(json.dumps(results).encode())
            elif packet.startswith(b"L"):
                with socket.socket() as client:
                    client.settimeout(1)
                    channel.send(str(client.connect_ex(("127.0.0.1", int(packet[1:])))).encode())
            else:
                raise ValueError("unsupported probe")


if __name__ == "__main__":
    run()
